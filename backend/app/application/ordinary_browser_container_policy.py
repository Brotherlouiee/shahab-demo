"""Verify the approved ordinary-browser Worker isolation from trusted Docker control-plane observations.

No Docker socket is mounted into a browser or Backend container; this module does
not invoke Docker or grant network authority. A trusted deployment orchestrator
must supply the actual inspect result, the immutable image identity and the
C02-derived resource policy. Never accept agent-provided inspect data.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, SupportsIndex

_HEX = re.compile(r"[a-f0-9]{64}\Z")
_IMAGE = re.compile(r"sha256:[a-f0-9]{64}\Z")
_SESSION = re.compile(r"[a-zA-Z0-9_-]+\Z")
WORKER_SOCKET_MOUNT = "/run/shahab-ordinary-browser"
# Container mount destination only; not a host temporary file or directory.
WORKER_TMPFS_MOUNT = str(PurePosixPath("/") / "tmp")


class WorkerIsolationError(ValueError):
    """Typed data-free rejection. Never report mount paths, env values or inspect JSON."""


@dataclass(frozen=True, slots=True, repr=False)
class WorkerContainerPolicy:
    session_id: str
    authority_sha256: str
    core_version: str
    image_id: str
    socket_directory: str
    approved_at: float
    expires_at: float
    uid: int
    gid: int
    memory_bytes: int
    pids_limit: int
    cpu_nanos: int
    tmpfs_bytes: int
    shm_bytes: int
    seccomp_sha256: str | None = None

    def __post_init__(self) -> None:
        if (
            not all(
                type(x) is str
                for x in (
                    self.session_id,
                    self.authority_sha256,
                    self.core_version,
                    self.image_id,
                    self.socket_directory,
                )
            )
            or not _SESSION.fullmatch(self.session_id)
            or not _HEX.fullmatch(self.authority_sha256)
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:\.dev[0-9]+)?", self.core_version)
            or not _IMAGE.fullmatch(self.image_id)
            or not isinstance(self.socket_directory, str)
            or not PurePosixPath(self.socket_directory).is_absolute()
            or self.socket_directory.startswith("//")
            or ".." in PurePosixPath(self.socket_directory).parts
            or str(PurePosixPath(self.socket_directory)) != self.socket_directory
            or self.socket_directory in {"/", "/var", "/run", WORKER_TMPFS_MOUNT, "/etc", "/home", "/root"}
            or PurePosixPath(self.socket_directory).name.endswith(".sock")
            or any(ord(c) < 33 for c in self.socket_directory)
            or not all(
                type(x) is int and x > 0
                for x in (
                    self.uid,
                    self.gid,
                    self.memory_bytes,
                    self.pids_limit,
                    self.cpu_nanos,
                    self.tmpfs_bytes,
                    self.shm_bytes,
                )
            )
            or not all(type(x) in (float, int) and math.isfinite(x) for x in (self.approved_at, self.expires_at))
            or self.approved_at >= self.expires_at
            or (
                self.seccomp_sha256 is not None
                and (type(self.seccomp_sha256) is not str or not _HEX.fullmatch(self.seccomp_sha256))
            )
        ):
            raise WorkerIsolationError("ordinary_browser_isolation_policy_invalid")


@dataclass(frozen=True, slots=True, repr=False)
class WorkerIsolationProof:
    session_id: str
    authority_sha256: str
    container_id: str
    image_id: str
    verified_at: float
    expires_at: float
    evidence_sha256: str
    network_none: bool = True
    readonly_rootfs: bool = True
    nonroot: bool = True
    capabilities_dropped: bool = True
    no_new_privileges: bool = True
    private_ipc: bool = True
    seccomp_sha256: str | None = None

    def __repr__(self) -> str:
        return "<ordinary-browser isolation proof>"

    def __reduce_ex__(self, protocol: SupportsIndex):
        raise TypeError("ordinary_browser_isolation_proof_not_serializable")

    def matches(self, policy: WorkerContainerPolicy, *, now: float) -> bool:
        return (
            self.session_id == policy.session_id
            and self.authority_sha256 == policy.authority_sha256
            and self.image_id == policy.image_id
            and self.expires_at == policy.expires_at
            and self.seccomp_sha256 == policy.seccomp_sha256
            and type(now) in (float, int)
            and math.isfinite(now)
            and policy.approved_at <= self.verified_at <= now < self.expires_at
            and all(
                v is True
                for v in (
                    self.network_none,
                    self.readonly_rootfs,
                    self.nonroot,
                    self.capabilities_dropped,
                    self.no_new_privileges,
                    self.private_ipc,
                )
            )
        )


def verify_worker_container_inspect(
    inspect: dict[str, Any],
    policy: WorkerContainerPolicy,
    *,
    now: float | None = None,
    seccomp_profile_bytes: bytes | None = None,
) -> WorkerIsolationProof:
    """Check actual orchestrator-owned docker inspect metadata; never infer from flags.

    Resource limits are explicit, signed values selected by the Host for this
    session, rather than independent fixed product caps. An inspect observation
    proves configuration at this instant, not trust of a CDP client, actual TLS
    receipt, or permission to connect to a destination. Reverify on admission
    and revoke/close when policy is no longer current.
    """
    now = time.time() if now is None else now

    def need(value: Any) -> None:
        if not value:
            raise WorkerIsolationError("ordinary_browser_isolation_unverified")

    try:
        need(type(inspect) is dict and type(policy) is WorkerContainerPolicy)
        need(type(now) in (float, int) and math.isfinite(now) and policy.approved_at <= now < policy.expires_at)
        container_id = inspect["Id"]
        need(type(container_id) is str and _HEX.fullmatch(container_id))
        need(inspect["Image"] == policy.image_id)
        state = inspect["State"]
        need(
            state["Running"] is True and state.get("Paused", False) is False and state.get("Restarting", False) is False
        )
        config, host, net = inspect["Config"], inspect["HostConfig"], inspect["NetworkSettings"]
        need(config["User"] == f"{policy.uid}:{policy.gid}")
        need(config.get("ExposedPorts") in (None, {}))
        labels = config.get("Labels") or {}
        need(labels.get("shahab.session_id") == policy.session_id)
        need(labels.get("shahab.authority_sha256") == policy.authority_sha256)
        need(labels.get("shahab.core_version") == policy.core_version)
        need(host["NetworkMode"] == "none" and host["ReadonlyRootfs"] is True and host["Privileged"] is False)
        need(host.get("CapAdd") in (None, []) and host.get("CapDrop") == ["ALL"])
        need(host["IpcMode"] == "private" and host.get("PidMode", "") in ("", "private"))
        need(host.get("UTSMode", "") in ("", "private") and host.get("CgroupnsMode", "") in ("", "private"))
        need(host.get("UsernsMode", "") != "host")
        opts = host.get("SecurityOpt")
        if policy.seccomp_sha256 is None:
            need(seccomp_profile_bytes is None and opts in (["no-new-privileges"], ["no-new-privileges:true"]))
        else:
            if type(seccomp_profile_bytes) is not bytes:
                raise WorkerIsolationError("ordinary_browser_isolation_unverified")
            need(hashlib.sha256(seccomp_profile_bytes).hexdigest() == policy.seccomp_sha256)
            # Docker serializes the file as compact JSON in actual inspect;
            # verify the canonical structured policy rather than trusting a path.
            need(type(opts) is list and len(opts) == 2 and all(type(x) is str for x in opts))
            need(sum(x in ("no-new-privileges", "no-new-privileges:true") for x in opts) == 1)
            seccomp = [x.removeprefix("seccomp=") for x in opts if x.startswith("seccomp=")]
            need(len(seccomp) == 1 and seccomp[0].startswith("{"))
            need(json.loads(seccomp[0]) == json.loads(seccomp_profile_bytes))
        need(host.get("PortBindings") in (None, {}) and host.get("PublishAllPorts", False) is False)
        need(host.get("Devices") in (None, []) and host.get("DeviceRequests") in (None, []))
        need(host.get("ExtraHosts") in (None, []) and host.get("Links") in (None, []))
        need(host.get("VolumesFrom") in (None, []))
        need(host.get("RestartPolicy", {}).get("Name") == "no")
        need(host.get("AutoRemove") is True)
        need(host.get("Memory") == policy.memory_bytes and host.get("MemorySwap") == policy.memory_bytes)
        need(host.get("PidsLimit") == policy.pids_limit and host.get("NanoCpus") == policy.cpu_nanos)
        need(host.get("ShmSize") == policy.shm_bytes)
        need(host.get("Tmpfs") == {WORKER_TMPFS_MOUNT: f"rw,noexec,nosuid,nodev,size={policy.tmpfs_bytes}"})
        networks = net["Networks"]
        need(type(networks) is dict and set(networks) <= {"none"})
        for network in networks.values():
            need(not any(network.get(k) for k in ("IPAddress", "GlobalIPv6Address", "Gateway", "IPv6Gateway")))
        need(net.get("Ports") in (None, {}))
        mounts = inspect["Mounts"]
        need(type(mounts) is list)
        bind_mounts = [m for m in mounts if m.get("Type") == "bind"]
        tmpfs_mounts = [m for m in mounts if m.get("Type") == "tmpfs"]
        need(len(bind_mounts) == 1 and len(tmpfs_mounts) <= 1 and len(mounts) == len(bind_mounts) + len(tmpfs_mounts))
        for tmpfs in tmpfs_mounts:
            need(tmpfs.get("Destination") == WORKER_TMPFS_MOUNT and not tmpfs.get("Source") and tmpfs.get("RW") is True)
        mount = bind_mounts[0]
        need(mount.get("Type") == "bind" and mount.get("Source") == policy.socket_directory)
        need(mount.get("Destination") == WORKER_SOCKET_MOUNT and mount.get("RW") is False)
        need(mount.get("Propagation") in ("rprivate", "private"))
        # DNS, arbitrary capabilities, host namespaces, privileged mounts and
        # Docker control socket are not allowed as alternative access paths.
        need(host.get("Dns") in (None, []) and host.get("DnsSearch") in (None, []))
        observation = {
            "schema": "shahab-ordinary-worker-isolation-v1",
            "session": policy.session_id,
            "authority": policy.authority_sha256,
            "container": container_id,
            "image": policy.image_id,
            "network": "none",
            "uid": policy.uid,
            "gid": policy.gid,
            "rootfs_readonly": True,
            "cap_drop": ["ALL"],
            "no_new_privileges": True,
            "seccomp_sha256": policy.seccomp_sha256,
            "ipc": "private",
            "resources": [
                policy.memory_bytes,
                policy.pids_limit,
                policy.cpu_nanos,
                policy.tmpfs_bytes,
                policy.shm_bytes,
            ],
        }
        witness = hashlib.sha256(json.dumps(observation, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return WorkerIsolationProof(
            policy.session_id,
            policy.authority_sha256,
            container_id,
            policy.image_id,
            now,
            policy.expires_at,
            witness,
            seccomp_sha256=policy.seccomp_sha256,
        )
    except WorkerIsolationError:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError) as exc:
        raise WorkerIsolationError("ordinary_browser_isolation_unverified") from exc
