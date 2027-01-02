"""Actual Linux private UDS + existing Core Host ledger; no external I/O."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from backend.app.application.ordinary_browser_container_policy import verify_worker_container_inspect
from backend.app.application.ordinary_browser_gateway import GatewayDenied, GatewaySession
from backend.app.application.ordinary_browser_host_authority import ExistingHostConnectAuthority
from backend.app.application.ordinary_browser_host_control import HostBrowserControl, UnixBrowserControlSocket
from backend.tests.test_ordinary_browser_container_policy import fixture, policy


@unittest.skipUnless(sys.platform.startswith("linux") and hasattr(socket, "SO_PEERCRED"), "actual Linux UDS")
class RealOrdinaryControlTests(unittest.TestCase):
    def test_existing_host_control_dispatch_no_external_source(self):
        self._exercise(use_socket=False)

    def test_real_worker_control_existing_host_no_external_source(self):
        self._exercise(use_socket=True)

    def test_fresh_same_root_in_same_context_requires_its_own_signed_budget(self):
        self._exercise(use_socket=False, requests=2)

    def test_settled_synthetic_public_intermediary_is_noncontent_and_budget_fenced(self):
        self._exercise(use_socket=False, synthetic_response=True)

    def _exercise(self, *, use_socket, requests=1, synthetic_response=False):
        try:
            import test_host_authority as h
            from shahab_mcp_core.ordinary_browser_native_guard import compile_native_guard
            from shahab_mcp_core.ordinary_browser_worker import ChromiumWorkerConfig, UnixBrowserControlClient
        except ImportError:
            self.skipTest("exact new canonical Core + Host script required")
        uid = os.geteuid()
        if uid == 0:
            self.skipTest("nonroot fixture required")
        now = time.time()
        stamp = lambda x: datetime.fromtimestamp(x, UTC).isoformat()  # noqa: E731
        raw = b'{"defaultAction":"SCMP_ACT_ERRNO","syscalls":[]}'
        sec = hashlib.sha256(raw).hexdigest()
        browser = "a" * 64
        root = "https://public.example.com/"
        with tempfile.TemporaryDirectory(prefix="ordinary-control-") as folder:
            path = Path(folder).resolve()
            p = replace(
                policy(),
                uid=uid,
                gid=uid,
                approved_at=now - 10,
                expires_at=now + 60,
                socket_directory=str(path),
                seccomp_sha256=sec,
            )
            scope = dict(
                origin=root.rstrip("/"),
                initial_url=root,
                public_ip="8.8.8.8",
                approved_at=stamp(now - 10),
                expires_at=stamp(now + 60),
                navigation_rules=[{"path": "/", "allowed_query_names": []}],
                resource_rules=[
                    {
                        "path": "/style.css",
                        "allowed_query_names": [],
                        "resource_types": ["Stylesheet"],
                        "methods": ["GET"],
                    }
                ],
                wire_budget={"total_bytes": 1000, "per_connection_bytes": 500},
                worker=dict(
                    image_id=p.image_id,
                    chromium_sha256=browser,
                    seccomp_sha256=sec,
                    uid=uid,
                    gid=uid,
                    memory_bytes=p.memory_bytes,
                    pids_limit=p.pids_limit,
                    cpu_nanos=p.cpu_nanos,
                    tmpfs_bytes=p.tmpfs_bytes,
                    shm_bytes=p.shm_bytes,
                ),
            )
            digest = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            p = replace(p, authority_sha256=digest)
            data = fixture()
            data["Config"]["User"] = f"{uid}:{uid}"
            data["Config"]["Labels"]["shahab.authority_sha256"] = digest
            data["HostConfig"]["SecurityOpt"] = ["no-new-privileges", "seccomp=" + raw.decode()]
            data["Mounts"][0]["Source"] = str(path)
            proof = verify_worker_container_inspect(data, p, now=now, seccomp_profile_bytes=raw)
            host = h.Host(
                dict(
                    version=1,
                    mode="live",
                    bank_id="legal",
                    run_id="control-fixture",
                    seconds=60,
                    expires=stamp(now + 60),
                    discovery_scope={"ordinary_browser": scope},
                    response_bytes=1000,
                    total_bytes=2000,
                    requests=requests,
                    seeds=[root],
                ),
                path / "audit.jsonl",
                60,
                loaded=SimpleNamespace(profile=SimpleNamespace(ordinary_browser=scope)),
            )
            auth = ExistingHostConnectAuthority(host=host, owner="fixture", scope=scope, policy=p, proof=proof)
            gateway = GatewaySession(
                context_id=p.session_id,
                authority_sha256=digest,
                worker_uid=uid,
                expires_at=p.expires_at,
                authority=auth,
                transport_host="public.example.com",
                transport_public_ip="8.8.8.8",
            )
            plan = compile_native_guard(scope, verified_scope_sha256=digest)
            with self.assertRaises(GatewayDenied):
                HostBrowserControl(
                    authority=auth, gateway=gateway, native_rules_sha256="0" * 64, chromium_sha256=browser
                )
            control = HostBrowserControl(
                authority=auth, gateway=gateway, native_rules_sha256=plan.rules_sha256, chromium_sha256=browser
            )
            secret = gateway.worker_launch_secret()

            def frame(seq, op, args):
                return dict(
                    protocol="shahab-ordinary-control-v1",
                    context_id=p.session_id,
                    secret=secret,
                    sequence=seq,
                    op=op,
                    args=args,
                )

            with self.assertRaises(GatewayDenied):
                control.dispatch(uid=uid + 1, frame=frame(1, "connect", {"host": "public.example.com"}))
            endpoint = UnixBrowserControlSocket(path / "control.sock", control) if use_socket else None
            if endpoint is not None:
                endpoint.start()
            config = ChromiumWorkerConfig(
                p.session_id,
                uid,
                1,
                Path("/unused"),
                browser,
                path / "transport.sock",
                secret,
                path,
                now + 60,
                path / "control.sock",
            )
            if use_socket:
                client = UnixBrowserControlClient(config)
            else:
                # Pure dispatch path, real existing Host ledger. No kernel
                # transport proof; the separate Linux test proves the UDS.
                class FixtureControlClient:
                    seq = 0

                    def invoke(self, op, args):
                        self.seq += 1
                        response = control.dispatch(uid=uid, frame=frame(self.seq, op, args))
                        return response if response["ok"] else None

                    def ready(self, **kw):
                        assert self.invoke("ready", kw)

                    def admit(self, **kw):
                        result = self.invoke("admit", kw)
                        return result["ceiling"] if result else None

                    def lease(self, hostname):
                        row = self.invoke("connect", {"host": hostname})
                        return SimpleNamespace(**row["lease"]) if row else None

                    def settle(self, **kw):
                        assert self.invoke("settle", kw)

                    def close(self):
                        pass

                client = FixtureControlClient()
            args = dict(request_id="root", url=root, method="GET", resource_type="Document", has_post_data=False)
            try:
                self.assertIsNone(client.lease("public.example.com"))
                self.assertIsNone(client.admit(**args))
                self.assertEqual(host.requests, 0)
                client.ready(scope_sha256=digest, rules_sha256=plan.rules_sha256, chromium_sha256=browser)
                self.assertIsNone(client.admit(**dict(args, request_id="write", method="POST", has_post_data=True)))
                self.assertEqual(client.admit(**args), 1000)
                self.assertEqual((host.requests, host.reserved, host.used), (1, 1000, 0))
                self.assertIsNone(client.admit(**args))
                self.assertIsNone(client.lease("other.example.com"))
                lease = client.lease("public.example.com")
                self.assertEqual(lease.pinned_public_ip, "8.8.8.8")
                self.assertIsNone(client.lease("public.example.com"))
                # This optional metadata fixture explicitly simulates trusted
                # peer/accounting events; it NEVER opens a source socket and
                # is not live/TLS/content acceptance evidence.
                if synthetic_response:
                    wire = gateway.acquire(
                        uid=uid,
                        context_id=p.session_id,
                        secret=secret,
                        lease_id=lease.lease_id,
                        host="public.example.com",
                    )
                    gateway.record_connected(wire, "8.8.8.8")
                    self.assertIsNotNone(client.invoke("record", {"request_id": "root", "sequence": 1, "count": 12}))
                    gateway.settle(wire, sent=2, received=22, outcome="complete")
                    client.settle(
                        request_id="root",
                        response_bytes=12,
                        outcome="response",
                        tls_secure=True,
                        cached=False,
                        status=200,
                    )
                    observation = client.invoke("noncontent", {"request_id": "root", "kind": "intermediary"})
                    self.assertEqual(observation["remaining_requests"], 0)
                else:
                    # Unused lease; settle failure without inventing a TLS receipt.
                    client.settle(
                        request_id="root",
                        response_bytes=0,
                        outcome="transport_error",
                        tls_secure=False,
                        cached=False,
                        status=0,
                    )
                used = 12 if synthetic_response else 0
                self.assertEqual((host.requests, host.reserved, host.used), (1, 0, used))
                if requests == 2:
                    # A fresh, same-root browser event can be admitted only
                    # with separately remaining signed budget. It is not a
                    # replay of the first event and still has no source socket.
                    second = dict(args, request_id="second-root")
                    self.assertEqual(client.admit(**second), 1000)
                    self.assertEqual((host.requests, host.reserved), (2, 1000))
                    client.settle(
                        request_id="second-root",
                        response_bytes=0,
                        outcome="transport_error",
                        tls_secure=False,
                        cached=False,
                        status=0,
                    )
                self.assertIsNone(client.admit(**dict(args, request_id="next-root")))
                self.assertIsNone(client.admit(**dict(args, request_id="outside", url=root + "unreviewed")))
                summary = control.diagnostic_summary()
                self.assertEqual(
                    summary["root_document"],
                    {
                        "outcome": "response" if synthetic_response else "transport_error",
                        "status": 200 if synthetic_response else 0,
                        "tls_secure": synthetic_response,
                        "cached": False,
                        "decoded_bytes": used,
                    },
                )
                self.assertEqual(summary["root_observation"], "intermediary" if synthetic_response else None)
                self.assertEqual(summary["root_settlement_count"], requests)
                self.assertFalse(summary["root_projection_confirmed"])
                self.assertEqual(summary["request_budget_remaining"], 0)
                self.assertGreaterEqual(summary["admission_denials"]["request_budget_exhausted"], 1)
                self.assertEqual(summary["admission_denials"]["outside_signed_scope"], 1)
                self.assertEqual(summary["admission_denials"]["effect_denied"], 1)
                self.assertNotIn(root, json.dumps(summary))
                self.assertNotIn(secret, json.dumps(summary))
                self.assertEqual((host.requests, host.reserved, host.used), (requests, 0, used))
                if synthetic_response:
                    # Forged observation identity cannot change the witness or
                    # confer authority. This ends this synthetic control channel.
                    self.assertIsNone(client.invoke("noncontent", {"request_id": "unknown", "kind": "intermediary"}))
                    self.assertEqual(control.diagnostic_summary()["root_observation"], "intermediary")
                client.close()
            finally:
                gateway.close()
                if endpoint is not None:
                    endpoint.close()
                else:
                    control.close()
                auth.close()
                host.close()
            self.assertEqual(host.ordinary_browser_bindings["fixture"]["wire_used"], 24 if synthetic_response else 0)
            self.assertIsNone(host.failure)
            self.assertFalse((path / "control.sock").exists())
