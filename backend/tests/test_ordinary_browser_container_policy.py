from __future__ import annotations

import copy
import unittest
from dataclasses import replace

from backend.app.application.ordinary_browser_container_policy import (
    WorkerContainerPolicy,
    WorkerIsolationError,
    verify_worker_container_inspect,
)


def policy():
    return WorkerContainerPolicy(
        "session-test",
        "a" * 64,
        "0.2.7.dev48",
        "sha256:" + "b" * 64,
        "/var/lib/shahab/browser/s1",
        100,
        200,
        10001,
        10001,
        536870912,
        128,
        1000000000,
        67108864,
        67108864,
    )


def fixture():
    p = policy()
    return {
        "Id": "c" * 64,
        "Image": p.image_id,
        "State": {"Running": True, "Paused": False, "Restarting": False},
        "Config": {
            "User": "10001:10001",
            "ExposedPorts": None,
            "Labels": {
                "shahab.session_id": p.session_id,
                "shahab.authority_sha256": p.authority_sha256,
                "shahab.core_version": p.core_version,
            },
        },
        "HostConfig": {
            "NetworkMode": "none",
            "ReadonlyRootfs": True,
            "Privileged": False,
            "CapAdd": None,
            "CapDrop": ["ALL"],
            "IpcMode": "private",
            "PidMode": "",
            "UTSMode": "",
            "CgroupnsMode": "private",
            "UsernsMode": "",
            "SecurityOpt": ["no-new-privileges"],
            "PortBindings": {},
            "PublishAllPorts": False,
            "Devices": [],
            "DeviceRequests": None,
            "ExtraHosts": [],
            "Links": None,
            "VolumesFrom": None,
            "RestartPolicy": {"Name": "no"},
            "AutoRemove": True,
            "Memory": p.memory_bytes,
            "MemorySwap": p.memory_bytes,
            "PidsLimit": p.pids_limit,
            "NanoCpus": p.cpu_nanos,
            "ShmSize": p.shm_bytes,
            "Tmpfs": {"/tmp": f"rw,noexec,nosuid,nodev,size={p.tmpfs_bytes}"},
            "Dns": [],
            "DnsSearch": [],
        },
        "NetworkSettings": {
            "Networks": {"none": {"IPAddress": "", "Gateway": "", "GlobalIPv6Address": ""}},
            "Ports": {},
        },
        "Mounts": [
            {
                "Type": "bind",
                "Source": p.socket_directory,
                "Destination": "/run/shahab-ordinary-browser",
                "RW": False,
                "Propagation": "rprivate",
            }
        ],
    }


class WorkerIsolationTests(unittest.TestCase):
    def test_exact_inspect_and_lifetime(self):
        p = policy()
        proof = verify_worker_container_inspect(fixture(), p, now=110)
        self.assertTrue(proof.matches(p, now=120))
        self.assertFalse(proof.matches(p, now=200))
        self.assertFalse(proof.matches(replace(p, session_id="other"), now=120))
        with self.assertRaisesRegex(WorkerIsolationError, "ordinary_browser_isolation_unverified"):
            verify_worker_container_inspect(fixture(), p, now=201)

    def test_no_network_no_privilege_no_extra_mount_no_resource_drift(self):
        changes = (
            ("HostConfig", "NetworkMode", "bridge"),
            ("HostConfig", "ReadonlyRootfs", False),
            ("HostConfig", "Privileged", True),
            ("HostConfig", "CapAdd", ["SYS_ADMIN"]),
            ("HostConfig", "CapDrop", []),
            ("HostConfig", "SecurityOpt", ["seccomp=unconfined"]),
            ("HostConfig", "IpcMode", "host"),
            ("HostConfig", "PortBindings", {"9222/tcp": [{"HostPort": "9222"}]}),
            ("HostConfig", "Memory", 0),
            ("HostConfig", "PidsLimit", -1),
            ("HostConfig", "Tmpfs", {"/tmp": "rw"}),
            ("HostConfig", "AutoRemove", False),
            ("Config", "User", "0:0"),
            ("Config", "Labels", {}),
            ("NetworkSettings", "Networks", {"bridge": {"IPAddress": "172.17.0.2"}}),
        )
        for section, key, bad in changes:
            with self.subTest(key=key):
                data = fixture()
                data[section][key] = bad
                with self.assertRaises(WorkerIsolationError):
                    verify_worker_container_inspect(data, policy(), now=110)
        for mutation in ("extra", "writable", "docker_sock"):
            data = fixture()
            if mutation == "extra":
                data["Mounts"].append(copy.deepcopy(data["Mounts"][0]))
            elif mutation == "writable":
                data["Mounts"][0]["RW"] = True
            else:
                data["Mounts"][0]["Source"] = "/var/run/docker.sock"
            with self.assertRaises(WorkerIsolationError):
                verify_worker_container_inspect(data, policy(), now=110)

    def test_exact_signed_seccomp_file_and_actual_inspect(self):
        import hashlib

        raw = b'{"defaultAction":"SCMP_ACT_ERRNO","syscalls":[]}'
        p = replace(policy(), seccomp_sha256=hashlib.sha256(raw).hexdigest())
        data = fixture()
        data["HostConfig"]["SecurityOpt"] = ["no-new-privileges", "seccomp=" + raw.decode()]
        proof = verify_worker_container_inspect(data, p, now=110, seccomp_profile_bytes=raw)
        self.assertTrue(proof.matches(p, now=120))
        self.assertFalse(proof.matches(replace(p, seccomp_sha256=None), now=120))
        for mutation in (None, b"{}"):
            with self.assertRaises(WorkerIsolationError):
                verify_worker_container_inspect(data, p, now=110, seccomp_profile_bytes=mutation)
        data["HostConfig"]["SecurityOpt"] = ["no-new-privileges", "seccomp=unconfined"]
        with self.assertRaises(WorkerIsolationError):
            verify_worker_container_inspect(data, p, now=110, seccomp_profile_bytes=raw)

    def test_no_inspect_no_proof_and_cross_context_rejected(self):
        for data in ({}, {"Id": "c" * 64}, None):
            with self.assertRaises(WorkerIsolationError):
                verify_worker_container_inspect(data, policy(), now=110)
        with self.assertRaises(WorkerIsolationError):
            verify_worker_container_inspect(fixture(), replace(policy(), image_id="sha256:" + "d" * 64), now=110)


if __name__ == "__main__":
    unittest.main()
