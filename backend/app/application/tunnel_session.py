"""Connect the installed Launcher tool surface to one authenticated retrieval."""

import asyncio
import json
import logging
import math
import os
import subprocess
import sys
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any, Protocol, cast
from uuid import UUID, uuid4

from backend.app.accounts.access import AccessFailure
from backend.app.accounts.public_read import Denied
from backend.app.application.mcp_session import ReceiptV2, SessionV2
from backend.app.application.source_access import retrieve_mcp

Call = Callable[[str, dict[str, Any]], Awaitable[dict[str, object]]]


class _BaseExecutable(Protocol):
    """CPython runtime attribute used by the existing isolated child launch."""

    _base_executable: str


def _json_value(value: object) -> bool:
    """Accept only finite JSON values supplied to a published tool schema."""
    if value is None or type(value) in (str, int, bool):
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is list:
        return all(_json_value(item) for item in value)
    if type(value) is dict:
        return all(type(key) is str and _json_value(item) for key, item in value.items())
    return False


_TRACE_LIMIT = 8  # At most one writing future and seven queued diagnostic records.
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class TraceTarget:
    path: Path
    bank: str
    launcher: Any
    script: Path


class _TraceEvidence:
    """Request-local ordinals; receipts, not diagnostics, supply the denominator."""

    def __init__(self, correlation: str):
        self.correlation = correlation
        self.submitted = 0
        self.acknowledged: set[int] = set()
        self.invalid = False

    def next(self) -> int:
        self.submitted += 1
        return self.submitted

    def acknowledge(self, correlation: str, ordinal: int) -> None:
        if (
            correlation != self.correlation
            or type(ordinal) is not int
            or not 1 <= ordinal <= self.submitted
            or ordinal in self.acknowledged
        ):
            self.invalid = True
            return
        self.acknowledged.add(ordinal)

    def evaluate(self, expected: int) -> dict[str, object]:
        complete = (
            expected > 0
            and not self.invalid
            and self.submitted == expected
            and self.acknowledged == set(range(1, expected + 1))
        )
        return {
            "status": "evidence_complete" if complete else "incomplete_evidence",
            "expectedCalls": expected,
            "validCalls": len(self.acknowledged & set(range(1, expected + 1))),
            "correlationId": self.correlation,
        }


class _DiagnosticTrace:
    """Bounded, ordered best-effort writes, owned by this tunnel's event loop."""

    def __init__(self, write: Callable[[str, str, dict[str, Any], object], None] | None):
        self.write: TraceTarget | Callable[[str, str, dict[str, Any], object], None] | None = write
        self.pending: deque[tuple] = deque()
        self.active: tuple | None = None
        self.closed = False

    @staticmethod
    def incomplete(correlation: str, tool: str, reason: str) -> None:
        _LOG.error(
            "TRACE_EVIDENCE_INCOMPLETE correlation_id=%s tool=%s reason=%s",
            correlation,
            tool,
            reason,
        )

    def _write(self, record: tuple) -> bool:
        try:
            if self.write is not None:
                cast(Callable[[str, str, dict[str, Any], object], None], self.write)(*record[:4])
            return True
        except Exception as error:
            # Do not log raw arguments, values, exception text or bank data.
            self.incomplete(record[0], record[1], type(error).__name__)
            return False

    def _advance(self) -> None:
        if self.closed or self.active is not None:
            return
        while self.pending:
            record = self.pending.popleft()
            try:
                future = asyncio.get_running_loop().run_in_executor(None, self._write, record)
            except Exception as error:
                self.incomplete(record[0], record[1], type(error).__name__)
                continue
            self.active = (record[0], record[1], future, record)
            future.add_done_callback(self._done)
            return

    def _done(self, future: asyncio.Future[bool]) -> None:
        active = self.active
        if active is None:
            return
        self.active = None
        try:
            if future.result() is True and active[3][5] is not None:
                active[3][5].acknowledge(active[0], active[3][4])
        except asyncio.CancelledError:
            self.incomplete(active[0], active[1], "cancelled")
        except Exception as error:
            self.incomplete(active[0], active[1], type(error).__name__)
        self._advance()

    def submit(
        self,
        correlation: str,
        tool: str,
        arguments: dict[str, Any],
        result: object,
        ordinal: int = 0,
        evidence: _TraceEvidence | None = None,
    ) -> None:
        if self.write is None:
            return
        if self.closed or len(self.pending) + (self.active is not None) >= _TRACE_LIMIT:
            self.incomplete(correlation, tool, "closed" if self.closed else "capacity")
            return
        self.pending.append((correlation, tool, arguments, result, ordinal, evidence))
        self._advance()

    def note_pending(self, correlation: str) -> None:
        count = sum(record[0] == correlation for record in self.pending)
        count += self.active is not None and self.active[0] == correlation
        if count:
            _LOG.warning(
                "TRACE_EVIDENCE_PENDING correlation_id=%s count=%s acceptance=INCOMPLETE",
                correlation,
                count,
            )

    def shutdown(self) -> None:
        # Never delay required session settlement for a stuck diagnostic write.
        # The default executor owns the single active future, which is observed
        # by _done; unsent records are rejected explicitly, never replayed.
        self.closed = True
        while self.pending:
            record = self.pending.popleft()
            self.incomplete(record[0], record[1], "shutdown")
        if self.active is not None:
            self.incomplete(self.active[0], self.active[1], "shutdown_pending")

    async def aclose(self) -> None:
        self.shutdown()


