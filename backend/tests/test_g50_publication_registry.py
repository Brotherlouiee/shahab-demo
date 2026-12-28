"""G50 controlled publication lifecycle; no bank network or live acceptance."""

import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.tests.test_adviser_question_ingress import Fixture
from scripts.phase2_tunnel_host import OwnerPublicationManager, _management_bytes


class PublicationRegistry(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="shahab-g50-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.path = self.root / "owner-roster.json"
        self.key = Ed25519PrivateKey.generate()
        self.f = Fixture(self.root)
        self.prepared = []
        self.now = datetime.now(UTC)
        self.manager = OwnerPublicationManager(self.path, self.key.public_key().public_bytes_raw().hex(), self.prepare)

    def row(self, bank, version):
        return dict(
            profile=str(self.root / f"{bank}-{version}.json"),
            private=str(self.root / bank),
            publication=str(self.root / bank / f"c02-{version}.json"),
            sha256=sha256(f"{bank}/{version}".encode()).hexdigest(),
            approval_ref=f"controlled-{bank}-{version}",
            approved_at=self.now.isoformat(),
            expires_at=(self.now + timedelta(seconds=60)).isoformat(),
        )

    def prepare(self, spec, approval_ref, approved_at, expires_at, claim):
        profile, private, _, digest = spec
        bank, version = profile.stem.split("-")
        if bank == "invalid":
            raise ValueError("invalid profile")
        self.prepared.append(digest)
        raw = json.dumps(dict(bank_id=bank, version=version)).encode()
        published = replace(self.f.bank, profile=raw, profile_digest=sha256(raw).hexdigest())
        routes = {replace(route, bank=bank, domain=bank + "-public"): 1 for route in self.f.binding.accepted}
        policy = replace(
            self.f.policy,
            domain=bank + "-public",
            routes=frozenset(routes),
            live_need=frozenset(routes),
            published=frozenset(routes),
            mcp_binding=published.binding(),
        )
        private.mkdir(exist_ok=True)
        binding = replace(
            self.f.binding, bank=published, policy=policy, accepted=routes,
            private=private, trace_tool=None, publication_claim=claim,
        )
        return bank, binding

    def write(self, revision, rows, key=None):
        body = {"version": 1, "purpose": "shahab-local-owner-publications", "revision": revision, "banks": rows}
        sig = (key or self.key).sign(_management_bytes(body)).hex()
        self.path.write_bytes(_management_bytes({"body": body, "signature": sig}))

    def test_add_replace_remove_and_unchanged_identity(self):
        a, b, next_b = self.row("fixture", 1), self.row("other", 1), self.row("other", 2)
        self.write(1, [a])
        first = self.manager.refresh(initial=True)
        self.write(2, [a, b])
        second = self.manager.refresh()
        self.assertIs(first["fixture"], second["fixture"])
        self.assertEqual(len(self.prepared), 2)
        self.write(3, [a, next_b])
        third = self.manager.refresh()
        self.assertIs(third["fixture"], first["fixture"])
        self.assertNotEqual(second["other"].bank.profile_digest, third["other"].bank.profile_digest)
        self.write(4, [a])
        self.assertEqual(set(self.manager.refresh()), {"fixture"})
        self.write(5, [a, b])
        self.assertIsNone(self.manager.refresh())
        self.assertEqual(self.manager.revision, 4)

    def test_invalid_forged_and_rollback_are_atomic(self):
        a = self.row("fixture", 1)
        self.write(1, [a])
        first = self.manager.refresh(initial=True)
        self.write(2, [a, self.row("invalid", 1)])
        self.assertIsNone(self.manager.refresh())
        self.write(2, [], Ed25519PrivateKey.generate())
        self.assertIsNone(self.manager.refresh())
        self.write(1, [])
        self.assertIsNone(self.manager.refresh())
        self.assertEqual(self.manager.revision, 1)
        self.assertIs(self.manager.entries[a["sha256"]][2], first["fixture"])

    def test_durable_claim_and_revision_fence(self):
        a = self.row("fixture", 1)
        self.write(1, [a])
        first = self.manager.refresh(initial=True)
        first["fixture"].publication_claim.write_text("claimed", encoding="ascii")
        fresh = OwnerPublicationManager(self.path, self.key.public_key().public_bytes_raw().hex(), self.prepare)
        with self.assertRaises(ValueError):
            fresh.refresh(initial=True)
        self.write(2, [])
        self.assertEqual(self.manager.refresh(), {})
        self.write(1, [a])
        fresh = OwnerPublicationManager(self.path, self.key.public_key().public_bytes_raw().hex(), self.prepare)
        with self.assertRaises(ValueError):
            fresh.refresh(initial=True)

    async def test_real_mcp_ingress_updates_without_restarting_and_fences_old_session(self):
        a, nxt = self.row("fixture", 1), self.row("fixture", 2)
        self.write(1, [])
        self.f.app.state.adviser_read = self.manager.refresh(initial=True)
        self.f.app.state.adviser_refresh = self.manager.refresh
        async with self.f.running():
            tunnel = self.f.tunnel
            server_task = self.f.app.state.adviser_server
            self.assertEqual((await self.f.submit())["status"], "blocked")

            async def wait_binding(digest):
                async with asyncio.timeout(6):
                    while True:
                        row = self.f.app.state.adviser_read.get("fixture")
                        if digest is None and row is None:
                            return
                        if row is not None and row.publication_claim.name.endswith(digest or "!"):
                            return
                        await asyncio.sleep(.01)

            self.write(2, [a])
            await wait_binding(a["sha256"])
            data = await self.f.open(await self.f.submit())
            self.assertEqual((await self.f.get(data))["status"], "ok")
            self.write(3, [nxt])
            await wait_binding(nxt["sha256"])
            await self.f.wait_clean()
            self.assertTrue(self.f.receipts[-1][1].settled)
            self.assertEqual((await self.f.get(data))["status"], "blocked")
            fresh = await self.f.open(await self.f.submit())
            self.assertEqual((await self.f.get(fresh, "fixture_detail"))["status"], "ok")
            self.assertEqual((await self.f.tool("close_get", {"session_id": fresh["session_id"],
                                                             "bank_id": "fixture"}))["status"], "ok")
            await self.f.wait_clean()
            self.assertEqual((await self.f.submit())["status"], "blocked")
            self.write(4, [])
            await wait_binding(None)
            self.assertEqual((await self.f.submit())["status"], "blocked")
            self.assertIs(tunnel, self.f.tunnel)
            self.assertIs(server_task, self.f.app.state.adviser_server)
            self.assertFalse(server_task.done())
