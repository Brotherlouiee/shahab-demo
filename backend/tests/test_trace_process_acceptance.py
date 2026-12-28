"""M03-T05: fourteen distinct controlled scenarios, no external traffic."""

import asyncio
import json
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.app.application.tunnel_session import AdviserTunnel, TraceTarget
from backend.tests import test_mcp_session as fixtures

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "scripts" / "phase2_tunnel_host.py"
# Test-only writer is used to reliably induce a blocked write, slow write, or malformed ACK.
FIXTURE_WRITER = """
import pathlib,sys,json,time,threading,os
mode=sys.argv[3]
path=pathlib.Path(sys.argv[4])
for line in sys.stdin.buffer:
    corr,ordinal,tool,args,result=json.loads(line)
    path.with_suffix(".entered").write_text(str(os.getpid()))
    if mode=="block":
        threading.Event().wait()  # deliberately never released
    if mode=="slow":
        time.sleep(.4)
    if mode=="late":
        while not path.with_suffix(".release").exists():time.sleep(.01)
    if mode=="duplicate" and ordinal==2:ordinal=1
    if mode=="foreign":corr="other-request"
    with path.open("a",encoding="utf-8") as f:
        f.write(json.dumps({"correlationId":corr,"callOrdinal":ordinal,"tool":tool})+"\\n");f.flush()
    print(json.dumps({"correlation":corr,"ordinal":ordinal,"ok":True}),flush=True)
"""


# Construct the child bootstrap from the current, already-selected test
# environment. The base interpreter remains isolated; no owner-machine paths.
def boot():
    import importlib.util
    import site

    spec = importlib.util.find_spec("unified_local_runtime")
    if spec is None or spec.origin is None:
        raise RuntimeError("pinned Core runtime scripts are required for this test")
    runtime_scripts = Path(spec.origin).resolve().parent
    core_root = runtime_scripts.parent
    paths = [ROOT, runtime_scripts, core_root / "tests_candidate", core_root / "tests"]
    site_paths = site.getsitepackages()
    return (
        "import sys,site\n"
        "from pathlib import Path\n"
        f"for path in {site_paths!r}: site.addsitedir(path)\n"
        f"sys.path[:0]={list(map(str, paths))!r}\n"
        + """
def offline(event,args):
    if (event=="socket.connect" and isinstance(args[1],tuple)
            and args[1][0] not in ("127.0.0.1","::1")):
        raise RuntimeError("external network prohibited")
    if (event=="socket.getaddrinfo"
            and args[0] not in (None,"localhost","127.0.0.1","::1")):
        raise RuntimeError("external DNS prohibited")
sys.addaudithook(offline)
"""
    )


def target(directory, mode):
    import independent_mcp_launcher as launcher

    path = directory / "trace.jsonl"
    if mode == "file_error":
        path = directory / "nonexistent" / "trace.jsonl"
    if mode in ("real", "file_error"):
        script, bank = REAL, "fixture"
    else:
        script = directory / "fixture_writer.py"
        script.write_text(FIXTURE_WRITER, encoding="utf-8")
        bank = mode
    return TraceTarget(path, bank, launcher, script)


class Controlled:
    def __init__(self, count=2):
        self.fixture = fixtures.LocalSession()
        self.fixture.setUp()
        self.s = self.fixture.session
        self.receipts = []
        self.wire = []
        self.closed = []
        self.child_closed = []
        self.s.audit = self.receipts.append
        if count > 2:
            self.s.bank = replace(self.s.bank, requests=count, decoded_bytes=3 * count, calls=count)
            self.fixture.fixture.policy = replace(
                self.fixture.fixture.policy,
                requests=count,
                byte_limit=3 * count,
                cost_limit=count,
                mcp_binding=self.s.bank.binding(),
            )
        self.s.runtime.SPECS = {"index": SimpleNamespace(json_schema=lambda: {"type": "object"})}
        self.s.runtime.Draft202012Validator = lambda schema: SimpleNamespace(is_valid=lambda a: a == {})
        self.s.runtime.get = SimpleNamespace(authority=SimpleNamespace(digest=lambda path: "fixture-digest"))

    async def start(self, folder):
        s = self.s
        s.scope.check(self.fixture.route, starting=True)
        s.identifier = s.scope.session
        s.prefix = "fixture_"

        async def child_wait():
            return 0

        s.child = SimpleNamespace(
            stdin=SimpleNamespace(close=lambda: self.child_closed.append(True)), wait=child_wait, returncode=0
        )
        s.host = SimpleNamespace(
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
            close=lambda: self.closed.append(True),
        )

    async def rpc(self, method, params, *, notify=False):
        assert method == "tools/call"
        self.wire.append(params["name"])
        self.s.host.requests += 1
        self.s.host.used += 3
        return {
            "isError": False,
            "structuredContent": {
                "status": "ok",
                "freshness": "live",
                "sources": [{"freshness": "live", "tls_verification": "verified", "status_code": 200}],
            },
        }

    async def open(self, tunnel, corr):
        t = asyncio.create_task(tunnel.retrieve(self.s, "natural fixture request", corr, self.receipts))
        async with asyncio.timeout(3):
            while not tunnel.inventory()["get_sessions"]:
                await asyncio.sleep(0.001)
        row = tunnel.inventory()["get_sessions"][0]
        await tunnel.start(row["session_id"], row["bank_id"])
        return t, row["session_id"], row["bank_id"]


