"""Classify a GitHub change so documentation-only PRs can skip heavy CI jobs."""

from __future__ import annotations

import os
import subprocess
from pathlib import PurePosixPath


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=False, text=True, capture_output=True)


def is_document(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return normalized.startswith(("docs/", ".agents/skills/")) or PurePosixPath(normalized).suffix.casefold() in {
        ".md",
        ".mdx",
        ".rst",
        ".adoc",
    }


def is_docs_only_scope(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return is_document(normalized) or normalized == "scripts/ci/classify_changes.py"


def validate_classifier_rules() -> None:
    cases = {
        "docs/phase5/contract.md": (True, True),
        ".agents/skills/shahab-planner/SKILL.md": (True, True),
        ".agents/skills/shahab-planner/scripts/validate_plan.py": (True, True),
        "AGENTS.md": (True, True),
        "scripts/ci/classify_changes.py": (False, True),
        "backend/app/main.py": (False, False),
        "frontend/src/main.js": (False, False),
    }
    for path, expected in cases.items():
        actual = (is_document(path), is_docs_only_scope(path))
        if actual != expected:
            raise RuntimeError(f"CI classifier policy regression for {path}: expected {expected}, received {actual}")


def is_frontend(path: str) -> bool:
    p = path.replace("\\", "/")
    return (
        p.startswith(("src/", "frontend/", "public/", "assets/", "tests/e2e/", "tests/unit/"))
        or p in {"index.html", "package.json", "package-lock.json"}
        or p.startswith(("vite.config.", "playwright.", "tailwind.config.", "postcss.config."))
        or p.startswith("scripts/ci/verify_e2e_partition.")
    )


# Only these backend modules and their checks are isolated from the phase-one
# frontend and shipping images. A mixed or unrecognized change runs both suites.
ADVISER_FILES = {
    "backend/app/application/mcp_session.py",
    "backend/tests/test_mcp_session.py",
    "backend/app/accounts/public_read.py",
    "backend/app/application/source_access.py",
    "backend/tests/test_public_read.py",
    "backend/tests/test_account_access_postgresql.py",
}
ADVISER_CHECKS = {
    "scripts/phase2_host.py",
    "scripts/phase2_probe.py",
    "scripts/ci/classify_changes.py",
    "tests/ci/test_adviser_scope.py",
    ".github/workflows/quality.yml",
}


def adviser_only(paths: list[str], target: str) -> bool:
    return (
        target == "phase2/integration"
        and any(path in ADVISER_FILES for path in paths)
        and all(path in ADVISER_FILES or path in ADVISER_CHECKS or is_document(path) for path in paths)
    )


def main() -> int:
    base = os.environ.get("BASE_SHA", "").strip()
    head = os.environ.get("HEAD_SHA", "").strip()
    force_full = os.environ.get("FORCE_FULL", "").casefold() in {"1", "true", "yes"}

    paths: list[str]
    is_pull_request = os.environ.get("GITHUB_EVENT_NAME", "").casefold() == "pull_request"

    if force_full or not head or set(head) == {"0"}:
        paths = ["<full-run>"]
    else:
        if is_pull_request:
            # Long-lived PR event payloads can carry an old base.sha. Fetch the
            # current target branch instead; GitHub's PR merge commit includes
            # that target snapshot plus this PR's changes.
            base_ref = os.environ.get("GITHUB_BASE_REF", "").strip()
            if base_ref:
                base = f"refs/remotes/origin/{base_ref}"
                fetched = run(
                    "git",
                    "fetch",
                    "--no-tags",
                    "--depth=1",
                    "origin",
                    f"refs/heads/{base_ref}:{base}",
                )
            else:
                fetched = subprocess.CompletedProcess(
                    args=["git", "fetch"],
                    returncode=1,
                    stdout="",
                    stderr="GITHUB_BASE_REF is unavailable",
                )
        elif base:
            fetched = run("git", "fetch", "--no-tags", "--depth=1", "origin", base)
        else:
            fetched = subprocess.CompletedProcess(
                args=["git", "fetch"],
                returncode=1,
                stdout="",
                stderr="BASE_SHA is unavailable",
            )

        compare_ref = base if base else ""
        if fetched.returncode or not compare_ref:
            paths = ["<classification-failed>"]
        else:
            diff = run("git", "diff", "--name-only", "--no-renames", compare_ref, head)
            if diff.returncode:
                print("::warning::Could not classify changed files; running all relevant jobs.")
                paths = ["<classification-failed>"]
            else:
                paths = [line for line in diff.stdout.splitlines() if line]

    validate_classifier_rules()
    docs_only = bool(paths) and all(is_docs_only_scope(path) for path in paths)
    full_product = not docs_only
    frontend = full_product and (
        force_full or "<classification-failed>" in paths or any(is_frontend(path) for path in paths)
    )
    has_docs = any(is_document(path) for path in paths)

    target = os.environ.get("GITHUB_BASE_REF", "") if is_pull_request and not force_full else ""
    isolated = adviser_only(paths, target)
    outputs = {
        "run_phase_one": full_product and not isolated,
        "docs_only": docs_only,
        "has_docs": has_docs,
        "run_quality": full_product,
        "run_security": full_product,
        "run_images": full_product and not isolated,
        "run_us13": frontend,
    }
    output_file = os.environ.get("GITHUB_OUTPUT")
    if not output_file:
        raise RuntimeError("GITHUB_OUTPUT is required")
    with open(output_file, "a", encoding="utf-8") as stream:
        for key, value in outputs.items():
            stream.write(f"{key}={'true' if value else 'false'}\n")

    print("Changed paths:")
    for path in paths:
        print(f"  {path}")
    print("Classifier policy self-check: PASS")
    print("CI scope:", ", ".join(f"{key}={str(value).lower()}" for key, value in outputs.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
