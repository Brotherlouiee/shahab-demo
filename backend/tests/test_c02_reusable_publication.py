"""Controlled policy/ingress regression; these are not live bank acceptance."""

import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app.accounts.public_read import evaluate_request_policy, reviewed_request_policy
from backend.tests import test_p04_c02_publication as publication_tests
from backend.tests.test_adviser_question_ingress import Fixture
from scripts.phase2_tunnel_host import (
    OwnerPublicationManager,
    _c02_policy,
    _issue_c02_request,
    _management_bytes,
    _published_bank,
)

# Controlled fixture values only. No production thresholds or default grant.
CEILING = {
    "requests": 8,
    "calls": 8,
    "decoded_bytes": 4096,
    "seconds": 40,
    "per_response_bytes": 2048,
    "cost_limit": 8,
    "renewals": 0,
    "authority_seconds": 60,
    "cache_ttl": 0,
    "max_redirects": 0,
    "generation_seconds": 30,
}
ASSESSMENT = {
    "policy": "ADR-RAG-10",
    "complexity": "controlled",
    "risk": "controlled",
    "information_need": "controlled public-read fixture",
    "evaluation_basis": "offline policy rule fixture",
    "request_class": "public-read",
}
RULES = {
    "version": 1,
    "rules": [
        {
            "contains_any": ["details"],
            "assessment": {**ASSESSMENT, "complexity": "detail"},
            "limits": dict(CEILING),
        },
        {
            "contains_any": [],
            "assessment": {**ASSESSMENT, "complexity": "ordinary"},
            "limits": {**CEILING, "requests": 2, "calls": 2, "cost_limit": 2},
        },
    ],
}


class RequestPolicy(unittest.TestCase):
    def test_explicit_rule_selection_and_fallback(self):
        raw = reviewed_request_policy(RULES, CEILING)
        a, one = evaluate_request_policy(raw, "What is the contact?")
        b, two = evaluate_request_policy(raw, "What are the DETAILS?")
        self.assertNotEqual(a, b)
        self.assertEqual((one["requests"], two["requests"]), (2, 8))
        self.assertEqual((one["cost_limit"], two["cost_limit"]), (2, 8))

    def test_unapproved_or_ambiguous_policy_rejected(self):
        import copy

        for change in ("missing_fallback", "out_of_scope", "invalid_assessment", "redirect"):
            candidate = copy.deepcopy(RULES)
            if change == "missing_fallback":
                candidate["rules"].pop()
            elif change == "out_of_scope":
                candidate["rules"][0]["limits"]["requests"] += 1
            elif change == "invalid_assessment":
                candidate["rules"][0]["assessment"]["risk"] = ""
            else:
                candidate["rules"][0]["limits"]["max_redirects"] = 1
            with self.subTest(change=change), self.assertRaises(ValueError):
                reviewed_request_policy(candidate, CEILING)

    def test_old_grant_cannot_become_reusable_and_digest_must_match(self):
        f = publication_tests.C02Publication()
        f.setUp()
        self.addCleanup(f.doCleanups)
        old = f.approved_fixture()
        self.assertIsNone(old.request_policy)
        # Match the existing controlled publication ceiling, not production.
        f.doc["c02_request_policy"] = RULES
        digest = f.write()
        with self.assertRaises(ValueError):
            f.approved_fixture()  # a legacy pin is not a signed reusable publication
        approved = _published_bank(
            publication_tests.runtime,
            f.raw,
            f.profile,
            f.private,
            f.file,
            digest,
            owner_approval_ref=f.doc["approval_ref"],
        )
        self.assertEqual(approved.request_policy, reviewed_request_policy(RULES, f.doc["limits"]))
        self.assertEqual(approved.publication_digest, digest)
        f.doc["c02_assessment"] = {**f.doc["c02_assessment"], "risk": "changed"}
        f.write()
        with self.assertRaises(ValueError):
            _published_bank(
                publication_tests.runtime,
                f.raw,
                f.profile,
                f.private,
                f.file,
                digest,
                owner_approval_ref=f.doc["approval_ref"],
            )


