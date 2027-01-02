"""Negative release/security cases prevent accidental publication eligibility."""

import copy
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from release_policy import REQUIRED, validate_gates, validate_image_evidence, validate_request
from security_gate import DB_REPOSITORIES, assess, assess_runtime_inventory, db_timestamp, fresh_db

SHA = "a" * 40
IMAGE = "sha256:" + "b" * 64


def gates():
    runs, jobs = [], {}
    for number, (path, names) in enumerate(REQUIRED.items(), 1):
        runs.append(
            {
                "id": number,
                "path": path,
                "head_sha": SHA,
                "head_branch": "main",
                "event": "push",
                "status": "completed",
                "conclusion": "success",
                "run_attempt": 1,
            }
        )
        jobs[number] = [
            {"name": name, "head_sha": SHA, "status": "completed", "conclusion": "success"} for name in names
        ]
    return runs, jobs


class ScannerDatabasePolicyTests(unittest.TestCase):
    def test_freshness_window_not_weakened(self):
        now = datetime.now(UTC)
        for delta in (timedelta(seconds=-1), timedelta(hours=24, seconds=1)):
            with self.assertRaises(ValueError):
                db_timestamp({"VulnerabilityDB": {"UpdatedAt": (now - delta).isoformat()}}, now)
        self.assertEqual(db_timestamp({"VulnerabilityDB": {"UpdatedAt": now.isoformat()}}, now), now)

    def test_stale_download_selects_fresh_official_mirror_in_new_cache(self):
        now = datetime.now(UTC)
        stamps = [(now - timedelta(days=2)).isoformat(), (now - timedelta(minutes=10)).isoformat()]
        seen = []

        def fake(*args):
            if "--download-db-only" in args:
                seen.append((args[2], args[-1]))
                return ""
            return json.dumps({"VulnerabilityDB": {"UpdatedAt": stamps[len(seen) - 1]}})

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("security_gate.OUT", Path(folder)),
            patch("security_gate.run", side_effect=fake),
        ):
            with fresh_db() as (command, repo, scanner):
                self.assertEqual(repo, DB_REPOSITORIES[1])
                self.assertEqual(command[2], seen[1][0])
                self.assertNotEqual(seen[0][0], seen[1][0])
                self.assertEqual(scanner["VulnerabilityDB"]["UpdatedAt"], stamps[1])
            rows = json.loads((Path(folder) / "scanner-db-preflight.json").read_text())
            self.assertEqual([x["status"] for x in rows], ["rejected", "fresh"])

    def test_all_stale_or_future_dated_databases_fail_closed(self):
        now = datetime.now(UTC)

        def fake(*args):
            if "--download-db-only" in args:
                return ""
            return json.dumps({"VulnerabilityDB": {"UpdatedAt": (now + timedelta(days=1)).isoformat()}})

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("security_gate.OUT", Path(folder)),
            patch("security_gate.run", side_effect=fake),
        ):
            with self.assertRaises(ValueError), fresh_db():
                self.fail("invalid DB must never reach the scan")
            rows = json.loads((Path(folder) / "scanner-db-preflight.json").read_text())
            self.assertEqual(len(rows), len(DB_REPOSITORIES))
            self.assertTrue(all(x["status"] == "rejected" for x in rows))


