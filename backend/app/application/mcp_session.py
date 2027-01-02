"""R02 local MCP session v2. Backend-only composition, no remote grant inputs."""

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from backend.app.accounts.access import AccountAccess
from backend.app.accounts.public_read import Denied, PolicyReader, ReadScope, Route

if TYPE_CHECKING:
    from p16_durable_host import ContinuationBinding as _ContinuationBinding


@dataclass(frozen=True)
class PublishedBank:
    """Trusted deployment inputs from the published catalog, never from tool arguments."""

    profile: bytes
    profile_digest: str
    artifact: Mapping[str, str]
    code: Mapping[str, str]
    requests: int
    decoded_bytes: int
    seconds: int
    calls: int
    # One reviewed public read contract for a dedicated POST worker, if applicable.
    read_contract: bytes | None = None
    catalog: tuple[tuple[str, str], ...] = ()
    # Exact published seed for a multi-step public read (not a caller URL).
    seed: str | None = None
    # Preapproved bounded dynamic GET classes, empty preserves old binding.
    catalog_scopes: tuple[Mapping[str, Any], ...] = ()
    # Independent optional, preapproved selected GET classes.
    selected_scopes: tuple[Mapping[str, Any], ...] = ()
    # Existing exact per-hop Host rules, pinned with the published bank.
    redirects: tuple[Mapping[str, Any], ...] = ()
    # C02's independently approved retrieval grant. Not a source-profile cap.
    c02_limits: Mapping[str, int] | None = None
    c02_assessment_sha256: str | None = None
    # Independently reviewed private signer metadata; no key bytes.
    signing: bytes | None = None
    # Trusted P16 store configuration, never supplied by a tool.
    durable: bytes | None = None
    # Signed reusable publication policy; not itself an execution grant.
    request_policy: bytes | None = None
    publication_digest: str | None = None
    # Stable publication identity for existing authenticated durable checkpoint
    # linkage. Execution always compares the fresh request's binding below.
    publication_identity: str | None = None
    # Independently signed, request-only site discovery scope. Not a published BankProfile.
    discovery_scope: Mapping[str, Any] | None = None

    def continuation_binding(self) -> str:
        return self.publication_identity or self.binding()

    def binding(self) -> str:
        data = dict(
            version=2,
            profile=self.profile_digest,
            artifact=dict(self.artifact),
            code=dict(self.code),
            limits=[self.requests, self.decoded_bytes, self.seconds, self.calls],
            contract=sha256(self.read_contract or b"").hexdigest(),
            catalog=self.catalog,
            seed=self.seed,
        )
        if self.discovery_scope is not None:
            data["discovery_scope"] = dict(self.discovery_scope)
        if self.catalog_scopes:
            data["catalog_scopes"] = self.catalog_scopes
        if self.selected_scopes:
            data["selected_scopes"] = self.selected_scopes
        if self.redirects:
            data["redirects"] = self.redirects
        if self.c02_limits is not None:
            data["c02_limits"] = dict(self.c02_limits)
            data["c02_assessment_sha256"] = self.c02_assessment_sha256
        if self.signing is not None:
            data["signing"] = sha256(self.signing).hexdigest()
        if self.durable is not None:
            data["durable"] = sha256(self.durable).hexdigest()
        if self.request_policy is not None:
            data["request_policy"] = sha256(self.request_policy).hexdigest()
            data["publication_digest"] = self.publication_digest
        if self.publication_identity is not None:
            data["publication_identity"] = self.publication_identity
        return sha256(encoded(data)).hexdigest()


@dataclass(frozen=True)
class ReceiptV2:
    session: UUID
    bank: str
    profile_digest: str
    calls: int
    requests: int
    decoded_bytes: int
    audit_digest: str
    settled: bool
    completed: bool
    c02_assessment_sha256: str | None = None
    c02_budget: Mapping[str, int] | None = None
    publication_identity: str | None = None


def require(condition: object) -> None:
    if not condition:
        raise Denied("mcp_session_denied")


