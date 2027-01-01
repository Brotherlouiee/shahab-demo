"""Development-only Navigator Host qualification; never grants network authority."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import platform
import re
import subprocess
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

SCHEMA = "shahab-navigator-host-qualification/v1"
PIN_FIELDS = {"os", "kernel", "architecture", "runner_image", "dpkg", "docker", "uid", "gid"}


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def command(*args: str) -> str:
    return subprocess.check_output(args, text=True, timeout=30).strip()


def installed_packages(raw: str) -> list[list[str]]:
    packages = []
    for line in raw.splitlines():
        status, name, version, architecture = line.split("\t")
        if status[:2] != "ii":
            continue
        if not all((name, version, architecture)):
            raise ValueError("incomplete installed package identity")
        packages.append([name, version, architecture])
    if not packages or len({(p[0], p[2]) for p in packages}) != len(packages):
        raise ValueError("empty or ambiguous package inventory")
    return sorted(packages)


def capture() -> dict[str, Any]:
    if platform.system() != "Linux":
        raise ValueError("Linux required")
    release = platform.freedesktop_os_release()
    docker = json.loads(
        command("docker", "--host", "unix:///var/run/docker.sock", "version", "--format", "{{json .Server}}")
    )
    if not isinstance(docker, dict):
        raise ValueError("Docker Server missing")
    rows = installed_packages(
        command("dpkg-query", "-W", "-f=${db:Status-Abbrev}\\t${binary:Package}\\t${Version}\\t${Architecture}\\n")
    )
    image = {"os": os.environ.get("ImageOS", ""), "version": os.environ.get("ImageVersion", "")}
    identity = {
        "os": {k: release.get(k, "") for k in ("ID", "VERSION_ID", "VERSION_CODENAME")},
        "kernel": {"release": platform.release(), "version": platform.version()},
        "architecture": platform.machine(),
        "runner_image": image,
        "dpkg": rows,
        "docker": {k: docker.get(k, "") for k in ("Version", "ApiVersion", "Os", "Arch", "KernelVersion")},
        "uid": os.geteuid(),
        "gid": os.getegid(),
    }
    return make_identity(identity)


def make_identity(identity: Mapping[str, Any]) -> dict[str, Any]:
    if set(identity) != PIN_FIELDS:
        raise ValueError("host identity fields mismatch")
    if not isinstance(identity["os"], dict) or identity["os"].get("ID") not in {"ubuntu", "debian"}:
        raise ValueError("unreviewed Linux distribution")
    if (
        not identity["os"].get("VERSION_ID")
        or not identity["kernel"].get("release")
        or not identity["kernel"].get("version")
    ):
        raise ValueError("incomplete OS/kernel identity")
    if identity["architecture"] != "x86_64":
        raise ValueError("unsupported architecture")
    if not identity["docker"].get("Version") or not identity["docker"].get("ApiVersion"):
        raise ValueError("incomplete Docker identity")
    if identity["docker"].get("KernelVersion") != identity["kernel"]["release"]:
        raise ValueError("Docker server not bound to observed kernel")
    rows = identity["dpkg"]
    if not isinstance(rows, list) or not rows or rows != sorted(rows):
        raise ValueError("invalid package inventory")
    if any(not isinstance(p, list) or len(p) != 3 or not all(isinstance(v, str) and v for v in p) for p in rows):
        raise ValueError("invalid package pin")
    if len({(p[0], p[2]) for p in rows}) != len(rows):
        raise ValueError("duplicate package pin")
    if not all(
        isinstance(identity[k], int) and not isinstance(identity[k], bool) and identity[k] > 0 for k in ("uid", "gid")
    ):
        raise ValueError("non-root Host identity required")
    return {"schema": SCHEMA, "identity": dict(identity), "identity_sha256": digest(identity)}


def verify_identity(expected: Mapping[str, Any], observed: Mapping[str, Any]) -> None:
    for label, value in (("expected", expected), ("observed", observed)):
        if value.get("schema") != SCHEMA or value != make_identity(value["identity"]):
            raise ValueError(f"{label} identity not canonical")
    if expected["identity_sha256"] != observed["identity_sha256"] or expected["identity"] != observed["identity"]:
        fields = sorted(k for k in PIN_FIELDS if expected["identity"][k] != observed["identity"][k])
        raise ValueError("unqualified Host identity mismatch: " + ",".join(fields))


def verify_scanned_packages(observed: Mapping[str, Any], sbom: Mapping[str, Any]) -> None:
    verify_identity(observed, observed)
    if sbom.get("distro", {}).get("id") != observed["identity"]["os"]["ID"]:
        raise ValueError("scan distribution mismatch")
    expected = {(name.split(":", 1)[0], version, arch) for name, version, arch in observed["identity"]["dpkg"]}
    scanned = {
        (a["name"], a["version"], a["metadata"]["architecture"]) for a in sbom["artifacts"] if a["type"] == "deb"
    }
    if expected != scanned:
        raise ValueError("exact installed package versions/architecture and SBOM differ")


def security_report(
    observed: Mapping[str, Any],
    summary: Mapping[str, Any],
    linked: Mapping[str, Any],
    evidence_sha256: str,
) -> dict[str, Any]:
    verify_identity(observed, observed)
    if not re.fullmatch(r"[a-f0-9]{64}", evidence_sha256):
        raise ValueError("missing exact evidence identity")
    if linked.get("full_host_gate_unchanged") is not True:
        raise ValueError("full Host gate not established")
    findings = summary["findings"]
    if set(findings) != {"os", "python", "venv"}:
        raise ValueError("incomplete security results")
    if any(not isinstance(v, list) for v in findings.values()):
        raise ValueError("invalid findings")

    def tuples(rows: list[Any]) -> set[tuple[str, ...]]:
        if any(
            not isinstance(row, list)
            or len(row) != 3
            or not all(isinstance(v, str) and v for v in row)
            or row[1].lower() not in {"high", "critical"}
            for row in rows
        ):
            raise ValueError("invalid security tuple")
        return set(map(tuple, rows))

    current_os = tuples(findings["os"])
    actual_linked = tuples(linked["high_critical_tuples"])
    if not actual_linked <= current_os:
        raise ValueError("linked finding not in full Host scan")
    python_findings, venv_findings = tuples(findings["python"]), tuples(findings["venv"])
    full_pass = not (current_os or python_findings or venv_findings)
    return {
        "schema": SCHEMA,
        "host_identity_sha256": observed["identity_sha256"],
        "security_evidence_sha256": evidence_sha256,
        "full_host_security_pass": full_pass,
        "counts": {
            "os": len(current_os),
            "python": len(python_findings),
            "venv": len(venv_findings),
            "linked_os": len(actual_linked),
        },
        "status": "eligible_for_review_only" if full_pass else "blocked_security",
        "live_authorized": False,
        "production_authorized": False,
    }


def read_json(path: pathlib.Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: pathlib.Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical(data) + b"\n")


EVIDENCE_FILES = (
    "host-security-summary.json",
    "linked-os-diagnostic.json",
    "db-status.json",
    "db-providers.json",
    "listing.json",
    "host-dpkg-inventory.txt",
    "host-python-inventory.json",
    "os-sbom.json",
    "python-sbom.json",
    "venv-sbom.json",
    "os-grype.json",
    "python-grype.json",
    "venv-grype.json",
    "actual-host-native-libraries.json",
    "navigator-host-identity.json",
    "navigator-host-after-scan.json",
)


def scan_findings(report: Mapping[str, Any]) -> list[list[str]]:
    if not isinstance(report.get("matches"), list):
        raise ValueError("missing scanner results")
    found = set()
    for match in report["matches"] + report.get("ignoredMatches", []):
        for vulnerability in [match["vulnerability"], *match.get("relatedVulnerabilities", [])]:
            if vulnerability["severity"].lower() in ("high", "critical"):
                found.add((vulnerability["id"], vulnerability["severity"], match["artifact"]["name"]))
    return [list(row) for row in sorted(found)]


def verify_scan_freshness(path: pathlib.Path, *, now: datetime | None = None, distro: str | None = None) -> None:
    now = now or datetime.now(UTC)

    def recent(value: str) -> bool:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return timedelta(0) <= now - stamp <= timedelta(hours=24)

    listing = read_json(path / "listing.json")
    if (
        listing.get("status") != "active"
        or not listing.get("schemaVersion", "").startswith("v6.")
        or not recent(listing["built"])
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", listing.get("checksum", ""))
    ):
        raise ValueError("stale or invalid scanner listing")
    db = read_json(path / "db-status.json")
    if db.get("valid") is not True or not recent(db["built"]):
        raise ValueError("stale or invalid scanner database")
    providers = {p["name"]: p for p in read_json(path / "db-providers.json")}
    distro = distro or read_json(path / "navigator-host-identity.json")["identity"]["os"]["ID"]
    for name in (distro, "github", "nvd", "eol", "govulndb"):
        if name not in providers or not recent(providers[name]["dateCaptured"]):
            raise ValueError("missing or stale scanner provider: " + name)


def verify_evidence_directory(
    path: pathlib.Path, *, current_identity: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    for name in EVIDENCE_FILES:
        item = path / name
        if not item.is_file() or item.is_symlink():
            raise ValueError("missing or non-regular scan evidence: " + name)
    observed = read_json(path / "navigator-host-identity.json")
    verify_identity(observed, read_json(path / "navigator-host-after-scan.json"))
    if current_identity is not None:
        verify_identity(observed, current_identity)
    verify_scan_freshness(path)
    verify_scanned_packages(observed, read_json(path / "os-sbom.json"))
    summary = read_json(path / "host-security-summary.json")
    linked = read_json(path / "linked-os-diagnostic.json")
    for source in ("os", "python", "venv"):
        if summary["findings"][source] != scan_findings(read_json(path / f"{source}-grype.json")):
            raise ValueError("raw scan and summary differ: " + source)
    evidence_sha = digest([[name, hashlib.sha256((path / name).read_bytes()).hexdigest()] for name in EVIDENCE_FILES])
    return security_report(observed, summary, linked, evidence_sha)


WORKER_SCAN_FILES = (
    "image-id.txt",
    "listing.json",
    "db-status.json",
    "db-providers.json",
    "sbom.json",
    "report.json",
    "runtime-rpm-inventory.txt",
    "runtime-python-inventory.json",
    "browser-binary.sha256",
)


def verify_worker_evidence(path: pathlib.Path, expected_image_id: str, *, actual_binary: str) -> dict[str, Any]:
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", expected_image_id):
        raise ValueError("exact immutable Worker image ID required")
    for name in WORKER_SCAN_FILES:
        item = path / name
        if not item.is_file() or item.is_symlink():
            raise ValueError("missing Worker evidence: " + name)
    verify_scan_freshness(path, distro="fedora")
    sbom, report = read_json(path / "sbom.json"), read_json(path / "report.json")
    if not (
        (path / "image-id.txt").read_text().strip()
        == expected_image_id
        == sbom["source"]["metadata"]["imageID"]
        == report["source"]["target"]["imageID"]
    ):
        raise ValueError("Worker scan image mismatch")
    if sbom["distro"]["id"] != "fedora" or sbom["distro"]["versionID"] != "45":
        raise ValueError("unexpected Worker distribution")
    rpm = [a for a in sbom["artifacts"] if a["type"] == "rpm"]
    names = {a["name"] for a in rpm}
    installed = set((path / "runtime-rpm-inventory.txt").read_text().splitlines())
    if (
        len(rpm) < 100
        or not {"chromium", "python3.12"} <= names
        or installed - {"gpg-pubkey"} != names - {"gpg-pubkey"}
    ):
        raise ValueError("Worker RPM inventory mismatch")

    def norm(name: str) -> str:
        return re.sub(r"[-_.]+", "-", name).lower()

    runtime = {(norm(n), v) for n, v in read_json(path / "runtime-python-inventory.json")}
    scanned = {(norm(a["name"]), a["version"]) for a in sbom["artifacts"] if a["type"] == "python"}
    if len(runtime) < 30 or not runtime <= scanned or ("shahab-mcp-core", "0.2.7.dev57") not in runtime:
        raise ValueError("Worker Python inventory mismatch")
    binary = (path / "browser-binary.sha256").read_text().split()
    if (
        len(binary) != 2
        or not re.fullmatch(r"[a-f0-9]{64}", actual_binary)
        or binary != [actual_binary, "/usr/lib64/chromium-browser/chromium-browser"]
    ):
        raise ValueError("Worker binary evidence mismatch")
    findings = scan_findings(report)
    result = {
        "image_id": expected_image_id,
        "chromium_sha256": actual_binary,
        "rpm_inventory": len(rpm),
        "python_runtime": len(runtime),
        "findings": findings,
        "worker_security_evidence_sha256": digest(
            [[n, hashlib.sha256((path / n).read_bytes()).hexdigest()] for n in WORKER_SCAN_FILES]
        ),
        "live_authorized": False,
        "production_authorized": False,
    }
    if findings:
        raise ValueError("Worker security gate blocked")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    cap = subs.add_parser("capture")
    cap.add_argument("output", type=pathlib.Path)
    compare = subs.add_parser("verify")
    compare.add_argument("expected", type=pathlib.Path)
    compare.add_argument("observed", type=pathlib.Path)
    report = subs.add_parser("report")
    report.add_argument("evidence", type=pathlib.Path)
    args = parser.parse_args()
    if args.action == "capture":
        result = capture()
        write_json(args.output, result)
        print("Exact installed Host identity:", result["identity_sha256"])
    elif args.action == "verify":
        verify_identity(read_json(args.expected), read_json(args.observed))
        print("Exact Host identity match; no live authority granted.")
    else:
        p = args.evidence
        result = verify_evidence_directory(p)
        write_json(p / "navigator-host-qualification.json", result)
        print(json.dumps(result, sort_keys=True))
        if not result["full_host_security_pass"]:
            raise SystemExit("Full Host security gate remains blocked; no live authority.")


if __name__ == "__main__":
    main()
