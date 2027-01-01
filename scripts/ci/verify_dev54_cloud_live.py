"""DEV58 development diagnostic; no current live authorization, using actual local stdio MCP.

Never invent a grant, bypass the Host publisher, use a fixture connector, or
restart the owner's tunnel. The existing signed registry and local owner
development path perform all actual admission, accounting and settlement.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

OWNER_KEY_SHA = "ffd9966302c5786bcaffc3ecb0ac1367f2d4e7883a4db3fda07f2d45e032adce"
ROOT_URL = "https://qavanin.ir/"
CORE_HEAD = "1e39b64a4bdabdcb9330b05d6cbc7c9193dc9c53"
WORKER_IMAGE = "sha256:c4c794264549d1a6f666b58a86d4e22fc3b41471fd88625dfeeef8f79aecbfed"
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
    "version": "0.2.7.dev58",
    "wheel": "6f06ce1238c066a324bac8257e429dd11d34060f69a3afd174e952719694dd52",
    "manifest": "ee1aef1206275f70a69475f1714d0218446a106d2b3aa3be14501f5b48e4799b",
    "lock": "5c4b1b0bca2e319ee84d6226dcb80c34e13abc711d534ebdfee3fc33867e1ff3",
}
PRIVATE: pathlib.Path | None = None
CREATED_PRIVATE = False
LAST_STAGE = "before_signed_preflight"
FULL_HOST_PASS = False

# Imported from the same directory even when Python runs with -I.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import navigator_host_qualification as qualification  # noqa: E402
from navigator_execution_context import ExecutionContext, verify_explicit_local_mode  # noqa: E402


def private_directory_for_run(run_id: str) -> pathlib.Path:
    """Existing approved root; a unique exact child per run, never reused."""
    return ExecutionContext.hosted({"GITHUB_RUN_ID": run_id, "GITHUB_RUN_ATTEMPT": "2"}).private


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


def git_head(root: pathlib.Path) -> str:
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True, timeout=30).strip()
    if subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"], text=True, timeout=30
    ).strip():
        raise ValueError("tracked checkout has changes")
    return head


def current_code_binding(execution: ExecutionContext) -> dict:
    root = pathlib.Path.cwd().resolve()
    core = pathlib.Path(os.environ["SHAHAB_CI_CORE_ROOT"]).resolve(strict=True)
    if git_head(core) != CORE_HEAD:
        raise ValueError("unexpected Core head")
    sys.path[:0] = [str(root), str(core / "scripts")]
    import unified_local_runtime as runtime
    from run_post_candidate import verify

    from scripts.phase2_tunnel_host import _backend_app_digest

    verify(**ARTIFACT)
    return {
        "backend_head": git_head(root),
        "backend_app_sha256": _backend_app_digest(),
        "code": runtime.code_pins(),
        "execution_id": execution.binding,
        "private_directory": str(execution.private),
        "seccomp_sha256": hashlib.sha256(
            (core / "containers/ordinary-browser/chromium-seccomp.json").read_bytes()
        ).hexdigest(),
    }


def live_worker_binary() -> str:
    docker = ["docker", "--host", "unix:///var/run/docker.sock"]
    inspected = subprocess.check_output(
        [*docker, "image", "inspect", "--format", "{{.Id}}", WORKER_IMAGE], text=True, timeout=30
    ).strip()
    if inspected != WORKER_IMAGE:
        raise ValueError("loaded Worker image changed")
    result = subprocess.check_output(
        [
            *docker,
            "run",
            "--rm",
            "--pull",
            "never",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            "10001:10001",
            WORKER_IMAGE,
            "sh",
            "-c",
            "sha256sum -c /opt/shahab/browser-binary.sha256 >&2 && cat /opt/shahab/browser-binary.sha256",
        ],
        text=True,
        timeout=60,
    ).split()
    if len(result) != 2 or result[1] != "/usr/lib64/chromium-browser/chromium-browser":
        raise ValueError("Worker binary evidence missing")
    return result[0]


def prepare_local_bindings(out: pathlib.Path, execution: ExecutionContext) -> None:
    """No registry, DNS, C02, source I/O, or environment modification."""
    if execution.mode != "local" or execution.private.exists():
        raise ValueError("fresh local execution required")
    if not sys.flags.isolated or not __debug__:
        raise ValueError("isolated non-optimized Python required")
    host = qualification.verify_evidence_directory(out, current_identity=qualification.capture())
    if host["full_host_security_pass"] is not True:
        raise ValueError("full Host security gate blocked")
    worker = qualification.verify_worker_evidence(out / "worker", WORKER_IMAGE, actual_binary=live_worker_binary())
    code = current_code_binding(execution)
    # The exact data can now be reviewed and bound into a future signed C02.
    # No historical signature, exception, private key or source traffic involved.
    path = out / "host-code-binding.json"
    data = {
        **code,
        "host_identity_sha256": host["host_identity_sha256"],
        "host_security_evidence_sha256": host["security_evidence_sha256"],
        **worker,
    }
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(canonical(data))
    print("Local binding prepared for review only; no live authority granted.")


def prepare(out: pathlib.Path, execution: ExecutionContext):
    """Require the owner's exact short-lived signature and this exact single job."""
    if not __debug__:
        raise RuntimeError("optimized Python is forbidden for signed validation")
    if ACTIVE_APPROVAL is None or ACTIVE_REVISION is None:
        raise RuntimeError("all historical live approvals retired; qualification only")
    key_name = (
        "SHAHAB_DEV54_CLOUD_LIVE_ENVELOPE" if execution.mode == "github" else "SHAHAB_NAVIGATOR_LOCAL_LIVE_ENVELOPE"
    )
    raw = os.environ.pop(key_name, "")
    if not raw:
        raise RuntimeError("no signed development authority")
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
        "execution_mode",
    }
    assert (
        isinstance(bundle["approval_ref"], str)
        and bundle["approval_ref"].startswith("Sentinel_")
        and bundle["approval_ref"] not in RETIRED_APPROVALS
        and bundle["approval_ref"] == ACTIVE_APPROVAL
    )
    assert bundle["revision"] == ACTIVE_REVISION
    execution.verify_bundle(bundle)
    actual_head = git_head(pathlib.Path.cwd())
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
    expected_private = execution.private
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
    observed_identity = qualification.read_json(out / "navigator-host-identity.json")
    report = qualification.verify_evidence_directory(out, current_identity=qualification.capture())
    assert report["full_host_security_pass"] is True
    worker = qualification.verify_worker_evidence(out / "worker", WORKER_IMAGE, actual_binary=live_worker_binary())
    execution.verify_signed_assessment(
        row["assessment"]["evaluation_basis"],
        backend_head=actual_head,
        identity=observed_identity["identity_sha256"],
        evidence=report["security_evidence_sha256"],
        worker_evidence=worker["worker_security_evidence_sha256"],
    )
    global FULL_HOST_PASS
    FULL_HOST_PASS = True
    current = current_code_binding(execution)
    observed = qualification.read_json(out / "host-code-binding.json")
    assert observed == {
        **current,
        "host_identity_sha256": report["host_identity_sha256"],
        "host_security_evidence_sha256": report["security_evidence_sha256"],
        **worker,
    }
    assert row["code"] == current["code"] and row["backend_app_sha256"] == current["backend_app_sha256"]
    assert scope["worker"]["uid"] == os.geteuid() and scope["worker"]["gid"] == os.getegid()
    assert scope["worker"]["seccomp_sha256"] == current["seccomp_sha256"]
    assert scope["worker"]["image_id"] == WORKER_IMAGE
    assert scope["worker"]["chromium_sha256"] == worker["chromium_sha256"]
    # Source DNS is evaluated only after a new signed, exact and clean grant.
    addresses = {entry[4][0] for entry in socket.getaddrinfo("qavanin.ir", 443, type=socket.SOCK_STREAM)}
    assert addresses and all(ipaddress.ip_address(a).is_global for a in addresses)
    assert scope["public_ip"] in addresses
    assert datetime.now(UTC) < expires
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


