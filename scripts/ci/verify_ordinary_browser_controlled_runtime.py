"""Actual Chromium Worker → private UDS → existing Host → lease fixture.

Run ONLY in the ephemeral Linux CI runner. The source connector deliberately
never creates an external socket, even if scope/lease is valid. This proves real
predispatch admission and refusal/settlement, not source content or positive
external peer. Container image is the exact canonical Core candidate.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from shahab_mcp_core.contracts import SITE_DISCOVERY_TOOLS  # noqa: E402
from shahab_mcp_core.profile import SiteProfile  # noqa: E402

from backend.app.accounts.public_read import Denied, ReadScope  # noqa: E402
from backend.app.application.mcp_session import PublishedBank, SessionV2  # noqa: E402
from backend.app.application.ordinary_browser_container_policy import WORKER_TMPFS_MOUNT  # noqa: E402
from backend.app.application.ordinary_browser_gateway import GatewayDenied  # noqa: E402
from backend.app.application.ordinary_browser_orchestration import TrustedInitialBrowserOrchestrator  # noqa: E402
from backend.tests.test_public_read import PublicRead  # noqa: E402


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def timestamp(value):
    return datetime.fromtimestamp(value, UTC).isoformat()


async def main():
    core = Path(os.environ["SHAHAB_CI_CORE_ROOT"]).resolve()
    sys.path.insert(0, str(core / "scripts"))
    import test_host_authority as h

    image = "shahab-combined-control-ci:exact"
    image_id = docker("image", "inspect", "--format", "{{.Id}}", image)
    seccomp = core / "containers/ordinary-browser/chromium-seccomp.json"
    seccomp_raw = seccomp.read_bytes()
    seccomp_sha = hashlib.sha256(seccomp_raw).hexdigest()
    uid, gid = os.geteuid(), os.getegid()
    assert uid != 0
    common = [
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--security-opt",
        f"seccomp={seccomp}",
        "--ipc",
        "private",
        "--cgroupns",
        "private",
        "--user",
        f"{uid}:{gid}",
        "--memory",
        "1g",
        "--memory-swap",
        "1g",
        "--pids-limit",
        "256",
        "--cpus",
        "2",
        "--shm-size",
        "128m",
        "--tmpfs",
        f"{WORKER_TMPFS_MOUNT}:rw,noexec,nosuid,nodev,size=268435456",
    ]
    pin = docker("run", "--rm", *common, image, "cat", "/opt/shahab/browser-binary.sha256").split()
    assert len(pin) == 2 and pin[1].startswith("/")
    assert docker("run", "--rm", *common, image, "sha256sum", pin[1]).split() == pin
    browser_sha = pin[0]
    now = time.time()
    expires = now + 120
    origin = "https://public.example.com"
    scope = dict(
        origin=origin,
        initial_url=origin + "/",
        public_ip="8.8.8.8",
        approved_at=timestamp(now - 1),
        expires_at=timestamp(expires),
        navigation_rules=[{"path": "/", "allowed_query_names": []}],
        resource_rules=[],
        worker=dict(
            image_id=image_id,
            chromium_sha256=browser_sha,
            seccomp_sha256=seccomp_sha,
            uid=uid,
            gid=gid,
            memory_bytes=1073741824,
            pids_limit=256,
            cpu_nanos=2000000000,
            tmpfs_bytes=268435456,
            shm_bytes=134217728,
        ),
        wire_budget={"total_bytes": 2000000, "per_connection_bytes": 1000000},
    )
    # Existing authenticated Backend scope and real Core Host, not a second
    # Host or an unsigned live-source grant. This is a synthetic data-free
    # test with a MockOtpProvider; the connector never opens an external socket.
    fixture = PublicRead()
    fixture.setUp()
    route = replace(fixture.a, bank="legal-control-fixture", tool="open_site", destination=origin + "/")
    reviewed = SiteProfile(
        site_id=route.bank,
        site_name="Fixture only",
        base_url=origin + "/",
        official_domains=["public.example.com"],
        ordinary_browser=scope,
    )
    profile = reviewed.model_dump_json().encode()
    version = tomllib.loads((core / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    bank = PublishedBank(
        profile,
        hashlib.sha256(profile).hexdigest(),
        {"version": version},
        {},
        2,
        131072,
        120,
        1,
        discovery_scope={"root": origin + "/", "ordinary_browser": scope},
    )
    clock = time.monotonic_ns
    end = clock() + 120_000_000_000
    fixture.policy = replace(
        fixture.policy,
        routes=frozenset({route}),
        published=frozenset({route}),
        live_need=frozenset({route}),
        mcp_binding=bank.binding(),
        ttl_ns=120_000_000_000,
        consent_until=end,
        authority_until=end,
        requests=2,
        byte_limit=131072,
    )
    docker_path = Path(shutil.which("docker") or "").resolve()
    with tempfile.TemporaryDirectory(prefix="shahab-real-control-") as folder:
        private = Path(folder).resolve()
        receipts = []
        session = SessionV2(
            ReadScope(fixture.access, fixture.token, lambda actor: fixture.policy, clock),
            {route: 1},
            bank,
            SimpleNamespace(
                get=SimpleNamespace(authority=h),
                parse=json.loads,
                DISCOVERY_SPECS={x.name: x for x in SITE_DISCOVERY_TOOLS},
                Draft202012Validator=Draft202012Validator,
            ),
            private,
            receipts.append,
        )
        session.scope.claim()
        session.owner = asyncio.current_task()
        session.scope.check(route, starting=True)
        session.current = None
        session.prefix = route.bank + "_"
        session.folder = private
        session._started_ns = clock()
        host = session._bind(h.Host)(
            dict(
                version=1,
                mode="live",
                bank_id=route.bank,
                run_id="real-worker-control",
                seconds=120,
                expires=timestamp(expires),
                discovery_scope=bank.discovery_scope,
                response_bytes=65536,
                total_bytes=131072,
                requests=2,
                seeds=[origin + "/"],
            ),
            private / "audit.jsonl",
            120,
            loaded=SimpleNamespace(profile=reviewed),
        )
        session.host = host
        attempts = []
        lock = threading.Lock()

        def refuse_source(ip, timeout, on_open):
            with lock:
                attempts.append(ip)
            raise GatewayDenied("fixture_source_intentionally_unavailable")

        try:
            runner = TrustedInitialBrowserOrchestrator(docker_path=docker_path, seccomp_path=seccomp.resolve())
            runner.preflight(scope)
            session.runtime.ordinary_browser_orchestrator = runner
            assert set(session.tool_specs()) == {"open_site"}
            results = []

            def run_refusal(**kwargs):
                # Real product call() boundary, but the CI-only connector is
                # deliberately substituted before any external socket opens.
                result = runner._run(**kwargs, capture_projection=False, _fixture_connector=refuse_source)
                results.append(result)
                return result

            with patch.object(runner, "run", side_effect=run_refusal):
                try:
                    await session.call(session.prefix + "open_site", {})
                except Denied:
                    pass
                else:
                    raise AssertionError("refused transport falsely delivered content")
            assert len(results) == 1 and session.calls == 1 and session.failed and session.cancelled.is_set()
            result = results[0]
            with lock:
                count = len(attempts)
            print(
                "Actual SessionV2-bound Worker witness:",
                dict(
                    probe_outcome=result.outcome,
                    guard_verified=result.guard_verified,
                    admitted=host.requests,
                    http_used=host.used,
                    http_reserved=host.reserved,
                    actual_gateway_attempts=count,
                ),
            )
            assert result.guard_verified and result.outcome == "transport_error" and result.projection is None
            assert count == 1 and attempts == ["8.8.8.8"]
            assert host.requests == 1 and host.used == 0 and host.reserved == 0
            assert len(host.ordinary_browser_bindings) == 1
            state = next(iter(host.ordinary_browser_bindings.values()))
            assert state["closed"] and state["wire_used"] == state["wire_reserved"] == 0
        finally:
            await session._settle()
            session.scope.close()
        assert not host.failure
        assert len(receipts) == 1 and receipts[0].settled and not receipts[0].completed
        assert receipts[0].requests == 1 and receipts[0].decoded_bytes == 0
    print("Actual SessionV2 C02 gate → existing Host → isolated Chromium → refused fixture transport PASS")
    from scripts.ci.verify_ordinary_browser_stdio_fixture import full_signed_stdio_fixture

    await full_signed_stdio_fixture(core, scope)
    await full_signed_stdio_fixture(core, scope, capture=True)


if __name__ == "__main__":
    asyncio.run(main())
