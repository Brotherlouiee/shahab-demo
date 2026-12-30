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
