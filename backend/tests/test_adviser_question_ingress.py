"""M03-T10: twelve controlled acceptance scenarios, no external traffic."""

import asyncio
import json
import tempfile
import time
import unittest
from contextlib import ExitStack, asynccontextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import unified_local_runtime as runtime
from mcp import types
from mcp.client import Client
from mcp.client._memory import InMemoryTransport
from mcp.server.mcpserver import MCPServer

from backend.app.accounts.identity import AccountActor
from backend.app.accounts.public_read import Denied
from backend.app.api.v1.account_access import access_service, authenticated_account, bearer_token
from backend.app.api.v1.adviser import AdviserRead, LocalAdviserIdentity
from backend.app.application.mcp_session import PublishedBank, SessionV2
from backend.app.application.tunnel_session import TraceTarget, TunnelRead
from backend.app.core.config import AppEnvironment, Settings
from backend.app.main import create_app
from backend.tests.test_public_read import PublicRead

ROOT = Path(__file__).resolve().parents[2]
QUESTION = "Which facility and its details are available in the controlled source?"
NAMES = {"list_routes", "open_get", "call_get", "close_get", "call_post"}


class Fixture:
    def __init__(self, path, mode="auto"):
        self.mode = mode
        self.path = path
        self.auth = PublicRead()
        self.auth.setUp()
        self.now = time.monotonic_ns()
        profile = json.dumps(dict(bank_id="fixture", official_domains=["example.invalid"], runtime={})).encode()
        self.bank = PublishedBank(profile, sha256(profile).hexdigest(), {}, {}, 2, 6, 25, 2)
        self.policy = replace(
            self.auth.policy,
            consent_until=self.now + 100_000_000_000,
            authority_until=self.now + 100_000_000_000,
            ttl_ns=30_000_000_000,
            renewals=0,
            mcp_binding=self.bank.binding(),
        )
        self.receipts, self.calls, self.sessions, self.hosts, self.questions = [], [], [], [], []
        self.ready = asyncio.Event()
        self.start_entered = asyncio.Event()
        self.hold_start = None
        self.fail_start = False
        self.trace = path / "trace.jsonl"
        self.identity = LocalAdviserIdentity(
            self.auth.access, AccountActor(self.auth.actor, "fixture"), self.auth.token
        )
        self.binding = AdviserRead(
            self.policy,
            dict.fromkeys(self.auth.routes, 1),
            self.bank,
            runtime,
            path,
            lambda corr, receipt: self.receipts.append((corr, receipt)),
            TraceTarget(self.trace, "fixture", runtime.launcher, ROOT / "scripts/phase2_tunnel_host.py"),
        )
        self.app = create_app(
            Settings(
                environment=AppEnvironment.LOCAL,
                database_url=None,
                redis_url=None,
                readiness_token=None,
                log_level="WARNING",
                kavenegar_otp_enabled=False,
            ),
            adviser_read=self.binding,
            adviser_runtime=runtime,
            adviser_mcp_identity=self.identity,
        )
        self.app.dependency_overrides[access_service] = lambda: self.auth.access
        self.app.dependency_overrides[authenticated_account] = lambda: self.identity.actor
        self.app.dependency_overrides[bearer_token] = lambda: self.identity.token

    async def start(self, session, folder):
        self.sessions.append(session)
        session.scope.clock = lambda: self.now
        session.scope.check(next(iter(session.prices)), starting=True)
        self.start_entered.set()
        if self.hold_start is not None:
            await self.hold_start.wait()
        if self.fail_start:
            raise Denied("invalid")
        session.identifier = session.scope.session
        session.prefix = "fixture_"

        async def child_wait():
            return 0

        host = SimpleNamespace(
            remaining=lambda: 10,
            requests=0,
            used=0,
            failure=False,
            active=False,
            reserved=False,
            flows=[],
            pins={},
            audit="fixture",
            p={"bank_id": "fixture"},
            closed=False,
        )
        host.close = lambda: setattr(host, "closed", True)
        self.hosts.append(host)
        session.host = host
        session.child = SimpleNamespace(stdin=SimpleNamespace(close=lambda: None), wait=child_wait, returncode=0)

    async def rpc(self, session, method, params, *, notify=False):
        assert method == "tools/call"
        tool, args = params["name"], params["arguments"]
        self.calls.append((tool, args))
        session.host.requests += 1
        session.host.used += 3
        status = "partial" if tool.endswith("index") else "ok"
        return {
            "isError": False,
            "structuredContent": {
                "status": status,
                "freshness": "live",
                "data": {"facility": "fixture facility", "detail": "terms" if status == "ok" else None},
                "sources": [
                    {
                        "freshness": "live",
                        "tls_verification": "verified",
                        "status_code": 200,
                        "url": "https://example.invalid/fixture",
                    }
                ],
            },
        }

    @property
    def tunnel(self):
        return self.app.state.adviser_tunnel

    async def wait_trace(self):
        async with asyncio.timeout(5):
            while self.tunnel.trace_writer.active is not None or self.tunnel.trace_writer.pending:
                await asyncio.sleep(0.005)

    async def wait_clean(self):
        async with asyncio.timeout(4):
            while self.tunnel.reads or self.tunnel.submissions:
                await asyncio.sleep(0.005)

    @asynccontextmanager
    async def running(self):
        async def capture(server):
            self.server = server
            self.ready.set()
            await asyncio.Event().wait()

        async def start(s, folder):
            await self.start(s, folder)

        async def rpc(s, method, params, **kwargs):
            return await self.rpc(s, method, params, **kwargs)

        original = TunnelRead.decide

        async def decide(read, question, tools, call):
            self.questions.append(question)
            return await original(read, question, tools, call)

        specs = {
            x: SimpleNamespace(json_schema=lambda: {"type": "object", "properties": {}, "additionalProperties": False})
            for x in ("index", "detail")
        }
        with ExitStack() as stack:
            stack.enter_context(patch.object(MCPServer, "run_stdio_async", capture))
            stack.enter_context(patch.object(SessionV2, "_start", start))
            stack.enter_context(patch.object(SessionV2, "_rpc", rpc))
            stack.enter_context(patch.object(runtime, "SPECS", specs))
            stack.enter_context(patch.object(runtime.get.authority, "digest", lambda p: "fixture-digest"))
            stack.enter_context(patch.object(TunnelRead, "decide", decide))
            async with self.app.router.lifespan_context(self.app):
                await asyncio.wait_for(self.ready.wait(), 4)
                async with Client(InMemoryTransport(self.server), mode=self.mode) as client:
                    self.client = client
                    yield self

    async def raw_tool(self, name, args=None):
        response = await self.client.call_tool(name, args or {})
        assert not response.is_error, response
        data = response.structured_content
        assert isinstance(data, dict), response
        return data

    async def receive_operation(self, row):
        if row.get("status") != "ok" or "operation_id" not in row["data"]:
            return row
        op = row["data"]
        identity = {k: op[k] for k in ("operation_id", "session_id", "bank_id")}
        while True:
            poll = await self.raw_tool("read_operation", identity)
            if poll["status"] != "ok":
                return poll
            detail = poll["data"]
            if detail["status"] == "pending":
                await asyncio.sleep(0.005)
                continue
            assert detail["status"] in ("completed", "failed"), detail
            ack = await self.raw_tool("read_operation", {**identity, "acknowledge": True})
            assert ack["status"] == "ok" and ack["data"]["status"] == "acknowledged", ack
            if detail["status"] == "failed":
                return {"status": "blocked", "data": {"reason": detail["reason"]}}
            return {"status": "ok", "data": detail["result"]}

    async def tool(self, name, args=None):
        data = await self.raw_tool(name, args)
        if name in ("call_get", "call_post"):
            data = await self.receive_operation(data)
        elif name == "call_parallel" and data["status"] == "ok":
            rows = data["data"]["results"]
            delivered = await asyncio.gather(*(self.receive_operation(row) for row in rows))
            data["data"]["results"] = [{**row, **result} for row, result in zip(rows, delivered, strict=True)]
        print("CLIENT", name, json.dumps(args or {}), json.dumps(data, default=str), flush=True)
        return data

    async def submit(self, question=QUESTION, bank="fixture"):
        return await self.tool("submit_question", {"question": question, "bank": bank})

    async def open(self, answer):
        assert answer["status"] == "ok", answer
        data = answer["data"]
        result = await self.tool("open_get", {"session_id": data["session_id"], "bank_id": data["bank_id"]})
        assert result["status"] == "ok", result
        return data

    async def get(self, data, tool="fixture_index"):
        return await self.tool(
            "call_get", {"session_id": data["session_id"], "bank_id": "fixture", "tool": tool, "arguments": {}}
        )

    async def close(self):
        await self.wait_trace()
        result = await self.tool("close_get")
        await self.wait_clean()
        assert result["status"] == "ok", result
        print(
            "CONTROLLED_DECIDER_FINAL",
            "Fixture facility; terms only when returned. Not semantic acceptance.",
            flush=True,
        )
        return result


