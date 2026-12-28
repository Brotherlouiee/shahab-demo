"""G51: the Backend verifies the Core's real configured language aliases."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from shahab_mcp_core.adapter import GenericBankAdapter
from shahab_mcp_core.profile import load_profile

from backend.app.accounts.public_read import Denied
from backend.app.application.mcp_session import SessionV2


class CategoryAliasVerification(unittest.TestCase):
    def test_exact_local_category_alias_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bank.json"
            path.write_text(
                json.dumps(
                    {
                        "bank_id": "sample",
                        "bank_name": "Sample",
                        "tool_prefix": "sample",
                        "official_domains": ["sample.example.org"],
                        "base_url": "https://sample.example.org/",
                        "source_routes": {"services": ["https://sample.example.org/loans"]},
                        "category_routes": {"loans": ["https://sample.example.org/loans"]},
                        "category_aliases": {"loans": ["وام", "تسهیلات"]},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            profile = load_profile(path)
            # A sentinel without fetch capability proves this is configured
            # metadata only, not a network request or grant of authority.
            adapter = GenericBankAdapter(profile, client=object())
            args = {"query": "وام"}
            result = adapter.call("categories", args).model_dump(mode="json")
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["sources"], [])
            self.assertEqual(len(result["data"]["items"]), 1)
            self.assertEqual(result["data"]["items"][0]["category_key"], "loans")
            SessionV2._r1_local_expected(None, adapter.registry, "categories", args, result)
            changed = copy.deepcopy(result)
            changed["data"]["items"][0]["category_aliases"] = ["ساختگی"]
            with self.assertRaises(Denied):
                SessionV2._r1_local_expected(None, adapter.registry, "categories", args, changed)
