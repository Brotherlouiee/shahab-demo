"""P04 controlled native Backend composition. No HTTP or live acceptance."""

import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import unified_local_runtime as runtime
from shahab_mcp_core.parsers import entity_id
from test_p08_r2_e2e import (
    REQUEST,
    REQUEST_MID,
    REQUEST_WIRE,
    RESPONSE_MID,
    RESPONSE_WIRE,
    WORK_IN,
    WORK_OUT,
    native_spec,
)
from test_p17_get_documents import get_setup
from test_payload import payload_plan
from test_read_flow import fixture

from backend.app.accounts.access import AccountAccess, MockOtpProvider
from backend.app.accounts.public_read import Denied, ReadPolicyV1, ReadScope, Route
from backend.app.application.mcp_session import PublishedBank, SessionV2
from scripts import phase2_tunnel_host as publisher

core = Path(runtime.get.runner.HERE).resolve().parents[1]


def make_session(private, receipt, *, get_document=False):
    f = private / "fixture-input"
    f.mkdir()
    p, plan, loaded, path, profile = fixture(f)
    if get_document:
        rule = get_setup(p, "pdf")
        rule["operation"] = "read_document"
    else:
        rule = payload_plan(p, "json", "application/json", {"q": {"$field": "q"}})
        step = rule["steps"][0]
        step["wire"] = dict(
            version="1.1",
            request=["gzip", "deflate"],
            response=["gzip", "deflate"],
            raw_limit=len(RESPONSE_WIRE),
            ratio=100,
        )
        rule["quota"] = dict(outbound=len(REQUEST_WIRE), raw=len(RESPONSE_WIRE), streams=1)
        rule["resource_policy_v1"] = dict(
            version=1,
            step_limits={
                step["id"]: dict(
                    representation_bytes=len(REQUEST),
                    encode_intermediate_bytes=[len(REQUEST_MID)],
                    decode_intermediate_bytes=[len(RESPONSE_MID)],
                )
            },
            codec_input_bytes_total=WORK_IN,
            codec_output_bytes_total=WORK_OUT,
            managed_live_bytes=1024 * 1024,
            runtime_memory=native_spec(),
            r2_capacity={"fields": 8192, "layers": 4, "ratio_max": 1000},
        )
    # Existing controlled fixture, never a live publication. Change its reserved
    # test hostname for the Backend's existing offline structural checks only.
    rule = json.loads(json.dumps(rule).replace(".example.test", ".example.org"))
    rule["evidence"] = "controlled-p04-native-composition-no-network"
    raw = profile.read_bytes().replace(b".example.test", b".example.org")
    prof = json.loads(raw)
    seed = prof["source_routes"]["branches"][0]
    if get_document:
        seed = rule["steps"][0]["url"]
        prof["source_routes"]["documents"] = [seed]
        prof["read_contracts"] = {"read_document": rule["contract"]}
        rule["filters"] = {"document_id": entity_id(prof["bank_id"], "document", seed)}
        raw = json.dumps(prof).encode()
    c = runtime.get.runner.candidate

    def digest(b):
        return hashlib.sha256(b).hexdigest()

    artifact = dict(
        version=c.VERSION,
        wheel=digest(c.WHEEL.read_bytes()),
        manifest=digest(c.MANIFEST.read_bytes()),
        lock=digest(c.LOCK.read_bytes()),
    )
    code = dict(runtime.code_pins())
    for name in [
        "requirements-post-optional-v2.lock",
        "requirements-post-legacy.lock",
        "requirements-post-formats.lock",
        "resource_runtime.py",
        "resource_gate.py",
        "resource_verify.py",
        "resource_reconcile.py",
    ]:
        code[name] = digest((core / "scripts" / name).read_bytes())
    args = runtime.get.runner.selection(rule)
    route = Route(
        "alpha-public",
        "alpha",
        rule["operation"],
        rule["steps"][-1]["url"],
        tuple(sorted(args.items())),
        "public-content",
        "public-read",
    )
    routes = frozenset({route})
    bank = PublishedBank(
        raw, digest(raw), artifact, code, 10, 65536, 60, 1, read_contract=json.dumps(rule).encode(), seed=seed
    )
    access = AccountAccess(MockOtpProvider())
    actor = uuid4()
    token = access.verify_code(access.request_code("local-owner", "127.0.0.1"), "123456")
    access.bind_account(token, actor)
    end = time.monotonic_ns() + 120_000_000_000
    policy = ReadPolicyV1(
        actor=actor,
        tenant=uuid4(),
        role="local-owner",
        plan="controlled-only",
        purpose="adviser.public",
        revision="native-composition-offline",
        routes=routes,
        execution_allowed=True,
        consent_until=end,
        authority_until=end,
        ttl_ns=60_000_000_000,
        requests=10,
        byte_limit=65536,
        cost_limit=10,
        renewals=1,
        domain="alpha-public",
        experience_mode="adviser",
        published=routes,
        live_need=routes,
        plan_entitled=True,
        source_permitted=True,
        mcp_binding=bank.binding(),
    )
    scope = ReadScope(access, token, lambda _: policy)
    return SessionV2(scope, {route: 1}, bank, runtime, private, receipt.append)


