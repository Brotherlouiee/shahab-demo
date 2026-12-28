"""Controlled regression only: P04 C02 policy is the actual budget authority."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from backend.app.accounts.public_read import Denied
from backend.tests.test_catalog_scope_r2 import ScopedSession


class C02Budget(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="p04-c02-")
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.receipts = []

    def authorized(self, *, generation_ns, requests, bytes_limit, cost):
        s = ScopedSession(self.root, self.receipts, request_limit=257)
        s.bank = replace(s.bank, seconds=300, decoded_bytes=120_000_000, calls=257)
        s.policy = replace(s.policy, ttl_ns=generation_ns, requests=requests,
                           byte_limit=bytes_limit, cost_limit=cost,
                           mcp_binding=s.bank.binding())
        return s

    async def test_authorized_budget_above_historical_fixed_ceiling(self):
        s = self.authorized(generation_ns=240_000_000_000, requests=257,
                            bytes_limit=120_000_000, cost=257)
        async with s:
            self.assertGreater(s.host.p["seconds"], 180)
            self.assertLessEqual(s.host.p["seconds"], 240)
            self.assertEqual(s.host.p["requests"], 257)
            self.assertEqual(s.host.p["total_bytes"], 120_000_000)
            result = await s.call("alpha_services", {})
            self.assertEqual(result["status"], "ok")
        self.assertTrue(self.receipts[-1].settled)
        self.assertTrue(self.receipts[-1].completed)

    async def test_c02_narrower_budget_and_cost_are_not_bypassed(self):
        s = self.authorized(generation_ns=85_000_000_000, requests=3,
                            bytes_limit=9_000_000, cost=1)
        with self.assertRaises(Denied):
            async with s:
                self.assertGreater(s.host.p["seconds"], 60)
                self.assertLessEqual(s.host.p["seconds"], 85)
                self.assertEqual(s.host.p["requests"], 3)
                self.assertEqual(s.host.p["total_bytes"], 9_000_000)
                listing = await s.call("alpha_services", {})
                self.assertEqual(listing["status"], "ok")
                await s.call("alpha_contact", {})
        self.assertEqual(s.dispatches, [s.parent])
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)
