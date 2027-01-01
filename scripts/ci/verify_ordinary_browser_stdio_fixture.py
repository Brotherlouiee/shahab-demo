"""Full signed publication -> actual local stdio -> SessionV2/Host/Worker fixture.

CI only, ephemeral fixture key, synthetic origin, and a connector that never
opens a source socket. No change to product entrypoint or runtime policy.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import runpy
import shutil
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.application import ordinary_browser_orchestration as orchestration  # noqa: E402
from backend.app.application.mcp_session import SessionV2  # noqa: E402
from backend.app.application.ordinary_browser_gateway import GatewayDenied  # noqa: E402
from scripts.ci.verify_dev54_cloud_live import canonical, unpack_result  # noqa: E402
from scripts.phase2_tunnel_host import _backend_app_digest  # noqa: E402

SITE = "legal-stdio-control-fixture"
ORIGIN = "https://public.example.com"
ROOT_URL = ORIGIN + "/"
PIN = "8.8.8.8"


def fixture_server():
    """Separate test process; never imported/installed into production."""
    if not os.environ.get("GITHUB_ACTIONS") == "true" or sys.argv[1] != "--fixture-server":
        raise RuntimeError("isolated fixture only")
    signed_private = Path(os.environ["SHAHAB_STDIO_FIXTURE_PRIVATE"]).resolve(strict=True)
    witness = signed_private / "fixture-witness.json"
    original_authorize = SessionV2._authorize_ordinary_browser
    original_need = orchestration._need
    original_run = orchestration.TrustedInitialBrowserOrchestrator.run
    original_gateway_init = orchestration.UnixConnectGateway.__init__
    original_check_output = orchestration.subprocess.check_output
    capture = os.environ["SHAHAB_STDIO_FIXTURE_CAPTURE"] == "1"

    def trace_need(value, code="ordinary_browser_orchestration_unverified"):
        try:
            original_need(value, code)
        except GatewayDenied:
            # Test-only line number. No policy, URL, credentials or worker output.
            print("FIXTURE_ORCHESTRATION_DENIAL", sys._getframe(1).f_lineno, code, file=sys.stderr, flush=True)
            raise

    def trace_authorize(self, host, owner, args, context):
        try:
            return original_authorize(self, host, owner, args, context)
        except Exception as error:
            # Sample only safe booleans/numbers on this synthetic fixture.
            remaining = None
            try:
                if self.current is not None:
                    remaining = self._check(self.current) / 1e9
            except Exception:
                pass
            timeout = args.get("deadline_seconds")
            print(
                "FIXTURE_AUTHORIZATION_REJECTED",
                type(error).__name__,
                "remaining",
                remaining,
                "requested",
                timeout,
                "cancelled",
                self.cancelled.is_set(),
                file=sys.stderr,
                flush=True,
            )
            raise

    def refuse_actual_source(runner, *, host, private, core_version, cancelled):
        # The only alternate connector exists in this isolated fixture
        # process. It refuses every external TCP connection, always.
        assert host.p["bank_id"] == SITE
        assert host.p["discovery_scope"]["ordinary_browser"]["initial_url"] == ROOT_URL
        assert host.p["discovery_scope"]["ordinary_browser"]["public_ip"] == PIN
        assert private.parent == signed_private
        assert not witness.exists()
        attempts = []
        result = None
        error_type = None

        def refuse_source(ip, timeout, on_open):
            attempts.append(ip)
            raise GatewayDenied("fixture_source_intentionally_unavailable")

        def deny_gateway_init(gateway, path, session, **kwargs):
            assert not kwargs
            original_gateway_init(gateway, path, session, connector=refuse_source)

        def fixture_lookup(command, *args, **kwargs):
            # In capture mode use the actual product path, but no OS DNS
            # and absolutely no source socket. Only the synthetic initial
            # resolution is substituted; real Docker inspect is unchanged.
            if len(command) == 6 and command[:4] == [sys.executable, "-I", "-B", "-c"]:
                assert "socket.getaddrinfo(sys.argv[1],443" in command[4]
                assert command[5] == "public.example.com"
                return canonical([PIN])
            return original_check_output(command, *args, **kwargs)

        try:
            if capture:
                with (
                    patch.object(orchestration.UnixConnectGateway, "__init__", deny_gateway_init),
                    patch.object(orchestration.subprocess, "check_output", fixture_lookup),
                ):
                    result = original_run(
                        runner, host=host, private=private, core_version=core_version, cancelled=cancelled
                    )
            else:
                result = runner._run(
                    host=host,
                    private=private,
                    core_version=core_version,
                    capture_projection=False,
                    _fixture_connector=refuse_source,
                    cancelled=cancelled,
                )
            return result
        except Exception as error:
            error_type = type(error).__name__
            raise
        finally:
            data = {
                "capture": capture,
                "error_type": error_type,
                "attempts": len(attempts),
                "pin_exact": attempts == [PIN],
                "admitted": host.requests,
                "bytes": host.used,
                "reserved": host.reserved,
                "cancelled": cancelled.is_set(),
                "guard_verified": result.guard_verified if result is not None else False,
                "outcome": result.outcome if result is not None else "unresolved",
            }
            print("FULL_STDIO_FIXTURE_WITNESS", json.dumps(data, sort_keys=True), file=sys.stderr, flush=True)
            with witness.open("xb") as stream:
                stream.write(canonical(data))

    sys.argv = [str(ROOT / "scripts/phase2_tunnel_host.py"), *sys.argv[2:]]
    with (
        patch.object(orchestration.TrustedInitialBrowserOrchestrator, "run", refuse_actual_source),
        patch.object(orchestration, "_need", trace_need),
        patch.object(SessionV2, "_authorize_ordinary_browser", trace_authorize),
    ):
        runpy.run_path(sys.argv[0], run_name="__main__")


async def full_signed_stdio_fixture(core, scope, *, capture=False):
    """Same ingress, publication and session issue path as R82; never live."""
    sys.path.insert(0, str(core / "scripts"))
    import unified_local_runtime as runtime

    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=30)
    scope = dict(scope, approved_at=now.isoformat(), expires_at=expires.isoformat())
    scope["wire_budget"] = {"total_bytes": 4194304, "per_connection_bytes": 4194304}
    limits = {
        "requests": 1,
        "calls": 1,
        "decoded_bytes": 2097152,
        "seconds": 120,
        "per_response_bytes": 2097152,
        "cost_limit": 1,
        "renewals": 0,
        "authority_seconds": 1800,
        "cache_ttl": 0,
        "max_redirects": 0,
        "generation_seconds": 120,
    }
    assessment = {
        "policy": "ADR-RAG-10",
        "complexity": "one exact synthetic root",
        "risk": "fixture refuses all source transport",
        "information_need": "verify admission only",
        "evaluation_basis": "test-only exact signed scope, no live authority",
        "request_class": "single fixture request",
    }
    candidate = runtime.get.runner.candidate
    artifact = {
        "version": candidate.VERSION,
        "wheel": hashlib.sha256(candidate.WHEEL.read_bytes()).hexdigest(),
        "manifest": hashlib.sha256(candidate.MANIFEST.read_bytes()).hexdigest(),
        "lock": hashlib.sha256(candidate.LOCK.read_bytes()).hexdigest(),
    }
    seccomp = (core / "containers/ordinary-browser/chromium-seccomp.json").resolve()
    docker_path = Path(shutil.which("docker") or "").resolve()
    assert docker_path.is_file()
    site = next(Path(sys.prefix, "lib").glob("python*/site-packages"))
    with tempfile.TemporaryDirectory(prefix="shahab-stdio-") as folder:
        private = Path(folder).resolve()
        row = {
            "site_id": SITE,
            "site_name": "Synthetic CI Fixture",
            "aliases": [SITE],
            "entry_url": ROOT_URL,
            "domains": ["public.example.com"],
            "private": str(private),
            "approved_at": now.isoformat(),
            "expires_at": expires.isoformat(),
            "approval_ref": "synthetic-ci-fixture-only",
            "assessment": assessment,
            "limits": limits,
            "request_policy": {
                "version": 1,
                "rules": [{"contains_any": [], "assessment": assessment, "limits": limits}],
            },
            "artifact": artifact,
            "code": runtime.code_pins(),
            "backend_app_sha256": _backend_app_digest(),
            "transport_timeout_seconds": 75,
            "connect_timeout_seconds": 15,
            "ordinary_browser": scope,
        }
        body = {
            "version": 1,
            "purpose": "shahab-local-owner-publications",
            "revision": 1,
            "banks": [],
            "discovery_scopes": [row],
        }
        registry = private / "roster.json"
        registry.write_bytes(canonical({"body": body, "signature": key.sign(canonical(body)).hex()}))
        env = {
            k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "LD_LIBRARY_PATH") if k in os.environ
        }
        env.update(
            SHAHAB_ENVIRONMENT="local",
            GITHUB_ACTIONS="true",
            SHAHAB_STDIO_FIXTURE_PRIVATE=str(private),
            SHAHAB_STDIO_FIXTURE_CAPTURE="1" if capture else "0",
        )
        params = StdioServerParameters(
            command=sys.executable,
            cwd=str(ROOT),
            env=env,
            args=[
                "-I",
                "-B",
                str(Path(__file__).resolve()),
                "--fixture-server",
                "--runtime-scripts",
                str(core / "scripts"),
                "--runtime-site-packages",
                str(site),
                "--without-state-backends",
                "--local-owner-20q",
                "--adviser-registry",
                str(registry),
                "--adviser-registry-owner-key",
                pub,
                "--ordinary-browser-docker",
                str(docker_path),
                "--ordinary-browser-seccomp",
                str(seccomp),
                "--host",
                "127.0.0.1",
                "--port",
                "18770",
            ],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def call(name, args):
                    return unpack_result(await session.call_tool(name, args))

                routes = await call("list_routes", {})
                assert not routes.get("available_banks")
                matches = [s for s in routes["available_discovery_scopes"] if s["site_id"] == SITE]
                assert len(matches) == 1 and matches[0]["tools"] == ["open_site"]
                issued = await call("submit_question", {"question": "Verify synthetic fixture admission", "bank": SITE})
                sid, bank = issued["session_id"], issued["bank_id"]
                chosen = [
                    r for r in issued["inventory"]["get_sessions"] if r["session_id"] == sid and r["bank_id"] == bank
                ]
                assert len(chosen) == 1 and len(chosen[0]["tools"]) == 1
                tool = chosen[0]["tools"][0]
                assert tool["name"].endswith("_open_site") and len(tool["accepted_arguments"]) == 1
                await call("open_get", {"session_id": sid, "bank_id": bank})
                op = uuid4().hex
                result = await call(
                    "call_get",
                    {
                        "session_id": sid,
                        "bank_id": bank,
                        "tool": tool["name"],
                        "arguments": tool["accepted_arguments"][0],
                        "operation_id": op,
                    },
                )
                assert result["operation_id"] == op
                poll = {"session_id": sid, "bank_id": bank, "operation_id": op}
                deadline = time.monotonic() + 120
                while time.monotonic() < deadline:
                    result = await call("read_operation", poll)
                    if result["status"] != "pending":
                        break
                    await asyncio.sleep(1)
                assert result["status"] == "failed", "fixture cannot successfully deliver content"
        witness = json.loads((private / "fixture-witness.json").read_bytes())
        assert witness["attempts"] == 1 and witness["pin_exact"], witness
        assert witness["admitted"] == 1 and witness["bytes"] == witness["reserved"] == 0, witness
        assert witness["capture"] is capture, witness
        if capture:
            assert witness["error_type"] == "GatewayDenied" and witness["outcome"] == "unresolved", witness
            print("Full signed stdio actual capture-mode admission and intentional refusal PASS")
        else:
            assert witness["guard_verified"] and witness["outcome"] == "transport_error", witness
            print("Full signed stdio fixture admission and intentional refusal PASS")


if __name__ == "__main__":
    fixture_server()
