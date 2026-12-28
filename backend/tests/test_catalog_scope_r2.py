"""M03-T17 R2, isolated fixtures only. Uses existing R1 test harness.
No operational policy, manifest, Core package, or network access."""

import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import httpx
from shahab_mcp_core.models import response

from backend.app.accounts.public_read import Denied
from backend.tests.test_result_contract_r1 import ControlledSession, Route, runtime


class ScopedSession(ControlledSession):
    def __init__(self, path, receipts, known=False, request_limit=200):
        super().__init__(path, receipts)
        # Reuse the existing alpha fixture; move its two secondary resources
        # under non-root path families to exercise a different URL structure
        # from Tourism. This never changes the approved real bank profile.
        self.fixtures = {
            url.replace("/loan", "/products/loan-17").replace("/terms.csv", "/files/terms-17.csv"): {
                **f,
                "body": f["body"]
                .replace('href="/loan"', 'href="/products/loan-17"')
                .replace('href="/terms.csv"', 'href="/files/terms-17.csv"'),
            }
            for url, f in self.fixtures.items()
        }
        self.loan = "https://alpha.example.org/products/loan-17"
        self.doc = "https://alpha.example.org/files/terms-17.csv"
        self.parent = "https://alpha.example.org/services"
        document_parent = "https://alpha.example.org/documents"

        def scope(tool, bucket, arg, parent, prefix):
            return dict(
                scope_id=tool + "-alpha",
                ref="approved-isolated-fixture",
                bank="alpha",
                tool=tool,
                bucket=bucket,
                id_arg=arg,
                parent=parent,
                host="alpha.example.org",
                path_prefix=prefix,
                query="none",
                operation="read_source",
                method="GET",
                parent_evidence="same_session",
            )

        scopes = (
            scope("service_details", "services", "service_id", self.parent, "/products/"),
            scope("read_document", "documents", "document_id", document_parent, "/files/"),
        )
        routes = set(self.prices)
        if known:
            routes.add(
                Route("alpha-public", "alpha", "service_details", self.loan, (), "public-content", "public-read")
            )
            routes.add(Route("alpha-public", "alpha", "read_document", self.doc, (), "public-content", "public-read"))
            self.bank = replace(
                self.bank, catalog=((self.loan, self.parent), (self.doc, document_parent)), requests=request_limit
            )
        else:
            self.bank = replace(self.bank, catalog_scopes=scopes, requests=request_limit)
        self.prices = dict.fromkeys(routes, 1)
        routes = frozenset(routes)
        self.policy = replace(
            self.policy,
            routes=routes,
            published=routes,
            live_need=routes,
            requests=request_limit,
            mcp_binding=self.bank.binding(),
        )
        self.injection = None
        self.redirect = False

    def respond(self, req):
        if self.redirect and str(req.url) == self.loan:
            self.dispatches.append(str(req.url))
            return httpx.Response(302, headers={"Location": "https://beta.example.org/escape"})
        return super().respond(req)

    async def _rpc(self, method, params, **kwargs):
        if self.injection is not None and params["name"] == "alpha_service_details":
            # Simulated untrusted worker proposal, actual Provider/Host reserve.
            # No network dispatch is attempted; exact decision is tested.
            a = dict(
                bank_id="alpha",
                operation="read_source",
                exact_url=self.loan,
                method="GET",
                request_bytes=0,
                max_response_bytes=65536,
                deadline_seconds=1,
            )
            a.update(self.injection)
            provider = self.adapter.authorization_provider
            token = await asyncio.to_thread(provider.reserve_dispatch, **a)
            assert token is None, "unsafe reserve accepted"
            result = response("blocked", error={"code": "fixture_reserve_denied", "message": "Host denied proposal"})
            return {"isError": False, "structuredContent": result.model_dump(mode="json")}
        return await super()._rpc(method, params, **kwargs)


