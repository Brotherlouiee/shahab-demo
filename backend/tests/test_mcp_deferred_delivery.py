"""Regression only: carrier loss must never replay or cross delivery ownership."""

import asyncio
import unittest
from types import SimpleNamespace
from uuid import uuid4

from jsonschema import Draft202012Validator

from backend.app.accounts.public_read import Denied, ReadScope, Route
from backend.app.application.tunnel_session import AdviserTunnel


class DeferredDelivery(unittest.IsolatedAsyncioTestCase):
    def make_read(self, tunnel, bank, *, post=False):
        handle = uuid4().hex
        gate = {"allowed": True}
        route = Route("public", bank, "contact", "https://example.invalid/", (), "public-content", "public-read")
        read = SimpleNamespace(
            handle=handle,
            bank=bank,
            correlation=uuid4().hex,
            opened=not post,
            ready=asyncio.Event(),
            task=asyncio.get_running_loop().create_future(),
            schemas={"contact": {"type": "object", "additionalProperties": False}},
            session=SimpleNamespace(
                bank=SimpleNamespace(read_contract={} if post else None),
                runtime=SimpleNamespace(Draft202012Validator=Draft202012Validator),
                prices={route: 1},
                _check_available=lambda route: True,
                cancel=lambda: gate.update(allowed=False),
                scope=SimpleNamespace(delivery_guard=lambda route: lambda: gate["allowed"]),
            ),
        )
        read.ready.set()
        tunnel.reads[handle] = read
        return handle, gate

    async def test_lost_ack_poll_and_duplicate_are_not_bank_dispatch(self):
        tunnel = AdviserTunnel()
        handle, gate = self.make_read(tunnel, "saman")
        calls = []
        release = asyncio.Event()

        async def execute(*args):
            calls.append(args)
            await release.wait()
            return {"status": "result", "result": {"number": "public"}}

        tunnel.call_get = execute
        key = uuid4().hex
        accepted = await tunnel.queue_read(handle, "saman", "get", "contact", {}, key)
        self.assertEqual(accepted["status"], "pending")
        self.assertEqual(tunnel.inventory()["delivery_operations"][0]["operation_id"], key)
        await asyncio.sleep(0)
        self.assertEqual(len(calls), 1)
        self.assertEqual((await tunnel.queue_read(handle, "saman", "get", "contact", {}, key))["operation_id"], key)
        self.assertEqual(
            (await tunnel.queue_read(handle, "saman", "get", "contact", {}))["status"], "operation_pending"
        )
        self.assertEqual((await tunnel.close(handle, "saman"))["status"], "operation_pending")
        self.assertEqual((await tunnel.read_operation(key, handle, "saman"))["status"], "pending")
        with self.assertRaises(Denied):
            await tunnel.read_operation(key, handle, "tourism")
        with self.assertRaises(Denied):
            await tunnel.queue_read(handle, "saman", "get", "other", {}, key)
        release.set()
        await asyncio.sleep(0)
        result = await tunnel.read_operation(key, handle, "saman")
        self.assertEqual(result["status"], "completed")
        self.assertEqual((await tunnel.read_operation(key, handle, "saman")), result)
        self.assertEqual((await tunnel.read_operation(key, handle, "saman", True))["status"], "acknowledged")
        self.assertEqual(
            (await tunnel.queue_read(handle, "saman", "get", "contact", {}, key))["status"], "acknowledged"
        )
        self.assertEqual(len(calls), 1)
        gate["allowed"] = False
        with self.assertRaises(Denied):
            await tunnel.read_operation(key, handle, "saman")

    async def test_two_banks_independent_and_completed_post_retained_without_replay(self):
        tunnel = AdviserTunnel()
        first, _ = self.make_read(tunnel, "saman")
        second, gate = self.make_read(tunnel, "tourism", post=True)
        slow = asyncio.Event()
        seen = []

        async def get(*args):
            seen.append("saman")
            await slow.wait()
            return {"status": "result", "bank": "saman"}

        async def post(bank, tool, args, handle):
            seen.append("tourism")
            tunnel.reads.pop(handle)
            return {"status": "result", "bank": bank, "accounting": {"settled": True}}

        tunnel.call_get = get
        tunnel.call_post = post
        a = await tunnel.queue_read(first, "saman", "get", "contact", {})
        b = await tunnel.queue_read(second, "tourism", "post", "contact", {})
        await asyncio.sleep(0)
        self.assertCountEqual(seen, ["saman", "tourism"])
        self.assertEqual((await tunnel.read_operation(a["operation_id"], first, "saman"))["status"], "pending")
        r = await tunnel.read_operation(b["operation_id"], second, "tourism")
        self.assertTrue(r["result"]["accounting"]["settled"])
        self.assertEqual(
            (await tunnel.queue_read(second, "tourism", "post", "contact", {}, b["operation_id"]))["status"],
            "completed",
        )
        gate["allowed"] = False
        with self.assertRaises(Denied):
            await tunnel.read_operation(b["operation_id"], second, "tourism")
        slow.set()
        await asyncio.sleep(0)
        self.assertEqual((await tunnel.read_operation(a["operation_id"], first, "saman"))["result"]["bank"], "saman")
        self.assertCountEqual(seen, ["saman", "tourism"])

    async def test_expired_pending_operation_is_fenced_without_replay(self):
        tunnel = AdviserTunnel()
        handle, gate = self.make_read(tunnel, "saman")
        started = asyncio.Event()
        release = asyncio.Event()

        async def execute(*args):
            started.set()
            await release.wait()
            return {"status": "result"}

        tunnel.call_get = execute
        accepted = await tunnel.queue_read(handle, "saman", "get", "contact", {})
        await started.wait()
        task = tunnel.delivery_operations[accepted["operation_id"]].task
        gate["allowed"] = False
        with self.assertRaises(Denied):
            await tunnel.read_operation(accepted["operation_id"], handle, "saman")
        await asyncio.sleep(0)
        self.assertTrue(task.cancelled())
        self.assertTrue(tunnel.reads[handle].task.cancelled())
        self.assertFalse(tunnel.delivery_operations)

    def test_delivery_guard_does_not_extend_expiry_or_survive_binding_change(self):
        now = [10]
        actor = uuid4()
        policy = SimpleNamespace(consent_until=30, authority_until=30)
        current = [policy]
        scope = ReadScope(SimpleNamespace(actor=lambda token: actor), "owner", lambda _: current[0], lambda: now[0])
        scope.authority = lambda route: (policy, 20)
        guard = scope.delivery_guard(SimpleNamespace())
        scope.close()
        self.assertTrue(guard())
        current[0] = None
        self.assertFalse(guard())
        current[0] = policy
        now[0] = 30
        self.assertFalse(guard())


if __name__ == "__main__":
    unittest.main()