class _ProcessDiagnosticTrace(_DiagnosticTrace):
    """One contained writer for the Backend lifetime; no executor writes."""

    def __init__(self, target: TraceTarget):
        super().__init__(None)
        self.write = target
        self.target = target
        self.child: asyncio.subprocess.Process | None = None
        self.job = None
        self.started = False
        self.broken = False

    async def _start_child(self) -> None:
        if self.started:
            raise RuntimeError("trace child unavailable")
        self.started = True
        self.job = self.target.launcher.containment_job()
        env = {
            k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "SYSTEMDRIVE"}
        }
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        self.child = await asyncio.create_subprocess_exec(
            cast(_BaseExecutable, sys)._base_executable,
            "-I",
            "-B",
            "-u",
            str(self.target.script),
            "--diagnostic-worker",
            str(os.getpid()),
            self.target.bank,
            str(self.target.path),
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            **kwargs,
        )
        # The child blocks on stdin until containment is installed.
        if self.job is not None:
            self.target.launcher.assign_job_process(self.job, self.child.pid)

    async def _reap(self) -> None:
        child, self.child = self.child, None
        job, self.job = self.job, None
        try:
            if child is not None:
                if child.returncode is None:
                    try:
                        child.kill()
                    except ProcessLookupError:
                        pass
                if child.stdin is not None:
                    child.stdin.close()
                await asyncio.wait_for(child.wait(), 2)
        finally:
            if job is not None:
                job.Close()

    async def _send(self, record) -> bool:
        correlation, tool, arguments, result, ordinal, _ = record
        if self.broken:
            self.incomplete(correlation, tool, "writer_unavailable")
            return False
        # Encode bounded protocol values in chunks; never synchronously write a pipe.
        try:
            parts: list[bytes] = []
            for part in json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":")).iterencode(
                [correlation, ordinal, tool, arguments, result]
            ):
                parts.append(part.encode("utf-8"))
                if len(parts) % 64 == 0:
                    await asyncio.sleep(0)
        except Exception as error:
            self.incomplete(correlation, tool, type(error).__name__)
            return False
        try:
            if self.child is None:
                await self._start_child()
            for chunk in parts:
                for offset in range(0, len(chunk), 65536):
                    cast(asyncio.StreamWriter, cast(asyncio.subprocess.Process, self.child).stdin).write(
                        chunk[offset : offset + 65536]
                    )
                    await cast(asyncio.StreamWriter, cast(asyncio.subprocess.Process, self.child).stdin).drain()
                if len(chunk) >= 65536:
                    await asyncio.sleep(0)
            cast(asyncio.StreamWriter, cast(asyncio.subprocess.Process, self.child).stdin).write(b"\n")
            await cast(asyncio.StreamWriter, cast(asyncio.subprocess.Process, self.child).stdin).drain()
            ack = json.loads(
                await cast(asyncio.StreamReader, cast(asyncio.subprocess.Process, self.child).stdout).readline()
            )
            if (
                ack.get("correlation") != correlation
                or type(ack.get("ordinal")) is not int
                or ack["ordinal"] != ordinal
                or type(ack.get("ok")) is not bool
            ):
                raise ValueError("invalid trace acknowledgement")
            if not ack["ok"]:
                reason = ack.get("reason")
                self.incomplete(
                    correlation,
                    tool,
                    reason
                    if isinstance(reason, str) and len(reason) <= 64 and reason.isidentifier()
                    else "writer_failed",
                )
            return ack["ok"]
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.incomplete(correlation, tool, type(error).__name__)
            self.broken = True
            await self._reap()
            return False

    def _advance(self) -> None:
        if self.closed or self.active is not None:
            return
        if not self.pending:
            return
        record = self.pending.popleft()
        future = asyncio.create_task(self._send(record))
        self.active = (record[0], record[1], future, record)
        future.add_done_callback(self._done)

    async def aclose(self) -> None:
        self.shutdown()
        active = self.active
        try:
            if active is not None:
                active[2].cancel()
                await asyncio.gather(active[2], return_exceptions=True)
        finally:
            await self._reap()


