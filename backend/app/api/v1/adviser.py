"""Local Adviser ingress. Only the server may install or replace a read binding."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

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
from backend.app.application.tunnel_session import AdviserTunnel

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


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    question: str = Field(min_length=1, max_length=4096)
    bank: str = Field(min_length=1, max_length=128)


@router.post("/adviser/public-read", include_in_schema=False)
async def public_read(
    proposal: Proposal,
    request: Request,
    actor: Annotated[AccountActor, Depends(authenticated_account)],
    access: Annotated[AccountAccess, Depends(access_service)],
    token: Annotated[str, Depends(bearer_token)],
) -> dict[str, object]:
    binding = request.app.state.adviser_read
    unavailable = ApiError(
        status_code=503,
        code=ErrorCode.SERVICE_UNAVAILABLE,
        message="Public read unavailable.",
    )
    tunnel = getattr(request.app.state, "adviser_tunnel", None)
    server = getattr(request.app.state, "adviser_server", None)
    if not isinstance(binding, AdviserRead) or not isinstance(tunnel, AdviserTunnel) or not server or server.done():
        raise unavailable

    # AccountAccess.actor rechecks the credential and active account on every
    # check, including reserve. Never switch deployments during a retrieval.
    def current(account_id: UUID) -> ReadPolicyV1 | None:
        live = request.app.state.adviser_read
        if live is not binding or account_id != actor.account_id or live.policy.actor != account_id:
            return None
        return binding.policy

    correlation = correlation_id_for(request)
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
    try:
        await tunnel.retrieve(session, proposal.question, correlation, receipts)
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
        "accounting": {
            "generations": len(receipts),
            "calls": sum(r.calls for r in receipts),
            "requests": sum(r.requests for r in receipts),
            "bytes": sum(r.decoded_bytes for r in receipts),
            "settled": True,
        },
    }
