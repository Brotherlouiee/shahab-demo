"""M03-T16 R1. Existing alpha Core fixture, real SessionV2/Host/worker,
mock HTTP transport. No bank traffic or operational profiles/settings."""

import asyncio
import json
import sys
import tempfile
import time
import unittest
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import unified_local_runtime as runtime
from pydantic import ValidationError
from shahab_mcp_core import server
from shahab_mcp_core.source import SourceClient

from backend.app.accounts.access import AccountAccess, MockOtpProvider
from backend.app.accounts.public_read import Denied, ReadPolicyV1, ReadScope, Route
from backend.app.application.mcp_session import PublishedBank, SessionV2
from backend.app.application.tunnel_session import AdviserTunnel

sys.path.insert(0, str(runtime.get.HERE.parent.parent / "tests_candidate"))
from test_mission_offline_development import fixture


def digest(b):
    return sha256(b).hexdigest()


class ControlledSession(SessionV2):
    def __init__(self, path, receipts, mutate=None, *, source_timeout=False, only_timeout=False, multi_contact=False):
        # The existing public GET component fixture uses the reserved .example.org
        # domain, exactly as test_mission_public_get.bundle does.
        data = json.loads(json.dumps(fixture("alpha", "alpha")).replace(".example.test", ".example.org"))
        profile = data["profile"]
        self.source_timeout = source_timeout
        self.only_timeout = only_timeout
        self.clock = [0.0]
        self.timeout_url = "https://alpha.example.org/slow-service"
        if source_timeout:
            profile["source_routes"]["services"] = [self.timeout_url] + (
                [] if only_timeout else profile["source_routes"]["services"]
            )
        if multi_contact:
            # Offline fixture only: two distinct exact public contact sources,
            # matching the real sequential operation shape without reproducing
            # or forcing external timing.
            extra = "https://alpha.example.org/contact-secondary"
            profile["source_routes"]["contact"].append(extra)
            data["fixtures"].append(
                {
                    "url": extra,
                    "body": '<main><a href="tel:02112345678">Secondary contact</a></main>',
                    "content_type": "text/html",
                }
            )
        self.fixtures = {f["url"]: f for f in data["fixtures"]}
        self.dispatches = []
        self.mutate = mutate
        c = runtime.get.runner.candidate
        artifact = dict(
            version=c.VERSION,
            wheel=digest(c.WHEEL.read_bytes()),
            manifest=digest(c.MANIFEST.read_bytes()),
            lock=digest(c.LOCK.read_bytes()),
        )
        raw = json.dumps(profile).encode()
        bank = PublishedBank(raw, digest(raw), artifact, runtime.code_pins(), 200, 100000000, 60, 200)
        seeds = {SourceClient.canonical_url(u) for urls in profile["source_routes"].values() for u in urls}
        routes = frozenset(
            Route("alpha-public", "alpha", n, u, (), "public-content", "public-read")
            for n in runtime.SPECS
            for u in seeds
        )
        access = AccountAccess(MockOtpProvider())
        token = access.verify_code(access.request_code("local-owner", "127.0.0.1"), "123456")
        actor = uuid4()
        access.bind_account(token, actor)
        exp = time.monotonic_ns() + 3600000000000
        self.policy = ReadPolicyV1(
            actor=actor,
            tenant=uuid4(),
            role="local-owner",
            plan="fixture",
            purpose="adviser.public",
            revision="fixture-r1",
            routes=routes,
            execution_allowed=True,
            consent_until=exp,
            authority_until=exp,
            ttl_ns=60000000000,
            requests=200,
            byte_limit=100000000,
            cost_limit=200,
            renewals=10,
            domain="alpha-public",
            experience_mode="adviser",
            published=routes,
            live_need=routes,
            plan_entitled=True,
            source_permitted=True,
            mcp_binding=bank.binding(),
        )
        super().__init__(
            ReadScope(access, token, lambda _: self.policy),
            dict.fromkeys(routes, 1),
            bank,
            runtime,
            path,
            receipts.append,
        )

    def respond(self, req):
        assert req.method == "GET"
        self.dispatches.append(str(req.url))
        if self.source_timeout and str(req.url) == self.timeout_url:
            self.clock[0] += 5.0
            raise httpx.ReadTimeout("controlled source timeout", request=req)
        assert str(req.url) in self.fixtures
        f = self.fixtures[str(req.url)]
        return httpx.Response(200, content=f["body"].encode(), headers={"content-type": f["content_type"]})

    async def _start(self, folder):
        self.host, pins = self._issue(folder)
        mailbox = self.host.channel()

        def capture(loaded, *, adapter, authorization_provider):
            self.adapter = adapter

        # Exercise the actual scoped worker, not a synthetic tool response.
        # Only the STDIO boundary is replaced by the in-process test adapter.
        with patch.object(server, "run_stdio", capture):
            await asyncio.to_thread(
                runtime.get.worker, folder, mailbox, pins, transport=httpx.MockTransport(self.respond)
            )
        if self.source_timeout:
            self.adapter.client._monotonic = lambda: self.clock[0]
        self.prefix = "alpha_"

        async def wait():
            return 0

        self.child = SimpleNamespace(stdin=SimpleNamespace(close=self.adapter.client.close), wait=wait, returncode=0)

    async def _rpc(self, method, params, **kwargs):
        assert method == "tools/call"
        response = await asyncio.to_thread(
            self.adapter.call, params["name"].removeprefix(self.prefix), params["arguments"]
        )
        content = response.model_dump(mode="json")
        if self.mutate:
            self.mutate(content)
        return {"isError": False, "structuredContent": content}