async def wait_idle(writer):
    async with asyncio.timeout(5):
        while writer.active is not None or writer.pending:
            await asyncio.sleep(0.005)


async def wait_enter(path):
    async with asyncio.timeout(4):
        while not path.with_suffix(".entered").exists():
            await asyncio.sleep(0.005)


async def lifetime(case, directory):
    mode = "real" if case == "T06-01" else "slow" if case == "T06-02" else "block"
    t = target(directory, mode)
    c = Controlled(5 if case == "T06-04" else 2)
    tunnel = AdviserTunnel(t)
    stop = asyncio.Event()
    fake_runtime = SimpleNamespace(build_server=lambda x: SimpleNamespace(run_stdio_async=stop.wait))
    serving = asyncio.create_task(tunnel.serve(fake_runtime))
    try:
        with patch.object(c.s, "_start", c.start), patch.object(c.s, "_rpc", c.rpc):
            read, handle, bank = await c.open(tunnel, case)
            first = await tunnel.call_get(handle, bank, "fixture_index", {})
            assert first["result"]["status"] == "ok"
            if mode != "real":
                await wait_enter(t.path)
            else:
                await wait_idle(tunnel.trace_writer)
            assert tunnel.trace_writer.child is not None
            print("TRACE_PID", tunnel.trace_writer.child.pid, flush=True)
            print("TRACE_ENTERED", mode, flush=True)
            if case == "T06-04":
                for _ in range(3):
                    assert (await tunnel.call_get(handle, bank, "fixture_index", {}))["result"]["status"] == "ok"
                assert len(tunnel.trace_writer.pending) == 3
            tick = time.perf_counter()
            if case == "T06-05":
                read.cancel()
                try:
                    await read
                except asyncio.CancelledError:
                    pass
                else:
                    raise AssertionError("request cancellation lost")
                assert not c.receipts[-1].completed
            else:
                outcome = await tunnel.close()
                await read
                assert outcome["technical"] == "GET_ACCOUNTING_PASS"
                assert c.receipts[-1].completed
            assert c.receipts[-1].settled and c.s.scope.closed
            assert c.closed == [True] and c.child_closed == [True]
            assert c.s._temp is None or not Path(c.s._temp.name).exists()
            print(
                "SESSION_SETTLED",
                json.dumps(
                    {
                        "elapsed_ms": round((time.perf_counter() - tick) * 1000, 1),
                        "calls": c.receipts[-1].calls,
                        "settled": True,
                        "scope_closed": True,
                        "trace_active": tunnel.trace_writer.active is not None,
                    }
                ),
                flush=True,
            )
        print("EXIT_REQUEST", flush=True)
        if case in ("T06-05", "T06-06"):
            serving.cancel()
            await asyncio.gather(serving, return_exceptions=True)
        else:
            stop.set()
            await serving
        assert tunnel.trace_writer.child is None and tunnel.trace_writer.job is None
        print("ASYNC_MAIN_RETURN", flush=True)
    finally:
        if not serving.done():
            serving.cancel()
            await asyncio.gather(serving, return_exceptions=True)
        c.fixture.doCleanups()


def observe_lifetime(case):
    with tempfile.TemporaryDirectory() as temp:
        code = (
            boot() + "\nfrom backend.tests.test_trace_process_acceptance import lifetime\n"
            "import asyncio\n"
            "asyncio.run(lifetime(sys.argv[1],Path(sys.argv[2])))\n"
            "print('NORMAL_PROCESS_RETURN',flush=True)\n"
        )
        p = subprocess.Popen(
            [sys._base_executable, "-I", "-B", "-u", "-c", code, case, temp],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        output = queue.Queue()

        def read():
            for line in p.stdout:
                output.put((time.monotonic(), line.strip()))

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        start = time.monotonic()
        exit_at = None
        flags = []
        handle = None
        try:
            while p.poll() is None or reader.is_alive() or not output.empty():
                deadline = min(start + 55, (exit_at + 10) if exit_at is not None else start + 55)
                if time.monotonic() > deadline:
                    raise AssertionError("normal backend exit exceeded deadline")
                try:
                    at, line = output.get(timeout=0.05)
                except queue.Empty:
                    continue
                flags.append(line)
                if line.startswith("TRACE_PID ") and sys.platform == "win32":
                    import win32api
                    import win32con

                    handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, int(line.split()[1]))
                if line == "EXIT_REQUEST":
                    exit_at = at
            elapsed = time.monotonic() - exit_at if exit_at is not None else 99
            assert p.returncode == 0 and exit_at is not None and elapsed <= 10, flags
            assert "NORMAL_PROCESS_RETURN" in flags and "ASYNC_MAIN_RETURN" in flags, flags
            assert any(x.startswith("SESSION_SETTLED ") for x in flags), flags
            if sys.platform == "win32":
                import win32event

                assert handle is not None and win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_OBJECT_0
            print(
                case,
                "normal exit code",
                p.returncode,
                "shutdown_seconds",
                round(elapsed, 3),
                "trace reaped",
                flush=True,
            )
            print("\n".join(flags), flush=True)
        except BaseException:
            print(case, "FAIL before cleanup", "\n".join(flags), flush=True)
            raise
        finally:
            # Kill only the isolated test Backend after a failed observation.
            if p.poll() is None:
                p.kill()
                p.wait(timeout=3)
            if handle is not None:
                handle.Close()