def encoded(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def _rar_worker_failure(result: object) -> str | None:
    """Preserve only fixed decoder classifications; never echo worker messages."""
    if not isinstance(result, dict):
        return None
    content = result.get("structuredContent")
    if not isinstance(content, dict) or content.get("status") != "blocked":
        return None
    error = content.get("error")
    if not isinstance(error, dict):
        return None
    allowed = ("rar_decoder_unavailable", "rar_decode_failed")
    code = error.get("code")
    if isinstance(code, str) and code in allowed:
        return code
    # Failed resource reconciliation preserves the original read error in the
    # existing worker diagnostic. Keep the failure, not its raw contents.
    if code == "request_budget_authority_error":
        raw = error.get("diagnostic_json")
        if not isinstance(raw, str):
            return None
        try:
            diagnostic = json.loads(raw)
        except (ValueError, RecursionError):
            return None
        if isinstance(diagnostic, dict):
            primary = diagnostic.get("primary_error_code")
            if isinstance(primary, str) and primary in allowed:
                return primary
    return None


class SessionV2:
    """One R01 retrieval on the same host as the installed PR31 launcher.

    The caller supplies the trusted unified_local_runtime module, not a path or
    shell command. Only proposals matching the backend's exact catalog enter MCP.
    """

    version = 2

    def __init__(
        self,
        scope: ReadScope,
        accepted: Mapping[Route, int],
        bank: PublishedBank,
        runtime: Any,
        private: Path,
        audit: Callable[[ReceiptV2], None],
    ) -> None:
        self.scope = scope
        self.prices = dict(accepted)
        self.bank = bank
        self.runtime = runtime
        self.private = private
        self.audit = audit
        self.owner: asyncio.Task[Any] | None = None
        self.current: Route | None = None
        self._catalog_arguments: dict[str, Any] | None = None
        self._selected_context: dict[str, Any] | None = None
        self.child: Any = None
        self.host: Any = None
        self.job: Any = None
        self.folder: Path | None = None
        self._temp: tempfile.TemporaryDirectory[str] | None = None
        self.identifier = uuid4()
        self.cancelled = threading.Event()
        self.calls = self.cost = self.sequence = 0
        self._generation_calls = 0
        self._total_requests = self._total_bytes = 0
        self._started_ns: int | None = None
        self.started = self.closed = False
        self.failed = False
        self._wire_limit = 0
        self._r1_state_pin: str | None = None
        self._r1_witnesses: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._r1_local_accepted = False
        self._ordinary_task: asyncio.Task[Any] | None = None
        self._ordinary_completed = False
        self.delivery_limit: int | None = None
        self.resume_token: str | None = None
        self.continuation_token: str | None = None

    @classmethod
    def from_backend(
        cls,
        access: AccountAccess,
        token: str,
        current: PolicyReader,
        accepted: Mapping[Route, int],
        bank: PublishedBank,
        runtime: Any,
        private: Path,
        audit: Callable[[ReceiptV2], None],
    ) -> "SessionV2":
        """Construct only from the authenticated backend request and published R01 inputs."""
        scope = ReadScope(access, token, current)
        return cls(scope, accepted, bank, runtime, private, audit)

    def cancel(self) -> None:
        """Fence new calls and reserves. Keep accounting alive for in-flight traffic."""
        self.cancelled.set()

    def _authority(self, route: Route, *, closing: bool = False) -> tuple[Any, int]:
        require(not self.cancelled.is_set() and not self.failed and (closing or not self.closed))
        require(self.owner is not None and not self.owner.cancelling() and not self.owner.done())
        policy, remaining = self.scope.authority(route)
        require(policy.mcp_binding == self.bank.binding())
        return policy, remaining

    def _check(self, route: Route) -> int:
        self._authority(route)
        policy, remaining = self.scope.check(route, starting=False)
        require(policy.mcp_binding == self.bank.binding())
        return remaining

    def _check_available(
        self, route: Route, *, dispatch_window: float | None = None, preferred_window: float | None = None
    ) -> bool:
        """Observe authority and whether the next selected call needs a fresh generation.

        Inventory and opening never renew or fence a still-valid request merely
        because a technical generation ended. For an explicitly selected GET
        dispatch, require room for its existing configured network timeout.
        """
        policy, hard = self._authority(route)
        try:
            _, remaining = self.scope.check(route, starting=False)
        except Denied as error:
            if str(error) != "session_expired":
                raise
            renew = True
        else:
            host_remaining = self.host.remaining() if self.host is not None else remaining / 1e9
            renew = host_remaining <= 0
            if dispatch_window is not None:
                renew |= min(host_remaining, remaining / 1e9, self._bank_remaining()) <= dispatch_window
            # A known sequential route may need several independent network
            # dispatches. Prefer a fresh authorized generation if its real lease
            # can accommodate the route; the preference is not a new admission cap.
            if not renew and preferred_window is not None:
                remaining_window = min(host_remaining, remaining / 1e9, self._bank_remaining())
                fresh_window = min(policy.ttl_ns / 1e9, hard / 1e9, self._bank_remaining())
                if self.scope.generation <= policy.renewals and preferred_window < fresh_window:
                    renew = remaining_window <= preferred_window
        if renew:
            if self.scope.generation > policy.renewals:
                raise Denied("session_expired")
            require(self.current is None and self._bank_remaining() > 0)
            if dispatch_window is not None and min(hard / 1e9, self._bank_remaining()) <= dispatch_window:
                raise Denied("request_budget_time_insufficient")
            if self.host is not None:
                require(not self.host.failure and not self.host.active and not self.host.reserved)
        return renew

    def _selected_dispatch_window(self, route: Route, args: dict[str, Any]) -> float | None:
        """Use the verified profile's existing dispatch timeout, not a new cap."""
        if not self._r1_standard_get(route):
            return None
        # These GET tools are entirely local; do not renew early on their behalf.
        if route.tool in (
            "categories",
            "search",
            "list_pages",
            "draft_bank_profile",
            "validate_bank_profile_draft",
        ) or (route.tool == "sitemap" and not args.get("refresh")):
            return None
        from shahab_mcp_core.profile import BankProfile, SiteProfile

        profile_type = SiteProfile if self.bank.discovery_scope is not None else BankProfile
        return float(profile_type.model_validate(self.runtime.parse(self.bank.profile)).runtime.timeout_seconds)

    def _preferred_route_dispatch_window(
        self, route: Route, args: dict[str, Any], minimum: float | None
    ) -> float | None:
        """Estimate directly configured sequential GETs from their approved source plan.

        This is a rotation preference, never a hard source-count or time limit.
        Dynamic discovery, local reads and exact single-destination tools retain
        the existing dispatch admission; each network reservation still checks
        the actual Host/C02 authority independently.
        """
        if minimum is None or route.tool not in ("contact", "branches", "news", "faq", "digital_systems", "documents"):
            return None
        if route.tool in ("faq", "digital_systems", "documents") and args.get("service_id"):
            return None
        from shahab_mcp_core.profile import BankProfile

        profile = BankProfile.model_validate(self.runtime.parse(self.bank.profile))
        count = len(profile.source_routes.get(route.tool, ()))
        return minimum * count if count > 1 else None

    def _authorize_selected(self, method: str, args: dict[str, Any]) -> dict[str, Any]:
        """Trusted in-process context, never a worker-supplied grant or policy."""
        from shahab_mcp_core.source import SourceClient

        route = self.current
        require(
            route is not None
            and route.tool == "read_page"
            and self.bank.read_contract is None
            and self._catalog_arguments is not None
            and args["bank_id"] == route.bank
            and args["operation"] == self.runtime.get.authority.SELECTED
        )
        route = cast(Route, route)  # established by the existing require above
        self._check(route)
        identifier = cast(dict[str, Any], self._catalog_arguments).get("reference_id")
        require(
            isinstance(identifier, str)
            and len(identifier) == 24
            and all(c in "0123456789abcdef" for c in identifier)
            and cast(dict[str, Any], self._catalog_arguments).get("page_id") is None
        )
        if method == "read":
            ref = args["reference"]
            require(
                isinstance(ref, dict)
                and ref["reference_id"] == identifier
                and ref["bank_id"] == route.bank
                and ref["session_id"] == args["session_id"]
            )
            key = self._r1_key(ref, "parent_source_url", "parent_source_sha256", "observed_at")
            evidence = self._r1_witnesses.get(key, {})
            matches = [
                r
                for r in evidence.get("_selected_refs", ())
                if r["reference_id"] == identifier
                and r["url"] == ref["url"]
                and r["occurrence_id"] == ref["occurrence_id"]
                and r["href_raw"] == ref["href_raw"]
            ]
            require(len(matches) == 1)
            accepted = matches[0]
            target = SourceClient.canonical_url(ref["url"])
            require(target == args["exact_url"] and key[0] == ref["parent_source_url"])
            context = dict(
                scope_id=accepted["scope_id"],
                bank=route.bank,
                tool=route.tool,
                reference_id=identifier,
                parent=key[0],
                generation=self.identifier.hex,
                producer=accepted["producer"],
                parent_sha256=key[1],
                observed_at=key[2],
                target=target,
                raw_url=ref["url"],
                occurrence_id=ref["occurrence_id"],
                href_raw=ref["href_raw"],
                session=args["session_id"],
            )
        else:
            require(method == "reserve" and args["method"] == "GET" and args["request_bytes"] == 0)
            context = cast(dict[str, Any], self._selected_context)
            require(
                context is not None
                and context["reference_id"] == identifier
                and context["generation"] == self.identifier.hex
                and context["target"] == args["exact_url"]
            )
            key = (context["parent"], context["parent_sha256"], context["observed_at"])
            evidence = self._r1_witnesses.get(key, {})
            matches = [
                r
                for r in evidence.get("_selected_refs", ())
                if r["reference_id"] == identifier
                and r["scope_id"] == context["scope_id"]
                and r["url"] == context["raw_url"]
                and r["occurrence_id"] == context["occurrence_id"]
                and r["href_raw"] == context["href_raw"]
            ]
            require(len(matches) == 1)
            accepted = matches[0]
        scopes = [
            r
            for r in self.host.p.get("selected_scopes", ())
            if r["scope_id"] == context["scope_id"]
            and r["bank"] == route.bank
            and r["tool"] == route.tool
            and r["producer"] == context["producer"]
            and r["parent"] == context["parent"]
            and self.runtime.get.authority.selected_scope_matches(r, context["target"])
        ]
        require(len(scopes) == 1)
        # Recheck both exact parent routes with their current permitted arguments.
        remaining = self._check(route)
        for tool, tool_args, domain, service, capability in (
            (route.tool, self._catalog_arguments, route.domain, route.service, route.capability),
            (
                accepted["producer"],
                accepted["producer_args"],
                accepted["producer_domain"],
                accepted["producer_service"],
                accepted["producer_capability"],
            ),
        ):
            parents = [
                r
                for r in self.prices
                if r.bank == route.bank
                and r.tool == tool
                and r.destination == context["parent"]
                and r.domain == domain
                and r.service == service
                and r.capability == capability
                and (not r.arguments or dict(r.arguments) == tool_args)
            ]
            require(len(parents) == 1)
            remaining = min(remaining, self._check(parents[0]))
        if method == "reserve":
            require(0 < args["deadline_seconds"] <= remaining / 1e9)
        self._selected_context = context
        return context

    def _authorize(self, args: dict[str, Any], owner: str | None = None) -> tuple[Any, ...] | dict[str, Any] | None:
        route = self.current
        if route is None:
            raise Denied("inactive")
        remaining = self._check(route)
        require(args["bank_id"] == route.bank)
        discovery_scope = getattr(self.bank, "discovery_scope", None)
        if discovery_scope is not None and self.bank.read_contract is None:
            require(discovery_scope.get("ordinary_browser") is None)
            cors = args.get("browser_cors")
            referral = args.get("public_referrer")
            require(referral is None or route.tool == "read_page")
            require(
                (
                    args["method"] == "GET"
                    or (route.tool == "render_page" and args["method"] == "OPTIONS" and cors is not None)
                )
                and args["request_bytes"] == 0
                and args["operation"] == self.runtime.get.authority.SEED
                and self._catalog_arguments is not None
                and 0 < args["deadline_seconds"] <= remaining / 1e9
            )
            selected = cast(dict[str, Any], self._catalog_arguments)
            url = args["exact_url"]
            if route.tool == "render_page":
                from shahab_mcp_core.browser_render import cors_dispatch_headers

                require(discovery_scope.get("browser_render") is not None)
                browser_id = selected.get("page_id")
                if browser_id is not None:
                    require(isinstance(browser_id, str) and len(browser_id) == 24)
                    path = self._r1_path(self.host.loaded.profile.runtime.state_dir, "public-catalog.json")
                    raw = path.read_bytes()
                    require(sha256(raw).hexdigest() == self._r1_state_pin)
                    catalog = json.loads(raw)
                    row = catalog["pages"].get(browser_id)
                    require(
                        catalog["bank_id"] == route.bank
                        and isinstance(row, dict)
                        and row["bank_id"] == route.bank
                        and row["page_id"] == browser_id
                        and self._r1_key(row, "source_url", "source_sha256", "observed_at") in self._r1_witnesses
                    )
                # Resource target itself is separately validated against the
                # signed exact browser policy by Host, including first-page identity.
                context = ("site_browser", route.bank, route.tool, browser_id, self.identifier.hex, self.calls)
                if cors is not None:
                    require(isinstance(cors, dict))
                    public_source = (
                        self.host.browser_public_client_source(owner, context, cors)
                        if "public_client_source" in cors
                        else None
                    )
                    require(
                        cors_dispatch_headers(
                            discovery_scope["browser_render"],
                            url,
                            args["method"],
                            cors,
                            discovery_scope["root"],
                            set(self.host.p["domains"]),
                            public_source,
                        )
                        is not None
                    )
                return context
            require("browser_cors" not in args)
            pending = self.host.pending.get(owner)
            if (
                pending
                and len(pending) == 7
                and isinstance(pending[6], dict)
                and pending[6].get("kind") == "catalog_redirect"
                and pending[6].get("discovery_hops", 0) > 0
            ):
                require(
                    pending[:4] == (args["operation"], url, "GET", 0)
                    and pending[6]["source_token"] is None
                    and pending[6]["context"][0:3] == ("site_discovery", route.bank, route.tool)
                    and pending[6]["context"][4] == self.identifier.hex
                    and pending[6]["context"][3] == selected.get("page_id")
                )
                return pending[6]["context"]
            if route.tool == "search_public":
                from shahab_mcp_core.profile import _draft_json
                from shahab_mcp_core.public_search_contract import PublicSearchContract, project_public_search_url

                search_page_id = selected.get("page_id")
                search_id = selected.get("search_id")
                require(isinstance(search_page_id, str) and len(search_page_id) == 24 and isinstance(search_id, str))
                signed = discovery_scope.get("public_search_contracts", {})
                require(signed == self.host.loaded.profile.public_search_contracts and search_id in signed)
                contract = PublicSearchContract.from_dict(signed[search_id])
                path = self._r1_path(self.host.loaded.profile.runtime.state_dir, "public-catalog.json")
                raw = path.read_bytes()
                require(sha256(raw).hexdigest() == self._r1_state_pin)
                catalog = json.loads(raw)
                row = catalog["pages"].get(search_page_id)
                require(
                    catalog["bank_id"] == route.bank
                    and isinstance(row, dict)
                    and row.get("page_id") == search_page_id
                    and row.get("bank_id") == route.bank
                    and row.get("evidence_status") == "fetched"
                    and row.get("content_source_url") == contract.source_url
                    and self._r1_key(row, "content_source_url", "content_source_sha256", "content_observed_at")
                    in self._r1_witnesses
                )
                digest = row["content_source_sha256"]
                body, _ = self._r1_raw(digest)
                arguments_json = selected.get("arguments_json")
                if not isinstance(arguments_json, str):
                    raise Denied("mcp_session_denied")
                arguments = _draft_json(arguments_json)
                require(
                    project_public_search_url(
                        body.read_bytes(), contract.source_url, contract, arguments, observed_source_sha256=digest
                    )
                    == url
                )
                return (
                    "site_search",
                    route.bank,
                    route.tool,
                    search_page_id,
                    self.identifier.hex,
                    search_id,
                    arguments_json,
                )
            if route.tool == "open_site":
                require(not selected and url == discovery_scope["root"])
                identifier: str | None = None
            else:
                require(route.tool == "read_page")
                identifier = cast(str, selected.get("page_id"))
                require(isinstance(identifier, str) and len(identifier) == 24)
                path = self._r1_path(self.host.loaded.profile.runtime.state_dir, "public-catalog.json")
                raw = path.read_bytes()
                require(sha256(raw).hexdigest() == self._r1_state_pin)
                catalog = json.loads(raw)
                row = catalog["pages"].get(identifier)
                require(
                    catalog["bank_id"] == route.bank
                    and isinstance(row, dict)
                    and row["bank_id"] == route.bank
                    and row["page_id"] == identifier
                    and row["url"] == url
                    and self._r1_key(row, "source_url", "source_sha256", "observed_at") in self._r1_witnesses
                )
            if route.tool == "read_page" and discovery_scope.get("public_referrer_pairs"):
                from shahab_mcp_core.public_referral import derive_public_referrer

                pairs = discovery_scope["public_referrer_pairs"]
                require(pairs == self.host.loaded.profile.public_referrer_pairs)
                body, meta = self._r1_raw(row["source_sha256"])
                matches = [
                    o
                    for o in meta.get("observations", [])
                    if o.get("bank_id") == route.bank
                    and o.get("url") == row["source_url"]
                    and o.get("observed_at") == row["observed_at"]
                    and o.get("sha256") == row["source_sha256"]
                    and o.get("freshness") == "live"
                    and o.get("tls_verification") == "verified"
                ]
                expected = derive_public_referrer(
                    body.read_bytes(),
                    row["source_url"],
                    url,
                    matches[0].get("response_referrer_policy") if len(matches) == 1 else None,
                    pairs,
                    set(self.host.loaded.profile.official_domains),
                )
                require(referral == expected)
            else:
                require(referral is None)
            return ("site_discovery", route.bank, route.tool, identifier, self.identifier.hex)
        if self.bank.selected_scopes and args["operation"] == self.runtime.get.authority.SELECTED:
            return self._authorize_selected("reserve", args)
        if self.bank.read_contract is None:
            require(args["method"] == "GET")
            # Scope branch only for a destination not already covered by exact
            # rules. The policy is unchanged after issue and the chosen tool's
            # arguments are copied on the owning Backend task, not from IPC.
            if self.bank.catalog_scopes:
                p = self.host.p
                url = args["exact_url"]
                exact = url in p["seeds"] or any(r["url"] == url for r in p.get("catalog_reads", []))
                if not exact:
                    require(
                        args["operation"] == self.runtime.get.authority.SEED
                        and args["request_bytes"] == 0
                        and self._catalog_arguments is not None
                    )
                    candidates = [
                        s
                        for s in p.get("catalog_scopes", [])
                        if s["tool"] == route.tool
                        and s["bank"] == route.bank
                        and self.runtime.get.authority.catalog_scope_matches(s, url)
                    ]
                    # Several reviewed URL classes may overlap across different
                    # parent pages. Resolve only by the prior accepted registry
                    # observation, never by order, URL prefix priority or a
                    # caller-supplied parent. The Host still independently
                    # verifies the actual fresh parent bytes and settled request.
                    if len(candidates) > 1:
                        registry_path = self._r1_path(self.host.loaded.profile.runtime.state_dir, "public-catalog.json")
                        raw = registry_path.read_bytes()
                        require(sha256(raw).hexdigest() == self._r1_state_pin)
                        catalog = json.loads(raw)
                        require(catalog["bank_id"] == route.bank)
                        verified = []
                        for candidate in candidates:
                            identifier = cast(dict[str, Any], self._catalog_arguments).get(candidate["id_arg"])
                            if not isinstance(identifier, str):
                                continue
                            row = catalog[candidate["bucket"]].get(identifier)
                            if (
                                isinstance(row, dict)
                                and row.get("bank_id") == route.bank
                                and row.get("source_url") == candidate["parent"]
                                and row.get(candidate["id_arg"]) == identifier
                                and isinstance(row.get("url"), str)
                                and self.runtime.get.authority.SourceClient.canonical_url(row["url"]) == url
                                and self._r1_key(row, "source_url", "source_sha256", "observed_at")
                                in self._r1_witnesses
                            ):
                                verified.append(candidate)
                        candidates = verified
                    require(len(candidates) == 1)
                    s = candidates[0]
                    identifier = cast(dict[str, Any], self._catalog_arguments).get(s["id_arg"])
                    require(
                        isinstance(identifier, str)
                        and len(identifier) == 24
                        and all(c in "0123456789abcdef" for c in identifier)
                    )
                    parents = [
                        r
                        for r in self.prices
                        if r.bank == route.bank
                        and r.tool == route.tool
                        and r.destination == s["parent"]
                        and r.domain == route.domain
                        and r.service == route.service
                        and r.capability == route.capability
                        and (not r.arguments or dict(r.arguments) == self._catalog_arguments)
                    ]
                    require(len(parents) == 1)
                    remaining = self._check(parents[0])
                    require(0 < args["deadline_seconds"] <= remaining / 1e9)
                    return (
                        s["scope_id"],
                        route.bank,
                        route.tool,
                        cast(str, identifier),
                        s["parent"],
                        self.identifier.hex,
                    )
            try:
                origin = urlsplit(route.destination)
                target = urlsplit(args["exact_url"])
                same_origin = (
                    origin.scheme == target.scheme == "https"
                    and origin.hostname is not None
                    and target.hostname == origin.hostname
                    and origin.port in (None, 443)
                    and target.port in (None, 443)
                    and target.username is None
                    and target.password is None
                    and not target.fragment
                )
            except (TypeError, ValueError):
                same_origin = False
            require(same_origin)
            matches = [
                candidate
                for candidate in self.prices
                if candidate.tool == route.tool
                and candidate.bank == route.bank
                and candidate.service == route.service
                and candidate.capability == route.capability
                and candidate.domain == route.domain
                and candidate.destination == route.destination
                and (not candidate.arguments or dict(candidate.arguments) == dict(route.arguments))
            ]
            require(len(matches) == 1)
            remaining = self._check(matches[0])
        else:
            rule = self.runtime.parse(self.bank.read_contract)
            require(rule["steps"][-1]["url"] == route.destination and args["operation"] == route.tool)
            exact = any((s["method"], s["url"]) == (args["method"], args["exact_url"]) for s in rule["steps"])
            if not exact:
                # The existing Host derives the exact next page from its trusted flow
                # (ordinary or durable). C02 checks the same URL, never a caller-selected origin.
                from shahab_mcp_core.read_paging import get_page_enabled, get_page_url

                state = self.host.flows.get(owner)
                if state and get_page_enabled(rule) and state["index"] >= len(rule["steps"]) - 1:
                    page = state["get_page_start"] + state["index"] - len(rule["steps"]) + 1
                    exact = args["method"] == "GET" and args["exact_url"] == get_page_url(rule, page)
            require(exact)
        require(0 < args["deadline_seconds"] <= remaining / 1e9)
        return None

    def _authorize_ordinary_browser(
        self, host: Any, owner: str, args: dict[str, Any], context: object
    ) -> tuple[str, str, str, str]:
        """Recheck the active C02 question before each in-process browser dispatch.

        Only ExistingHostConnectAuthority supplies the context; no agent or
        worker IPC argument can supply it. The Core Host consumes the pending
        event exactly once under its own lock after this independent check.
        """
        from shahab_mcp_core.ordinary_browser_policy import ordinary_browser_allows_request

        route = self.current
        if route is None:
            raise Denied("inactive")
        remaining = self._check(route)
        discovery = self.bank.discovery_scope or {}
        ordinary = discovery.get("ordinary_browser")
        if not isinstance(ordinary, dict):
            raise Denied("ordinary_browser_scope_denied")
        require(
            self.bank.read_contract is None
            and self.host is host
            and host.p.get("discovery_scope", {}).get("ordinary_browser") == ordinary
            and host.loaded.profile.ordinary_browser == ordinary
            and route.tool == "open_site"
            and route.destination == ordinary["initial_url"]
            and self._catalog_arguments == {}
            and type(context) is tuple
            and len(context) == 4
            and all(isinstance(item, str) and item for item in context)
            and context[:2] == ("site_ordinary_browser", route.bank)
            and args["bank_id"] == route.bank
            and args["operation"] == self.runtime.get.authority.SEED
            and args["method"] in {"GET", "OPTIONS"}
            and args["request_bytes"] == 0
            and 0 < args["deadline_seconds"] <= remaining / 1e9
            and 0 < args["max_response_bytes"] <= host.p["response_bytes"]
            and set(args)
            == {
                "bank_id",
                "operation",
                "exact_url",
                "method",
                "request_bytes",
                "max_response_bytes",
                "deadline_seconds",
            }
        )
        ctx = cast(tuple[str, str, str, str], context)
        state = host.ordinary_browser_bindings.get(owner)
        require(state is not None and not state["closed"] and state["context"] == ctx[2])
        pending = state["pending"].get(ctx[3])
        require(
            isinstance(pending, tuple)
            and len(pending) == 3
            and pending[:2] == (args["exact_url"], args["method"])
            and ordinary_browser_allows_request(ordinary, *pending)
            and (pending[2] != "Document" or pending[0] == ordinary["initial_url"])
        )
        return ctx

    def _bind(self, base: type[Any]) -> type[Any]:
        # Called inside Host.serve's lock. Re-enter the backend event loop so
        # identity/policy readers are never called on the worker mailbox thread.
        loop = asyncio.get_running_loop()

        async def verify(
            method: str, args: dict[str, Any], owner: str, host: Any, ordinary_context: object
        ) -> tuple[str | None, ...] | dict[str, Any] | None:
            if ordinary_context is not None:
                require(method == "reserve")
                return self._authorize_ordinary_browser(host, owner, args, ordinary_context)
            if method == "read":
                return self._authorize_selected(method, args)
            return self._authorize(args, owner)

        def handle(host: Any, owner: str, method: str, args: dict[str, Any], *, catalog_context: object = None) -> Any:
            if catalog_context is not None and (
                method != "reserve"
                or not isinstance(catalog_context, tuple)
                or len(catalog_context) != 4
                or catalog_context[0] != "site_ordinary_browser"
            ):
                return False
            context = None
            selected = bool(
                self.bank.selected_scopes
                and args.get("operation") == self.runtime.get.authority.SELECTED
                and method in ("read", "reserve")
            )
            if method == "reserve" or selected:
                future = asyncio.run_coroutine_threadsafe(verify(method, args, owner, host, catalog_context), loop)
                try:
                    context = future.result(timeout=max(0.0, host.remaining()))
                except Exception:
                    future.cancel()
                    self.cancel()
                    return False
                if self.cancelled.is_set() or host.remaining() <= 0:
                    self.cancel()
                    return False
            # Only the trusted Backend sends a context, in-process. The IPC
            # arguments never carry it. Existing exact/settlement paths unchanged.
            if selected:
                return base.handle(host, owner, method, args, selected_context=context)
            if context is not None:
                return base.handle(host, owner, method, args, catalog_context=context)
            return base.handle(host, owner, method, args)

        async def check_wire(host: Any, owner: str, context_id: str, request_id: str | None) -> bool:
            route = self.current
            if route is None:
                return False
            self._check(route)
            ordinary = (self.bank.discovery_scope or {}).get("ordinary_browser")
            state = host.ordinary_browser_bindings.get(owner)
            return bool(
                self.host is host
                and isinstance(ordinary, dict)
                and route.tool == "open_site"
                and route.destination == ordinary["initial_url"]
                and self._catalog_arguments == {}
                and host.p.get("discovery_scope", {}).get("ordinary_browser") == ordinary
                and state
                and not state["closed"]
                and state["context"] == context_id
                and (request_id is None or request_id in state["active"])
            )

        def wire_allowed(host: Any, owner: str, context_id: str, request_id: str | None = None) -> bool:
            future = asyncio.run_coroutine_threadsafe(check_wire(host, owner, context_id, request_id), loop)
            try:
                allowed = future.result(timeout=max(0.0, host.remaining()))
            except Exception:
                future.cancel()
                self.cancel()
                return False
            return bool(allowed and not self.cancelled.is_set() and host.remaining() > 0)

        def reserve_wire(host: Any, /, **kwargs: Any) -> Any:
            # Opening a new TLS leg is another independently authoritative
            # event, even when its HTTP reservation was previously accepted.
            if not wire_allowed(host, kwargs["owner"], kwargs["context_id"], kwargs["request_id"]):
                return None
            return base.reserve_ordinary_wire(host, **kwargs)

        def record_peer(host: Any, /, **kwargs: Any) -> bool:
            # Fence revoked authority before relaying TLS bytes from a new leg.
            if not wire_allowed(host, kwargs["owner"], kwargs["context_id"]):
                return False
            return bool(base.record_ordinary_wire_peer(host, **kwargs))

        return type(
            "C02BoundHostV2",
            (base,),
            {
                "handle": handle,
                "reserve_ordinary_wire": reserve_wire,
                "record_ordinary_wire_peer": record_peer,
            },
        )

    @staticmethod
    def _response_ceiling(profile_limit: int, ceiling: int) -> int:
        require(type(profile_limit) is int and min(profile_limit, ceiling) >= 1024)
        return min(profile_limit, ceiling)

    def _issue(self, folder: Path) -> tuple[Any, dict[Path, str]]:
        runtime, bank = self.runtime, self.bank
        get = runtime.get
        authority = get.authority
        pinned_code = runtime.code_pins()
        require(all(bank.code.get(name) == digest for name, digest in pinned_code.items()))
        require(all(Path(name).name == name for name in bank.code))
        require(sha256(bank.profile).hexdigest() == bank.profile_digest)
        get.runner.verify(**bank.artifact)
        profile = runtime.parse(bank.profile)
        require(isinstance(profile, dict) and self.prices)
        require(all(type(n) is int and n >= 0 for n in self.prices.values()))
        routes = list(self.prices)
        first = routes[0]
        policy, remaining = self.scope.check(first, starting=True)
        for route in routes:
            require(
                route.bank == first.bank == profile["site_id" if bank.discovery_scope is not None else "bank_id"]
                and route.tool
                in (
                    (
                        self.tool_specs()
                        if bank.discovery_scope.get("bank_profile_candidate")
                        or bank.discovery_scope.get("public_search_contracts")
                        or bank.discovery_scope.get("public_ocr") is not None
                        else (get.BROWSER_DISCOVERY if bank.discovery_scope.get("browser_render") else get.DISCOVERY)
                    )
                    if bank.discovery_scope is not None and bank.read_contract is None
                    else get.STANDARD
                )
            )
            require(len(route.arguments) == len(dict(route.arguments)))
            remaining = self._check(route)
        for limit in (bank.requests, bank.decoded_bytes, bank.seconds, bank.calls):
            require(type(limit) is int and limit > 0)
        # Owner-approved P04: C02 is the authority for the retrieval budget.
        # Do not impose the historical local test's hard-coded global ceilings
        # or special Tourism identity. _check has already bound the exact
        # PublishedBank to the authenticated policy; the signed scope, expiry,
        # cumulative technical limits and receipt accounting remain enforced.
        seconds = min(bank.seconds, remaining // 1_000_000_000, int(self._bank_remaining()))
        requests, ceiling = self._generation_limits(policy)
        require(min(seconds, requests, ceiling) > 0)
        session_id = self.scope.session
        if session_id is None:
            raise Denied("session_expired")
        self.identifier = session_id
        self._generation_calls = 0
        self._r1_state_pin = None
        self._r1_witnesses.clear()
        self._selected_context = None
        self._r1_local_accepted = False
        self._wire_limit = max(65536, ceiling)
        expires = (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()
        cfg = profile["runtime"]
        # A reviewed C02 grant supplies the response budget. Legacy stored
        # profiles retain their historical behavior only without this grant.
        response_budget = (
            bank.c02_limits["per_response_bytes"] if bank.c02_limits is not None else cfg["max_response_bytes"]
        )
        cfg["max_response_bytes"] = self._response_ceiling(response_budget, ceiling)
        approved_hops = []
        if bank.redirects:
            require(bank.read_contract is None and cfg.get("max_redirects", 0) > 0)
            for hop in bank.redirects:
                require(
                    isinstance(hop, Mapping)
                    and set(hop) == {"from", "to", "status"}
                    and authority.catalog_redirect_pair({"catalog_scopes": bank.catalog_scopes}, hop)
                )
                approved_hops.append(dict(hop))
        cfg.update(
            cache_ttl_seconds=0,
            max_redirects=(
                bank.c02_limits["max_redirects"]
                if bank.discovery_scope is not None and bank.c02_limits is not None
                else cfg.get("max_redirects", 0)
                if approved_hops
                else 0
            ),
            state_dir="state",
            evidence_dir="evidence",
        )
        require(not cfg.get("replay_directory"))
        domains = profile["official_domains"]
        require(domains and all(not d.endswith((".test", ".invalid", ".localhost", ".example")) for d in domains))
        destinations = {r.destination for r in routes}
        parents = dict(bank.catalog)
        require(len(parents) == len(bank.catalog) and parents.keys() <= destinations)
        seeds = sorted(destinations - parents.keys())
        require(all(parent in seeds for parent in parents.values()))
        reads = []
        version = 1
        if bank.read_contract is not None:
            rule = runtime.parse(bank.read_contract)
            # Dedicated read action: the exact C02 route and reviewed Core
            # contract determine operation and allowed resources, not the
            # historical branches-only/single-page test restrictions.
            require(len(routes) == 1 and rule["operation"] == first.tool)
            require(rule["effect"] == "public_read_only" and rule["evidence"] != "synthetic-search-reviewed")
            require(get.runner.selection(rule, self.delivery_limit) == dict(first.arguments))
            if not bank.seed:
                raise Denied("missing_seed")
            require(not parents)
            seeds = [bank.seed]
            steps = rule["steps"]
            # Existing Core validates the complete ordered, read-only flow,
            # method, paging, resource policy and contract. C02 still binds
            # the final destination and the Host independently checks each step.
            require(
                steps
                and steps[-1]["url"] == first.destination
                and all(step["method"] in {"GET", "HEAD", "OPTIONS", "POST"} for step in steps)
            )
            require(authority.expiry(rule["expires"]) >= datetime.fromisoformat(expires).timestamp())
            reads = [dict(rule, expires=expires)]
            version = 4 if "resources" in rule else 3
        else:
            require(not profile.get("read_contracts"))
        ref = f"c02-v2-{self.identifier.hex}"
        common = dict(
            run_id=self.identifier.hex,
            mission_id=ref,
            approval_ref=ref,
            module="public_get_session" if not reads else "public_read_contract",
            bank_sha256=authority.digest(get.runner.HERE if reads else get.HERE),
            mode="live",
            status="APPROVED",
        )
        plan = dict(
            **common,
            core_wheel={"sha256": bank.artifact["wheel"]},
            deadline_seconds=seconds,
            authorization_ref=ref,
            read_only_ref=reads[0]["evidence"] if reads else None,
        )
        if version == 4:
            plan["optional_lock_sha256"] = bank.code["requirements-post-optional-v2.lock"]
            if get.runner.legacy_lock(rule):
                plan["legacy_lock_sha256"] = bank.code["requirements-post-legacy.lock"]
        for name, value in (("bank.json", profile), ("plan.json", plan)):
            with (folder / name).open("xb") as stream:
                stream.write(encoded(value))
        doc = dict(
            **common,
            bank_id=first.bank,
            version=version,
            profile_sha256=authority.digest(folder / "bank.json"),
            plan_sha256=authority.digest(folder / "plan.json"),
            launcher_sha256=authority.digest(Path(authority.__file__)),
            core_sha256=bank.artifact["wheel"],
            units="dispatch/decoded_bytes/seconds",
            domains=domains,
            requests=requests,
            total_bytes=ceiling,
            response_bytes=cfg["max_response_bytes"],
            seconds=seconds,
            expires=expires,
            seeds=seeds,
            reads=reads,
            redirects=[],
            cache=[],
            replay=[],
        )
        if bank.discovery_scope is not None:
            require(not (bank.catalog or bank.catalog_scopes or bank.selected_scopes or bank.redirects))
            require(
                (bank.read_contract is None and bank.discovery_scope["mode"] == "observed_public_get")
                or (
                    bank.read_contract is not None
                    and bank.discovery_scope["mode"] == "reviewed_public_post"
                    and bank.seed == bank.discovery_scope["seed"]
                )
            )
            doc["discovery_scope"] = dict(bank.discovery_scope)
        if bank.catalog_scopes:
            require(bank.read_contract is None)
            reviewed = []
            for s in bank.catalog_scopes:
                require(isinstance(s, Mapping) and set(s) == authority.CATALOG_SCOPE_FIELDS - {"expires", "max_bytes"})
                require(s["bank"] == first.bank and s["tool"] in get.STANDARD)
                schema = runtime.SPECS[s["tool"]].json_schema()
                require(s["id_arg"] in schema["required"] and schema["properties"][s["id_arg"]]["type"] == "string")
                # Do not publish a scope whose parent/tool is not in this
                # authenticated request's accepted route set.
                matching = [r for r in routes if r.tool == s["tool"] and r.destination == s["parent"]]
                if not matching:
                    continue
                require(s["parent"] in seeds)
                reviewed.append(dict(s, expires=expires, max_bytes=cfg["max_response_bytes"]))
            if reviewed:
                doc["catalog_scopes"] = reviewed
        if bank.selected_scopes:
            require(bank.read_contract is None)
            reviewed = []
            for s in bank.selected_scopes:
                require(isinstance(s, Mapping) and set(s) == authority.SELECTED_SCOPE_FIELDS - {"expires", "max_bytes"})
                require(s["bank"] == first.bank and s["tool"] == "read_page" and s["producer"] == "digital_systems")
                if not all(
                    any(r.tool == tool and r.destination == s["parent"] for r in routes)
                    for tool in (s["tool"], s["producer"])
                ):
                    continue
                require(s["parent"] in seeds)
                reviewed.append(dict(s, expires=expires, max_bytes=min(cfg["max_response_bytes"], 20_000_000)))
            if reviewed:
                doc["selected_scopes"] = reviewed
        if approved_hops:
            # Only the scopes present in this C02-authorized request may
            # contribute an exact redirect. Never promote a short URL to seed.
            doc["redirects"] = [hop for hop in approved_hops if authority.catalog_redirect_pair(doc, hop)]
        if parents:
            doc["catalog_reads"] = [
                dict(
                    operation=authority.SEED,
                    method="GET",
                    url=url,
                    parent=parent,
                    parent_evidence="same_session",
                    ref=ref,
                    expires=expires,
                    max_bytes=cfg["max_response_bytes"],
                )
                for url, parent in parents.items()
            ]
        with (folder / "policy.json").open("xb") as stream:
            stream.write(encoded(doc))
        if reads:
            if bank.signing is not None:
                with (folder / "signing.json").open("xb") as stream:
                    stream.write(bank.signing)
            loaded, _, _ = get.runner.inputs(folder, doc, bank.artifact["wheel"])
        else:
            loaded = (get.load_site_profile if bank.discovery_scope is not None else get.load_profile)(
                folder / "bank.json"
            )
            authority.validate(doc, plan, loaded.profile, folder / "plan.json", folder / "bank.json")
            with (folder / "get-session.json").open("xb") as stream:
                stream.write(encoded(dict(tools=sorted({r.tool for r in routes}), max_calls=bank.calls)))
        for relative in (loaded.profile.runtime.state_dir, loaded.profile.runtime.evidence_dir):
            target = loaded.resolve_project_path(relative)
            require(target.parent == folder and not target.exists())
        pinned_code = runtime.code_pins()
        require(all(bank.code.get(name) == digest for name, digest in pinned_code.items()))
        require(all(Path(name).name == name for name in bank.code))
        pinned = {p: authority.digest(p) for p in folder.iterdir()}
        pinned.update({get.HERE.parent / name: value for name, value in bank.code.items()})
        candidate = get.runner.candidate
        pinned.update({candidate.WHEEL: bank.artifact["wheel"], candidate.MANIFEST: bank.artifact["manifest"]})
        pinned[candidate.LOCK] = bank.artifact["lock"]
        store = None
        durable_binding: _ContinuationBinding | None = None
        if bank.durable is not None:
            require(bool(reads))
            from p16_durable_host import ContinuationBinding

            config = runtime.parse(bank.durable)
            require(set(config) == {"dev_manifest", "dev_manifest_sha256", "mission", "key_file", "components"})
            require(config["components"] == {name: bank.code[name] for name in get.runner.DURABLE_COMPONENTS})
            require(
                all(authority.digest(get.HERE.parent / name) == digest for name, digest in config["components"].items())
            )
            store = get.runner.durable_store(config)
            actor = policy.actor.hex
            binding_data: dict[str, Any] = dict(actor=actor, continuation=uuid4().hex, session=self.identifier.hex)
            if self.resume_token is not None:
                # Existing checkpoint encryption authenticates opaque continuation metadata.
                # Its contents do not grant any authority and are revalidated by DurableHost.
                from cryptography.fernet import InvalidToken

                try:
                    previous = runtime.parse(store.cipher.decrypt(self.resume_token.encode("ascii")))
                    require(set(previous) == {"actor", "bank", "continuation", "session", "run", "delivered"})
                    require(previous["actor"] == actor and previous["bank"] == bank.continuation_binding())
                    require(type(previous["delivered"]) is int and previous["delivered"] >= 0)
                    require(all(UUID(hex=previous[k]).hex == previous[k] for k in ("continuation", "session", "run")))
                    binding_data.update(
                        continuation=previous["continuation"],
                        previous_session=previous["session"],
                        previous_run=previous["run"],
                        delivered_through=previous["delivered"],
                    )
                except (InvalidToken, ValueError, UnicodeError, KeyError, TypeError) as error:
                    raise Denied("invalid_continuation") from error
            config.update(binding=binding_data, delivery_limit=self.delivery_limit)
            with (folder / "durable.json").open("xb") as stream:
                stream.write(encoded(config))
            require(get.runner.durable_spec(folder, reads[0]) == config)
            pinned[folder / "durable.json"] = authority.digest(folder / "durable.json")
            pinned[Path(config["dev_manifest"]).resolve(strict=True)] = config["dev_manifest_sha256"]
            durable_binding = ContinuationBinding(**binding_data)
        if reads and bank.signing is not None:
            binding = get.runner.signing_binding(folder, reads[0])
            require(binding is not None and pinned[folder / "signing.json"] == sha256(bank.signing).hexdigest())
            pinned[binding["key_file"]] = binding["key_sha256"]
        require(all(authority.digest(k) == v for k, v in pinned.items()))
        self._check(first)
        get.runner.mark_dispatch(folder, pinned[folder / "policy.json"])
        pinned[folder / "dispatch.started"] = authority.digest(folder / "dispatch.started")
        # A reviewed resource-bearing read must use the existing P08 native
        # runtime. Never let a generic containment Job stand in for resource
        # admission, metering or reconciliation. All native helpers are pinned
        # by the independently trusted publication before importing them.
        controller = None
        if reads and any("resource_policy_v1" in r for r in reads):
            native_names = ("resource_runtime.py", "resource_gate.py", "resource_verify.py", "resource_reconcile.py")
            require(
                all(
                    name in bank.code and pinned.get(get.HERE.parent / name) == bank.code[name] for name in native_names
                )
            )
            import resource_runtime

            require(Path(resource_runtime.__file__).resolve() == (get.HERE.parent / "resource_runtime.py").resolve())
            deadline = time.monotonic() + min(seconds, authority.expiry(doc["expires"]) - time.time())
            controller = resource_runtime.RuntimeController.from_rules(
                doc, sys.executable, deadline, cgroup_parent=os.environ.get("SHAHAB_R2_CGROUP_ROOT")
            )
            require(controller is not None)
        try:
            if durable_binding is None:
                host = self._bind(authority.Host)(
                    doc, folder / "audit.jsonl", seconds, loaded=loaded, resource_runtime=controller
                )
            else:
                from p16_durable_host import DurableHost

                host = self._bind(DurableHost)(
                    doc,
                    folder / "audit.jsonl",
                    seconds,
                    loaded=loaded,
                    resource_runtime=controller,
                    checkpoint_store=store,
                    binding=durable_binding,
                )
        except BaseException:
            if controller is not None:
                controller.close()
            raise
        host.pins = pinned
        return host, pinned

    async def _rpc(self, method: str, params: dict[str, Any], *, notify: bool = False) -> dict[str, Any]:
        self.sequence += 1
        request: dict[str, Any] = dict(jsonrpc="2.0", method=method, params=params)
        if not notify:
            request["id"] = self.sequence
        self.child.stdin.write(encoded(request) + b"\n")
        await self.child.stdin.drain()
        if notify:
            return {}
        raw = await self.child.stdout.readline()
        require(raw.endswith(b"\n"))
        reply = self.runtime.parse(raw)
        require(reply.get("jsonrpc") == "2.0" and "error" not in reply)
        require(type(reply.get("id")) is int and reply["id"] == self.sequence)
        result = reply.get("result")
        if not isinstance(result, dict):
            raise Denied("protocol")
        return result

    def _ordinary_browser_mode(self) -> bool:
        return bool((self.bank.discovery_scope or {}).get("ordinary_browser") is not None)

    def _ordinary_runner(self):
        from .ordinary_browser_orchestration import TrustedInitialBrowserOrchestrator

        runner = getattr(self.runtime, "ordinary_browser_orchestrator", None)
        if type(runner) is not TrustedInitialBrowserOrchestrator:
            raise Denied("ordinary_browser_provider_unavailable")
        return runner

    async def _call_ordinary_initial(self, route: Route, args: dict[str, Any]) -> dict[str, Any]:
        # First document capability only; never use the ordinary GET worker
        # as a silent fallback and never imply multi-step search is available.
        require(route.tool == "open_site" and args == {} and self._ordinary_task is None)
        if self.folder is None:
            raise Denied("ordinary_browser_provider_unavailable")
        from .ordinary_browser_orchestration import InitialBrowserResult

        runner = self._ordinary_runner()
        self._ordinary_task = asyncio.create_task(
            asyncio.to_thread(
                runner.run,
                host=self.host,
                private=self.folder,
                core_version=self.bank.artifact["version"],
                cancelled=self.cancelled,
            )
        )
        returned = await asyncio.shield(self._ordinary_task)
        require(type(returned) is InitialBrowserResult and returned.guard_verified)
        if returned.outcome in {"interactive_blocked", "intermediary_budget_exhausted"}:
            # A verified root observation is not legal content, and never a
            # successful delivery. The Host ledger must already be settled.
            require(
                returned.projection is None
                and self.host.requests > 0
                and not self.host.failure
                and not self.host.active
                and not self.host.reserved
            )
            self._check(route)
            raise Denied("ordinary_browser_" + returned.outcome)
        require(returned.outcome == "response")
        projection = returned.projection
        require(
            isinstance(projection, dict)
            and self.host.requests > 0
            and not self.host.failure
            and not self.host.active
            and not self.host.reserved
            and projection.get("freshness") == "live"
            and projection.get("tls_verification") == "verified"
            and projection.get("source_url_sha256") == sha256(route.destination.encode("utf8")).hexdigest()
        )
        self._check(route)
        self._ordinary_completed = True
        assert isinstance(projection, dict)
        return {
            "status": "ok",
            "freshness": "live",
            "data": projection["data"],
            "browser_receipt": {key: value for key, value in projection.items() if key != "data"},
            "ordinary_browser_initial_document_only": True,
        }

    async def _start(self, folder: Path, discovery_checkpoint: dict[str, Any] | None = None) -> None:
        self.host, pins = self._issue(folder)
        if self._ordinary_browser_mode():
            require(discovery_checkpoint is None and self.bank.read_contract is None)
            self._ordinary_runner()
            self._ordinary_task = None
            self._ordinary_completed = False
            self.prefix = self.host.loaded.profile.site_id + "_"
            require(set(self.tool_specs()) == {"open_site"} and not self.host.requests and not self.host.failure)
            return
        if discovery_checkpoint is not None:
            self._restore_discovery_checkpoint(discovery_checkpoint)
        launcher = self.runtime.launcher
        mailbox = self.host.channel()
        native = self.host.resource_runtime
        inputs = json.dumps({str(k): v for k, v in pins.items()})
        scripts = str(launcher.HERE.parent)
        if native is not None:
            # Reuse the runner's existing admission gate and CPython Windows
            # venv identity mechanism, without creating a nested generic Job.
            from resource_runtime import native_python_launch

            runner_path = self.runtime.get.runner.HERE
            script_args = [
                "-I",
                "-B",
                str(runner_path.parent / "resource_gate.py"),
                str(mailbox),
                str(runner_path),
                "--worker",
                scripts,
                str(mailbox),
                str(folder / "bank.json"),
                inputs,
                "approved",
                "",
            ]
            command, env, identity = native_python_launch(sys.executable, script_args, launcher.worker_environment())
            if identity is not None:
                native.prepare_owned_launch(mailbox, identity)
            self.job = None
            options: dict[str, Any] = {}
            if sys.platform == "win32":
                options["creationflags"] = subprocess.CREATE_NO_WINDOW
            self.child = await asyncio.create_subprocess_exec(
                *command,
                cwd=folder,
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=self._wire_limit,
                **options,
            )
            if identity is not None:
                native.record_owned_launch(mailbox, self.child.pid)
        else:
            gate = mailbox / "launcher-ready"
            self.job = launcher.containment_job()
            executable, env = launcher.worker_program()
            if self.bank.read_contract is None:
                code = self.runtime.get.WORKER_ENTRY
                args = [scripts, str(folder), str(mailbox), inputs]
            else:
                code = launcher.RUNNER_ENTRY
                args = [scripts, str(mailbox), str(folder / "bank.json"), inputs, "approved", ""]
            self.child = await asyncio.create_subprocess_exec(
                executable,
                "-I",
                "-B",
                "-c",
                launcher.WORKER_BOOTSTRAP + code,
                str(os.getpid()),
                str(gate),
                str(Path(sys.prefix).resolve()),
                str(self.host.end),
                *args,
                cwd=folder,
                env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=self._wire_limit,
            )
            child = self.child

            class Identity:
                pid = child.pid

                def poll(self) -> int | None:
                    return child.returncode

            await asyncio.to_thread(launcher.release_worker, self.job, Identity(), gate, self.host.end)
        hello = await self._rpc(
            "initialize",
            dict(protocolVersion="2025-11-25", capabilities={}, clientInfo=dict(name="shahab-r02", version="2")),
        )
        require(hello.get("protocolVersion") == "2025-11-25" and "tools" in hello["capabilities"])
        await self._rpc("notifications/initialized", {}, notify=True)
        inventory = await self._rpc("tools/list", {})
        self.prefix = (
            self.host.loaded.profile.site_id
            if self.bank.discovery_scope is not None
            else self.host.loaded.profile.tool_prefix
        ) + "_"
        names = [row["name"] for row in inventory["tools"]]
        require(len(names) == len(set(names)) and set(names) == {self.prefix + n for n in self.tool_specs()})
        require(not self.host.requests and not self.host.failure)

    def remaining(self) -> float:
        ttl = min(self._check(route) for route in self.prices) / 1e9
        return min(ttl, float(self.host.remaining()))

    def _generation_limits(self, policy: Any) -> tuple[int, int]:
        """Keep policy and published bank budgets cumulative across worker generations."""
        return (
            min(self.bank.requests - self._total_requests, policy.requests - self._total_requests),
            min(self.bank.decoded_bytes - self._total_bytes, policy.byte_limit - self._total_bytes),
        )

    def _bank_remaining(self) -> float:
        if self._started_ns is None:
            return float(self.bank.seconds)
        until = self._started_ns + self.bank.seconds * 1_000_000_000
        return max(0.0, (until - self.scope.clock()) / 1_000_000_000)

    def operation_remaining(self) -> float:
        """Bound the complete agent decision across policy-permitted generations."""
        policy, remaining = self.scope.check(next(iter(self.prices)), starting=False)
        hard_end = min(policy.consent_until, policy.authority_until)
        hard_remaining = (hard_end - self.scope.clock()) / 1_000_000_000
        current = min(remaining / 1_000_000_000, float(self.host.remaining()))
        additional = max(0, policy.renewals - max(0, self.scope.generation - 1))
        generation_window = min(self.bank.seconds, policy.ttl_ns / 1_000_000_000)
        return min(hard_remaining, self._bank_remaining(), current + additional * generation_window)

    async def _renew(
        self, route: Route, *, dispatch_window: float | None = None, preferred_window: float | None = None
    ) -> None:
        """Rotate a settled technical worker before the next chosen call."""
        require(self.current is None and not self.cancelled.is_set() and not self.failed and not self.closed)
        if not self._check_available(route, dispatch_window=dispatch_window, preferred_window=preferred_window):
            # The soft preference may cease to fit as request time elapses.
            # Do not reject an otherwise valid selected call on that basis.
            require(preferred_window is not None)
            return
        discovery_checkpoint = self._capture_discovery_checkpoint()
        previous_temp = self._temp
        await self._settle(renewing=True)
        if discovery_checkpoint is not None:
            require(not self.failed)
        # A Host's real deadline can precede the scope clock by rounding. Once
        # settled, retire that generation explicitly; the original request's
        # absolute authority and cumulative ledgers remain unchanged.
        self._authority(route)
        self.scope.retire_generation()
        if previous_temp is not None and discovery_checkpoint is None:
            previous_temp.cleanup()
        self.child = self.host = self.job = None
        self.folder = None
        self._temp = tempfile.TemporaryDirectory(dir=self.private, prefix="r02-")
        self.folder = Path(self._temp.name)
        try:
            bank_remaining = self._bank_remaining()
            require(bank_remaining > 0)
            async with asyncio.timeout(bank_remaining):
                if discovery_checkpoint is None:
                    await self._start(self.folder)
                else:
                    await self._start(self.folder, discovery_checkpoint)
            self._check(route)
        except BaseException:
            self.failed = True
            raise
        finally:
            if discovery_checkpoint is not None and previous_temp is not None:
                previous_temp.cleanup()

    async def __aenter__(self) -> "SessionV2":
        require(not self.started and not self.closed and not self.cancelled.is_set())
        self.scope.claim()
        self.started = True
        self.owner = asyncio.current_task()
        try:
            require(self.private.is_absolute() and self.private.resolve(strict=True) == self.private)
            self._started_ns = self.scope.clock()
            self._temp = tempfile.TemporaryDirectory(dir=self.private, prefix="r02-")
            self.folder = Path(self._temp.name)
            async with asyncio.timeout(self.bank.seconds):
                await self._start(self.folder)
            self._check(next(iter(self.prices)))
            return self
        except BaseException:
            self.failed = True
            await self._finish()
            raise

    # A GET generation is issued with a fresh private state/evidence directory
    # and pinned worker. These are transient witness checks, not a second registry.
    def tool_specs(self):
        if self.bank.discovery_scope is not None:
            if self._ordinary_browser_mode():
                self._ordinary_runner()
                return {"open_site": self.runtime.DISCOVERY_SPECS["open_site"]}
            if self.bank.read_contract is not None:
                operation = self.runtime.parse(self.bank.read_contract)["operation"]
                return {operation: self.runtime.SPECS[operation]}
            if (
                self.bank.discovery_scope.get("bank_profile_candidate") is True
                or self.bank.discovery_scope.get("public_search_contracts")
                or self.bank.discovery_scope.get("public_ocr") is not None
            ):
                from shahab_mcp_core.profile import SiteProfile

                return self.runtime.discovery_specs(SiteProfile.model_validate(self.runtime.parse(self.bank.profile)))
            if self.bank.discovery_scope.get("browser_render") is not None:
                return self.runtime.BROWSER_DISCOVERY_SPECS
            return self.runtime.DISCOVERY_SPECS
        return self.runtime.SPECS

    def _r1_standard_get(self, route: Route) -> bool:
        if self.bank.discovery_scope is not None and (
            self.bank.discovery_scope.get("bank_profile_candidate") is True
            or self.bank.discovery_scope.get("public_search_contracts")
            or self.bank.discovery_scope.get("public_ocr") is not None
        ):
            return self.bank.read_contract is None and route.tool in self.tool_specs()
        standard = getattr(
            getattr(self.runtime, "get", None),
            ("BROWSER_DISCOVERY" if self.bank.discovery_scope.get("browser_render") else "DISCOVERY")
            if self.bank.discovery_scope is not None
            else "STANDARD",
            (),
        )
        return self.bank.read_contract is None and route.tool in standard

    def _r1_path(self, relative: str, name: str) -> Path:
        require(self.folder is not None and self.host.loaded is not None)
        root = self.host.loaded.resolve_project_path(relative)
        require(root.resolve() == root and root.is_relative_to(self.folder) and root != self.folder)
        path = root / name
        require(path.resolve() == path and not path.is_symlink())
        return path

    def _r1_registry_pin(self) -> str | None:
        path = self._r1_path(self.host.loaded.profile.runtime.state_dir, "public-catalog.json")
        return sha256(path.read_bytes()).hexdigest() if path.exists() else None

    def _r1_raw(self, digest: str) -> tuple[Path, dict[str, Any]]:
        require(isinstance(digest, str) and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest))
        root = self._r1_path(self.host.loaded.profile.runtime.evidence_dir, "raw")
        body, meta = root / (digest + ".body"), root / (digest + ".json")
        require(
            root.resolve() == root
            and body.resolve() == body
            and meta.resolve() == meta
            and body.is_file()
            and meta.is_file()
        )
        require(sha256(body.read_bytes()).hexdigest() == digest)
        return body, self.runtime.parse(meta.read_bytes())

    def _capture_discovery_checkpoint(self) -> dict[str, Any] | None:
        """Capture only already accepted public observation provenance from this logical session.

        A generation is still independently settled. The next worker receives no
        old request grant, budget, cookie jar, cache, or unfinished operation.
        """
        if self.bank.discovery_scope is None or self.bank.read_contract is not None or self._r1_state_pin is None:
            return None
        from shahab_mcp_core.registry import PublicRegistry
        from shahab_mcp_core.source import SourceClient

        require(not self.failed and self.current is None and not self.host.active and not self.host.reserved)
        require(self._r1_registry_pin() == self._r1_state_pin)
        registry = PublicRegistry(self.host.loaded)
        self._r1_check_registry(registry, self._r1_witnesses)
        state = self._r1_path(self.host.loaded.profile.runtime.state_dir, "public-catalog.json")
        raw: dict[str, dict[str, Any]] = {}
        # The existing acceptance path has bound these observations to actual
        # settled responses; reconstruct the exact earlier reservation window.
        events = [json.loads(line) for line in self.host.audit.read_text(encoding="utf-8").splitlines()]
        reserves = {e["index"]: e for e in events if e["event"] == "reserved"}
        settled = {e["index"]: e for e in events if e["event"] == "settled" and e["outcome"] == "response"}
        historical = dict(self.host.discovery_history)
        for key, obs in self._r1_witnesses.items():
            parent, digest, stamp_text = key
            if digest not in raw:
                body, _ = self._r1_raw(digest)
                meta = body.with_suffix(".json")
                raw[digest] = {"body": body, "meta": meta, "meta_sha": sha256(meta.read_bytes()).hexdigest()}
            if parent != SourceClient.canonical_url(obs["url"]) or key in historical:
                continue
            stamp = datetime.fromisoformat(stamp_text)
            require(stamp.tzinfo is not None)
            candidates = [
                i
                for i, end in settled.items()
                if i in reserves
                and reserves[i]["destination"] == sha256(parent.encode()).hexdigest()
                and reserves[i]["timestamp"] <= stamp.timestamp() <= end["timestamp"]
                and end["count"] == obs["response_bytes"]
            ]
            require(len(candidates) == 1)
            i = candidates[0]
            historical[key] = dict(
                index=i,
                count=obs["response_bytes"],
                started=reserves[i]["timestamp"],
                ended=settled[i]["timestamp"],
                source_run=self.identifier.hex,
            )
        require(
            all(
                self._r1_key(row, "source_url", "source_sha256", "observed_at") in historical
                for row in registry.values("pages")
            )
        )
        rendered = {}
        for digest in getattr(self.host, "browser_projections", set()):
            path = self._r1_path(self.host.loaded.profile.runtime.evidence_dir, "rendered/" + digest + ".json")
            require(sha256(path.read_bytes()).hexdigest() == digest)
            rendered[digest] = path
        return dict(
            site=self.host.p["bank_id"],
            state=state,
            rendered=rendered,
            pin=self._r1_state_pin,
            raw=raw,
            witnesses=dict(self._r1_witnesses),
            history=historical,
            source_run=self.identifier.hex,
        )

    def _restore_discovery_checkpoint(self, checkpoint: dict[str, Any]) -> None:
        """Move verified knowledge, never authority, into the sole new worker generation."""
        from shahab_mcp_core.registry import PublicRegistry

        require(self.bank.discovery_scope is not None and checkpoint["site"] == self.host.p["bank_id"])
        require(not self.host.requests and not self.host.active and not self.host.reserved)
        cfg = self.host.loaded.profile.runtime
        state = self._r1_path(cfg.state_dir, "public-catalog.json")
        raw_root = self._r1_path(cfg.evidence_dir, "raw")
        require(not state.exists() and not raw_root.exists())
        state.parent.mkdir(parents=True, exist_ok=True)
        raw_root.mkdir(parents=True, exist_ok=True)
        restored_state = checkpoint["state"].read_bytes()
        require(sha256(restored_state).hexdigest() == checkpoint["pin"])
        for digest, paths in checkpoint["raw"].items():
            require(all(p.resolve() == p and not p.is_symlink() for p in (paths["body"], paths["meta"])))
            body, meta = paths["body"].read_bytes(), paths["meta"].read_bytes()
            require(sha256(body).hexdigest() == digest and sha256(meta).hexdigest() == paths["meta_sha"])
            with (raw_root / (digest + ".body")).open("xb") as stream:
                stream.write(body)
            with (raw_root / (digest + ".json")).open("xb") as stream:
                stream.write(meta)
        with state.open("xb") as stream:
            stream.write(restored_state)
        self._r1_state_pin = checkpoint["pin"]
        self._r1_witnesses = checkpoint["witnesses"]
        self.host.discovery_history = checkpoint["history"]
        rendered = checkpoint.get("rendered", {})
        if rendered:
            rendered_root = self._r1_path(cfg.evidence_dir, "rendered")
            rendered_root.mkdir(parents=True, exist_ok=True)
            for digest, path in rendered.items():
                require(path.resolve() == path and not path.is_symlink())
                data = path.read_bytes()
                require(sha256(data).hexdigest() == digest)
                with (rendered_root / (digest + ".json")).open("xb") as stream:
                    stream.write(data)
        self.host.browser_projections = set(rendered)
        self._r1_check_registry(PublicRegistry(self.host.loaded), self._r1_witnesses)
        self.host.log(
            "discovery_observations_restored",
            previous_run=checkpoint["source_run"],
            observations=len(self._r1_witnesses),
            network_dispatches=0,
        )

    def _r1_sources(self, before: int) -> dict[tuple[str, str, str], dict[str, Any]]:
        """Bind actual GET observations to this generation's Host reservations.
        V1 receipts bind accounting, not a cryptographic signature of content.
        No new authority is granted here; the pinned worker and raw witness
        remain the existing trust boundary.
        """
        from shahab_mcp_core.source import SourceClient

        if self.host.requests == before:
            return {}
        events = [json.loads(line) for line in self.host.audit.read_text(encoding="utf-8").splitlines()]
        reserves = {e["index"]: e for e in events if e["event"] == "reserved" and e["index"] > before}
        settled = {e["index"]: e for e in events if e["event"] == "settled" and e["index"] > before}
        require(set(reserves) == set(settled) == set(range(before + 1, self.host.requests + 1)))
        responses = {i for i, e in settled.items() if e["outcome"] == "response"}
        followed = {e["index"]: e for e in events if e["event"] == "catalog_redirect_followed" and e["index"] > before}
        authorized = {
            e["index"]: e for e in events if e["event"] == "catalog_redirect_authorized" and e["index"] > before
        }
        matched_hops: set[int] = set()
        if not responses:
            return {}
        root = self._r1_path(self.host.loaded.profile.runtime.evidence_dir, "raw")
        sources: dict[tuple[str, str, str], dict[str, Any]] = {}
        matched: set[int] = set()
        for path in root.glob("*.json"):
            require(path.resolve() == path and not path.is_symlink())
            doc = self.runtime.parse(path.read_bytes())
            for obs in doc.get("observations", []):
                if not isinstance(obs, dict):
                    continue
                try:
                    observed = datetime.fromisoformat(obs["observed_at"])
                    stamp = observed.timestamp()
                    url = SourceClient.canonical_url(obs["requested_url"])
                    final = SourceClient.canonical_url(obs["url"])
                except (KeyError, TypeError, ValueError):
                    continue
                candidates = [
                    i
                    for i in responses
                    if reserves[i]["timestamp"] <= stamp <= settled[i]["timestamp"]
                    and reserves[i]["destination"] == sha256(final.encode()).hexdigest()
                    and reserves[i]["method"] == obs.get("method")
                ]
                if not candidates:
                    continue
                require(observed.tzinfo is not None and obs["bank_id"] == self.host.p["bank_id"])
                require(
                    obs["freshness"] == "live"
                    and obs["cache_origin"] == "network"
                    and obs["tls_verification"] == "verified"
                    and obs["method"] in ("GET", "OPTIONS")
                    and 200 <= obs["status_code"] < 300
                )
                i = candidates[0]
                if obs["method"] == "OPTIONS":
                    require(self.bank.discovery_scope is not None and "browser_cors_sha256" in reserves[i])
                    require(not obs["redirect_chain"] and obs["network_attempts"] == 1)
                if "browser_cors_sha256" in reserves[i]:
                    require(reserves[i]["browser_cors_sha256"] == obs["request_sha256"])
                chain = obs["redirect_chain"]
                if chain:
                    require(isinstance(chain, list) and chain[0]["from_url"] == url and chain[-1]["to_url"] == final)
                    index = i
                    counted = settled[i]["count"]
                    for hop in reversed(chain):
                        require(
                            index in followed
                            and index not in matched_hops
                            and hop["method"] == "GET"
                            and hop["decision"] == "authorized"
                        )
                        evidence = followed[index]
                        prev = evidence["source_index"]
                        require(
                            prev in authorized
                            and prev in settled
                            and prev < index
                            and settled[prev]["outcome"] == "redirect"
                            and reserves[prev]["worker"] == reserves[index]["worker"] == evidence["worker"]
                            and authorized[prev]["worker"] == evidence["worker"]
                        )
                        a = SourceClient.canonical_url(hop["from_url"])
                        b = SourceClient.canonical_url(hop["to_url"])
                        h1, h2 = sha256(a.encode()).hexdigest(), sha256(b.encode()).hexdigest()
                        require(
                            evidence["source"] == authorized[prev]["source"] == reserves[prev]["destination"] == h1
                            and evidence["destination"]
                            == authorized[prev]["destination"]
                            == reserves[index]["destination"]
                            == h2
                            and evidence["http_status"] == authorized[prev]["http_status"] == hop["status_code"]
                            and (
                                self.bank.discovery_scope is not None
                                or any(
                                    x == {"from": a, "to": b, "status": hop["status_code"]}
                                    for x in self.host.p["redirects"]
                                )
                            )
                        )
                        matched_hops.add(index)
                        counted += settled[prev]["count"]
                        index = prev
                    require(
                        reserves[index]["destination"] == sha256(url.encode()).hexdigest()
                        and obs["network_attempts"] == len(chain) + 1
                        and obs["total_response_body_bytes"] == counted
                    )
                else:
                    require(final == url and i not in followed)
                if "public_referrer_sha256" in reserves[i]:
                    require(
                        obs["request_sha256"] == reserves[i]["public_referrer_sha256"] and not obs.get("redirect_chain")
                    )
                require(obs["response_bytes"] == settled[i]["count"] and i not in matched)
                body, _ = self._r1_raw(obs["sha256"])
                require(body.stat().st_size == obs["response_bytes"])
                matched.add(i)
                sources[(url, obs["sha256"], obs["observed_at"])] = obs
        require(matched == responses and matched_hops == set(followed))
        return sources

    @staticmethod
    def _r1_key(row: Mapping[str, Any], url: str, digest: str, observed: str) -> tuple[str, str, str]:
        from shahab_mcp_core.source import SourceClient

        return SourceClient.canonical_url(row[url]), row[digest], row[observed]

    def _r1_check_registry(self, registry: Any, witnesses: Mapping) -> None:
        """Use the existing registry identity checks plus generation-bound provenance."""
        from shahab_mcp_core.source import SourceClient

        profile = registry.profile.profile
        if self.bank.discovery_scope is not None:
            require(all(not registry.values(bucket) for bucket in registry.BUCKETS if bucket != "pages"))
            require(not registry.relations(include_non_current=True))
            for row in registry.values("pages"):
                require(
                    row["bank_id"] == profile.site_id
                    and self._r1_key(row, "source_url", "source_sha256", "observed_at") in witnesses
                    and witnesses[self._r1_key(row, "source_url", "source_sha256", "observed_at")].get("method")
                    == "GET"
                )
                self._r1_raw(row["source_sha256"])
                if row.get("evidence_status") == "rendered_link":
                    digest = row.get("rendered_projection_sha256")
                    require(digest in self.host.browser_projections)
                    path = self._r1_path(self.host.loaded.profile.runtime.evidence_dir, "rendered/" + digest + ".json")
                    raw = path.read_bytes()
                    require(sha256(raw).hexdigest() == digest)
                    projection = json.loads(raw)
                    require(
                        row["source_sha256"] in projection["source_sha256"]
                        and any(link.get("url") == row["url"] for link in projection["links"])
                    )
                if row.get("content_source_sha256"):
                    require(
                        self._r1_key(row, "content_source_url", "content_source_sha256", "content_observed_at")
                        in witnesses
                        and witnesses[
                            self._r1_key(row, "content_source_url", "content_source_sha256", "content_observed_at")
                        ].get("method")
                        == "GET"
                    )
                    self._r1_raw(row["content_source_sha256"])
            return
        configured = {k: {SourceClient.canonical_url(u) for u in vals} for k, vals in profile.category_routes.items()}
        for k, vals in profile.source_routes.items():
            configured.setdefault(k, set()).update(SourceClient.canonical_url(u) for u in vals)
        feeds = {SourceClient.canonical_url(u) for u in profile.source_routes.get("rss", [])}

        def observed(row, prefix="source_"):
            key = self._r1_key(
                row, prefix + "url", prefix + "sha256", "observed_at" if prefix == "source_" else "content_observed_at"
            )
            require(key in witnesses)
            if key[1] not in verified_bodies:
                self._r1_raw(key[1])
                verified_bodies.add(key[1])

        verified_bodies: set[str] = set()
        for bucket in registry.BUCKETS:
            for row in registry.values(bucket):
                require(row.get("bank_id") == profile.bank_id)
                if bucket == "feeds":
                    require(
                        row.get("configured") is True
                        and SourceClient.canonical_url(row["url"]) in feeds
                        and row["feed_url"] == row["url"]
                        and row["title"] == row["url"]
                    )
                elif bucket == "categories":
                    allowed = configured.get(row.get("category_key"), set())
                    require(SourceClient.canonical_url(row["url"]) in allowed)
                    for ref in row.get("source_urls", []):
                        require(SourceClient.canonical_url(ref["url"]) in allowed)
                        if ref.get("source_sha256"):
                            observed(ref)
                        else:
                            require(ref.get("evidence_status") == "configured_not_fetched")
                    if row.get("source_sha256"):
                        observed(row)
                    else:
                        require(row.get("evidence_status") == "configured_not_fetched")
                else:
                    observed(row)
                if row.get("content_source_sha256"):
                    observed(row, "content_source_")
        for relation in registry.relations(include_non_current=True):
            require(relation.get("bank_id") == profile.bank_id)
            for witness in relation["witnesses"]:
                observed(witness)

    def _r1_local_expected(self, registry: Any, tool: str, args: dict[str, Any], content: dict) -> None:
        """Reuse only existing non-network tool code to validate local results.
        The validation view never persists records or grants a destination.
        """
        from shahab_mcp_core.adapter import GenericBankAdapter
        from shahab_mcp_core.banking import category_identifier
        from shahab_mcp_core.parsers import entity_id
        from shahab_mcp_core.registry import PublicRegistry
        from shahab_mcp_core.source import SourceClient

        class ReadView:
            selection: set[bytes] | None = None
            buckets: tuple[str, ...] = ()

            def get(self, *a, **kw):
                return registry.get(*a, **kw)

            def values(self, bucket):
                rows = registry.values(bucket)
                if self.selection is not None and bucket in self.buckets:
                    rows = [row for row in rows if encoded(row) in self.selection]
                return rows

            def relations(self, *a, **kw):
                return registry.relations(*a, **kw)

            def put(self, bucket, kind, url, row, id_field, *, identity_key=None):
                # The worker already registered configured rows. Verify them
                # against the same profile-derived arguments, without writing.
                require(bucket in ("categories", "feeds"))
                ident = (
                    category_identifier(registry.bank_id, identity_key)
                    if identity_key
                    else entity_id(registry.bank_id, kind, url)
                )
                existing = registry.get(bucket, ident)
                require(
                    existing
                    and existing[id_field] == ident
                    and (
                        existing["url"] == url
                        or (bucket == "categories" and any(x["url"] == url for x in existing.get("source_urls", [])))
                    )
                )
                for key, value in row.items():
                    if key in ("source_urls", "source_url", "source_sha256", "observed_at", "evidence_status"):
                        continue
                    require(existing.get(key) == value)
                return existing

        from shahab_mcp_core.profile import LoadedSiteProfile

        view = ReadView()
        if isinstance(registry.profile, LoadedSiteProfile):
            from shahab_mcp_core.authorization import ReadAuthorizationProvider
            from shahab_mcp_core.discovery import SiteDiscoveryAdapter

            require(
                tool in ("list_pages", "search", "draft_bank_profile", "validate_bank_profile_draft")
                or (tool == "read_page" and not registry.get("pages", args.get("page_id")))
            )
            discovery_adapter = SiteDiscoveryAdapter(
                registry.profile,
                client=cast(SourceClient, object()),
                registry=cast(PublicRegistry, view),
                authorization_provider=cast(ReadAuthorizationProvider, object()),
            )
            expected = discovery_adapter.call(tool, args).model_dump(mode="json")
            for key in ("status", "data", "freshness", "sources", "coverage", "warnings", "error"):
                require(content.get(key) == expected[key])
            return
        # These deliberately read-only test-of-evidence adapters use a non-networking
        # sentinel and a registry view implementing the used methods only.
        adapter = GenericBankAdapter(
            registry.profile, client=cast(SourceClient, object()), registry=cast(PublicRegistry, view)
        )
        # Only branches that, by contract and arguments, do not fetch.
        category = tool in ("sitemap", "categories", "list_pages", "search")
        discovery = tool == "rss" and not args.get("feed_id")
        relation = tool == "documents" and bool(args.get("service_id"))
        missing = (
            (tool == "service_details" and not registry.get("services", args.get("service_id")))
            or (tool == "read_document" and not registry.get("documents", args.get("document_id")))
            or (
                tool == "read_page"
                and args.get("page_id")
                and not args.get("reference_id")
                and not registry.get("pages", args["page_id"])
            )
            or (tool == "rss" and args.get("feed_id") and not registry.get("feeds", args["feed_id"]))
            or (
                tool == "digital_systems"
                and args.get("service_id")
                and not registry.get("services", args["service_id"])
            )
        )
        unsupported = tool == "faq" and bool(args.get("service_id"))
        unconfigured = tool in (
            "services",
            "documents",
            "digital_systems",
            "contact",
            "branches",
            "news",
            "rss",
            "faq",
        ) and not registry.profile.profile.source_routes.get(tool)
        require(category or discovery or relation or missing or unsupported or unconfigured)
        expected = adapter.call(tool, args).model_dump(mode="json")
        # Registry JSON is written with sorted keys; the worker's in-memory
        # insertion order can differ. These local inventories do not promise
        # a semantic order. Compare exact records, not dictionary order.
        if tool in ("sitemap", "categories", "list_pages", "documents"):
            left, right = content.get("data"), expected["data"]
            if isinstance(left, dict) and isinstance(right, dict) and "items" in left and "items" in right:
                require(isinstance(left["items"], list) and isinstance(right["items"], list))
                require(
                    {k: v for k, v in left.items() if k != "items"} == {k: v for k, v in right.items() if k != "items"}
                )
                actual_items = sorted(map(encoded, left["items"]))
                if actual_items != sorted(map(encoded, right["items"])):
                    # The on-disk registry is key-sorted, so an unordered limited
                    # window need not contain the worker's same ordered subset.
                    # Check its exact records using the existing filter on a
                    # read-only selected view, plus the full result's count,
                    # status and cursor. Do not invent a new ordering contract.
                    buckets = {
                        "categories": ("categories", "pages"),
                        "list_pages": ("pages",),
                        "documents": ("documents",),
                    }
                    require(
                        tool in buckets
                        and len(actual_items) == len(right["items"])
                        and len(actual_items) == len(set(actual_items))
                    )
                    view.selection, view.buckets = set(actual_items), buckets[tool]
                    selected_args = dict(args)
                    if tool == "list_pages":
                        selected_args["page_token"] = None
                    selected = adapter.call(tool, selected_args).model_dump(mode="json")
                    require(actual_items == sorted(map(encoded, selected["data"]["items"])))
                require(
                    all(
                        content.get(k) == expected[k]
                        for k in ("status", "freshness", "sources", "coverage", "warnings", "error")
                    )
                )
                return
        for key in ("status", "data", "freshness", "sources", "coverage", "warnings", "error"):
            require(content.get(key) == expected[key])

    def _r1_timeout_failures(self, route: Route, content: dict, before: int) -> list[dict]:
        """Accept only distinct, settled zero-byte timeouts as failure metadata.

        They are not observations and cannot establish registry/source provenance.
        Authorization or accounting failures remain fatal.
        """
        from shahab_mcp_core.source import TRANSPORT_ERROR_KINDS, SourceClient

        failures = [row for row in content["sources"] if row.get("status") == "error"]
        if not failures:
            return []
        require(route.tool == "services" and content["status"] in ("partial", "blocked", "error"))
        require("one_or_more_configured_sources_failed" in content["warnings"])
        allowed = {"deadline_exceeded", "timeout"}
        configured = {
            SourceClient.canonical_url(url) for url in self.host.loaded.profile.source_routes.get("services", [])
        }
        events = [json.loads(line) for line in self.host.audit.read_text(encoding="utf-8").splitlines()]
        reserves = {e["index"]: e for e in events if e["event"] == "reserved" and e["index"] > before}
        settles = {e["index"]: e for e in events if e["event"] == "settled" and e["index"] > before}
        require(set(reserves) == set(settles) == set(range(before + 1, self.host.requests + 1)))
        matched: set[int] = set()
        seen: set[str] = set()
        keys = {
            "requested_url",
            "url",
            "status",
            "error_code",
            "status_code",
            "freshness",
            "observed_at",
            "sha256",
            "network_attempts",
            "response_body_bytes",
        }
        for row in failures:
            require(set(row) in (keys, keys | {"transport_kind"}))
            require(
                row["error_code"] in allowed
                and row["status_code"] is None
                and row["freshness"] == "offline"
                and row["observed_at"] is None
                and row["sha256"] is None
                and type(row["network_attempts"]) is int
                and row["network_attempts"] == 1
                and type(row["response_body_bytes"]) is int
                and row["response_body_bytes"] == 0
                and ("transport_kind" not in row or row["transport_kind"] in TRANSPORT_ERROR_KINDS)
            )
            url = SourceClient.canonical_url(row["requested_url"])
            require(url == SourceClient.canonical_url(row["url"]) and url in configured and url not in seen)
            digest = sha256(url.encode()).hexdigest()
            indices = [
                i
                for i, reserve in reserves.items()
                if reserve["method"] == "GET"
                and reserve["operation"] == "read_source"
                and reserve["destination"] == digest
                and settles[i]["outcome"] == "transport_error"
                and settles[i]["count"] == 0
            ]
            require(len(indices) == 1 and indices[0] not in matched)
            matched.add(indices[0])
            seen.add(url)
        require(matched == {i for i, e in settles.items() if e["outcome"] == "transport_error"})
        return failures

    def _verify_browser_projection(self, args: dict[str, Any], content: dict, before: int) -> None:
        from shahab_mcp_core.browser_render import cors_rule, policy_allows
        from shahab_mcp_core.source import SourceClient

        scope = self.bank.discovery_scope
        require(scope is not None and scope.get("browser_render") is not None)
        scope = cast(Mapping[str, Any], scope)
        data = content["data"]
        coverage = content["coverage"]
        require(isinstance(data, dict) and coverage.get("method") == "controlled_browser_render")
        from shahab_mcp_core.public_interstitial import INTERSTITIAL_WARNING, is_public_access_interstitial

        for source in content["sources"]:
            if source.get("content_type", "").split(";", 1)[0].strip().lower() in (
                "text/html",
                "application/xhtml+xml",
            ):
                body, meta = self._r1_raw(source["sha256"])
                if is_public_access_interstitial(body.read_bytes(), meta.get("response_charset")):
                    require(
                        content["status"] == "partial"
                        and INTERSTITIAL_WARNING in content["warnings"]
                        and data.get("rendered") is False
                        and data.get("text") == ""
                        and data.get("links") == []
                    )

        require(coverage.get("automatic_traversal") is False and coverage.get("browser_direct_network") is False)
        from urllib.parse import unquote

        from shahab_mcp_core.browser_dependencies import PROHIBITED
        from shahab_mcp_core.discovery import _safe_observation, _sensitive

        for entry in coverage.get("denied_public_resources", []):
            require(set(entry) == {"url", "resource_type", "reason", "count"})
            public_url = entry["url"]
            require(isinstance(public_url, str))
            parts = set(unquote(urlsplit(public_url).path).lower().split("/"))
            require(
                not parts & (PROHIBITED - {"api", "graphql", "rpc"}) and not any(_sensitive(part) for part in parts)
            )
            require(
                isinstance(public_url, str)
                and not urlsplit(public_url).query
                and not urlsplit(public_url).fragment
                and _safe_observation(public_url, scope["root"], set(self.host.p["domains"])) == (public_url, True)
            )
            require(
                entry["reason"]
                in {
                    "method_not_get",
                    "credential_header",
                    "document_navigation",
                    "failed_no_replay",
                    "not_authorized_resource",
                    "browser_request_cancelled",
                    "cors_preflight_not_authorized",
                    "cors_get_not_authorized",
                }
                and entry["resource_type"]
                in {
                    "Document",
                    "Stylesheet",
                    "Image",
                    "Media",
                    "Font",
                    "Script",
                    "TextTrack",
                    "XHR",
                    "Fetch",
                    "Prefetch",
                    "EventSource",
                    "WebSocket",
                    "Manifest",
                    "SignedExchange",
                    "Ping",
                    "CSPViolationReport",
                    "Preflight",
                    "Other",
                }
                and type(entry["count"]) is int
                and entry["count"] > 0
            )
        require(type(coverage.get("diagnostics_truncated", False)) is bool)
        digest = data.get("projection_sha256")
        require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest))
        projection_path = self._r1_path(self.host.loaded.profile.runtime.evidence_dir, "rendered/" + digest + ".json")
        raw = projection_path.read_bytes()
        require(sha256(raw).hexdigest() == digest)
        projection = json.loads(raw)
        require(set(projection) == {"url", "text", "links", "source_sha256"})
        require(
            projection["url"] == data["url"]
            and projection["source_sha256"] == [s["sha256"] for s in content["sources"]]
        )
        require(isinstance(projection["text"], str) and isinstance(data["text"], str))
        limit = args.get("max_chars")
        require(data["text"] == (projection["text"][:limit] if limit is not None else projection["text"]))
        links = data["links"]
        require([{k: v for k, v in item.items() if k != "page_id"} for item in links] == projection["links"])
        # Every successful transport source is checked by _r1_sources below.
        # For failed requests allow only exact matching settled zero-byte
        # attempts; policy-denied (zero network attempts) is not a source.
        events = [json.loads(line) for line in self.host.audit.read_text(encoding="utf-8").splitlines()]
        reserves = {e["index"]: e for e in events if e["event"] == "reserved" and e["index"] > before}
        failed = {
            e["index"]: e
            for e in events
            if e["event"] == "settled" and e["index"] > before and e["outcome"] not in ("response", "redirect", "retry")
        }
        matched = set()
        for f in coverage.get("failures", []):
            fields = {"url", "code", "status_code", "network_attempts", "response_body_bytes"}
            require(set(f) in (fields, fields | {"method"}) and f.get("method", "GET") in ("GET", "OPTIONS"))
            uri = SourceClient.canonical_url(f["url"])
            if f.get("method", "GET") == "OPTIONS":
                require(cors_rule(scope["browser_render"], uri, scope["root"], self.host.p["domains"]) is not None)
            require(
                policy_allows(scope["browser_render"], uri, scope["root"], self.host.p["domains"])
                or (self.calls, uri) in getattr(self.host, "browser_static_approved", set())
            )
            attempts = f["network_attempts"]
            require(type(attempts) is int and attempts in (0, 1) and f["response_body_bytes"] == 0)
            if attempts:
                candidates = [
                    i
                    for i in failed
                    if i not in matched
                    and failed[i]["count"] == 0
                    and reserves[i]["destination"] == sha256(uri.encode()).hexdigest()
                    and reserves[i]["method"] == f.get("method", "GET")
                    and (f.get("method", "GET") != "OPTIONS" or "browser_cors_sha256" in reserves[i])
                ]
                require(len(candidates) == 1)
                matched.add(candidates[0])
        require(matched == set(failed))
        self.host.browser_projections.add(digest)

    def _verify_public_document_projection(self, args: dict, data: dict, current: dict) -> None:
        scope = self.bank.discovery_scope
        if scope is None:
            raise Denied("mcp_session_denied")
        reviewed = tuple(scope.get("reviewed_display_selectors", []))
        require(reviewed == tuple(getattr(self.host.loaded.profile, "reviewed_display_selectors", [])))
        from shahab_mcp_core.parsers import parse_html

        require(len(current) == 1)
        obs = next(iter(current.values()))
        if obs["content_type"].split(";", 1)[0].strip().lower() in ("text/html", "application/xhtml+xml"):
            body, meta = self._r1_raw(obs["sha256"])
            from shahab_mcp_core.public_interstitial import is_public_access_interstitial

            intermediary = is_public_access_interstitial(body.read_bytes(), meta.get("response_charset"))
            require(data.get("public_access_intermediary", False) is intermediary)
            if intermediary:
                require(
                    data.get("text") == ""
                    and data.get("links") == []
                    and data.get("forms") == []
                    and "page_id" not in data
                    and not data.get("embedded_documents")
                    and not data.get("public_searches")
                )
                return
            projection = parse_html(
                body.read_bytes(),
                url=obs["url"],
                allowed_domains=set(self.host.loaded.profile.official_domains),
                max_text=args.get("max_chars"),
                source_encoding=meta.get("response_charset"),
                reviewed_display_selectors=reviewed,
            )
            require(data.get("embedded_documents", []) == projection.get("embedded_documents", []))
            from shahab_mcp_core.public_search_contract import PublicSearchContractError, verify_public_search_contract

            contracts = scope.get("public_search_contracts", {})
            require(contracts == getattr(self.host.loaded.profile, "public_search_contracts", {}))
            searches = []
            for key, value in contracts.items():
                try:
                    verify_public_search_contract(
                        body.read_bytes(), obs["url"], value, observed_source_sha256=obs["sha256"]
                    )
                except PublicSearchContractError:
                    continue
                searches.append({"search_id": key, "fields": value["fields"], "network_authority": False})
            require(data.get("public_searches", []) == searches)
        else:
            require(not data.get("embedded_documents"))
            require(not data.get("public_searches"))

    def _verify_public_ocr_result(self, args: dict, content: dict, before: int) -> bool:
        from shahab_mcp_core.profile import _draft_json
        from shahab_mcp_core.public_document_ocr import configured_ocr, extract_public_pdf_ocr
        from shahab_mcp_core.registry import PublicRegistry

        require(
            self.host.requests == before and not content["sources"] and self._r1_registry_pin() == self._r1_state_pin
        )
        scope = self.bank.discovery_scope
        require(scope is not None)
        signed = scope.get("public_ocr") if scope is not None else None
        if not isinstance(signed, dict) or signed != self.host.loaded.profile.public_ocr:
            raise Denied("mcp_session_denied")
        if content["status"] == "not_supported":
            require(content["freshness"] == "offline" and content["data"] is None and content["error"] is None)
            return False
        require(
            content["status"] == "partial"
            and content["freshness"] == "cached"
            and content["warnings"] == ["ocr_text_unverified"]
            and content["coverage"]
            == {"network_dispatches": 0, "legal_acceptance": False, "independent_adjudication_required": True}
        )
        row = PublicRegistry(self.host.loaded).get("pages", args["page_id"])
        if (
            row is None
            or row.get("evidence_status") != "fetched"
            or row.get("actual_content_type") != "application/pdf"
        ):
            raise Denied("mcp_session_denied")
        require(
            self._r1_key(row, "content_source_url", "content_source_sha256", "content_observed_at")
            in self._r1_witnesses
        )
        body, _ = self._r1_raw(row["content_source_sha256"])
        engine, limits = configured_ocr(signed, timeout_ceiling=self.host.remaining())
        # Independent local execution verifies the reported engine output, not
        # that the OCR's reading is a legally accurate transcription.
        expected = extract_public_pdf_ocr(
            body.read_bytes(),
            expected_source_sha256=row["content_source_sha256"],
            page_numbers=_draft_json(args["pages_json"]),
            engine=engine,
            limits=limits,
        )
        require(content["data"] == expected and expected["legal_acceptance"] is False)
        return True

    def _r1_validate_result(self, route: Route, args: dict[str, Any], content: dict, before: int) -> bool:
        from shahab_mcp_core.models import MCPResponse
        from shahab_mcp_core.registry import PublicRegistry

        # Pydantic validates the existing Core contract, not a new schema.
        MCPResponse.model_validate(content, strict=True)
        if route.tool == "ocr_public_document" and self.bank.discovery_scope is not None:
            return self._verify_public_ocr_result(args, content, before)
        if (
            route.tool in ("render_page", "search_public")
            and content["status"] in ("not_supported", "not_found")
            and not content["sources"]
        ):
            require(self.host.requests == before and self._r1_registry_pin() == self._r1_state_pin)
            return False
        if (
            content["status"] == "error"
            and isinstance(content["error"], dict)
            and content["error"].get("code") == "invalid_source_or_argument"
        ):
            # A local semantic argument failure can be corrected by the agent.
            # Do not accept any evidence, rollback cost, or retry a dispatch.
            # Transport, authority, mutation or accounting failures stay fatal.
            require(
                content["freshness"] == "offline"
                and content["data"] is None
                and not content["sources"]
                and self.host.requests == before
                and self._r1_registry_pin() == self._r1_state_pin
            )
            return False
        if self.bank.discovery_scope is not None and content["status"] in ("blocked", "error"):
            require(
                content["freshness"] == "offline"
                and content["data"] is None
                and not content["sources"]
                and isinstance(content["error"], dict)
                and not self._r1_sources(before)
                and self._r1_registry_pin() == self._r1_state_pin
            )
            events = [json.loads(line) for line in self.host.audit.read_text(encoding="utf-8").splitlines()]
            settled = [e for e in events if e["event"] == "settled" and e["index"] > before]
            require(
                all(e["outcome"] != "response" for e in settled)
                and len(settled) == self.host.requests - before
                and int(content["error"].get("network_attempts", "-1")) == len(settled)
            )
            return False
        failures = self._r1_timeout_failures(route, content, before)
        if failures and content["status"] in ("blocked", "error"):
            # A fully failed source read is not a successful retrieval. Preserve
            # only the fixed verified failure class before closing this session.
            require(
                content["freshness"] == "offline"
                and content["sources"] == failures
                and not self._r1_sources(before)
                and isinstance(content["error"], dict)
                and content["error"].get("code") == failures[0]["error_code"]
                and self._r1_registry_pin() == self._r1_state_pin
            )
            data = content["data"]
            require(
                isinstance(data, dict)
                and set(data) == {"items", "services", "next_page_token"}
                and data["items"] == data["services"] == []
                and data["next_page_token"] is None
            )
            raise Denied("public_source_" + failures[0]["error_code"])
        require(content["status"] in ("ok", "partial", "not_found", "not_supported") and content["error"] is None)
        if failures:
            require(content["status"] == "partial" and content["freshness"] == "live")
        current = self._r1_sources(before)
        witnesses = {**self._r1_witnesses, **current}
        # Registry content provenance uses the final URL; MCP source
        # provenance keeps the original requested URL and exact audit chain.
        for obs in current.values():
            if obs.get("redirect_chain"):
                final_key = self._r1_key(obs, "url", "sha256", "observed_at")
                require(final_key not in witnesses or witnesses[final_key] == obs)
                witnesses[final_key] = obs
        if route.tool == "render_page" and content["status"] in ("ok", "partial"):
            self._verify_browser_projection(args, content, before)
        registry = PublicRegistry(self.host.loaded)
        self._r1_check_registry(registry, witnesses)
        if content["freshness"] == "live":
            require(content["status"] in ("ok", "partial", "not_found") and content["sources"] and current)
            used = set()
            for source in content["sources"]:
                if source in failures:
                    continue
                require(source.get("bank_id", self.host.p["bank_id"]) == self.host.p["bank_id"])
                key = self._r1_key(source, "requested_url", "sha256", "observed_at")
                require(key in current and key not in used)
                observed = current[key]
                for field in (
                    "url",
                    "status_code",
                    "response_bytes",
                    "freshness",
                    "tls_verification",
                    "content_type",
                    "cache_origin",
                    "method",
                    "request_sha256",
                ):
                    require(source[field] == observed[field])
                require(source.get("response_referrer_policy") == observed.get("response_referrer_policy"))
                require(
                    source["freshness"] == "live"
                    and source["tls_verification"] == "verified"
                    and 200 <= source["status_code"] < 300
                )
                if observed.get("redirect_chain"):
                    require(
                        all(
                            source[f] == observed[f]
                            for f in ("redirect_chain", "network_attempts", "total_response_body_bytes")
                        )
                    )
                used.add(key)
            require(used == set(current))
            data = content["data"]
            if isinstance(data, dict):
                if self.bank.discovery_scope is not None and route.tool in ("open_site", "read_page", "search_public"):
                    self._verify_public_document_projection(args, data, current)
                    if data.get("public_access_intermediary"):
                        require(
                            content["status"] == "partial"
                            and content["coverage"].get("public_content_available") is False
                            and "public_access_intermediary_requires_ordinary_browser" in content["warnings"]
                        )
                for collection in ("items", "services", "systems"):
                    for row in data.get(collection, []):
                        if isinstance(row, dict) and "bank_id" in row:
                            require(row["bank_id"] == self.host.p["bank_id"])
                # Where the network operation returns registered entities,
                # bind the exact rows as well as the source observations.
                registered = {
                    "services": ("services", "service_id", ("items", "services")),
                    "documents": ("documents", "document_id", ("items",)),
                    "digital_systems": ("systems", "system_id", ("items", "systems")),
                }
                if route.tool in registered:
                    bucket, identity, collections = registered[route.tool]
                    for collection in collections:
                        for row in data.get(collection, []):
                            require(isinstance(row, dict) and row == registry.get(bucket, cast(str, row.get(identity))))
            local = False
        elif (
            route.tool == "digital_systems"
            and args.get("service_id")
            and content["status"] == "partial"
            and content["warnings"] == ["service_system_relation_not_observed"]
        ):
            # That branch performs a live index fetch, then returns an explicitly
            # local association result without top-level sources. Verify actual
            # successful dispatches and each reference against the observed HTML.
            require(
                content["freshness"] == "offline"
                and not content["sources"]
                and current
                and self.host.requests - before == len(current)
                and registry.get("services", args["service_id"])
            )
            data = content["data"]
            require(
                set(data) == {"systems", "external_references", "association_status"}
                and data["systems"] == []
                and data["association_status"] == "association_not_observed"
                and isinstance(data["external_references"], list)
            )
            # Existing Core parser: verify precise observed link occurrences.
            from shahab_mcp_core.adapter import GenericBankAdapter
            from shahab_mcp_core.source import SourceClient

            verifier = GenericBankAdapter(self.host.loaded, client=cast(SourceClient, object()), registry=registry)
            parsed = {}
            for key, obs in current.items():
                body, _ = self._r1_raw(key[1])
                parsed[key] = verifier._parse_html(body.read_bytes(), url=obs["url"], route="digital_systems")
            for ref in data["external_references"]:
                key = self._r1_key(ref, "source_url", "source_sha256", "observed_at")
                require(key in current and ref["destination_fetched"] is False)
                page = parsed[key]
                occurrences = page.get("link_occurrences")
                if occurrences is None:
                    occurrences = page.get("links", []) + page.get("external_references", [])
                require(
                    any(
                        link.get("occurrence_id") == ref.get("occurrence_id")
                        and (link.get("url") or "") == ref.get("url")
                        and link.get("href_raw") == ref.get("href_raw")
                        and (link.get("text") or None) == ref.get("label")
                        for link in occurrences
                    )
                )
            local = True
        else:
            require(
                content["freshness"] in ("cached", "offline")
                and not content["sources"]
                and self.host.requests == before
                and not current
            )
            self._r1_local_expected(registry, route.tool, args, content)
            local = True
        # Record only eligible references actually returned by an accepted
        # producer against its current-generation R1 source witness. This
        # witness is not a grant. Host recomputes occurrence/identity from raw.
        if self.bank.selected_scopes and route.tool == "digital_systems":
            data = content.get("data")
            refs = data.get("external_references", []) if isinstance(data, dict) else []
            if isinstance(refs, list):
                from shahab_mcp_core.source import SourceClient, SourceError

                for ref in refs:
                    try:
                        if not isinstance(ref, dict) or ref.get("destination_fetched") is not False:
                            continue
                        identifier = ref.get("reference_id")
                        occurrence = ref.get("occurrence_id")
                        if not all(
                            isinstance(v, str) and len(v) == 24 and all(c in "0123456789abcdef" for c in v)
                            for v in (identifier, occurrence)
                        ):
                            continue
                        if not isinstance(ref.get("href_raw"), str):
                            continue
                        key = self._r1_key(ref, "source_url", "source_sha256", "observed_at")
                        target = SourceClient.canonical_url(ref["url"])
                        scopes = [
                            s
                            for s in self.host.p.get("selected_scopes", ())
                            if s["producer"] == route.tool
                            and s["bank"] == route.bank
                            and s["parent"] == key[0]
                            and self.runtime.get.authority.selected_scope_matches(s, target)
                        ]
                        if key not in current or len(scopes) != 1:
                            continue
                        # The same bounded source witness already belongs to this
                        # generation; do not keep an independent registry.
                        row = dict(
                            reference_id=identifier,
                            url=ref["url"],
                            occurrence_id=occurrence,
                            href_raw=ref["href_raw"],
                            scope_id=scopes[0]["scope_id"],
                            producer=route.tool,
                            producer_args=self.runtime.parse(encoded(args)),
                            producer_domain=route.domain,
                            producer_service=route.service,
                            producer_capability=route.capability,
                        )
                        rows = witnesses[key].setdefault("_selected_refs", [])
                        if row not in rows:
                            rows.append(row)
                    except (KeyError, TypeError, ValueError, SourceError):
                        continue
        self._r1_witnesses = witnesses
        self._r1_state_pin = self._r1_registry_pin()
        return local

    def _save_profile_draft(self, route: Route, content: dict[str, Any]) -> None:
        """Persist only the independently checked non-operational artifact.

        The signed discovery directory remains the existing private evidence
        boundary. Content-addressed versions are not a bank publication or a
        second registry, and the agent cannot choose filesystem paths.
        """
        from shahab_mcp_core.profile import load_profile
        from shahab_mcp_core.registry import AtomicJsonState

        require(
            self.bank.discovery_scope is not None
            and self.bank.discovery_scope.get("bank_profile_candidate") is True
            and route.tool in ("draft_bank_profile", "validate_bank_profile_draft")
            and self.private.resolve(strict=True) == self.private
            and self.private.is_dir()
            and not self.private.is_symlink()
        )
        artifact = content["data"]["artifact"]
        require(artifact["publication"] == "draft_only" and artifact["network_authority"] is False)
        profile_bytes = json.dumps(
            artifact["profile"], ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
        require(sha256(profile_bytes).hexdigest() == artifact["profile_sha256"])
        draft_digest = sha256(encoded(artifact)).hexdigest()
        parent = self.private
        for part in ("profile-drafts", self.identifier.hex, draft_digest):
            parent = parent / part
            parent.mkdir(exist_ok=True)
            require(not parent.is_symlink() and parent.resolve(strict=True) == parent and parent.is_dir())
        profile_path = parent / "bank.json"
        evidence_path = parent / "evidence.json"
        require(profile_path.resolve() == profile_path and not profile_path.is_symlink())
        require(evidence_path.resolve() == evidence_path and not evidence_path.is_symlink())
        if not profile_path.exists():
            # Publish an exact canonical file only after the model and Host
            # checked it; existing digest-addressed content is never replaced.
            with tempfile.NamedTemporaryFile(dir=parent, prefix=".draft-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(profile_bytes)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                if profile_path.exists():
                    require(profile_path.read_bytes() == profile_bytes)
                else:
                    os.replace(temporary, profile_path)
            finally:
                temporary.unlink(missing_ok=True)
        require(profile_path.read_bytes() == profile_bytes)
        require(load_profile(profile_path).profile.model_dump(mode="json") == artifact["profile"])
        store = AtomicJsonState(evidence_path)
        previous = store.read()
        record = dict(
            artifact_sha256=draft_digest,
            profile_sha256=artifact["profile_sha256"],
            provenance=artifact["provenance"],
            schema_version=artifact["profile"]["schema_version"],
            source_artifact=dict(self.bank.artifact),
            source_scope_binding=self.bank.binding(),
            session=self.identifier.hex,
            validation=artifact["validation"],
            publication="draft_only",
            network_authority=False,
        )
        if previous is not None:
            require({k: v for k, v in previous.items() if k != "independently_revalidated"} == record)
        record["independently_revalidated"] = route.tool == "validate_bank_profile_draft" or bool(
            previous and previous.get("independently_revalidated")
        )
        store.write(record)

    def _verify_durable_result(self, route: Route, content: dict[str, Any]) -> None:
        """Verify the same persistent Host receipt and current-source identity, not a local replay."""
        host = self.host
        require(content.get("status") in ("ok", "partial", "not_found"))
        rows = content["data"]["items"]
        require(type(rows) is list)
        sources = content.get("sources", [])
        require(type(sources) is list and host.requests <= len(sources))
        current = sources[-host.requests :] if host.requests else []
        audit = [json.loads(line) for line in host.audit.read_text("utf8").splitlines()]
        pairs = [[r["request_sha256"], r["sha256"]] for r in audit if r.get("redacted")]
        require(len(pairs) == host.requests and pairs == [[r["request_sha256"], r["sha256"]] for r in current])
        require(
            all(
                r["tls_verification"] == "verified" and 200 <= r["status_code"] < 300 and r["freshness"] == "live"
                for r in current
            )
        )
        require(
            any(r.get("event") == "p16_native_cumulative_settled" for r in audit)
            and any(r.get("event") == "resource_receipt_reconciliation" and r.get("consistent") is True for r in audit)
        )
        bound = host.binding
        if not host.requests and not rows and content["status"] in ("ok", "not_found"):
            # DurableHost accepts this closure only if the previous terminal delivery
            # has been acknowledged and its existing checkpoint consumed atomically.
            require(bound.previous_session is not None and bound.delivered_through is not None)
            self._r1_local_accepted = True
            return
        rule = self.runtime.parse(self.bank.read_contract)
        store = host.checkpoint_store
        key = host._key(
            dict(bank_id=route.bank, operation=route.tool, contract=rule["contract"], filters=rule["filters"]), rule
        )
        lease = store.acquire(key)
        try:
            record = lease.read_record()
            require(record is not None and record["native_accounting"]["complete"])
            payload = record["envelope"]["payload"]
            require(payload["run"] == host.p["run_id"] and payload["session_id"] == bound.session)
            delivery = payload["delivery_v1"]
            prior = bound.delivered_through or 0
            require(delivery["acknowledged"] == prior and delivery["offered"] == prior + len(rows))
            require(payload["rows"][prior : delivery["offered"]] == rows)
            token = dict(
                actor=bound.actor,
                bank=self.bank.continuation_binding(),
                continuation=bound.continuation,
                session=bound.session,
                run=host.p["run_id"],
                delivered=delivery["offered"],
            )
            self.continuation_token = store.cipher.encrypt(encoded(token)).decode("ascii")
            if not host.requests:
                self._r1_local_accepted = True
        finally:
            lease.close()

    def _validate_call_arguments(self, route: Route, args: dict[str, Any]) -> None:
        """Validate discovery input against the same signed-profile inventory advertised to the agent."""
        if self.bank.discovery_scope is not None and self.bank.read_contract is None:
            specs = self.tool_specs()
        else:
            specs = getattr(self.runtime, "SPECS", None)
        spec = specs.get(route.tool) if isinstance(specs, dict) else None
        if spec is None:
            require(dict(route.arguments) == args)
        else:
            validator = getattr(self.runtime, "Draft202012Validator", None)
            schema = spec.json_schema(read_contract=True) if self.bank.read_contract is not None else spec.json_schema()
            require(validator is not None and validator(schema).is_valid(args))

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Accept only the agent's selection. Do not select or retry a tool."""
        require(self.owner is asyncio.current_task() and not self.closed and self.current is None)
        try:
            choices = [
                route
                for route in self.prices
                if self.prefix + route.tool == tool and (not route.arguments or dict(route.arguments) == arguments)
            ]
            require(choices and self.calls < self.bank.calls)
            require(len({(r.service, r.capability, r.domain, self.prices[r]) for r in choices}) == 1)
            route = choices[0]
            args = arguments
            policy, _ = self._authority(route)
            self._validate_call_arguments(route, args)
            dispatch_window = self._selected_dispatch_window(route, args)
            preferred_window = self._preferred_route_dispatch_window(route, args, dispatch_window)
            needs_renewal = self._check_available(
                route, dispatch_window=dispatch_window, preferred_window=preferred_window
            )
            # Retain generation-denial precedence and do not open a new worker
            # when the actual request cost authorization is already exhausted.
            require(self.cost + self.prices[route] <= policy.cost_limit)
            if needs_renewal:
                await self._renew(route, dispatch_window=dispatch_window, preferred_window=preferred_window)
                # Recheck the existing minimum, not the soft route estimate.
                # No loop and no replay. If even the fresh authorized generation
                # cannot fit the existing dispatch timeout, deny before dispatch.
                if self._check_available(route, dispatch_window=dispatch_window):
                    raise Denied("request_budget_time_insufficient")
            policy, remaining = self.scope.check(route, starting=False)
            require(self.cost + self.prices[route] <= policy.cost_limit)
            self.calls += 1
            self._generation_calls += 1
            self.cost += self.prices[route]
            self.current = route
            if self.bank.catalog_scopes or self.bank.selected_scopes or self.bank.discovery_scope is not None:
                self._catalog_arguments = self.runtime.parse(encoded(args))
            self._check(route)
            if self._ordinary_browser_mode():
                async with asyncio.timeout(min(self.host.remaining(), remaining / 1e9)):
                    return await self._call_ordinary_initial(route, args)
            standard_get = self._r1_standard_get(route)
            before = self.host.requests
            if standard_get:
                require(await asyncio.to_thread(self._r1_registry_pin) == self._r1_state_pin)
            async with asyncio.timeout(min(self.host.remaining(), remaining / 1e9)):
                result = await self._rpc("tools/call", dict(name=tool, arguments=args))
            self._check(route)
            rar_failure = _rar_worker_failure(result)
            if self.host.failure or self.host.active or self.host.reserved:
                # Preserve terminal denial and settlement precedence; include
                # only a known decoder classification in the internal reason.
                raise Denied("host_dispatch_not_settled" + (f":{rar_failure}" if rar_failure else ""))
            if result.get("isError", False) is not False:
                raise Denied("mcp_worker_call_error")
            content = result.get("structuredContent")
            if not isinstance(content, dict):
                raise Denied("invalid_response")
            if rar_failure:
                raise Denied(rar_failure)
            if standard_get:
                try:
                    local = await asyncio.to_thread(self._r1_validate_result, route, args, content, before)
                except Denied as error:
                    if str(error) == "mcp_session_denied":
                        raise Denied("public_result_contract_denied") from None
                    raise
                self._check(route)
                self._r1_local_accepted |= local
                if (
                    local
                    and route.tool in ("draft_bank_profile", "validate_bank_profile_draft")
                    and content["status"] == "ok"
                ):
                    await asyncio.to_thread(self._save_profile_draft, route, content)
                    self._check(route)
            elif self.bank.durable is not None:
                await asyncio.to_thread(self._verify_durable_result, route, content)
                self._check(route)
                # History is provenance, not another live network request.
                content = dict(
                    content, current_sources=content["sources"][-self.host.requests :] if self.host.requests else []
                )
                if not self.host.requests:
                    content["freshness"] = "local_checkpoint"
            else:
                # The dedicated POST worker retains its original result contract.
                # _issue rejects any non-standard route in a real deployment.
                require(content.get("status") in ("ok", "partial", "not_found"))
                require(content.get("freshness") == "live" and content.get("sources"))
                for source in content["sources"]:
                    require(source["freshness"] == "live" and source["tls_verification"] == "verified")
                    require(200 <= source["status_code"] < 300)
            return dict(content)
        except BaseException:
            self.failed = True
            self.cancel()
            raise
        finally:
            self.current = None
            self._catalog_arguments = None
            self._selected_context = None

    async def _close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            await self._settle()
            if not self.failed:
                for route in self.prices:
                    self._authority(route, closing=True)
                require(not self.cancelled.is_set() and self.owner is not None and not self.owner.cancelling())
        finally:
            self.scope.close()
            self.prices.clear()
            self.owner = None
            if self._temp is not None:
                self._temp.cleanup()

    async def _settle(self, *, renewing: bool = False) -> None:
        child, host = self.child, self.host
        native = getattr(host, "resource_runtime", None) if host is not None else None
        try:
            if self._ordinary_task is not None:
                if not self._ordinary_task.done():
                    self.cancel()
                try:
                    await asyncio.shield(self._ordinary_task)
                except Exception:
                    self.failed = True
            if child is not None:
                child.stdin.close()
                try:
                    await asyncio.wait_for(child.wait(), 2)
                except TimeoutError:
                    self.failed = True
                    if native is None:
                        if child.returncode is None:
                            child.kill()
                        await child.wait()
                    # For a resource-bearing run Host.close owns native cleanup,
                    # including independently verified children and reservations.
        finally:
            try:
                if self.job is not None:
                    self.job.Close()
            finally:
                if host is not None:
                    await asyncio.to_thread(host.close)
                    native_clear = True
                    if native is not None:
                        proof = native.final_evidence
                        native_clear = bool(
                            proof is not None and proof.get("active_processes", len(proof.get("members", []))) == 0
                        )
                        if child is not None and child.returncode is None:
                            try:
                                await asyncio.wait_for(child.wait(), 2)
                            except TimeoutError:
                                # Fail closed and clean only this owned child if
                                # native shutdown failed. Never call it settled.
                                native_clear = False
                                self.failed = True
                                if child.returncode is None:
                                    child.kill()
                                    await child.wait()
                    settled = native_clear and not (host.failure or host.active or host.reserved or host.flows)
                    self._total_requests += host.requests
                    self._total_bytes += host.used
                    # A zero-dispatch generation can complete technically only
                    # after a verified local result and a final valid authority check.
                    if not renewing and not host.requests and self._r1_local_accepted and not self.failed:
                        try:
                            require(
                                not self.cancelled.is_set()
                                and self.owner is not None
                                and not self.owner.done()
                                and not self.owner.cancelling()
                            )
                            for route in self.prices:
                                self._authority(route, closing=True)
                        except Exception:
                            self.failed = True
                    completed = bool(
                        settled
                        and not self.failed
                        and not self.cancelled.is_set()
                        and (
                            (child is not None and child.returncode == 0)
                            or (self._ordinary_browser_mode() and self._ordinary_completed)
                        )
                        and (host.requests or self._r1_local_accepted)
                        and all(self.runtime.get.authority.digest(k) == v for k, v in host.pins.items())
                    )
                    self.audit(
                        ReceiptV2(
                            self.identifier,
                            host.p["bank_id"],
                            self.bank.profile_digest,
                            self._generation_calls,
                            host.requests,
                            host.used,
                            self.runtime.get.authority.digest(host.audit),
                            settled,
                            completed,
                            self.bank.c02_assessment_sha256 if self.bank.publication_identity is not None else None,
                            dict(self.bank.c02_limits or {}) if self.bank.publication_identity is not None else None,
                            self.bank.publication_identity,
                        )
                    )
                    if not (renewing and settled and not host.requests and not self.failed):
                        self.failed |= not completed
                    self.child = self.host = self.job = None

    async def _finish(self) -> None:
        cleanup = asyncio.create_task(self._close())
        cancelled = False
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                self.cancel()
                cancelled = True
            except Exception:
                break
        if cancelled:
            if not cleanup.cancelled() and cleanup.exception() is not None:
                self.failed = True
            raise asyncio.CancelledError
        cleanup.result()

    async def __aexit__(self, *exc: object) -> None:
        self.failed |= exc[0] is not None
        try:
            await self._finish()
        except Exception:
            if exc[0] is not asyncio.CancelledError:
                raise
        if exc[0] is None and self.failed:
            raise Denied("incomplete")
