"""Local Adviser ingress. Only the server may install or replace a read binding."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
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
    proposal: Proposal, app: Any, actor: AccountActor, access: AccountAccess,
    token: str, correlation: str,
) -> tuple[AdviserTunnel, SessionV2, list[ReceiptV2]]:
    """One admission path for the authenticated HTTP and local MCP entrances."""
    binding = app.state.adviser_read
    unavailable = ApiError(
        status_code=503,
        code=ErrorCode.SERVICE_UNAVAILABLE,
        message="Public read unavailable.",
    )
    tunnel = getattr(app.state, "adviser_tunnel", None)
    server = getattr(app.state, "adviser_server", None)
    if not isinstance(binding, AdviserRead) or not isinstance(tunnel, AdviserTunnel) or not server or server.done():
        raise unavailable

    # AccountAccess.actor rechecks the credential and active account on every
    # check, including reserve. Never switch deployments during a retrieval.
    scoped_policy = binding.policy

    def current(account_id: UUID) -> ReadPolicyV1 | None:
        live = app.state.adviser_read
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
    eligible = policy.routes & policy.live_need & policy.published
    accepted = {r: price for r, price in binding.accepted.items() if r in eligible and r.bank == proposal.bank}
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
        scoped_policy = replace(policy, routes=frozenset({route}), live_need=frozenset({route}),
                                published=frozenset({route}))
    session = SessionV2.from_backend(
        access,
        token,
        current,
        accepted,
        binding.bank,
        binding.runtime,
        binding.private,
        audit,
    )
    session.delivery_limit = proposal.delivery_limit
    session.resume_token = proposal.continuation
    return tunnel, session, receipts


async def submit_local_question(
    app: Any, identity: LocalAdviserIdentity, question: str, bank: str,
    delivery_limit: int | None = None, continuation: str | None = None,
) -> dict[str, object]:
    """Trusted LOCAL-only MCP admission; model supplies only the ordinary proposal."""
    try:
        if (app.state.settings.environment is not AppEnvironment.LOCAL
                or getattr(app.state, "adviser_mcp_identity", None) is not identity
                or identity.access.actor(identity.token) != identity.actor.account_id):
            raise Denied("unauthorized")
        proposal = Proposal(question=question, bank=bank, delivery_limit=delivery_limit, continuation=continuation)
        correlation = uuid4().hex
        tunnel, session, receipts = prepare_public_read(
            proposal, app, identity.actor, identity.access, identity.token, correlation,
        )
        return {"status": "ok", "data": await tunnel.submit(
            session, proposal.question, correlation, receipts,
        )}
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
        proposal, request.app, actor, access, token, correlation,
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
