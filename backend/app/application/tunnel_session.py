"""Connect the installed Launcher tool surface to one authenticated retrieval."""

import asyncio
from collections.abc import Awaitable, Callable
import math
from typing import Any
from uuid import uuid4

from backend.app.accounts.public_read import Denied
from backend.app.application.mcp_session import ReceiptV2, SessionV2
from backend.app.application.source_access import retrieve_mcp

Call = Callable[[str, dict[str, Any]], Awaitable[dict[str, object]]]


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


class TunnelRead:
    """One process, one owner. No worker, plan or authorization at discovery."""

    def __init__(self, session: SessionV2, correlation: str, receipts: list[ReceiptV2]):
        self.session = session
        self.correlation = correlation
        self.receipts = receipts
        self.handle = uuid4().hex
        self.bank = next(iter(session.prices)).bank
        self.ready = asyncio.Event()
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
            result = await call(tool, arguments)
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


class AdviserTunnel:
    """The same instance is used by build_server and the authenticated endpoint."""

    def __init__(self) -> None:
        self.pending: TunnelRead | None = None
        self.opened = False

    async def serve(self, runtime: Any) -> None:
        try:
            await runtime.build_server(self).run_stdio_async()
        finally:
            read = self.pending
            if read and read.task and not read.task.done():
                read.session.cancel()
                read.task.cancel()
                await asyncio.gather(read.task, return_exceptions=True)

    async def retrieve(
        self,
        session: SessionV2,
        question: str,
        correlation: str,
        receipts: list[ReceiptV2],
    ) -> str:
        if self.pending is not None:
            raise Denied("unavailable")
        read = TunnelRead(session, correlation, receipts)
        self.pending = read
        try:
            read.task = asyncio.create_task(retrieve_mcp(session, question, read.decide))
            return await read.task
        finally:
            self.opened = False
            self.pending = None

    def inventory(self) -> dict[str, Any]:
        read = self.pending
        rows = []
        active = None
        if read and read.ready.is_set() and read.task and not read.task.done():
            if self.opened:
                active = read.handle
            else:
                for route in read.session.prices:
                    read.session._check(route)
                if read.session.bank.read_contract is None:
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
                    rows.append(
                        dict(
                            session_id=read.handle,
                            bank_id=read.bank,
                            mode="get",
                            tools=tools,
                        )
                    )
        posts: list[dict[str, Any]] = []
        read = self.pending
        if (
            read
            and read.ready.is_set()
            and read.task
            and not read.task.done()
            and read.session.bank.read_contract is not None
            and not self.opened
        ):
            (route,) = read.session.prices
            posts.append(
                dict(
                    bank_id=read.bank,
                    tool=route.tool,
                    arguments=dict(route.arguments),
                )
            )
        return dict(mode="BACKEND_V2", get_sessions=rows, active_get=active, post_actions=posts)

    def match(self, handle: str, bank: str) -> TunnelRead:
        read = self.pending
        if not read or handle != read.handle or bank != read.bank or not read.task or read.task.done():
            raise Denied("inactive")
        return read

    async def start(self, handle: str, bank: str) -> dict[str, Any]:
        read = self.match(handle, bank)
        if self.opened or not read.ready.is_set():
            raise Denied("inactive")
        for route in read.session.prices:
            read.session._check(route)
        self.opened = True
        return dict(session_id=handle, bank_id=bank, tools=list(read.schemas))

    async def call_get(self, handle: str, bank: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        read = self.match(handle, bank)
        if not self.opened or tool not in read.schemas or not _json_value(args):
            raise Denied("scope")
        reply = asyncio.get_running_loop().create_future()
        read.commands.put_nowait((tool, args, reply))
        result = await read.wait_for(reply)
        return dict(
            status="result",
            session_id=handle,
            bank_id=bank,
            tool=tool,
            result=result,
            correlation_id=read.correlation,
            technical="PENDING_SESSION_CLOSE",
        )

    async def close(self) -> dict[str, Any]:
        read = self.pending
        if not read:
            return dict(status="no_active_get")
        task = read.task
        if task is None:
            return dict(status="no_active_get")
        if not self.opened:
            return dict(status="no_active_get")
        read.commands.put_nowait(None)
        await asyncio.shield(task)
        if not read.receipts or not read.receipts[-1].completed or not all(r.settled for r in read.receipts):
            raise Denied("incomplete")
        return dict(
            status="closed",
            session_id=read.handle,
            correlation_id=read.correlation,
            requests=sum(r.requests for r in read.receipts),
            decoded_bytes=sum(r.decoded_bytes for r in read.receipts),
            calls=sum(r.calls for r in read.receipts),
            generations=len(read.receipts),
            technical="GET_ACCOUNTING_PASS",
        )

    async def call_post(self, bank: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        read = self.pending
        if (
            not read
            or read.session.bank.read_contract is None
            or self.opened
            or bank != read.bank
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
        if not read.receipts or not read.receipts[-1].completed or not all(r.settled for r in read.receipts):
            raise Denied("incomplete")
        return dict(
            status="result",
            bank_id=bank,
            tool=tool,
            result=result,
            correlation_id=read.correlation,
            accounting={
                "calls": sum(r.calls for r in read.receipts),
                "requests": sum(r.requests for r in read.receipts),
                "decoded_bytes": sum(r.decoded_bytes for r in read.receipts),
                "generations": len(read.receipts),
                "settled": True,
            },
        )
