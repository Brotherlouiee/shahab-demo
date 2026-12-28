"""Controlled P04 composition regressions; no external request or acceptance claim."""

import unittest
from dataclasses import replace

from backend.app.application.mcp_session import PublishedBank
from scripts.phase2_tunnel_host import _profile_https


class ComponentBinding(unittest.TestCase):
    def test_exact_signer_and_durable_metadata_bound(self):
        bank = PublishedBank(b"{}", "profile", {}, {}, 1, 1000, 60, 1)
        signer = replace(bank, signing=b'{"kind":"controlled-metadata"}')
        durable = replace(bank, durable=b'{"mission":"controlled-metadata"}')
        self.assertNotEqual(bank.binding(), signer.binding())
        self.assertNotEqual(bank.binding(), durable.binding())
        self.assertNotEqual(signer.binding(), replace(signer, signing=b"changed").binding())
        self.assertNotEqual(durable.binding(), replace(durable, durable=b"changed").binding())

    def test_reviewed_https_origin_no_credential_or_off_domain(self):
        domains = ["api.example.org"]
        self.assertTrue(_profile_https("https://api.example.org/path", domains))
        for url in (
            "http://api.example.org/path",
            "https://api.example.org.evil.org/path",
            "https://user@api.example.org/path",
            "https://api.example.org:444/path",
            "https://api.example.org/path#fragment",
        ):
            self.assertFalse(_profile_https(url, domains))