class QuestionIngress(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def fixture(self, mode="auto"):
        with tempfile.TemporaryDirectory(prefix="shahab-t10-test-") as path:
            f = Fixture(Path(path).resolve(), mode)
            async with asyncio.timeout(45):
                async with f.running():
                    yield f

    async def test_AC01(self):
        async with self.fixture() as f:
            names = {x.name for x in (await f.client.list_tools()).tools}
            self.assertEqual(names, NAMES | {"submit_question", "call_parallel", "read_operation"})
            independent = runtime.build_server(object.__new__(runtime.DiscoveryOnly))
            async with Client(InMemoryTransport(independent)) as client:
                self.assertEqual({x.name for x in (await client.list_tools()).tools}, NAMES)

    async def test_AC02(self):
        async with self.fixture() as f:
            a = await f.submit()
            self.assertEqual(a["status"], "ok")
            self.assertEqual(f.questions, [QUESTION])
            self.assertIsInstance(f.sessions[0], SessionV2)
            self.assertTrue(a["data"]["correlation_id"])
            self.assertEqual(a["data"]["session_id"], next(iter(f.tunnel.reads)))
            self.assertTrue(await f.get(await f.open(a)))
            await f.close()

    async def test_AC03(self):
        async with self.fixture() as f:
            self.assertEqual((await f.submit(bank="other"))["status"], "blocked")
            f.app.state.adviser_read = replace(f.binding, policy=replace(f.policy, execution_allowed=False))
            self.assertEqual((await f.submit())["status"], "blocked")
            await f.wait_clean()
            f.app.state.adviser_read = f.binding
            f.auth.access.revoke(f.identity.token)
            self.assertEqual((await f.submit())["status"], "blocked")
            self.assertEqual(f.calls, [])
            self.assertEqual(f.hosts, [])

    async def test_AC04(self):
        async with self.fixture() as f:
            a = await asyncio.wait_for(f.submit(), 5)
            self.assertEqual(a["data"]["status"], "ready")
            data = await f.open(a)
            self.assertEqual((await f.get(data))["status"], "ok")
            self.assertEqual((await f.close())["data"]["technical"], "GET_ACCOUNTING_PASS")

    async def test_AC05(self):
        async with self.fixture() as f:
            data = await f.open(await f.submit())
            r = await f.get(data, "fixture_detail")
            self.assertEqual(r["data"]["result"]["data"]["detail"], "terms")
            self.assertEqual(r["data"]["correlation_id"], data["correlation_id"])
            await f.close()

    async def test_AC06(self):
        async with self.fixture() as f:
            data = await f.open(await f.submit())
            r = await f.get(data)
            self.assertEqual(r["data"]["result"]["status"], "partial")
            # Controlled decision follows the observed incomplete result.
            r = await f.get(data, "fixture_detail")
            self.assertEqual(r["data"]["result"]["status"], "ok")
            c = await f.close()
            self.assertEqual(f.calls, [("fixture_index", {}), ("fixture_detail", {})])
            self.assertEqual(c["data"]["calls"], 2)
            self.assertEqual(c["data"]["evidence_acceptance"]["status"], "evidence_complete")

    async def test_AC07(self):
        async with self.fixture() as f:
            data = await f.open(await f.submit())
            await f.get(data)
            c = await f.close()
            corr, receipt = f.receipts[-1]
            self.assertEqual(corr, data["correlation_id"])
            self.assertTrue(receipt.completed and receipt.settled and f.sessions[-1].scope.closed)
            self.assertTrue(all(x.closed and not x.active and not x.reserved and not x.flows for x in f.hosts))
            self.assertEqual(c["data"]["evidence_acceptance"]["status"], "evidence_complete")
            self.assertFalse(f.tunnel.submissions)

    async def test_AC08(self):
        async with self.fixture() as f:
            f.fail_start = True
            a = await f.submit()
            self.assertEqual(a["status"], "blocked")
            await f.wait_clean()
            self.assertTrue(f.sessions[-1].scope.closed)
            self.assertFalse(Path(f.sessions[-1]._temp.name).exists())
            self.assertEqual(f.calls, [])

    async def test_AC09(self):
        # Actual MCP cancellation notification, not merely abandoning the local Python await.
        async with self.fixture(mode="legacy") as f:
            f.hold_start = asyncio.Event()
            task = asyncio.create_task(f.submit())
            try:
                await asyncio.wait_for(f.start_entered.wait(), 5)
                pending = list(f.client.session._dispatcher._pending)
                self.assertEqual(len(pending), 1)
                await f.client.session.send_notification(
                    types.CancelledNotification(
                        params=types.CancelledNotificationParams(
                            request_id=pending[0], reason="controlled cancellation"
                        )
                    )
                )
                await f.wait_clean()
                self.assertTrue(f.sessions[-1].scope.closed)
                self.assertFalse(Path(f.sessions[-1]._temp.name).exists())
                self.assertEqual(f.calls, [])
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_AC10(self):
        async with self.fixture() as f:
            data = await f.open(await f.submit())
            await f.get(data)
            f.now = f.policy.authority_until + 1
            r = await f.get(data, "fixture_detail")
            self.assertEqual(r["status"], "blocked")
            await f.wait_clean()
            self.assertEqual(f.calls, [("fixture_index", {})])
            self.assertTrue(f.sessions[-1].scope.closed)
            self.assertTrue(f.receipts[-1][1].settled)
            self.assertFalse(f.receipts[-1][1].completed)

    async def test_AC11(self):
        async with self.fixture() as f:
            first = await f.submit()
            second = await f.submit("different question")
            self.assertEqual(second["status"], "blocked")
            self.assertEqual(f.questions, [QUESTION])
            data = await f.open(first)
            await f.get(data)
            await f.close()

    async def test_AC12(self):
        async with self.fixture() as f:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=f.app), base_url="http://testserver"
            ) as client:
                task = asyncio.create_task(
                    client.post("/api/v1/adviser/public-read", json={"question": QUESTION, "bank": "fixture"})
                )
                try:
                    async with asyncio.timeout(6):
                        while not f.tunnel.inventory()["get_sessions"]:
                            if task.done():
                                self.fail(str(task.result().status_code))
                            await asyncio.sleep(0.01)
                    row = f.tunnel.inventory()["get_sessions"][0]
                    opened = await f.tool("open_get", {"session_id": row["session_id"], "bank_id": "fixture"})
                    self.assertEqual(opened["status"], "ok")
                    await f.get(row)
                    close = await f.close()
                    response = await task
                    self.assertEqual(response.status_code, 200)
                    result = response.json()
                    print("HTTP", json.dumps(result), flush=True)
                    self.assertEqual(result["status"], "closed")
                    self.assertTrue(result["accounting"]["settled"])
                    self.assertEqual(result["accounting"]["calls"], 1)
                    self.assertEqual(result["evidenceAcceptance"]["status"], "evidence_complete")
                    self.assertEqual(result["correlationId"], close["data"]["correlation_id"])
                finally:
                    if not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
