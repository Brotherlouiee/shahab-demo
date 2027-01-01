"""The CI host qualification rejects drift without authorizing a request."""

from __future__ import annotations

import copy
import importlib.util
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "scripts" / "ci" / "navigator_host_qualification.py"
SPEC = importlib.util.spec_from_file_location("navigator_host_qualification", MODULE)
assert SPEC is not None and SPEC.loader is not None
qual = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qual)


def identity() -> dict:
    return {
        "os": {"ID": "ubuntu", "VERSION_ID": "24.04", "VERSION_CODENAME": "noble"},
        "kernel": {"release": "7.0.0-1020-azure", "version": "#1 SMP"},
        "architecture": "x86_64",
        "runner_image": {"os": "ubuntu24", "version": "20261229.1"},
        "dpkg": [["libc6:amd64", "2.39-0ubuntu8.9", "amd64"], ["linux-azure", "7.0.0.1020", "amd64"]],
        "docker": {
            "Version": "29.0.0",
            "ApiVersion": "1.52",
            "Os": "linux",
            "Arch": "amd64",
            "KernelVersion": "7.0.0-1020-azure",
        },
        "uid": 1001,
        "gid": 1001,
    }


class HostQualificationTests(unittest.TestCase):
    def test_exact_host_contract(self) -> None:
        f = qual.make_identity(identity())
        qual.verify_identity(f, copy.deepcopy(f))

    def test_any_execution_environment_drift_rejected(self) -> None:
        old = qual.make_identity(identity())
        for field in ("kernel", "dpkg", "runner_image", "docker", "uid"):
            with self.subTest(field=field):
                new = identity()
                if field == "kernel":
                    new["kernel"]["release"] = "7.0.0-1018-aws"
                    new["docker"]["KernelVersion"] = new["kernel"]["release"]
                elif field == "dpkg":
                    new["dpkg"][0][1] = "2.39-0ubuntu8.10"
                elif field == "runner_image":
                    new["runner_image"]["version"] = "20261230.1"
                elif field == "docker":
                    new["docker"]["Version"] = "29.0.1"
                else:
                    new["uid"] = 1002
                with self.assertRaisesRegex(ValueError, "identity mismatch"):
                    qual.verify_identity(old, qual.make_identity(new))

    def test_tampered_identity_rejected(self) -> None:
        f = qual.make_identity(identity())
        f["identity"]["uid"] = 1002
        with self.assertRaisesRegex(ValueError, "not canonical"):
            qual.verify_identity(f, f)

    def test_docker_must_match_local_kernel(self) -> None:
        f = identity()
        f["docker"]["KernelVersion"] = "different"
        with self.assertRaisesRegex(ValueError, "observed kernel"):
            qual.make_identity(f)

    def test_full_scan_failure_blocks_even_if_linked_and_python_clean(self) -> None:
        f = qual.make_identity(identity())
        scan = {"findings": {"os": [["CVE-2026-1", "Critical", "linux-aws"]], "python": [], "venv": []}}
        result = qual.security_report(f, scan, {"full_host_gate_unchanged": True, "high_critical_tuples": []}, "a" * 64)
        self.assertEqual(result["status"], "blocked_security")
        self.assertFalse(result["full_host_security_pass"])
        self.assertIs(result["live_authorized"], False)
        self.assertIs(result["production_authorized"], False)

    def test_clean_scan_not_live_authority(self) -> None:
        f = qual.make_identity(identity())
        scan = {"findings": {"os": [], "python": [], "venv": []}}
        result = qual.security_report(f, scan, {"full_host_gate_unchanged": True, "high_critical_tuples": []}, "b" * 64)
        self.assertEqual(result["status"], "eligible_for_review_only")
        self.assertTrue(result["full_host_security_pass"])
        self.assertIs(result["live_authorized"], False)
        self.assertIs(result["production_authorized"], False)

    def test_missing_security_scope_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "full Host"):
            qual.security_report(qual.make_identity(identity()), {"findings": {}}, {}, "c" * 64)

    def test_exact_scanner_package_versions(self) -> None:
        f = qual.make_identity(identity())
        sbom = {
            "distro": {"id": "ubuntu"},
            "artifacts": [
                {"type": "deb", "name": name.split(":", 1)[0], "version": version, "metadata": {"architecture": arch}}
                for name, version, arch in f["identity"]["dpkg"]
            ],
        }
        qual.verify_scanned_packages(f, sbom)
        sbom["artifacts"][0]["version"] = "different"
        with self.assertRaisesRegex(ValueError, "versions/architecture"):
            qual.verify_scanned_packages(f, sbom)

    def test_dpkg_versions_and_architecture_not_just_names(self) -> None:
        self.assertEqual(
            qual.installed_packages("ii \tlibc6:amd64\t2.39\tamd64\nrc \told\t1\tamd64"),
            [["libc6:amd64", "2.39", "amd64"]],
        )


if __name__ == "__main__":
    unittest.main()
