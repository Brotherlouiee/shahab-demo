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
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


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
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8769, type=int)
    args = parser.parse_args()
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
    local_access = local_actor = local_token = None
    if args.local_owner_20q:
        if settings.environment is not AppEnvironment.LOCAL:
            parser.error("the local owner policy is available only in the local environment")
        if args.adviser_profile is None or args.adviser_private is None:
            parser.error("local owner mode requires an existing bank profile and private session directory")
        from backend.app.accounts.access import AccountAccess, MockOtpProvider
        from backend.app.accounts.identity import AccountActor
        from backend.app.accounts.public_read import ReadPolicyV1, Route
        from backend.app.api.v1.account_access import access_service, authenticated_account, bearer_token
        from backend.app.api.v1.adviser import AdviserRead
        from backend.app.application.mcp_session import PublishedBank, ReceiptV2

        profile_path = args.adviser_profile
        if not profile_path.is_absolute() or not profile_path.is_file() or profile_path.is_symlink():
            parser.error("adviser profile must be an existing absolute regular file")
        profile_raw = profile_path.read_bytes()
        if not 0 < len(profile_raw) <= 1_000_000:
            parser.error("adviser profile size is invalid")
        profile = runtime.parse(profile_raw)
        if (
            not isinstance(profile, dict)
            or profile.get("bank_id") != "tourism"
            or profile.get("official_domains") != ["www.tourismbank.ir"]
            or not isinstance(profile.get("base_url"), str)
            or not profile["base_url"].startswith("https://www.tourismbank.ir/")
        ):
            parser.error("local owner policy requires the published Tourism Bank public profile")
        private = args.adviser_private
        if not private.is_absolute():
            parser.error("adviser private directory must be absolute")
        private.mkdir(parents=True, exist_ok=True)
        if private.is_symlink() or private.resolve(strict=True) != private:
            parser.error("adviser private directory must be a real directory")

        runner = runtime.get.runner
        candidate = runner.candidate
        artifact = {
            "version": candidate.VERSION,
            "wheel": sha256(candidate.WHEEL.read_bytes()).hexdigest(),
            "manifest": sha256(candidate.MANIFEST.read_bytes()).hexdigest(),
            "lock": sha256(candidate.LOCK.read_bytes()).hexdigest(),
        }
        code = runtime.code_pins()
        bank = PublishedBank(
            profile=profile_raw,
            profile_digest=sha256(profile_raw).hexdigest(),
            artifact=artifact,
            code=code,
            requests=200,
            decoded_bytes=100_000_000,
            seconds=60,
            calls=200,
        )
        bank_id = profile["bank_id"]
        domain = "tourism-public"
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
                if isinstance(url, str) and url.startswith("https://www.tourismbank.ir/")
            }
        )
        if not destinations:
            parser.error("published bank profile has no trusted HTTPS source routes")
        routes = frozenset(
            Route(domain, bank_id, name, destination, (), "public-content", "public-read")
            for name in runtime.SPECS
            for destination in destinations
        )
        now = monotonic_ns()
        expiry = now + 3_600_000_000_000
        actor_id = uuid4()
        policy = ReadPolicyV1(
            actor=actor_id,
            tenant=uuid4(),
            role="local-owner",
            plan="local-live-20q",
            purpose="adviser.public",
            revision="local-owner-20q-v1",
            routes=routes,
            execution_allowed=True,
            consent_until=expiry,
            authority_until=expiry,
            ttl_ns=60_000_000_000,
            requests=200,
            byte_limit=100_000_000,
            cost_limit=200,
            renewals=10,
            domain=domain,
            experience_mode="adviser",
            published=routes,
            live_need=routes,
            plan_entitled=True,
            source_permitted=True,
            mcp_binding=bank.binding(),
        )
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

        accepted = {route: 1 for route in routes}
        adviser_read = AdviserRead(policy, accepted, bank, runtime, private, audit)
        local_access, local_actor, local_token = access, actor, token

    app = create_app(settings, adviser_read=adviser_read, adviser_runtime=runtime)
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
    raise SystemExit(main())