class DynamicCatalogR2(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="r2-fixture-")
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.receipts = []

    def session(self, **kw):
        return ScopedSession(self.root, self.receipts, **kw)

    async def first(self, s):
        listing = await s.call("alpha_services", {})
        return listing["data"]["items"][0]

    def closed(self, requests, completed):
        r = self.receipts[-1]
        self.assertEqual(r.requests, requests)
        self.assertEqual(r.completed, completed)
        self.assertTrue(r.settled)
        print(
            "R2_RECEIPT",
            dict(calls=r.calls, requests=r.requests, bytes=r.decoded_bytes, settled=r.settled, completed=r.completed),
            flush=True,
        )

    def overlapping(self, *, same_parent=False):
        s = self.session()
        original = s.bank.catalog_scopes[0]
        alternative = dict(
            original,
            scope_id="service-details-alternative",
            parent=s.parent if same_parent else "https://alpha.example.org/documents",
        )
        s.bank = replace(s.bank, catalog_scopes=(*s.bank.catalog_scopes, alternative))
        s.policy = replace(s.policy, mcp_binding=s.bank.binding())
        return s

    async def test_overlapping_catalog_scopes_resolve_verified_parent(self):
        s = self.overlapping()
        async with s:
            item = await self.first(s)
            self.assertEqual(len([r for r in s.host.p["catalog_scopes"] if r["tool"] == "service_details"]), 2)
            result = await s.call("alpha_service_details", {"service_id": item["service_id"]})
            self.assertEqual(result["status"], "ok")
            events = [json.loads(line) for line in s.host.audit.read_text().splitlines()]
            self.assertEqual(
                [e["scope_id"] for e in events if e["event"] == "catalog_witness_verified"],
                ["service_details-alpha"],
            )
        self.closed(2, True)
        self.assertEqual(s.dispatches, [s.parent, s.loan])

    async def test_overlapping_catalog_scopes_still_deny_ambiguous_parent(self):
        s = self.overlapping(same_parent=True)
        with self.assertRaises(Denied):
            async with s:
                item = await self.first(s)
                await s.call("alpha_service_details", {"service_id": item["service_id"]})
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(1, False)

    async def test_overlapping_catalog_scopes_still_deny_wrong_id(self):
        s = self.overlapping()
        with self.assertRaises(Denied):
            async with s:
                await self.first(s)
                s.injection = {}
                await s.call("alpha_service_details", {"service_id": "f" * 24})
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(1, False)

    async def test_known_exact_catalog(self):
        s = self.session(known=True)
        async with s:
            self.assertEqual(len(s.host.p["catalog_reads"]), 2)
            self.assertFalse(s.host.p.get("catalog_scopes"))
            item = await self.first(s)
            self.assertEqual(
                (await s.call("alpha_service_details", {"service_id": item["service_id"]}))["status"], "ok"
            )
            docs = await s.call("alpha_documents", {})
            self.assertEqual(
                (await s.call("alpha_read_document", {"document_id": docs["data"]["items"][0]["document_id"]}))[
                    "status"
                ],
                "ok",
            )
        self.closed(4, True)
        self.assertEqual(len(s.dispatches), 4)

    async def test_unknown_alpha_two_chains(self):
        s = self.session()
        async with s:
            p = s.host.p
            self.assertNotIn(s.loan, p["seeds"])
            self.assertNotIn(s.doc, p["seeds"])
            self.assertFalse(p.get("catalog_reads"))
            self.assertNotIn(s.loan, json.dumps(p))
            self.assertNotIn(s.doc, json.dumps(p))
            item = await self.first(s)
            self.assertEqual(
                (await s.call("alpha_service_details", {"service_id": item["service_id"]}))["status"], "ok"
            )
            docs = await s.call("alpha_documents", {})
            self.assertEqual(
                (await s.call("alpha_read_document", {"document_id": docs["data"]["items"][0]["document_id"]}))[
                    "status"
                ],
                "ok",
            )
            events = [json.loads(line) for line in s.host.audit.read_text().splitlines()]
            self.assertEqual(sum(e["event"] == "catalog_witness_verified" for e in events), 2)
            self.assertEqual(
                {e["scope_id"] for e in events if e["event"] == "catalog_witness_verified"},
                {"service_details-alpha", "read_document-alpha"},
            )
        self.closed(4, True)
        self.assertEqual(len(s.dispatches), 4)

    async def denied_injection(self, change, wrong_id=False):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                item = await self.first(s)
                s.injection = change
                await s.call("alpha_service_details", {"service_id": "f" * 24 if wrong_id else item["service_id"]})
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(1, False)

    async def test_identifier_mismatch(self):
        await self.denied_injection({}, wrong_id=True)

    async def test_injected_url(self):
        await self.denied_injection({"exact_url": "https://alpha.example.org/products/other"})

    async def test_outside_path(self):
        await self.denied_injection({"exact_url": "https://alpha.example.org/products-other/loan"})

    async def test_outside_host(self):
        await self.denied_injection({"exact_url": "https://beta.example.org/products/loan-17"})

    async def test_wrong_method(self):
        await self.denied_injection({"method": "POST"})

    async def test_wrong_operation(self):
        await self.denied_injection({"operation": "read_selected_destination"})

    async def test_traversal(self):
        await self.denied_injection({"exact_url": "https://alpha.example.org/products/%2e%2e/loan-17"})

    async def test_query(self):
        await self.denied_injection({"exact_url": "https://alpha.example.org/products/loan-17?target=other"})

    async def denied_witness(self, kind):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                item = await self.first(s)
                row = s.adapter.registry.get("services", item["service_id"])
                root = s.folder / "evidence/raw"
                digest = row["source_sha256"]
                if kind == "hash":
                    p = root / (digest + ".body")
                    data = p.read_bytes()
                    p.write_bytes(bytes([data[0] ^ 1]) + data[1:])
                elif kind in ("stale", "bank"):
                    p = root / (digest + ".json")
                    meta = json.loads(p.read_bytes())
                    for o in meta["observations"]:
                        if kind == "stale":
                            o["observed_at"] = "2000-01-01T00:00:00+00:00"
                        else:
                            o["bank_id"] = "beta"
                    p.write_text(json.dumps(meta), encoding="utf-8")
                elif kind == "worker":
                    key = next(k for k in s.host.catalog_parents if k[1] == s.parent)
                    s.host.catalog_parents[("other-worker", s.parent)] = s.host.catalog_parents.pop(key)
                await s.call("alpha_service_details", {"service_id": item["service_id"]})
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(1, False)

    async def test_raw_hash(self):
        await self.denied_witness("hash")

    async def test_stale_witness(self):
        await self.denied_witness("stale")

    async def test_foreign_bank_witness(self):
        await self.denied_witness("bank")

    async def test_other_worker_witness(self):
        await self.denied_witness("worker")

    async def test_generation_context(self):
        # Direct Host component negative; this is not an Agent call.
        s = self.session()
        async with s:
            item = await self.first(s)
            owner = next(k[0] for k in s.host.catalog_parents if k[1] == s.parent)
            a = dict(
                bank_id="alpha",
                operation="read_source",
                exact_url=s.loan,
                method="GET",
                request_bytes=0,
                max_response_bytes=65536,
                deadline_seconds=1,
            )
            ctx = (
                "service_details-alpha",
                "alpha",
                "service_details",
                item["service_id"],
                s.parent,
                "foreign-generation",
            )
            decision = runtime.get.authority.Host.handle(s.host, owner, "reserve", a, catalog_context=ctx)
            self.assertFalse(decision)
            self.assertEqual(s.host.requests, 1)
        self.closed(1, True)

    async def test_redirect_denied(self):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                item = await self.first(s)
                s.redirect = True
                await s.call("alpha_service_details", {"service_id": item["service_id"]})
        self.assertEqual(s.dispatches, [s.parent, s.loan])
        self.closed(2, False)

    async def test_revocation_after_parent(self):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                item = await self.first(s)
                s.policy = None
                await s.call("alpha_service_details", {"service_id": item["service_id"]})
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(1, False)

    async def test_budget_after_parent(self):
        s = self.session(request_limit=1)
        with self.assertRaises(Denied):
            async with s:
                item = await self.first(s)
                await s.call("alpha_service_details", {"service_id": item["service_id"]})
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(1, False)
