"""Pure result validation tests; no real source or live PASS asserted here."""

import hashlib
import json
import threading
import unittest
from types import SimpleNamespace

from backend.app.application.ordinary_browser_gateway import GatewayDenied


class InitialProjectionEvidence(unittest.TestCase):
    def test_exact_host_projection_required_for_delivery(self):
        try:
            from backend.app.application.ordinary_browser_orchestration import _verified_projection
        except ImportError:
            self.skipTest("exact unified Core required")
        data = {
            "title": "Fixture",
            "public_text": "Fixture only",
            "visible_link_labels": ["one"],
            "visible_link_count": 1,
            "redacted": False,
        }
        raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        digest = hashlib.sha256(raw).hexdigest()
        value = dict(data=data, projection_sha256=digest, projection_bytes=len(raw))
        record = dict(
            projection_sha256=digest,
            projection_bytes=len(raw),
            visible_links=1,
            url_sha256="a" * 64,
            status=200,
            response_bytes=500,
        )
        control = SimpleNamespace(_lock=threading.RLock(), _ready=True, _active={}, _projections={})
        with self.assertRaises(GatewayDenied):
            _verified_projection(control, value)
        control._projections["fixture-event"] = record
        self.assertEqual(_verified_projection(control, value)["projection_sha256"], digest)
        for mismatch in (dict(value, projection_bytes=1), dict(value, data=dict(data, public_text="modified"))):
            with self.assertRaises(GatewayDenied):
                _verified_projection(control, mismatch)
        control._active["unsettled"] = object()
        with self.assertRaises(GatewayDenied):
            _verified_projection(control, value)
        control._active.clear()
        control._projections["ambiguous"] = record
        with self.assertRaises(GatewayDenied):
            _verified_projection(control, value)
