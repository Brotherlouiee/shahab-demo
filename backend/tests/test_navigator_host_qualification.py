"""The CI host qualification rejects drift without authorizing a request."""

from __future__ import annotations

import copy
import importlib.util
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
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
        "package_manager": "deb",
        "packages": [["libc6:amd64", "2.39-0ubuntu8.9", "amd64"], ["linux-azure", "7.0.0.1020", "amd64"]],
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


def fedora_identity() -> dict:
    f = identity()
    f["os"] = {"ID": "fedora", "VERSION_ID": "45", "VERSION_CODENAME": ""}
    f["kernel"] = {"release": "7.0.4-200.fc45.x86_64", "version": "#1 SMP"}
    f["docker"]["KernelVersion"] = f["kernel"]["release"]
    f["package_manager"] = "rpm"
    f["packages"] = sorted(
        [
            ["containerd", "0:2.4.2-1.fc45", "x86_64"],
            ["docker-cli", "0:29.10.2-1.fc45", "x86_64"],
            ["gpg-pubkey", "0:abcdef-123456", "key"],
            ["kernel-core", "0:7.0.3-200.fc45", "x86_64"],
            ["kernel-core", "0:7.0.4-200.fc45", "x86_64"],
            ["moby-engine", "0:29.10.2-1.fc45", "x86_64"],
            ["runc", "0:1.5.2-3.fc45", "x86_64"],
            ["shadow-utils", "2:4.20.5-1.fc45", "x86_64"],
        ]
    )
    return f


def rpm_sbom(f: dict) -> dict:
    artifacts = []
    for name, evr, arch in f["packages"]:
        epoch, vr = evr.split(":", 1)
        version, release = vr.rsplit("-", 1)
        artifacts.append(
            {
                "type": "rpm",
                "name": name,
                "version": evr if int(epoch) else vr,
                "metadata": {
                    "name": name,
                    "version": version,
                    "release": release,
                    "epoch": int(epoch) if int(epoch) else None,
                    "architecture": "" if arch == "key" else arch,
                },
            }
        )
    return {"distro": {"id": "fedora", "versionID": "45"}, "artifacts": artifacts}


def native_files(f: dict) -> list[dict]:
    p = {row[0]: row for row in f["packages"]}
    return [
        {"path": f"/usr/bin/{role}", "sha256": "a" * 64, "packages": [p[owner]], "roles": [role]}
        for role, owner in (
            ("docker", "docker-cli"),
            ("dockerd", "moby-engine"),
            ("containerd", "containerd"),
            ("runc", "runc"),
        )
    ]


