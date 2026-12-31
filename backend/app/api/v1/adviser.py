"""Local Adviser ingress. Only the server may install or replace a read binding."""

import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.app.accounts.access import AccessFailure, AccountAccess
from backend.app.accounts.identity import AccountActor
from backend.app.accounts.public_read import Denied, ReadPolicyV1, Route
from backend.app.api.errors import ApiError, ErrorCode, correlation_id_for
from backend.app.api.v1.account_access import (
    access_service,
    authenticated_account,
    bearer_token,
    safe_failure,
)
from backend.app.application.mcp_session import PublishedBank, ReceiptV2, SessionV2
from backend.app.application.tunnel_session import AdviserTunnel, TraceTarget
from backend.app.core.config import AppEnvironment

router = APIRouter()


@dataclass(frozen=True, repr=False)
class AdviserRead:
    """Trusted local deployment for one owner. Replace or clear on revocation."""

    policy: ReadPolicyV1
    accepted: Mapping[Route, int]
    bank: PublishedBank
    runtime: Any
    private: Path
    audit: Callable[[str, ReceiptV2], None]
    trace_tool: TraceTarget | None = None
    # Managed publications are one-use C02 grants, durably fenced before dispatch.
    publication_claim: Path | None = None
    # Explicit, verified reusable publications can issue a fresh retrieval.
    # This is server-owned; no proposal can carry a policy or budget.
    issue_request: Callable[[str, str], tuple[PublishedBank, ReadPolicyV1]] | None = None
    # Signed names/official seed are admission aliases only; no bank profile publication.
    discovery_aliases: tuple[str, ...] = ()


def select_adviser_read(installed: AdviserRead | Mapping[str, AdviserRead] | None, bank: str) -> AdviserRead | None:
    """Select only a server-published binding; do not construct authority from a proposal."""
    if isinstance(installed, AdviserRead):
        return installed if any(route.bank == bank for route in installed.accepted) else None
    if isinstance(installed, Mapping):
        binding = installed.get(bank)
        if isinstance(binding, AdviserRead):
            return binding
        # Alias lookup applies only to independently signed discovery scopes.
        from unicodedata import normalize

        def name(value):
            return " ".join(normalize("NFKC", value).replace("�", "?").replace("�", "?").split()).casefold()

        matches = [
            row
            for row in installed.values()
            if row.bank.discovery_scope is not None
            and any(name(alias) == name(bank) for alias in row.discovery_aliases)
        ]
        return matches[0] if len(matches) == 1 else None
    return None


def published_bindings(installed: Mapping[str, AdviserRead]) -> dict[str, AdviserRead]:
    """Validate the existing publication collection, without creating or enlarging grants."""
    result: dict[str, AdviserRead] = {}
    runtime = None
    artifact = None
    for bank, binding in installed.items():
        if not isinstance(binding, AdviserRead) or not isinstance(bank, str) or not bank:
            raise ValueError("invalid adviser publication")
        profile = json.loads(binding.bank.profile)
        if (
            profile.get("site_id" if binding.bank.discovery_scope is not None else "bank_id") != bank
            or not binding.accepted
            or sha256(binding.bank.profile).hexdigest() != binding.bank.profile_digest
            or any(r.bank != bank for r in binding.accepted)
            or any(r.bank != bank for r in binding.policy.routes)
            or binding.policy.mcp_binding != binding.bank.binding()
            or (runtime is not None and runtime is not binding.runtime)
            or (artifact is not None and dict(binding.bank.artifact) != artifact)
            or any(
                b.private.is_relative_to(binding.private) or binding.private.is_relative_to(b.private)
                for b in result.values()
            )
            or (isinstance(binding.trace_tool, TraceTarget) and binding.trace_tool.bank != bank)
            or (binding.publication_claim is not None and not binding.publication_claim.is_absolute())
            or (binding.issue_request is not None) != (binding.bank.request_policy is not None)
            or (binding.bank.publication_digest is not None) != (binding.bank.request_policy is not None)
            or (binding.issue_request is not None and binding.publication_claim is not None)
            or binding.bank.publication_identity is not None
            or bool(binding.discovery_aliases) != (binding.bank.discovery_scope is not None)
            or (
                binding.bank.discovery_scope is not None
                and profile.get("bank_profile_candidate", False)
                is not binding.bank.discovery_scope.get("bank_profile_candidate", False)
            )
            or (
                binding.bank.discovery_scope is not None
                and (
                    not binding.issue_request
                    or profile.get("configured_gets", [])
                    != binding.bank.discovery_scope.get("reviewed_configured_gets", [])
                    or profile.get("tls_trust_store", "certifi")
                    != binding.bank.discovery_scope.get("tls_trust_store", "certifi")
                    or profile.get("reviewed_display_selectors", [])
                    != binding.bank.discovery_scope.get("reviewed_display_selectors", [])
                    or profile.get("public_search_contracts", {})
                    != binding.bank.discovery_scope.get("public_search_contracts", {})
                    or profile.get("public_ocr") != binding.bank.discovery_scope.get("public_ocr")
                    or profile.get("ordinary_browser") != binding.bank.discovery_scope.get("ordinary_browser")
                    or profile.get("public_referrer_pairs", [])
                    != binding.bank.discovery_scope.get("public_referrer_pairs", [])
                    or (binding.bank.read_contract is not None and bool(profile.get("configured_gets")))
                    or (binding.bank.discovery_scope.get("mode") == "reviewed_public_post")
                    != (binding.bank.read_contract is not None)
                )
            )
        ):
            raise ValueError("inconsistent adviser publication binding")
        runtime = binding.runtime
        artifact = dict(binding.bank.artifact)
        result[bank] = binding
    # A name/URL can never silently select the wrong source.
    from unicodedata import normalize

    def alias_key(value):
        return " ".join(normalize("NFKC", value).replace("�", "?").replace("�", "?").split()).casefold()

    require_unique: set[str] = set()
    for key, row in result.items():
        local = {alias_key(alias) for alias in (key, *row.discovery_aliases)}
        if local & require_unique:
            raise ValueError("ambiguous discovery alias")
        require_unique |= local
    return result