class TraceProcessAcceptance(unittest.TestCase):
    def test_T06_01(self):
        observe_lifetime("T06-01")

    def test_T06_02(self):
        observe_lifetime("T06-02")

    def test_T06_03(self):
        for repeat in range(3):
            with self.subTest(repeat=repeat + 1):
                observe_lifetime("T06-03")

    def test_T06_04(self):
        for repeat in range(3):
            with self.subTest(repeat=repeat + 1):
                observe_lifetime("T06-04")

    def test_T06_05(self):
        for repeat in range(3):
            with self.subTest(repeat=repeat + 1):
                observe_lifetime("T06-05")

    def test_T06_06(self):
        for repeat in range(3):
            with self.subTest(repeat=repeat + 1):
                observe_lifetime("T06-06")


class TraceEvidenceAcceptance(unittest.IsolatedAsyncioTestCase):
    async def run_case(self, case, mode, count, *, pending=False, json_error=False, late=False):
        with tempfile.TemporaryDirectory() as temp:
            t = target(Path(temp), mode)
            c = Controlled(count)
            tunnel = AdviserTunnel(t)
            try:
                with patch.object(c.s, "_start", c.start), patch.object(c.s, "_rpc", c.rpc):
                    read, handle, bank = await c.open(tunnel, case)
                    for i in range(count):
                        if json_error:
                            # Force serialization failure only in the diagnostic path.
                            broken = SimpleNamespace(
                                JSONEncoder=Mock(side_effect=TypeError("fixture")), loads=json.loads
                            )
                            with patch("backend.app.application.tunnel_session.json", broken):
                                outcome = await tunnel.call_get(handle, bank, "fixture_index", {})
                                await wait_idle(tunnel.trace_writer)
                        else:
                            outcome = await tunnel.call_get(handle, bank, "fixture_index", {})
                            if pending and i == 0:
                                await wait_enter(t.path)
                            if not pending:
                                await wait_idle(tunnel.trace_writer)
                        self.assertEqual(outcome["result"]["status"], "ok")
                    accepted = await tunnel.close()
                    await read
                    self.assertEqual(accepted["technical"], "GET_ACCOUNTING_PASS")
                    self.assertEqual(accepted["calls"], count)
                    self.assertTrue(c.receipts[-1].settled and c.receipts[-1].completed)
                    verdict = accepted["evidence_acceptance"]
                    self.assertEqual(verdict["correlationId"], case)
                    self.assertEqual(verdict["expectedCalls"], count)
                    self.assertEqual(
                        verdict["status"], "evidence_complete" if case == "T07-07" else "incomplete_evidence"
                    )
                    rows = (
                        [json.loads(x) for x in t.path.read_text(encoding="utf-8").splitlines()]
                        if t.path.exists()
                        else []
                    )
                    if case == "T07-07":
                        self.assertEqual([x["callOrdinal"] for x in rows], [1, 2])
                        self.assertEqual(verdict["validCalls"], count)
                    if case in ("T07-05", "T07-06"):
                        self.assertLess(verdict["validCalls"], count)
                    if late:
                        t.path.with_suffix(".release").touch()
                        await wait_idle(tunnel.trace_writer)
                        self.assertEqual(accepted["evidence_acceptance"]["status"], "incomplete_evidence")
                        self.assertEqual(len(t.path.read_text().splitlines()), count)
                    print(
                        case, json.dumps(verdict), "accounting", accepted["technical"], "delivered", count, flush=True
                    )
            finally:
                await tunnel.trace_writer.aclose()
                c.fixture.doCleanups()

    async def test_T07_01(self):
        await self.run_case("T07-01", "real", 1, json_error=True)

    async def test_T07_02(self):
        await self.run_case("T07-02", "file_error", 1)

    async def test_T07_03(self):
        await self.run_case("T07-03", "late", 10, pending=True)

    async def test_T07_04(self):
        await self.run_case("T07-04", "slow", 1, pending=True)

    async def test_T07_05(self):
        await self.run_case("T07-05", "duplicate", 2)

    async def test_T07_06(self):
        await self.run_case("T07-06", "foreign", 1)

    async def test_T07_07(self):
        await self.run_case("T07-07", "real", 2)

    async def test_T07_08(self):
        await self.run_case("T07-08", "late", 1, pending=True, late=True)
