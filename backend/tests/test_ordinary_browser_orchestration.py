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


class WorkerFailureEvidence(unittest.TestCase):
    def test_worker_exit_classifies_without_source_data(self):
        try:
            from backend.app.application.ordinary_browser_orchestration import _require_worker_exit
        except ImportError:
            self.skipTest("exact unified Core required")
        proc = SimpleNamespace(returncode=1)
        control = SimpleNamespace(_ready=False, _seen=set(), _active={})
        for code, updates in (
            ("ordinary_browser_worker_not_ready", {}),
            ("ordinary_browser_worker_no_admission_event", {"_ready": True}),
            ("ordinary_browser_worker_admission_unsettled", {"_seen": {"event"}, "_active": {"event": object()}}),
            ("ordinary_browser_worker_failed_after_event", {"_active": {}}),
        ):
            for field, value in updates.items():
                setattr(control, field, value)
            with self.assertRaisesRegex(GatewayDenied, "^" + code + "$"):
                _require_worker_exit(proc, control)
        proc.returncode = 0
        _require_worker_exit(proc, control)


    def test_failure_log_exposes_only_known_code(self):
        from pathlib import Path
        from unittest.mock import patch

        try:
            from backend.app.application.ordinary_browser_orchestration import TrustedInitialBrowserOrchestrator
        except ImportError:
            self.skipTest("exact unified Core required")
        runner = object.__new__(TrustedInitialBrowserOrchestrator)
        for raw, expected in (
            ("ordinary_browser_worker_not_ready", "ordinary_browser_worker_not_ready"),
            ("fixture-do-not-log-arbitrary-content", "unclassified"),
        ):
            with (
                patch.object(runner, "_run", side_effect=GatewayDenied(raw)),
                self.assertLogs("backend.app.application.ordinary_browser_orchestration") as logs,
                self.assertRaises(GatewayDenied),
            ):
                runner.run(host=None, private=Path("/tmp"), core_version="0.2.7.dev54", cancelled=threading.Event())
            self.assertEqual(len(logs.output), 1)
            self.assertTrue(logs.output[0].endswith("reason=" + expected))
