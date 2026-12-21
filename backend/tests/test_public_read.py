import asyncio
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from backend.app.accounts.access import AccountAccess, MockOtpProvider
from backend.app.accounts.public_read import Denied, ReadPolicyV1, ReadScope, Route
from backend.app.application.source_access import HostBinding, Retrieval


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

    async def test_host_veto(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "c02-test"
            folder.mkdir()
            check = folder / "check.json"
            reply = folder / "continue.sig"
            empty = sha256(b"").hexdigest()
            binding = HostBinding(self.a, "run", "mission", "read_source", "GET", 0, empty, root, lambda _: b"s" * 64)
            challenge = dict(
                protocol="c02-v1",
                run="run",
                mission="mission",
                bank="fixture",
                index=1,
                nonce="a" * 32,
                operation="read_source",
                method="GET",
                size=0,
                ceiling=3,
                body_hash=empty,
                destination=sha256(self.a.destination.encode()).hexdigest(),
            )

            @asynccontextmanager
            async def source(route, limit):
                async def chunks():
                    for delta in (
                        dict(method="POST"),
                        dict(run="other"),
                        dict(ceiling=7),
                        dict(index=2),
                        dict(body_hash="0" * 64),
                    ):
                        check.write_text(json.dumps(challenge | delta))
                        with self.assertRaises(Denied):
                            retrieval.answer_host(binding, folder)
                        self.assertFalse(reply.exists())
                    check.write_text(json.dumps(challenge))
                    retrieval.answer_host(binding, folder)
                    self.assertEqual(reply.read_bytes(), b"s" * 64)
                    reply.unlink()
                    with self.assertRaises(Denied):
                        retrieval.answer_host(binding, folder)
                    check.write_text(json.dumps(challenge | dict(index=2, nonce="b" * 32)))
                    self.policy = None
                    retrieval.answer_host(binding, folder)
                    yield b"unreachable"
                yield chunks()

            self.source = source
            async with self.retrieval() as retrieval:
                with self.assertRaisesRegex(Denied, "unauthorized"):
                    await retrieval.read(self.a)
            self.assertFalse(reply.exists())
            with self.assertRaisesRegex(Denied, "inactive"):
                retrieval.answer_host(binding, folder)