class TunnelRead:
    """One process, one owner. No worker, plan or authorization at discovery."""

    def __init__(
        self,
        session: SessionV2,
        correlation: str,
        receipts: list[ReceiptV2],
        trace_tool: TraceTarget | Callable[[str, str, dict[str, Any], object], None] | None = None,
        *,
        trace_writer: _DiagnosticTrace | None = None,
    ):
        self.session = session
        self.correlation = correlation
        self.receipts = receipts
        self.trace_tool = trace_tool
        self.trace_writer = (
            trace_writer
            if trace_writer is not None
            else _DiagnosticTrace(cast(Callable[[str, str, dict[str, Any], object], None] | None, trace_tool))
        )
        self.evidence = _TraceEvidence(correlation)
        self.acceptance: dict[str, object] = {}
        self.handle = uuid4().hex
        self.bank = next(iter(session.prices)).bank
        self.ready = asyncio.Event()
        self.finished = asyncio.Event()
        self.operation_lock = asyncio.Lock()
        self.opened = False
        self.commands: asyncio.Queue[tuple[str, dict[str, Any], asyncio.Future[dict[str, object]]] | None] = (
            asyncio.Queue(maxsize=1)
        )
        self.schemas: dict[str, object] = {}
        self.task: asyncio.Task[str] | None = None

    async def decide(self, question: str, tools: dict[str, object], call: Call) -> str:
        # Only this task may call SessionV2. Each tool selection comes from MCP.
        self.schemas = tools
        self.ready.set()
        while True:
            command = await self.commands.get()
            if command is None:
                return "closed"
            tool, arguments, reply = command
            try:
                result = await call(tool, arguments)
            except Exception as error:
                if self.trace_tool is not None:
                    error_trace: dict[str, Any] = {
                        "traceOutcome": "error",
                        "errorType": type(error).__name__,
                    }
                    if isinstance(error, Denied):
                        error_trace["deniedReason"] = str(error)
                    self.trace_writer.submit(
                        self.correlation,
                        tool,
                        arguments,
                        error_trace,
                        self.evidence.next(),
                        self.evidence,
                    )
                raise
            if self.trace_tool is not None:
                self.trace_writer.submit(self.correlation, tool, arguments, result, self.evidence.next(), self.evidence)
            if not reply.cancelled():
                reply.set_result(result)

    async def wait_for(self, reply: asyncio.Future[Any]) -> Any:
        task = self.task
        if task is None:
            raise Denied("inactive")
        try:
            done, _ = await asyncio.wait((reply, task), return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                raise Denied("closed")
            return reply.result()
        except asyncio.CancelledError:
            self.session.cancel()
            task.cancel()
            raise
        finally:
            if not reply.done():
                reply.cancel()


@dataclass
class DeliveryOperation:
    """One carrier-independent execution, owned by the admitted request."""

    operation_id: str
    handle: str
    bank: str
    correlation: str
    mode: str
    tool: str
    arguments_key: str
    guard: Callable[[], bool]
    task: asyncio.Task[dict[str, Any]] | None

    def metadata(self) -> dict[str, Any]:
        if self.task is None:
            state = "acknowledged"
        elif not self.task.done():
            state = "pending"
        elif self.task.cancelled() or self.task.exception() is not None:
            state = "failed"
        else:
            state = "completed"
        return dict(
            operation_id=self.operation_id,
            session_id=self.handle,
            bank_id=self.bank,
            correlation_id=self.correlation,
            mode=self.mode,
            tool=self.tool,
            status=state,
        )


class AdviserTunnel:
    """One shared Launcher, independent request-scoped bank sessions."""

    concurrent_sessions = True

    def __init__(
        self,
        trace_tool: TraceTarget | Callable[[str, str, dict[str, Any], object], None] | None = None,
        *,
        trace_targets: Mapping[str, TraceTarget | None] | None = None,
    ) -> None:
        self.bank_inventory: Callable[[], list[dict[str, object]]] | None = None
        self.discovery_inventory: Callable[[], list[dict[str, object]]] | None = None
        self.trace_targets = dict(trace_targets or {})
        self.trace_writers: dict[str, _DiagnosticTrace] = {}
        # One registry and owner task per admitted bank/session. No shared active bank.
        self.reads: dict[str, TunnelRead] = {}
        self.submissions: dict[str, asyncio.Task[str]] = {}
        self.delivery_operations: dict[str, DeliveryOperation] = {}
        self.shutting_down = False
        self.trace_tool = trace_tool
        self.trace_writer = (
            _ProcessDiagnosticTrace(trace_tool) if isinstance(trace_tool, TraceTarget) else _DiagnosticTrace(trace_tool)
        )

    async def serve(
        self, runtime: Any, submit_question: Callable[..., Awaitable[dict[str, object]]] | None = None
    ) -> None:
        try:
            server = runtime.build_server(self)
            if submit_question is not None:
                from mcp.types import ToolAnnotations

                server.add_tool(
                    submit_question,
                    name="submit_question",
                    structured_output=True,
                    description=(
                        "Submit a natural question to the Backend. "
                        "Use each approved bank/session independently; an authorized discovery target may be supplied "
                        "by name or entry URL without an operational bank profile. "
                        "Close the selected sessions before answering."
                    ),
                    annotations=ToolAnnotations.model_validate(
                        {
                            "readOnlyHint": True,
                            "destructiveHint": False,
                            "idempotentHint": False,
                            "openWorldHint": False,
                        }
                    ),
                )
            await server.run_stdio_async()
        finally:
            await self.shutdown()

    async def shutdown(self) -> None:
        """Protocol lifetime cleanup is separate from closing a selected session."""
        self.shutting_down = True
        reads = tuple(self.reads.values())
        tasks: set[asyncio.Task[Any]] = set(self.submissions.values())
        tasks.update(op.task for op in self.delivery_operations.values() if op.task is not None)
        for read in reads:
            read.session.cancel()
            if read.task is not None:
                tasks.add(read.task)
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if reads:
            await asyncio.gather(*(read.finished.wait() for read in reads))
        self.delivery_operations.clear()
        await self.trace_writer.aclose()
        for writer in self.trace_writers.values():
            await writer.aclose()

    def _submission_done(self, bank: str, task: asyncio.Task[str]) -> None:
        if self.submissions.get(bank) is task:
            self.submissions.pop(bank, None)
        if not task.cancelled():
            error = task.exception()
            if error is not None:
                _LOG.warning("ADVISER_SUBMISSION_ENDED reason=%s", type(error).__name__)

    def _bank_read(self, bank: str) -> TunnelRead | None:
        return next((read for read in self.reads.values() if read.bank == bank), None)

    def refresh_publications(self, targets: Mapping[str, TraceTarget | None], revoked: set[str]) -> None:
        """Change publication metadata without replacing the launcher or any surviving bank."""
        self.trace_targets = dict(targets)
        for key, op in tuple(self.delivery_operations.items()):
            if op.bank in revoked:
                self.delivery_operations.pop(key, None)
        for read in tuple(self.reads.values()):
            if read.bank in revoked:
                read.session.cancel()
                if read.task is not None and not read.task.done():
                    read.task.cancel()
        # A submission queued before retrieve() has a captured policy reader;
        # cancelling it also prevents admission of a now-revoked generation.
        for bank in revoked:
            task = self.submissions.get(bank)
            if task is not None and not task.done() and self._bank_read(bank) is None:
                task.cancel()

    def bank_busy(self, bank: str) -> bool:
        task = self.submissions.get(bank)
        return self.shutting_down or self._bank_read(bank) is not None or (task is not None and not task.done())

    async def submit(
        self, session: SessionV2, question: str, correlation: str, receipts: list[ReceiptV2]
    ) -> dict[str, object]:
        """Accept only after R02 exposes a live authorized session; own its task until settlement."""
        bank = next(iter(session.prices)).bank
        # Do not duplicate the same bank's existing reviewed publication while
        # it owns work. This does not prevent independent banks from proceeding.
        if self.bank_busy(bank):
            raise Denied("unavailable")
        admission: asyncio.Future[TunnelRead] = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(self.retrieve(session, question, correlation, receipts, admission=admission))
        self.submissions[bank] = task
        task.add_done_callback(lambda completed: self._submission_done(bank, completed))
        ready: asyncio.Task[bool] | None = None
        accepted = False
        try:
            await asyncio.wait((admission, task), return_when=asyncio.FIRST_COMPLETED)
            if task.done():
                task.result()
                raise Denied("inactive")
            read = admission.result()
            ready = asyncio.create_task(read.ready.wait())
            await asyncio.wait((ready, task), return_when=asyncio.FIRST_COMPLETED)
            if task.done():
                task.result()
                raise Denied("inactive")
            # Validate the same current policy via the existing inventory gate.
            inventory = self.inventory()
            if not any(
                row["session_id"] == read.handle for row in inventory["get_sessions"] + inventory["post_actions"]
            ):
                raise Denied("inactive")
            accepted = True
            return dict(
                correlation_id=correlation,
                session_id=read.handle,
                bank_id=read.bank,
                status="ready",
                inventory=inventory,
            )
        finally:
            # Cancel owned work before any await: a protocol cancellation scope
            # can interrupt the cleanup waiter again, but not leave the task running.
            if not accepted and not task.done():
                task.cancel()
            if ready is not None and not ready.done():
                ready.cancel()
                await asyncio.gather(ready, return_exceptions=True)
            if not accepted:
                await asyncio.gather(task, return_exceptions=True)

    async def retrieve(
        self,
        session: SessionV2,
        question: str,
        correlation: str,
        receipts: list[ReceiptV2],
        acceptance: dict[str, object] | None = None,
        *,
        admission: asyncio.Future[TunnelRead] | None = None,
    ) -> str:
        bank = next(iter(session.prices)).bank
        submitted = self.submissions.get(bank)
        if (
            self.shutting_down
            or self._bank_read(bank) is not None
            or (submitted is not None and not submitted.done() and asyncio.current_task() is not submitted)
        ):
            raise Denied("unavailable")
        target = self.trace_targets.get(bank, self.trace_tool)
        writer = self.trace_writer
        if bank in self.trace_targets:
            if bank not in self.trace_writers:
                self.trace_writers[bank] = (
                    _ProcessDiagnosticTrace(target) if isinstance(target, TraceTarget) else _DiagnosticTrace(target)
                )
            writer = self.trace_writers[bank]
        read = TunnelRead(session, correlation, receipts, target, trace_writer=writer)
        self.reads[read.handle] = read
        if admission is not None:
            admission.set_result(read)
        try:
            read.task = asyncio.create_task(retrieve_mcp(session, question, read.decide))
            return await read.task
        finally:
            read.trace_writer.note_pending(correlation)
            read.acceptance = read.evidence.evaluate(sum(r.calls for r in receipts))
            if acceptance is not None:
                acceptance.update(read.acceptance)
            self.reads.pop(read.handle, None)
            for key, op in tuple(self.delivery_operations.items()):
                if op.handle == read.handle and op.task is None:
                    self.delivery_operations.pop(key, None)
            read.finished.set()

    def _prune_delivery(self) -> None:
        # Revocation/expiry makes delivery unavailable. The existing SessionV2
        # cancellation and settlement path remains the only owner of network work.
        for key, op in tuple(self.delivery_operations.items()):
            if not op.guard():
                self.delivery_operations.pop(key, None)
                read = self.reads.get(op.handle)
                if read is not None and read.task is not None and not read.task.done():
                    read.session.cancel()
                    read.task.cancel()
                if op.task is not None and not op.task.done():
                    op.task.cancel()

    @staticmethod
    def _operation_key(operation_id: str | None) -> str:
        if operation_id is None:
            return uuid4().hex
        try:
            return UUID(operation_id).hex
        except (ValueError, TypeError, AttributeError) as error:
            raise Denied("invalid_operation_id") from error

    async def queue_read(
        self, handle: str | None, bank: str, mode: str, tool: str, args: dict[str, Any], operation_id: str | None = None
    ) -> dict[str, Any]:
        """Acknowledge once, then let the existing session task own execution.

        This is delivery scheduling, not a second request path or an authority
        grant. Carrier cancellation cannot cancel the registered execution.
        A lost acknowledgement is recoverable from inventory or the supplied
        operation_id; polling never calls a bank.
        """
        self._prune_delivery()
        key = self._operation_key(operation_id)
        if mode not in ("get", "post") or type(args) is not dict or not _json_value(args) or not isinstance(tool, str):
            raise Denied("invalid_arguments")
        arguments_key = sha256(
            json.dumps(args, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()
        prior = self.delivery_operations.get(key)
        if prior is not None:
            if (prior.handle, prior.bank, prior.mode, prior.tool, prior.arguments_key) != (
                handle,
                bank,
                mode,
                tool,
                arguments_key,
            ):
                raise Denied("scope")
            return prior.metadata()
        read = self.match(handle, bank) if handle is not None else self._bank_read(bank)
        if read is None or read.task is None or read.task.done() or read.bank != bank:
            raise Denied("inactive")
        handle = read.handle
        for op in self.delivery_operations.values():
            if op.handle == handle and op.task is not None:
                # The caller must acknowledge delivery before selecting the next
                # operation; never discard an undelivered response to admit work.
                return dict(op.metadata(), status="operation_pending")
        if mode == "get":
            if not read.opened or read.session.bank.read_contract is not None:
                raise Denied("scope")
            if tool not in read.schemas or not read.session.runtime.Draft202012Validator(read.schemas[tool]).is_valid(
                args
            ):
                # The existing validated local rejection path records the reason.
                return await self.call_get(handle, bank, tool, args)
            execute = self.call_get(handle, bank, tool, args)
        else:
            if read.opened or read.session.bank.read_contract is None:
                raise Denied("scope")
            (route,) = read.session.prices
            if tool != route.tool or args != dict(route.arguments):
                raise Denied("scope")
            execute = self.call_post(bank, tool, args, handle)
        try:
            # The guard is for result retrieval only; execution rechecks the
            # exact selected tool and budget in the unchanged dispatch path.
            for route in read.session.prices:
                read.session._check_available(route)
            guard = read.session.scope.delivery_guard(next(iter(read.session.prices)))
        except BaseException:
            execute.close()
            raise
        task = asyncio.create_task(execute)
        op = DeliveryOperation(key, handle, bank, read.correlation, mode, tool, arguments_key, guard, task)
        self.delivery_operations[key] = op
        task.add_done_callback(lambda completed: None if completed.cancelled() else completed.exception())
        return op.metadata()

    async def read_operation(
        self, operation_id: str, session_id: str, bank_id: str, acknowledge: bool = False
    ) -> dict[str, Any]:
        """Poll only; no bank dispatch, replay, renewal, or extra authorization."""
        self._prune_delivery()
        key = self._operation_key(operation_id)
        op = self.delivery_operations.get(key)
        if op is None or op.handle != session_id or op.bank != bank_id or not op.guard():
            raise Denied("inactive")
        row = op.metadata()
        if op.task is None:
            return row
        if not op.task.done():
            if acknowledge:
                raise Denied("operation_pending")
            return row
        if acknowledge:
            # Retain only the operation identity until the GET session closes;
            # a delayed duplicate must not cause another dispatch.
            op.task = None
            if op.handle not in self.reads:
                self.delivery_operations.pop(key, None)
            return op.metadata()
        if op.task.cancelled():
            return dict(row, status="failed", reason="scope_or_execution_denied")
        try:
            result = op.task.result()
        except Exception as error:
            reason = (
                str(error)
                if isinstance(error, Denied)
                and str(error)
                in {
                    "public_source_timeout",
                    "public_source_deadline_exceeded",
                    "ordinary_browser_interactive_blocked",
                    "ordinary_browser_intermediary_budget_exhausted",
                }
                else "scope_or_execution_denied"
            )
            return dict(row, status="failed", reason=reason)
        return dict(row, result=result)

    def inventory(self) -> dict[str, Any]:
        self._prune_delivery()
        rows: list[dict[str, Any]] = []
        posts: list[dict[str, Any]] = []
        active: list[dict[str, str]] = []
        for read in tuple(self.reads.values()):
            if not read.ready.is_set() or read.task is None or read.task.done():
                continue
            try:
                for route in read.session.prices:
                    read.session._check_available(route)
            except (Denied, AccessFailure):
                # Fence only an actually unusable request. A renewable technical
                # generation is still discoverable and need not be opened here.
                read.session.cancel()
                read.task.cancel()
                continue
            if read.session.bank.read_contract is None:
                if read.opened:
                    active.append(dict(session_id=read.handle, bank_id=read.bank))
                    continue
                tools = [
                    dict(
                        name=name,
                        input_schema=schema,
                        accepted_arguments=[
                            dict(route.arguments)
                            for route in read.session.prices
                            if read.session.prefix + route.tool == name
                        ],
                    )
                    for name, schema in read.schemas.items()
                ]
                rows.append(dict(session_id=read.handle, bank_id=read.bank, mode="get", tools=tools))
            else:
                (route,) = read.session.prices
                posts.append(
                    dict(session_id=read.handle, bank_id=read.bank, tool=route.tool, arguments=dict(route.arguments))
                )
        inventory = dict(
            mode="BACKEND_V2",
            get_sessions=rows,
            active_get=active[0]["session_id"] if len(active) == 1 else None,
            active_get_sessions=active,
            post_actions=posts,
        )
        if self.bank_inventory is not None:
            inventory["available_banks"] = self.bank_inventory()
        if self.discovery_inventory is not None:
            scopes = self.discovery_inventory()
            if scopes:
                inventory["available_discovery_scopes"] = scopes
        if self.delivery_operations:
            inventory["delivery_operations"] = [
                op.metadata() for op in self.delivery_operations.values() if op.task is not None
            ]
        return inventory

    def match(self, handle: str, bank: str) -> TunnelRead:
        read = self.reads.get(handle)
        if not read or bank != read.bank or not read.task or read.task.done():
            raise Denied("inactive")
        return read

    async def start(self, handle: str, bank: str) -> dict[str, Any]:
        read = self.match(handle, bank)
        async with read.operation_lock:
            self.match(handle, bank)
            if read.opened or not read.ready.is_set() or read.session.bank.read_contract is not None:
                raise Denied("inactive")
            try:
                for route in read.session.prices:
                    read.session._check_available(route)
            except (Denied, AccessFailure):
                read.session.cancel()
                if read.task is not None:
                    read.task.cancel()
                raise
            read.opened = True
            return dict(session_id=handle, bank_id=bank, tools=list(read.schemas))

    async def call_get(self, handle: str, bank: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        read = self.match(handle, bank)
        async with read.operation_lock:
            self.match(handle, bank)
            if not read.opened:
                raise Denied("scope")
            reason = None
            if tool not in read.schemas:
                reason = "unknown_tool"
            elif not _json_value(args) or not read.session.runtime.Draft202012Validator(read.schemas[tool]).is_valid(
                args
            ):
                reason = "invalid_arguments"
            if reason is not None:
                try:
                    for route in read.session.prices:
                        read.session._check_available(route)
                except (Denied, AccessFailure):
                    read.session.cancel()
                    if read.task is not None:
                        read.task.cancel()
                    raise
                # The carrier received an invalid choice, not a worker call.
                # Preserve the authorized request and its budget; the model
                # decides whether/how to correct it, without automatic retry.
                data = dict(
                    status="recoverable_error",
                    reason=reason,
                    dispatch_started=False,
                    session_id=handle,
                    bank_id=bank,
                    tool=tool,
                    correlation_id=read.correlation,
                )
                if read.trace_tool is not None:
                    read.trace_writer.submit(
                        read.correlation,
                        tool,
                        args if _json_value(args) else {},
                        dict(traceOutcome="rejected_before_dispatch", deniedReason=reason),
                    )
                return data
            generation_before = read.session.scope.generation
            reply = asyncio.get_running_loop().create_future()
            read.commands.put_nowait((tool, args, reply))
            result = await read.wait_for(reply)
            generation_after = read.session.scope.generation
            return dict(
                status="result",
                session_id=handle,
                bank_id=bank,
                tool=tool,
                result=result,
                correlation_id=read.correlation,
                technical="PENDING_SESSION_CLOSE",
                **(
                    {
                        "generation_transition": {
                            "from": generation_before,
                            "to": generation_after,
                            "context": (
                                "Verified discovery identifiers retained; new reads need current authority."
                                if getattr(getattr(read.session, "bank", None), "discovery_scope", None) is not None
                                else "Rediscover generation-local identifiers if needed."
                            ),
                        }
                    }
                    if generation_after != generation_before
                    else {}
                ),
                **(
                    {"recoverable": True}
                    if result.get("status") == "error"
                    and isinstance(result.get("error"), dict)
                    and result["error"].get("code") == "invalid_source_or_argument"
                    else {}
                ),
            )

    async def close(self, handle: str | None = None, bank: str | None = None) -> dict[str, Any]:
        if handle is None and bank is None:
            # Backward compatibility only when the target is unambiguous.
            active = [read for read in self.reads.values() if read.opened]
            if not active:
                return dict(status="no_active_get")
            if len(active) != 1:
                raise Denied("ambiguous_session")
            read = active[0]
        elif handle is None or bank is None:
            raise Denied("scope")
        else:
            read = self.match(handle, bank)
        for op in self.delivery_operations.values():
            if op.handle == read.handle and op.task is not None and not op.task.done():
                return dict(op.metadata(), status="operation_pending")
        async with read.operation_lock:
            self.match(read.handle, read.bank)
            task = read.task
            if task is None or not read.opened:
                raise Denied("inactive")
            read.commands.put_nowait(None)
            await asyncio.shield(task)
            await read.finished.wait()
            if not read.receipts or not read.receipts[-1].completed or not all(r.settled for r in read.receipts):
                raise Denied("incomplete")
            for key, op in tuple(self.delivery_operations.items()):
                if op.handle == read.handle:
                    self.delivery_operations.pop(key, None)
            return dict(
                status="closed",
                session_id=read.handle,
                bank_id=read.bank,
                correlation_id=read.correlation,
                requests=sum(r.requests for r in read.receipts),
                decoded_bytes=sum(r.decoded_bytes for r in read.receipts),
                calls=sum(r.calls for r in read.receipts),
                generations=len(read.receipts),
                technical=(
                    "GET_ACCOUNTING_PASS" if any(r.requests for r in read.receipts) else "LOCAL_ACCOUNTING_PASS"
                ),
                evidence_acceptance=read.acceptance,
            )

    async def call_post(self, bank: str, tool: str, args: dict[str, Any], handle: str | None = None) -> dict[str, Any]:
        read = self.match(handle, bank) if handle is not None else self._bank_read(bank)
        if read is None:
            raise Denied("scope")
        async with read.operation_lock:
            self.match(read.handle, bank)
            if (
                read.session.bank.read_contract is None
                or read.opened
                or not isinstance(tool, str)
                or type(args) is not dict
                or not _json_value(args)
            ):
                raise Denied("scope")
            (route,) = read.session.prices
            if tool != route.tool or args != dict(route.arguments):
                raise Denied("scope")
            task = read.task
            if task is None:
                raise Denied("inactive")
            reply = asyncio.get_running_loop().create_future()
            read.commands.put_nowait((read.session.prefix + tool, args, reply))
            result = await read.wait_for(reply)
            read.commands.put_nowait(None)
            await asyncio.shield(task)
            await read.finished.wait()
            if not read.receipts or not read.receipts[-1].completed or not all(r.settled for r in read.receipts):
                raise Denied("incomplete")
            return dict(
                status="result",
                session_id=read.handle,
                bank_id=bank,
                tool=tool,
                result=result,
                correlation_id=read.correlation,
                evidence_acceptance=read.acceptance,
                **({"continuation": read.session.continuation_token} if read.session.bank.durable is not None else {}),
                accounting={
                    "calls": sum(r.calls for r in read.receipts),
                    "requests": sum(r.requests for r in read.receipts),
                    "decoded_bytes": sum(r.decoded_bytes for r in read.receipts),
                    "generations": len(read.receipts),
                    "settled": True,
                },
            )
