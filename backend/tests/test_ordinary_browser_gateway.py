"""Offline Host CONNECT authority and Linux Unix-socket denial checks."""

import json
import os
import socket
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from backend.app.application.ordinary_browser_gateway import (
    ConnectAdmission,
    GatewayDenied,
    GatewaySession,
    UnixConnectGateway,
)


class FixtureAuthority:
    """Synthetic ledger, no C02 or network authority."""

    def __init__(self):
        self.reserved = []
        self.settled = []
        self.connected = []
        self.deny = False

    def reserve_connect(self, request):
        if self.deny:
            raise GatewayDenied()
        reservation = object()
        self.reserved.append((request, reservation))
        return reservation

    def record_connected(self, reservation, *, actual_ip):
        self.connected.append((reservation, actual_ip))

    def settle_connect(self, reservation, **result):
        self.settled.append((reservation, result))


class ExistingHostAuthorityAdapterTests(unittest.TestCase):
    def test_no_standalone_authority_and_exact_binding(self):
        import hashlib
        from unittest.mock import Mock

        from backend.app.application.ordinary_browser_container_policy import verify_worker_container_inspect
        from backend.app.application.ordinary_browser_host_authority import ExistingHostConnectAuthority
        from backend.tests.test_ordinary_browser_container_policy import fixture, policy

        p = policy()
        raw = b'{"defaultAction":"SCMP_ACT_ERRNO","syscalls":[]}'
        sec = hashlib.sha256(raw).hexdigest()
        scope = dict(
            origin="https://public.example.com",
            public_ip="8.8.8.8",
            expires_at="1970-01-01T00:03:20+00:00",
            worker=dict(
                image_id=p.image_id,
                uid=p.uid,
                gid=p.gid,
                seccomp_sha256=sec,
                memory_bytes=p.memory_bytes,
                pids_limit=p.pids_limit,
                cpu_nanos=p.cpu_nanos,
                tmpfs_bytes=p.tmpfs_bytes,
                shm_bytes=p.shm_bytes,
            ),
        )
        digest = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        p = replace(p, authority_sha256=digest, seccomp_sha256=sec)
        data = fixture()
        data["Config"]["Labels"]["shahab.authority_sha256"] = digest
        data["HostConfig"]["SecurityOpt"] = ["no-new-privileges", "seccomp=" + raw.decode()]
        proof = verify_worker_container_inspect(data, p, now=110, seccomp_profile_bytes=raw)
        host = Mock()
        host.bind_ordinary_browser.return_value = False
        with self.assertRaises(GatewayDenied):
            ExistingHostConnectAuthority(
                host=host, owner="fixture", scope=scope, policy=p, proof=proof, clock=lambda: 120
            )
        host.bind_ordinary_browser.return_value = True
        from threading import RLock

        host.lock = RLock()
        host.p = {"bank_id": "legal", "response_bytes": 1000, "total_bytes": 1500}
        host.used = 700
        host.reserved = 50
        host.remaining.return_value = 20
        host.prepare_ordinary_browser_request.return_value = True
        host.handle.return_value = "actual-http-token"
        host.ordinary_browser_bindings = {"fixture": {"peer_proven": True}}
        adapter = ExistingHostConnectAuthority(
            host=host, owner="fixture", scope=scope, policy=p, proof=proof, clock=lambda: 120
        )
        with self.assertRaises(GatewayDenied):
            adapter.admit_http(
                request_id="write",
                url="https://public.example.com/",
                method="POST",
                resource_type="Document",
                has_post_data=True,
            )
        http_grant = adapter.admit_http(
            request_id="event",
            url="https://public.example.com/",
            method="GET",
            resource_type="Document",
            has_post_data=False,
        )
        reserve_call = host.handle.call_args
        self.assertEqual(reserve_call.args[2]["max_response_bytes"], 750)
        self.assertEqual(
            reserve_call.kwargs["catalog_context"], ("site_ordinary_browser", "legal", p.session_id, "event")
        )
        adapter.record_http_decoded(http_grant, sequence=1, count=20)
        request = ConnectAdmission(p.session_id, digest, "event", "public.example.com", "8.8.8.8", 130, 200)
        host.reserve_ordinary_wire.return_value = None
        with self.assertRaises(GatewayDenied):
            adapter.reserve_connect(request)
        host.reserve_ordinary_wire.return_value = "actual-host-token"
        row = adapter.reserve_connect(request)
        host.record_ordinary_wire_peer.return_value = True
        with self.assertRaises(GatewayDenied):
            adapter.record_connected(row, actual_ip="1.1.1.1")
        adapter.record_connected(row, actual_ip="8.8.8.8")
        host.settle_ordinary_wire.return_value = True
        adapter.settle_connect(row, sent_wire_bytes=60, received_wire_bytes=80, outcome="complete")
        host.settle_ordinary_wire.assert_called_once_with(
            owner="fixture",
            context_id=p.session_id,
            token="actual-host-token",
            sent=60,
            received=80,
            outcome="complete",
        )
        adapter.settle_http(http_grant, response_bytes=20, outcome="response")
        self.assertEqual(
            host.handle.call_args.args[2], {"token": "actual-http-token", "response_bytes": 20, "outcome": "response"}
        )
        with self.assertRaises(GatewayDenied):
            adapter.settle_connect(row, sent_wire_bytes=0, received_wire_bytes=0, outcome="complete")


class GatewayPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.authority = FixtureAuthority()
        self.context, self.scope_hash = "public-context", "a" * 64
        self.uid = 1001
        self.session = self._session(self.authority)
        self.admission = ConnectAdmission(
            self.context, self.scope_hash, "admitted-request", "public.example.com", "8.8.8.8", 1005.0, 3000
        )

    def _session(self, authority):
        return GatewaySession(
            context_id=self.context,
            authority_sha256=self.scope_hash,
            worker_uid=self.uid,
            expires_at=1010.0,
            authority=authority,
            transport_host="public.example.com",
            transport_public_ip="8.8.8.8",
            clock=lambda: self.now,
        )

    def _acquire(self, lease, **updates):
        values = dict(
            uid=self.uid,
            context_id=self.context,
            secret=self.session.worker_launch_secret(),
            lease_id=lease.lease_id,
            host=lease.host,
        )
        values.update(updates)
        return self.session.acquire(**values)

    def test_missing_host_authority_deny(self):
        session = self._session(None)
        with self.assertRaises(GatewayDenied):
            session.issue_lease(self.admission)
        with self.assertRaises(GatewayDenied):
            session.worker_launch_secret()

    def test_issue_one_request_lease_acquire_once_settle_once(self):
        lease = self.session.issue_lease(self.admission)
        self.assertEqual(len(self.authority.reserved), 1)
        row = self._acquire(lease)
        self.assertTrue(self.session.stream_allowed(row))
        with self.assertRaises(GatewayDenied):
            self._acquire(lease)
        with self.assertRaises(GatewayDenied):
            self.session.issue_lease(self.admission)
        self.session.record_connected(row, "8.8.8.8")
        self.session.settle(row, sent=60, received=100, outcome="complete")
        self.session.settle(row, sent=60, received=100, outcome="complete")
        self.assertEqual(len(self.authority.settled), 1)
        self.assertFalse(self.session.stream_allowed(row))
        self.assertEqual(self.authority.settled[0][1]["received_wire_bytes"], 100)

    def test_wrong_worker_identity_secret_context_never_consumes_grant(self):
        lease = self.session.issue_lease(self.admission)
        for changes in (dict(uid=0), dict(uid=self.uid + 1), dict(secret="forged"), dict(context_id="other-context")):
            with self.subTest(changes=changes), self.assertRaises(GatewayDenied):
                self._acquire(lease, **changes)
        self.assertEqual(self.authority.settled, [])
        self.assertTrue(self.session.stream_allowed(self._acquire(lease)))

    def test_host_mismatch_burns_lease(self):
        lease = self.session.issue_lease(self.admission)
        with self.assertRaises(GatewayDenied):
            self._acquire(lease, host="outside.example.com")
        with self.assertRaises(GatewayDenied):
            self._acquire(lease)
        self.assertEqual(len(self.authority.settled), 1)
        self.assertEqual(self.authority.settled[0][1]["outcome"], "denied")

    def test_private_ip_invalid_host_expiry_known_budget_and_context(self):
        for changes in (
            dict(pinned_public_ip="10.0.0.1"),
            dict(pinned_public_ip="127.0.0.1"),
            dict(pinned_public_ip="::ffff:8.8.8.8"),
            dict(pinned_public_ip="224.0.0.1"),
            dict(host="localhost"),
            dict(host="public.example.com:443"),
            dict(host="user@public.example.com"),
            dict(host="https://public.example.com"),
            dict(expires_at=1011.0),
            dict(expires_at=999.0),
            dict(max_wire_bytes=0),
            dict(max_wire_bytes=True),
            dict(context_id="other"),
            dict(authority_sha256="b" * 64),
        ):
            with self.subTest(changes=changes), self.assertRaises(GatewayDenied):
                self.session.issue_lease(replace(self.admission, **changes))
        self.assertEqual(self.authority.reserved, [])

    def test_authority_denial_consumes_request_identity_no_retry(self):
        self.authority.deny = True
        with self.assertRaises(GatewayDenied):
            self.session.issue_lease(self.admission)
        self.authority.deny = False
        with self.assertRaises(GatewayDenied):
            self.session.issue_lease(self.admission)
        self.assertEqual(self.authority.reserved, [])

    def test_expiry_close_and_wire_budget(self):
        lease = self.session.issue_lease(self.admission)
        row = self._acquire(lease)
        with self.assertRaises(GatewayDenied):
            self.session.settle(row, sent=1, received=0, outcome="complete")
        with self.assertRaises(GatewayDenied):
            self.session.record_connected(row, "1.1.1.1")
        self.session.record_connected(row, "8.8.8.8")
        with self.assertRaises(GatewayDenied):
            self.session.record_connected(row, "8.8.8.8")
        with self.assertRaises(GatewayDenied):
            self.session.settle(row, sent=2900, received=101, outcome="complete")
        self.now = 1005.0
        self.assertFalse(self.session.stream_allowed(row))
        self.session.settle(row, sent=1000, received=2000, outcome="wire_budget_exhausted")
        self.session.close()
        with self.assertRaises(GatewayDenied):
            self.session.issue_lease(replace(self.admission, request_id="new"))

    def test_boolean_reservation_cannot_create_lease(self):
        with patch.object(self.authority, "reserve_connect", return_value=True):
            with self.assertRaises(GatewayDenied):
                self.session.issue_lease(self.admission)

    def test_forged_reservation_rejected_and_duplicate_frame_denied(self):
        from backend.app.application.ordinary_browser_gateway import _read_frame

        lease = self.session.issue_lease(self.admission)
        row = self._acquire(lease)
        forged = replace(row)
        with self.assertRaises(GatewayDenied):
            self.session.settle(forged, sent=0, received=0, outcome="complete")
        self.assertTrue(self.session.stream_allowed(row))
        self.session.settle(row, sent=0, received=0, outcome="complete")
        a, b = socket.socketpair()
        with a, b:
            b.sendall(b'{"host":"one","host":"two"}\n')
            with self.assertRaises(GatewayDenied):
                _read_frame(a)

    def test_close_settles_unused_grant_and_denies_launch(self):
        self.session.issue_lease(self.admission)
        self.session.close()
        self.assertEqual(len(self.authority.settled), 1)
        self.assertEqual(self.authority.settled[0][1]["outcome"], "closed")
        with self.assertRaises(GatewayDenied):
            self.session.worker_launch_secret()


