"""G49 controlled concurrency diagnostics; no live bank traffic or acceptance claim."""

import asyncio
import tempfile
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from backend.app.accounts.public_read import Denied
from backend.app.api.v1.adviser import published_bindings
from backend.app.application.tunnel_session import AdviserTunnel
from backend.tests.test_adviser_question_ingress import Fixture
from backend.tests.test_g48_bank_selection import alternate


@asynccontextmanager
async def banks():
    with tempfile.TemporaryDirectory(prefix="shahab-g49-") as td:
        f = Fixture(Path(td).resolve())
        first = replace(f.binding, private=f.path / "first", trace_tool=None)
        first.private.mkdir()
        second = alternate(f)
        f.app.state.adviser_read = published_bindings(
            {"fixture": first, "second": second}
        )
        original_start, original_rpc = f.start, f.rpc

        async def bank_start(session, folder):
            await original_start(session, folder)
            bank = next(iter(session.prices)).bank
            session.prefix = bank + "_"
            session.host.p = {"bank_id": bank}

        async def bank_rpc(session, method, params, **kwargs):
            result = await original_rpc(session, method, params, **kwargs)
            result["structuredContent"]["data"]["facility"] = (
                next(iter(session.prices)).bank + " facility"
            )
            return result

        f.start, f.rpc = bank_start, bank_rpc
        async with asyncio.timeout(30):
            async with f.running():
                yield f, first, second


def identity(data):
    return {"session_id": data["session_id"], "bank_id": data["bank_id"]}


async def read(f, data):
    return await f.tool(
        "call_get",
        {**identity(data), "tool": data["bank_id"] + "_index", "arguments": {}},
    )


