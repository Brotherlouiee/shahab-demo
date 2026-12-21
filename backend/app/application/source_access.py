"""R02 single-hop source boundary. No production transport is registered."""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from backend.app.accounts.access import AccessFailure
from backend.app.accounts.public_read import Denied, ReadScope, Route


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
    host_dispatches: int = 0
    host_ceiling: int = 0


# Trusted port: one public read, no redirects/retries, bounded decoding,
# cancellation-safe cleanup. No caller token, model context or case data.
Source = Callable[[Route, int], AbstractAsyncContextManager[AsyncIterator[bytes]]]


@dataclass(frozen=True)
class HostBinding:
    """Trusted R02 mapping from reviewed host policy. Never model input."""

    route: Route
    run: str
    mission: str
    operation: str
    method: str
    size: int
    body_hash: str
    audit_dir: Path
    sign: Callable[[bytes], bytes] = field(repr=False)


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
        self._current: Route | None = None
        self._dispatches = self._ceilings = 0
        self._charged: set[Route] = set()
        self._indices: dict[str, int] = {}

    def answer_host(self, binding: HostBinding, folder: Path) -> None:
        """Respond only inside the owning source iterator, once per host index.

        Charge full network ceilings until settlement is available. Host
        dispatches share one price per exact route and cannot renew a scope.
        """
        owner = asyncio.current_task()
        route = binding.route
        if owner is None or owner is not self._owner or owner.cancelling() or self._current != route:
            raise Denied("inactive")
        if folder.parent != binding.audit_dir or not re.fullmatch(r"c02-[a-z0-9_]+", folder.name):
            raise Denied("scope")
        check = folder / "check.json"
        if folder.is_symlink() or folder.is_junction() or check.is_symlink() or not check.is_file():
            raise Denied("scope")
        with check.open("rb") as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            raise Denied("oversize")
        challenge = json.loads(raw)
        nonce = challenge["nonce"]
        ceiling = challenge["ceiling"]
        index = self._indices.get(binding.run, 0) + 1
        expected = dict(
            protocol="c02-v1",
            nonce=nonce,
            run=binding.run,
            mission=binding.mission,
            bank=route.bank,
            index=index,
            operation=binding.operation,
            method=binding.method,
            size=binding.size,
            ceiling=ceiling,
            destination=sha256(route.destination.encode()).hexdigest(),
            body_hash=binding.body_hash,
        )
        payload = json.dumps(expected, sort_keys=True, separators=(",", ":")).encode()
        if not isinstance(nonce, str) or not re.fullmatch("[0-9a-f]{32}", nonce):
            raise Denied("scope")
        if json.dumps(challenge, sort_keys=True, separators=(",", ":")).encode() != payload:
            raise Denied("scope")
        policy, _ = self._scope.check(route, starting=False)
        if type(ceiling) is not int or ceiling <= 0 or self._ceilings + ceiling > policy.byte_limit:
            raise Denied("budget")
        if self._dispatches >= policy.requests:
            raise Denied("budget")
        if route in self._charged:
            price = self._prices[route]
            if self._cost + price > policy.cost_limit:
                raise Denied("cost")
            self._cost += price
        self._charged.add(route)
        self._indices[binding.run] = index
        self._dispatches += 1
        self._ceilings += ceiling
        self._record("host_reserved")
        self._scope.check(route, starting=False)
        signature = binding.sign(payload)
        if len(signature) != 64:
            raise Denied("scope")
        pending = folder / "reply.tmp"
        with pending.open("xb") as stream:
            self._scope.check(route, starting=False)
            if owner.cancelling():
                raise asyncio.CancelledError
            stream.write(signature)
        try:
            self._scope.check(route, starting=False)
            if owner.cancelling():
                raise asyncio.CancelledError
            pending.replace(folder / "continue.sig")
        finally:
            pending.unlink(missing_ok=True)

    async def __aenter__(self) -> "Retrieval":
        if self._owner or self._scope.closed:
            raise Denied("closed")
        self._scope.claim()
        self._owner = asyncio.current_task()
        return self

    def _record(self, status: str) -> None:
        event = Event(
            self._id,
            self._scope.generation,
            len(self._seen),
            self._bytes,
            self._cost,
            status,
            self._dispatches,
            self._ceilings,
        )
        try:
            self._audit(event)
        except Exception:
            if status != "cancelled":
                raise Denied("audit") from None

    def _stop(self) -> None:
        if not self._scope.closed:
            self._scope.close()
            self._seen.clear()
            self._charged.clear()
            self._indices.clear()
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
                self._current = route
                try:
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
                finally:
                    self._current = None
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
            self._current = None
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