class NativePostComposition(unittest.IsolatedAsyncioTestCase):
    def needs_native(self):
        if sys.platform.startswith("linux") and not os.environ.get("SHAHAB_R2_CGROUP_ROOT"):
            self.skipTest("No delegated Linux cgroup: native composition BLOCKED, not PASS")

    async def verify_native(self, s, receipts):
        controller = None
        # No tool dispatch is intentionally performed: POST completion must be
        # false despite successful native startup and independent cleanup.
        with self.assertRaisesRegex(Denied, "incomplete"):
            async with s:
                self.assertIsNotNone(s.host.resource_runtime)
                controller = s.host.resource_runtime
                self.assertIsNone(s.job)
                self.assertEqual(s.host.requests, 0)
                self.assertFalse(s.host.failure)
                self.assertTrue(any(g["pid"] == s.child.pid for g in controller.gates.values()))
                self.assertTrue(controller.native.member(s.child.pid))
        self.assertIsNotNone(controller.final_evidence)
        self.assertEqual(
            controller.final_evidence.get("active_processes", len(controller.final_evidence.get("members", []))), 0
        )
        self.assertIsNone(controller.failure)
        self.assertEqual(len(receipts), 1)
        self.assertTrue(receipts[0].settled)
        self.assertFalse(receipts[0].completed)
        self.assertEqual(receipts[0].requests, 0)

    async def test_native_initializer_and_cleanup_without_dispatch(self):
        self.needs_native()
        with tempfile.TemporaryDirectory(prefix="p04-native-backend-start-") as td:
            receipts = []
            s = make_session(Path(td).resolve(), receipts)
            await self.verify_native(s, receipts)

    async def test_missing_native_pin_denied_before_worker(self):
        with tempfile.TemporaryDirectory(prefix="p04-native-backend-denial-") as td:
            receipts = []
            s = make_session(Path(td).resolve(), receipts)
            code = dict(s.bank.code)
            code.pop("resource_gate.py")
            s.bank = replace(s.bank, code=code)
            original = s.scope._current
            policy = replace(original(s.scope._actor()), mcp_binding=s.bank.binding())
            s.scope._current = lambda _: policy
            with self.assertRaises(Denied):
                async with s:
                    self.fail("missing gate pin admitted")
            self.assertIsNone(s.child)
            self.assertIsNone(s.host)
            self.assertEqual(receipts, [])

    async def test_c02_publisher_preserves_reviewed_native_contract(self):
        await self.verify_published_native_contract(get_document=False)

    async def test_c02_publisher_preserves_reviewed_get_document_contract(self):
        await self.verify_published_native_contract(get_document=True)

    async def verify_published_native_contract(self, *, get_document):
        self.needs_native()
        with tempfile.TemporaryDirectory(prefix="p04-native-post-publisher-") as td:
            private = Path(td).resolve()
            receipts = []
            s = make_session(private, receipts, get_document=get_document)
            r = json.loads(s.bank.read_contract)
            raw = s.bank.profile
            profile = json.loads(raw)

            def digest(b):
                return hashlib.sha256(b).hexdigest()

            code = dict(runtime.code_pins())
            names = [
                "requirements-post-optional-v2.lock",
                "requirements-post-formats.lock",
                "resource_runtime.py",
                "resource_gate.py",
                "resource_verify.py",
                "resource_reconcile.py",
            ]
            legacy = runtime.get.runner.legacy_lock(r)
            if legacy:
                names.append(legacy.name)
            code.update({n: digest((core / "scripts" / n).read_bytes()) for n in names})
            approval = {
                "status": "APPROVED",
                "policy": publisher._T20_POLICY,
                "approval_ref": "CONTROLLED_ONLY_NOT_OWNER_APPROVAL",
                "bank": profile["bank_id"],
                "artifact": dict(s.bank.artifact),
                "code": code,
                "profile_digest": digest(raw),
                "backend_app_sha256": publisher._backend_app_digest(),
                "catalog_scopes": [],
                "selected_scopes": [],
                "redirects": [],
                "read_contract": r,
                "seed": s.bank.seed,
                "c02_assessment": {
                    "policy": "ADR-RAG-10",
                    "complexity": "fixture",
                    "risk": "fixture",
                    "information_need": "fixture",
                    "evaluation_basis": "offline fixture",
                    "request_class": "fixture",
                },
                "limits": dict(
                    requests=10,
                    calls=1,
                    decoded_bytes=65536,
                    seconds=60,
                    per_response_bytes=4096,
                    cost_limit=10,
                    renewals=1,
                    authority_seconds=120,
                    cache_ttl=0,
                    max_redirects=0,
                    generation_seconds=60,
                ),
            }
            path = private / "fixture-publication.json"
            content = json.dumps(approval, sort_keys=True).encode()
            path.write_bytes(content)
            h = digest(content)
            with patch.dict(publisher._C02_APPROVALS, {h: approval["approval_ref"]}, clear=True):
                b = publisher._published_bank(runtime, raw, profile, private, path, h)
            self.assertEqual(json.loads(b.read_contract), r)
            self.assertEqual(b.code, code)
            self.assertEqual(b.seed, s.bank.seed)
            if get_document:
                self.assertEqual(r["operation"], "read_document")
                self.assertEqual([step["method"] for step in r["steps"]], ["GET"])
                self.assertIsNone(b.signing)
                self.assertIsNone(b.durable)
                # No mutation method becomes authorized by an exact digest.
                r["steps"][0]["method"] = "PUT"
                bad_content = json.dumps(approval, sort_keys=True).encode()
                path.write_bytes(bad_content)
                bad_digest = digest(bad_content)
                with patch.dict(publisher._C02_APPROVALS, {bad_digest: approval["approval_ref"]}, clear=True):
                    with self.assertRaises(ValueError):
                        publisher._published_bank(runtime, raw, profile, private, path, bad_digest)
                r["steps"][0]["method"] = "GET"
            # Missing native component inside an otherwise independently
            # pinned fixture publication must be rejected at publication.
            approval["code"].pop("resource_gate.py")
            content = json.dumps(approval, sort_keys=True).encode()
            path.write_bytes(content)
            bad = digest(content)
            with patch.dict(publisher._C02_APPROVALS, {bad: approval["approval_ref"]}, clear=True):
                with self.assertRaises(ValueError):
                    publisher._published_bank(runtime, raw, profile, private, path, bad)
            # Exercise the actual C02-bound read contract through native worker
            # initialize and list-tools, not a local replacement for live bank calls.
            s.bank = b
            original = s.scope._current
            policy = replace(original(s.scope._actor()), mcp_binding=b.binding())
            s.scope._current = lambda _: policy
            await self.verify_native(s, receipts)
