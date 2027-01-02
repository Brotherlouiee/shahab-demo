"""CI-only real OCI isolation smoke for the ordinary browser Worker substrate.

This exercises the actual pinned Linux runtime with network=none and Unix socket
connectivity. It is not Qavanin acceptance or a Chromium/Host provider test.
All values are bounded synthetic fixture authority, not production limits.
"""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.application.ordinary_browser_container_policy import (  # noqa: E402
    WORKER_TMPFS_MOUNT,
    WorkerContainerPolicy,
    verify_worker_container_inspect,
)

BASE = "python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2"


def run(*args: str) -> str:
    result = subprocess.run(["docker", *args], check=True, capture_output=True, text=True, timeout=120)
    return result.stdout.strip()


def main() -> None:
    run("pull", BASE)
    image = run("image", "inspect", BASE, "--format", "{{.Id}}")
    if not image.startswith("sha256:"):
        raise RuntimeError("unexpected pinned image identity")
    with tempfile.TemporaryDirectory(prefix="shahab-oci-proof-") as temp:
        socket_dir = Path(temp) / "private-uds"
        socket_dir.mkdir(mode=0o700)
        now = time.time()
        p = WorkerContainerPolicy(
            "ci-ordinary-worker",
            "a" * 64,
            "0.2.7.dev48",
            image,
            str(socket_dir),
            now - 1,
            now + 120,
            10001,
            10001,
            268435456,
            64,
            1000000000,
            67108864,
            67108864,
        )
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            socket_path = socket_dir / "gateway.sock"
            server.bind(str(socket_path))
            os.chmod(socket_path, 0o600)
            # Docker bind source is a CI-owned ephemeral directory. Give the
            # exact nonroot worker UID access; never world-writable.
            subprocess.run(
                ["sudo", "--", "chown", f"{p.uid}:{p.gid}", str(socket_path), str(socket_dir)], check=True, timeout=10
            )
            server.listen(1)
            server.settimeout(30)
            result: list[bool] = []

            def fixture_gateway() -> None:
                try:
                    with server.accept()[0] as conn:
                        conn.settimeout(10)
                        peer_uid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
                        assert peer_uid == p.uid
                        data = conn.recv(64)
                        result.append(data == b"ordinary-worker-ci")
                        conn.sendall(b"verified")
                except OSError:
                    result.append(False)

            thread = threading.Thread(target=fixture_gateway, daemon=True)
            thread.start()
            cid = run(
                "run",
                "-d",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--ipc",
                "private",
                "--cgroupns",
                "private",
                "--user",
                f"{p.uid}:{p.gid}",
                "--memory",
                str(p.memory_bytes),
                "--memory-swap",
                str(p.memory_bytes),
                "--pids-limit",
                str(p.pids_limit),
                "--cpus",
                "1",
                "--shm-size",
                str(p.shm_bytes),
                "--tmpfs",
                f"{WORKER_TMPFS_MOUNT}:rw,noexec,nosuid,nodev,size={p.tmpfs_bytes}",
                "--mount",
                f"type=bind,src={socket_dir},dst=/run/shahab-ordinary-browser,readonly",
                "--label",
                f"shahab.session_id={p.session_id}",
                "--label",
                f"shahab.authority_sha256={p.authority_sha256}",
                "--label",
                f"shahab.core_version={p.core_version}",
                BASE,
                "python",
                "-I",
                "-B",
                "-c",
                "import time; time.sleep(100)",
            )
            try:
                actual = json.loads(run("container", "inspect", cid))[0]
                proof = verify_worker_container_inspect(actual, p)
                assert proof.matches(p, now=time.time())
                probe = """import os, socket
assert os.getuid() == 10001
status = dict(line.split(':',1) for line in open('/proc/self/status') if ':' in line)
assert int(status['CapEff'].strip(),16) == 0 and status['NoNewPrivs'].strip() == '1'
assert {line.split(':',1)[0].strip() for line in open('/proc/net/dev') if ':' in line} == {'lo'}
assert os.statvfs('/').f_flag & os.ST_RDONLY
assert os.statvfs('/run/shahab-ordinary-browser').f_flag & os.ST_RDONLY
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
    s.settimeout(5)
    s.connect('/run/shahab-ordinary-browser/gateway.sock')
    s.sendall(b'ordinary-worker-ci')
    assert s.recv(64) == b'verified'
with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
    s.settimeout(1)
    try:
        s.connect(('203.0.113.1',443))
    except OSError:
        pass
    else:
        raise AssertionError('unexpected direct network connectivity')
print('real network-none worker: direct TCP denied; UDS allowed; nonroot/readonly/no capabilities verified')
"""
                print(run("exec", cid, "python", "-I", "-B", "-c", probe), flush=True)
                thread.join(timeout=10)
                assert result == [True]
                print("actual OCI isolation evidence", proof.evidence_sha256, flush=True)
            finally:
                # The exact CI-owned ephemeral container is the only target.
                subprocess.run(["docker", "stop", "--time", "2", cid], check=False, timeout=15, capture_output=True)
                thread.join(timeout=1)
                # Restore ownership of exactly our fixture directory/socket to
                # the CI runner before TemporaryDirectory cleanup.
                subprocess.run(
                    ["sudo", "--", "chown", f"{os.getuid()}:{os.getgid()}", str(socket_dir), str(socket_path)],
                    check=True,
                    timeout=10,
                )


if __name__ == "__main__":
    main()
