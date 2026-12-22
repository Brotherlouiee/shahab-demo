"""C02:004/005. Request-local authorization for one server-approved retrieval."""

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic_ns
from uuid import UUID, uuid4

from .access import AccountAccess


class Denied(Exception):
    """Only fixed reason codes cross the audit boundary."""


@dataclass(frozen=True, repr=False)
class Route:
    domain: str
    bank: str
    tool: str
    destination: str
    arguments: tuple[tuple[str, object], ...]
    service: str
    capability: str

    def __hash__(self) -> int:
        def freeze(value: object) -> object:
            if isinstance(value, dict):
                return tuple(sorted((key, freeze(item)) for key, item in value.items()))
            if isinstance(value, (list, tuple)):
                return tuple(freeze(item) for item in value)
            return value

        return hash(
            (
                self.domain,
                self.bank,
                self.tool,
                self.destination,
                freeze(self.arguments),
                self.service,
                self.capability,
            )
        )


@dataclass(frozen=True, repr=False)
class ReadPolicyV1:
    """Trusted backend snapshot, never constructed from a model payload.

    Deadlines use this process's monotonic clock. Limits cover this retrieval.
    A policy reader must also check active membership and current consent.
    """

    actor: UUID
    tenant: UUID
    role: str
    plan: str
    purpose: str
    revision: str
    routes: frozenset[Route]
    execution_allowed: bool
    consent_until: int
    authority_until: int
    ttl_ns: int
    requests: int
    byte_limit: int
    cost_limit: int
    renewals: int
    domain: str
    experience_mode: str
    published: frozenset[Route]
    live_need: frozenset[Route]
    plan_entitled: bool
    source_permitted: bool
    mcp_binding: str | None = None


PolicyReader = Callable[[UUID], ReadPolicyV1 | None]


class ReadScope:
    """Internal C02 binding. A successful check alone cannot dispatch a request."""

    def __init__(
        self,
        access: AccountAccess,
        token: str,
        current: PolicyReader | None = None,
        clock: Callable[[], int] = monotonic_ns,
    ) -> None:
        self._actor = lambda: access.actor(token)
        self._current = current
        self.clock = clock
        self._bound: ReadPolicyV1 | None = None
        self._until = 0
        self.session: UUID | None = None
        self.generation = 0
        self.closed = False
        self._claimed = False

    def claim(self) -> None:
        if self._claimed or self.closed:
            raise Denied("closed")
        self._claimed = True

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.session = self._bound = None
        del self._actor, self._current

    def check(self, route: Route, *, starting: bool) -> tuple[ReadPolicyV1, int]:
        if self.closed or not self._claimed:
            raise Denied("closed")
        actor = self._actor()
        policy = self._current(actor) if self._current is not None else None
        now = self.clock()
        if policy is None or policy.actor != actor or policy.execution_allowed is not True:
            raise Denied("unauthorized")
        if self._bound is not None and policy != self._bound:
            raise Denied("policy_changed")
        if not all((policy.tenant, policy.role, policy.plan, policy.revision)) or policy.purpose != "adviser.public":
            raise Denied("context")
        if policy.experience_mode != "adviser" or policy.domain != route.domain:
            raise Denied("context")
        if policy.plan_entitled is not True or policy.source_permitted is not True:
            raise Denied("unauthorized")
        fields = (route.bank, route.domain, route.tool, route.destination, route.service, route.capability)
        context = (policy.role, policy.plan, policy.revision)
        if route not in policy.routes or any(not item or "*" in item for item in fields + context):
            raise Denied("scope")
        if route not in policy.published:
            raise Denied("unpublished")
        if route not in policy.live_need:
            raise Denied("no_live_need")
        if not route.destination.startswith("https://") or "@" in route.destination:
            raise Denied("scope")
        limits = (
            policy.ttl_ns,
            policy.requests,
            policy.byte_limit,
            policy.cost_limit,
            policy.authority_until,
            policy.consent_until,
            policy.renewals,
        )
        if any(type(n) is not int or n < 0 for n in limits) or not policy.ttl_ns:
            raise Denied("invalid_limits")
        end = min(policy.consent_until, policy.authority_until)
        if now >= end:
            raise Denied("expired")
        if now >= self._until:
            if not starting or self.generation > policy.renewals:
                raise Denied("session_expired")
            self._bound = policy
            self.session = uuid4()
            self.generation += 1
            self._until = min(end, now + policy.ttl_ns)
        return policy, self._until - now
