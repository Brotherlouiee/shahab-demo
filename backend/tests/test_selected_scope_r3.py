"""T18 R3 direct controlled acceptance; no actual bank traffic."""

import json
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx
from shahab_mcp_core.source import SourceClient

from backend.app.accounts.public_read import Denied
from backend.tests.test_result_contract_r1 import ControlledSession, digest, runtime


class SelectedSession(ControlledSession):
    def __init__(self, path, receipts, *, enabled=True, request_limit=200):
        super().__init__(path, receipts)
        self.parent = "https://alpha.example.org/digital"
        # Existing alpha fixture, different site structure; selected URL is
        # discovered from the returned reference, not inserted into policy.
        self.target = SourceClient.canonical_url("https://alpha.example.org/resources/راهنما")
        self.outside = "https://alpha.example.org/outside/forbidden"
        f = self.fixtures[self.parent]
        self.fixtures[self.parent] = {
            **f,
            "body": f["body"].replace('href="/public-app"', 'href="/resources/راهنما"')
            + '<a href="/outside/forbidden">Outside fixture</a>',
        }
        self.fixtures[self.target] = {**self.fixtures["https://alpha.example.org/loan"], "url": self.target}
        self.fixtures[self.outside] = {**self.fixtures[self.target], "url": self.outside}
        scope = dict(
            scope_id="selected-alpha-fixture",
            ref="owner-approved-test-only",
            bank="alpha",
            tool="read_page",
            producer="digital_systems",
            parent=self.parent,
            host="alpha.example.org",
            path="/resources/",
            path_kind="prefix",
            query="none",
            operation="read_selected_destination",
            method="GET",
            parent_evidence="same_session",
        )
        self.bank = replace(self.bank, selected_scopes=(scope,) if enabled else (), requests=request_limit)
        self.policy = replace(self.policy, mcp_binding=self.bank.binding(), requests=request_limit)
        self.events = []
        self.read_mutation = None
        self.forge = None
        self.revoke_after_grant = False
        self.redirect = False

    def respond(self, req):
        if self.redirect and str(req.url) == self.target:
            self.dispatches.append(str(req.url))
            return httpx.Response(302, headers={"Location": self.outside})
        return super().respond(req)

    async def _start(self, folder):
        await super()._start(folder)
        self.observed_host = self.host
        self.provider = self.adapter.authorization_provider
        original = self.provider.rpc

        def observe(action, **args):
            if action == "read" and self.read_mutation:
                args = self.read_mutation(args)
            result = original(action, **args)
            if action in ("read", "reserve", "redirect"):
                self.events.append(
                    dict(
                        action=action,
                        accepted=bool(result),
                        exact_url=args.get("exact_url"),
                        operation=args.get("operation"),
                    )
                )
            if action == "read" and result and self.revoke_after_grant:
                self.policy = None
            return result

        self.provider.rpc = observe

    async def _rpc(self, method, params, **kwargs):
        result = await super()._rpc(method, params, **kwargs)
        if self.forge and params["name"] == "alpha_digital_systems":
            content = result["structuredContent"]
            ref = next(
                x for x in content["data"]["external_references"] if SourceClient.canonical_url(x["url"]) == self.target
            )
            row = self.adapter._observed_references.pop(ref["reference_id"])
            if self.forge == "id":
                identifier = "f" * 24
            else:
                occurrence = "a" * 24
                row["occurrence_id"] = ref["occurrence_id"] = occurrence
                identifier = sha256(
                    "\0".join(
                        (row["bank_id"], row["session_id"], row["parent_source_sha256"], occurrence, row["url"])
                    ).encode()
                ).hexdigest()[:24]
            row["reference_id"] = ref["reference_id"] = identifier
            self.adapter._observed_references[identifier] = row
        return result


