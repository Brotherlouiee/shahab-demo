"""Offline contracts for the existing C02/SessionV2 ingress; not live acceptance."""

import json
import tempfile
import time
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from backend.app.accounts.identity import AccountActor
from backend.app.accounts.public_read import Route
from backend.app.api.v1.adviser import (
    AdviserRead,
    LocalAdviserIdentity,
    available_banks,
    available_discovery,
    published_bindings,
    select_adviser_read,
)
from backend.app.application.mcp_session import PublishedBank
from backend.tests.test_public_read import PublicRead


class DiscoveryIngressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.auth = PublicRead()
        self.auth.setUp()
        self.identity = LocalAdviserIdentity(
            self.auth.access, AccountActor(self.auth.actor, "fixture"), self.auth.token
        )
        self.runtime = object()

    def binding(self, site="fixture_site", aliases=("���? �����", "https://example.test/")):
        route = Route(site + "-public", site, "open_site", "https://example.test/", (), "public-content", "public-read")
        profile = json.dumps(
            {
                "site_id": site,
                "site_name": "���? �����",
                "official_domains": ["example.test"],
                "base_url": "https://example.test/",
                "runtime": {},
            }
        ).encode()
        bank = PublishedBank(
            profile,
            sha256(profile).hexdigest(),
            {},
            {},
            12,
            10000000,
            30,
            12,
            request_policy=b"{}",
            publication_digest="a" * 64,
            discovery_scope={"root": "https://example.test/", "mode": "observed_public_get"},
        )
        now = time.monotonic_ns()
        policy = replace(
            self.auth.policy,
            routes=frozenset({route}),
            published=frozenset({route}),
            live_need=frozenset({route}),
            actor=self.auth.actor,
            domain=route.domain,
            authority_until=now + 100_000_000_000,
            consent_until=now + 100_000_000_000,
            mcp_binding=bank.binding(),
        )
        return AdviserRead(
            policy,
            {route: 1},
            bank,
            self.runtime,
            self.root / site,
            lambda *_: None,
            issue_request=lambda *_: None,
            discovery_aliases=aliases,
        )

    def test_name_and_url_select_only_exact_signed_scope(self):
        row = self.binding()
        checked = published_bindings({"fixture_site": row})
        self.assertIs(select_adviser_read(checked, "���? �����"), row)
        self.assertIs(select_adviser_read(checked, "���� �����"), row)
        self.assertIs(select_adviser_read(checked, "https://example.test/"), row)
        self.assertIsNone(select_adviser_read(checked, "https://example.test/guessed"))
        self.assertIsNone(select_adviser_read(checked, "���? �??�"))
        app = SimpleNamespace(state=SimpleNamespace(adviser_read=checked, adviser_mcp_identity=self.identity))
        self.assertEqual(available_banks(app, self.identity), [])
        scope = available_discovery(app, self.identity)
        self.assertEqual(len(scope), 1)
        self.assertFalse(scope[0]["operational_bank_profile"])
        self.assertEqual(scope[0]["tools"], ["open_site"])
        expired = replace(row, policy=replace(row.policy, authority_until=time.monotonic_ns() - 1))
        app.state.adviser_read = {"fixture_site": expired}
        self.assertEqual(available_discovery(app, self.identity), [])

    def test_public_read_modes_share_exact_native_and_lock_pins(self):
        from scripts.phase2_tunnel_host import _reviewed_read_code_pins

        names = (
            "requirements-post-optional-v2.lock",
            "requirements-post-formats.lock",
            "resource_runtime.py",
            "resource_gate.py",
            "resource_verify.py",
            "resource_reconcile.py",
        )
        for name in names:
            (self.root / name).write_bytes(name.encode())
        runner = SimpleNamespace(HERE=self.root / "run_post_candidate.py", legacy_lock=lambda rule: None)
        self.assertEqual(_reviewed_read_code_pins(runner, {}), {})
        pins = _reviewed_read_code_pins(runner, {"resources": {}, "resource_policy_v1": {}})
        self.assertEqual(pins, {name: sha256(name.encode()).hexdigest() for name in names})

    def test_exact_post_discovery_scope_is_not_operational_bank(self):
        row = self.binding()
        bank = replace(
            row.bank,
            read_contract=b'{"operation":"branches"}',
            seed="https://example.test/branches",
            discovery_scope={
                "root": "https://example.test/",
                "mode": "reviewed_public_post",
                "seed": "https://example.test/branches",
            },
        )
        route = Route(
            "fixture_site-public",
            "fixture_site",
            "branches",
            "https://example.test/branches",
            (),
            "public-content",
            "public-read",
        )
        row = replace(
            row,
            bank=bank,
            accepted={route: 1},
            policy=replace(
                row.policy,
                mcp_binding=bank.binding(),
                routes=frozenset({route}),
                published=frozenset({route}),
                live_need=frozenset({route}),
            ),
        )
        checked = published_bindings({"fixture_site": row})
        app = SimpleNamespace(state=SimpleNamespace(adviser_read=checked, adviser_mcp_identity=self.identity))
        self.assertEqual(available_banks(app, self.identity), [])
        self.assertEqual(available_discovery(app, self.identity)[0]["mode"], "post")
        self.assertFalse(available_discovery(app, self.identity)[0]["operational_bank_profile"])

    def test_ambiguous_names_rejected_instead_of_wrong_bank(self):
        with self.assertRaises(ValueError):
            published_bindings({"fixture_site": self.binding(), "another_site": self.binding("another_site")})

    def test_owner_signed_scope_separate_from_bank_publication(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        from scripts.phase2_tunnel_host import OwnerPublicationManager, _management_bytes

        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        path = self.root / "registry.json"
        row = {"site_id": "fixture_site", "authority": "offline test"}
        body = {
            "version": 1,
            "purpose": "shahab-local-owner-publications",
            "revision": 1,
            "banks": [],
            "discovery_scopes": [row],
        }
        path.write_bytes(_management_bytes(dict(body=body, signature=key.sign(_management_bytes(body)).hex())))
        manager = OwnerPublicationManager(
            path,
            public,
            lambda *_: self.fail("bank publication invoked"),
            lambda scope, digest: ("fixture_site", self.binding()),
        )
        result = manager.refresh(initial=True)
        self.assertEqual(set(result), {"fixture_site"})
        self.assertIsNotNone(result["fixture_site"].bank.discovery_scope)
        # Removal in a newer correctly signed envelope fences the old scope.
        body.update(revision=2, discovery_scopes=[])
        path.write_bytes(_management_bytes(dict(body=body, signature=key.sign(_management_bytes(body)).hex())))
        self.assertEqual(manager.refresh(), {})
        body.update(revision=3, discovery_scopes=[row])
        path.write_bytes(_management_bytes(dict(body=body, signature=key.sign(_management_bytes(body)).hex())))
        self.assertIsNone(manager.refresh())


class DiscoveryGenerationCheckpointTests(unittest.TestCase):
    def test_same_session_transfer_keeps_provenance_not_budget(self):
        from datetime import UTC, datetime

        from shahab_mcp_core.profile import LoadedSiteProfile, RuntimeConfig, SiteProfile
        from shahab_mcp_core.registry import PublicRegistry

        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            first, second = root / "first", root / "second"
            first.mkdir()
            second.mkdir()
            url = "https://example.test/"
            profile = SiteProfile(
                site_id="fixture_site",
                site_name="Fixture",
                official_domains=["example.test"],
                base_url=url,
                runtime=RuntimeConfig(evidence_dir="evidence", state_dir="state"),
            )
            loaded = LoadedSiteProfile(profile, first / "bank.json", first)
            raw = b"<a href='/real'>real</a>"
            digest = sha256(raw).hexdigest()
            stamp = datetime.now(UTC)
            obs = {
                "url": url,
                "requested_url": url,
                "sha256": digest,
                "observed_at": stamp.isoformat(),
                "response_bytes": len(raw),
                "bank_id": "fixture_site",
                "method": "GET",
            }
            registry = PublicRegistry(loaded)
            row = registry.put(
                "pages",
                "page",
                "https://example.test/real",
                {
                    "source_url": url,
                    "source_sha256": digest,
                    "observed_at": stamp.isoformat(),
                    "evidence_status": "observed_link",
                },
                "page_id",
            )
            raw_dir = first / "evidence" / "raw"
            raw_dir.mkdir(parents=True)
            (raw_dir / (digest + ".body")).write_bytes(raw)
            (raw_dir / (digest + ".json")).write_text(json.dumps({"observations": [obs]}), encoding="utf-8")
            audit = first / "audit.jsonl"
            audit.write_text(
                "\n".join(
                    json.dumps(e)
                    for e in [
                        {
                            "event": "reserved",
                            "index": 1,
                            "destination": sha256(url.encode()).hexdigest(),
                            "timestamp": stamp.timestamp() - 0.1,
                        },
                        {
                            "event": "settled",
                            "index": 1,
                            "outcome": "response",
                            "count": len(raw),
                            "timestamp": stamp.timestamp() + 0.1,
                        },
                    ]
                ),
                encoding="utf-8",
            )
            scope = SimpleNamespace()
            bank = SimpleNamespace(discovery_scope={"root": url}, read_contract=None)
            runtime = SimpleNamespace(parse=json.loads)
            session = SessionV2(scope, {}, bank, runtime, root, lambda _: None)
            old_run = session.identifier.hex
            session.folder = first
            session.host = SimpleNamespace(
                loaded=loaded,
                p={"bank_id": "fixture_site"},
                active={},
                reserved=0,
                audit=audit,
                discovery_history={},
                requests=1,
            )
            session._r1_state_pin = session._r1_registry_pin()
            key = (url, digest, stamp.isoformat())
            session._r1_witnesses = {key: obs}
            snapshot = session._capture_discovery_checkpoint()
            self.assertEqual(snapshot["history"][key]["source_run"], old_run)
            new_loaded = LoadedSiteProfile(profile, second / "bank.json", second)
            session.folder = second
            session.host = SimpleNamespace(
                loaded=new_loaded,
                p={"bank_id": "fixture_site"},
                active={},
                reserved=0,
                requests=0,
                discovery_history={},
                log=lambda *a, **k: None,
            )
            session._r1_state_pin = None
            session._r1_witnesses = {}
            session._restore_discovery_checkpoint(snapshot)
            self.assertEqual(PublicRegistry(new_loaded).get("pages", row["page_id"]), row)
            self.assertEqual(session.host.discovery_history[key]["source_run"], old_run)
            self.assertEqual(session._r1_witnesses[key], obs)
            self.assertEqual(session.host.requests, 0)
            self.assertEqual(session.host.reserved, 0)
            self.assertEqual(session.cost, 0)
            self.assertEqual(session.calls, 0)


class BrowserProjectionTests(unittest.TestCase):
    def test_backend_public_client_authority_requires_current_host_provenance(self):
        from datetime import UTC, datetime, timedelta
        from unittest.mock import patch

        from shahab_mcp_core.browser_render import validate_browser_policy

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            url = "https://example.test/"
            api = "https://api.example.test/guide"
            config = url + "bootstrap.json"
            domains = ["example.test", "api.example.test"]
            now = datetime.now(UTC)
            policy = {
                "engine": "chromium_cdp_mediated",
                "executable": str(root / "chrome"),
                "sha256": "a" * 64,
                "approved_at": (now - timedelta(seconds=1)).isoformat(),
                "expires_at": (now + timedelta(minutes=2)).isoformat(),
                "resources": [
                    {"url": url, "query": "exact"},
                    {"url": config, "query": "exact"},
                    {"url": api, "query": "exact"},
                ],
                "cors_rules": [
                    {
                        "url": api,
                        "query": "exact",
                        "origin": "https://example.test",
                        "header_names": ["apikey", "x-language"],
                        "get_headers": {"x-language": "fa"},
                        "public_client": {"source_url": config, "fields": {"apikey": ["projectId"]}},
                    }
                ],
            }
            validate_browser_policy(policy, url, set(domains))
            bank = SimpleNamespace(discovery_scope={"root": url, "browser_render": policy}, read_contract=None)
            runtime = SimpleNamespace(get=SimpleNamespace(authority=SimpleNamespace(SEED="read_source")))
            session = SessionV2(SimpleNamespace(), {}, bank, runtime, root, lambda _: None)
            session.current = Route(
                "fixture-public", "fixture", "render_page", url, (), "public-content", "public-read"
            )
            session._catalog_arguments = {}
            session.calls = 1
            raw = b'{"projectId":"fixture-public-app"}'
            binding = {
                "method": "GET",
                "origin": "https://example.test",
                "headers": {"x-language": "fa"},
                "public_client_source": {"url": config, "sha256": sha256(raw).hexdigest()},
            }

            def resolve(owner, context, b):
                if owner == "worker" and context[-1] == 1 and b == binding:
                    return raw
                return None

            session.host = SimpleNamespace(p={"domains": domains}, browser_public_client_source=resolve)
            args = {
                "bank_id": "fixture",
                "operation": "read_source",
                "exact_url": api,
                "method": "GET",
                "request_bytes": 0,
                "max_response_bytes": 1000,
                "deadline_seconds": 1,
                "browser_cors": binding,
            }
            with patch.object(session, "_check", return_value=10_000_000_000):
                ctx = session._authorize(args, "worker")
                self.assertEqual(ctx[0], "site_browser")
                self.assertEqual(ctx[-1], 1)
                with self.assertRaises(Denied):
                    session._authorize(args, "wrong-worker")
                with self.assertRaises(Denied):
                    session._authorize(
                        {
                            **args,
                            "browser_cors": {**binding, "public_client_source": {"url": config, "sha256": "b" * 64}},
                        },
                        "worker",
                    )
                with self.assertRaises(Denied):
                    session._authorize({**args, "method": "POST"}, "worker")
                session.calls = 2
                with self.assertRaises(Denied):
                    session._authorize(args, "worker")

    def test_options_witness_is_bound_to_method_and_signed_request_not_registry_content(self):
        from datetime import UTC, datetime

        from shahab_mcp_core.profile import LoadedSiteProfile, RuntimeConfig, SiteProfile
        from shahab_mcp_core.registry import PublicRegistry
        from shahab_mcp_core.source import SourceClient

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            url = "https://example.test/"
            api = "https://api.example.test/guide"
            profile = SiteProfile(
                site_id="fixture_site",
                site_name="Fixture",
                official_domains=["example.test", "api.example.test"],
                base_url=url,
                runtime=RuntimeConfig(evidence_dir="evidence", state_dir="state"),
            )
            loaded = LoadedSiteProfile(profile, root / "site.json", root)
            bank = SimpleNamespace(discovery_scope={"root": url}, read_contract=None)
            session = SessionV2(SimpleNamespace(), {}, bank, SimpleNamespace(parse=json.loads), root, lambda _: None)
            session.folder = root
            now = datetime.now(UTC)
            binding = {"method": "OPTIONS", "origin": "https://example.test", "header_names": ["x-language"]}
            request_sha = SourceClient.request_digest("OPTIONS", api, "*/*", browser_cors=binding)
            digest = sha256(b"").hexdigest()
            raw = root / "evidence" / "raw"
            raw.mkdir(parents=True)
            (raw / (digest + ".body")).write_bytes(b"")
            obs = {
                "requested_url": api,
                "url": api,
                "sha256": digest,
                "observed_at": now.isoformat(),
                "bank_id": "fixture_site",
                "freshness": "live",
                "cache_origin": "network",
                "tls_verification": "verified",
                "method": "OPTIONS",
                "operation": "read_source",
                "status_code": 204,
                "redirect_chain": [],
                "network_attempts": 1,
                "response_bytes": 0,
                "total_response_body_bytes": 0,
                "request_sha256": request_sha,
            }
            meta = raw / (digest + ".json")
            meta.write_text(json.dumps({"observations": [obs]}), encoding="utf8")
            audit = root / "audit.jsonl"
            reserves = {
                "event": "reserved",
                "index": 1,
                "method": "OPTIONS",
                "destination": sha256(api.encode()).hexdigest(),
                "timestamp": now.timestamp() - 1,
                "browser_cors_sha256": request_sha,
            }
            settle = {
                "event": "settled",
                "index": 1,
                "outcome": "response",
                "count": 0,
                "timestamp": now.timestamp() + 1,
            }

            def write_audit():
                audit.write_text("\n".join(json.dumps(x) for x in [reserves, settle]), encoding="utf8")

            write_audit()
            session.host = SimpleNamespace(loaded=loaded, p={"bank_id": "fixture_site"}, audit=audit, requests=1)
            key = (api, digest, now.isoformat())
            witness = session._r1_sources(0)
            self.assertEqual(witness[key], obs)
            reserves["browser_cors_sha256"] = "f" * 64
            write_audit()
            with self.assertRaises(Denied):
                session._r1_sources(0)
            reserves["browser_cors_sha256"] = request_sha
            reserves["method"] = "GET"
            write_audit()
            with self.assertRaises(Denied):
                session._r1_sources(0)
            registry = PublicRegistry(loaded)
            registry.put(
                "pages",
                "page",
                url + "forged",
                {
                    "source_url": api,
                    "source_sha256": digest,
                    "observed_at": now.isoformat(),
                    "evidence_status": "observed_link",
                },
                "page_id",
            )
            with self.assertRaises(Denied):
                session._r1_check_registry(registry, witness)

    def test_verified_projection_and_failure_accounting_reject_tampering(self):
        from datetime import UTC, datetime, timedelta

        from shahab_mcp_core.profile import LoadedSiteProfile, RuntimeConfig, SiteProfile

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            url = "https://example.test/"
            api = url + "public.json"
            now = datetime.now(UTC)
            policy = {
                "engine": "chromium_cdp_mediated",
                "executable": str(root / "chrome"),
                "sha256": "a" * 64,
                "approved_at": (now - timedelta(seconds=10)).isoformat(),
                "expires_at": (now + timedelta(minutes=2)).isoformat(),
                "resources": [{"url": url, "query": "exact"}, {"url": api, "query": "exact"}],
            }
            profile = SiteProfile(
                site_id="fixture_site",
                site_name="Fixture",
                official_domains=["example.test"],
                base_url=url,
                runtime=RuntimeConfig(evidence_dir="evidence", state_dir="state"),
                browser_render=policy,
            )
            loaded = LoadedSiteProfile(profile, root / "site.json", root)
            bank = SimpleNamespace(discovery_scope={"root": url, "browser_render": policy}, read_contract=None)
            session = SessionV2(SimpleNamespace(), {}, bank, SimpleNamespace(), root, lambda _: None)
            session.folder = root
            audit = root / "audit.jsonl"
            events = [
                {"event": "reserved", "index": 1, "method": "GET", "destination": sha256(api.encode()).hexdigest()},
                {"event": "settled", "index": 1, "outcome": "http_error", "count": 0},
            ]
            audit.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
            session.host = SimpleNamespace(
                loaded=loaded, p={"domains": ["example.test"]}, audit=audit, browser_projections=set()
            )
            projection = {"url": url, "text": "Rendered content", "links": [], "source_sha256": ["b" * 64]}
            raw = json.dumps(projection).encode()
            digest = sha256(raw).hexdigest()
            target = root / "evidence" / "rendered" / (digest + ".json")
            target.parent.mkdir(parents=True)
            target.write_bytes(raw)
            content = {
                "data": {"url": url, "text": "Rendered", "links": [], "projection_sha256": digest},
                "sources": [{"sha256": "b" * 64}],
                "coverage": {
                    "method": "controlled_browser_render",
                    "automatic_traversal": False,
                    "browser_direct_network": False,
                    "failures": [
                        {
                            "url": api,
                            "code": "http_error",
                            "status_code": 401,
                            "network_attempts": 1,
                            "response_body_bytes": 0,
                        }
                    ],
                },
            }
            session._verify_browser_projection({"max_chars": 8}, content, 0)
            self.assertIn(digest, session.host.browser_projections)
            content["coverage"]["failures"][0]["method"] = "OPTIONS"
            with self.assertRaises(Denied):
                session._verify_browser_projection({"max_chars": 8}, content, 0)
            events[0]["method"] = "OPTIONS"
            audit.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
            with self.assertRaises(Denied):
                session._verify_browser_projection({"max_chars": 8}, content, 0)
            events[0]["method"] = "GET"
            audit.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
            del content["coverage"]["failures"][0]["method"]
            content["data"]["text"] = "Forged!!"
            with self.assertRaises(Denied):
                session._verify_browser_projection({"max_chars": 8}, content, 0)
            content["data"]["text"] = "Rendered"
            content["coverage"]["failures"][0]["url"] = url + "unapproved"
            with self.assertRaises(Denied):
                session._verify_browser_projection({"max_chars": 8}, content, 0)

            content["coverage"]["failures"][0]["url"] = api
            content["coverage"]["denied_public_resources"] = [
                {"url": url + "api/public", "resource_type": "Fetch", "reason": "credential_header", "count": 1}
            ]
            session._verify_browser_projection({"max_chars": 8}, content, 0)
            content["coverage"]["denied_public_resources"][0]["reason"] = "browser_request_cancelled"
            session._verify_browser_projection({"max_chars": 8}, content, 0)
            content["coverage"]["denied_public_resources"][0]["reason"] = "unrecognized"
            with self.assertRaises(Denied):
                session._verify_browser_projection({"max_chars": 8}, content, 0)
            content["coverage"]["denied_public_resources"][0]["reason"] = "browser_request_cancelled"
            content["coverage"]["denied_public_resources"][0]["url"] = url + "private/secret"
            with self.assertRaises(Denied):
                session._verify_browser_projection({"max_chars": 8}, content, 0)
            content["coverage"]["denied_public_resources"][0]["url"] = url + "api/public?token=hidden"
            with self.assertRaises(Denied):
                session._verify_browser_projection({"max_chars": 8}, content, 0)


class ProfileDraftArtifactTests(unittest.TestCase):
    def test_private_artifact_is_exact_and_validation_does_not_publish(self):
        from uuid import uuid4

        from shahab_mcp_core.parsers import entity_id
        from shahab_mcp_core.profile import SiteProfile, build_observed_bank_profile, load_profile

        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as path:
            private = Path(path).resolve()
            profile = SiteProfile(
                site_id="fixture_bank",
                site_name="\u0628\u0627\u0646\u06a9",
                official_domains=["example.test"],
                base_url="https://example.test/",
                bank_profile_candidate=True,
            )
            page = entity_id(profile.site_id, "page", profile.base_url)
            row = dict(
                page_id=page,
                url=profile.base_url,
                evidence_status="fetched",
                content_source_url=profile.base_url,
                content_source_sha256="a" * 64,
                content_observed_at="2026-12-31T00:00:00+00:00",
                actual_content_type="text/html",
            )
            draft = build_observed_bank_profile(
                profile, lambda i: row if i == page else None, tool_prefix="fixture", source_routes={"home": [page]}
            )
            bank = SimpleNamespace(
                discovery_scope={"bank_profile_candidate": True}, artifact={"version": "test"}, binding=lambda: "b" * 64
            )
            session = SimpleNamespace(private=private, identifier=uuid4(), bank=bank)
            data = {"data": {"artifact": draft}}
            SessionV2._save_profile_draft(session, SimpleNamespace(tool="draft_bank_profile"), data)
            paths = list(private.glob("profile-drafts/*/*/bank.json"))
            self.assertEqual(len(paths), 1)
            self.assertEqual(sha256(paths[0].read_bytes()).hexdigest(), draft["profile_sha256"])
            self.assertEqual(load_profile(paths[0]).profile.model_dump(mode="json"), draft["profile"])
            witness = paths[0].with_name("evidence.json")
            self.assertFalse(json.loads(witness.read_bytes())["independently_revalidated"])
            SessionV2._save_profile_draft(session, SimpleNamespace(tool="validate_bank_profile_draft"), data)
            record = json.loads(witness.read_bytes())
            self.assertTrue(record["independently_revalidated"])
            self.assertEqual(record["publication"], "draft_only")
            self.assertFalse(record["network_authority"])
            self.assertEqual(len(list(private.glob("profile-drafts/*/*/bank.json"))), 1)

    def test_backend_recomputes_draft_and_rejects_tampered_worker_result(self):
        from shahab_mcp_core.discovery import SiteDiscoveryAdapter
        from shahab_mcp_core.profile import LoadedSiteProfile, SiteProfile
        from shahab_mcp_core.registry import PublicRegistry

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            site = SiteProfile(
                site_id="fixture_bank",
                site_name="Bank",
                official_domains=["example.test"],
                base_url="https://example.test/",
                bank_profile_candidate=True,
            )
            loaded = LoadedSiteProfile(site, root / "site.json", root)
            registry = PublicRegistry(loaded)
            row = registry.put(
                "pages",
                "page",
                site.base_url,
                dict(
                    evidence_status="fetched",
                    content_source_url=site.base_url,
                    content_source_sha256="a" * 64,
                    content_observed_at="2026-12-31T00:00:00+00:00",
                    actual_content_type="text/html",
                ),
                "page_id",
            )
            adapter = SiteDiscoveryAdapter(loaded, client=object(), registry=registry, authorization_provider=object())
            args = {"tool_prefix": "fixture", "source_routes_json": json.dumps({"home": [row["page_id"]]})}
            content = adapter.call("draft_bank_profile", args).model_dump(mode="json")
            SessionV2._r1_local_expected(None, registry, "draft_bank_profile", args, content)
            content["data"]["artifact"]["profile_sha256"] = "0" * 64
            with self.assertRaises(Denied):
                SessionV2._r1_local_expected(None, registry, "draft_bank_profile", args, content)

    def test_public_embedded_document_verification_rejects_changed_or_missing_projection(self):
        from shahab_mcp_core.parsers import parse_html

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        source = (
            b'<main><div id="legal"><a-unsafe-html hidden>&lt;div&gt;'
            b"&lt;p&gt;First provision.&lt;/p&gt;&lt;p&gt;Second provision.&lt;/p&gt;"
            b"&lt;/div&gt;</a-unsafe-html></div></main>"
        )
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        raw = Path(temporary.name) / "law.html"
        raw.write_bytes(source)
        url = "https://example.test/law"
        selectors = ["#legal a-unsafe-html"]
        profile = SimpleNamespace(official_domains=["example.test"], reviewed_display_selectors=selectors)
        session = SimpleNamespace(
            bank=SimpleNamespace(discovery_scope={"reviewed_display_selectors": selectors.copy()}),
            host=SimpleNamespace(loaded=SimpleNamespace(profile=profile)),
            _r1_raw=lambda digest: (raw, {"response_charset": "utf-8"}),
        )
        observed = {"one": {"url": url, "sha256": sha256(source).hexdigest(), "content_type": "text/html"}}
        docs = parse_html(
            source,
            url=url,
            allowed_domains={"example.test"},
            max_text=None,
            source_encoding="utf-8",
            reviewed_display_selectors=tuple(selectors),
        )["embedded_documents"]
        self.assertTrue(docs)
        verify = SessionV2._verify_public_document_projection
        verify(session, {}, {"embedded_documents": docs}, observed)
        for data in ({}, {"embedded_documents": [{**docs[0], "text": "wrong"}]}):
            with self.assertRaises(Denied):
                verify(session, {}, data, observed)
        session.bank.discovery_scope["reviewed_display_selectors"] = []
        with self.assertRaises(Denied):
            verify(session, {}, {"embedded_documents": docs}, observed)


class LegalCapabilityAuthorityTests(unittest.TestCase):
    def test_public_search_admission_matches_advertised_signed_profile_schema(self):
        from jsonschema import Draft202012Validator
        from shahab_mcp_core.contracts import SITE_DISCOVERY_TOOLS, discovery_tools
        from shahab_mcp_core.profile import SiteProfile

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        url = "https://example.test/"
        contract = {
            "source_url": url,
            "source_sha256": "a" * 64,
            "action_url": url + "results",
            "form_selector": "#find",
            "fields": {"q": {"kind": "text", "required": True, "control_selector": "#q", "max_length": 40}},
            "query_bytes": 256,
            "proof": {"kind": "form_get"},
        }
        signed = {"law": contract}
        profile = SiteProfile(
            site_id="legal_site",
            site_name="Legal",
            base_url=url,
            official_domains=["example.test"],
            public_search_contracts=signed,
        )
        scope = {"root": url, "mode": "observed_public_get", "public_search_contracts": signed}
        bank = SimpleNamespace(
            discovery_scope=scope,
            profile=profile.model_dump_json().encode(),
            read_contract=None,
        )
        runtime = SimpleNamespace(
            parse=json.loads,
            DISCOVERY_SPECS={spec.name: spec for spec in SITE_DISCOVERY_TOOLS},
            discovery_specs=lambda loaded: {spec.name: spec for spec in discovery_tools(loaded)},
            Draft202012Validator=Draft202012Validator,
        )
        route = Route("legal-public", "legal_site", "search_public", url, (), "public-content", "public-read")
        session = SessionV2(SimpleNamespace(), {route: 1}, bank, runtime, Path("."), lambda _: None)
        args = {"page_id": "a" * 24, "search_id": "law", "arguments_json": '{"q":"Public law"}'}
        self.assertNotIn("search_public", runtime.DISCOVERY_SPECS)
        self.assertIn("search_public", session.tool_specs())
        self.assertTrue(session._r1_standard_get(route))
        session._validate_call_arguments(route, args)
        for invalid in ({**args, "extra": True}, {**args, "arguments_json": {"q": "Public law"}}, {}):
            with self.assertRaises(Denied):
                session._validate_call_arguments(route, invalid)

    def test_signed_search_host_and_backend_recompute_destination(self):
        from datetime import UTC, datetime
        from unittest.mock import patch
        from uuid import uuid4

        from shahab_mcp_core.profile import LoadedSiteProfile, RuntimeConfig, SiteProfile
        from shahab_mcp_core.registry import PublicRegistry
        from test_host_authority import Host

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            url = "https://example.test/"
            body = (
                b'<main><form id="find" method="get" action="/results"><input id="q" name="q" required></form></main>'
            )
            digest = sha256(body).hexdigest()
            stamp = datetime.now(UTC).isoformat()
            contract = {
                "source_url": url,
                "source_sha256": digest,
                "action_url": url + "results",
                "form_selector": "#find",
                "fields": {"q": {"kind": "text", "required": True, "control_selector": "#q", "max_length": 40}},
                "query_bytes": 256,
                "proof": {"kind": "form_get"},
            }
            signed = {"law": contract}
            profile = SiteProfile(
                site_id="legal_site",
                site_name="Legal",
                official_domains=["example.test"],
                base_url=url,
                public_search_contracts=signed,
                runtime=RuntimeConfig(state_dir="state", evidence_dir="evidence"),
            )
            loaded = LoadedSiteProfile(profile, root / "site.json", root)
            registry = PublicRegistry(loaded)
            row = registry.put(
                "pages",
                "page",
                url,
                {
                    "source_url": url,
                    "source_sha256": digest,
                    "observed_at": stamp,
                    "content_source_url": url,
                    "content_source_sha256": digest,
                    "content_observed_at": stamp,
                    "actual_content_type": "text/html",
                    "evidence_status": "fetched",
                },
                "page_id",
            )
            page_id = row["page_id"]
            raw_dir = root / "evidence" / "raw"
            raw_dir.mkdir(parents=True)
            (raw_dir / (digest + ".body")).write_bytes(body)
            obs = {
                "bank_id": "legal_site",
                "url": url,
                "sha256": digest,
                "observed_at": stamp,
                "method": "GET",
                "status_code": 200,
                "freshness": "live",
                "tls_verification": "verified",
                "cache_origin": "network",
                "operation": "read_source",
                "response_bytes": len(body),
                "content_type": "text/html",
            }
            (raw_dir / (digest + ".json")).write_text(json.dumps({"observations": [obs]}), encoding="utf-8")
            run_id = uuid4()
            scope = {"root": url, "mode": "observed_public_get", "public_search_contracts": signed}
            witness = {
                "count": len(body),
                "started": datetime.fromisoformat(stamp).timestamp() - 1,
                "ended": datetime.fromisoformat(stamp).timestamp() + 1,
            }
            host = SimpleNamespace(
                p={"bank_id": "legal_site", "run_id": run_id.hex, "discovery_scope": scope, "response_bytes": 1024},
                loaded=loaded,
                catalog_parents={("worker", url): witness},
                discovery_history={},
                pending={},
            )
            args_json = json.dumps({"q": "Public law"})
            target = url + "results?q=Public+law"
            ctx = ("site_search", "legal_site", "search_public", page_id, run_id.hex, "law", args_json)
            self.assertTrue(Host.discovery_allowed(host, target, 1024, 10, owner="worker", context=ctx))
            self.assertFalse(
                Host.discovery_allowed(host, url + "results?q=forged", 1024, 10, owner="worker", context=ctx)
            )
            self.assertFalse(Host.discovery_allowed(host, target, 1024, 10, owner="other", context=ctx))
            bank = SimpleNamespace(discovery_scope=scope, read_contract=None)
            session = SessionV2(
                SimpleNamespace(),
                {},
                bank,
                SimpleNamespace(parse=json.loads, get=SimpleNamespace(authority=SimpleNamespace(SEED="read_source"))),
                root,
                lambda _: None,
            )
            session.host = host
            session.identifier = run_id
            session.folder = root
            session.current = Route(
                "fixture-public", "legal_site", "search_public", url, (), "public-content", "public-read"
            )
            session._catalog_arguments = {"page_id": page_id, "search_id": "law", "arguments_json": args_json}
            session._r1_state_pin = sha256((root / "state" / "public-catalog.json").read_bytes()).hexdigest()
            session._r1_witnesses = {(url, digest, stamp): obs}
            request = {
                "bank_id": "legal_site",
                "operation": "read_source",
                "exact_url": target,
                "method": "GET",
                "request_bytes": 0,
                "deadline_seconds": 1,
            }
            with patch.object(session, "_check", return_value=10_000_000_000):
                self.assertEqual(session._authorize(request, "worker"), ctx)
                with self.assertRaises(Denied):
                    session._authorize({**request, "exact_url": url + "results?q=forged"}, "worker")
                with self.assertRaises(Denied):
                    session._authorize({**request, "method": "POST"}, "worker")
            (raw_dir / (digest + ".body")).write_bytes(body + b"tamper")
            self.assertFalse(Host.discovery_allowed(host, target, 1024, 10, owner="worker", context=ctx))

    def test_ocr_host_rechecks_local_output_and_rejects_legal_acceptance(self):
        import os
        from contextlib import nullcontext
        from dataclasses import asdict
        from datetime import UTC, datetime
        from io import BytesIO
        from unittest.mock import patch

        from pypdf import PdfWriter
        from shahab_mcp_core.models import response
        from shahab_mcp_core.onnx_document_ocr import DETECTOR_SHA, KETAB_SHA, PARISA_SHA
        from shahab_mcp_core.profile import LoadedSiteProfile, RuntimeConfig, SiteProfile
        from shahab_mcp_core.public_document_ocr import (
            OCRLimits,
            OCRObservation,
            configured_ocr,
            extract_public_pdf_ocr,
        )
        from shahab_mcp_core.registry import PublicRegistry

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        class FixtureEngine:
            def recognize(self, png, **kwargs):
                return OCRObservation(
                    b"Article 58\n", "ketab_onnx", "a" * 64, KETAB_SHA, "fas", b"Article 58", PARISA_SHA, DETECTOR_SHA
                )

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            url = "https://example.test/law.pdf"
            writer = PdfWriter()
            writer.add_blank_page(120, 72)
            buff = BytesIO()
            writer.write(buff)
            real = bool(os.environ.get("SHAHAB_OCR_MODEL_DIR") and os.environ.get("SHAHAB_CI_CORE_ROOT"))
            models = Path(os.environ["SHAHAB_OCR_MODEL_DIR"]).resolve() if real else root
            if real:
                from PIL import Image

                image_path = Path(os.environ["SHAHAB_CI_CORE_ROOT"]) / "tests/fixtures/persian-numeric-ocr.png"
                buff = BytesIO()
                with Image.open(image_path) as image:
                    image.convert("RGB").save(buff, format="PDF", resolution=400)
            body = buff.getvalue()
            digest = sha256(body).hexdigest()
            stamp = datetime.now(UTC).isoformat()
            limits = (
                OCRLimits(400, 1, 1000000, 20000000, 20000000, 10000, 60)
                if real
                else OCRLimits(144, 1, 20000, 40000, 40000, 4096, 10)
            )
            signed = {
                "engine": {
                    "kind": "ketab_onnx",
                    "model_path": str(models / "ketab-v10.onnx"),
                    "model_sha256": KETAB_SHA,
                    "detector_path": str(models / "pp-ocrv5-mobile-det.onnx"),
                    "detector_sha256": DETECTOR_SHA,
                    "review_model_path": str(models / "parisa-fa-0.2.onnx"),
                    "review_model_sha256": PARISA_SHA,
                },
                "limits": asdict(limits),
            }
            profile = SiteProfile(
                site_id="legal_site",
                site_name="Legal",
                official_domains=["example.test"],
                base_url=url,
                public_ocr=signed,
                runtime=RuntimeConfig(evidence_dir="evidence", state_dir="state"),
            )
            loaded = LoadedSiteProfile(profile, root / "site.json", root)
            registry = PublicRegistry(loaded)
            row = registry.put(
                "pages",
                "page",
                url,
                {
                    "source_url": url,
                    "source_sha256": digest,
                    "observed_at": stamp,
                    "evidence_status": "fetched",
                    "content_source_url": url,
                    "content_source_sha256": digest,
                    "content_observed_at": stamp,
                    "actual_content_type": "application/pdf",
                },
                "page_id",
            )
            raw = root / "evidence" / "raw"
            raw.mkdir(parents=True)
            (raw / (digest + ".body")).write_bytes(body)
            (raw / (digest + ".json")).write_text("{}", encoding="utf-8")
            bank = SimpleNamespace(discovery_scope={"public_ocr": signed}, read_contract=None)
            sess = SessionV2(SimpleNamespace(), {}, bank, SimpleNamespace(parse=json.loads), root, lambda _: None)
            sess.host = SimpleNamespace(loaded=loaded, requests=3, remaining=lambda: 60)
            sess.folder = root
            sess._r1_state_pin = sha256((root / "state" / "public-catalog.json").read_bytes()).hexdigest()
            sess._r1_witnesses = {(url, digest, stamp): {"method": "GET"}}
            args = {"page_id": row["page_id"], "pages_json": "[1]"}
            engine, bound = configured_ocr(signed, timeout_ceiling=60) if real else (FixtureEngine(), limits)
            expected = extract_public_pdf_ocr(
                body, expected_source_sha256=digest, page_numbers=[1], engine=engine, limits=bound
            )
            self.assertEqual(expected["engine"]["detector_sha256"], DETECTOR_SHA)
            if real:
                import re
                import unicodedata

                text = expected["pages"][0]["text_verbatim"]
                normalized = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
                self.assertEqual(re.findall(r"[0-9]+(?:/[0-9]+)*", normalized), ["123", "1402/3/30", "5622500"])
            content = response(
                "partial",
                expected,
                freshness="cached",
                warnings=["ocr_text_unverified"],
                coverage={
                    "network_dispatches": 0,
                    "legal_acceptance": False,
                    "independent_adjudication_required": True,
                },
            ).model_dump(mode="json")
            ctx = (
                nullcontext()
                if real
                else patch("shahab_mcp_core.public_document_ocr.configured_ocr", return_value=(FixtureEngine(), limits))
            )
            with ctx:
                self.assertTrue(sess._verify_public_ocr_result(args, content, 3))
                content["data"]["legal_acceptance"] = True
                with self.assertRaises(Denied):
                    sess._verify_public_ocr_result(args, content, 3)
                content["data"]["legal_acceptance"] = False
                content["data"]["pages"][0]["text_verbatim"] = "forged"
                with self.assertRaises(Denied):
                    sess._verify_public_ocr_result(args, content, 3)

    def test_referrer_authority_bound_to_signed_origin_and_observed_link(self):
        from datetime import UTC, datetime
        from unittest.mock import patch
        from uuid import uuid4

        from shahab_mcp_core.parsers import parse_html
        from shahab_mcp_core.profile import LoadedSiteProfile, RuntimeConfig, SiteProfile
        from shahab_mcp_core.registry import PublicRegistry
        from test_host_authority import Host

        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            url = "https://example.test/law"
            target = "https://media.example.test/doc.pdf"
            body = (f'<main><a href="{target}">PDF</a></main>').encode()
            digest = sha256(body).hexdigest()
            stamp = datetime.now(UTC).isoformat()
            pair = [{"source_origin": "https://example.test", "target_origin": "https://media.example.test"}]
            profile = SiteProfile(
                site_id="legal_site",
                site_name="Legal",
                official_domains=["example.test", "media.example.test"],
                base_url=url,
                public_referrer_pairs=pair,
                runtime=RuntimeConfig(state_dir="state", evidence_dir="evidence"),
            )
            loaded = LoadedSiteProfile(profile, root / "site.json", root)
            link = next(
                x
                for x in parse_html(body, url=url, allowed_domains=set(profile.official_domains))["link_occurrences"]
                if x["url"] == target
            )
            row = PublicRegistry(loaded).put(
                "pages",
                "page",
                target,
                {
                    "source_url": url,
                    "source_sha256": digest,
                    "observed_at": stamp,
                    "link_occurrence_id": link["occurrence_id"],
                    "evidence_status": "observed",
                },
                "page_id",
            )
            raw = root / "evidence" / "raw"
            raw.mkdir(parents=True)
            (raw / (digest + ".body")).write_bytes(body)
            obs = {
                "bank_id": "legal_site",
                "url": url,
                "sha256": digest,
                "observed_at": stamp,
                "method": "GET",
                "status_code": 200,
                "freshness": "live",
                "tls_verification": "verified",
                "cache_origin": "network",
                "operation": "read_source",
                "response_bytes": len(body),
                "content_type": "text/html",
                "requested_url": url,
                "redirect_chain": [],
                "response_referrer_policy": "strict-origin-when-cross-origin",
            }
            (raw / (digest + ".json")).write_text(json.dumps({"observations": [obs]}), encoding="utf-8")
            run_id = uuid4()
            scope = {"root": url, "mode": "observed_public_get", "public_referrer_pairs": pair}
            host = SimpleNamespace(
                p={
                    "bank_id": "legal_site",
                    "run_id": run_id.hex,
                    "discovery_scope": scope,
                    "response_bytes": 1024,
                    "domains": profile.official_domains,
                    "expires": "2099-01-01T00:00:00+00:00",
                },
                loaded=loaded,
                remaining=lambda: 30,
                log=lambda *a, **kw: None,
                pending={},
                catalog_parents={
                    ("worker", url): {
                        "index": 1,
                        "count": len(body),
                        "started": datetime.fromisoformat(stamp).timestamp() - 1,
                        "ended": datetime.fromisoformat(stamp).timestamp() + 1,
                    }
                },
                discovery_history={},
            )
            ctx = ("site_discovery", "legal_site", "read_page", row["page_id"], run_id.hex)
            self.assertTrue(Host.discovery_allowed(host, target, 1024, 10, owner="worker", context=ctx))
            self.assertEqual(Host.discovery_referrer(host, target, ctx), "https://example.test/")
            bank = SimpleNamespace(discovery_scope=scope, read_contract=None)
            session = SessionV2(
                SimpleNamespace(),
                {},
                bank,
                SimpleNamespace(parse=json.loads, get=SimpleNamespace(authority=SimpleNamespace(SEED="read_source"))),
                root,
                lambda _: None,
            )
            session.host = host
            session.folder = root
            session.identifier = run_id
            session.current = Route(
                "fixture-public", "legal_site", "read_page", url, (), "public-content", "public-read"
            )
            session._catalog_arguments = {"page_id": row["page_id"]}
            session._r1_state_pin = sha256((root / "state" / "public-catalog.json").read_bytes()).hexdigest()
            session._r1_witnesses = {(url, digest, stamp): obs}
            request = {
                "bank_id": "legal_site",
                "operation": "read_source",
                "exact_url": target,
                "method": "GET",
                "request_bytes": 0,
                "deadline_seconds": 1,
            }
            with patch.object(session, "_check", return_value=10_000_000_000):
                self.assertEqual(
                    session._authorize({**request, "public_referrer": "https://example.test/"}, "worker"), ctx
                )
                for ref in (None, "https://example.test/law", "https://evil.test/"):
                    with self.assertRaises(Denied):
                        session._authorize({**request, "public_referrer": ref}, "worker")

    def test_interstitial_host_rejects_false_public_content(self):
        from backend.app.accounts.public_read import Denied
        from backend.app.application.mcp_session import SessionV2

        body = (
            b"<title>Transferring to the website...</title><main>Please wait</main>"
            b"<script>/* document.cookie and location */</script>"
        )
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "body.html"
            path.write_bytes(body)
            raw = {
                "one": {"url": "https://example.test/", "sha256": sha256(body).hexdigest(), "content_type": "text/html"}
            }
            profile = SimpleNamespace(reviewed_display_selectors=[], official_domains=["example.test"])
            session = SimpleNamespace(
                bank=SimpleNamespace(discovery_scope={}),
                host=SimpleNamespace(loaded=SimpleNamespace(profile=profile)),
                _r1_raw=lambda _: (path, {"response_charset": "utf-8"}),
            )
            verify = SessionV2._verify_public_document_projection
            valid = {"public_access_intermediary": True, "text": "", "links": [], "forms": []}
            verify(session, {}, valid, raw)
            for fake in (
                {**valid, "public_access_intermediary": False},
                {**valid, "text": "Law"},
                {**valid, "page_id": "invented"},
            ):
                with self.assertRaises(Denied):
                    verify(session, {}, fake, raw)
