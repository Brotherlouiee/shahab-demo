import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.accounts.access import AccessFailure
from backend.app.accounts.public_read import Denied, ReadScope
from backend.app.application.mcp_session import PublishedBank, SessionV2
from backend.app.application.source_access import retrieve_mcp
from backend.tests import test_public_read


class Boundary:
    def __init__(self):
        self.events = []

    def remaining(self):
        return 2

    def handle(self, owner, method, args):
        self.events.append(method)
        return method != "reserve" or args["max_response_bytes"] <= 3


class LocalSession(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.fixture = test_public_read.PublicRead()
        self.fixture.setUp()
        self.route = self.fixture.a
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.profile = json.dumps(dict(bank_id="fixture", official_domains=["bank.example.org"], runtime={})).encode()
        self.bank = PublishedBank(self.profile, sha256(self.profile).hexdigest(), {}, {}, 2, 6, 8, 2)
        self.fixture.policy = replace(self.fixture.policy, mcp_binding=self.bank.binding())
        self.session = self.new_session()
        self.args = dict(
            bank_id=self.route.bank,
            method="GET",
            exact_url=self.route.destination,
            deadline_seconds=1,
            max_response_bytes=3,
        )

    def new_session(self):
        fixture = self.fixture
        scope = ReadScope(fixture.access, fixture.token, lambda actor: fixture.policy, lambda: fixture.now)
        return SessionV2(scope, {self.route: 1}, self.bank, SimpleNamespace(parse=json.loads), self.root, Mock())

    def bind(self):
        session = self.session
        session.scope.claim()
        session.owner = asyncio.current_task()
        session.scope.check(self.route, starting=True)
        session.current = self.route
        return session._bind(Boundary)()

    async def test_veto_between_dispatches_allows_settlement(self):
        host = self.bind()
        self.assertTrue(await asyncio.to_thread(host.handle, "worker", "reserve", self.args))
        self.fixture.policy = None
        self.assertFalse(await asyncio.to_thread(host.handle, "worker", "reserve", self.args))
        for method in ("record", "settle"):
            self.assertTrue(await asyncio.to_thread(host.handle, "worker", method, {}))
        self.assertEqual(host.events, ["reserve", "record", "settle"])
        self.assertTrue(self.session.cancelled.is_set())

    async def test_local_ceiling_and_scope(self):
        host = self.bind()
        self.assertFalse(await asyncio.to_thread(host.handle, "w", "reserve", self.args | dict(max_response_bytes=4)))
        self.assertFalse(await asyncio.to_thread(host.handle, "w", "reserve", self.args | dict(bank_id="other")))
        self.assertEqual(host.events, ["reserve"])

    async def test_expiry(self):
        host = self.bind()
        self.fixture.now = self.fixture.policy.ttl_ns
        self.assertFalse(await asyncio.to_thread(host.handle, "w", "reserve", self.args))
        self.assertFalse(host.events)

    async def test_legacy_or_wrong_binding_does_not_authorize(self):
        host = self.bind()
        self.session.bank = replace(self.bank, calls=1)
        self.assertFalse(await asyncio.to_thread(host.handle, "w", "reserve", self.args))
        self.assertFalse(host.events)

    async def test_owner_cancellation(self):
        host = self.bind()
        self.session.cancel()
        self.assertFalse(await asyncio.to_thread(host.handle, "w", "reserve", self.args))
        self.assertFalse(host.events)

    async def test_initialization_failure_closes_scope(self):
        with patch.object(self.session, "_start", side_effect=Denied("invalid")):
            with self.assertRaises(Denied):
                async with self.session:
                    self.fail()
        self.assertTrue(self.session.scope.closed)
        with self.assertRaises(Denied):
            await self.session.__aenter__()

    async def test_reject_unlisted_arguments(self):
        self.bind()
        self.session.current = None
        self.session.prefix = "fixture_"
        with self.assertRaises(Denied):
            await self.session.call("fixture_index", {"url": "https://example.invalid/"})
        self.assertTrue(self.session.failed)

    async def test_agent_has_no_implicit_call(self):
        async def start(folder):
            self.session.scope.check(self.route, starting=True)
            self.session.prefix = "fixture_"
            self.session.runtime.SPECS = {"index": SimpleNamespace(json_schema=lambda: {})}

        async def decide(question, tools, call):
            self.assertEqual(question, "natural question")
            self.assertEqual(list(tools), ["fixture_index"])
            return "unverified"

        with patch.object(self.session, "_start", start), patch.object(self.session, "remaining", return_value=2):
            with self.assertRaisesRegex(Denied, "incomplete"):
                await retrieve_mcp(self.session, "natural question", decide)
        self.assertTrue(self.session.scope.closed)

    async def test_final_revoke_prevents_answer_and_clears_state(self):
        self.bind()
        self.session.current = None

        async def revoke():
            self.fixture.policy = None

        with patch.object(self.session, "_settle", revoke):
            with self.assertRaisesRegex(Denied, "unauthorized"):
                await self.session.__aexit__(None, None, None)
        self.assertTrue(self.session.scope.closed)
        self.assertFalse(self.session.prices)
        self.assertIsNone(self.session.owner)

    async def test_audit_failure_cleans_private_directory(self):
        async def start(folder):
            self.session.scope.check(self.route, starting=True)
            (folder / "test").write_text("private")

        with patch.object(self.session, "_start", start), patch.object(self.session, "_settle", side_effect=OSError):
            with self.assertRaises(OSError):
                async with self.session:
                    self.assertTrue(self.session.folder.exists())
        self.assertFalse(self.session.folder.exists())
        self.assertTrue(self.session.scope.closed)

    async def test_stalled_decision_is_cancelled(self):
        async def start(folder):
            self.session.scope.check(self.route, starting=True)
            self.session.prefix = "fixture_"
            self.session.runtime.SPECS = {"index": SimpleNamespace(json_schema=lambda: {})}

        async def decide(question, tools, call):
            await asyncio.Event().wait()

        with patch.object(self.session, "_start", start), patch.object(self.session, "remaining", return_value=0):
            with self.assertRaises(TimeoutError):
                await retrieve_mcp(self.session, "question", decide)
        self.assertTrue(self.session.scope.closed)
        self.assertFalse(self.session.folder.exists())

    async def test_identity_required_without_manual_session(self):
        session = SessionV2.from_backend(
            self.fixture.access,
            "unknown",
            lambda actor: self.fixture.policy,
            {self.route: 1},
            self.bank,
            self.session.runtime,
            self.root,
            Mock(),
        )
        self.assertIsNone(session.scope.session)
        session.scope.claim()
        with self.assertRaises(AccessFailure):
            session.scope.check(self.route, starting=True)
        self.assertIsNone(session.scope.session)

    def test_lower_response_limit_never_expands_host(self):
        self.assertEqual(SessionV2._response_ceiling(4096, 2048), 2048)
        self.assertEqual(SessionV2._response_ceiling(2048, 4096), 2048)
        with self.assertRaises(Denied):
            SessionV2._response_ceiling(4096, 1023)

    async def test_repeated_cancel_cannot_interrupt_settlement(self):
        entered = asyncio.Event()
        release = asyncio.Event()
        settled = asyncio.Event()

        async def settle():
            entered.set()
            await release.wait()
            settled.set()

        self.session.failed = True
        with patch.object(self.session, "_settle", settle):
            task = asyncio.create_task(self.session._finish())
            await entered.wait()
            for _ in range(3):
                task.cancel()
                await asyncio.sleep(0)
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(settled.is_set())
        self.assertTrue(self.session.scope.closed)

    async def test_multi_destination_requires_same_tool_and_current_permission(self):
        extra = replace(self.route, destination="https://example.invalid/second")
        routes = frozenset((self.route, extra))
        self.fixture.policy = replace(self.fixture.policy, routes=routes, published=routes, live_need=routes)
        self.session.prices[extra] = 1
        host = self.bind()
        args = self.args | dict(exact_url=extra.destination)
        self.assertTrue(await asyncio.to_thread(host.handle, "w", "reserve", args))
        self.fixture.policy = replace(self.fixture.policy, live_need=frozenset((self.route,)))
        self.assertFalse(await asyncio.to_thread(host.handle, "w", "reserve", args))
        self.assertEqual(host.events, ["reserve"])