async def main(out: pathlib.Path, execution: ExecutionContext):
    global LAST_STAGE
    registry, public_key, expires = prepare(out, execution)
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
        "dev": "DEV58",
        "external_tunnel_tested": False,
        "security_full_host_pass": FULL_HOST_PASS,
        "approval_ref": CURRENT_APPROVAL,
        "execution_id": execution.binding,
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument("--local-run-id")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve(strict=True)
    if args.local_run_id is not None:
        verify_explicit_local_mode()
        execution = ExecutionContext.local(args.local_run_id)
    else:
        execution = ExecutionContext.hosted(os.environ)
    if args.prepare_only:
        prepare_local_bindings(out, execution)
        raise SystemExit(0)
    try:
        asyncio.run(main(out, execution))
    except Exception as exc:
        (out / "qavanin-live-failure.json").write_bytes(
            canonical(
                {
                    "status": "blocked_or_failed",
                    "stage": LAST_STAGE,
                    "error_type": type(exc).__name__,
                    "details": safe_exception_details(exc),
                    "external_tunnel_tested": False,
                    "security_full_host_pass": FULL_HOST_PASS,
                    "no_replay": True,
                    "approval_ref": CURRENT_APPROVAL,
                    "execution_id": execution.binding,
                }
            )
        )
        raise SystemExit(
            "Scoped live validation did not reach a verified successful settlement; do not replay."
        ) from None
    finally:
        # Do not export the existing local runtime's historical receipt log.
        # Receipt output remains at the canonical Host location for separately
        # authorized per-session extraction and adjudication.
        # Only the exclusive directory created by this invocation.
        if (
            CREATED_PRIVATE
            and PRIVATE is not None
            and PRIVATE.is_dir()
            and not PRIVATE.is_symlink()
            and PRIVATE.resolve() == PRIVATE
        ):
            # Keep a non-secret consume marker, including after failure. The
            # signed private path cannot be reused while the marker remains.
            for child in PRIVATE.iterdir():
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            (PRIVATE / "consumed").write_text("no replay\n", encoding="utf-8")
