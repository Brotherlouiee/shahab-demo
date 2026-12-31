"""In-process bridge from the isolated Unix gateway to the existing Host ledger.

Not a browser-control API; binding requires actual trusted orchestration and
signed scope validation before any request can be reserved in the existing Host.
This adapter never starts a browser, grants HTTP admission, or creates C02.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .ordinary_browser_container_policy import WorkerContainerPolicy, WorkerIsolationProof
from .ordinary_browser_gateway import ConnectAdmission, GatewayDenied


@dataclass(frozen=True, slots=True, repr=False, eq=False)
class _WireReservation:
    token: str
    request: ConnectAdmission


@dataclass(slots=True, repr=False, eq=False)
class _HttpGrant:
    request_id: str
    token: str
    ceiling: int
    received: int = 0
    next_sequence: int = 1


class ExistingHostConnectAuthority:
    """Use one actual Host's signed policy and independent transport ledger.

    The trusted orchestrator supplies fresh actual inspect proof and repeats
    its independent verification. Do not construct this from API/agent inputs.
    HTTP admission remains the separate CDP-controlled Host operation.
    """

    def __init__(
        self,
        *,
        host: Any,
        owner: str,
        scope: dict,
        policy: WorkerContainerPolicy,
        proof: WorkerIsolationProof,
        clock=time.time,
    ):
        try:
            digest = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            worker = scope["worker"]
            self._expires = min(datetime.fromisoformat(scope["expires_at"]).timestamp(), policy.expires_at)
            matches = (
                type(policy) is WorkerContainerPolicy
                and type(proof) is WorkerIsolationProof
                and proof.matches(policy, now=clock())
                and digest == policy.authority_sha256
                and worker["seccomp_sha256"] == policy.seccomp_sha256
                and proof.seccomp_sha256 == policy.seccomp_sha256
                and worker["image_id"] == policy.image_id
                and worker["uid"] == policy.uid
                and worker["gid"] == policy.gid
                and worker["memory_bytes"] == policy.memory_bytes
                and worker["pids_limit"] == policy.pids_limit
                and worker["cpu_nanos"] == policy.cpu_nanos
                and worker["tmpfs_bytes"] == policy.tmpfs_bytes
                and worker["shm_bytes"] == policy.shm_bytes
            )
            if not matches or not host.bind_ordinary_browser(
                owner=owner,
                context_id=policy.session_id,
                verified_scope_sha256=digest,
                isolation_proof_sha256=proof.evidence_sha256,
            ):
                raise GatewayDenied()
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            raise GatewayDenied("ordinary_browser_host_binding_unverified") from None
        self._host = host
        self._owner = owner
        self._context = policy.session_id
        self._digest = digest
        self._origin = scope["origin"].removeprefix("https://")
        self._ip = scope["public_ip"]
        self._clock = clock
        self._reservations: dict[str, _WireReservation] = {}
        self._http: dict[str, _HttpGrant] = {}

    def admit_http(
        self,
        *,
        request_id: str,
        url: str,
        method: str,
        resource_type: str,
        has_post_data: bool,
        navigation_authorization: Any = None,
    ) -> object:
        """Trusted CDP event only; actual shared Host accounting, never agent input.

        No permission travels from a previously settled request. The caller must
        still implement the CDP/OCI trust boundary and close on ambiguous events.
        The provider remains disabled until that complete path is verified.
        """
        if (
            type(has_post_data) is not bool
            or has_post_data
            or method not in {"GET", "OPTIONS"}
            or self._clock() >= self._expires
            or request_id in self._http
        ):
            raise GatewayDenied()
        host = self._host
        with host.lock:
            if not host.prepare_ordinary_browser_request(
                owner=self._owner,
                context_id=self._context,
                request_id=request_id,
                url=url,
                verb=method,
                resource_type=resource_type,
                navigation_authorization=navigation_authorization,
            ):
                raise GatewayDenied()
            ceiling = min(host.p["response_bytes"], host.p["total_bytes"] - host.used - host.reserved)
            timeout = min(host.remaining(), self._expires - self._clock())
            if ceiling <= 0 or timeout <= 0:
                host.cancel_ordinary_browser_request(owner=self._owner, context_id=self._context, request_id=request_id)
                raise GatewayDenied()
            # A deadline exactly equal to remaining() can elapse between checks.
            # Use the current monotonic Host deadline via its own reservation path.
            # If it no longer fits, fail closed rather than create a fresh grant.
            remaining = timeout * 0.999
            token = host.handle(
                self._owner,
                "reserve",
                dict(
                    bank_id=host.p["bank_id"],
                    operation="read_source",
                    exact_url=url,
                    method=method,
                    request_bytes=0,
                    max_response_bytes=ceiling,
                    deadline_seconds=remaining,
                ),
                catalog_context=("site_ordinary_browser", host.p["bank_id"], self._context, request_id),
            )
            if type(token) is not str:
                host.cancel_ordinary_browser_request(owner=self._owner, context_id=self._context, request_id=request_id)
                raise GatewayDenied()
            grant = _HttpGrant(request_id, token, ceiling)
            self._http[request_id] = grant
            return grant

    def _http_grant(self, grant: object) -> _HttpGrant:
        if type(grant) is not _HttpGrant or self._http.get(grant.request_id) is not grant:
            raise GatewayDenied()
        return grant

    def record_http_decoded(self, grant: object, *, sequence: int, count: int) -> None:
        row = self._http_grant(grant)
        if (
            type(sequence) is not int
            or sequence != row.next_sequence
            or type(count) is not int
            or not 0 <= count <= row.ceiling - row.received
            or not self._host.handle(self._owner, "record", {"token": row.token, "count": count})
        ):
            self._host.failure = self._host.failure or "ordinary_browser_http_accounting_unresolved"
            raise GatewayDenied()
        row.received += count
        row.next_sequence += 1

    def settle_http(self, grant: object, *, response_bytes: int, outcome: str) -> None:
        """Settle actual byte accounting; does not confer content acceptance."""
        row = self._http_grant(grant)
        if (
            type(response_bytes) is not int
            or response_bytes != row.received
            or outcome not in {"response", "redirect", "transport_error"}
            or (
                outcome in {"response", "redirect"}
                and not self._host.ordinary_browser_bindings[self._owner]["peer_proven"]
            )
            or not self._host.handle(
                self._owner, "settle", {"token": row.token, "response_bytes": response_bytes, "outcome": outcome}
            )
        ):
            self._host.failure = self._host.failure or "ordinary_browser_http_settlement_unresolved"
            raise GatewayDenied()
        self._http.pop(row.request_id)

    def reserve_connect(self, admission: ConnectAdmission) -> object:
        if (
            type(admission) is not ConnectAdmission
            or admission.context_id != self._context
            or admission.authority_sha256 != self._digest
            or admission.host != self._origin
            or admission.pinned_public_ip != self._ip
            or not self._clock() < admission.expires_at <= self._expires
        ):
            raise GatewayDenied()
        token = self._host.reserve_ordinary_wire(
            owner=self._owner,
            context_id=self._context,
            request_id=admission.request_id,
            host=admission.host,
            public_ip=admission.pinned_public_ip,
            max_wire_bytes=admission.max_wire_bytes,
        )
        if type(token) is not str or not token or token in self._reservations:
            raise GatewayDenied()
        row = _WireReservation(token, admission)
        self._reservations[token] = row
        return row

    def _verified(self, reservation: object) -> _WireReservation:
        if type(reservation) is not _WireReservation or self._reservations.get(reservation.token) is not reservation:
            raise GatewayDenied()
        return reservation

    def record_connected(self, reservation: object, *, actual_ip: str) -> None:
        row = self._verified(reservation)
        if actual_ip != self._ip or not self._host.record_ordinary_wire_peer(
            owner=self._owner, context_id=self._context, token=row.token, public_ip=actual_ip
        ):
            raise GatewayDenied("ordinary_browser_host_peer_unverified")

    def settle_connect(
        self, reservation: object, *, sent_wire_bytes: int, received_wire_bytes: int, outcome: str
    ) -> None:
        row = self._verified(reservation)
        if not self._host.settle_ordinary_wire(
            owner=self._owner,
            context_id=self._context,
            token=row.token,
            sent=sent_wire_bytes,
            received=received_wire_bytes,
            outcome=outcome,
        ):
            raise GatewayDenied("ordinary_browser_host_settlement_unverified")
        self._reservations.pop(row.token)

    def close(self) -> None:
        if self._reservations or self._http or not self._host.close_ordinary_browser_binding(owner=self._owner):
            raise GatewayDenied("ordinary_browser_host_binding_unresolved")
