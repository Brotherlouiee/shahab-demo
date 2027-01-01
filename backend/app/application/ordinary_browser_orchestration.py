"""Trusted Linux host orchestration for one scoped initial Chromium document.

No agent API, browser networking, credential export, image pulls, or Docker
socket mounted into an application container. The caller owns a real C02-bound
Host and its receipt lifecycle. In production the operator must separately
enable and verify this launcher; the public provider remains fail-closed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Event
from typing import Any

from shahab_mcp_core.ordinary_browser_native_guard import compile_native_guard
from shahab_mcp_core.ordinary_browser_policy import validate_ordinary_browser_policy

from .ordinary_browser_container_policy import (
    WORKER_SOCKET_MOUNT,
    WORKER_TMPFS_MOUNT,
    WorkerContainerPolicy,
    verify_worker_container_inspect,
)
from .ordinary_browser_gateway import GatewayDenied, GatewaySession, UnixConnectGateway
from .ordinary_browser_host_authority import ExistingHostConnectAuthority
from .ordinary_browser_host_control import HostBrowserControl, UnixBrowserControlSocket

_LOG = logging.getLogger(__name__)

_ENTRY = ("python", "-I", "-B", "-m", "shahab_mcp_core.ordinary_browser_probe_entry")


def _need(value: Any, code: str = "ordinary_browser_orchestration_unverified") -> None:
    if not value:
        raise GatewayDenied(code)


def _container_id_if_complete(path: Path) -> str | None:
    """Docker creates its cidfile before the full ID has been written.

    A missing file or lowercase hex prefix is a pending startup observation,
    not permission to inspect or dispatch. The caller polls only while its
    signed deadline and Docker process remain active. Malformed or nonregular
    files still fail closed; never inspect or remove a partial ID.
    """
    code = "ordinary_browser_container_id_invalid"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        raise GatewayDenied(code) from None
    with os.fdopen(fd, "rb") as stream:
        _need(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), code)
        raw = stream.read(66)  # exact 64 hex bytes, optional newline, excess sentinel
    complete_line = raw.endswith(b"\n")
    value = raw.removesuffix(b"\n")
    _need(len(value) <= 64 and all(c in b"0123456789abcdef" for c in value), code)
    if len(value) < 64:
        _need(not complete_line, code)
        return None
    return value.decode("ascii")


def _require_worker_exit(proc: Any, control: HostBrowserControl) -> None:
    """Data-free classification of independently observed startup/Host progress."""
    if proc.returncode == 0 and control._ready and not control._active:
        return  # unchanged acceptance boundary; projection is verified separately
    _need(control._ready, "ordinary_browser_worker_not_ready")
    _need(bool(control._seen), "ordinary_browser_worker_no_admission_event")
    _need(not control._active, "ordinary_browser_worker_admission_unsettled")
    _need(proc.returncode == 0, "ordinary_browser_worker_failed_after_event")


@dataclass(frozen=True, slots=True, repr=False)
class InitialBrowserResult:
    outcome: str
    guard_verified: bool
    isolation_sha256: str
    projection: dict[str, Any] | None


def _verified_projection(control: HostBrowserControl, value: object) -> dict[str, Any]:
    """Recompute returned bytes and bind them to one actual Host document."""
    _need(type(value) is dict and set(value) == {"data", "projection_sha256", "projection_bytes"})
    assert isinstance(value, dict)
    payload = value["data"]
    _need(
        type(payload) is dict
        and set(payload) == {"title", "public_text", "visible_link_labels", "visible_link_count", "redacted"}
        and isinstance(payload["title"], str)
        and isinstance(payload["public_text"], str)
        and bool(payload["public_text"].strip())
        and type(payload["visible_link_labels"]) is list
        and all(isinstance(x, str) for x in payload["visible_link_labels"])
        and type(payload["visible_link_count"]) is int
        and payload["visible_link_count"] >= len(payload["visible_link_labels"]) > 0
        and type(payload["redacted"]) is bool
    )
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf8")
    digest = hashlib.sha256(raw).hexdigest()
    _need(
        digest == value["projection_sha256"]
        and len(raw) == value["projection_bytes"]
        and type(value["projection_bytes"]) is int
    )
    with control._lock:
        _need(control._ready and not control._active)
        matches = [
            row
            for row in control._projections.values()
            if row["projection_sha256"] == digest
            and row["projection_bytes"] == len(raw)
            and row["visible_links"] == payload["visible_link_count"]
        ]
        _need(len(matches) == 1)
        row = matches[0]
    return dict(
        data=payload,
        projection_sha256=digest,
        projection_bytes=len(raw),
        source_url_sha256=row["url_sha256"],
        status_code=row["status"],
        decoded_bytes=row["response_bytes"],
        tls_verification="verified",
        freshness="live",
    )


class TrustedInitialBrowserOrchestrator:
    """One Host-owned, operator-local Docker Worker; no fallback provider.

    Docker is used only on the trusted Linux host, explicitly through its local
    socket. Neither Backend nor browser containers are given a Docker mount.
    Worker image, seccomp, UID, capability and resource limits are already
    signed in the exact ordinary-browser scope. No runtime pull/build.
    """

    def __init__(self, *, docker_path: Path, seccomp_path: Path):
        _need(sys.platform.startswith("linux"))
        _need(
            docker_path.is_absolute()
            and docker_path.resolve() == docker_path
            and docker_path.is_file()
            and os.access(docker_path, os.X_OK)
            and seccomp_path.is_absolute()
            and seccomp_path.resolve() == seccomp_path
            and seccomp_path.is_file()
        )
        self._docker = str(docker_path)
        self._seccomp = seccomp_path

    def _command(self, *args: str) -> list[str]:
        return [self._docker, "--host", "unix:///var/run/docker.sock", *args]

    def preflight(self, scope: dict[str, Any]) -> None:
        """Verify the locally staged immutable image without pulling or dispatch."""
        worker = scope["worker"]
        _need(os.geteuid() == worker["uid"] != 0 and os.getegid() == worker["gid"])
        _need(hashlib.sha256(self._seccomp.read_bytes()).hexdigest() == worker["seccomp_sha256"])
        remaining = datetime.fromisoformat(scope["expires_at"]).timestamp() - time.time()
        _need(remaining > 0)
        try:
            image = json.loads(
                subprocess.check_output(
                    self._command("image", "inspect", worker["image_id"]),
                    stderr=subprocess.DEVNULL,
                    timeout=remaining,
                )
            )
            _need(type(image) is list and len(image) == 1 and image[0]["Id"] == worker["image_id"])
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
            raise GatewayDenied("ordinary_browser_provider_unavailable") from None

    def run(self, *, host: Any, private: Path, core_version: str, cancelled: Event) -> InitialBrowserResult:
        try:
            return self._run(
                host=host, private=private, core_version=core_version, capture_projection=True, cancelled=cancelled
            )
        except GatewayDenied as error:
            # Only exact data-free codes, never arbitrary error text, URLs,
            # signed policy, exception arguments or worker stdout/stderr.
            known = {
                "ordinary_browser_orchestration_unverified",
                "ordinary_browser_public_dns_unverified",
                "ordinary_browser_isolation_unverified",
                "ordinary_browser_host_binding_unverified",
                "ordinary_browser_unix_gateway_unavailable",
                "ordinary_browser_control_unavailable",
                "ordinary_browser_guard_unverified",
                "ordinary_browser_scope_binding_unverified",
                "ordinary_browser_worker_seccomp_unverified",
                "ordinary_browser_worker_identity_unverified",
                "ordinary_browser_private_directory_unverified",
                "ordinary_browser_container_id_invalid",
                "ordinary_browser_operation_cancelled",
                "ordinary_browser_deadline_expired",
                "ordinary_browser_container_command_unverified",
                "ordinary_browser_socket_path_invalid",
                "ordinary_browser_initial_response_unverified",
                "ordinary_browser_worker_not_ready",
                "ordinary_browser_worker_no_admission_event",
                "ordinary_browser_worker_admission_unsettled",
                "ordinary_browser_worker_failed_after_event",
                "ordinary_browser_orchestration_unresolved",
                "ordinary_browser_gateway_denied",
            }
            reason = str(error)
            _LOG.warning("ORDINARY_BROWSER_RUN_DENIED reason=%s", reason if reason in known else "unclassified")
            raise

    def _run(
        self,
        *,
        host: Any,
        private: Path,
        core_version: str,
        capture_projection: bool,
        _fixture_connector: Any = None,
        cancelled: Event | None = None,
    ) -> InitialBrowserResult:
        # _fixture_connector is reserved for the no-network CI test. There
        # is no path from runtime/agent arguments to this parameter.
        _need(type(capture_projection) is bool and capture_projection == (_fixture_connector is None))
        scope = host.p["discovery_scope"]["ordinary_browser"]
        scope = validate_ordinary_browser_policy(
            scope, scope["initial_url"], {scope["origin"].removeprefix("https://")}
        )
        assert isinstance(scope, dict)
        _need(
            scope == host.loaded.profile.ordinary_browser and host.remaining() > 0 and not host.failure,
            "ordinary_browser_scope_binding_unverified",
        )
        worker = scope["worker"]
        digest = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        seccomp = self._seccomp.read_bytes()
        _need(
            hashlib.sha256(seccomp).hexdigest() == worker["seccomp_sha256"],
            "ordinary_browser_worker_seccomp_unverified",
        )
        _need(
            os.geteuid() == worker["uid"] != 0 and os.getegid() == worker["gid"],
            "ordinary_browser_worker_identity_unverified",
        )
        _need(
            private.is_absolute() and private.resolve() == private and private.is_dir() and not private.is_symlink(),
            "ordinary_browser_private_directory_unverified",
        )
        _need(
            private.stat().st_uid == os.geteuid() and stat.S_IMODE(private.stat().st_mode) == 0o700,
            "ordinary_browser_private_directory_unverified",
        )
        deadline = min(datetime.fromisoformat(scope["expires_at"]).timestamp(), time.time() + host.remaining())
        approved = datetime.fromisoformat(scope["approved_at"]).timestamp()
        plan = compile_native_guard(scope, verified_scope_sha256=digest)
        name = "shahab-ordinary-" + uuid.uuid4().hex

        def remaining() -> float:
            _need(cancelled is None or not cancelled.is_set(), "ordinary_browser_operation_cancelled")
            left = min(deadline - time.time(), host.remaining())
            _need(left > 0, "ordinary_browser_deadline_expired")
            return left

        if capture_projection:
            # Reconfirm the exact reviewed public IP on the actual Host;
            # Chromium receives only the pinned TLS connection, no DNS path.
            # Bound the OS resolver process by the existing signed deadline.
            try:
                addresses = json.loads(
                    subprocess.check_output(
                        [
                            sys.executable,
                            "-I",
                            "-B",
                            "-c",
                            "import json,socket,sys; print(json.dumps(sorted({r[4][0] for r in "
                            "socket.getaddrinfo(sys.argv[1],443,type=socket.SOCK_STREAM)})))",
                            scope["origin"].removeprefix("https://"),
                        ],
                        stderr=subprocess.DEVNULL,
                        timeout=remaining(),
                    )
                )
                _need(type(addresses) is list and scope["public_ip"] in addresses)
            except (OSError, subprocess.SubprocessError, ValueError):
                raise GatewayDenied("ordinary_browser_public_dns_unverified") from None

        with tempfile.TemporaryDirectory(prefix="ordinary-", dir=private) as folder:
            path = Path(folder).resolve()
            sockets = path / "sockets"
            sockets.mkdir(mode=0o700)
            cidfile = path / "worker.cid"
            # Copy only the independently verified policy bytes into this
            # private directory, avoiding mutable source-file races.
            seccomp_copy = path / "chromium-seccomp.json"
            seccomp_copy.write_bytes(seccomp)
            policy = WorkerContainerPolicy(
                name,
                digest,
                core_version,
                worker["image_id"],
                str(sockets),
                approved,
                deadline,
                worker["uid"],
                worker["gid"],
                worker["memory_bytes"],
                worker["pids_limit"],
                worker["cpu_nanos"],
                worker["tmpfs_bytes"],
                worker["shm_bytes"],
                seccomp_sha256=worker["seccomp_sha256"],
            )
            _need("," not in str(sockets), "ordinary_browser_socket_path_invalid")
            args = self._command(
                "run",
                "--pull",
                "never",
                "--rm",
                "-i",
                "--name",
                name,
                "--cidfile",
                str(cidfile),
                "--network",
                "none",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--security-opt",
                f"seccomp={seccomp_copy}",
                "--ipc",
                "private",
                "--cgroupns",
                "private",
                "--user",
                f"{policy.uid}:{policy.gid}",
                "--memory",
                str(policy.memory_bytes),
                "--memory-swap",
                str(policy.memory_bytes),
                "--pids-limit",
                str(policy.pids_limit),
                "--cpus",
                f"{policy.cpu_nanos // 1000000000}.{policy.cpu_nanos % 1000000000:09d}",
                "--shm-size",
                str(policy.shm_bytes),
                "--tmpfs",
                f"{WORKER_TMPFS_MOUNT}:rw,noexec,nosuid,nodev,size={policy.tmpfs_bytes}",
                "--label",
                f"shahab.session_id={name}",
                "--label",
                f"shahab.authority_sha256={digest}",
                "--label",
                f"shahab.core_version={core_version}",
                "--mount",
                f"type=bind,source={sockets},target={WORKER_SOCKET_MOUNT},readonly",
                policy.image_id,
                *_ENTRY,
            )
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            transport = control_endpoint = authority = None
            try:
                inspect = None
                while proc.poll() is None:
                    wait = remaining()
                    cid = _container_id_if_complete(cidfile)
                    if cid is not None:
                        try:
                            row = json.loads(
                                subprocess.check_output(
                                    self._command("inspect", cid), stderr=subprocess.DEVNULL, timeout=wait
                                )
                            )[0]
                            if row["State"]["Running"]:
                                inspect = row
                                break
                        except subprocess.CalledProcessError:
                            pass
                    time.sleep(min(0.05, wait))
                if not isinstance(inspect, dict):
                    raise GatewayDenied("ordinary_browser_isolation_unverified")
                _need(inspect["Config"]["Cmd"] == list(_ENTRY), "ordinary_browser_container_command_unverified")
                proof = verify_worker_container_inspect(inspect, policy, seccomp_profile_bytes=seccomp)
                authority = ExistingHostConnectAuthority(host=host, owner=name, scope=scope, policy=policy, proof=proof)
                gateway = GatewaySession(
                    context_id=name,
                    authority_sha256=digest,
                    worker_uid=policy.uid,
                    expires_at=deadline,
                    authority=authority,
                    transport_host=scope["origin"].removeprefix("https://"),
                    transport_public_ip=scope["public_ip"],
                )
                kwargs = {"connector": _fixture_connector} if _fixture_connector is not None else {}
                transport = UnixConnectGateway(sockets / "gateway.sock", gateway, **kwargs)
                control = HostBrowserControl(
                    authority=authority,
                    gateway=gateway,
                    native_rules_sha256=plan.rules_sha256,
                    chromium_sha256=worker["chromium_sha256"],
                )
                control_endpoint = UnixBrowserControlSocket(sockets / "control.sock", control)
                transport.start()
                control_endpoint.start()
                frame = dict(
                    context_id=name,
                    worker_uid=policy.uid,
                    host_network_namespace_inode=os.stat("/proc/self/ns/net").st_ino,
                    executable_sha256=worker["chromium_sha256"],
                    gateway_secret=gateway.worker_launch_secret(),
                    expires_at=deadline,
                    ordinary_scope=scope,
                    verified_scope_sha256=digest,
                    initial_probe=True,
                    capture_projection=capture_projection,
                )
                message: bytes | None = json.dumps(frame, separators=(",", ":")).encode() + b"\n"
                while True:
                    try:
                        stdout, _ = proc.communicate(message, timeout=min(0.25, remaining()))
                        break
                    except subprocess.TimeoutExpired:
                        # subprocess retains partial input/output; no replay of
                        # the launch frame or any source request.
                        message = None
                remaining()
                # Preserve the previous acceptance condition; distinguish
                # startup failures from missing or unresolved admission.
                _require_worker_exit(proc, control)
                result = json.loads(stdout)
                _need(result.get("guard_verified") is True, "ordinary_browser_guard_unverified")
                projection = None
                if capture_projection:
                    outcome = result.get("probe_outcome")
                    if outcome in {"interactive_blocked", "intermediary_budget_exhausted"}:
                        witness = control.diagnostic_summary()
                        expected = "interactive_blocked" if outcome == "interactive_blocked" else "intermediary"
                        _need(
                            witness["root_observation"] == expected
                            and witness["root_document"] is not None
                            and not witness["root_projection_confirmed"]
                            and "public_projection" not in result
                            and (
                                outcome != "intermediary_budget_exhausted" or witness["request_budget_remaining"] == 0
                            ),
                            "ordinary_browser_initial_response_unverified",
                        )
                    else:
                        _need(outcome == "response", "ordinary_browser_initial_response_unverified")
                        projection = _verified_projection(control, result.get("public_projection"))
                else:
                    _need(result.get("probe_outcome") == "transport_error" and "public_projection" not in result)
                return InitialBrowserResult(result["probe_outcome"], True, proof.evidence_sha256, projection)
            finally:
                # Always close every resource, even if one fails. Unresolved
                # settlement must kill acceptance, not be hidden by cleanup.
                failed = False
                if proc.poll() is None:
                    try:
                        cid = _container_id_if_complete(cidfile)
                        if cid is not None:
                            subprocess.run(
                                self._command("rm", "-f", cid),
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                timeout=5,
                                check=False,
                            )
                    except (OSError, subprocess.SubprocessError, GatewayDenied):
                        failed = True
                    finally:
                        if proc.poll() is None:
                            try:
                                proc.kill()
                                proc.wait(timeout=5)
                            except (OSError, subprocess.SubprocessError):
                                failed = True
                # Always leave one trusted, bounded witness, even when the
                # Worker times out before a usable DOM projection. No body,
                # URL, cookies, tokens, or raw Worker output is logged.
                if control is not None:
                    try:
                        _LOG.warning(
                            "ORDINARY_BROWSER_DOCUMENT_WITNESS %s",
                            json.dumps(control.diagnostic_summary(), sort_keys=True, separators=(",", ":")),
                        )
                    except Exception:
                        _LOG.warning("ORDINARY_BROWSER_DOCUMENT_WITNESS unavailable")
                for resource in (transport, control_endpoint, authority):
                    if resource is not None:
                        try:
                            resource.close()
                        except Exception:
                            failed = True
                if failed or host.failure or host.active or host.reserved:
                    host.failure = host.failure or "ordinary_browser_orchestration_unresolved"
                    raise GatewayDenied("ordinary_browser_orchestration_unresolved")