class ReusableIngress(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="shahab-c02-reusable-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.f = Fixture(self.root)
        f = self.f
        raw = reviewed_request_policy(RULES, CEILING)
        bank = replace(
            f.bank,
            requests=CEILING["requests"],
            calls=CEILING["calls"],
            seconds=CEILING["seconds"],
            decoded_bytes=CEILING["decoded_bytes"],
            c02_limits=CEILING,
            c02_assessment_sha256=sha256(json.dumps(ASSESSMENT).encode()).hexdigest(),
            request_policy=raw,
            publication_digest=sha256(b"controlled reusable publication").hexdigest(),
        )
        tenant = f.policy.tenant
        routes = f.auth.routes
        policy = _c02_policy(bank, routes, f.auth.actor, tenant, 90, f.now, "banking", publication_scope=True)

        def issue(question, correlation):
            now = monotonic_ns()
            left = (policy.authority_until - now) // 1_000_000_000
            return _issue_c02_request(bank, routes, f.auth.actor, tenant, left, now, "banking", question, correlation)

        self.binding = replace(f.binding, bank=bank, policy=policy, issue_request=issue, trace_tool=None)
        f.app.state.adviser_read = {"fixture": self.binding}

    async def once(self, question):
        f = self.f
        data = await f.open(await f.submit(question=question))
        self.assertEqual((await f.get(data, "fixture_detail"))["status"], "ok")
        self.assertEqual(
            (await f.tool("close_get", {"session_id": data["session_id"], "bank_id": "fixture"}))["status"], "ok"
        )
        await f.wait_clean()
        return data

    def signed_registry(self):
        path = self.root / "roster.json"
        key = Ed25519PrivateKey.generate()
        now = datetime.now(UTC)
        digest = sha256(b"controlled reusable publication").hexdigest()
        row = dict(
            profile=str(self.root / "profile.json"),
            private=str(self.root),
            publication=str(self.root / "publication.json"),
            sha256=digest,
            approval_ref="controlled fixture only",
            approved_at=now.isoformat(),
            expires_at=(now + timedelta(seconds=90)).isoformat(),
        )

        def prepare(spec, approval, approved_at, expires_at, legacy_claim):
            # Real signed registry lifecycle; the underlying bank transport
            # remains controlled, not a network request or real owner approval.
            self.assertEqual(spec[-1], digest)
            self.assertEqual(approval, row["approval_ref"])
            self.assertIsNotNone(legacy_claim)
            return "fixture", self.binding

        manager = OwnerPublicationManager(path, key.public_key().public_bytes_raw().hex(), prepare)

        def write(revision, rows):
            body = {"version": 1, "purpose": "shahab-local-owner-publications", "revision": revision, "banks": rows}
            path.write_bytes(_management_bytes({"body": body, "signature": key.sign(_management_bytes(body)).hex()}))

        return manager, write, row

    async def test_three_questions_new_budget_no_republication_or_restart(self):
        f = self.f
        manager, write, row = self.signed_registry()
        write(1, [row])
        f.app.state.adviser_read = manager.refresh(initial=True)
        f.app.state.adviser_refresh = manager.refresh
        async with f.running():
            tunnel, server = f.tunnel, f.app.state.adviser_server
            for question in ("Contact?", "Details?", "Contact?"):
                before = (await f.tool("list_routes"))["data"]["available_banks"]
                self.assertEqual([row["bank_id"] for row in before], ["fixture"])
                await self.once(question)
                self.assertIs(f.app.state.adviser_read["fixture"], self.binding)
            self.assertIs(f.tunnel, tunnel)
            self.assertIs(f.app.state.adviser_server, server)
            self.assertEqual([s.bank.requests for s in f.sessions], [2, 8, 2])
            self.assertEqual(len({s.bank.c02_assessment_sha256 for s in f.sessions}), 3)
            self.assertEqual(len({s.bank.binding() for s in f.sessions}), 3)
            self.assertEqual({s.bank.continuation_binding() for s in f.sessions}, {self.binding.bank.binding()})
            receipts = [r for _, r in f.receipts]
            self.assertEqual(len(receipts), 3)
            self.assertEqual(len({r.session for r in receipts}), 3)
            self.assertEqual(len({r.c02_assessment_sha256 for r in receipts}), 3)
            self.assertEqual([r.c02_budget["requests"] for r in receipts], [2, 8, 2])
            self.assertEqual({r.publication_identity for r in receipts}, {self.binding.bank.binding()})
            self.assertEqual([(r.calls, r.requests, r.decoded_bytes) for r in receipts], [(1, 1, 3)] * 3)
            self.assertTrue(all(r.settled and r.completed for r in receipts))
            self.assertEqual(list(self.root.glob("c02-claimed-*")), [])
            # Revocation must prevent a new question and not dispatch it.
            self.assertEqual(manager.revision, 1)
            write(2, [])
            async with asyncio.timeout(6):
                while f.app.state.adviser_read:
                    await asyncio.sleep(0.01)
            self.assertEqual(manager.revision, 2)
            self.assertEqual((await f.submit())["status"], "blocked")
            self.assertEqual((await f.tool("list_routes"))["data"]["available_banks"], [])
            self.assertEqual(len(f.sessions), 3)
            write(3, [row])
            self.assertIsNone(manager.refresh())  # explicitly revoked digest stays retired

    async def test_issuer_cannot_expand_publication_budget_or_scope(self):
        f = self.f
        original = self.binding.issue_request

        def excessive(question, correlation):
            bank, policy = original(question, correlation)
            limits = {**bank.c02_limits, "requests": CEILING["requests"] + 1}
            bank = replace(bank, requests=limits["requests"], c02_limits=limits)
            return bank, replace(policy, requests=limits["requests"], mcp_binding=bank.binding())

        f.app.state.adviser_read = {"fixture": replace(self.binding, issue_request=excessive)}
        async with f.running():
            self.assertEqual((await f.submit())["status"], "blocked")
            self.assertEqual(f.sessions, [])

    async def test_expiry_denies_new_request(self):
        f = self.f
        async with f.running():
            await self.once("Contact?")
            expired = replace(self.binding, policy=replace(self.binding.policy, consent_until=0, authority_until=0))
            f.app.state.adviser_read = {"fixture": expired}
            self.assertEqual((await f.submit())["status"], "blocked")
            self.assertEqual((await f.tool("list_routes"))["data"]["available_banks"], [])
            self.assertEqual(len(f.sessions), 1)
