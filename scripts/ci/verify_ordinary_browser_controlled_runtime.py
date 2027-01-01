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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.accounts.public_read import ReadScope  # noqa: E402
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
    browser_sha = docker("run", "--rm", *common, image, "sha256sum", "/usr/lib/chromium/chromium").split()[0]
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
    profile = json.dumps({"site_id": route.bank, "ordinary_browser": scope}).encode()
    bank = PublishedBank(
        profile,
        hashlib.sha256(profile).hexdigest(),
        {},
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
    version = tomllib.loads((core / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    docker_path = Path(shutil.which("docker") or "").resolve()
    with tempfile.TemporaryDirectory(prefix="shahab-real-control-") as folder:
        private = Path(folder).resolve()
        session = SessionV2(
            ReadScope(fixture.access, fixture.token, lambda actor: fixture.policy, clock),
            {route: 1},
            bank,
            SimpleNamespace(get=SimpleNamespace(authority=h)),
            private,
            lambda _: None,
        )
        session.scope.claim()
        session.owner = asyncio.current_task()
        session.scope.check(route, starting=True)
        session.current = route
        session._catalog_arguments = {}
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
            loaded=SimpleNamespace(profile=SimpleNamespace(ordinary_browser=scope)),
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
            result = await asyncio.to_thread(
                runner._run,
                host=host,
                private=private,
                core_version=version,
                capture_projection=False,
                _fixture_connector=refuse_source,
            )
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
            await asyncio.to_thread(host.close)
            session.scope.close()
        assert not host.failure
    print("Actual SessionV2 C02 gate → existing Host → isolated Chromium → refused fixture transport PASS")


if __name__ == "__main__":
    asyncio.run(main())