@unittest.skipUnless(
    sys.platform.startswith("linux") and hasattr(socket, "SO_PEERCRED"),
    "real Unix peer-credential transport requires Linux",
)
class UnixGatewayDenyFixture(unittest.TestCase):
    def test_real_unix_socket_unadmitted_stream_denied_no_external_socket(self):
        if os.geteuid() == 0:
            self.skipTest("gateway production worker is non-root")
        import time

        uid = os.geteuid()
        authority = FixtureAuthority()
        session = GatewaySession(
            context_id="fixture",
            authority_sha256="a" * 64,
            worker_uid=uid,
            expires_at=time.time() + 15,
            authority=authority,
            transport_host="public.example.com",
            transport_public_ip="8.8.8.8",
        )

        def never_connect(*args):
            self.fail("unadmitted request reached connector")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "gateway.sock"
            gateway = UnixConnectGateway(path, session, connector=never_connect)
            try:
                gateway.start()
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.settimeout(4)
                    s.connect(str(path))
                    frame = dict(
                        protocol="shahab-ordinary-connect-v1",
                        context_id="fixture",
                        secret=session.worker_launch_secret(),
                        lease_id="unknown",
                        host="public.example.com",
                    )
                    s.sendall(json.dumps(frame).encode() + b"\n")
                    self.assertEqual(s.recv(128), b"DENIED\n")
                self.assertEqual(authority.reserved, [])
            finally:
                gateway.close()
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
