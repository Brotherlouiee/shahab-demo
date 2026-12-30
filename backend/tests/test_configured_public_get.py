"""Offline exact configured GET publication binding (no network requests)."""

import json
import unittest
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace

from backend.app.api.v1.adviser import available_banks, available_discovery, published_bindings
from backend.tests import test_profileless_discovery as fixture


class ConfiguredPublicGetBindingTests(unittest.TestCase):
    def test_profile_fact_must_equal_signed_scope_and_remain_profileless(self):
        helper = fixture.DiscoveryIngressTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        old = helper.binding()
        recipe = {
            "config_url": "https://example.test/settings.json",
            "base_key": "publicBase",
            "base_url": "https://api.example.test/service",
            "operation_path": "/api/home",
            "query_mode": "observed_unix_ms",
            "script_proofs": [{"url": "https://example.test/main.js", "sha256": "a" * 64, "literals": ["/api/home"]}],
        }
        profile = json.loads(old.bank.profile)
        profile.update(configured_gets=[recipe], official_domains=["example.test", "api.example.test"])
        raw = json.dumps(profile).encode()

        def binding(scope):
            bank = replace(old.bank, profile=raw, profile_digest=sha256(raw).hexdigest(), discovery_scope=scope)
            return replace(old, bank=bank, policy=replace(old.policy, mcp_binding=bank.binding()))

        scoped = dict(old.bank.discovery_scope, reviewed_configured_gets=[recipe])
        row = binding(scoped)
        result = published_bindings({"fixture_site": row})
        app = SimpleNamespace(state=SimpleNamespace(adviser_read=result, adviser_mcp_identity=helper.identity))
        self.assertEqual(available_banks(app, helper.identity), [])
        self.assertEqual(available_discovery(app, helper.identity)[0]["mode"], "get")
        self.assertFalse(available_discovery(app, helper.identity)[0]["operational_bank_profile"])
        with self.assertRaises(ValueError):
            published_bindings({"fixture_site": binding(old.bank.discovery_scope)})
        with self.assertRaises(ValueError):
            published_bindings(
                {
                    "fixture_site": binding(
                        dict(scoped, reviewed_configured_gets=[dict(recipe, operation_path="/api/other")])
                    )
                }
            )