def available_banks(app: Any, identity: "LocalAdviserIdentity") -> list[dict[str, object]]:
    """Metadata only; eligibility is checked again by the existing C02/SessionV2 path."""
    if (
        getattr(app.state, "adviser_mcp_identity", None) is not identity
        or identity.access.actor(identity.token) != identity.actor.account_id
    ):
        return []
    installed = app.state.adviser_read
    if not isinstance(installed, Mapping):
        return []
    now = monotonic_ns()
    rows = []
    for bank, binding in sorted(installed.items()):
        if binding.bank.discovery_scope is not None:
            continue
        policy = binding.policy
        if (
            (
                binding.publication_claim is not None
                and (binding.publication_claim.exists() or binding.publication_claim.is_symlink())
            )
            or policy.actor != identity.actor.account_id
            or not policy.execution_allowed
            or not policy.plan_entitled
            or not policy.source_permitted
            or now >= min(policy.consent_until, policy.authority_until)
            or policy.mcp_binding != binding.bank.binding()
        ):
            continue
        eligible = set(binding.accepted) & policy.routes & policy.live_need & policy.published
        tools = sorted({r.tool for r in eligible if r.bank == bank})
        if tools:
            rows.append(
                dict(
                    bank_id=bank,
                    profile_digest=binding.bank.profile_digest,
                    mode="get" if binding.bank.read_contract is None else "post",
                    tools=tools,
                )
            )
    return rows


def available_discovery(app: Any, identity: "LocalAdviserIdentity") -> list[dict[str, object]]:
    """Authorized discovery targets are not members of available_banks."""
    if (
        getattr(app.state, "adviser_mcp_identity", None) is not identity
        or identity.access.actor(identity.token) != identity.actor.account_id
    ):
        return []
    installed = app.state.adviser_read
    if not isinstance(installed, Mapping):
        return []
    now = monotonic_ns()
    rows = []
    for site, binding in sorted(installed.items()):
        policy = binding.policy
        if (
            binding.bank.discovery_scope is None
            or policy.actor != identity.actor.account_id
            or not (policy.execution_allowed and policy.plan_entitled and policy.source_permitted)
            or now >= min(policy.consent_until, policy.authority_until)
            or policy.mcp_binding != binding.bank.binding()
        ):
            continue
        tools = sorted({r.tool for r in set(binding.accepted) & policy.routes & policy.live_need & policy.published})
        if tools:
            rows.append(
                dict(
                    site_id=site,
                    aliases=list(binding.discovery_aliases),
                    entry_url=binding.bank.discovery_scope["root"],
                    mode="post" if binding.bank.read_contract is not None else "get",
                    tools=tools,
                    operational_bank_profile=False,
                )
            )
    return rows


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    question: str = Field(min_length=1, max_length=4096)
    bank: str = Field(min_length=1, max_length=128)
    delivery_limit: int | None = None
    continuation: str | None = None


@dataclass(frozen=True, repr=False)
class LocalAdviserIdentity:
    """Only the existing explicitly installed LOCAL owner credential."""

    access: AccountAccess
    actor: AccountActor
    token: str


