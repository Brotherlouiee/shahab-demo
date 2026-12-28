"""Run the Phase 2 Backend and its request-scoped MCP tunnel in one process."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import site
import sys
import threading
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]

# Reviewed local Tourism GET publication, not a general discovery restriction.
# The separate owner-supplied digest must match this approved document; a
# modified document cannot approve itself by supplying its own new digest.
_T20_APPROVAL_REF = "SHAHAB-M03-T20-OWNER-APPROVAL-01"
_T20_APPROVAL_SHA256 = "bc6a9d72f8a7bd8675a82a92c6f1f59fb28d6007553e83474f6f6b6790f3ad52"
_T20_POLICY = "SHAHAB-STARTUP-M02-T09-R1"
# Owner-approved fixed stability-test ceiling only; production budget is ADR-RAG-10.
_STABILITY_180_APPROVAL_REF = "SHAHAB-STABILITY-180S-OWNER-APPROVAL-20261224"
_STABILITY_180_APPROVAL_SHA256 = "8bbd261992c8eeb75cb65c3d7f895ece62eeab4fd303eaa80da709ff3050a694"
_CATALOG_REDIRECT_APPROVAL_REF = "SHAHAB-CATALOG-REDIRECT-OWNER-REVIEW-20261225"
_CATALOG_REDIRECT_APPROVAL_SHA256 = "a756eed459669f2528810e51194a249abe024403935f6120e347aaa19519bca2"
# Independently owner-reviewed C02 publication digests only. Empty until the
# owner approves the exact new artifact, policy decision and source scope.
_C02_APPROVALS: dict[str, str] = {}


def _backend_app_digest() -> str:
    """Bind the approved pre-T20 application tree, excluding this publisher."""
    files = sorted((ROOT / "backend/app").rglob("*.py"), key=lambda p: p.relative_to(ROOT).as_posix())
    if not files or any(not p.is_file() or p.is_symlink() or p.resolve(strict=True) != p for p in files):
        raise ValueError("untrusted backend application tree")
    rows = [[p.relative_to(ROOT).as_posix(), sha256(p.read_bytes()).hexdigest()] for p in files]
    return sha256(json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def _published_bank(
    runtime, profile_raw: bytes, profile: dict, private: Path, publication: Path | None, publication_sha256: str | None
):
    """Publish the actual evaluated C02 grant, never a self-approved digest."""
    from backend.app.application.mcp_session import PublishedBank

    runner = runtime.get.runner
    candidate = runner.candidate
    artifact = {
        "version": candidate.VERSION,
        "wheel": sha256(candidate.WHEEL.read_bytes()).hexdigest(),
        "manifest": sha256(candidate.MANIFEST.read_bytes()).hexdigest(),
        "lock": sha256(candidate.LOCK.read_bytes()).hexdigest(),
    }
    code = runtime.code_pins()
    profile_digest = sha256(profile_raw).hexdigest()
    approval_ref = _C02_APPROVALS.get(publication_sha256)
    if publication is None or approval_ref is None:
        raise ValueError("an independently approved C02 publication is required")
    if (
        not publication.is_absolute()
        or not publication.is_relative_to(private)
        or publication.is_symlink()
        or not publication.is_file()
        or publication.resolve(strict=True) != publication
    ):
        raise ValueError("publication must be a regular file in the private directory")
    with publication.open("rb") as stream:
        raw = stream.read(1_000_001)
    if not 0 < len(raw) <= 1_000_000 or sha256(raw).hexdigest() != publication_sha256:
        raise ValueError("publication digest mismatch")
    approved = json.loads(raw)
    contract = approved.get("read_contract")
    seed = approved.get("seed")
    signing = approved.get("signing")
    durable = approved.get("durable")
    if contract is not None:
        if (
            not isinstance(contract, dict)
            or contract.get("effect") != "public_read_only"
            or not isinstance(seed, str)
            or not seed.startswith("https://")
            or profile.get("read_contracts", {}).get(contract.get("operation")) != contract.get("contract")
            or not any(seed in urls for urls in profile["source_routes"].values())
            or not (
                any(step["method"] == "POST" for step in contract.get("steps", ()))
                or signing is not None
                or durable is not None
            )
        ):
            raise ValueError("reviewed public read contract and seed required")
        runner.selection(contract)
        if bool(signing is not None) != any("provider" in step for step in contract["steps"]):
            raise ValueError("reviewed private signer binding required")
        if signing is not None and not isinstance(signing, dict):
            raise ValueError("invalid private signer binding")
        # Reuse the runner's exact existing lock and native helper identities;
        # a reviewed POST publication binds the entire affected composition.
        paths = []
        if "resources" in contract:
            paths.extend(
                [
                    runner.HERE.parent / "requirements-post-optional-v2.lock",
                    runner.HERE.parent / "requirements-post-formats.lock",
                ]
            )
            legacy = runner.legacy_lock(contract)
            if legacy:
                paths.append(legacy)
        if "resource_policy_v1" in contract:
            paths.extend(
                runner.HERE.parent / name
                for name in ("resource_runtime.py", "resource_gate.py", "resource_verify.py", "resource_reconcile.py")
            )
        if durable is not None:
            if (
                not isinstance(durable, dict)
                or set(durable) != {"dev_manifest", "dev_manifest_sha256", "mission", "key_file", "components"}
                or (contract.get("paging") or {}).get("version") != 2
                or "resource_policy_v1" not in contract
            ):
                raise ValueError("reviewed P16 store configuration required")
            paths.extend(runner.HERE.parent / name for name in runner.DURABLE_COMPONENTS)
            if durable["components"] != {
                name: sha256((runner.HERE.parent / name).read_bytes()).hexdigest() for name in runner.DURABLE_COMPONENTS
            }:
                raise ValueError("P16 component identity mismatch")
        code.update({p.name: sha256(p.read_bytes()).hexdigest() for p in paths})
    elif seed is not None or profile.get("read_contracts") or signing is not None or durable is not None:
        raise ValueError("unapproved read contract")
    assessment = approved["c02_assessment"]
    fields = {"policy", "complexity", "risk", "information_need", "evaluation_basis", "request_class"}
    if (
        not isinstance(assessment, dict)
        or set(assessment) != fields
        or assessment["policy"] != "ADR-RAG-10"
        or any(not isinstance(assessment[k], str) or not assessment[k].strip() for k in fields)
    ):
        raise ValueError("evaluated C02 assessment is required")
    limits = approved["limits"]
    required = {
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
    if (
        not isinstance(limits, dict)
        or set(limits) != required
        or any(type(v) is not int or v < 0 for v in limits.values())
        or any(not limits[k] for k in required - {"renewals", "cache_ttl", "max_redirects"})
        or limits["cache_ttl"] != 0
        or not limits["generation_seconds"] <= limits["seconds"] <= limits["authority_seconds"]
        or not 1024 <= limits["per_response_bytes"] <= limits["decoded_bytes"]
    ):
        raise ValueError("invalid evaluated C02 limits")
    if (
        approved["status"] != "APPROVED"
        or approved["policy"] != _T20_POLICY
        or approved["approval_ref"] != approval_ref
        or approved["bank"] != profile["bank_id"]
        or approved["profile_digest"] != profile_digest
        or approved["artifact"] != artifact
        or approved["code"] != code
        or approved["backend_app_sha256"] != _backend_app_digest()
    ):
        raise ValueError("publication identity mismatch")
    runner.verify(**artifact)
    catalog_scopes = tuple(approved["catalog_scopes"])
    selected_scopes = tuple(approved["selected_scopes"])
    redirects = tuple(approved["redirects"])
    if contract is not None and (catalog_scopes or selected_scopes or redirects):
        raise ValueError("public read contract must retain its independent exact authority")
    if (
        bool(redirects) != bool(limits["max_redirects"])
        or limits["max_redirects"] != (profile["runtime"]["max_redirects"] if redirects else 0)
        or any(
            set(hop) != {"from", "to", "status"} or not runtime.get.authority.catalog_redirect_pair(approved, hop)
            for hop in redirects
        )
    ):
        raise ValueError("published catalog redirects not reviewed")
    assessment_sha256 = sha256(
        json.dumps(assessment, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
    ).hexdigest()
    return PublishedBank(
        profile=profile_raw,
        profile_digest=profile_digest,
        artifact=artifact,
        code=code,
        requests=limits["requests"],
        decoded_bytes=limits["decoded_bytes"],
        seconds=limits["seconds"],
        calls=limits["calls"],
        read_contract=(
            json.dumps(contract, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
            if contract is not None
            else None
        ),
        seed=seed,
        catalog_scopes=catalog_scopes,
        selected_scopes=selected_scopes,
        redirects=redirects,
        c02_limits=dict(limits),
        c02_assessment_sha256=assessment_sha256,
        signing=(json.dumps(signing, sort_keys=True, separators=(",", ":")).encode() if signing is not None else None),
        durable=(json.dumps(durable, sort_keys=True, separators=(",", ":")).encode() if durable is not None else None),
    )


def _profile_https(url, domains):
    """Exact published HTTPS origin only; the Core still validates every dispatch."""
    if not isinstance(url, str):
        return False
    try:
        u = urlsplit(url)
        return (
            u.scheme == "https"
            and u.hostname in domains
            and u.username is None
            and u.password is None
            and u.port in (None, 443)
            and not u.fragment
        )
    except ValueError:
        return False


def _c02_policy(bank, routes, actor_id, tenant, authority_seconds, now, domain):
    """C02 grants are evaluated outside the transport; the actual account
    lifetime is a stricter independent control, never extended by publication."""
    from backend.app.accounts.public_read import ReadPolicyV1

    limits = bank.c02_limits
    if limits is None or not bank.c02_assessment_sha256 or authority_seconds <= 0:
        raise ValueError("evaluated C02 grant unavailable")
    seconds = min(authority_seconds, limits["authority_seconds"])
    if bank.read_contract is not None:
        # The independently reviewed POST publication has an absolute expiry.
        # Its remaining lifetime is a stricter ceiling than account startup or
        # the relative C02 duration. Never renew a publication by starting late.
        try:
            reviewed = json.loads(bank.read_contract)["expires"]
            deadline = datetime.fromisoformat(reviewed)
            if deadline.tzinfo is None or deadline.utcoffset() is None:
                raise ValueError("reviewed expiry must include a timezone")
            remaining = int((deadline - datetime.now(UTC)).total_seconds())
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise ValueError("invalid reviewed C02 publication expiry") from error
        if remaining <= 0:
            raise ValueError("reviewed C02 publication expired")
        seconds = min(seconds, remaining)
    expiry = now + seconds * 1_000_000_000
    return ReadPolicyV1(
        actor=actor_id,
        tenant=tenant,
        role="local-owner",
        plan="local-owner-c02",
        purpose="adviser.public",
        revision="local-owner-c02-v1:" + bank.c02_assessment_sha256,
        routes=routes,
        execution_allowed=True,
        consent_until=expiry,
        authority_until=expiry,
        ttl_ns=limits["generation_seconds"] * 1_000_000_000,
        requests=limits["requests"],
        byte_limit=limits["decoded_bytes"],
        cost_limit=limits["cost_limit"],
        renewals=limits["renewals"],
        domain=domain,
        experience_mode="adviser",
        published=routes,
        live_need=routes,
        plan_entitled=True,
        source_permitted=True,
        mcp_binding=bank.binding(),
    )


def _trace_callback(bank_id, tool_trace_path):
    trace_lock = threading.Lock()

    def trace_tool(
        correlation: str, tool: str, arguments: dict[str, object], result: object, call_ordinal: int | None = None
    ) -> None:
        encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        item = {
            "traceType": "agent_tool_call",
            "timestamp": datetime.now(UTC).isoformat(),
            "correlationId": correlation,
            "bank": bank_id,
            "tool": tool,
            "arguments": arguments,
            "resultSha256": sha256(encoded).hexdigest(),
            "resultBytes": len(encoded),
            "resultStatus": result.get("status") if isinstance(result, dict) else None,
            "traceOutcome": result.get("traceOutcome") if isinstance(result, dict) else "result",
            "errorType": result.get("errorType") if isinstance(result, dict) else None,
            "deniedReason": result.get("deniedReason") if isinstance(result, dict) else None,
        }
        if call_ordinal is not None:
            item["callOrdinal"] = call_ordinal
        with trace_lock, tool_trace_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()

    return trace_tool


def _diagnostic_worker(parent: int, bank_id: str, path: Path) -> int:
    """Private stdio writer. Never load the backend, credentials, or MCP."""
    if sys.platform == "linux":
        import ctypes
        import signal

        if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
            return 2
        if os.getppid() != parent:
            return 2
    elif sys.platform != "win32":
        return 2
    write = _trace_callback(bank_id, path)
    for line in sys.stdin.buffer:
        row = json.loads(line)
        correlation, ordinal, tool, arguments, result = row
        ack = {"correlation": correlation, "ordinal": ordinal, "ok": False}
        try:
            write(correlation, tool, arguments, result, ordinal)
            ack["ok"] = True
        except Exception as error:
            ack["reason"] = type(error).__name__
        sys.stdout.write(json.dumps(ack, separators=(",", ":")) + "\n")
        sys.stdout.flush()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-scripts", required=True, type=Path)
    parser.add_argument("--runtime-site-packages", required=True, type=Path)
    parser.add_argument("--runtime-base-site-packages", type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--without-state-backends", action="store_true")
    parser.add_argument("--local-owner-20q", action="store_true")
    parser.add_argument("--adviser-profile", type=Path)
    parser.add_argument("--adviser-private", type=Path)
    parser.add_argument("--adviser-publication", type=Path)
    parser.add_argument("--adviser-publication-sha256")
    parser.add_argument(
        "--adviser-bank",
        nargs=4,
        action="append",
        metavar=("PROFILE", "PRIVATE", "PUBLICATION", "SHA256"),
        help="Register one independently approved bank; repeat for other banks.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8769, type=int)
    args = parser.parse_args()
    if args.adviser_bank:
        if not args.local_owner_20q:
            parser.error("bank publications require the existing local owner policy")
        if any(
            value is not None
            for value in (
                args.adviser_profile,
                args.adviser_private,
                args.adviser_publication,
                args.adviser_publication_sha256,
            )
        ):
            parser.error("choose either an existing single bank or the publication collection")
    if args.adviser_publication is not None or args.adviser_publication_sha256 is not None:
        if not args.local_owner_20q:
            parser.error("publication is only supported for the local owner policy")
        if args.adviser_publication is None or args.adviser_publication_sha256 is None:
            parser.error("publication file and independently approved digest are both required")
    runtime_paths = [args.runtime_scripts, args.runtime_site_packages]
    if args.runtime_base_site_packages is not None:
        runtime_paths.append(args.runtime_base_site_packages)
    for path in runtime_paths:
        if not path.is_absolute() or not path.is_dir() or path.is_symlink():
            parser.error("runtime paths must be trusted absolute directories")

    sys.path.insert(0, str(ROOT))
    # ``python -I`` intentionally skips site initialization. Add the trusted
    # runtime site directory through site so platform-specific ``.pth`` files
    # (notably pywin32's Windows DLL bootstrap) are applied before MCP imports.
    site.addsitedir(str(args.runtime_site_packages))
    sys.path.insert(0, str(args.runtime_site_packages))
    if args.runtime_base_site_packages is not None:
        site.addsitedir(str(args.runtime_base_site_packages))
    sys.path.insert(0, str(args.runtime_scripts))
    env_file = args.env_file or ROOT / ".env"
    if args.env_file and (not env_file.is_absolute() or not env_file.is_file() or env_file.is_symlink()):
        parser.error("env file must be a trusted absolute file")
    try:
        from dotenv import load_dotenv

        if env_file.is_file() and not env_file.is_symlink():
            load_dotenv(env_file, override=False)
    except ImportError:
        pass

    if args.without_state_backends:
        os.environ.pop("SHAHAB_DATABASE_URL", None)
        os.environ.pop("SHAHAB_REDIS_URL", None)

    runtime = importlib.import_module("unified_local_runtime")
    from backend.app.core.config import AppEnvironment, get_settings
    from backend.app.main import create_app

    settings = get_settings()
    if settings.environment not in (AppEnvironment.LOCAL, AppEnvironment.TEST):
        parser.error("the local Adviser tunnel is disabled outside local and test environments")
    if not 1024 <= args.port <= 65535:
        parser.error("invalid port")

    import uvicorn

    adviser_read = None
    adviser_mcp_identity = None
    local_access = local_actor = local_token = None
    if args.local_owner_20q:
        if settings.environment is not AppEnvironment.LOCAL:
            parser.error("the local owner policy is available only in the local environment")
        if not args.adviser_bank and (args.adviser_profile is None or args.adviser_private is None):
            parser.error("local owner mode requires an existing bank profile and private session directory")
        from backend.app.accounts.access import AccountAccess, MockOtpProvider
        from backend.app.accounts.identity import AccountActor
        from backend.app.accounts.public_read import Route
        from backend.app.api.v1.account_access import access_service, authenticated_account, bearer_token
        from backend.app.api.v1.adviser import AdviserRead, LocalAdviserIdentity
        from backend.app.application.mcp_session import ReceiptV2

        specs = (
            [
                (Path(profile), Path(private), Path(publication), digest)
                for profile, private, publication, digest in args.adviser_bank
            ]
            if args.adviser_bank
            else [
                (args.adviser_profile, args.adviser_private, args.adviser_publication, args.adviser_publication_sha256)
            ]
        )
        actor_id = uuid4()
        tenant = uuid4()
        access = AccountAccess(MockOtpProvider())
        challenge = access.request_code("local-owner", "127.0.0.1")
        token = access.verify_code(challenge, "123456")
        access.bind_account(token, actor_id)
        actor = AccountActor(actor_id, "local-owner")
        receipts_path = ROOT / "outputs" / "adviser-live-receipts.jsonl"
        receipts_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_lock = threading.Lock()

        def audit(correlation: str, receipt: ReceiptV2) -> None:
            item = {
                "timestamp": datetime.now(UTC).isoformat(),
                "correlationId": correlation,
                "bank": receipt.bank,
                "profileDigest": receipt.profile_digest,
                "calls": receipt.calls,
                "requests": receipt.requests,
                "decodedBytes": receipt.decoded_bytes,
                "settled": receipt.settled,
                "completed": receipt.completed,
            }
            with receipt_lock, receipts_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(item, sort_keys=True) + "\n")
                stream.flush()

        from backend.app.api.v1.adviser import published_bindings
        from backend.app.application.tunnel_session import TraceTarget

        bindings = {}
        for spec in specs:
            profile_path, private, publication, publication_sha256 = spec
            if not profile_path.is_absolute() or not profile_path.is_file() or profile_path.is_symlink():
                parser.error("adviser profile must be an existing absolute regular file")
            profile_raw = profile_path.read_bytes()
            if not 0 < len(profile_raw) <= 1_000_000:
                parser.error("adviser profile size is invalid")
            profile = runtime.parse(profile_raw)
            if (
                not isinstance(profile, dict)
                or not isinstance(profile.get("bank_id"), str)
                or not isinstance(profile.get("official_domains"), list)
                or not profile["official_domains"]
                or not all(
                    isinstance(d, str) and d and not d.endswith((".test", ".invalid", ".localhost", ".example"))
                    for d in profile["official_domains"]
                )
                or not _profile_https(profile.get("base_url"), profile["official_domains"])
            ):
                parser.error("local owner policy requires an independently published HTTPS profile")
            if not private.is_absolute():
                parser.error("adviser private directory must be absolute")
            private.mkdir(parents=True, exist_ok=True)
            if private.is_symlink() or private.resolve(strict=True) != private:
                parser.error("adviser private directory must be a real directory")

            try:
                bank = _published_bank(runtime, profile_raw, profile, private, publication, publication_sha256)
            except (OSError, ValueError, KeyError, TypeError) as error:
                parser.error(f"adviser publication rejected: {type(error).__name__}")
            bank_id = profile["bank_id"]
            domain = bank_id + "-public"
            source_routes = profile.get("source_routes")
            if not isinstance(source_routes, dict):
                parser.error("published bank profile is missing source routes")
            from shahab_mcp_core.source import SourceClient

            destinations = sorted(
                {
                    SourceClient.canonical_url(url)
                    for values in source_routes.values()
                    if isinstance(values, list)
                    for url in values
                    if _profile_https(url, profile["official_domains"])
                }
            )
            if not destinations:
                parser.error("published bank profile has no trusted HTTPS source routes")
            if bank.read_contract is None:
                routes = frozenset(
                    Route(domain, bank_id, name, destination, (), "public-content", "public-read")
                    for name in runtime.SPECS
                    for destination in destinations
                )
            else:
                contract = runtime.parse(bank.read_contract)
                # Existing exact public-read POST action is published by the
                # authenticated C02 Backend, never supplied by a caller manifest.
                if bank.seed not in destinations:
                    parser.error("reviewed public-read seed is not published")
                selection = runtime.get.runner.selection(contract)
                routes = frozenset(
                    {
                        Route(
                            domain,
                            bank_id,
                            contract["operation"],
                            contract["steps"][-1]["url"],
                            tuple(sorted(selection.items())),
                            "public-content",
                            "public-read",
                        )
                    }
                )
            if bank_id in bindings or any(
                private.is_relative_to(row.private) or row.private.is_relative_to(private) for row in bindings.values()
            ):
                parser.error("bank publications must have distinct identities and private directories")
            policy = _c02_policy(bank, routes, actor_id, tenant, access.remaining(token), monotonic_ns(), domain)
            accepted = {route: 1 for route in routes}
            trace_name = (
                "adviser-agent-tool-trace-" + sha256(bank_id.encode()).hexdigest() + ".jsonl"
                if args.adviser_bank
                else "adviser-agent-tool-trace.jsonl"
            )
            trace_target = TraceTarget(
                ROOT / "outputs" / trace_name, bank_id, runtime.launcher, Path(__file__).resolve()
            )
            bindings[bank_id] = AdviserRead(policy, accepted, bank, runtime, private, audit, trace_target)
        try:
            checked = published_bindings(bindings)
        except (ValueError, KeyError, TypeError) as error:
            parser.error(f"adviser publication collection rejected: {type(error).__name__}")
        adviser_read = checked if args.adviser_bank else next(iter(checked.values()))
        local_access, local_actor, local_token = access, actor, token
        adviser_mcp_identity = LocalAdviserIdentity(access, actor, token)

    app = create_app(
        settings, adviser_read=adviser_read, adviser_runtime=runtime, adviser_mcp_identity=adviser_mcp_identity
    )
    if local_access is not None and local_actor is not None and local_token is not None:
        app.dependency_overrides[access_service] = lambda: local_access
        # Build a fresh request-scoped actor wrapper around the stable synthetic
        # owner identity. The UUID stays fixed so the trusted local policy remains
        # bound to the same owner; no interactive account authentication is needed.
        app.dependency_overrides[authenticated_account] = lambda: AccountActor(
            local_actor.account_id, local_actor.phone
        )
        app.dependency_overrides[bearer_token] = lambda: local_token
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--diagnostic-worker":
        raise SystemExit(_diagnostic_worker(int(sys.argv[2]), sys.argv[3], Path(sys.argv[4])))
    raise SystemExit(main())
