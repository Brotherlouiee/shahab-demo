import asyncio
import hashlib
import json
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.accounts.access import AccessFailure
from backend.app.accounts.public_read import Denied, ReadScope
from backend.app.application.mcp_session import PublishedBank, SessionV2, _rar_worker_failure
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
        self.bank = PublishedBank(self.profile, sha256(self.profile).hexdigest(), {}, {}, 2, 6, 25, 2)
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

    async def test_ordinary_browser_noncontent_is_typed_denial_not_completed_delivery(self):
        try:
            from backend.app.application.ordinary_browser_orchestration import (
                InitialBrowserResult,
                TrustedInitialBrowserOrchestrator,
            )
        except ImportError:
            self.skipTest("exact Core required")
        for outcome in ("interactive_blocked", "intermediary_budget_exhausted"):
            session = self.new_session()
            session.folder = self.root
            session.bank = replace(session.bank, artifact={"version": "fixture"})
            session.host = SimpleNamespace(requests=1, failure=None, active={}, reserved=0)
            runner = object.__new__(TrustedInitialBrowserOrchestrator)
            session.runtime.ordinary_browser_orchestrator = runner
            route = replace(self.route, tool="open_site")
            result = InitialBrowserResult(outcome, True, "a" * 64, None)
            with (
                patch.object(runner, "run", return_value=result),
                patch.object(session, "_check", return_value=1),
                self.assertRaisesRegex(Denied, "^ordinary_browser_" + outcome + "$"),
            ):
                await session._call_ordinary_initial(route, {})
            self.assertFalse(session._ordinary_completed)
            self.assertEqual(session.host.requests, 1)

    async def test_ordinary_browser_rechecks_c02_before_actual_core_host_reservation(self):
        try:
            import test_host_authority as core
            from shahab_mcp_core.ordinary_browser_policy import ordinary_browser_allows_request
        except ImportError:
            self.skipTest("exact Core Host required")
        root = "https://public.example.com/"
        now = time.time()
        ordinary = {
            "origin": root.rstrip("/"),
            "initial_url": root,
            "public_ip": "8.8.8.8",
            "approved_at": datetime.fromtimestamp(now - 1, UTC).isoformat(),
            "expires_at": datetime.fromtimestamp(now + 60, UTC).isoformat(),
            "navigation_rules": [{"path": "/", "allowed_query_names": []}],
            "wire_budget": {"total_bytes": 20, "per_connection_bytes": 10},
            "resource_rules": [
                {"path": "/style.css", "allowed_query_names": [], "resource_types": ["Stylesheet"], "methods": ["GET"]}
            ],
        }
        self.assertTrue(ordinary_browser_allows_request(ordinary, root, "GET", "Document"))
        route = replace(self.route, tool="open_site", destination=root)
        bank = replace(self.bank, discovery_scope={"root": root, "ordinary_browser": ordinary})
        self.fixture.policy = replace(
            self.fixture.policy,
            routes=frozenset({route}),
            mcp_binding=bank.binding(),
            published=frozenset({route}),
            live_need=frozenset({route}),
        )
        session = SessionV2(
            ReadScope(
                self.fixture.access, self.fixture.token, lambda actor: self.fixture.policy, lambda: self.fixture.now
            ),
            {route: 1},
            bank,
            SimpleNamespace(get=SimpleNamespace(authority=core)),
            self.root,
            Mock(),
        )
        session.scope.claim()
        session.owner = asyncio.current_task()
        session.scope.check(route, starting=True)
        session.current = route
        session._catalog_arguments = {}
        host = session._bind(core.Host)(
            dict(
                version=1,
                mode="live",
                bank_id=route.bank,
                run_id="session-bound-fixture",
                seconds=10,
                expires=ordinary["expires_at"],
                discovery_scope=bank.discovery_scope,
                response_bytes=3,
                total_bytes=6,
                requests=2,
                seeds=[root],
            ),
            self.root / "ordinary-audit.jsonl",
            10,
            loaded=SimpleNamespace(profile=SimpleNamespace(ordinary_browser=ordinary)),
        )
        session.host = host
        digest = hashlib.sha256(json.dumps(ordinary, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.assertTrue(
            host.bind_ordinary_browser(
                owner="worker", context_id="context", verified_scope_sha256=digest, isolation_proof_sha256="b" * 64
            )
        )
        args = dict(self.args, operation=core.SEED, exact_url=root, request_bytes=0)
        context = ("site_ordinary_browser", route.bank, "context", "request-1")
        try:
            self.assertTrue(
                host.prepare_ordinary_browser_request(
                    owner="worker",
                    context_id="context",
                    request_id="request-1",
                    url=root,
                    verb="GET",
                    resource_type="Document",
                )
            )
            token = await asyncio.to_thread(host.handle, "worker", "reserve", args, catalog_context=context)
            self.assertIsInstance(token, str)
            self.assertEqual(host.requests, 1)
            self.assertEqual(host.reserved, 3)
            wire = await asyncio.to_thread(
                host.reserve_ordinary_wire,
                owner="worker",
                context_id="context",
                request_id="request-1",
                host="public.example.com",
                public_ip="8.8.8.8",
                max_wire_bytes=10,
            )
            self.assertIsInstance(wire, str)
            # Independent authority revoked before the TLS peer can relay.
            self.fixture.policy = None
            self.assertFalse(
                await asyncio.to_thread(
                    host.record_ordinary_wire_peer,
                    owner="worker",
                    context_id="context",
                    token=wire,
                    public_ip="8.8.8.8",
                )
            )
            self.assertTrue(
                host.settle_ordinary_wire(
                    owner="worker", context_id="context", token=wire, sent=0, received=0, outcome="denied"
                )
            )
            self.assertIsNone(
                await asyncio.to_thread(
                    host.reserve_ordinary_wire,
                    owner="worker",
                    context_id="context",
                    request_id="request-1",
                    host="public.example.com",
                    public_ip="8.8.8.8",
                    max_wire_bytes=1,
                )
            )
            self.assertTrue(
                host.prepare_ordinary_browser_request(
                    owner="worker",
                    context_id="context",
                    request_id="request-2",
                    url=root,
                    verb="GET",
                    resource_type="Document",
                )
            )
            second = ("site_ordinary_browser", route.bank, "context", "request-2")
            self.assertFalse(await asyncio.to_thread(host.handle, "worker", "reserve", args, catalog_context=second))
            self.assertTrue(session.cancelled.is_set())
            self.assertEqual(host.requests, 1)
            self.assertTrue(
                host.cancel_ordinary_browser_request(
                    owner="worker",
                    context_id="context",
                    request_id="request-2",
                )
            )
            # Revocation must fence new work, but the previous reservation
            # still settles under the actual Host ledger, without replay.
            self.assertTrue(
                await asyncio.to_thread(
                    host.handle, "worker", "settle", {"token": token, "response_bytes": 0, "outcome": "transport_error"}
                )
            )
            self.assertEqual(host.reserved, 0)
            self.assertTrue(host.close_ordinary_browser_binding(owner="worker"))
        finally:
            await asyncio.to_thread(host.close)
        self.assertFalse(host.failure)

    async def test_authorization_callback_uses_host_deadline(self):
        host = self.bind()
        timeout_seen = []
        original = asyncio.run_coroutine_threadsafe

        def submit(coro, loop):
            future = original(coro, loop)

            class ObservedFuture:
                def result(self, timeout=None):
                    timeout_seen.append(timeout)
                    return future.result(timeout=timeout)

                def cancel(self):
                    return future.cancel()

            return ObservedFuture()

        with (
            patch.object(Boundary, "remaining", return_value=7.5),
            patch.object(asyncio, "run_coroutine_threadsafe", side_effect=submit),
        ):
            self.assertTrue(await asyncio.to_thread(host.handle, "worker", "reserve", self.args))
        self.assertEqual(timeout_seen, [7.5])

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

        with (
            patch.object(self.session, "_start", start),
            patch.object(self.session, "operation_remaining", return_value=2),
        ):
            with self.assertRaisesRegex(Denied, "incomplete"):
                await retrieve_mcp(self.session, "natural question", decide)
        self.assertTrue(self.session.scope.closed)

    async def test_expired_worker_renews_automatically_with_cumulative_budgets(self):
        starts = []
        limits = []
        rpc_calls = []
        session = self.session
        session.runtime.SPECS = {"index": SimpleNamespace(json_schema=lambda: {})}
        session.runtime.Draft202012Validator = lambda schema: SimpleNamespace(is_valid=lambda args: True)

        async def start(folder):
            policy, _ = session.scope.check(self.route, starting=True)
            session.identifier = session.scope.session
            session._generation_calls = 0
            limits.append(session._generation_limits(policy))
            starts.append(session.identifier)
            session.prefix = "fixture_"
            session.host = SimpleNamespace(
                remaining=lambda: 10,
                requests=0,
                used=0,
                failure=False,
                active=False,
                reserved=False,
                flows=[],
            )

        async def settle(*, renewing=False):
            host = session.host
            if host is not None:
                session._total_requests += host.requests
                session._total_bytes += host.used

        async def rpc(method, params, *, notify=False):
            if method == "tools/call":
                rpc_calls.append((params["name"], params["arguments"]))
                session.host.requests += 1
                session.host.used += 3
                return {
                    "isError": False,
                    "structuredContent": {
                        "status": "ok",
                        "freshness": "live",
                        "sources": [{"freshness": "live", "tls_verification": "verified", "status_code": 200}],
                    },
                }
            return {}

        async def decide(question, tools, call):
            self.assertEqual(question, "need live data")
            self.assertEqual(set(tools), {"fixture_index"})
            first = await call("fixture_index", {})
            self.assertEqual(first["status"], "ok")
            self.fixture.now = self.fixture.policy.ttl_ns
            second = await call("fixture_index", {})
            self.assertEqual(second["status"], "ok")
            return "answer"

        with (
            patch.object(session, "_start", start),
            patch.object(session, "_settle", settle),
            patch.object(session, "_rpc", rpc),
        ):
            answer = await retrieve_mcp(session, "need live data", decide)

        self.assertEqual(answer, "answer")
        self.assertEqual(len(starts), 2)
        self.assertNotEqual(starts[0], starts[1])
        self.assertEqual(limits, [(2, 6), (1, 3)])
        self.assertEqual(rpc_calls, [("fixture_index", {}), ("fixture_index", {})])
        self.assertEqual(session.calls, 2)
        self.assertEqual(session._total_requests, 2)
        self.assertEqual(session._total_bytes, 6)

    async def test_renewal_limit_denies_before_another_tool_dispatch(self):
        starts = []
        rpc_calls = []
        session = self.session
        session.bank = replace(session.bank, calls=3)
        self.fixture.policy = replace(self.fixture.policy, mcp_binding=session.bank.binding())
        session.runtime.SPECS = {"index": SimpleNamespace(json_schema=lambda: {})}
        session.runtime.Draft202012Validator = lambda schema: SimpleNamespace(is_valid=lambda args: True)

        async def start(folder):
            session.scope.check(self.route, starting=True)
            starts.append(session.scope.generation)
            session.identifier = session.scope.session
            session.prefix = "fixture_"
            session.host = SimpleNamespace(
                remaining=lambda: 10,
                requests=0,
                used=0,
                failure=False,
                active=False,
                reserved=False,
                flows=[],
            )

        async def settle(*, renewing=False):
            pass

        async def rpc(method, params, *, notify=False):
            if method == "tools/call":
                rpc_calls.append(method)
                session.host.requests += 1
            return {
                "isError": False,
                "structuredContent": {
                    "status": "ok",
                    "freshness": "live",
                    "sources": [{"freshness": "live", "tls_verification": "verified", "status_code": 200}],
                },
            }

        with (
            patch.object(session, "_start", start),
            patch.object(session, "_settle", settle),
            patch.object(session, "_rpc", rpc),
        ):
            with self.assertRaisesRegex(Denied, "incomplete"):
                async with session:
                    await session.call("fixture_index", {})
                    self.fixture.now = self.fixture.policy.ttl_ns
                    await session.call("fixture_index", {})
                    self.fixture.now = self.fixture.policy.ttl_ns * 2
                    with self.assertRaisesRegex(Denied, "session_expired"):
                        await session.call("fixture_index", {})

        self.assertEqual(starts, [1, 2])
        self.assertEqual(len(rpc_calls), 2)

    async def test_expiry_during_dispatch_is_not_replayed_or_renewed(self):
        starts = []
        rpc_calls = []
        session = self.session
        session.runtime.SPECS = {"index": SimpleNamespace(json_schema=lambda: {})}
        session.runtime.Draft202012Validator = lambda schema: SimpleNamespace(is_valid=lambda args: True)

        async def start(folder):
            session.scope.check(self.route, starting=True)
            starts.append(session.scope.generation)
            session.identifier = session.scope.session
            session.prefix = "fixture_"
            session.host = SimpleNamespace(
                remaining=lambda: 10,
                requests=0,
                used=0,
                failure=False,
                active=False,
                reserved=False,
                flows=[],
            )

        async def settle(*, renewing=False):
            pass

        async def rpc(method, params, *, notify=False):
            if method == "tools/call":
                rpc_calls.append(method)
                session.host.requests += 1
                self.fixture.now = self.fixture.policy.ttl_ns
            return {
                "isError": False,
                "structuredContent": {
                    "status": "ok",
                    "freshness": "live",
                    "sources": [{"freshness": "live", "tls_verification": "verified", "status_code": 200}],
                },
            }

        with (
            patch.object(session, "_start", start),
            patch.object(session, "_settle", settle),
            patch.object(session, "_rpc", rpc),
        ):
            with self.assertRaisesRegex(Denied, "incomplete"):
                async with session:
                    with self.assertRaisesRegex(Denied, "session_expired"):
                        await session.call("fixture_index", {})

        self.assertEqual(starts, [1])
        self.assertEqual(rpc_calls, ["tools/call"])

    async def test_policy_revocation_at_expiry_does_not_start_new_generation(self):
        starts = []
        session = self.session

        async def start(folder):
            session.scope.check(self.route, starting=True)
            starts.append(session.scope.generation)
            session.identifier = session.scope.session
            session.prefix = "fixture_"
            session.host = SimpleNamespace(
                remaining=lambda: 10,
                requests=0,
                used=0,
                failure=False,
                active=False,
                reserved=False,
                flows=[],
            )

        async def settle(*, renewing=False):
            pass

        with patch.object(session, "_start", start), patch.object(session, "_settle", settle):
            with self.assertRaisesRegex(Denied, "incomplete"):
                async with session:
                    self.fixture.now = self.fixture.policy.ttl_ns
                    self.fixture.policy = None
                    with self.assertRaisesRegex(Denied, "unauthorized"):
                        await session.call("fixture_index", {})

        self.assertEqual(starts, [1])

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

        with (
            patch.object(self.session, "_start", start),
            patch.object(self.session, "operation_remaining", return_value=0),
        ):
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

    def test_exact_stateless_get_paging_authorizes_only_host_next_page(self):
        from shahab_mcp_core.read_paging import get_page_url

        base = "https://bank.example.org/branches?province=tehran&page=1"
        rule = {
            "steps": [{"url": base, "method": "GET"}],
            "paging": {"version": 2, "kind": "page", "source": {"kind": "page_count"}, "start": 1, "field": "page"},
        }
        session = SimpleNamespace(
            current=SimpleNamespace(bank="fixture", tool="branches", destination=base),
            _check=lambda route: 10_000_000_000,
            bank=SimpleNamespace(selected_scopes=(), read_contract=json.dumps(rule).encode(), durable=None),
            runtime=SimpleNamespace(parse=json.loads),
            host=SimpleNamespace(flows={"worker": {"index": 1, "get_page_start": 1}}),
        )
        next_page = get_page_url(rule, 2)
        args = {
            "bank_id": "fixture",
            "operation": "branches",
            "method": "GET",
            "exact_url": next_page,
            "deadline_seconds": 1,
        }
        # The same Host flow authorizes its exact page in ordinary and durable reads.
        for durable in (None, {}):
            session.bank.durable = durable
            with self.subTest(durable=durable):
                self.assertIsNone(SessionV2._authorize(session, args, "worker"))
                for wrong, owner in (
                    (args | {"exact_url": get_page_url(rule, 3)}, "worker"),
                    (args | {"exact_url": next_page.replace("tehran", "other")}, "worker"),
                    (args | {"exact_url": next_page.replace("bank.example.org", "other.example.org")}, "worker"),
                    (args | {"method": "POST"}, "worker"),
                    (args | {"bank_id": "other"}, "worker"),
                    (args, "other-worker"),
                    (args | {"deadline_seconds": 11}, "worker"),
                ):
                    with self.assertRaises(Denied):
                        SessionV2._authorize(session, wrong, owner)
        session.bank.read_contract = json.dumps({**rule, "paging": None}).encode()
        with self.assertRaises(Denied):
            SessionV2._authorize(session, args, "worker")


class RarWorkerFailure(unittest.TestCase):
    def test_only_fixed_rar_codes_survive_worker_error(self):
        def result(code, diagnostic=None, status="blocked"):
            return {
                "structuredContent": {
                    "status": status,
                    "error": {
                        "code": code,
                        "message": "private detail",
                        "diagnostic_json": diagnostic,
                    },
                }
            }

        for code in ("rar_decoder_unavailable", "rar_decode_failed"):
            with self.subTest(code=code):
                self.assertEqual(_rar_worker_failure(result(code)), code)
                diagnostic = json.dumps(
                    {"primary_error_code": code, "flow_close_denied": True, "raw": "do not disclose"}
                )
                self.assertEqual(_rar_worker_failure(result("request_budget_authority_error", diagnostic)), code)
                self.assertIsNone(_rar_worker_failure(result(code, status="ok")))
        for raw in (
            None,
            {},
            "not json",
            '{"primary_error_code":"arbitrary"}',
            '{"primary_error_code":{"secret":"x"}}',
        ):
            self.assertIsNone(_rar_worker_failure(result("request_budget_authority_error", raw)))
        self.assertIsNone(_rar_worker_failure(result("arbitrary", '{"primary_error_code":"rar_decode_failed"}')))
        self.assertIsNone(_rar_worker_failure({"structuredContent": {"status": "blocked", "error": "raw"}}))
