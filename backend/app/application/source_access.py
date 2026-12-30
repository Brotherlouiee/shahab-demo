"""R02 single-hop source boundary. No production transport is registered."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, Protocol
from uuid import UUID, uuid4

from backend.app.accounts.access import AccessFailure
from backend.app.accounts.public_read import Denied, ReadScope, Route
from backend.app.application.mcp_session import SessionV2


@dataclass(frozen=True)
class AcquisitionV1:
    source: str
    observed_ns: int
    digest: str
    raw: bytes = field(repr=False)


@dataclass(frozen=True)
class Event:
    correlation: UUID
    generation: int
    attempts: int
    received: int
    reserved_cost: int
    status: str


# Trusted port: one public read, no redirects/retries, bounded decoding,
# cancellation-safe cleanup. No caller token, model context or case data.
Source = Callable[[Route, int], AbstractAsyncContextManager[AsyncIterator[bytes]]]


class SDKDiscoveryResult(Protocol):
    @property
    def is_error(self) -> bool: ...

    @property
    def structured_content(self) -> dict[str, object] | None: ...


class DiscoveryResult(Protocol):
    @property
    def isError(self) -> bool: ...

    @property
    def structuredContent(self) -> dict[str, object] | None: ...


@dataclass(frozen=True)
class Availability:
    """Inventory evidence only. No session handles, authorization or inferred success."""

    get_sessions: int
    exact_posts: int


def launcher_inventory(result: DiscoveryResult | SDKDiscoveryResult) -> dict[str, object]:
    """Decode either SDK 2.3 or wire naming. Reject mixed or missing error indicators."""
    sdk = hasattr(result, "is_error") or hasattr(result, "structured_content")
    wire = hasattr(result, "isError") or hasattr(result, "structuredContent")
    if sdk == wire:
        raise Denied("discovery_failed")
    failed = getattr(result, "is_error" if sdk else "isError", None)
    reply = getattr(result, "structured_content" if sdk else "structuredContent", None)
    if failed is not False or not isinstance(reply, dict) or reply.get("status") != "ok":
        raise Denied("discovery_failed")
    data = reply.get("data")
    if not isinstance(data, dict) or data.get("active_get", False) is not None:
        raise Denied("unavailable")
    gets, posts = data.get("get_sessions"), data.get("post_actions")
    if not isinstance(gets, list) or not isinstance(posts, list):
        raise Denied("discovery_failed")
    return data


def _availability(result: DiscoveryResult | SDKDiscoveryResult, route: Route) -> Availability:
    data = launcher_inventory(result)
    gets, posts = data["get_sessions"], data["post_actions"]
    if not isinstance(gets, list) or not isinstance(posts, list):
        raise Denied("discovery_failed")
    if data.get("bank_dispatch_enabled") is False:
        return Availability(0, 0)
    sessions: set[str] = set()
    for row in gets:
        if not isinstance(row, dict) or row.get("bank_id") != route.bank:
            continue
        key, tools = row.get("session_id"), row.get("tools")
        if not isinstance(key, str) or not key or not isinstance(tools, list):
            raise Denied("discovery_failed")
        for tool in tools:
            if isinstance(tool, dict) and tool.get("name") == route.tool:
                if key in sessions or not isinstance(tool.get("input_schema"), dict):
                    raise Denied("ambiguous")
                sessions.add(key)
    arguments = dict(route.arguments)
    if len(arguments) != len(route.arguments):
        raise Denied("ambiguous")
    matches = [
        item
        for item in posts
        if isinstance(item, dict)
        and item.get("bank_id") == route.bank
        and item.get("tool") == route.tool
        and item.get("arguments") == arguments
    ]
    if len(matches) > 1 or (matches and sessions):
        raise Denied("ambiguous")
    return Availability(len(sessions), len(matches))


class Retrieval:
    """One accepted R01 need. No reuse across tasks or after an ambiguous result."""

    def __init__(
        self,
        scope: ReadScope,
        accepted: frozenset[Route],
        prices: dict[Route, int],
        source: Source,
        audit: Callable[[Event], None],
    ) -> None:
        self._scope = scope
        self._accepted = accepted
        self._prices = prices.copy()
        self._source = source
        self._audit = audit
        self._id = uuid4()
        self._seen: set[Route] = set()
        self._cost = self._bytes = 0
        self._owner: asyncio.Task[object] | None = None
        self._busy = False

    async def __aenter__(self) -> "Retrieval":
        if self._owner or self._scope.closed:
            raise Denied("closed")
        self._scope.claim()
        self._owner = asyncio.current_task()
        return self

    def _record(self, status: str) -> None:
        event = Event(self._id, self._scope.generation, len(self._seen), self._bytes, self._cost, status)
        try:
            self._audit(event)
        except Exception:
            if status != "cancelled":
                raise Denied("audit") from None

    def _stop(self) -> None:
        if not self._scope.closed:
            self._scope.close()
            self._seen.clear()
            self._prices.clear()
            self._accepted = frozenset()
            self._owner = None
            del self._source, self._audit

    async def __aexit__(self, *exc: object) -> None:
        if not self._scope.closed:
            try:
                self._record("cancelled" if exc[0] is asyncio.CancelledError else "closed")
            finally:
                self._stop()

    async def inspect_launcher(
        self,
        proposal: Route,
        call_tool: Callable[[str, dict[str, object]], Awaitable[DiscoveryResult | SDKDiscoveryResult]],
    ) -> Availability:
        """Terminal preflight for one accepted need. Never fall back to another source."""
        owner = asyncio.current_task()
        if owner is None or self._owner is not owner or self._busy or self._seen:
            raise Denied("inactive")
        self._busy = True
        status = "discovery_failed"
        try:
            if type(proposal) is not Route or proposal not in self._accepted or proposal not in self._prices:
                raise Denied("not_accepted")
            _, remaining = self._scope.check(proposal, starting=True)
            if owner.cancelling():
                raise asyncio.CancelledError
            async with asyncio.timeout(remaining / 1_000_000_000) as timer:
                try:
                    reply = await call_tool("list_routes", {})
                except Exception:
                    raise Denied("discovery_failed") from None
            if owner.cancelling():
                raise asyncio.CancelledError
            if timer.expired():
                raise Denied("timeout")
            evidence = _availability(reply, proposal)
            self._scope.check(proposal, starting=False)
            self._record("inventory_only")
            self._scope.check(proposal, starting=False)
            if owner.cancelling():
                raise asyncio.CancelledError
            status = "done"
            return evidence
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except Denied as error:
            status = str(error) if str(error) in REASONS else "discovery_failed"
            raise
        except Exception:
            raise Denied("discovery_failed") from None
        finally:
            try:
                if status not in ("done", "audit"):
                    self._record(status)
            finally:
                self._stop()
                self._busy = False

    async def read(self, proposal: Route) -> AcquisitionV1:
        owner = asyncio.current_task()
        if owner is None:
            raise Denied("inactive")
        if self._owner is not owner or self._busy:
            raise Denied("inactive")
        self._busy = True
        status = "source_failure"
        try:
            if type(proposal) is not Route or proposal not in self._accepted or proposal not in self._prices:
                raise Denied("not_accepted")
            route = next(r for r in self._prices if r == proposal)
            if route in self._seen:
                raise Denied("duplicate")
            price = self._prices[route]
            policy, _ = self._scope.check(route, starting=True)
            available = policy.byte_limit - self._bytes
            if type(price) is not int or price < 0 or self._cost + price > policy.cost_limit:
                raise Denied("cost")
            if len(self._seen) >= policy.requests or available <= 0:
                raise Denied("budget")
            self._seen.add(route)
            self._cost += price
            self._record("reserved")
            _, remaining = self._scope.check(route, starting=False)
            if owner.cancelling():
                raise asyncio.CancelledError
            body = bytearray()
            complete = False
            cancelled = False
            async with asyncio.timeout(remaining / 1_000_000_000) as timer:
                async with self._source(route, available) as stream:
                    try:
                        async for chunk in stream:
                            self._bytes += len(chunk)
                            if self._bytes > policy.byte_limit:
                                raise Denied("oversize")
                            self._scope.check(route, starting=False)
                            body.extend(chunk)
                        complete = True
                    except asyncio.CancelledError:
                        cancelled = True
                        raise
            # An adapter may suppress exceptions in __aexit__. Only normal EOF is evidence.
            if timer.expired():
                raise TimeoutError
            if cancelled or owner.cancelling():
                raise asyncio.CancelledError
            if not complete or not body:
                raise Denied("incomplete")
            self._scope.check(route, starting=False)
            result = AcquisitionV1(route.destination, self._scope.clock(), sha256(body).hexdigest(), bytes(body))
            self._record("received")
            self._scope.check(route, starting=False)
            if owner.cancelling():
                raise asyncio.CancelledError
            status = "received"
            return result
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except Denied as error:
            status = str(error) if str(error) in REASONS else "source_failure"
        except AccessFailure:
            status = "identity"
        except TimeoutError:
            status = "timeout"
        except Exception:
            status = "source_failure"
        finally:
            self._busy = False
            if status != "received":
                try:
                    if status != "audit":
                        self._record(status)
                finally:
                    self._stop()
        raise Denied(status)


REASONS = frozenset(
    "unauthorized policy_changed scope expired session_expired context invalid_limits "
    "not_accepted duplicate budget cost oversize closed incomplete audit unpublished no_live_need".split()
)


async def retrieve_mcp(
    session: SessionV2,
    question: str,
    decide: Callable[
        [str, dict[str, object], Callable[[str, dict[str, Any]], Awaitable[dict[str, object]]]],
        Awaitable[str],
    ],
) -> str:
    """R01 supplies the need and the agent. R02 exposes no host controls to it."""
    if not isinstance(question, str) or not question.strip():
        raise Denied("invalid_need")
    async with session:
        tools = {
            session.prefix + route.tool: (
                session.tool_specs() if hasattr(session, "tool_specs") else session.runtime.SPECS
            )[route.tool].json_schema()
            for route in session.prices
        }
        async with asyncio.timeout(session.operation_remaining()) as deadline:
            answer = await decide(question, tools, session.call)
        if deadline.expired():
            raise Denied("timeout")
        if not session.calls or not isinstance(answer, str) or not answer.strip():
            raise Denied("incomplete")
        for route in session.prices:
            # Final settlement is not a new bank dispatch. A now-ended worker
            # generation is immaterial if the request authority remains valid.
            session._authority(route)
    return answer
