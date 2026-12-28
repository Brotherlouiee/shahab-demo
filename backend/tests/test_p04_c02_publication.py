"""Controlled P04 publisher tests. No network, listener, or actual owner approval."""

import json
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import unified_local_runtime as runtime

from backend.tests.test_catalog_scope_r2 import ScopedSession
from backend.tests.test_result_contract_r1 import fixture
from scripts import phase2_tunnel_host as host


class C02Publication(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="p04-c02-publish-")
        self.addCleanup(td.cleanup)
        self.private = Path(td.name).resolve()
        self.file = self.private / "reviewed.json"
        self.profile = fixture("alpha", "alpha")["profile"]
        self.raw = json.dumps(self.profile).encode()
        c = runtime.get.runner.candidate
        self.doc = {
            "status": "APPROVED",
            "policy": host._T20_POLICY,
            "approval_ref": "CONTROLLED_FIXTURE_NOT_OWNER_APPROVAL",
            "bank": self.profile["bank_id"],
            "artifact": {
                "version": c.VERSION,
                "wheel": sha256(c.WHEEL.read_bytes()).hexdigest(),
                "manifest": sha256(c.MANIFEST.read_bytes()).hexdigest(),
                "lock": sha256(c.LOCK.read_bytes()).hexdigest(),
            },
            "code": runtime.code_pins(),
            "profile_digest": sha256(self.raw).hexdigest(),
            "backend_app_sha256": host._backend_app_digest(),
            "catalog_scopes": [],
            "selected_scopes": [],
            "redirects": [],
            "c02_assessment": {
                "policy": "ADR-RAG-10",
                "complexity": "fixture",
                "risk": "fixture",
                "information_need": "fixture",
                "evaluation_basis": "controlled fixture only",
                "request_class": "fixture",
            },
            "limits": dict(
                requests=257,
                calls=256,
                decoded_bytes=120_000_000,
                seconds=300,
                per_response_bytes=8_000_000,
                cost_limit=251,
                renewals=2,
                authority_seconds=400,
                cache_ttl=0,
                max_redirects=0,
                generation_seconds=240,
            ),
        }

    def write(self):
        self.file.write_bytes(json.dumps(self.doc, sort_keys=True).encode())
        return sha256(self.file.read_bytes()).hexdigest()

    def publish(self, digest):
        return host._published_bank(runtime, self.raw, self.profile, self.private, self.file, digest)

    def approved_fixture(self):
        digest = self.write()
        with patch.dict(host._C02_APPROVALS, {digest: self.doc["approval_ref"]}, clear=True):
            return self.publish(digest)

    def test_exact_c02_grant_and_actual_account_expiry(self):
        bank = self.approved_fixture()
        limits = self.doc["limits"]
        self.assertEqual(bank.c02_limits, limits)
        self.assertEqual((bank.requests, bank.calls, bank.decoded_bytes, bank.seconds), (257, 256, 120_000_000, 300))
        p = host._c02_policy(bank, frozenset(), uuid4(), uuid4(), 299, 10_000_000_000, "alpha-public")
        self.assertEqual(
            (p.ttl_ns, p.requests, p.byte_limit, p.cost_limit, p.renewals), (240_000_000_000, 257, 120_000_000, 251, 2)
        )
        self.assertEqual(p.authority_until, 309_000_000_000)
        self.assertEqual(p.consent_until, p.authority_until)
        self.assertEqual(p.mcp_binding, bank.binding())
        self.assertNotEqual(bank.binding(), replace(bank, c02_limits={**limits, "cost_limit": 252}).binding())

    def test_post_authority_cannot_outlive_reviewed_absolute_expiry(self):
        from datetime import UTC, datetime, timedelta

        fixed = datetime(2099, 1, 1, tzinfo=UTC)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed

        bank = replace(
            self.approved_fixture(),
            read_contract=json.dumps(
                {"expires": (fixed + timedelta(seconds=45, milliseconds=900)).isoformat()}
            ).encode(),
        )
        now = 10_000_000_000
        with patch.object(host, "datetime", Clock):
            p = host._c02_policy(bank, frozenset(), uuid4(), uuid4(), 299, now, "alpha-public")
            self.assertEqual(p.authority_until, now + 45_000_000_000)
            self.assertEqual(p.consent_until, p.authority_until)
            self.assertEqual(p.ttl_ns, bank.c02_limits["generation_seconds"] * 1_000_000_000)
            self.assertEqual(p.requests, bank.c02_limits["requests"])
            self.assertEqual(p.byte_limit, bank.c02_limits["decoded_bytes"])
            earlier = host._c02_policy(bank, frozenset(), uuid4(), uuid4(), 20, now, "alpha-public")
            self.assertEqual(earlier.authority_until, now + 20_000_000_000)

    def test_post_expired_subsecond_naive_or_missing_expiry_fails_closed(self):
        from datetime import UTC, datetime, timedelta

        fixed = datetime(2099, 1, 1, tzinfo=UTC)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed

        bank = self.approved_fixture()
        invalid = (
            {"expires": (fixed - timedelta(seconds=1)).isoformat()},
            {"expires": (fixed + timedelta(milliseconds=900)).isoformat()},
            {"expires": "2099-01-02T00:00:00"},
            {"expires": "malformed"},
            {},
        )
        with patch.object(host, "datetime", Clock):
            for contract in invalid:
                with self.subTest(contract=contract):
                    reviewed = replace(bank, read_contract=json.dumps(contract).encode())
                    with self.assertRaises(ValueError):
                        host._c02_policy(reviewed, frozenset(), uuid4(), uuid4(), 299, 10_000_000_000, "alpha-public")

    def test_unapproved_or_historical_identity_cannot_self_approve(self):
        digest = self.write()
        with patch.dict(host._C02_APPROVALS, {}, clear=True):
            with self.assertRaises(ValueError):
                self.publish(digest)
            with self.assertRaises(ValueError):
                self.publish(host._CATALOG_REDIRECT_APPROVAL_SHA256)
            with self.assertRaises(ValueError):
                host._published_bank(runtime, self.raw, self.profile, self.private, None, None)

    def test_tampering_invalid_assessment_and_artifact_fail_closed(self):
        digest = self.write()
        with patch.dict(host._C02_APPROVALS, {digest: self.doc["approval_ref"]}, clear=True):
            self.doc["limits"]["requests"] += 1
            self.write()
            with self.assertRaises(ValueError):
                self.publish(digest)
        self.doc["c02_assessment"]["evaluation_basis"] = ""
        with self.assertRaises(ValueError):
            self.approved_fixture()
        self.doc["c02_assessment"]["evaluation_basis"] = "fixture"
        self.doc["artifact"]["wheel"] = "0" * 64
        with self.assertRaises(ValueError):
            self.approved_fixture()


class C02ResourceAtHost(unittest.IsolatedAsyncioTestCase):
    async def test_response_budget_is_c02_not_stored_profile_limit(self):
        with tempfile.TemporaryDirectory(prefix="p04-c02-resource-") as td:
            receipts = []
            s = ScopedSession(Path(td).resolve(), receipts)
            profile_limit = json.loads(s.bank.profile)["runtime"]["max_response_bytes"]
            # This is an offline witness with a higher authorized response
            # budget, not an actual change to a bank profile or live grant.
            issued = profile_limit + 1024
            limits = {"per_response_bytes": issued}
            s.bank = replace(s.bank, c02_limits=limits, c02_assessment_sha256="a" * 64)
            s.policy = replace(s.policy, mcp_binding=s.bank.binding())
            async with s:
                self.assertEqual(s.host.p["response_bytes"], issued)
                self.assertEqual((await s.call("alpha_services", {}))["status"], "ok")
            self.assertTrue(receipts[-1].settled)
            self.assertTrue(receipts[-1].completed)