def prepare_public_read(
    proposal: Proposal,
    app: Any,
    actor: AccountActor,
    access: AccountAccess,
    token: str,
    correlation: str,
) -> tuple[AdviserTunnel, SessionV2, list[ReceiptV2]]:
    """One admission path for the authenticated HTTP and local MCP entrances."""
    installed = app.state.adviser_read
    binding = select_adviser_read(installed, proposal.bank)
    unavailable = ApiError(
        status_code=503,
        code=ErrorCode.SERVICE_UNAVAILABLE,
        message="Public read unavailable.",
    )
    tunnel = getattr(app.state, "adviser_tunnel", None)
    server = getattr(app.state, "adviser_server", None)
    if not isinstance(tunnel, AdviserTunnel) or not server or server.done() or installed is None:
        raise unavailable
    if binding is None:
        raise ApiError(status_code=403, code=ErrorCode.FORBIDDEN, message="Public read denied.")

    # AccountAccess.actor rechecks the credential and active account on every
    # check, including reserve. Never switch deployments during a retrieval.
    scoped_policy = binding.policy
    session_bank = binding.bank
    canonical_bank = next(iter(binding.accepted)).bank

    def current(account_id: UUID) -> ReadPolicyV1 | None:
        live = select_adviser_read(app.state.adviser_read, proposal.bank)
        if live is not binding or account_id != actor.account_id or live.policy.actor != account_id:
            return None
        return scoped_policy

    receipts: list[ReceiptV2] = []

    def audit(receipt: ReceiptV2) -> None:
        binding.audit(correlation, receipt)
        receipts.append(receipt)

    forbidden = ApiError(status_code=403, code=ErrorCode.FORBIDDEN, message="Public read denied.")
    policy = current(actor.account_id)
    if policy is None:
        raise forbidden
    if binding.bank.request_policy is not None:
        # A reusable publication is not a reusable grant. Obtain a fresh,
        # independently evaluated request budget before creating SessionV2.
        if (
            binding.issue_request is None
            or binding.publication_claim is not None
            or tunnel.bank_busy(canonical_bank)
            or access.actor(token) != actor.account_id
            or not policy.execution_allowed
            or not policy.plan_entitled
            or not policy.source_permitted
            or monotonic_ns() >= min(policy.consent_until, policy.authority_until)
        ):
            raise forbidden
        try:
            session_bank, issued = binding.issue_request(proposal.question, correlation)
        except (ValueError, AccessFailure, Denied) as error:
            raise forbidden from error
        ceiling = binding.bank.c02_limits
        budget = session_bank.c02_limits
        if (
            ceiling is None
            or budget is None
            or set(budget) != set(ceiling)
            or any(type(value) is not int or not 0 <= value <= ceiling[k] for k, value in budget.items())
            or replace(
                session_bank,
                requests=binding.bank.requests,
                decoded_bytes=binding.bank.decoded_bytes,
                seconds=binding.bank.seconds,
                calls=binding.bank.calls,
                c02_limits=ceiling,
                c02_assessment_sha256=binding.bank.c02_assessment_sha256,
                publication_identity=None,
            )
            != binding.bank
            or session_bank.publication_identity != binding.bank.binding()
            or session_bank.c02_assessment_sha256 == binding.bank.c02_assessment_sha256
            or (session_bank.requests, session_bank.decoded_bytes, session_bank.seconds, session_bank.calls)
            != (budget["requests"], budget["decoded_bytes"], budget["seconds"], budget["calls"])
            or issued.mcp_binding != session_bank.binding()
            or issued.revision == policy.revision
            or not issued.routes <= policy.routes
            or not issued.published <= policy.published
            or not issued.live_need <= policy.live_need
            or issued.authority_until > policy.authority_until
            or issued.consent_until > policy.consent_until
            or replace(
                issued,
                revision=policy.revision,
                routes=policy.routes,
                published=policy.published,
                live_need=policy.live_need,
                authority_until=policy.authority_until,
                consent_until=policy.consent_until,
                ttl_ns=policy.ttl_ns,
                requests=policy.requests,
                byte_limit=policy.byte_limit,
                cost_limit=policy.cost_limit,
                renewals=policy.renewals,
                mcp_binding=policy.mcp_binding,
            )
            != policy
            or (issued.requests, issued.byte_limit, issued.cost_limit, issued.renewals, issued.ttl_ns)
            != (
                budget["requests"],
                budget["decoded_bytes"],
                budget["cost_limit"],
                budget["renewals"],
                budget["generation_seconds"] * 1_000_000_000,
            )
        ):
            raise forbidden
        scoped_policy = policy = issued
    eligible = policy.routes & policy.live_need & policy.published
    accepted = {r: price for r, price in binding.accepted.items() if r in eligible and r.bank == canonical_bank}
    if not accepted:
        raise forbidden
    if proposal.delivery_limit is not None or proposal.continuation is not None:
        if binding.bank.durable is None or len(accepted) != 1:
            raise forbidden
    if binding.bank.durable is not None:
        # Only the delivery count may vary within the independently reviewed
        # contract; bank, operation, filters, source and all budgets stay fixed.
        (published_route,) = accepted
        rule = binding.runtime.parse(binding.bank.read_contract)
        try:
            full = binding.runtime.get.runner.selection(rule)
            chosen = binding.runtime.get.runner.selection(rule, proposal.delivery_limit)
            if dict(published_route.arguments) != full:
                raise Denied("invalid_published_route")
        except (ValueError, KeyError, TypeError, Denied) as error:
            raise forbidden from error
        route = replace(published_route, arguments=tuple(sorted(chosen.items())))
        accepted = {route: accepted[published_route]}
        scoped_policy = replace(
            policy, routes=frozenset({route}), live_need=frozenset({route}), published=frozenset({route})
        )
    # Claim only after all request checks, and before any dispatch/await. An
    # already running predecessor must settle before a replacement is admitted.
    if binding.publication_claim is not None:
        if (
            tunnel.bank_busy(proposal.bank)
            or not policy.execution_allowed
            or not policy.plan_entitled
            or not policy.source_permitted
            or monotonic_ns() >= min(policy.consent_until, policy.authority_until)
        ):
            raise forbidden
        try:
            with binding.publication_claim.open("x", encoding="ascii") as marker:
                marker.write(binding.bank.binding())
                marker.flush()
                os.fsync(marker.fileno())
        except OSError as error:
            raise forbidden from error
    session = SessionV2.from_backend(
        access,
        token,
        current,
        accepted,
        session_bank,
        binding.runtime,
        binding.private,
        audit,
    )
    session.delivery_limit = proposal.delivery_limit
    session.resume_token = proposal.continuation
    return tunnel, session, receipts


