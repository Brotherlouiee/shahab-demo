"""G52 controlled regressions for request continuity, not live acceptance."""

import asyncio
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from backend.app.accounts.public_read import Denied
from backend.tests.test_adviser_question_ingress import Fixture
from backend.tests.test_result_contract_r1 import ControlledSession


class Continuity(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="g52-controlled-")
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()

    def fixture(self):
        f = Fixture(self.root)
        # Controlled values only: the production limits remain the evaluated C02.
        f.bank = replace(f.bank, calls=8, requests=8, decoded_bytes=24, seconds=100)
        f.policy = replace(
            f.policy,
            mcp_binding=f.bank.binding(),
            requests=8,
            byte_limit=24,
            cost_limit=8,
            renewals=2,
        )
        f.binding = replace(f.binding, bank=f.bank, policy=f.policy, trace_tool=None)
        f.app.state.adviser_read = f.binding
        return f

    async def close(self, f, data):
        result = await f.tool("close_get", {"session_id": data["session_id"], "bank_id": "fixture"})
        self.assertEqual(result["status"], "ok", result)
        await f.wait_clean()
        return result["data"]

    async def test_invalid_choice_and_incomplete_result_do_not_end_request(self):
        f = self.fixture()
        async with f.running():
            data = await f.open(await f.submit())
            first = await f.get(data)
            self.assertEqual(first["data"]["result"]["status"], "partial")
            for tool, args, reason in (
                ("fixture_detail", {"unexpected": True}, "invalid_arguments"),
                ("fixture_unknown", {}, "unknown_tool"),
            ):
                answer = await f.tool(
                    "call_get",
                    {"session_id": data["session_id"], "bank_id": "fixture", "tool": tool, "arguments": args},
                )
                self.assertEqual(answer["data"]["status"], "recoverable_error")
                self.assertEqual(answer["data"]["reason"], reason)
                self.assertFalse(answer["data"]["dispatch_started"])
                self.assertEqual(len(f.calls), 1)
            for _ in range(3):
                answer = await f.get(data, "fixture_detail")
                self.assertEqual(answer["status"], "ok")
            closed = await self.close(f, data)
            self.assertEqual((closed["calls"], closed["requests"]), (4, 4))
            self.assertEqual(len(f.sessions), 1)
            self.assertTrue(f.receipts[-1][1].settled and f.receipts[-1][1].completed)

    async def test_inventory_preserves_renewable_generation_and_cumulative_budget(self):
        f = self.fixture()
        async with f.running():
            data = await f.open(await f.submit())
            await f.get(data)
            session = f.sessions[-1]
            first = session.identifier
            f.now += f.policy.ttl_ns
            inventory = (await f.tool("list_routes"))["data"]
            self.assertEqual(inventory["active_get"], data["session_id"])
            self.assertEqual(len(f.sessions), 1)  # discovery did not dispatch or renew
            detail = await f.get(data, "fixture_detail")
            self.assertEqual(detail["status"], "ok", detail)
            self.assertEqual(detail["data"]["generation_transition"]["from"], 1)
            self.assertEqual(detail["data"]["generation_transition"]["to"], 2)
            self.assertIs(f.sessions[-1], session)
            self.assertNotEqual(session.identifier, first)
            self.assertEqual((session.calls, session.cost, session._total_requests), (2, 2, 1))
            self.assertEqual(session._generation_limits(f.policy), (7, 21))
            self.assertEqual((await self.close(f, data))["generations"], 2)
            self.assertTrue(all(r.settled and r.completed for _, r in f.receipts))

    async def test_host_generation_deadline_before_scope_clock_can_rotate(self):
        f = self.fixture()
        async with f.running():
            data = await f.open(await f.submit())
            await f.get(data)
            session = f.sessions[-1]
            old = session.identifier
            # Diagnose the real Host deadline rounding boundary without changing
            # the request's clock/authority or resetting accounting.
            session.host.remaining = lambda: 0
            self.assertEqual((await f.tool("list_routes"))["data"]["active_get"], data["session_id"])
            result = await f.get(data, "fixture_detail")
            self.assertEqual(result["status"], "ok")
            self.assertNotEqual(session.identifier, old)
            self.assertEqual(session.scope.generation, 2)
            self.assertEqual((await self.close(f, data))["requests"], 2)

    async def test_close_after_worker_expiry_does_not_create_new_generation(self):
        f = self.fixture()
        async with f.running():
            data = await f.open(await f.submit())
            await f.get(data, "fixture_detail")
            f.now += f.policy.ttl_ns
            result = await self.close(f, data)
            self.assertEqual((result["calls"], result["generations"]), (1, 1))
            self.assertEqual(len(f.sessions), 1)
            self.assertTrue(f.receipts[-1][1].completed)

    async def test_expired_request_still_denied_without_renewal(self):
        f = self.fixture()
        async with f.running():
            data = await f.open(await f.submit())
            await f.get(data)
            f.now = f.policy.authority_until + 1
            r = await f.get(data, "fixture_detail")
            self.assertEqual(r["status"], "blocked")
            await f.wait_clean()
            self.assertEqual(len(f.calls), 1)
            self.assertEqual(len(f.sessions), 1)
            self.assertTrue(f.receipts[-1][1].settled)
            self.assertFalse(f.receipts[-1][1].completed)

    async def test_actual_core_local_semantic_argument_error_then_new_selection(self):
        receipts = []
        session = ControlledSession(self.root, receipts)
        async with session:
            categories = await session.call("alpha_categories", {})
            category = categories["data"]["items"][0]["category_id"]
            result = await session.call("alpha_list_pages", {"category_id": category, "page_token": "invalid"})
            self.assertEqual(result["status"], "error")
            self.assertEqual(result["error"]["code"], "invalid_source_or_argument")
            self.assertEqual(session.dispatches, [])
            self.assertFalse(session.cancelled.is_set())
            result = await session.call("alpha_services", {})
            self.assertEqual(result["status"], "ok")
        self.assertEqual(receipts[-1].calls, 3)
        self.assertTrue(receipts[-1].completed and receipts[-1].settled)

    async def test_real_worker_generation_rotation_keeps_request_ledger(self):
        receipts = []
        session = ControlledSession(self.root, receipts)
        async with session:
            first = await session.call("alpha_services", {})
            self.assertEqual(first["status"], "ok")
            first_id = session.identifier
            used = session.host.requests
            decoded = session.host.used
            self.assertGreater(used, 0)
            # Controlled Host-only expiry; no actual bank request or clock
            # change. Worker settlement now precedes the selected second tool.
            session.host.end = time.monotonic() - 1
            second = await session.call("alpha_contact", {})
            self.assertEqual(second["status"], "ok")
            self.assertNotEqual(session.identifier, first_id)
            self.assertEqual(session.scope.generation, 2)
            self.assertEqual((session._total_requests, session._total_bytes), (used, decoded))
            self.assertEqual(session.cost, 2)
        self.assertEqual(len(receipts), 2)
        self.assertEqual(sum(r.requests for r in receipts), len(session.dispatches))
        self.assertTrue(all(r.settled and r.completed for r in receipts))

    async def test_real_host_natural_idle_expiry_then_next_selected_call(self):
        receipts = []
        session = ControlledSession(self.root, receipts)
        # Regression-only fixture with an independently expiring generation.
        # Neither the production policy nor the clock is modified.
        session.policy = replace(session.policy, ttl_ns=8_000_000_000)
        async with session:
            first = await session.call("alpha_services", {})
            self.assertEqual(first["status"], "ok")
            old = session.host
            first_id = session.identifier
            used, decoded = old.requests, old.used
            self.assertTrue(await asyncio.to_thread(old.stopped.wait, 12))
            self.assertTrue(old.expired_idle)
            self.assertEqual(old.remaining(), 0)
            self.assertIsNone(old.failure)
            self.assertFalse(old.active or old.reserved or old.flows)
            second = await session.call("alpha_contact", {})
            self.assertEqual(second["status"], "ok")
            self.assertNotEqual(session.identifier, first_id)
            self.assertEqual(session.scope.generation, 2)
            self.assertEqual((session._total_requests, session._total_bytes), (used, decoded))
            self.assertEqual(session.cost, 2)
        self.assertEqual(len(receipts), 2)
        self.assertEqual(sum(r.requests for r in receipts), len(session.dispatches))
        self.assertTrue(all(r.settled and r.completed for r in receipts))

    async def test_near_lease_window_renews_before_selected_network_dispatch(self):
        receipts = []
        session = ControlledSession(self.root, receipts)
        window = session._selected_dispatch_window(next(r for r in session.prices if r.tool == "contact"), {})
        self.assertGreater(window, 0)
        session.policy = replace(session.policy, ttl_ns=int((window + 7) * 1_000_000_000))
        async with session:
            first = await session.call("alpha_services", {})
            self.assertEqual(first["status"], "ok")
            old = session.host
            first_id = session.identifier
            used, decoded = old.requests, old.used
            while old.remaining() > window - 1:
                await asyncio.sleep(0.05)
            self.assertGreater(old.remaining(), 0)
            # Local metadata is still legitimate within this generation.
            await session.call("alpha_search", {"query": "service"})
            self.assertEqual(session.identifier, first_id)
            before_dispatches = len(session.dispatches)
            second = await session.call("alpha_contact", {})
            self.assertEqual(second["status"], "ok")
            self.assertNotEqual(session.identifier, first_id)
            self.assertEqual(session.scope.generation, 2)
            self.assertGreater(len(session.dispatches), before_dispatches)
            self.assertEqual((session._total_requests, session._total_bytes), (used, decoded))
            self.assertEqual(session.cost, 3)
        self.assertEqual(len(receipts), 2)
        self.assertEqual(sum(r.requests for r in receipts), len(session.dispatches))
        self.assertTrue(all(r.settled and r.completed for r in receipts))

    async def test_two_source_contact_prefers_fresh_generation_before_dispatch(self):
        receipts = []
        session = ControlledSession(self.root, receipts, multi_contact=True)
        route = next(r for r in session.prices if r.tool == "contact")
        minimum = session._selected_dispatch_window(route, {})
        preferred = session._preferred_route_dispatch_window(route, {}, minimum)
        self.assertEqual(preferred, minimum * 2)
        async with session:
            await session.call("alpha_services", {})
            old = session.host
            original_id = session.identifier
            used, decoded = old.requests, old.used
            before = list(session.dispatches)
            # Controlled Host timing only; remaining exceeds the single-source
            # minimum but not the reviewed two-source preference.
            old.end = time.monotonic() + (minimum + preferred) / 2
            self.assertGreater(old.remaining(), minimum)
            self.assertLess(old.remaining(), preferred)
            self.assertFalse(session._check_available(route, dispatch_window=minimum))
            self.assertTrue(session._check_available(
                route, dispatch_window=minimum, preferred_window=preferred
            ))
            result = await session.call("alpha_contact", {})
            self.assertEqual(result["status"], "ok")
            self.assertNotEqual(session.identifier, original_id)
            self.assertEqual(session.scope.generation, 2)
            self.assertEqual((session._total_requests, session._total_bytes), (used, decoded))
            self.assertEqual(session.dispatches[:len(before)], before)
            planned = session.runtime.parse(session.bank.profile)["source_routes"]["contact"]
            self.assertEqual(session.dispatches[len(before):], planned)
        self.assertEqual(len(receipts), 2)
        self.assertEqual(sum(r.requests for r in receipts), len(session.dispatches))
        self.assertTrue(all(r.settled and r.completed for r in receipts))

    async def test_route_preference_does_not_create_new_admission_cap(self):
        receipts = []
        session = ControlledSession(self.root, receipts, multi_contact=True)
        route = next(r for r in session.prices if r.tool == "contact")
        minimum = session._selected_dispatch_window(route, {})
        preferred = session._preferred_route_dispatch_window(route, {}, minimum)
        # Existing authority permits calls, but not another renewal.
        session.policy = replace(session.policy, renewals=0)
        async with session:
            await session.call("alpha_services", {})
            old = session.host
            old.end = time.monotonic() + (minimum + preferred) / 2
            self.assertGreater(old.remaining(), minimum)
            self.assertFalse(session._check_available(
                route, dispatch_window=minimum, preferred_window=preferred
            ))
            self.assertFalse(session._check_available(
                route, dispatch_window=minimum,
                preferred_window=session.policy.ttl_ns / 1e9 + minimum
            ))
            self.assertEqual(session.scope.generation, 1)
        self.assertTrue(receipts[-1].settled and receipts[-1].completed)

    async def test_network_error_disguised_as_local_rejection_still_fences(self):
        receipts = []
        session = ControlledSession(self.root, receipts)
        session.mutate = lambda c: c.update(
            status="error",
            freshness="offline",
            data=None,
            sources=[],
            error={"code": "invalid_source_or_argument", "message": "controlled tamper"},
        )
        with self.assertRaises(Denied):
            async with session:
                await session.call("alpha_services", {})
        self.assertTrue(session.dispatches)
        self.assertTrue(receipts[-1].settled)
        self.assertFalse(receipts[-1].completed)
