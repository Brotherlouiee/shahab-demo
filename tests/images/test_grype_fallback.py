"""Negative acceptance checks for the PR-only independent fallback."""
import copy
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from grype_fallback import (
    PROVIDERS, TOOLS, apk_inventory, assess_grype, fallback_scan, validate_db, validate_inventory,
)
from release_policy import validate_image_evidence

IMAGE = "sha256:" + "a" * 64


class GrypeFallbackTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 12, tzinfo=UTC)
        self.status = {
            "valid": True, "schemaVersion": "v6.1.11",
            "built": (self.now - timedelta(hours=1)).isoformat(),
            "from": "https://grype.anchore.io/databases/v6/vulnerability-db_v6.1.11_2027-01-01T00:20:54Z_1798784469.tar.zst?checksum=sha256%3A" + "f" * 64,
            "path": "/tmp/test/vulnerability.db",
        }
        self.providers = [
            {"name": n, "dateCaptured": (self.now - timedelta(hours=2)).isoformat(), "inputDigest": "xxh64:" + "f" * 16}
            for n in PROVIDERS
        ]
        self.meta = {"imageID": IMAGE, "os": "linux", "architecture": "amd64"}
        self.sbom = {"source": {"type": "image", "metadata": self.meta}, "distro": {"id": "alpine", "versionID": "3.24.0"},
                     "descriptor": {"name": "syft", "version": TOOLS["syft"][0]}, "artifacts": []}
        self.report = {
            "source": {"type": "image", "target": self.meta},
            "distro": {"name": "alpine", "version": "3.24.0"},
            "descriptor": {"name": "grype", "version": TOOLS["grype"][0],
                           "configuration": {"only-fixed": False, "only-notfixed": False, "ignore-wontfix": "",
                                             "exclude": [], "include-matcher-suppressions": True},
                           "db": {"status": self.status, "providers": {
                               p["name"]: {"captured": p["dateCaptured"], "input": p["inputDigest"]} for p in self.providers
                           }}}, "matches": [],
        }

    def test_freshness_and_provider_requirements(self):
        validate_db(self.status, self.providers, self.now)
        for delta in (timedelta(seconds=-1), timedelta(hours=24, seconds=1)):
            bad = copy.deepcopy(self.status)
            bad["built"] = (self.now - delta).isoformat()
            with self.assertRaises(ValueError):
                validate_db(bad, self.providers, self.now)
        for field, val in (("valid", False), ("schemaVersion", "v5"), ("from", "https://other.example/db")):
            with self.assertRaises(ValueError):
                validate_db({**self.status, field: val}, self.providers, self.now)
        with self.assertRaises(ValueError):
            validate_db(self.status, self.providers[:-1], self.now)
        for bad in (self.providers + self.providers, [{**p, "dateCaptured": (self.now - timedelta(days=2)).isoformat()} for p in self.providers]):
            with self.assertRaises(ValueError):
                validate_db(self.status, bad, self.now)

    def test_apk_inventory(self):
        self.assertEqual(apk_inventory("P:x\nV:1\n\nP:y\nV:2\n"), {("x", "1"), ("y", "2")})
        for bad in ("", "P:x\n", "P:x\nV:1\n\nP:x\nV:1\n"):
            with self.assertRaises(ValueError):
                apk_inventory(bad)

    def test_inventory_coverage_os_version_and_python(self):
        apk = {("zlib", "1.4-r0"), ("musl", "1.2.6-r5"), ("musl-utils", "1.2.6-r5"),
               ("busybox-binsh", "1.37.0-r35"), ("busybox", "1.37.0-r35"), ("krb5-libs", "1.22.5-r0"),
               ("sqlite-libs", "3.54.1-r2")}
        for n, v in sorted(apk):
            self.sbom["artifacts"].append({"id": n, "name": n, "version": v, "type": "apk"})
        self.sbom["artifacts"].append({"id": "py", "name": "Foo_Bar", "version": "2", "type": "python"})
        python = {("foo-bar", "2")}
        validate_inventory(self.sbom, IMAGE, "api", apk, python, "3.24.0", self.now)
        for mutation in ("image", "os", "missing", "python", "pip"):
            bad = copy.deepcopy(self.sbom)
            if mutation == "image":
                bad["source"]["metadata"]["imageID"] = "wrong"
            if mutation == "os":
                bad["distro"]["versionID"] = "3.21"
            if mutation == "missing":
                bad["artifacts"].pop(0)
            if mutation == "python":
                bad["artifacts"].pop()
            if mutation == "pip":
                bad["artifacts"].append({"id": "pip", "name": "pip", "version": "1", "type": "python"})
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_inventory(bad, IMAGE, "api", apk, python, "3.24.0", self.now)

    def test_high_critical_unfixed_and_related_count(self):
        self.report["matches"] = [
            {"artifact": {"id": "a"}, "vulnerability": {"id": "CVE-a", "severity": "High", "fix": {"state": "not-fixed"}}},
            {"artifact": {"id": "b"}, "vulnerability": {"id": "CVE-b", "severity": "Low", "fix": {"state": "unknown"}},
             "relatedVulnerabilities": [{"severity": "Critical"}]},
        ]
        counts = assess_grype(self.report, IMAGE, self.sbom, {"a", "b"}, self.status, self.providers, self.now)
        self.assertEqual(counts["HIGH"], 1)
        self.assertEqual(counts["CRITICAL"], 1)
        for mutation in ("wrong-image", "missing-matches", "suppressed", "filter", "db", "uncatalogued"):
            bad = copy.deepcopy(self.report)
            if mutation == "wrong-image":
                bad["source"]["target"]["imageID"] = "wrong"
            if mutation == "missing-matches":
                del bad["matches"]
            if mutation == "suppressed":
                bad["ignoredMatches"] = [{}]
            if mutation == "filter":
                bad["descriptor"]["configuration"]["only-fixed"] = True
            if mutation == "db":
                bad["descriptor"]["db"]["status"]["from"] = "unknown"
            if mutation == "uncatalogued":
                bad["matches"][0]["artifact"]["id"] = "missing"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                assess_grype(bad, IMAGE, self.sbom, {"a", "b"}, self.status, self.providers, self.now)

    def test_no_production_release_or_unapproved_fallback(self):
        with self.assertRaises(ValueError):
            validate_image_evidence("a"*40, {"testOnly": True, "scannerKind": "grype"}, {}, [])
        for event, choice in (("push", "true"), ("workflow_dispatch", "true"), ("pull_request", "false")):
            with patch.dict("os.environ", {"GITHUB_EVENT_NAME": event, "SHAHAB_GRYPE_FALLBACK": choice}), self.assertRaises(ValueError):
                fallback_scan({}, "", None, None, None)
