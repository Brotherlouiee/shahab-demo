"""Controlled diagnostic trace acceptance checks (no bank or tunnel)."""

import ast
import asyncio
import json
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.accounts.public_read import Denied
from backend.app.application.tunnel_session import AdviserTunnel, TunnelRead, _DiagnosticTrace
from backend.tests import test_mcp_session as fixtures

LOGGER = "backend.app.application.tunnel_session"


class Route:
    bank = "fixture"


class FakeSession:
    prices = {Route(): 1}

    def __init__(self):
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


def real_trace(path, json_api=json):
    # Exercise the actual diagnostic function only; never execute host.main.
    host = Path(__file__).resolve().parents[2] / "scripts" / "phase2_tunnel_host.py"
    tree = ast.parse(host.read_text(encoding="utf-8"))
    function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "trace_tool")
    namespace = dict(
        json=json_api,
        datetime=datetime,
        UTC=UTC,
        sha256=sha256,
        bank_id="fixture",
        trace_lock=threading.Lock(),
        tool_trace_path=path,
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(host), "exec"), namespace)
    return namespace["trace_tool"]


class DiagnosticTraceAcceptance(unittest.IsolatedAsyncioTestCase):
    async def idle(self, writer):
        async with asyncio.timeout(3):
            while writer.active is not None or writer.pending:
                await asyncio.sleep(0.005)

    async def direct(self, writer, call):
        read = TunnelRead(FakeSession(), "corr-test", [], writer.write, trace_writer=writer)
        read.task = asyncio.create_task(read.decide("question", {}, call))
        reply = asyncio.get_running_loop().create_future()
        await read.commands.put(("fixture_read", {"page": 1}, reply))
        return read, reply

    async def finish(self, read, reply):
        result = await asyncio.wait_for(reply, 2)
        await read.commands.put(None)
        self.assertEqual(await read.task, "closed")
        await self.idle(read.trace_writer)
        return result

    async def test_AC01_success_complete_original_trace_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            writer = _DiagnosticTrace(real_trace(path))
            result = {"status": "ok", "data": ["sample"]}

            async def tool(*args):
                return result

            read, reply = await self.direct(writer, tool)
            self.assertEqual(await self.finish(read, reply), result)
            row = json.loads(path.read_text(encoding="utf-8"))
            encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            self.assertEqual(
                set(row),
                {
                    "traceType",
                    "timestamp",
                    "correlationId",
                    "bank",
                    "tool",
                    "arguments",
                    "resultSha256",
                    "resultBytes",
                    "resultStatus",
                    "traceOutcome",
                    "errorType",
                    "deniedReason",
                },
            )
            self.assertEqual(row["correlationId"], "corr-test")
            self.assertEqual(row["tool"], "fixture_read")
            self.assertEqual(row["arguments"], {"page": 1})
            self.assertEqual(row["resultSha256"], sha256(encoded).hexdigest())
            self.assertEqual(row["resultBytes"], len(encoded))
            self.assertEqual(row["resultStatus"], "ok")

    async def test_AC02_success_json_serialization_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            bad_json = SimpleNamespace(dumps=Mock(side_effect=TypeError("injected")))
            writer = _DiagnosticTrace(real_trace(path, bad_json))

            async def tool(*args):
                return {"status": "ok"}

            with self.assertLogs(LOGGER, "ERROR") as log:
                read, reply = await self.direct(writer, tool)
                self.assertEqual(await self.finish(read, reply), {"status": "ok"})
            self.assertFalse(path.exists())
            self.assertIn(
                "TRACE_EVIDENCE_INCOMPLETE correlation_id=corr-test tool=fixture_read reason=TypeError",
                "\n".join(log.output),
            )

    async def test_AC02_success_file_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing-parent" / "trace.jsonl"
            writer = _DiagnosticTrace(real_trace(path))

            async def tool(*args):
                return {"status": "ok"}

            with self.assertLogs(LOGGER, "ERROR") as log:
                read, reply = await self.direct(writer, tool)
                self.assertEqual(await self.finish(read, reply), {"status": "ok"})
            self.assertIn("reason=FileNotFoundError", "\n".join(log.output))
            self.assertIn("correlation_id=corr-test", "\n".join(log.output))

    async def test_AC03_original_tool_error_even_on_trace_error(self):
        error = Denied("scope")
        captured = []

        def broken(*args):
            captured.append(args)
            raise OSError("injected")

        async def tool(*args):
            raise error

        writer = _DiagnosticTrace(broken)
        with self.assertLogs(LOGGER, "ERROR") as log:
            read, reply = await self.direct(writer, tool)
            try:
                await read.task
            except Denied as actual:
                self.assertIs(actual, error)
            else:
                self.fail("Original tool error lost")
            await self.idle(writer)
        self.assertFalse(reply.done())
        self.assertEqual(captured[0][3], {"traceOutcome": "error", "errorType": "Denied", "deniedReason": "scope"})
        self.assertIn("reason=OSError", "\n".join(log.output))

    async def test_AC04_slow_trace_does_not_hold_response_or_event_loop(self):
        started = threading.Event()
        release = threading.Event()

        def slow(*args):
            started.set()
            release.wait(2)

        writer = _DiagnosticTrace(slow)

        async def tool(*args):
            return {"status": "ok"}

        delays = []
        read, reply = await self.direct(writer, tool)
        try:
            async with asyncio.timeout(1):
                while not started.is_set():
                    await asyncio.sleep(0.001)
                self.assertEqual(await reply, {"status": "ok"})
                self.assertFalse(release.is_set())
                for _ in range(6):
                    t = time.perf_counter()
                    await asyncio.sleep(0.01)
                    delays.append(time.perf_counter() - t)
                self.assertIsNotNone(writer.active)
                self.assertLess(max(delays), 0.15)
                print("AC-04 heartbeat maximum: %.1f ms during blocked trace" % (max(delays) * 1000))
        finally:
            release.set()
            await self.finish(read, reply)

    async def test_cancel_preserves_fence_and_does_not_replay_trace(self):
        entered = asyncio.Event()

        async def tool(*args):
            entered.set()
            await asyncio.Event().wait()

        written = []
        writer = _DiagnosticTrace(lambda *a: written.append(a))
        read, reply = await self.direct(writer, tool)
        waiter = asyncio.create_task(read.wait_for(reply))
        await entered.wait()
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        with self.assertRaises(asyncio.CancelledError):
            await read.task
        self.assertTrue(read.session.cancelled)
        self.assertTrue(reply.cancelled())
        self.assertEqual(written, [])

    async def test_bounded_ordered_work_and_explicit_incomplete_shutdown(self):
        start = threading.Event()
        release = threading.Event()
        written = []

        def slow(corr, tool, args, result):
            start.set()
            release.wait(2)
            written.append(tool)

        writer = _DiagnosticTrace(slow)
        try:
            with self.assertLogs(LOGGER, "ERROR") as log:
                for i in range(10):
                    writer.submit("corr-bound", str(i), {}, {})
                self.assertEqual(len(writer.pending), 7)
                writer.shutdown()
                self.assertEqual(len(writer.pending), 0)
                self.assertIn("reason=capacity", "\n".join(log.output))
                self.assertIn("reason=shutdown", "\n".join(log.output))
        finally:
            release.set()
            await self.idle(writer)
        self.assertEqual(written, ["0"])

    async def test_cancel_during_pending_trace_and_bounded_fifo(self):
        started = threading.Event()
        release = threading.Event()
        written = []

        def slow(corr, tool, args, result):
            if tool == "first":
                started.set()
                release.wait(2)
            written.append((corr, tool))

        writer = _DiagnosticTrace(slow)

        async def first(*args):
            return {"status": "ok"}

        # A completed tool returns while its recording is still in-flight.
        read, reply = await self.direct(writer, first)
        try:
            self.assertEqual(await asyncio.wait_for(reply, 1), {"status": "ok"})
            # The first trace from direct() uses fixture_read: create a
            # deliberately stalled actual trace record with another correlation.
            await self.idle(writer)
            writer.submit("cancelled-session", "first", {}, {})
            async with asyncio.timeout(1):
                while not started.is_set():
                    await asyncio.sleep(0.001)
            writer.submit("next-session", "second", {}, {})
            writer.submit("next-session", "third", {}, {})
            waiting = asyncio.get_running_loop().create_future()
            waiter = asyncio.create_task(read.wait_for(waiting))
            await asyncio.sleep(0)
            waiter.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await waiter
            with self.assertRaises(asyncio.CancelledError):
                await read.task
            self.assertTrue(read.session.cancelled)
            self.assertTrue(waiting.cancelled())
            self.assertIsNotNone(writer.active)
            with self.assertLogs(LOGGER, "WARNING") as log:
                writer.note_pending("cancelled-session")
            self.assertIn("acceptance=INCOMPLETE", "\n".join(log.output))
        finally:
            release.set()
            await self.idle(writer)
            if not read.task.done():
                read.task.cancel()
                await asyncio.gather(read.task, return_exceptions=True)
        self.assertEqual(
            written,
            [
                ("corr-test", "fixture_read"),
                ("cancelled-session", "first"),
                ("next-session", "second"),
                ("next-session", "third"),
            ],
        )

    async def _real_session(self, revoke=False):
        fixture = fixtures.LocalSession()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        session = fixture.session
        receipts = []
        wire = []
        host_closed = []
        session.audit = receipts.append
        session.runtime.SPECS = {"index": SimpleNamespace(json_schema=lambda: {"type": "object"})}
        session.runtime.Draft202012Validator = lambda schema: SimpleNamespace(is_valid=lambda args: args == {})
        session.runtime.get = SimpleNamespace(authority=SimpleNamespace(digest=lambda path: "fixture-digest"))

        async def child_wait():
            return 0

        async def start(folder):
            session.scope.check(fixture.route, starting=True)
            session.identifier = session.scope.session
            session.prefix = "fixture_"
            session.child = SimpleNamespace(stdin=SimpleNamespace(close=lambda: None), wait=child_wait, returncode=0)
            session.host = SimpleNamespace(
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
                close=lambda: host_closed.append(True),
            )

        async def rpc(method, params, *, notify=False):
            self.assertEqual(method, "tools/call")
            wire.append(params["name"])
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

        def bad(*args):
            raise OSError("injected diagnostic failure")

        tunnel = AdviserTunnel(bad)
        with patch.object(session, "_start", start), patch.object(session, "_rpc", rpc):
            with self.assertLogs(LOGGER, "ERROR") as log:
                task = asyncio.create_task(tunnel.retrieve(session, "natural question", "corr-ac05", receipts))
                async with asyncio.timeout(2):
                    while not tunnel.inventory()["get_sessions"]:
                        await asyncio.sleep(0)
                row = tunnel.inventory()["get_sessions"][0]
                handle, bank = row["session_id"], row["bank_id"]
                await tunnel.start(handle, bank)
                first = await tunnel.call_get(handle, bank, "fixture_index", {})
                self.assertEqual(first["result"]["status"], "ok")
                if revoke:
                    fixture.fixture.policy = None
                    with self.assertRaises(Denied):
                        await tunnel.call_get(handle, bank, "fixture_index", {})
                    with self.assertRaises(Denied):
                        await task
                else:
                    second = await tunnel.call_get(handle, bank, "fixture_index", {})
                    self.assertEqual(second["result"]["status"], "ok")
                    closed = await tunnel.close()
                    self.assertEqual(closed["technical"], "GET_ACCOUNTING_PASS")
                    self.assertEqual(await task, "closed")
                await self.idle(tunnel.trace_writer)
            self.assertIn("TRACE_EVIDENCE_INCOMPLETE correlation_id=corr-ac05", "\n".join(log.output))
        count = 1 if revoke else 2
        self.assertEqual(wire, ["fixture_index"] * count)
        self.assertEqual((session.calls, session.cost), (count, count))
        self.assertEqual((session._total_requests, session._total_bytes), (count, 3 * count))
        self.assertEqual(host_closed, [True])
        self.assertEqual(len(receipts), 1)
        receipt = receipts[0]
        self.assertEqual((receipt.calls, receipt.requests, receipt.decoded_bytes), (count, count, 3 * count))
        self.assertTrue(receipt.settled)
        self.assertEqual(receipt.completed, not revoke)
        self.assertEqual(receipt.audit_digest, "fixture-digest")
        self.assertTrue(session.closed and session.scope.closed)
        self.assertIsNone(tunnel.pending)

    async def test_AC05_real_session_controls_budget_and_receipt(self):
        await self._real_session()

    async def test_AC05_revocation_despite_trace_failure(self):
        await self._real_session(revoke=True)


if __name__ == "__main__":
    unittest.main()
