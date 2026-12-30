import unittest

from scripts.ci.classify_changes import adviser_only


class AdviserScope(unittest.TestCase):
    def test_only_integration_with_isolated_code(self):
        code = ["backend/app/accounts/public_read.py", "docs/adviser-public-read.md"]
        self.assertTrue(adviser_only(code, "phase2/integration"))
        for base in ("main", "", "phase2/integration-extra"):
            self.assertFalse(adviser_only(code, base))
        for path in (
            "Dockerfile",
            "backend/app/main.py",
            "backend/app/accounts/access.py",
            "package-lock.json",
            "frontend/src/main.js",
            "<classification-failed>",
            "<full-run>",
        ):
            self.assertFalse(adviser_only([*code, path], "phase2/integration"))
        self.assertFalse(adviser_only([], "phase2/integration"))
        self.assertFalse(adviser_only([".github/workflows/quality.yml"], "phase2/integration"))
