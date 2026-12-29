"""C02:004/005. Request-local authorization for one server-approved retrieval."""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from time import monotonic_ns
from typing import Any
from unicodedata import normalize
from uuid import UUID, uuid4

from .access import AccountAccess, AccessFailure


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

    def authority(self, route: Route) -> tuple[ReadPolicyV1, int]:
        """Check the request authority without opening or renewing a worker generation."""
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
        return policy, end - now

    def delivery_guard(self, route: Route) -> Callable[[], bool]:
        """Retain only a read-result authority check, not a dispatch capability.

        A completed POST has already closed its worker scope. The captured
        reader must still observe the same authenticated owner, publication,
        request policy and absolute deadline before any deferred result leaves
        Backend. Closing a worker never renews these facts.
        """
        policy, _ = self.authority(route)
        actor, current, clock = self._actor, self._current, self.clock

        def allowed() -> bool:
            try:
                return (
                    current is not None
                    and current(actor()) == policy
                    and clock() < min(policy.consent_until, policy.authority_until)
                )
            except (Denied, AccessFailure):
                return False

        return allowed

    def retire_generation(self) -> None:
        """Fence a settled technical generation; never extend its request authority."""
        if self.closed or not self._claimed or not self.generation:
            raise Denied("closed")
        self._until = 0

    def check(self, route: Route, *, starting: bool) -> tuple[ReadPolicyV1, int]:
        policy, _ = self.authority(route)
        now = self.clock()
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


# ADR-RAG-10: policy values must be independently reviewed, not hardcoded here.
# A reusable publication carries an explicit rule table under the owner signature.
# The rule table selects a resource budget only; it cannot choose tools, URLs,
# banks, arguments, or extend the authenticated read scope.
_C02_ASSESSMENT_FIELDS = {"policy", "complexity", "risk", "information_need", "evaluation_basis", "request_class"}
_C02_LIMIT_FIELDS = {
    "requests",
    "calls",
    "decoded_bytes",
    "seconds",
    "per_response_bytes",
    "cost_limit",
    "renewals",
    "authority_seconds",
    "cache_ttl",
    "max_redirects",
    "generation_seconds",
}


def c02_assessment_valid(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == _C02_ASSESSMENT_FIELDS
        and value["policy"] == "ADR-RAG-10"
        and all(isinstance(v, str) and v.strip() for v in value.values())
    )


def c02_limits_valid(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == _C02_LIMIT_FIELDS
        and all(type(v) is int and v >= 0 for v in value.values())
        and all(value[k] for k in _C02_LIMIT_FIELDS - {"renewals", "cache_ttl", "max_redirects"})
        and value["cache_ttl"] == 0
        and value["generation_seconds"] <= value["seconds"] <= value["authority_seconds"]
        and 1024 <= value["per_response_bytes"] <= value["decoded_bytes"]
    )


def _question_key(text: str) -> str:
    return " ".join(normalize("NFKC", text).casefold().replace("ي", "ی").replace("ك", "ک").split())


def reviewed_request_policy(value: Any, ceiling: Mapping[str, int]) -> bytes:
    """Validate an explicit reusable policy, never infer it from a historic grant."""
    if (
        not isinstance(value, dict)
        or set(value) != {"version", "rules"}
        or type(value["version"]) is not int
        or value["version"] != 1
        or not isinstance(value["rules"], list)
        or not value["rules"]
    ):
        raise ValueError("invalid reusable C02 policy")
    seen: set[str] = set()
    for i, rule in enumerate(value["rules"]):
        if not isinstance(rule, dict) or set(rule) != {"contains_any", "assessment", "limits"}:
            raise ValueError("invalid C02 request rule")
        terms = rule["contains_any"]
        if (
            not isinstance(terms, list)
            or not all(isinstance(term, str) and _question_key(term) for term in terms)
            or bool(terms) == (i == len(value["rules"]) - 1)
            or not c02_assessment_valid(rule["assessment"])
            or not c02_limits_valid(rule["limits"])
            or any(v > ceiling[k] for k, v in rule["limits"].items())
            or rule["limits"]["max_redirects"] != ceiling["max_redirects"]
        ):
            raise ValueError("invalid or outside approved C02 request rule")
        keys = {_question_key(term) for term in terms}
        if len(keys) != len(terms) or seen & keys:
            raise ValueError("ambiguous C02 rule")
        seen.update(keys)
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def evaluate_request_policy(policy: bytes, question: str) -> tuple[dict[str, str], dict[str, int]]:
    """Evaluate the natural question against the independently reviewed rule table.

    The final, explicitly approved fallback covers an otherwise unmatched public
    read request; it is not an implicit default or fabricated budget. The
    resource classification never constrains the agent's tool choices.
    """
    key = _question_key(question)
    if not key:
        raise Denied("invalid_retrieval_need")
    for rule in json.loads(policy)["rules"]:
        if not rule["contains_any"] or any(_question_key(term) in key for term in rule["contains_any"]):
            return dict(rule["assessment"]), dict(rule["limits"])
    raise Denied("missing_c02_policy")