class SelectedR3(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="r3-fixture-")
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        self.receipts = []

    def session(self, **kw):
        return SelectedSession(self.root, self.receipts, **kw)

    async def first(self, s, *, outside=False):
        result = await s.call("alpha_digital_systems", {})
        target = s.outside if outside else s.target
        ref = next(
            x
            for x in result["data"]["external_references"]
            if x.get("reference_id") and SourceClient.canonical_url(x["url"]) == target
        )
        return ref

    async def select(self, s, ref):
        return await s.call("alpha_read_page", {"reference_id": ref["reference_id"]})

    def closed(self, s, requests, completed):
        r = self.receipts[-1]
        self.assertEqual(r.requests, requests)
        self.assertTrue(r.settled)
        self.assertEqual(r.completed, completed)
        self.assertFalse(s.observed_host.active)
        self.assertFalse(s.observed_host.flows)
        self.assertFalse(s.observed_host.reserved)
        self.assertFalse(s.observed_host.pending)
        print(
            "R3_RECEIPT",
            dict(
                calls=r.calls,
                requests=r.requests,
                bytes=r.decoded_bytes,
                settled=r.settled,
                completed=r.completed,
                dispatches=s.dispatches,
                events=s.events,
            ),
            flush=True,
        )

    async def test_unknown_prefix_unicode(self):
        s = self.session()
        async with s:
            initial = digest((s.folder / "policy.json").read_bytes())
            self.assertNotIn(s.target, s.host.p["seeds"])
            self.assertFalse(s.host.p["reads"])
            self.assertNotIn(s.target, json.dumps(s.host.p))
            ref = await self.first(s)
            result = await self.select(s, ref)
            self.assertIn(result["status"], ("ok", "partial"))
            self.assertEqual(result["data"]["reference_id"], ref["reference_id"])
            self.assertEqual(result["data"]["authorization"]["exact_url"], s.target)
            self.assertIn("Loan details alpha", result["data"]["text"])
            self.assertEqual(digest((s.folder / "policy.json").read_bytes()), initial)
            audit = [json.loads(line) for line in s.host.audit.read_text().splitlines()]
            self.assertEqual(sum(e["event"] == "selected_witness_verified" for e in audit), 1)
            self.assertEqual([x["accepted"] for x in s.events if x["action"] == "read"], [True])
        self.assertEqual(s.dispatches, [s.parent, s.target])
        self.closed(s, 2, True)

    async def test_no_scope(self):
        s = self.session(enabled=False)
        with self.assertRaises(Denied):
            async with s:
                self.assertNotIn("selected_scopes", s.host.p)
                await self.select(s, await self.first(s))
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def test_forged_identifier(self):
        s = self.session()
        s.forge = "id"
        with self.assertRaises(Denied):
            async with s:
                await self.select(s, await self.first(s))
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def test_forged_occurrence(self):
        s = self.session()
        s.forge = "occurrence"
        with self.assertRaises(Denied):
            async with s:
                await self.select(s, await self.first(s))
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def denied_witness(self, kind):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                ref = await self.first(s)
                row = s.adapter._observed_references[ref["reference_id"]]
                sha = row["parent_source_sha256"]
                raw = s.folder / "evidence/raw"
                body_path = raw / (sha + ".body")
                meta_path = raw / (sha + ".json")
                if kind == "hash":
                    b = body_path.read_bytes()
                    body_path.write_bytes(bytes([b[0] ^ 1]) + b[1:])
                elif kind in ("stale", "bank"):
                    meta = json.loads(meta_path.read_bytes())
                    for o in meta["observations"]:
                        if kind == "stale":
                            o["observed_at"] = "2000-01-01T00:00:00+00:00"
                        else:
                            o["bank_id"] = "beta"
                    meta_path.write_text(json.dumps(meta), encoding="utf-8")
                elif kind == "worker":
                    key = next(k for k in s.host.catalog_parents if k[1] == s.parent)
                    s.host.catalog_parents[("other-worker", s.parent)] = s.host.catalog_parents.pop(key)
                await self.select(s, ref)
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def test_foreign_bank_witness(self):
        await self.denied_witness("bank")

    async def test_other_worker_witness(self):
        await self.denied_witness("worker")

    async def test_stale_witness(self):
        await self.denied_witness("stale")

    async def test_raw_hash(self):
        await self.denied_witness("hash")

    async def denied_read_mutation(self, kind):
        s = self.session()

        def mutate(a):
            r = dict(a["reference"])
            if kind == "session":
                r["session_id"] = uuid4().hex
                a = {**a, "session_id": r["session_id"]}
            elif kind == "parent":
                r["parent_source_url"] = "https://alpha.example.org/services"
            elif kind == "target":
                a = {**a, "exact_url": "https://alpha.example.org/resources/other"}
            return {**a, "reference": r}

        s.read_mutation = mutate
        with self.assertRaises(Denied):
            async with s:
                await self.select(s, await self.first(s))
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def test_foreign_session(self):
        await self.denied_read_mutation("session")

    async def test_forged_parent(self):
        await self.denied_read_mutation("parent")

    async def test_identifier_target_mismatch(self):
        await self.denied_read_mutation("target")

    async def test_foreign_generation(self):
        # Direct Host probe of a context from a different generation;
        # no direct tool call/dispatch is asserted for this negative.
        s = self.session()
        async with s:
            ref = await self.first(s)
            row = s.adapter._observed_references[ref["reference_id"]]
            owner = next(k[0] for k in s.host.catalog_parents if k[1] == s.parent)
            context = dict(
                scope_id="selected-alpha-fixture",
                bank="alpha",
                tool="read_page",
                producer="digital_systems",
                reference_id=row["reference_id"],
                parent=s.parent,
                generation="other-generation",
                parent_sha256=row["parent_source_sha256"],
                observed_at=row["observed_at"],
                target=s.target,
                raw_url=row["url"],
                occurrence_id=row["occurrence_id"],
                href_raw=row["href_raw"],
                session=row["session_id"],
            )
            args = dict(
                bank_id="alpha",
                session_id=row["session_id"],
                operation="read_selected_destination",
                exact_url=s.target,
                reference=dict(row),
            )
            grant = runtime.get.authority.Host.handle(s.host, owner, "read", args, selected_context=context)
            self.assertFalse(grant)
            self.assertFalse(s.host.pending)
            self.assertFalse(s.host.spent)
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, True)

    async def test_outside_scope(self):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                await self.select(s, await self.first(s, outside=True))
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    def test_scope_url_class(self):
        # One path-class unit invariant, explicit assertions, no network/Session.
        match = runtime.get.authority.selected_scope_matches
        r = dict(host="alpha.example.org", path="/resources/", path_kind="prefix", query="none")
        self.assertTrue(match(r, "https://alpha.example.org/resources/guide"))
        for bad in (
            "https://alpha.example.org/resources-other/guide",
            "https://beta.example.org/resources/guide",
            "https://alpha.example.org/resources/%2e%2e/guide",
            "https://alpha.example.org/resources/%252e%252e/guide",
            "https://alpha.example.org/resources/%2fguide",
            "https://alpha.example.org/resources/guide?x=1",
            "https://alpha.example.org/resources/guide#frag",
            "https://alpha.example.org/resources//guide",
            "https://alpha.example.org:444/resources/guide",
        ):
            self.assertFalse(match(r, bad), bad)
        self.assertFalse(match(dict(r, path="/"), "https://alpha.example.org/resources/guide"))
        self.assertTrue(
            match(dict(r, path_kind="exact", path="/resources/guide"), "https://alpha.example.org/resources/guide")
        )
        self.assertFalse(
            match(dict(r, path_kind="exact", path="/resources/guide"), "https://alpha.example.org/resources/guide/more")
        )

    async def test_policy_pin_mutation(self):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                ref = await self.first(s)
                p = s.folder / "policy.json"
                p.write_bytes(p.read_bytes() + b"\n")
                await self.select(s, ref)
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def test_budget_after_parent(self):
        s = self.session(request_limit=1)
        with self.assertRaises(Denied):
            async with s:
                await self.select(s, await self.first(s))
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def test_revocation_after_grant(self):
        s = self.session()
        s.revoke_after_grant = True
        with self.assertRaises(Denied):
            async with s:
                await self.select(s, await self.first(s))
        self.assertEqual([x["accepted"] for x in s.events if x["action"] == "read"], [True])
        self.assertEqual(s.dispatches, [s.parent])
        self.closed(s, 1, False)

    async def test_redirect_denied(self):
        s = self.session()
        s.redirect = True
        with self.assertRaises(Denied):
            async with s:
                await self.select(s, await self.first(s))
        self.assertEqual(s.dispatches, [s.parent, s.target])
        self.closed(s, 2, False)

    async def test_single_use_selected(self):
        s = self.session()
        with self.assertRaises(Denied):
            async with s:
                ref = await self.first(s)
                self.assertIn((await self.select(s, ref))["status"], ("ok", "partial"))
                await self.select(s, ref)
        self.assertEqual(s.dispatches, [s.parent, s.target])
        self.closed(s, 2, False)
