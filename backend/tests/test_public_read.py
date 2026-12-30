import asyncio
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

from backend.app.accounts.access import AccountAccess, MockOtpProvider
from backend.app.accounts.public_read import Denied, ReadPolicyV1, ReadScope, Route
from backend.app.application.source_access import Availability, Retrieval


class PublicRead(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 0
        self.access = AccountAccess(MockOtpProvider())
        code = self.access.request_code("09000000000", "local")
        self.token = self.access.verify_code(code, "123456")
        self.actor = uuid4()
        self.access.bind_account(self.token, self.actor)
        self.a = Route("banking", "fixture", "index", "https://example.invalid/index", (), "products", "read")
        self.b = replace(self.a, tool="detail", destination="https://example.invalid/detail")
        self.routes = frozenset((self.a, self.b))
        self.policy = ReadPolicyV1(
            self.actor,
            uuid4(),
            "reader",
            "fixture",
            "adviser.public",
            "v1",
            self.routes,
            True,
            10**11,
            10**11,
            10**10,
            2,
            6,
            2,
            1,
            "banking",
            "adviser",
            self.routes,
            self.routes,
            True,
            True,
        )
        self.events = []
        self.calls = []
        self.cleanup = 0
        self.mode = ""

    @asynccontextmanager
    async def source(self, route, limit):
        self.calls.append((route, limit))

        async def chunks():
            if self.mode == "disconnect":
                raise OSError("private")
            if self.mode == "slow":
                await asyncio.sleep(10)
            if self.mode == "cancel":
                raise asyncio.CancelledError
            if self.mode == "revoked":
                self.policy = None
            yield b"abc"

        try:
            yield chunks()
        finally:
            self.cleanup += 1

    def retrieval(self):
        self.scope = ReadScope(self.access, self.token, lambda actor: self.policy, lambda: self.now)
        return Retrieval(self.scope, self.routes, dict.fromkeys(self.routes, 1), self.source, self.events.append)

    async def test_rotation(self):
        async with self.retrieval() as read:
            result = await read.read(self.a)
            self.assertEqual((result.source, result.raw), (self.a.destination, b"abc"))
            first = self.scope.session
            self.now += self.policy.ttl_ns
            await read.read(self.b)
            self.assertNotEqual(first, self.scope.session)
        self.assertEqual(self.calls, [(self.a, 6), (self.b, 3)])
        self.assertEqual(self.events[-1].received, 6)
        self.assertEqual(self.cleanup, 2)
        self.assertIsNone(self.scope.session)

    async def test_no_authority(self):
        initial = self.policy
        for changes in (
            dict(execution_allowed=False),
            dict(consent_until=0),
            dict(authority_until=0),
            dict(actor=uuid4()),
            dict(routes=frozenset()),
            dict(renewals=-1),
            dict(cost_limit=0),
            dict(requests=0),
            dict(byte_limit=0),
            dict(purpose="transfer"),
        ):
            self.policy = replace(initial, **changes)
            with self.assertRaises(Denied):
                async with self.retrieval() as read:
                    await read.read(self.a)
        self.assertFalse(self.calls)

    async def test_forgery(self):
        for changes in (
            dict(domain="other"),
            dict(bank="other"),
            dict(tool="write"),
            dict(destination="https://other.invalid"),
            dict(arguments=(("token", "private"),)),
        ):
            with self.assertRaises(Denied):
                async with self.retrieval() as read:
                    await read.read(replace(self.a, **changes))
        self.assertFalse(self.calls)
        self.assertNotIn("private", repr(self.events))

    async def test_change(self):
        initial = self.policy
        for changes in (dict(role="other"), dict(plan="other"), dict(revision="2"), dict(tenant=uuid4())):
            self.policy = initial
            with self.assertRaisesRegex(Denied, "policy_changed"):
                async with self.retrieval() as read:
                    await read.read(self.a)
                    self.policy = replace(initial, **changes)
                    await read.read(self.b)
        self.assertEqual(len(self.calls), 4)

    async def test_logout(self):
        with self.assertRaisesRegex(Denied, "identity"):
            async with self.retrieval() as read:
                await read.read(self.a)
                self.access.revoke(self.token)
                await read.read(self.b)
        self.assertEqual(len(self.calls), 1)

    async def test_limits(self):
        initial = self.policy
        for changes, reason in (
            (dict(requests=1), "budget"),
            (dict(byte_limit=3), "budget"),
            (dict(cost_limit=1), "cost"),
            (dict(renewals=0), "session_expired"),
            (dict(consent_until=10**10), "expired"),
        ):
            self.now = 0
            self.policy = replace(initial, **changes)
            with self.assertRaisesRegex(Denied, reason):
                async with self.retrieval() as read:
                    await read.read(self.a)
                    self.now = 10**10
                    await read.read(self.b)
        self.assertEqual(len(self.calls), 5)

    async def test_interrupt(self):
        for mode, reason in (("revoked", "unauthorized"), ("disconnect", "source_failure"), ("slow", "timeout")):
            self.mode = mode
            if mode == "slow":
                self.policy = replace(self.policy, ttl_ns=10**7)
            previous = self.policy
            with self.assertRaisesRegex(Denied, reason):
                async with self.retrieval() as read:
                    await read.read(self.a)
            self.policy = previous
            with self.assertRaises(Denied):
                await read.read(self.a)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.cleanup, 3)
        self.assertNotIn("private", repr(self.events))

    async def test_cancel(self):
        self.mode = "cancel"
        with self.assertRaises(asyncio.CancelledError):
            async with self.retrieval() as read:
                await read.read(self.a)
        self.assertEqual(self.cleanup, 1)
        self.assertTrue(self.scope.closed)
        self.assertEqual(self.events[-1].status, "cancelled")

    async def test_duplicate(self):
        with self.assertRaisesRegex(Denied, "duplicate"):
            async with self.retrieval() as read:
                await read.read(self.a)
                await read.read(self.a)
        self.assertEqual(len(self.calls), 1)

    async def test_oversize(self):
        self.policy = replace(self.policy, byte_limit=2)
        with self.assertRaisesRegex(Denied, "oversize"):
            async with self.retrieval() as read:
                await read.read(self.a)
        self.assertEqual(self.events[-1].received, 3)
        self.assertEqual(self.cleanup, 1)

    async def test_scope_cannot_reset_budget(self):
        async with self.retrieval():
            with self.assertRaisesRegex(Denied, "closed"):
                async with Retrieval(self.scope, self.routes, {self.a: 1}, self.source, self.events.append):
                    self.fail("double claim")

    async def test_revoke_before_dispatch(self):
        def revoke(event):
            self.events.append(event)
            self.policy = None

        self.retrieval()
        with self.assertRaisesRegex(Denied, "unauthorized"):
            async with Retrieval(self.scope, self.routes, {self.a: 1}, self.source, revoke) as read:
                await read.read(self.a)
        self.assertFalse(self.calls)
        self.assertTrue(self.scope.closed)

    async def test_suppressed_errors_never_release_prefix(self):
        for failure in (OSError("private"), asyncio.CancelledError(), TimeoutError()):

            @asynccontextmanager
            async def suppressing(route, limit, error=failure):
                async def chunks():
                    yield b"prefix"
                    raise error

                try:
                    yield chunks()
                except BaseException:
                    return

            self.source = suppressing
            expected = asyncio.CancelledError if isinstance(failure, asyncio.CancelledError) else Denied
            with self.assertRaises(expected):
                async with self.retrieval() as read:
                    await read.read(self.a)
            self.assertTrue(self.scope.closed)
            self.assertNotIn("received", [event.status for event in self.events])

    async def test_revoke_at_receipt(self):
        def revoke(event):
            self.events.append(event)
            if event.status == "received":
                self.policy = None

        self.retrieval()
        with self.assertRaisesRegex(Denied, "unauthorized"):
            async with Retrieval(self.scope, self.routes, {self.a: 1}, self.source, revoke) as read:
                await read.read(self.a)
        self.assertTrue(self.scope.closed)
        self.assertEqual(self.events[-1].status, "unauthorized")

    async def test_audit_error_on_close(self):
        def broken(event):
            raise RuntimeError("private")

        self.retrieval()
        with self.assertRaisesRegex(Denied, "^audit$"):
            async with Retrieval(self.scope, self.routes, {}, self.source, broken):
                pass
        self.assertTrue(self.scope.closed)

    async def test_cancel_survives_audit_error(self):
        def broken(event):
            if event.status == "cancelled":
                raise RuntimeError("private")

        self.mode = "cancel"
        self.retrieval()
        with self.assertRaises(asyncio.CancelledError):
            async with Retrieval(self.scope, self.routes, {self.a: 1}, self.source, broken) as read:
                await read.read(self.a)
        self.assertTrue(self.scope.closed)
        self.assertEqual(self.cleanup, 1)

    async def test_no_read_from_login_or_catalog_alone(self):
        for changes, reason in (
            (dict(published=frozenset()), "unpublished"),
            (dict(live_need=frozenset()), "no_live_need"),
            (dict(experience_mode="assistant"), "context"),
            (dict(domain="another"), "context"),
            (dict(plan_entitled=False), "unauthorized"),
            (dict(source_permitted=False), "unauthorized"),
        ):
            initial = self.policy
            self.policy = replace(initial, **changes)
            with self.assertRaisesRegex(Denied, reason):
                async with self.retrieval() as read:
                    await read.read(self.a)
            self.policy = initial
        self.assertFalse(self.calls)

    async def test_untrusted_text_never_extends_permissions(self):
        @asynccontextmanager
        async def untrusted(route, limit):
            async def chunks():
                yield b"write!"

            yield chunks()

        self.source = untrusted
        async with self.retrieval() as read:
            result = await read.read(self.a)
            self.assertNotIn("write!", repr(result))
            with self.assertRaisesRegex(Denied, "not_accepted"):
                await read.read(replace(self.a, capability="write"))
        self.assertNotIn("write!", repr(self.events))

    async def test_cancel_running_worker(self):
        started = asyncio.Event()

        @asynccontextmanager
        async def stalled(route, limit):
            async def chunks():
                started.set()
                await asyncio.Event().wait()
                yield b"never"

            try:
                yield chunks()
            finally:
                self.cleanup += 1

        async def worker():
            async with self.retrieval() as read:
                await read.read(self.a)

        self.source = stalled
        task = asyncio.create_task(worker())
        await asyncio.wait_for(started.wait(), 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.scope.closed)
        self.assertEqual(self.cleanup, 1)
        self.assertEqual(self.events[-1].status, "cancelled")

    async def test_other_task_cannot_borrow_scope(self):
        async with self.retrieval() as read:
            with self.assertRaisesRegex(Denied, "inactive"):
                await asyncio.create_task(read.read(self.a))
            self.assertFalse(self.calls)

    async def test_revoke_after_partial_body(self):
        @asynccontextmanager
        async def changed(route, limit):
            async def chunks():
                yield b"a"
                self.policy = replace(self.policy, execution_allowed=False)
                yield b"b"

            yield chunks()

        self.source = changed
        with self.assertRaisesRegex(Denied, "unauthorized"):
            async with self.retrieval() as read:
                await read.read(self.a)
        self.assertEqual(self.events[-1].received, 2)
        self.assertNotIn("received", [event.status for event in self.events])

    async def test_cancel_during_reservation(self):
        def cancel(event):
            self.events.append(event)
            if event.status == "reserved":
                asyncio.current_task().cancel()

        async def worker():
            self.retrieval()
            async with Retrieval(self.scope, self.routes, {self.a: 1}, self.source, cancel) as read:
                await read.read(self.a)

        with self.assertRaises(asyncio.CancelledError):
            await asyncio.create_task(worker())
        self.assertFalse(self.calls)
        self.assertTrue(self.scope.closed)

    async def test_bank_inventory_is_not_a_grant(self):
        for bank in ("fixture", "another"):
            route = replace(self.a, bank=bank)
            self.routes = frozenset((route,))
            self.policy = replace(self.policy, routes=self.routes, published=self.routes, live_need=self.routes)
            calls = []

            async def discover(name, args, bank=bank, calls=calls):
                calls.append((name, args))
                tools = [dict(name="index", input_schema={})]
                rows = [dict(bank_id=b, session_id="one", tools=tools) for b in (bank, "unrelated")]
                data = dict(active_get=None, get_sessions=rows, post_actions=[])
                return SimpleNamespace(isError=False, structuredContent=dict(status="ok", data=data))

            async with self.retrieval() as retrieval:
                self.assertEqual(await retrieval.inspect_launcher(route, discover), Availability(1, 0))
                with self.assertRaises(Denied):
                    await retrieval.read(route)
            self.assertEqual(calls, [("list_routes", {})])
            self.assertEqual(self.events[-1].status, "inventory_only")
            self.assertFalse(self.calls)

    async def test_exact_post_inventory_and_revocation(self):
        route = replace(self.a, arguments=(("city", "1"),))
        self.routes = frozenset((route,))
        self.policy = replace(self.policy, routes=self.routes, published=self.routes, live_need=self.routes)
        data = dict(active_get=None, get_sessions=[], post_actions=[])

        async def discover(name, args):
            return SimpleNamespace(isError=False, structuredContent=dict(status="ok", data=data))

        for city in ("1", "2"):
            data["post_actions"] = [dict(bank_id=route.bank, tool=route.tool, arguments=dict(city=city))]
            async with self.retrieval() as retrieval:
                result = await retrieval.inspect_launcher(route, discover)
                self.assertEqual(result, Availability(0, int(city == "1")))

        async def revoke(name, args):
            self.policy = None
            return await discover(name, args)

        async with self.retrieval() as retrieval:
            with self.assertRaisesRegex(Denied, "unauthorized"):
                await retrieval.inspect_launcher(route, revoke)
        self.assertTrue(self.scope.closed)
        self.assertFalse(self.calls)

    async def test_inventory_revoke_at_audit(self):
        def revoke(event):
            self.events.append(event)
            if event.status == "inventory_only":
                self.policy = None

        async def discover(name, args):
            data = dict(active_get=None, get_sessions=[], post_actions=[])
            return SimpleNamespace(isError=False, structuredContent=dict(status="ok", data=data))

        self.retrieval()
        async with Retrieval(self.scope, self.routes, {self.a: 1}, self.source, revoke) as read:
            with self.assertRaisesRegex(Denied, "unauthorized"):
                await read.inspect_launcher(self.a, discover)
        self.assertTrue(self.scope.closed)
        self.assertEqual(self.events[-1].status, "unauthorized")

    async def test_inventory_failure_and_cancellation(self):
        async def failure(name, args):
            raise Denied("private")

        async with self.retrieval() as read:
            with self.assertRaisesRegex(Denied, "^discovery_failed$"):
                await read.inspect_launcher(self.a, failure)
        self.assertTrue(self.scope.closed)
        entered = asyncio.Event()

        async def waiting(name, args):
            entered.set()
            await asyncio.Event().wait()

        async def run():
            async with self.retrieval() as read:
                await read.inspect_launcher(self.a, waiting)

        task = asyncio.create_task(run())
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(self.scope.closed)
        self.assertEqual(self.events[-1].status, "cancelled")
        self.assertFalse(self.calls)

    async def test_sdk_inventory_and_mixed_fields(self):
        data = dict(active_get=None, get_sessions=[], post_actions=[], bank_dispatch_enabled=False)
        reply = SimpleNamespace(is_error=False, structured_content=dict(status="ok", data=data))

        async def discover(name, args):
            return reply

        async with self.retrieval() as read:
            self.assertEqual(await read.inspect_launcher(self.a, discover), Availability(0, 0))
        reply.isError = True
        async with self.retrieval() as read:
            with self.assertRaisesRegex(Denied, "discovery_failed"):
                await read.inspect_launcher(self.a, discover)
        del reply.isError
        reply.is_error = True
        async with self.retrieval() as read:
            with self.assertRaisesRegex(Denied, "discovery_failed"):
                await read.inspect_launcher(self.a, discover)
        self.assertFalse(self.calls)