class ConcurrentBanks(unittest.IsolatedAsyncioTestCase):
    async def test_independent_admission_and_overlapping_calls(self):
        async with banks() as (f, first, second):
            a = await f.open(await f.submit(bank="fixture"))
            b = await f.open(await f.submit(bank="second"))
            self.assertNotEqual(a["session_id"], b["session_id"])
            self.assertEqual(
                {s.bank.profile_digest for s in f.sessions},
                {first.bank.profile_digest, second.bank.profile_digest},
            )
            self.assertEqual(
                {s.private for s in f.sessions}, {first.private, second.private}
            )
            self.assertNotEqual(
                f.sessions[0].scope.session, f.sessions[1].scope.session
            )
            self.assertIsNot(f.sessions[0].host, f.sessions[1].host)
            self.assertEqual((await f.submit(bank="fixture"))["status"], "blocked")
            self.assertEqual((await f.tool("close_get"))["status"], "blocked")
            self.assertEqual(
                (
                    await f.tool(
                        "close_get",
                        {"session_id": a["session_id"], "bank_id": "second"},
                    )
                )["status"],
                "blocked",
            )
            self.assertEqual(
                (
                    await f.tool(
                        "call_get",
                        {
                            **identity(a),
                            "bank_id": "second",
                            "tool": "second_index",
                            "arguments": {},
                        },
                    )
                )["status"],
                "blocked",
            )
            inventory = (await f.tool("list_routes"))["data"]
            self.assertEqual(
                {x["session_id"] for x in inventory["active_get_sessions"]},
                {a["session_id"], b["session_id"]},
            )
            entered, release = asyncio.Event(), asyncio.Event()
            original = f.rpc

            async def delay(session, method, params, **kwargs):
                if next(iter(session.prices)).bank == "fixture":
                    entered.set()
                    await release.wait()
                return await original(session, method, params, **kwargs)

            f.rpc = delay
            slow = asyncio.create_task(read(f, a))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                fast = await asyncio.wait_for(read(f, b), 2)
                self.assertEqual(fast["status"], "ok")
                self.assertEqual(
                    fast["data"]["result"]["data"]["facility"], "second facility"
                )
                self.assertFalse(slow.done())
                closed = await asyncio.wait_for(f.tool("close_get", identity(b)), 2)
                self.assertEqual(closed["status"], "ok")
                self.assertEqual(closed["data"]["session_id"], b["session_id"])
                self.assertFalse(slow.done())
            finally:
                release.set()
                result = await slow
            self.assertEqual(result["status"], "ok")
            self.assertEqual(
                result["data"]["result"]["data"]["facility"], "fixture facility"
            )
            closed = await f.tool("close_get", identity(a))
            self.assertEqual(closed["status"], "ok")
            self.assertEqual({r.bank for _, r in f.receipts}, {"fixture", "second"})
            self.assertTrue(all(r.settled for _, r in f.receipts))
            self.assertTrue(all(h.closed for h in f.hosts))
            self.assertEqual(
                (await f.tool("list_routes"))["data"]["active_get_sessions"], []
            )

    async def test_failure_does_not_close_other_bank(self):
        async with banks() as (f, _, _):
            a = await f.open(await f.submit(bank="fixture"))
            b = await f.open(await f.submit(bank="second"))
            original = f.rpc

            async def fail_one(session, method, params, **kwargs):
                if next(iter(session.prices)).bank == "fixture":
                    raise Denied("fixture_failure")
                return await original(session, method, params, **kwargs)

            f.rpc = fail_one
            self.assertEqual((await read(f, a))["status"], "blocked")
            other = await read(f, b)
            self.assertEqual(other["status"], "ok")
            self.assertEqual(
                other["data"]["result"]["data"]["facility"], "second facility"
            )
            closed = await f.tool("close_get", identity(b))
            self.assertEqual(closed["status"], "ok")
            self.assertEqual(closed["data"]["session_id"], b["session_id"])
            self.assertTrue(
                any(r.bank == "second" and r.settled for _, r in f.receipts)
            )
            self.assertTrue(all(h.closed for h in f.hosts))

    async def test_revocation_is_local_and_inventory_remains_available(self):
        async with banks() as (f, first, _):
            a = await f.open(await f.submit(bank="fixture"))
            b = await f.open(await f.submit(bank="second"))
            f.app.state.adviser_read["fixture"] = replace(
                first, policy=replace(first.policy, execution_allowed=False)
            )
            inventory = await f.tool("list_routes")
            self.assertEqual(inventory["status"], "ok")
            self.assertEqual(
                [x["bank_id"] for x in inventory["data"]["active_get_sessions"]],
                ["second"],
            )
            self.assertEqual((await read(f, a))["status"], "blocked")
            self.assertEqual((await read(f, b))["status"], "ok")
            self.assertEqual((await f.tool("close_get", identity(b)))["status"], "ok")
            await f.wait_clean()
            self.assertTrue(all(h.closed for h in f.hosts))

    async def test_slow_admission_does_not_block_second_bank(self):
        async with banks() as (f, _, _):
            entered, release = asyncio.Event(), asyncio.Event()
            original = f.start

            async def delay_one(session, folder):
                if next(iter(session.prices)).bank == "fixture":
                    entered.set()
                    await release.wait()
                return await original(session, folder)

            f.start = delay_one
            slow = asyncio.create_task(f.submit(bank="fixture"))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                b = await f.open(await asyncio.wait_for(f.submit(bank="second"), 2))
                self.assertEqual((await read(f, b))["status"], "ok")
                self.assertEqual(
                    (await f.tool("close_get", identity(b)))["status"], "ok"
                )
                self.assertFalse(slow.done())
            finally:
                release.set()
            a = await f.open(await slow)
            self.assertEqual((await read(f, a))["status"], "ok")
            self.assertEqual((await f.tool("close_get", identity(a)))["status"], "ok")

    async def test_protocol_shutdown_reaps_both_bank_workers(self):
        async with banks() as (f, _, _):
            await f.open(await f.submit(bank="fixture"))
            await f.open(await f.submit(bank="second"))
            self.assertEqual(len(f.tunnel.reads), 2)
        self.assertFalse(f.tunnel.reads)
        self.assertFalse(f.tunnel.submissions)
        self.assertTrue(all(h.closed for h in f.hosts))

    async def test_exact_post_session_is_independent_of_inflight_get(self):
        class Route:
            def __init__(self, bank, tool):
                self.bank, self.tool = bank, tool
                self.arguments = () if tool == "index" else (("city", 4),)

        class Session:
            def __init__(self, bank, post=False):
                self.route = Route(bank, "branches" if post else "index")
                self.prices = {self.route: 1}
                self.bank = SimpleNamespace(
                    read_contract=b"controlled" if post else None, durable=None
                )
                self.prefix = bank + "_"
                self.runtime = SimpleNamespace(
                    SPECS={
                        self.route.tool: SimpleNamespace(
                            json_schema=lambda: {"type": "object"}
                        )
                    }
                )
                self.calls, self.receipts = [], []
                self.entered, self.release = asyncio.Event(), asyncio.Event()
                if post:
                    self.release.set()
                self.cancelled = False

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                self.receipts.append(
                    SimpleNamespace(
                        bank=self.route.bank,
                        completed=not args[0],
                        settled=True,
                        calls=len(self.calls),
                        requests=len(self.calls),
                        decoded_bytes=len(self.calls),
                    )
                )

            def operation_remaining(self):
                return 10

            def _check(self, route):
                if self.cancelled:
                    raise Denied("cancelled")
                return 1

            def cancel(self):
                self.cancelled = True

            async def call(self, tool, args):
                self.entered.set()
                await self.release.wait()
                self.calls.append((tool, args))
                return {"bank": self.route.bank, "tool": tool}

        tunnel = AdviserTunnel()
        get, post = Session("alpha"), Session("beta", post=True)
        slow = None
        try:
            a = await tunnel.submit(get, "controlled GET", "a", get.receipts)
            b = await tunnel.submit(post, "controlled POST", "b", post.receipts)
            await tunnel.start(a["session_id"], "alpha")
            slow = asyncio.create_task(
                tunnel.call_get(a["session_id"], "alpha", "alpha_index", {})
            )
            await asyncio.wait_for(get.entered.wait(), 2)
            with self.assertRaises(Denied):
                await tunnel.call_post("beta", "branches", {"city": 4}, a["session_id"])
            with self.assertRaises(Denied):
                await tunnel.call_post("beta", "branches", {"city": 5}, b["session_id"])
            result = await asyncio.wait_for(
                tunnel.call_post("beta", "branches", {"city": 4}, b["session_id"]), 2
            )
            self.assertEqual(result["session_id"], b["session_id"])
            self.assertEqual(result["result"]["bank"], "beta")
            self.assertTrue(result["accounting"]["settled"])
            self.assertFalse(slow.done())
            get.release.set()
            self.assertEqual((await slow)["result"]["bank"], "alpha")
            self.assertEqual(
                (await tunnel.close(a["session_id"], "alpha"))["bank_id"], "alpha"
            )
            self.assertEqual(len(post.calls), 1)
            self.assertEqual(len(get.calls), 1)
        finally:
            get.release.set()
            if slow is not None and not slow.done():
                await asyncio.gather(slow, return_exceptions=True)
            await tunnel.shutdown()

    async def test_one_carrier_request_dispatches_two_bank_sessions_in_parallel(self):
        async with banks() as (f, _, _):
            a = await f.open(await f.submit(bank="fixture"))
            b = await f.open(await f.submit(bank="second"))
            entered, fast_done, release = (
                asyncio.Event(),
                asyncio.Event(),
                asyncio.Event(),
            )
            original = f.rpc

            async def delay_one(session, method, params, **kwargs):
                bank = next(iter(session.prices)).bank
                if bank == "fixture":
                    entered.set()
                    await release.wait()
                value = await original(session, method, params, **kwargs)
                if bank == "second":
                    fast_done.set()
                return value

            f.rpc = delay_one
            ops = [
                {
                    **identity(x),
                    "mode": "get",
                    "tool": x["bank_id"] + "_index",
                    "arguments": {},
                }
                for x in (a, b)
            ]
            batch = asyncio.create_task(f.tool("call_parallel", {"operations": ops}))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                await asyncio.wait_for(fast_done.wait(), 2)
                self.assertFalse(batch.done())
            finally:
                release.set()
                result = await batch
            self.assertEqual(result["status"], "ok")
            rows = result["data"]["results"]
            self.assertEqual(
                [x["session_id"] for x in rows], [a["session_id"], b["session_id"]]
            )
            self.assertEqual(
                [x["data"]["result"]["data"]["facility"] for x in rows],
                ["fixture facility", "second facility"],
            )
            self.assertTrue(all(x["status"] == "ok" for x in rows))
            self.assertEqual((await f.tool("close_get", identity(a)))["status"], "ok")
            self.assertEqual((await f.tool("close_get", identity(b)))["status"], "ok")
            self.assertEqual(
                {(r.bank, r.calls, r.requests, r.settled) for _, r in f.receipts},
                {("fixture", 1, 1, True), ("second", 1, 1, True)},
            )

    async def test_one_carrier_failure_remains_local_to_selected_bank(self):
        async with banks() as (f, _, _):
            a = await f.open(await f.submit(bank="fixture"))
            b = await f.open(await f.submit(bank="second"))
            original = f.rpc

            async def fail_one(session, method, params, **kwargs):
                if next(iter(session.prices)).bank == "fixture":
                    raise Denied("fixture_failure")
                return await original(session, method, params, **kwargs)

            f.rpc = fail_one
            ops = [
                {
                    **identity(x),
                    "mode": "get",
                    "tool": x["bank_id"] + "_index",
                    "arguments": {},
                }
                for x in (a, b)
            ]
            result = await f.tool("call_parallel", {"operations": ops})
            rows = result["data"]["results"]
            self.assertEqual(
                [(x["bank_id"], x["status"]) for x in rows],
                [("fixture", "blocked"), ("second", "ok")],
            )
            self.assertEqual((await f.tool("close_get", identity(b)))["status"], "ok")
            self.assertTrue(
                any(r.bank == "second" and r.settled for _, r in f.receipts)
            )