async def submit_local_question(
    app: Any,
    identity: LocalAdviserIdentity,
    question: str,
    bank: str,
    delivery_limit: int | None = None,
    continuation: str | None = None,
) -> dict[str, object]:
    """Trusted LOCAL-only MCP admission; model supplies only the ordinary proposal."""
    try:
        if (
            app.state.settings.environment is not AppEnvironment.LOCAL
            or getattr(app.state, "adviser_mcp_identity", None) is not identity
            or identity.access.actor(identity.token) != identity.actor.account_id
        ):
            raise Denied("unauthorized")
        proposal = Proposal(question=question, bank=bank, delivery_limit=delivery_limit, continuation=continuation)
        correlation = uuid4().hex
        tunnel, session, receipts = prepare_public_read(
            proposal,
            app,
            identity.actor,
            identity.access,
            identity.token,
            correlation,
        )
        return {
            "status": "ok",
            "data": await tunnel.submit(
                session,
                proposal.question,
                correlation,
                receipts,
            ),
        }
    except (AccessFailure, ApiError, Denied, OSError, ValidationError):
        return {"status": "blocked", "data": {"reason": "scope_or_execution_denied"}}


@router.post("/adviser/public-read", include_in_schema=False)
async def public_read(
    proposal: Proposal,
    request: Request,
    actor: Annotated[AccountActor, Depends(authenticated_account)],
    access: Annotated[AccountAccess, Depends(access_service)],
    token: Annotated[str, Depends(bearer_token)],
) -> dict[str, object]:
    correlation = correlation_id_for(request)
    tunnel, session, receipts = prepare_public_read(
        proposal,
        request.app,
        actor,
        access,
        token,
        correlation,
    )
    unavailable = ApiError(status_code=503, code=ErrorCode.SERVICE_UNAVAILABLE, message="Public read unavailable.")
    forbidden = ApiError(status_code=403, code=ErrorCode.FORBIDDEN, message="Public read denied.")
    evidence_acceptance: dict[str, object] = {}
    try:
        await tunnel.retrieve(session, proposal.question, correlation, receipts, evidence_acceptance)
    except AccessFailure as failure:
        raise safe_failure(failure) from None
    except Denied:
        raise forbidden from None
    except OSError:
        raise unavailable from None
    if not receipts or not receipts[-1].completed or not all(r.settled for r in receipts):
        raise unavailable
    return {
        "correlationId": correlation,
        "status": "closed",
        "evidenceAcceptance": evidence_acceptance,
        "accounting": {
            "generations": len(receipts),
            "calls": sum(r.calls for r in receipts),
            "requests": sum(r.requests for r in receipts),
            "bytes": sum(r.decoded_bytes for r in receipts),
            "settled": True,
        },
    }
