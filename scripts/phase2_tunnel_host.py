"""Run the Phase 2 Backend and its request-scoped MCP tunnel in one process."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import site
import sys
import tempfile
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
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


def _reviewed_read_code_pins(runner, contract):
    """One exact lock/native component inventory for both public read modes."""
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
    return {path.name: sha256(path.read_bytes()).hexdigest() for path in paths}


def _published_bank(
    runtime,
    profile_raw: bytes,
    profile: dict,
    private: Path,
    publication: Path | None,
    publication_sha256: str | None,
    *,
    owner_approval_ref: str | None = None,
):
    """Publish the actual evaluated C02 grant, never a self-approved digest."""
    from backend.app.accounts.public_read import c02_assessment_valid, c02_limits_valid, reviewed_request_policy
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
    # A dynamic approval may only be supplied after verification under the
    # owner-pinned management key. Legacy exact private pins remain supported.
    approval_ref = owner_approval_ref if owner_approval_ref is not None else _C02_APPROVALS.get(publication_sha256)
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
            or not contract.get("steps")
            or not all(step["method"] in {"GET", "HEAD", "OPTIONS", "POST"} for step in contract["steps"])
        ):
            raise ValueError("reviewed public read contract and seed required")
        runner.selection(contract)
        if bool(signing is not None) != any("provider" in step for step in contract["steps"]):
            raise ValueError("reviewed private signer binding required")
        if signing is not None and not isinstance(signing, dict):
            raise ValueError("invalid private signer binding")
        # Reuse the runner's exact existing lock and native helper identities;
        # a reviewed POST publication binds the entire affected composition.
        code.update(_reviewed_read_code_pins(runner, contract))
        paths = []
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
    if not c02_assessment_valid(assessment):
        raise ValueError("evaluated C02 assessment is required")
    limits = approved["limits"]
    if not c02_limits_valid(limits):
        raise ValueError("invalid evaluated C02 limits")
    request_policy = None
    if "c02_request_policy" in approved:
        # Only the independently signed management path may enable reuse.
        # Old C02 documents are never converted into reusable authorization.
        if owner_approval_ref is None:
            raise ValueError("reusable C02 policy requires a signed publication")
        request_policy = reviewed_request_policy(approved["c02_request_policy"], limits)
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
        request_policy=request_policy,
        publication_digest=publication_sha256 if request_policy is not None else None,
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


def _c02_policy(bank, routes, actor_id, tenant, authority_seconds, now, domain, *, publication_scope=False):
    """C02 grants are evaluated outside the transport; the actual account
    lifetime is a stricter independent control, never extended by publication."""
    from backend.app.accounts.public_read import ReadPolicyV1

    limits = bank.c02_limits
    if limits is None or not bank.c02_assessment_sha256 or authority_seconds <= 0:
        raise ValueError("evaluated C02 grant unavailable")
    if publication_scope and bank.request_policy is None:
        raise ValueError("explicit reusable publication required")
    seconds = authority_seconds if publication_scope else min(authority_seconds, limits["authority_seconds"])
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


def _issue_c02_request(bank, routes, actor_id, tenant, remaining, now, domain, question, correlation):
    """Issue fresh request-local C02 authority inside the signed publication."""
    from backend.app.accounts.public_read import evaluate_request_policy

    if bank.request_policy is None or bank.publication_digest is None:
        raise ValueError("reusable C02 policy unavailable")
    assessment, limits = evaluate_request_policy(bank.request_policy, question)
    # Bind this evaluation to exactly one submission, never the previous grant.
    digest = sha256(
        json.dumps(
            {
                "policy": sha256(bank.request_policy).hexdigest(),
                "publication": bank.binding(),
                "assessment": assessment,
                "question_sha256": sha256(question.encode()).hexdigest(),
                "correlation": correlation,
            },
            sort_keys=True,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    request = replace(
        bank,
        requests=limits["requests"],
        decoded_bytes=limits["decoded_bytes"],
        seconds=limits["seconds"],
        calls=limits["calls"],
        c02_limits=limits,
        c02_assessment_sha256=digest,
        publication_identity=bank.binding(),
    )
    return request, _c02_policy(request, routes, actor_id, tenant, remaining, now, domain)


def _trace_callback(bank_id, tool_trace_path):
    trace_lock = threading.Lock()

    def trace_tool(
        correlation: str, tool: str, arguments: dict[str, object], result: object, call_ordinal: int | None = None
    ) -> None:
        encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        item = {
            "traceType": (
                "agent_tool_rejection"
                if isinstance(result, dict) and result.get("traceOutcome") == "rejected_before_dispatch"
                else "agent_tool_call"
            ),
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
        if call_ordinal is not None and call_ordinal > 0:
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


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate management field")
        result[key] = value
    return result


def _management_bytes(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


class OwnerPublicationManager:
    """Refresh the existing publication collection, using only owner-signed snapshots.

    This is not a tool, HTTP management endpoint or a second profile registry.
    The public key is pinned by the owner at startup. Neither the registry
    file, profile nor C02 document can choose its own approval key.
    """

    def __init__(self, path, owner_key, prepare, prepare_discovery=None):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        if (
            not path.is_absolute()
            or path.parent.resolve(strict=True) != path.parent
            or path.parent.is_symlink()
            or not path.parent.is_dir()
            or not isinstance(owner_key, str)
            or len(owner_key) != 64
        ):
            raise ValueError("trusted management path and pinned owner key required")
        self.path = path
        self.key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(owner_key))
        self.prepare = prepare
        self.prepare_discovery = prepare_discovery
        self.revision = 0
        self.entries = {}
        self.retired = set()
        self.active_digests = set()
        self.accepted_hash = None
        self.last = None
        self.state_path = path.parent / (path.name + ".revision.json")
        if self.state_path.is_symlink():
            raise ValueError("untrusted publication state")
        if self.state_path.exists():
            state = json.loads(self.state_path.read_bytes(), object_pairs_hook=_unique_json)
            if set(state) != {"revision", "body_sha256", "active", "retired"}:
                raise ValueError("invalid publication state")
            self.revision = state["revision"]
            self.accepted_hash = state["body_sha256"]
            self.active_digests = set(state["active"])
            self.retired = set(state["retired"])
            if type(self.revision) is not int or self.revision < 1 or self.active_digests & self.retired:
                raise ValueError("invalid publication revision state")

    def _read(self, initial):
        from cryptography.exceptions import InvalidSignature

        if self.path.is_symlink() or self.path.resolve(strict=True) != self.path or not self.path.is_file():
            raise ValueError("invalid management file")
        with self.path.open("rb") as stream:
            raw = stream.read(1_000_001)
        if not 0 < len(raw) <= 1_000_000:
            raise ValueError("invalid management document size")
        checksum = sha256(raw).hexdigest()
        if checksum == self.last:
            return None
        self.last = checksum
        envelope = json.loads(raw, object_pairs_hook=_unique_json)
        if not isinstance(envelope, dict) or set(envelope) != {"body", "signature"}:
            raise ValueError("invalid management envelope")
        body = envelope["body"]
        try:
            self.key.verify(bytes.fromhex(envelope["signature"]), _management_bytes(body))
        except (InvalidSignature, ValueError, TypeError) as error:
            raise ValueError("owner signature rejected") from error
        if (
            not isinstance(body, dict)
            or set(body)
            not in (
                {"version", "purpose", "revision", "banks"},
                {"version", "purpose", "revision", "banks", "discovery_scopes"},
            )
            or (
                "discovery_scopes" in body
                and (self.prepare_discovery is None or not isinstance(body["discovery_scopes"], list))
            )
            or type(body["version"]) is not int
            or body["version"] != 1
            or body["purpose"] != "shahab-local-owner-publications"
            or type(body["revision"]) is not int
            or body["revision"] < self.revision
            or (
                body["revision"] == self.revision
                and (not initial or sha256(_management_bytes(body)).hexdigest() != self.accepted_hash)
            )
            or not isinstance(body["banks"], list)
        ):
            raise ValueError("invalid or stale management revision")
        return body

    def _save_revision(self, revision, body_hash, active, retired):
        payload = _management_bytes(
            {"revision": revision, "body_sha256": body_hash, "active": sorted(active), "retired": sorted(retired)}
        )
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=".publication-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.state_path)
        finally:
            if temp is not None and temp.exists():
                temp.unlink()

    def refresh(self, *, initial=False):
        from backend.app.api.v1.adviser import published_bindings

        try:
            body = self._read(initial)
            if body is None:
                return None
            entries = {}
            bindings = {}
            for row in body["banks"]:
                if (
                    not isinstance(row, dict)
                    or set(row)
                    != {"profile", "private", "publication", "sha256", "approval_ref", "approved_at", "expires_at"}
                    or not all(isinstance(value, str) and value for value in row.values())
                ):
                    raise ValueError("invalid publication reference")
                digest = row["sha256"]
                if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                    raise ValueError("invalid publication digest")
                if digest in entries or digest in self.retired:
                    raise ValueError("duplicate or retired C02 publication")
                existing = self.entries.get(digest)
                if existing is not None:
                    if existing[0] != row:
                        raise ValueError("existing C02 identity changed")
                    _, bank_id, binding = existing
                else:
                    approved_at = datetime.fromisoformat(row["approved_at"])
                    expires_at = datetime.fromisoformat(row["expires_at"])
                    if approved_at.utcoffset() is None or expires_at.utcoffset() is None:
                        raise ValueError("publication timestamps require timezone")
                    claim = self.path.parent / ("c02-claimed-" + digest)
                    # No grant is recreated when a prior process has claimed it.
                    if claim.exists() or claim.is_symlink():
                        raise ValueError("C02 publication already claimed")
                    profile, private, publication = (
                        Path(row[field]) for field in ("profile", "private", "publication")
                    )
                    bank_id, binding = self.prepare(
                        (profile, private, publication, digest),
                        row["approval_ref"],
                        approved_at,
                        expires_at,
                        claim,
                    )
                if bank_id in bindings:
                    raise ValueError("duplicate bank identity")
                entries[digest] = (row, bank_id, binding)
                bindings[bank_id] = binding
            # Discovery authority is signed in the same envelope but is not a
            # published bank profile. Its identity is the entire signed scope.
            for row in body.get("discovery_scopes", []):
                if not isinstance(row, dict):
                    raise ValueError("invalid discovery scope")
                digest = sha256(_management_bytes(row)).hexdigest()
                if digest in entries or digest in self.retired:
                    raise ValueError("duplicate or retired discovery scope")
                existing = self.entries.get(digest)
                if existing is not None:
                    if existing[0] != row:
                        raise ValueError("discovery scope identity changed")
                    _, bank_id, binding = existing
                else:
                    bank_id, binding = self.prepare_discovery(row, digest)
                if bank_id in bindings:
                    raise ValueError("duplicate bank or discovery identity")
                entries[digest] = (row, bank_id, binding)
                bindings[bank_id] = binding
            # Validate the entire candidate before publishing any portion.
            checked = published_bindings(bindings)
            retired = self.retired | (self.active_digests - entries.keys())
            body_hash = sha256(_management_bytes(body)).hexdigest()
            self._save_revision(body["revision"], body_hash, set(entries), retired)
            self.retired = retired
            self.active_digests = set(entries)
            self.entries = entries
            self.revision = body["revision"]
            self.accepted_hash = body_hash
            return checked
        except Exception as error:
            if initial:
                raise
            # Invalid updates leave the last independently approved snapshot
            # intact. Do not log paths, profile data, signatures or credentials.
            print(f"ADVISER_PUBLICATION_UPDATE_REJECTED {type(error).__name__}", file=sys.stderr)
            return None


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
    parser.add_argument("--adviser-registry", type=Path, help="Owner-signed publication roster, read while running.")
    parser.add_argument("--adviser-registry-owner-key", help="Pinned Ed25519 public key (64 hex characters).")
    parser.add_argument("--ordinary-browser-docker", type=Path, help="Trusted Linux host Docker executable.")
    parser.add_argument("--ordinary-browser-seccomp", type=Path, help="Exact pinned Chromium seccomp file.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8769, type=int)
    args = parser.parse_args()
    if (args.ordinary_browser_docker is None) != (args.ordinary_browser_seccomp is None):
        parser.error("both trusted ordinary-browser launcher paths are required")
    if args.ordinary_browser_docker is not None and args.adviser_registry is None:
        parser.error("ordinary-browser requires an owner-signed publication registry")
    if (args.adviser_registry is None) != (args.adviser_registry_owner_key is None):
        parser.error("registry and pinned owner public key are both required")
    if args.adviser_registry is not None and (
        not args.local_owner_20q
        or args.adviser_bank
        or any(
            value is not None
            for value in (
                args.adviser_profile,
                args.adviser_private,
                args.adviser_publication,
                args.adviser_publication_sha256,
            )
        )
    ):
        parser.error("use one local owner publication source")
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
    if args.ordinary_browser_docker is not None:
        from backend.app.application.ordinary_browser_orchestration import TrustedInitialBrowserOrchestrator

        runtime.ordinary_browser_orchestrator = TrustedInitialBrowserOrchestrator(
            docker_path=args.ordinary_browser_docker, seccomp_path=args.ordinary_browser_seccomp
        )
    from backend.app.core.config import AppEnvironment, get_settings
    from backend.app.main import create_app

    settings = get_settings()
    if settings.environment not in (AppEnvironment.LOCAL, AppEnvironment.TEST):
        parser.error("the local Adviser tunnel is disabled outside local and test environments")
    if not 1024 <= args.port <= 65535:
        parser.error("invalid port")

    import uvicorn

    adviser_read = None
    adviser_refresh = None
    adviser_mcp_identity = None
    local_access = local_actor = local_token = None
    if args.local_owner_20q:
        if settings.environment is not AppEnvironment.LOCAL:
            parser.error("the local owner policy is available only in the local environment")
        if (
            not args.adviser_bank
            and args.adviser_registry is None
            and (args.adviser_profile is None or args.adviser_private is None)
        ):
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
            if receipt.publication_identity is not None:
                item.update(
                    sessionId=receipt.session.hex,
                    publicationIdentity=receipt.publication_identity,
                    c02AssessmentSha256=receipt.c02_assessment_sha256,
                    c02Budget=dict(receipt.c02_budget or {}),
                )
            with receipt_lock, receipts_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(item, sort_keys=True) + "\n")
                stream.flush()

        from backend.app.api.v1.adviser import published_bindings
        from backend.app.application.tunnel_session import TraceTarget

        def prepare_binding(spec, owner_ref=None, approved_at=None, expires_at=None, claim=None):
            profile_path, private, publication, publication_sha256 = spec
            if not profile_path.is_absolute() or not profile_path.is_file() or profile_path.is_symlink():
                raise ValueError("adviser profile must be an existing absolute regular file")
            profile_raw = profile_path.read_bytes()
            if not 0 < len(profile_raw) <= 1_000_000:
                raise ValueError("adviser profile size is invalid")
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
                raise ValueError("local owner policy requires an independently published HTTPS profile")
            if not private.is_absolute():
                raise ValueError("adviser private directory must be absolute")
            if owner_ref is None:
                private.mkdir(parents=True, exist_ok=True)
            elif not private.is_dir() or profile_path.resolve(strict=True) != profile_path:
                raise ValueError("managed publication requires existing trusted paths")
            if private.is_symlink() or private.resolve(strict=True) != private:
                raise ValueError("adviser private directory must be a real directory")

            if owner_ref is not None:
                from shahab_mcp_core.profile import BankProfile

                BankProfile.model_validate(profile)
            bank = _published_bank(
                runtime,
                profile_raw,
                profile,
                private,
                publication,
                publication_sha256,
                owner_approval_ref=owner_ref,
            )
            bank_id = profile["bank_id"]
            domain = bank_id + "-public"
            source_routes = profile.get("source_routes")
            if not isinstance(source_routes, dict):
                raise ValueError("published bank profile is missing source routes")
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
                raise ValueError("published bank profile has no trusted HTTPS source routes")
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
                    raise ValueError("reviewed public-read seed is not published")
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
            remaining = access.remaining(token)
            if owner_ref is not None:
                if approved_at is None or expires_at is None or claim is None:
                    raise ValueError("missing owner authority metadata")
                now = datetime.now(UTC)
                if (
                    approved_at > now
                    or expires_at <= now
                    or (
                        bank.request_policy is None
                        and expires_at > approved_at + timedelta(seconds=bank.c02_limits["authority_seconds"])
                    )
                ):
                    raise ValueError("invalid or expired owner publication")
                remaining = min(remaining, int((expires_at - now).total_seconds()))
            policy = _c02_policy(
                bank,
                routes,
                actor_id,
                tenant,
                remaining,
                monotonic_ns(),
                domain,
                publication_scope=bank.request_policy is not None,
            )
            issue_request = None
            if bank.request_policy is not None:
                # The verified publication's expiry is independent of every
                # request-specific C02 duration. Account expiry still applies.
                def issue_request(question, correlation):
                    current = monotonic_ns()
                    left = (min(policy.authority_until, policy.consent_until) - current) // 1_000_000_000
                    return _issue_c02_request(
                        bank,
                        routes,
                        actor_id,
                        tenant,
                        min(left, access.remaining(token)),
                        current,
                        domain,
                        question,
                        correlation,
                    )

            accepted = {route: 1 for route in routes}
            trace_name = (
                "adviser-agent-tool-trace-" + sha256(bank_id.encode()).hexdigest() + ".jsonl"
                if args.adviser_bank or args.adviser_registry
                else "adviser-agent-tool-trace.jsonl"
            )
            trace_target = TraceTarget(
                ROOT / "outputs" / trace_name, bank_id, runtime.launcher, Path(__file__).resolve()
            )
            return bank_id, AdviserRead(
                policy,
                accepted,
                bank,
                runtime,
                private,
                audit,
                trace_target,
                claim if bank.request_policy is None else None,
                issue_request,
            )

        def prepare_discovery(row, digest):
            """Construct a request-only neutral SiteProfile from signed source identity.
            No profile file or publication is registered for this bank.
            """
            from shahab_mcp_core.profile import RuntimeConfig, SiteProfile
            from shahab_mcp_core.source import SourceClient

            from backend.app.accounts.public_read import c02_assessment_valid, c02_limits_valid, reviewed_request_policy
            from backend.app.application.mcp_session import PublishedBank

            fields = {
                "site_id",
                "site_name",
                "aliases",
                "entry_url",
                "domains",
                "private",
                "approved_at",
                "expires_at",
                "approval_ref",
                "assessment",
                "limits",
                "request_policy",
                "artifact",
                "code",
                "backend_app_sha256",
                "transport_timeout_seconds",
                "connect_timeout_seconds",
            }
            if (
                set(row)
                - {
                    "bank_profile_candidate",
                    "tls_trust_store",
                    "reviewed_display_selectors",
                    "public_search_contracts",
                    "public_ocr",
                    "ordinary_browser",
                    "public_referrer_pairs",
                }
                not in (
                    fields,
                    fields | {"reviewed_api_gets"},
                    fields | {"reviewed_post"},
                    fields | {"reviewed_configured_gets"},
                    fields | {"reviewed_api_gets", "reviewed_configured_gets"},
                    fields | {"browser_render"},
                    fields | {"browser_render", "reviewed_api_gets"},
                    fields | {"browser_render", "reviewed_configured_gets"},
                    fields | {"browser_render", "reviewed_api_gets", "reviewed_configured_gets"},
                )
                or (
                    "bank_profile_candidate" in row
                    and (row["bank_profile_candidate"] is not True or row.get("reviewed_post") is not None)
                )
                or row.get("tls_trust_store", "certifi") not in ("certifi", "platform")
                or not isinstance(row.get("reviewed_display_selectors", []), list)
                or not isinstance(row.get("public_search_contracts", {}), dict)
                or not isinstance(row.get("public_referrer_pairs", []), list)
                or (row.get("public_ocr") is not None and not isinstance(row.get("public_ocr"), dict))
                or (row.get("ordinary_browser") is not None and not isinstance(row.get("ordinary_browser"), dict))
                or (
                    (
                        row.get("tls_trust_store", "certifi") != "certifi"
                        or row.get("reviewed_display_selectors")
                        or row.get("public_search_contracts")
                        or row.get("public_ocr") is not None
                        or row.get("ordinary_browser") is not None
                        or row.get("public_referrer_pairs")
                    )
                    and row.get("reviewed_post") is not None
                )
                or not isinstance(row["approval_ref"], str)
                or not row["approval_ref"].strip()
            ):
                raise ValueError("invalid signed discovery authority")
            limits = row["limits"]
            if not c02_limits_valid(limits) or not c02_assessment_valid(row["assessment"]):
                raise ValueError("invalid evaluated discovery read policy")
            request_policy = reviewed_request_policy(row["request_policy"], limits)
            domains = row["domains"]
            aliases = row["aliases"]
            if (
                not isinstance(domains, list)
                or not domains
                or any(
                    not isinstance(d, str) or d.endswith((".test", ".invalid", ".localhost", ".example"))
                    for d in domains
                )
                or not isinstance(aliases, list)
                or not aliases
                or any(not isinstance(a, str) or not a.strip() for a in aliases)
                or not _profile_https(row["entry_url"], domains)
            ):
                raise ValueError("invalid official site identity")
            root = SourceClient.canonical_url(row["entry_url"])
            if root != row["entry_url"]:
                raise ValueError("noncanonical discovery entry")
            from shahab_mcp_core.discovery import _safe_observation

            reviewed_api_gets = row.get("reviewed_api_gets", [])
            if (
                not isinstance(reviewed_api_gets, list)
                or any(
                    not isinstance(u, str) or _safe_observation(u, root, set(domains)) != (u, True)
                    for u in reviewed_api_gets
                )
                or len(set(reviewed_api_gets)) != len(reviewed_api_gets)
            ):
                raise ValueError("invalid exact reviewed public GET contract")
            from shahab_mcp_core.discovery_config import validate_configured_gets

            configured_gets = validate_configured_gets(row.get("reviewed_configured_gets", []), root, set(domains))
            private = Path(row["private"])
            if (
                not private.is_absolute()
                or not private.is_dir()
                or private.is_symlink()
                or private.resolve(strict=True) != private
            ):
                raise ValueError("invalid private discovery session directory")
            now = datetime.now(UTC)
            approved = datetime.fromisoformat(row["approved_at"])
            expires = datetime.fromisoformat(row["expires_at"])
            if approved.utcoffset() is None or expires.utcoffset() is None or approved > now or expires <= now:
                raise ValueError("invalid discovery authority lifetime")
            from shahab_mcp_core.browser_render import validate_browser_policy

            browser = validate_browser_policy(row.get("browser_render"), root, set(domains))
            if browser is not None and (
                datetime.fromisoformat(browser["approved_at"]) != approved
                or datetime.fromisoformat(browser["expires_at"]) != expires
                or row.get("reviewed_post") is not None
            ):
                raise ValueError("browser_scope_lifetime_or_effect_mismatch")
            from shahab_mcp_core.ordinary_browser_policy import validate_ordinary_browser_policy

            ordinary_browser = validate_ordinary_browser_policy(row.get("ordinary_browser"), root, set(domains))
            if ordinary_browser is not None:
                if (
                    datetime.fromisoformat(ordinary_browser["approved_at"]) != approved
                    or datetime.fromisoformat(ordinary_browser["expires_at"]) != expires
                    or row.get("reviewed_post") is not None
                ):
                    raise ValueError("ordinary_browser_scope_lifetime_or_effect_mismatch")
                # No ordinary GET, OCR, semantic search or render-page
                # fallback. First document only until same-context navigation
                # and its separate per-link acceptance are implemented.
                from backend.app.application.ordinary_browser_orchestration import TrustedInitialBrowserOrchestrator

                runner = getattr(runtime, "ordinary_browser_orchestrator", None)
                if type(runner) is not TrustedInitialBrowserOrchestrator:
                    raise ValueError("ordinary_browser_provider_unavailable")
                if (
                    browser is not None
                    or reviewed_api_gets
                    or configured_gets
                    or row.get("bank_profile_candidate")
                    or row.get("public_search_contracts")
                    or row.get("public_ocr") is not None
                    or row.get("public_referrer_pairs")
                    or row.get("reviewed_display_selectors")
                    or row.get("tls_trust_store", "certifi") != "certifi"
                ):
                    raise ValueError("ordinary_browser_scope_mixed_modes")
            candidate = runtime.get.runner.candidate
            artifact = {
                "version": candidate.VERSION,
                "wheel": sha256(candidate.WHEEL.read_bytes()).hexdigest(),
                "manifest": sha256(candidate.MANIFEST.read_bytes()).hexdigest(),
                "lock": sha256(candidate.LOCK.read_bytes()).hexdigest(),
            }
            code = runtime.code_pins()
            if row["artifact"] != artifact or row["backend_app_sha256"] != _backend_app_digest():
                raise ValueError("discovery scope deployment identity mismatch")
            runtime.get.runner.verify(**artifact)
            if ordinary_browser is not None:
                runner.preflight(ordinary_browser)
            cfg = RuntimeConfig(
                cache_ttl_seconds=0,
                max_response_bytes=limits["per_response_bytes"],
                max_redirects=limits["max_redirects"],
                timeout_seconds=row["transport_timeout_seconds"],
                connect_timeout_seconds=row["connect_timeout_seconds"],
            )
            if cfg.timeout_seconds >= limits["generation_seconds"] or cfg.connect_timeout_seconds > cfg.timeout_seconds:
                raise ValueError("invalid existing transport deadline relationship")
            reviewed_post = row.get("reviewed_post")
            post_rule = None
            seed = None
            if reviewed_post is not None:
                from shahab_mcp_core.read_flow import validate_rule

                if not isinstance(reviewed_post, dict) or set(reviewed_post) != {"seed", "contract"}:
                    raise ValueError("invalid transient public POST review")
                seed = reviewed_post["seed"]
                post_rule = reviewed_post["contract"]
                if (
                    not isinstance(seed, str)
                    or _safe_observation(seed, root, set(domains)) != (seed, True)
                    or not isinstance(post_rule, dict)
                    or post_rule.get("effect") != "public_read_only"
                    or not isinstance(post_rule.get("evidence"), str)
                    or not post_rule["evidence"].strip()
                    or post_rule["evidence"] == "synthetic-search-reviewed"
                    or not post_rule.get("steps")
                    or post_rule["steps"][-1].get("method") != "POST"
                ):
                    raise ValueError("unreviewed or out-of-scope transient public POST")
                rule_expires = datetime.fromisoformat(post_rule["expires"])
                if rule_expires.utcoffset() is None or rule_expires != expires:
                    raise ValueError("transient read lifetime must match signed scope")
                validate_rule(post_rule, domains, limits["per_response_bytes"])
                runtime.get.runner.selection(post_rule)
                code.update(_reviewed_read_code_pins(runtime.get.runner, post_rule))
            if row["code"] != code:
                raise ValueError("discovery scope code identity mismatch")
            profile = SiteProfile(
                site_id=row["site_id"],
                site_name=row["site_name"],
                base_url=root,
                official_domains=domains,
                runtime=cfg,
                source_routes={"public_form": [seed]} if post_rule is not None else {},
                read_contracts={post_rule["operation"]: post_rule["contract"]} if post_rule is not None else {},
                configured_gets=configured_gets,
                browser_render=browser,
                ordinary_browser=ordinary_browser,
                bank_profile_candidate=row.get("bank_profile_candidate", False),
                tls_trust_store=row.get("tls_trust_store", "certifi"),
                reviewed_display_selectors=row.get("reviewed_display_selectors", []),
                public_search_contracts=row.get("public_search_contracts", {}),
                public_ocr=row.get("public_ocr"),
                public_referrer_pairs=row.get("public_referrer_pairs", []),
            )
            raw = _management_bytes(profile.model_dump(mode="json"))
            assessment = sha256(_management_bytes(row["assessment"])).hexdigest()
            bank = PublishedBank(
                profile=raw,
                profile_digest=sha256(raw).hexdigest(),
                artifact=artifact,
                code=code,
                requests=limits["requests"],
                decoded_bytes=limits["decoded_bytes"],
                seconds=limits["seconds"],
                calls=limits["calls"],
                c02_limits=dict(limits),
                c02_assessment_sha256=assessment,
                request_policy=request_policy,
                publication_digest=digest,
                read_contract=_management_bytes(post_rule) if post_rule is not None else None,
                seed=seed,
                discovery_scope=(
                    {"root": root, "mode": "reviewed_public_post", "seed": seed}
                    if post_rule is not None
                    else {
                        "root": root,
                        "mode": "observed_public_get",
                        **({"reviewed_api_gets": reviewed_api_gets} if reviewed_api_gets else {}),
                        **({"reviewed_configured_gets": configured_gets} if configured_gets else {}),
                        **({"browser_render": browser} if browser is not None else {}),
                        **({"ordinary_browser": ordinary_browser} if ordinary_browser is not None else {}),
                        **({"bank_profile_candidate": True} if profile.bank_profile_candidate else {}),
                        **(
                            {"public_search_contracts": profile.public_search_contracts}
                            if profile.public_search_contracts
                            else {}
                        ),
                        **({"public_ocr": profile.public_ocr} if profile.public_ocr is not None else {}),
                        **(
                            {"public_referrer_pairs": profile.public_referrer_pairs}
                            if profile.public_referrer_pairs
                            else {}
                        ),
                        **(
                            {"tls_trust_store": profile.tls_trust_store} if profile.tls_trust_store != "certifi" else {}
                        ),
                        **(
                            {"reviewed_display_selectors": profile.reviewed_display_selectors}
                            if profile.reviewed_display_selectors
                            else {}
                        ),
                    }
                ),
            )
            bank_id = profile.site_id
            domain = bank_id + "-public"
            if post_rule is None:
                routes = frozenset(
                    Route(domain, bank_id, name, root, (), "public-content", "public-read")
                    for name in (("open_site",) if ordinary_browser is not None else runtime.discovery_specs(profile))
                )
            else:
                selection = runtime.get.runner.selection(post_rule)
                routes = frozenset(
                    {
                        Route(
                            domain,
                            bank_id,
                            post_rule["operation"],
                            post_rule["steps"][-1]["url"],
                            tuple(sorted(selection.items())),
                            "public-content",
                            "public-read",
                        )
                    }
                )
            remaining = min(access.remaining(token), int((expires - now).total_seconds()))
            policy = _c02_policy(
                bank, routes, actor_id, tenant, remaining, monotonic_ns(), domain, publication_scope=True
            )

            def issue_request(question, correlation):
                current = monotonic_ns()
                left = (min(policy.authority_until, policy.consent_until) - current) // 1_000_000_000
                return _issue_c02_request(
                    bank,
                    routes,
                    actor_id,
                    tenant,
                    min(left, access.remaining(token)),
                    current,
                    domain,
                    question,
                    correlation,
                )

            trace = TraceTarget(
                ROOT / "outputs" / ("adviser-agent-tool-trace-" + sha256(bank_id.encode()).hexdigest() + ".jsonl"),
                bank_id,
                runtime.launcher,
                Path(__file__).resolve(),
            )
            return bank_id, AdviserRead(
                policy,
                {r: 1 for r in routes},
                bank,
                runtime,
                private,
                audit,
                trace,
                None,
                issue_request,
                tuple(dict.fromkeys([profile.site_name, root, *aliases])),
            )

        try:
            if args.adviser_registry is not None:
                manager = OwnerPublicationManager(
                    args.adviser_registry, args.adviser_registry_owner_key, prepare_binding, prepare_discovery
                )
                checked = manager.refresh(initial=True)
                adviser_refresh = manager.refresh
                adviser_read = checked
            else:
                bindings = {}
                for spec in specs:
                    bank_id, binding = prepare_binding(spec)
                    if bank_id in bindings:
                        raise ValueError("duplicate bank publication")
                    bindings[bank_id] = binding
                checked = published_bindings(bindings)
                adviser_read = checked if args.adviser_bank else next(iter(checked.values()))
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.error(f"adviser publication rejected: {type(error).__name__}")
        local_access, local_actor, local_token = access, actor, token
        adviser_mcp_identity = LocalAdviserIdentity(access, actor, token)

    app = create_app(
        settings,
        adviser_read=adviser_read,
        adviser_runtime=runtime,
        adviser_mcp_identity=adviser_mcp_identity,
        adviser_refresh=adviser_refresh,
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
