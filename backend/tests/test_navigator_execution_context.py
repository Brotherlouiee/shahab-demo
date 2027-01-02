"""Local and hosted diagnostics share the fail-closed execution contract."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "ci"))
from navigator_execution_context import ExecutionContext, new_local_run_id, verify_explicit_local_mode  # noqa: E402


class ExecutionContextTests(unittest.TestCase):
    def setUp(self):
        self.local = ExecutionContext.local(new_local_run_id())
        self.hosted = ExecutionContext.hosted({"GITHUB_RUN_ID": "53158043987", "GITHUB_RUN_ATTEMPT": "2"})
        self.pins = dict(backend_head="0" * 40, identity="1" * 64, evidence="2" * 64, worker_evidence="3" * 64)

    def basis(self, ctx):
        return (
            f"execution_id={ctx.binding} backend_head_sha={self.pins['backend_head']} "
            f"host_identity_sha256={self.pins['identity']} host_security_evidence_sha256={self.pins['evidence']} "
            f"worker_security_evidence_sha256={self.pins['worker_evidence']}"
        )

    def test_local_identity_without_github_environment(self):
        with patch.dict(os.environ, {}, clear=True):
            verify_explicit_local_mode()
        self.assertRegex(self.local.run_id, r"^[a-f0-9]{32}$")
        self.assertEqual(self.local.private.parent, Path(tempfile.gettempdir()).resolve())
        self.assertNotEqual(self.local.private, self.hosted.private)
        self.assertNotEqual(self.local.private, ExecutionContext.local(new_local_run_id()).private)

    def test_path_traversal_and_invalid_ids(self):
        for invalid in ("", "../local", "0" * 32, "A" * 32):
            with self.assertRaises(ValueError):
                ExecutionContext.local(invalid)
        for invalid in ("", "../hosted", "0", "1/2"):
            with self.assertRaises(ValueError):
                ExecutionContext.hosted({"GITHUB_RUN_ID": invalid, "GITHUB_RUN_ATTEMPT": "2"})

    def test_hosted_local_relabel_rejected(self):
        for env in ({"GITHUB_RUN_ID": "42"}, {"GITHUB_ACTIONS": "true"}, {"RUNNER_ENVIRONMENT": "github-hosted"}):
            with self.assertRaises(ValueError):
                verify_explicit_local_mode(env)

    def test_binding_changes_rejected(self):
        basis = self.basis(self.local)
        self.local.verify_signed_assessment(basis, **self.pins)
        for key in self.pins:
            changed = dict(self.pins)
            changed[key] = "a" * len(self.pins[key])
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.local.verify_signed_assessment(basis, **changed)
        with self.assertRaises(ValueError):
            self.hosted.verify_signed_assessment(basis, **self.pins)
        with self.assertRaises(ValueError):
            self.local.verify_signed_assessment(basis + " execution_id=other", **self.pins)

    def test_previous_exception_and_wrong_attempt_rejected(self):
        bundle = {
            "execution_mode": "local",
            "run_id": self.local.run_id,
            "run_attempt": "1",
            "exception_approval": None,
        }
        self.local.verify_bundle(bundle)
        for key, value in (
            ("exception_approval", "old"),
            ("run_attempt", "2"),
            ("execution_mode", "github"),
            ("run_id", "wrong"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.local.verify_bundle({**bundle, key: value})

    def test_retired_live_entry_is_blocked_before_reading_any_grant(self):
        # Uses the real harness only when the pinned SDK is installed. CI also
        # executes this in its exact development environment, not with a fake SDK.
        try:
            import verify_dev54_cloud_live as harness
        except ModuleNotFoundError as e:
            if e.name not in {"mcp", "cryptography"}:
                raise
            self.skipTest("SDK installed in the dedicated development CI environment")
        self.assertIsNone(harness.ACTIVE_APPROVAL)
        self.assertIsNone(harness.ACTIVE_REVISION)
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"SHAHAB_NAVIGATOR_LOCAL_LIVE_ENVELOPE": "fixture-invalid"}),
            patch.object(harness, "live_worker_binary", side_effect=AssertionError("unexpected Worker execution")),
        ):
            with self.assertRaisesRegex(RuntimeError, "historical live approvals retired"):
                harness.prepare(Path(d), self.local)
            self.assertEqual(os.environ["SHAHAB_NAVIGATOR_LOCAL_LIVE_ENVELOPE"], "fixture-invalid")


if __name__ == "__main__":
    unittest.main()
