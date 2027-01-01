"""One owner-authorized DEV55 cloud live diagnostic, using actual local stdio MCP.

Never invent a grant, bypass the Host publisher, use a fixture connector, or
restart the owner's tunnel. The existing signed registry and local owner
development path perform all actual admission, accounting and settlement.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

OWNER_KEY_SHA = "ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce"
ROOT_URL = "https://qavanin.ir/"
RETIRED_APPROVALS = {
    "Sentinel_fa6c736659f8819191db7471cbfb9e1a",
    "Sentinel_417d82bf01c881919148d36caf482058",
    "Sentinel_af527c74b2b48191ab202ed67cc779b9",
    "Sentinel_585d0fd3e088819189afe61788212727",
    "Sentinel_80b6f5e200b4819191534e57eb0124a0",
    "Sentinel_0d6d122925dc8191817ba8bf86f0f93c",
}
CURRENT_APPROVAL = None
# R84 is terminal. Future live execution requires a fresh exact owner decision,
# reviewed Host identity, and a separately enabled candidate revision.
ACTIVE_APPROVAL: str | None = None
ACTIVE_REVISION: int | None = None
ARTIFACT = {
    "version": "0.2.7.dev55",
    "wheel": "59e1cb4565fbd37ca7c89572251ae6cd6f2a0211b45f18c1ab662aed9148b992",
    "manifest": "36efddd949712d2085a60a3b22dd1f8eb10e3486bbc6795e0f3bf113b9dbdfd6",
    "lock": "0ba102ccf824958e465e13131dee4fbf2bd70ba180000cefb99adc814c1f231f",
}
PRIVATE: pathlib.Path | None = None
CREATED_PRIVATE = False
LAST_STAGE = "before_signed_preflight"


def private_directory_for_run(run_id: str) -> pathlib.Path:
    """Existing approved root; a unique exact child per run, never reused."""
    if not isinstance(run_id, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", run_id):
        raise ValueError("invalid GitHub run identity")
    return pathlib.Path(tempfile.gettempdir()).resolve(strict=True) / f"shahab-dev54-{run_id}"


def canonical(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def unpack_result(reply):
    """Pinned MCP SDK 2.3.0 exposes Python snake_case, not JSON field names."""
    if reply.is_error or not isinstance(reply.structured_content, dict):
        raise RuntimeError("MCP error or nonstructured response")
    value = reply.structured_content
    if value.get("status") != "ok" or not isinstance(value.get("data"), dict):
        raise RuntimeError("MCP scope or execution blocked")
    return value["data"]


def safe_exception_details(exc):
    # Preserve type and only this harness's line numbers, never arbitrary
    # exception text, args, signed data, credentials or source content.
    if isinstance(exc, BaseExceptionGroup):
        return [row for child in exc.exceptions for row in safe_exception_details(child)]
    frames = []
    tb = exc.__traceback__
    while tb:
        if pathlib.Path(tb.tb_frame.f_code.co_filename).name == pathlib.Path(__file__).name:
            frames.append({"function": tb.tb_frame.f_code.co_name, "line": tb.tb_lineno})
        tb = tb.tb_next
    return [{"error_type": type(exc).__name__, "harness_frames": frames}]


def prepare(out: pathlib.Path):
    """Require the owner's exact short-lived signature and this exact single job."""
    if ACTIVE_APPROVAL is None or ACTIVE_REVISION is None:
        raise RuntimeError("all historical cloud live approvals retired; qualification only")
    raw = os.environ.pop("SHAHAB_DEV54_CLOUD_LIVE_ENVELOPE", "")
    if not raw:
        raise RuntimeError("no signed cloud authority")
    bundle = json.loads(raw)
    assert set(bundle) == {
        "owner_public_key",
        "envelope",
        "run_id",
        "run_attempt",
        "backend_head",
        "approval_ref",
        "revision",
        "exception_approval",
    }
    assert (
        isinstance(bundle["approval_ref"], str)
        and bundle["approval_ref"].startswith("Sentinel_")
        and bundle["approval_ref"] not in RETIRED_APPROVALS
        and bundle["approval_ref"] == ACTIVE_APPROVAL
    )
    assert bundle["exception_approval"] == bundle["approval_ref"] and bundle["revision"] == ACTIVE_REVISION
    assert str(bundle["run_id"]) == os.environ["GITHUB_RUN_ID"]
    assert str(bundle["run_attempt"]) == os.environ["GITHUB_RUN_ATTEMPT"] == "2"
    actual_head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    assert actual_head == bundle["backend_head"]
    key = bytes.fromhex(bundle["owner_public_key"])
    assert hashlib.sha256(key).hexdigest() == OWNER_KEY_SHA
    envelope = bundle["envelope"]
    assert set(envelope) == {"body", "signature"}
    body = envelope["body"]
    Ed25519PublicKey.from_public_bytes(key).verify(bytes.fromhex(envelope["signature"]), canonical(body))
    assert body["purpose"] == "shahab-local-owner-publications" and body["revision"] == bundle["revision"]
    assert body["banks"] == [] and len(body["discovery_scopes"]) == 1
    row = body["discovery_scopes"][0]
    assert row["entry_url"] == ROOT_URL and row["domains"] == ["qavanin.ir"] and row["site_id"] == "qavanin"
    expected_private = private_directory_for_run(os.environ["GITHUB_RUN_ID"])
    assert (
        row["private"] == str(expected_private)
        and row["approval_ref"] == bundle["approval_ref"]
        and row["artifact"] == ARTIFACT
    )
    approved, expires = (datetime.fromisoformat(row[k]) for k in ("approved_at", "expires_at"))
    now = datetime.now(UTC)
    assert approved <= now < expires and (expires - approved).total_seconds() <= 1800
    scope = row["ordinary_browser"]
    assert scope["initial_url"] == ROOT_URL and scope["origin"] == ROOT_URL.rstrip("/")
    assert scope["navigation_rules"] == [{"path": "/", "allowed_query_names": []}]
    assert scope["resource_rules"] == []
    assert row["limits"]["requests"] == 2 and row["limits"]["calls"] == 1
    assert row["limits"]["decoded_bytes"] == 4194304
    assert row["limits"]["max_redirects"] == row["limits"]["renewals"] == 0
    assert scope["wire_budget"] == {"total_bytes": 8388608, "per_connection_bytes": 4194304}
    # Signed C02 must bind the exact separately reviewed Host identity, not
    # a mutable runner label. All existing security gates below remain intact.
    from importlib.util import module_from_spec, spec_from_file_location

    qualification_spec = spec_from_file_location(
        "navigator_host_qualification", pathlib.Path(__file__).resolve().with_name("navigator_host_qualification.py")
    )
    assert qualification_spec is not None and qualification_spec.loader is not None
    qualification = module_from_spec(qualification_spec)
    qualification_spec.loader.exec_module(qualification)
    observed_identity = qualification.read_json(out / "navigator-host-identity.json")
    qualification.verify_identity(observed_identity, qualification.capture())
    binding_token = "host_identity_sha256=" + observed_identity["identity_sha256"]
    assert binding_token in row["assessment"]["evaluation_basis"].split()
    summary = json.loads((out / "host-security-summary.json").read_text())
    linked = json.loads((out / "linked-os-diagnostic.json").read_text())
    allowed = {
        ("CVE-2016-20013", "High", "libc6"),
        ("CVE-2026-120664", "High", "libssl3t64"),
        ("CVE-2026-159452", "High", "libsqlite3-0"),
        ("CVE-2026-72896", "High", "libssl3t64"),
        ("CVE-2026-78410", "High", "libuuid1"),
    }
    assert summary["findings"]["python"] == summary["findings"]["venv"] == []
    assert linked["full_host_gate_unchanged"] is True
    assert {tuple(x) for x in linked["high_critical_tuples"]} <= allowed
    prior = json.loads((out / "approved-host-baseline.json").read_text())
    assert {tuple(x) for x in summary["findings"]["os"]} <= {tuple(x) for x in prior["findings"]["os"]}
    assert json.loads((out / "security-summary.json").read_text())["findings"] == []
    observed = json.loads((out / "host-code-binding.json").read_text())
    assert row["code"] == observed["code"] and row["backend_app_sha256"] == observed["backend_app_sha256"]
    assert observed["private_directory"] == str(expected_private)
    assert scope["public_ip"] in observed["dns_public"]
    assert scope["worker"]["uid"] == os.geteuid() and scope["worker"]["gid"] == os.getegid()
    assert scope["worker"]["seccomp_sha256"] == observed["seccomp_sha256"]
    binding = dict(line.split("=", 1) for line in (out / "host-binding.txt").read_text().splitlines())
    assert scope["worker"]["image_id"] == binding["worker_id"]
    assert scope["worker"]["chromium_sha256"] == (out / "loaded-browser-binary.sha256").read_text().split()[0]
    # Exclusive directory and file: no reuse of prior authority or durable state.
    global CREATED_PRIVATE, CURRENT_APPROVAL, PRIVATE
    CURRENT_APPROVAL = bundle["approval_ref"]
    PRIVATE = expected_private
    PRIVATE.mkdir(mode=0o700, exist_ok=False)
    CREATED_PRIVATE = True
    registry = PRIVATE / "roster.json"
    fd = os.open(registry, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(canonical(envelope))
    return registry, bundle["owner_public_key"], expires


async def main():
    out = pathlib.Path(sys.argv[1]).resolve()
    global LAST_STAGE
    registry, public_key, expires = prepare(out)
    LAST_STAGE = "signed_preflight_passed"
    core = pathlib.Path(os.environ["SHAHAB_CI_CORE_ROOT"]).resolve()
    root = pathlib.Path.cwd().resolve()
    # Only harmless environment values; no GitHub token, secret or local
    # credential is inherited by the Backend or browser worker.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "LD_LIBRARY_PATH") if k in os.environ}
    env["SHAHAB_ENVIRONMENT"] = "local"
    site_dirs = [p for p in pathlib.Path(sys.prefix, "lib").glob("python*/site-packages") if p.is_dir()]
    assert len(site_dirs) == 1
    docker = pathlib.Path(shutil.which("docker") or "").resolve()
    assert docker.is_file()
    args = [
        "-I",
        "-B",
        str(root / "scripts/phase2_tunnel_host.py"),
        "--runtime-scripts",
        str(core / "scripts"),
        "--runtime-site-packages",
        str(site_dirs[0]),
        "--without-state-backends",
        "--local-owner-20q",
        "--adviser-registry",
        str(registry),
        "--adviser-registry-owner-key",
        public_key,
        "--ordinary-browser-docker",
        str(docker),
        "--ordinary-browser-seccomp",
        str(core / "containers/ordinary-browser/chromium-seccomp.json"),
        "--host",
        "127.0.0.1",
        "--port",
        "18770",
    ]
    params = StdioServerParameters(command=sys.executable, args=args, cwd=str(root), env=env)
    evidence = {
        "scope": "one signed ordinary browser session; at most two natural GETs of the exact public root",
        "dev": "DEV55",
        "external_tunnel_tested": False,
        "security_full_host_pass": False,
        "exception_approval": CURRENT_APPROVAL,
    }
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            LAST_STAGE = "initialize"
            await session.initialize()

            async def call(name, args):
                global LAST_STAGE
                LAST_STAGE = name
                return unpack_result(await session.call_tool(name, args))

            routes = await call("list_routes", {})
            scopes = [s for s in routes.get("available_discovery_scopes", []) if s.get("entry_url") == ROOT_URL]
            assert len(scopes) == 1 and scopes[0]["site_id"] == "qavanin" and scopes[0]["tools"] == ["open_site"]
            assert not routes.get("available_banks")
            issued = await call(
                "submit_question",
                {
                    "question": (
                        "صفحه اصلی عمومی سامانه ملی قوانین کشور را باز کن و "
                        "عنوان و محتوای قابل مشاهده واقعی آن را بررسی کن."
                    ),
                    "bank": "qavanin",
                },
            )
            sid, bank = issued["session_id"], issued["bank_id"]
            selected = [
                x for x in issued["inventory"]["get_sessions"] if x["session_id"] == sid and x["bank_id"] == bank
            ]
            assert len(selected) == 1
            tools = [t for t in selected[0]["tools"] if t["name"].endswith("_open_site")]
            assert len(tools) == 1 and len(selected[0]["tools"]) == 1 and len(tools[0]["accepted_arguments"]) == 1
            await call("open_get", {"session_id": sid, "bank_id": bank})
            operation_id = uuid4().hex
            submitted = await call(
                "call_get",
                {
                    "session_id": sid,
                    "bank_id": bank,
                    "tool": tools[0]["name"],
                    "arguments": tools[0]["accepted_arguments"][0],
                    "operation_id": operation_id,
                },
            )
            assert submitted["operation_id"] == operation_id
            poll = {"operation_id": operation_id, "session_id": sid, "bank_id": bank}
            deadline = min(
                time.monotonic() + 120, time.monotonic() + max(0, (expires - datetime.now(UTC)).total_seconds())
            )
            result = None
            while time.monotonic() < deadline:
                value = await call("read_operation", poll)
                if value["status"] == "completed":
                    result = value["result"]
                    break
                if value["status"] != "pending":
                    raise RuntimeError("registered operation did not complete")
                await asyncio.sleep(1)
            if result is None:
                raise RuntimeError("registered operation expired or timed out; never replay")
            data = canonical(result)
            (out / "qavanin-public-result.json").write_bytes(data)
            evidence.update(
                {
                    "public_result_sha256": hashlib.sha256(data).hexdigest(),
                    "public_result_bytes": len(data),
                    "registered_operation_result_received": True,
                    "source_content_semantic_acceptance": "requires independent review",
                }
            )
            ack = await call("read_operation", {**poll, "acknowledge": True})
            assert ack["status"] == "acknowledged"
            closed = await call("close_get", {"session_id": sid, "bank_id": bank})
            evidence["closed"] = closed
            evidence["real_requests"] = closed.get("requests", 0)
            assert closed["status"] == "closed" and closed.get("requests", 0) > 0
            (out / "qavanin-live-evidence.json").write_bytes(canonical(evidence))
            print("Actual registered request completed and settled; content requires independent review.")


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1]).resolve()
    try:
        asyncio.run(main())
    except Exception as exc:
        (out / "qavanin-live-failure.json").write_bytes(
            canonical(
                {
                    "status": "blocked_or_failed",
                    "stage": LAST_STAGE,
                    "error_type": type(exc).__name__,
                    "details": safe_exception_details(exc),
                    "external_tunnel_tested": False,
                    "security_full_host_pass": False,
                    "no_replay": True,
                    "exception_approval": CURRENT_APPROVAL,
                }
            )
        )
        raise SystemExit(
            "Scoped live validation did not reach a verified successful settlement; do not replay."
        ) from None
    finally:
        receipts = pathlib.Path.cwd() / "outputs/adviser-live-receipts.jsonl"
        if CREATED_PRIVATE and receipts.is_file():
            shutil.copyfile(receipts, out / "qavanin-host-receipts.jsonl")
        # Only the exclusive directory created by this invocation.
        if (
            CREATED_PRIVATE
            and PRIVATE is not None
            and PRIVATE.is_dir()
            and not PRIVATE.is_symlink()
            and PRIVATE.resolve() == PRIVATE
        ):
            shutil.rmtree(PRIVATE)
