"""Catalog redirect regression of a real 302 failure; controlled only."""

import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import httpx

from backend.app.accounts.public_read import Denied
from backend.tests.test_catalog_scope_r2 import ScopedSession


class RedirectSession(ScopedSession):
    def __init__(self, path, receipts, *, short_scope=False, approved=False, target=None, request_limit=200):
        super().__init__(path, receipts, request_limit=request_limit)
        self.short = "https://alpha.example.org/s/loan-17"
        self.destination = self.loan
        self.redirect_target = target or self.destination
        f = self.fixtures[self.parent]
        self.fixtures[self.parent] = {**f, "body": f["body"].replace('href="/products/loan-17"', 'href="/s/loan-17"')}
        if short_scope:
            scope = dict(self.bank.catalog_scopes[0], scope_id="service-details-short-alpha", path_prefix="/s/")
            profile = json.loads(self.bank.profile)
            profile["runtime"]["max_redirects"] = 4
            from hashlib import sha256

            raw = json.dumps(profile).encode()
            self.bank = replace(
                self.bank,
                catalog_scopes=(*self.bank.catalog_scopes, scope),
                profile=raw,
                profile_digest=sha256(raw).hexdigest(),
            )
        if approved:
            self.bank = replace(self.bank, redirects=({"from": self.short, "to": self.destination, "status": 302},))
        self.policy = replace(self.policy, mcp_binding=self.bank.binding())

    def respond(self, req):
        if str(req.url) == self.short:
            self.dispatches.append(str(req.url))
            return httpx.Response(302, headers={"Location": self.redirect_target}, content=b"")
        return super().respond(req)


class CatalogRedirect(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="catalog-redirect-")
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.receipts = []

    async def detail(self, s):
        listing = await s.call("alpha_services", {})
        item = next(i for i in listing["data"]["items"] if i["url"] == s.short)
        return await s.call("alpha_service_details", {"service_id": item["service_id"]})

    async def test_unapproved_short_url_denied(self):
        s = RedirectSession(self.root, self.receipts)
        with self.assertRaises(Denied):
            async with s:
                await self.detail(s)
        self.assertEqual(s.dispatches, [s.parent])
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_short_with_no_redirect_authority_denied(self):
        s = RedirectSession(self.root, self.receipts, short_scope=True)
        with self.assertRaises(Denied):
            async with s:
                await self.detail(s)
        self.assertEqual(s.dispatches, [s.parent, s.short])
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_reviewed_redirect_and_continuation(self):
        s = RedirectSession(self.root, self.receipts, short_scope=True, approved=True)
        async with s:
            result = await self.detail(s)
            self.assertEqual(result["status"], "ok")
            source = result["sources"][0]
            self.assertEqual(source["requested_url"], s.short)
            self.assertEqual(source["url"], s.destination)
            self.assertEqual(source["network_attempts"], 2)
            self.assertEqual(len(source["redirect_chain"]), 1)
            self.assertEqual((await s.call("alpha_contact", {}))["status"], "ok")
            events = [json.loads(line) for line in s.host.audit.read_text().splitlines()]
            self.assertEqual(sum(e["event"] == "catalog_redirect_authorized" for e in events), 1)
            self.assertEqual(sum(e["event"] == "catalog_redirect_followed" for e in events), 1)
        self.assertEqual(self.receipts[-1].calls, 3)
        self.assertEqual(self.receipts[-1].requests, 4)
        self.assertTrue(self.receipts[-1].settled)
        self.assertTrue(self.receipts[-1].completed)

    async def test_wrong_redirect_target_denied(self):
        s = RedirectSession(
            self.root, self.receipts, short_scope=True, approved=True, target="https://alpha.example.org/products/other"
        )
        with self.assertRaises(Denied):
            async with s:
                await self.detail(s)
        self.assertEqual(s.dispatches, [s.parent, s.short])
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_redirect_without_active_reservation_denied(self):
        s = RedirectSession(self.root, self.receipts, short_scope=True, approved=True)
        async with s:
            listing = await s.call("alpha_services", {})
            item = next(i for i in listing["data"]["items"] if i["url"] == s.short)
            # Direct Host probe is neither tool output nor network dispatch.
            result = await asyncio.to_thread(
                s.adapter.authorization_provider.authorize_redirect,
                bank_id="alpha",
                session_id=s.adapter.session_id,
                operation="read_source",
                current_url=s.short,
                target_url=s.destination,
                status_code=302,
                method="GET",
            )
            self.assertFalse(result)
            self.assertEqual(s.dispatches, [s.parent])
            outcome = await s.call("alpha_service_details", {"service_id": item["service_id"]})
            self.assertEqual(outcome["status"], "ok")
        self.assertTrue(self.receipts[-1].completed)

    async def test_budget_does_not_allow_redirect_destination(self):
        s = RedirectSession(self.root, self.receipts, short_scope=True, approved=True, request_limit=2)
        with self.assertRaises(Denied):
            async with s:
                await self.detail(s)
        self.assertEqual(s.dispatches, [s.parent, s.short])
        self.assertEqual(self.receipts[-1].requests, 2)
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)

    async def test_forged_result_redirect_chain_rejected(self):
        s = RedirectSession(self.root, self.receipts, short_scope=True, approved=True)

        def mutate(content):
            if content.get("sources") and content["sources"][0]["requested_url"] == s.short:
                content["sources"][0]["redirect_chain"][0]["status_code"] = 301

        s.mutate = mutate
        with self.assertRaises(Denied):
            async with s:
                await self.detail(s)
        self.assertEqual(s.dispatches, [s.parent, s.short, s.destination])
        self.assertTrue(self.receipts[-1].settled)
        self.assertFalse(self.receipts[-1].completed)