class ReleasePolicyTests(unittest.TestCase):
    def test_explicit_main_ancestor_with_seven_successes(self):
        validate_request("workflow_dispatch", "refs/heads/main", "v1.2.3", SHA, SHA, "ahead")
        self.assertEqual(len(validate_gates(SHA, *gates())), 4)

    def test_bad_trigger_ref_version_sha_or_ancestry(self):
        valid = ["workflow_dispatch", "refs/heads/main", "v1.2.3", SHA, SHA, "identical"]
        changes = [
            (0, "pull_request"),
            (0, "push"),
            (1, "refs/heads/other"),
            (1, "refs/tags/v1.2.3"),
            (2, "latest"),
            (2, "v01.2.3"),
            (2, "v1.2.3-rc1"),
            (2, "v1.2.3\n"),
            (2, "../main"),
            (3, "short"),
            (4, "b" * 40),
            (5, "behind"),
            (5, "diverged"),
        ]
        for index, value in changes:
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                candidate = valid.copy()
                candidate[index] = value
                validate_request(*candidate)

    def test_missing_failed_pending_cancelled_skipped_job_or_other_sha_blocks(self):
        for conclusion in ("failure", "cancelled", "skipped", None):
            runs, jobs = gates()
            jobs[1][0]["conclusion"] = conclusion
            with self.subTest(conclusion=conclusion), self.assertRaises(ValueError):
                validate_gates(SHA, runs, jobs)
        for field, value in [("head_sha", "b" * 40), ("status", "in_progress")]:
            runs, jobs = gates()
            jobs[1][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_gates(SHA, runs, jobs)
        runs, jobs = gates()
        jobs[1].pop()
        with self.assertRaises(ValueError):
            validate_gates(SHA, runs, jobs)
        with self.assertRaises(ValueError):
            validate_gates(SHA, runs[:-1], jobs)

    def test_newer_failed_run_cannot_reuse_old_success(self):
        runs, jobs = gates()
        newer = copy.deepcopy(runs[0])
        newer.update(id=99, conclusion="failure")
        with self.assertRaises(ValueError):
            validate_gates(SHA, runs + [newer], jobs)

    def test_pr_success_cannot_substitute_main_success(self):
        runs, jobs = gates()
        runs[0]["event"] = "pull_request"
        with self.assertRaises(ValueError):
            validate_gates(SHA, runs, jobs)

    def test_old_green_job_without_matching_scan_smoke_and_provenance_is_rejected(self):
        other = "sha256:" + "c" * 64
        summary = {
            "sourceSha": SHA,
            "status": "passed",
            "images": [
                {"name": n, "imageId": i, "counts": {"HIGH": 0, "CRITICAL": 0}, "buildDigest": i}
                for n, i in zip(("api", "web"), (IMAGE, other), strict=True)
            ],
        }
        smoke = {"sourceSha": SHA, "status": "passed", "imageIds": [IMAGE, other]}
        builds = [
            {"containerimage.config.digest": i, "buildx.build.provenance": {"materials": []}} for i in (IMAGE, other)
        ]
        self.assertEqual(len(validate_image_evidence(SHA, summary, smoke, builds)), 2)
        for mutation in ("missing", "sha", "high", "image", "provenance"):
            a, b, c = copy.deepcopy((summary, smoke, builds))
            if mutation == "missing":
                a = {}
            elif mutation == "sha":
                a["sourceSha"] = "b" * 40
            elif mutation == "high":
                a["images"][0]["counts"]["HIGH"] = 1
            elif mutation == "image":
                b["imageIds"].reverse()
            else:
                c[0]["buildx.build.provenance"] = {}
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_image_evidence(SHA, a, b, c)


class ScanPolicyTests(unittest.TestCase):
    def report(self):
        return {
            "ArtifactType": "container_image",
            "Metadata": {"ImageID": IMAGE, "OS": {"Family": "debian"}},
            "Results": [{"Class": "os-pkgs", "Packages": [{"Name": "example"}], "Vulnerabilities": []}],
        }

    def test_runtime_package_regression_uses_actual_inventory(self):
        report = self.report()
        packages = [
            {"Name": "zlib", "Version": "1.4-r0"},
            {"Name": "libxpm", "Version": "3.5.20-r0"},
            {"Name": "brotli-libs", "Version": "1.2.1-r0"},
            {"Name": "libxslt", "Version": "1.1.43-r4"},
            {"Name": "libxml2", "Version": "2.13.9-r5"},
            {"Name": "nginx", "Version": "1.30.7-r1"},
            {"Name": "krb5-libs", "Version": "1.22.5-r0"},
            {"Name": "busybox", "Version": "1.37.0-r35"},
            {"Name": "busybox-binsh", "Version": "1.37.0-r35"},
            {"Name": "sqlite-libs", "Version": "3.54.1-r2"},
            {"Name": "libcrypto3", "Version": "3.5.10-r0"},
            {"Name": "libssl3", "Version": "3.5.10-r0"},
            {"Name": "musl", "Version": "1.2.6-r5"},
            {"Name": "musl-utils", "Version": "1.2.6-r5"},
        ]
        report["Results"][0]["Packages"] = packages
        assess_runtime_inventory(report, "api")
        assess_runtime_inventory(report, "web")
        for image, mutate in [
            ("api", "installer"),
            ("api", "missing"),
            ("api", "old-zlib"),
            ("api", "old-krb5"),
            ("api", "old-busybox"),
            ("api", "old-binsh"),
            ("web", "old-binsh"),
            ("api", "old-sqlite"),
            ("web", "old-xpm"),
            ("web", "old-libxslt"),
            ("web", "old-libxml2"),
            ("web", "old-nginx"),
            ("web", "old-openssl"),
        ]:
            bad = copy.deepcopy(report)
            if mutate == "installer":
                bad["Results"].append({"Class": "lang-pkgs", "Packages": [{"Name": "pip", "Version": "25.0.1"}]})
            elif mutate == "missing":
                bad["Results"][0]["Packages"] = []
            else:
                package_name = {
                    "old-zlib": "zlib",
                    "old-krb5": "krb5-libs",
                    "old-busybox": "busybox",
                    "old-binsh": "busybox-binsh",
                    "old-sqlite": "sqlite-libs",
                    "old-openssl": "libcrypto3",
                    "old-xpm": "libxpm",
                    "old-libxslt": "libxslt",
                    "old-libxml2": "libxml2",
                    "old-nginx": "nginx",
                }[mutate]
                next(package for package in bad["Results"][0]["Packages"] if package["Name"] == package_name)[
                    "Version"
                ] = "old"
            with self.subTest(mutation=mutate), self.assertRaises(ValueError):
                assess_runtime_inventory(bad, image)

    def test_old_or_missing_musl_blocks_both_runtime_images(self):
        for image in ("api", "web"):
            for name in ("musl", "musl-utils"):
                for version in (None, "1.2.6-r2", "1.2.6-r3"):
                    packages = [
                        {"Name": n, "Version": v}
                        for n, v in (
                            ("zlib", "1.4-r0"),
                            ("libxpm", "3.5.20-r0"),
                            ("brotli-libs", "1.2.1-r0"),
                            ("libxslt", "1.1.43-r4"),
                            ("libxml2", "2.13.9-r5"),
                            ("nginx", "1.30.7-r1"),
                            ("krb5-libs", "1.22.5-r0"),
                            ("busybox", "1.37.0-r35"),
                            ("busybox-binsh", "1.37.0-r35"),
                            ("sqlite-libs", "3.54.1-r2"),
                            ("libcrypto3", "3.5.10-r0"),
                            ("libssl3", "3.5.10-r0"),
                            ("musl", "1.2.6-r5"),
                            ("musl-utils", "1.2.6-r5"),
                        )
                    ]
                    packages = [p for p in packages if p["Name"] != name or version is not None]
                    for package in packages:
                        if package["Name"] == name:
                            package["Version"] = version
                    report = self.report()
                    report["Results"][0]["Packages"] = packages
                    with self.subTest(image=image, package=name, version=version), self.assertRaises(ValueError):
                        assess_runtime_inventory(report, image)

    def test_old_or_missing_brotli_blocks_web_runtime(self):
        for version in (None, "1.2.0-r1", "1.2.1-r0"):
            packages = [
                {"Name": n, "Version": v}
                for n, v in (
                    ("zlib", "1.4-r0"),
                    ("libxpm", "3.5.20-r0"),
                    ("libxslt", "1.1.43-r4"),
                    ("libxml2", "2.13.9-r5"),
                    ("nginx", "1.30.7-r1"),
                    ("krb5-libs", "1.22.5-r0"),
                    ("busybox", "1.37.0-r35"),
                    ("busybox-binsh", "1.37.0-r35"),
                    ("sqlite-libs", "3.54.1-r2"),
                    ("libcrypto3", "3.5.10-r0"),
                    ("libssl3", "3.5.10-r0"),
                    ("musl", "1.2.6-r5"),
                    ("musl-utils", "1.2.6-r5"),
                )
            ]
            if version is not None:
                packages.append({"Name": "brotli-libs", "Version": version})
            report = self.report()
            report["Results"][0]["Packages"] = packages
            assess_runtime_inventory(report, "api")
            with self.subTest(version=version):
                if version == "1.2.1-r0":
                    assess_runtime_inventory(report, "web")
                else:
                    with self.assertRaisesRegex(ValueError, "brotli-libs"):
                        assess_runtime_inventory(report, "web")

    def test_clean_and_all_severities_counted_including_unfixed(self):
        report = self.report()
        self.assertEqual(assess(report, IMAGE)["HIGH"], 0)
        report["Results"][0]["Vulnerabilities"] = [{"Severity": s} for s in ("HIGH", "CRITICAL", "MEDIUM")]
        counts = assess(report, IMAGE)
        self.assertEqual((counts["HIGH"], counts["CRITICAL"], counts["MEDIUM"]), (1, 1, 1))

    def test_missing_inventory_unknown_os_eol_wrong_id_and_malformed_fail_closed(self):
        for mutation in ("empty", "id", "os", "eol", "severity"):
            report = self.report()
            if mutation == "empty":
                report["Results"] = []
            elif mutation == "id":
                report["Metadata"]["ImageID"] = "wrong"
            elif mutation == "os":
                report["Metadata"]["OS"] = {}
            elif mutation == "eol":
                report["Metadata"]["OS"]["EOSL"] = True
            else:
                report["Results"][0]["Vulnerabilities"] = [{"Severity": "invented"}]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                assess(report, IMAGE)


if __name__ == "__main__":
    unittest.main()