class HostQualificationTests(unittest.TestCase):
    def test_exact_host_contract(self) -> None:
        f = qual.make_identity(identity())
        qual.verify_identity(f, copy.deepcopy(f))

    def test_any_execution_environment_drift_rejected(self) -> None:
        old = qual.make_identity(identity())
        for field in ("kernel", "packages", "runner_image", "docker", "uid"):
            with self.subTest(field=field):
                new = identity()
                if field == "kernel":
                    new["kernel"]["release"] = "7.0.0-1018-aws"
                    new["docker"]["KernelVersion"] = new["kernel"]["release"]
                elif field == "packages":
                    new["packages"][0][1] = "2.39-0ubuntu8.10"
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
            "distro": {"id": "ubuntu", "versionID": "24.04"},
            "artifacts": [
                {"type": "deb", "name": name.split(":", 1)[0], "version": version, "metadata": {"architecture": arch}}
                for name, version, arch in f["identity"]["packages"]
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

    def test_raw_scan_includes_ignored_and_related_findings(self) -> None:
        report = {
            "matches": [],
            "ignoredMatches": [
                {
                    "artifact": {"name": "x"},
                    "vulnerability": {"id": "low", "severity": "Low"},
                    "relatedVulnerabilities": [{"id": "critical", "severity": "Critical"}],
                }
            ],
        }
        self.assertEqual(qual.scan_findings(report), [["critical", "Critical", "x"]])
        with self.assertRaises(ValueError):
            qual.scan_findings({})

    def test_deb_incomplete_transaction_fails(self) -> None:
        for status in ("iU ", "it ", "iHR"):
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "inconsistent DEB"):
                qual.installed_packages(f"{status}\tlibexpat1\t1\tamd64")
        self.assertEqual(qual.installed_packages("hi \tlibc6:amd64\t1\tamd64"), [["libc6:amd64", "1", "amd64"]])

    def test_fedora_rpm_exact_nevra_and_installonly_kernel(self) -> None:
        f = fedora_identity()
        raw = "\n".join("\t".join([n, v, "(none)" if a == "key" else a]) for n, v, a in f["packages"])
        self.assertEqual(qual.installed_rpm_packages(raw), f["packages"])
        identity = qual.make_identity(f)
        qual.verify_identity(identity, copy.deepcopy(identity))
        qual.verify_scanned_packages(identity, rpm_sbom(f))
        # Actual running kernel, not just any installed kernel, is bound.
        f["kernel"]["release"] = "different"
        f["docker"]["KernelVersion"] = "different"
        with self.assertRaisesRegex(ValueError, "running kernel"):
            qual.make_identity(f)

    def test_fedora_rpm_epoch_release_arch_and_keys_fail_closed(self) -> None:
        f = fedora_identity()
        ident = qual.make_identity(f)
        for mutation in ("epoch", "release", "architecture", "key", "duplicate", "version"):
            with self.subTest(mutation=mutation):
                sbom = rpm_sbom(f)
                a = next(v for v in sbom["artifacts"] if v["name"] == "shadow-utils")
                if mutation == "epoch":
                    a["metadata"]["epoch"] = 0
                    a["version"] = "4.20.5-1.fc45"
                elif mutation == "release":
                    a["metadata"]["release"] = "2.fc45"
                    a["version"] = "2:4.20.5-2.fc45"
                elif mutation == "architecture":
                    a["metadata"]["architecture"] = "i686"
                elif mutation == "key":
                    sbom["artifacts"] = [v for v in sbom["artifacts"] if v["name"] != "gpg-pubkey"]
                elif mutation == "duplicate":
                    sbom["artifacts"].append(copy.deepcopy(a))
                else:
                    sbom["distro"]["versionID"] = "46"
                with self.assertRaises(ValueError):
                    qual.verify_scanned_packages(ident, sbom)
        with self.assertRaisesRegex(ValueError, "duplicate RPM"):
            qual.installed_rpm_packages("curl\t0:1-1.fc45\tx86_64\ncurl\t0:1-1.fc45\tx86_64")
        with self.assertRaises(ValueError):
            qual.installed_rpm_packages("gpg-pubkey\t0:key-1\tx86_64")

    def test_fedora_wrong_manager_version_and_old_schema_fail(self) -> None:
        f = fedora_identity()
        f["package_manager"] = "deb"
        with self.assertRaisesRegex(ValueError, "manager and distribution"):
            qual.make_identity(f)
        f = fedora_identity()
        f["os"]["VERSION_ID"] = "46"
        with self.assertRaisesRegex(ValueError, "unreviewed Linux"):
            qual.make_identity(f)
        current = qual.make_identity(identity())
        old = copy.deepcopy(current)
        old["schema"] = "shahab-navigator-host-qualification/v1"
        with self.assertRaisesRegex(ValueError, "not canonical"):
            qual.verify_identity(old, current)

    def test_fedora_native_runtime_roles_and_exact_owners(self) -> None:
        f = fedora_identity()
        ident = qual.make_identity(f)
        files = native_files(f)
        self.assertEqual(qual.verify_native_evidence(ident, files), {"docker-cli", "moby-engine", "containerd", "runc"})
        for mutation in ("unowned", "old-version", "missing-role", "duplicate-role"):
            altered = copy.deepcopy(files)
            if mutation == "unowned":
                altered[0]["packages"] = []
            elif mutation == "old-version":
                altered[0]["packages"][0][1] = "0:0-1.fc45"
            elif mutation == "missing-role":
                altered.pop()
            else:
                altered[1]["roles"] = ["docker"]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                qual.verify_native_evidence(ident, altered)

    def test_rpm_sqlite_snapshot_includes_committed_wal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            source = path / "rpmdb.sqlite"
            dest = path / "snapshot/rpmdb.sqlite"
            conn = sqlite3.connect(source)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA wal_autocheckpoint=0")
                conn.execute("CREATE TABLE Packages (hnum INTEGER PRIMARY KEY, blob BLOB)")
                conn.execute("INSERT INTO Packages VALUES (1, X'01')")
                conn.execute("INSERT INTO Packages VALUES (2, X'02')")
                conn.commit()
                self.assertEqual(qual.snapshot_rpm_database(source, dest), 2)
                with self.assertRaisesRegex(ValueError, "snapshot path"):
                    qual.snapshot_rpm_database(source, dest)
                check = sqlite3.connect(dest)
                try:
                    self.assertEqual(check.execute("SELECT count(*) FROM Packages").fetchone()[0], 2)
                finally:
                    check.close()
            finally:
                conn.close()

    def test_fedora_full_gate_related_ignored_is_unchanged(self) -> None:
        f = qual.make_identity(fedora_identity())
        raw = {
            "matches": [],
            "ignoredMatches": [
                {
                    "artifact": {"name": "kernel-core"},
                    "vulnerability": {"id": "medium", "severity": "Medium"},
                    "relatedVulnerabilities": [{"id": "critical", "severity": "Critical"}],
                }
            ],
        }
        findings = qual.scan_findings(raw)
        x = qual.security_report(
            f,
            {"findings": {"os": findings, "python": [], "venv": []}},
            {"full_host_gate_unchanged": True, "high_critical_tuples": []},
            "a" * 64,
        )
        self.assertEqual(x["status"], "blocked_security")
        self.assertFalse(x["live_authorized"])
        self.assertFalse(x["production_authorized"])

    def test_fedora_evidence_directory_requires_native_inventory_and_raw_findings(self) -> None:
        f = fedora_identity()
        ident = qual.make_identity(f)
        fresh = datetime.now(UTC).isoformat()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            qual.write_json(path / "navigator-host-identity.json", ident)
            qual.write_json(path / "navigator-host-after-scan.json", ident)
            qual.write_json(path / "host-package-inventory.json", f["packages"])
            qual.write_json(path / "os-sbom.json", rpm_sbom(f))
            qual.write_json(path / "host-python-inventory.json", [["shahab-mcp-core", "0.2.7.dev58"]])
            qual.write_json(path / "python-sbom.json", {"artifacts": []})
            qual.write_json(path / "venv-sbom.json", {"artifacts": []})
            qual.write_json(
                path / "listing.json",
                {"status": "active", "schemaVersion": "v6.1", "built": fresh, "checksum": "sha256:" + "a" * 64},
            )
            qual.write_json(path / "db-status.json", {"valid": True, "built": fresh})
            providers = [{"name": n, "dateCaptured": fresh} for n in ("fedora", "github", "nvd", "eol", "govulndb")]
            qual.write_json(path / "db-providers.json", providers)
            files = native_files(f)
            qual.write_json(path / "actual-host-native-libraries.json", files)
            raw = {
                "matches": [],
                "ignoredMatches": [
                    {
                        "artifact": {"name": "runc"},
                        "vulnerability": {"id": "medium", "severity": "Medium"},
                        "relatedVulnerabilities": [{"id": "high", "severity": "High"}],
                    }
                ],
            }
            findings = qual.scan_findings(raw)
            qual.write_json(path / "os-grype.json", raw)
            for name in ("python", "venv"):
                qual.write_json(path / f"{name}-grype.json", {"matches": []})
            qual.write_json(
                path / "host-security-summary.json", {"findings": {"os": findings, "python": [], "venv": []}}
            )
            linked = {
                "linked_packages": ["containerd", "docker-cli", "moby-engine", "runc"],
                "high_critical_tuples": findings,
                "full_host_gate_unchanged": True,
            }
            qual.write_json(path / "linked-os-diagnostic.json", linked)
            result = qual.verify_evidence_directory(path)
            self.assertEqual(result["status"], "blocked_security")
            self.assertEqual(result["counts"]["linked_os"], 1)
            self.assertFalse(result["live_authorized"])
            qual.write_json(path / "linked-os-diagnostic.json", {**linked, "high_critical_tuples": []})
            with self.assertRaisesRegex(ValueError, "linked findings"):
                qual.verify_evidence_directory(path)
            qual.write_json(path / "linked-os-diagnostic.json", linked)
            qual.write_json(path / "host-package-inventory.json", f["packages"][:-1])
            with self.assertRaisesRegex(ValueError, "inventory evidence"):
                qual.verify_evidence_directory(path)
            qual.write_json(path / "host-package-inventory.json", f["packages"])
            qual.write_json(path / "db-providers.json", providers[1:])
            with self.assertRaisesRegex(ValueError, "provider: fedora"):
                qual.verify_evidence_directory(path)

    def test_worker_evidence_checks_exact_image_and_raw_findings(self) -> None:
        image = "sha256:" + "a" * 64
        binary = "b" * 64
        packages = ["chromium", "python3.12", *[f"fixture-rpm-{i}" for i in range(98)]]
        runtime = [["shahab-mcp-core", "0.2.7.dev58"], *[[f"fixture-python-{i}", "1"] for i in range(29)]]
        now = datetime.now(UTC).isoformat()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "image-id.txt").write_text(image)
            (path / "runtime-rpm-inventory.txt").write_text("\n".join(packages))
            (path / "browser-binary.sha256").write_text(binary + "  /usr/lib64/chromium-browser/chromium-browser\n")
            qual.write_json(
                path / "listing.json",
                {"status": "active", "schemaVersion": "v6.1", "built": now, "checksum": "sha256:" + "c" * 64},
            )
            qual.write_json(path / "db-status.json", {"valid": True, "built": now})
            qual.write_json(
                path / "db-providers.json",
                [{"name": name, "dateCaptured": now} for name in ("fedora", "github", "nvd", "eol", "govulndb")],
            )
            qual.write_json(path / "runtime-python-inventory.json", runtime)
            qual.write_json(
                path / "sbom.json",
                {
                    "distro": {"id": "fedora", "versionID": "45"},
                    "source": {"metadata": {"imageID": image}},
                    "artifacts": [
                        *[dict(type="rpm", name=n) for n in packages],
                        *[dict(type="python", name=n, version=v) for n, v in runtime],
                    ],
                },
            )
            report = {"source": {"target": {"imageID": image}}, "matches": []}
            qual.write_json(path / "report.json", report)
            matched = qual.verify_worker_evidence(path, image, actual_binary=binary)
            self.assertFalse(matched["live_authorized"])
            with self.assertRaisesRegex(ValueError, "binary evidence mismatch"):
                qual.verify_worker_evidence(path, image, actual_binary="d" * 64)
            report["matches"] = [
                {"artifact": {"name": "fixture"}, "vulnerability": {"id": "CVE-fixture", "severity": "High"}}
            ]
            qual.write_json(path / "report.json", report)
            with self.assertRaisesRegex(ValueError, "security gate blocked"):
                qual.verify_worker_evidence(path, image, actual_binary=binary)
            report["matches"] = []
            qual.write_json(path / "report.json", report)
            qual.write_json(
                path / "db-status.json", {"valid": True, "built": (datetime.now(UTC) - timedelta(days=2)).isoformat()}
            )
            with self.assertRaisesRegex(ValueError, "stale or invalid scanner database"):
                qual.verify_worker_evidence(path, image, actual_binary=binary)


if __name__ == "__main__":
    unittest.main()
