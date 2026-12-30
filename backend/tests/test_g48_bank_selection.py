"""Controlled, offline G48 tests. No bank traffic or live acceptance claim."""

import asyncio
import json
import tempfile
import unittest
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from backend.app.api.v1.adviser import available_banks, published_bindings
from backend.tests.test_adviser_question_ingress import Fixture


def alternate(f, bank="second"):
    route_map = {r: replace(r, bank=bank) for r in f.binding.accepted}
    routes = frozenset(route_map.values())
    profile = json.dumps(dict(bank_id=bank, official_domains=["second.invalid"], runtime={})).encode()
    published = replace(f.binding.bank, profile=profile, profile_digest=sha256(profile).hexdigest())
    policy = replace(f.policy, routes=routes, published=routes, live_need=routes, mcp_binding=published.binding())
    path = f.path / bank
    path.mkdir()
    return replace(
        f.binding,
        bank=published,
        policy=policy,
        accepted={route_map[r]: price for r, price in f.binding.accepted.items()},
        private=path,
        trace_tool=None,
    )


class BankSelection(unittest.IsolatedAsyncioTestCase):
    async def test_registered_bindings_select_and_settle_sequentially(self):
        with tempfile.TemporaryDirectory() as td:
            f = Fixture(Path(td).resolve())
            second = alternate(f)
            first = replace(f.binding, private=f.path / "first", trace_tool=None)
            first.private.mkdir()
            f.app.state.adviser_read = published_bindings({"fixture": first, "second": second})
            original_start = f.start

            async def bank_start(session, folder):
                await original_start(session, folder)
                bank = next(iter(session.prices)).bank
                session.prefix = bank + "_"
                session.host.p = {"bank_id": bank}

            f.start = bank_start
            async with asyncio.timeout(30):
                async with f.running():
                    catalog = (await f.tool("list_routes"))["data"]["available_banks"]
                    self.assertEqual([x["bank_id"] for x in catalog], ["fixture", "second"])
                    self.assertEqual(
                        {x["profile_digest"] for x in catalog}, {first.bank.profile_digest, second.bank.profile_digest}
                    )
                    self.assertEqual((await f.submit(bank="missing"))["status"], "blocked")
                    for bank, expected in (("fixture", first), ("second", second), ("fixture", first)):
                        data = await f.open(await f.submit(bank=bank))
                        self.assertEqual(data["bank_id"], bank)
                        self.assertIs(f.sessions[-1].bank, expected.bank)
                        self.assertEqual(f.sessions[-1].private, expected.private)
                        wrong = "second" if bank == "fixture" else "fixture"
                        rejected = await f.tool(
                            "call_get",
                            {
                                "session_id": data["session_id"],
                                "bank_id": wrong,
                                "tool": bank + "_index",
                                "arguments": {},
                            },
                        )
                        self.assertEqual(rejected["status"], "blocked")
                        result = await f.tool(
                            "call_get",
                            {
                                "session_id": data["session_id"],
                                "bank_id": bank,
                                "tool": bank + "_index",
                                "arguments": {},
                            },
                        )
                        self.assertEqual(result["status"], "ok")
                        await f.close()
                        self.assertEqual(f.receipts[-1][1].bank, bank)
                        self.assertTrue(f.receipts[-1][1].settled)
                    self.assertEqual([r.bank for _, r in f.receipts], ["fixture", "second", "fixture"])

    async def test_invalid_or_mixed_publications_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            f = Fixture(Path(td).resolve())
            second = alternate(f)
            first = replace(f.binding, private=f.path / "first", trace_tool=None)
            first.private.mkdir()
            for broken in (
                replace(second, bank=first.bank),
                replace(second, private=first.private),
                replace(second, private=first.private / "nested"),
                replace(second, accepted=first.accepted),
                replace(second, runtime=object()),
                replace(second, policy=first.policy),
            ):
                with self.subTest(broken=broken):
                    with self.assertRaises(ValueError):
                        published_bindings({"fixture": first, "second": broken})
            with self.assertRaises(ValueError):
                published_bindings({"wrong": first})

    async def test_discovery_does_not_expose_expired_or_revoked_banks(self):
        with tempfile.TemporaryDirectory() as td:
            f = Fixture(Path(td).resolve())
            second = alternate(f)
            first = replace(f.binding, private=f.path / "first", trace_tool=None)
            first.private.mkdir()
            second = replace(second, policy=replace(second.policy, authority_until=0))
            f.app.state.adviser_read = published_bindings({"fixture": first, "second": second})
            self.assertEqual([x["bank_id"] for x in available_banks(f.app, f.identity)], ["fixture"])
            f.app.state.adviser_read["fixture"] = replace(first, policy=replace(first.policy, execution_allowed=False))
            self.assertEqual(available_banks(f.app, f.identity), [])
