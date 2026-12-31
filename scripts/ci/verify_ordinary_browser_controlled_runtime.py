"""Actual Chromium Worker → private UDS → existing Host → lease fixture.

Run ONLY in the ephemeral Linux CI runner. The source connector deliberately
never creates an external socket, even if scope/lease is valid. This proves real
predispatch admission and refusal/settlement, not source content or positive
external peer. Container image is the exact canonical Core candidate.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from shahab_mcp_core.ordinary_browser_native_guard import compile_native_guard  # noqa: E402

from backend.app.application.ordinary_browser_container_policy import (  # noqa: E402
    WORKER_SOCKET_MOUNT,
    WORKER_TMPFS_MOUNT,
    WorkerContainerPolicy,
    verify_worker_container_inspect,
)
from backend.app.application.ordinary_browser_gateway import GatewayDenied, GatewaySession, UnixConnectGateway  # noqa: E402
from backend.app.application.ordinary_browser_host_authority import ExistingHostConnectAuthority  # noqa: E402
from backend.app.application.ordinary_browser_host_control import HostBrowserControl, UnixBrowserControlSocket  # noqa: E402


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def timestamp(value):
    return datetime.fromtimestamp(value, UTC).isoformat()


def main():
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
    digest = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    plan = compile_native_guard(scope, verified_scope_sha256=digest)
    name = "shahab-control-fixture-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix="shahab-real-control-") as folder:
        path = Path(folder).resolve()
        sockets = path / "sockets"
        sockets.mkdir(mode=0o700)
        version = tomllib.loads((core / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        manifest = json.loads((core / "reports/POST-READ-UNIFIED" / f"wheel-{version}-manifest.json").read_bytes())
        assert manifest["version"] == version
        p = WorkerContainerPolicy(
            name,
            digest,
            version,
            image_id,
            str(sockets),
            now - 1,
            expires,
            uid,
            gid,
            1073741824,
            256,
            2000000000,
            268435456,
            134217728,
            seccomp_sha256=seccomp_sha,
        )
        cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--name",
            name,
            *common,
            "--label",
            f"shahab.session_id={name}",
            "--label",
            f"shahab.authority_sha256={digest}",
            "--label",
            f"shahab.core_version={version}",
            "--mount",
            f"type=bind,source={sockets},target={WORKER_SOCKET_MOUNT},readonly",
            image,
            "python",
            "-I",
            "-B",
            "-m",
            "shahab_mcp_core.ordinary_browser_probe_entry",
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        transport = control_endpoint = auth = host = None
        attempts = []
        lock = threading.Lock()
        try:
            inspect = None
            while time.time() < expires and proc.poll() is None:
                try:
                    data = json.loads(docker("inspect", name))[0]
                    if data["State"]["Running"]:
                        inspect = data
                        break
                except (subprocess.CalledProcessError, IndexError, ValueError):
                    pass
                time.sleep(0.1)
            assert inspect is not None, "fixture Worker did not start"
            proof = verify_worker_container_inspect(inspect, p, seccomp_profile_bytes=seccomp_raw)
            host = h.Host(
                dict(
                    version=1,
                    mode="live",
                    bank_id="legal-control-fixture",
                    run_id="real-worker-control",
                    seconds=120,
                    expires=timestamp(expires),
                    discovery_scope={"ordinary_browser": scope},
                    response_bytes=65536,
                    total_bytes=131072,
                    requests=2,
                    seeds=[origin + "/"],
                ),
                path / "audit.jsonl",
                120,
                loaded=SimpleNamespace(profile=SimpleNamespace(ordinary_browser=scope)),
            )
            auth = ExistingHostConnectAuthority(host=host, owner="fixture", scope=scope, policy=p, proof=proof)
            gateway = GatewaySession(
                context_id=name,
                authority_sha256=digest,
                worker_uid=uid,
                expires_at=expires,
                authority=auth,
                transport_host="public.example.com",
                transport_public_ip="8.8.8.8",
            )

            def refuse_source(ip, timeout, on_open):
                # Intentional, data-free fixture. Never call socket/connect.
                with lock:
                    attempts.append(ip)
                raise GatewayDenied("fixture_source_intentionally_unavailable")

            transport = UnixConnectGateway(sockets / "gateway.sock", gateway, connector=refuse_source)
            control = HostBrowserControl(
                authority=auth, gateway=gateway, native_rules_sha256=plan.rules_sha256, chromium_sha256=browser_sha
            )
            control_endpoint = UnixBrowserControlSocket(sockets / "control.sock", control)
            transport.start()
            control_endpoint.start()
            frame = dict(
                context_id=name,
                worker_uid=uid,
                host_network_namespace_inode=os.stat("/proc/self/ns/net").st_ino,
                executable_sha256=browser_sha,
                gateway_secret=gateway.worker_launch_secret(),
                expires_at=expires,
                ordinary_scope=scope,
                verified_scope_sha256=digest,
                initial_probe=True,
            )
            stdout, _ = proc.communicate(
                json.dumps(frame, separators=(",", ":")).encode() + b"\n", timeout=max(0.1, expires - time.time())
            )
            print("Actual Worker data-free result:", stdout.decode("utf8", "replace")[:400])
            with lock:
                count = len(attempts)
            print(
                "Controlled runtime witness:",
                dict(
                    admitted=host.requests,
                    http_used=host.used,
                    http_reserved=host.reserved,
                    actual_gateway_attempts=count,
                    guard_ready=control._ready,
                ),
            )
            assert proc.returncode == 0 and control._ready
            assert count == 1 and attempts == ["8.8.8.8"], (
                "expected one real Host-admitted connector attempt (refusal fixture)"
            )
            assert host.requests == 1 and host.used == 0 and host.reserved == 0, "actual HTTP grant not settled"
            assert host.ordinary_browser_bindings["fixture"]["wire_used"] == 0
        finally:
            if proc.poll() is None:
                subprocess.run(["docker", "stop", name], capture_output=True, check=False)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            if transport is not None:
                transport.close()
            if control_endpoint is not None:
                control_endpoint.close()
            if auth is not None:
                auth.close()
            if host is not None:
                host.close()
        assert host is not None and not host.failure
        assert host.ordinary_browser_bindings["fixture"]["wire_reserved"] == 0
    print("Actual combined Chromium Worker → existing Host → blocked fixture transport PASS")


if __name__ == "__main__":
    main()