class ResultContractR1(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="r1-fixture-")
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.receipts = []

    async def malformed(self, mutate, exception=Denied):
        s = ControlledSession(self.root, self.receipts, mutate)
        with self.assertRaises(exception):
            async with s:
                await s.call("alpha_services", {})
        self.assertEqual(len(s.dispatches), 1)
        self.assertEqual(self.receipts[-1].requests, 1)
        self.assertFalse(self.receipts[-1].completed)
        self.assertTrue(self.receipts[-1].settled)

    async def test_settled_source_timeout_allows_distinct_source_and_partial_evidence(self):
        s = ControlledSession(self.root, self.receipts, source_timeout=True)
        async with s:
            await s.call("alpha_categories", {})
            result = await s.call("alpha_services", {})
            self.assertEqual(result["status"], "partial")
            self.assertEqual(result["freshness"], "live")
            self.assertEqual(result["sources"][-1]["error_code"], "deadline_exceeded")
            self.assertEqual(result["sources"][-1]["transport_kind"], "ReadTimeout")
            self.assertEqual(len(result["data"]["items"]), 1)
        self.assertEqual(s.dispatches, [s.timeout_url, "https://alpha.example.org/services"])
        self.assertEqual(self.receipts[-1].requests, 2)
        self.assertTrue(self.receipts[-1].completed and self.receipts[-1].settled)

    async def test_all_sources_timeout_keeps_typed_failure_and_not_completed(self):
        s = ControlledSession(self.root, self.receipts, source_timeout=True, only_timeout=True)
        with self.assertRaisesRegex(Denied, "public_source_deadline_exceeded"):
            async with s:
                await s.call("alpha_categories", {})
                await s.call("alpha_services", {})
        self.assertEqual(s.dispatches, [s.timeout_url])
        self.assertEqual(self.receipts[-1].requests, 1)
        self.assertEqual(self.receipts[-1].decoded_bytes, 0)
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_forged_timeout_row_stays_fatal(self):
        def corrupt(content):
            if content["status"] == "partial":
                content["sources"][-1]["requested_url"] = "https://alpha.example.org/services"

        s = ControlledSession(self.root, self.receipts, corrupt, source_timeout=True)
        with self.assertRaises(Denied):
            async with s:
                await s.call("alpha_services", {})
        self.assertEqual(self.receipts[-1].requests, 2)
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_live_without_evidence(self):
        await self.malformed(lambda c: c.update(sources=[]))

    async def test_invalid_tls(self):
        await self.malformed(lambda c: c["sources"][0].update(tls_verification="unverified"))

    async def test_invalid_http(self):
        await self.malformed(lambda c: c["sources"][0].update(status_code=403))

    async def test_foreign_source_outside_scope(self):
        def corrupt(c):
            c["sources"][0].update(
                url="https://beta.example.org/services",
                requested_url="https://beta.example.org/services",
                bank_id="beta",
            )

        await self.malformed(corrupt)

    async def test_incompatible_contract(self):
        await self.malformed(lambda c: c.pop("observed_at"), ValidationError)

    async def test_network_disguised_as_offline(self):
        await self.malformed(lambda c: c.update(freshness="offline", sources=[]))

    async def test_registry_foreign_after_valid_local(self):
        s = ControlledSession(self.root, self.receipts)
        with self.assertRaises(Denied):
            async with s:
                result = await s.call("alpha_categories", {})
                self.assertEqual(result["freshness"], "cached")
                path = s.adapter.registry.path
                raw = json.loads(path.read_bytes())
                raw["bank_id"] = "beta"
                path.write_text(json.dumps(raw), encoding="utf-8")
                await s.call("alpha_sitemap", {})
        self.assertEqual(s.dispatches, [])
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_forged_derived_provenance(self):
        s = ControlledSession(self.root, self.receipts)

        def corrupt(c):
            c["data"]["items"][0].update(
                snippet_source_url="https://beta.example.org/forged", snippet_source_sha256="0" * 64, snippet="forged"
            )

        with self.assertRaises(Denied):
            async with s:
                first = await s.call("alpha_services", {})
                s.mutate = corrupt
                await s.call("alpha_search", {"query": first["data"]["items"][0]["title"]})
        self.assertEqual(len(s.dispatches), 1)
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_alpha_local_tunnel_accounting(self):
        s = ControlledSession(self.root, self.receipts)
        tunnel = AdviserTunnel()
        ready = await tunnel.submit(s, "Configured public categories", "r1-local", self.receipts)
        handle = ready["session_id"]
        await tunnel.start(handle, "alpha")
        result = await tunnel.call_get(handle, "alpha", "alpha_categories", {})
        self.assertEqual(result["result"]["freshness"], "cached")
        result = await tunnel.close()
        self.assertEqual(result["technical"], "LOCAL_ACCOUNTING_PASS")
        self.assertEqual((result["calls"], result["requests"], result["decoded_bytes"]), (1, 0, 0))
        self.assertTrue(self.receipts[-1].settled and self.receipts[-1].completed)
        self.assertEqual(s.dispatches, [])

    async def test_revoked_local_cannot_complete(self):
        s = ControlledSession(self.root, self.receipts)
        with self.assertRaises(Denied):
            async with s:
                await s.call("alpha_categories", {})
                s.policy = None
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)
        self.assertEqual(s.dispatches, [])
