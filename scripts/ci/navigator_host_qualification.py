"""Development-only Navigator Host qualification; never grants network authority."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import sqlite3
import subprocess
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

SCHEMA = "shahab-navigator-host-qualification/v2"
PIN_FIELDS = {"os", "kernel", "architecture", "runner_image", "package_manager", "packages", "docker", "uid", "gid"}
RPM_DB_PATHS = (pathlib.Path("/usr/lib/sysimage/rpm"), pathlib.Path("/var/lib/rpm"))
RPM_NATIVE_COMMANDS = ("docker", "dockerd", "containerd", "runc")
RPM_QUERY = r"%{NAME}\t%{EPOCHNUM}:%{VERSION}-%{RELEASE}\t%{ARCH}\n"


def package_manager(release: Mapping[str, Any]) -> str:
    if release.get("ID") in {"ubuntu", "debian"} and release.get("VERSION_ID"):
        return "deb"
    if release.get("ID") == "fedora" and release.get("VERSION_ID") == "45":
        return "rpm"
    raise ValueError("unreviewed Linux distribution or version")


def package_rows(rows: list[list[str]], manager: str) -> list[list[str]]:
    if manager not in {"deb", "rpm"}:
        raise ValueError("unsupported package manager")
    if not isinstance(rows, list) or not rows or rows != sorted(rows):
        raise ValueError("invalid package inventory")
    if any(not isinstance(p, list) or len(p) != 3 or not all(isinstance(v, str) and v for v in p) for p in rows):
        raise ValueError("invalid package pin")
    if manager == "deb":
        # Multiarch-qualified names must agree with the architecture field.
        if any(":" in n and n.rsplit(":", 1)[1] != a for n, _, a in rows):
            raise ValueError("invalid DEB architecture pin")
        if len({(n.split(":", 1)[0], a) for n, _, a in rows}) != len(rows):
            raise ValueError("duplicate DEB package pin")
    else:
        for n, v, a in rows:
            if (
                not re.fullmatch(r"[A-Za-z0-9_+.-]+", n)
                or not re.fullmatch(r"(?:0|[1-9][0-9]*):[^:\s]+-[^:\s]+", v)
                or a not in {"x86_64", "i686", "noarch", "key"}
                or (n == "gpg-pubkey") != (a == "key")
            ):
                raise ValueError("invalid RPM NEVRA pin")
        # Install-only kernel packages may legitimately coexist. Reject an exact
        # duplicate NEVRA, not different versions of the same installed name.
        if len({tuple(row) for row in rows}) != len(rows):
            raise ValueError("duplicate RPM package pin")
    return rows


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
        if len(status) != 3 or status[2] != " " or status[1] in "HUFWt":
            raise ValueError("incomplete or inconsistent DEB package state")
        if status[1] != "i":
            continue
        if not all((name, version, architecture)):
            raise ValueError("incomplete installed package identity")
        packages.append([name, version, architecture])
    return package_rows(sorted(packages), "deb")


def installed_rpm_packages(raw: str) -> list[list[str]]:
    packages = []
    for line in raw.splitlines():
        name, evr, architecture = line.split("\t")
        # RPM public keys have no executable architecture; preserve their
        # exact epoch/version/release as a distinct explicit inventory entry.
        if name == "gpg-pubkey" and architecture in {"", "(none)", "noarch"}:
            architecture = "key"
        packages.append([name, evr, architecture])
    return package_rows(sorted(packages), "rpm")


def verify_native_rpm_kernel(rows: list[list[str]], release: str) -> None:
    if not any(n == "kernel-core" and f"{v.split(':', 1)[1]}.{a}" == release for n, v, a in rows):
        raise ValueError("running kernel not in native Fedora RPM inventory")


def native_inventory(manager: str) -> list[list[str]]:
    if manager == "deb":
        return installed_packages(
            command("dpkg-query", "-W", "-f=${db:Status-Abbrev}\\t${binary:Package}\\t${Version}\\t${Architecture}\\n")
        )
    if manager == "rpm":
        return installed_rpm_packages(subprocess.check_output(["rpm", "-qa", "--qf", RPM_QUERY], text=True, timeout=30))
    raise ValueError("unsupported package manager")


def snapshot_rpm_database(source: pathlib.Path, destination: pathlib.Path) -> int:
    """Copy a consistent SQLite snapshot, including committed WAL pages.

    This is read-only against the source. Never rebuild or repair RPM DB here.
    The eventual scan must still match the before/after canonical NEVRA.
    """
    if source.is_symlink() or not source.is_file() or destination.exists():
        raise ValueError("invalid RPM DB snapshot path")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as src:
        src.execute("PRAGMA query_only=ON")
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("invalid RPM DB snapshot")
            count = dst.execute("SELECT count(*) FROM Packages").fetchone()[0]
    if count <= 0:
        raise ValueError("empty RPM DB snapshot")
    return count


def snapshot_package_database(observed: Mapping[str, Any], target: pathlib.Path) -> None:
    verify_identity(observed, observed)
    identity = observed["identity"]
    manager = identity["package_manager"]
    target.mkdir(parents=True, exist_ok=False)
    os_release = target / "etc/os-release"
    os_release.parent.mkdir(parents=True)
    shutil.copyfile("/etc/os-release", os_release)
    if manager == "deb":
        source = pathlib.Path("/var/lib/dpkg/status")
        destination = target / "var/lib/dpkg/status"
        destination.parent.mkdir(parents=True)
        shutil.copyfile(source, destination)
    else:
        native = pathlib.Path(command("rpm", "--eval", "%{_dbpath}")).resolve(strict=True)
        if native not in RPM_DB_PATHS:
            raise ValueError("unreviewed native Fedora RPM database location")
        count = snapshot_rpm_database(native / "rpmdb.sqlite", target / "usr/lib/sysimage/rpm/rpmdb.sqlite")
        if count != len(identity["packages"]):
            raise ValueError("RPM DB snapshot count and native inventory differ")
    if native_inventory(manager) != identity["packages"]:
        raise ValueError("native package inventory changed during snapshot")


def package_owners(path: pathlib.Path, manager: str, inventory: list[list[str]]) -> list[list[str]]:
    if manager == "rpm":
        result = subprocess.run(
            ["rpm", "-qf", "--qf", RPM_QUERY, str(path)], capture_output=True, text=True, timeout=30
        )
        return installed_rpm_packages(result.stdout) if result.returncode == 0 else []
    if manager != "deb":
        raise ValueError("unsupported package manager")
    names = set()
    for candidate in {str(path), str(path).removeprefix("/usr") if str(path).startswith("/usr/lib") else str(path)}:
        result = subprocess.run(["dpkg-query", "-S", candidate], capture_output=True, text=True, timeout=30)
        if result.returncode == 0:
            names.update(v.split(": ", 1)[0] for v in result.stdout.splitlines() if ": " in v)
    return sorted(row for row in inventory if row[0] in names or row[0].split(":", 1)[0] in names)


def capture() -> dict[str, Any]:
    if platform.system() != "Linux":
        raise ValueError("Linux required")
    release = platform.freedesktop_os_release()
    docker = json.loads(
        command("docker", "--host", "unix:///var/run/docker.sock", "version", "--format", "{{json .Server}}")
    )
    if not isinstance(docker, dict):
        raise ValueError("Docker Server missing")
    manager = package_manager(release)
    rows = native_inventory(manager)
    image = {"os": os.environ.get("ImageOS", ""), "version": os.environ.get("ImageVersion", "")}
    identity = {
        "os": {k: release.get(k, "") for k in ("ID", "VERSION_ID", "VERSION_CODENAME")},
        "kernel": {"release": platform.release(), "version": platform.version()},
        "architecture": platform.machine(),
        "runner_image": image,
        "package_manager": manager,
        "packages": rows,
        "docker": {k: docker.get(k, "") for k in ("Version", "ApiVersion", "Os", "Arch", "KernelVersion")},
        "uid": os.geteuid(),
        "gid": os.getegid(),
    }
    return make_identity(identity)


def make_identity(identity: Mapping[str, Any]) -> dict[str, Any]:
    if set(identity) != PIN_FIELDS:
        raise ValueError("host identity fields mismatch")
    if not isinstance(identity["os"], dict) or package_manager(identity["os"]) != identity["package_manager"]:
        raise ValueError("package manager and distribution differ")
    if (
        not identity["os"].get("VERSION_ID")
        or not identity["kernel"].get("release")
        or not identity["kernel"].get("version")
    ):
        raise ValueError("incomplete OS/kernel identity")
    if identity["architecture"] != "x86_64":
        raise ValueError("unsupported architecture")
    if (
        not identity["docker"].get("Version")
        or not identity["docker"].get("ApiVersion")
        or identity["docker"].get("Os") != "linux"
        or identity["docker"].get("Arch") != "amd64"
    ):
        raise ValueError("incomplete or unsupported Docker identity")
    if identity["docker"].get("KernelVersion") != identity["kernel"]["release"]:
        raise ValueError("Docker server not bound to observed kernel")
    rows = package_rows(identity["packages"], identity["package_manager"])
    if identity["package_manager"] == "rpm":
        verify_native_rpm_kernel(rows, identity["kernel"]["release"])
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


def scanned_package_inventory(sbom: Mapping[str, Any], manager: str) -> list[list[str]]:
    rows = []
    for artifact in sbom["artifacts"]:
        if artifact["type"] != manager:
            continue
        name, metadata = artifact["name"], artifact["metadata"]
        arch = metadata["architecture"]
        if manager == "rpm":
            if metadata.get("name") != name:
                raise ValueError("RPM artifact name/metadata mismatch")
            epoch = metadata.get("epoch")
            if epoch is None:
                epoch = 0
            if type(epoch) is not int or epoch < 0:
                raise ValueError("invalid RPM artifact epoch")
            version = f"{epoch}:{metadata['version']}-{metadata['release']}"
            public = artifact["version"]
            if public != (version if epoch else version.split(":", 1)[1]):
                raise ValueError("RPM artifact EVR/metadata mismatch")
            if name == "gpg-pubkey" and arch in {"", "(none)", "noarch"}:
                arch = "key"
        else:
            version = artifact["version"]
        rows.append([name, version, arch])
    return package_rows(sorted(rows), manager)


def verify_package_inventory(rows: list[list[str]], release: Mapping[str, Any], sbom: Mapping[str, Any]) -> None:
    manager = package_manager(release)
    distro = sbom.get("distro", {})
    if distro.get("id") != release["ID"] or distro.get("versionID") != release["VERSION_ID"]:
        raise ValueError("scan distribution/version mismatch")
    expected = package_rows(rows, manager)
    if manager == "deb":
        expected = sorted([[name.split(":", 1)[0], version, arch] for name, version, arch in expected])
    if expected != scanned_package_inventory(sbom, manager):
        raise ValueError("exact installed package versions/architecture and SBOM differ")


def verify_scanned_packages(observed: Mapping[str, Any], sbom: Mapping[str, Any]) -> None:
    verify_identity(observed, observed)
    identity = observed["identity"]
    verify_package_inventory(identity["packages"], identity["os"], sbom)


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
    "host-package-inventory.json",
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
    required = ("ubuntu", "debian") if distro == "debian" else (distro,)
    for name in (*required, "github", "nvd", "eol", "govulndb"):
        if name not in providers or not recent(providers[name]["dateCaptured"]):
            raise ValueError("missing or stale scanner provider: " + name)


def verify_native_evidence(
    observed: Mapping[str, Any], rows: list[dict[str, Any]], *, check_current: bool = False
) -> set[str]:
    identity = observed["identity"]
    manager = identity["package_manager"]
    inventory = {tuple(p) for p in identity["packages"]}
    paths: set[str] = set()
    roles: set[str] = set()
    linked: set[str] = set()
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing native linked file inventory")
    for row in rows:
        if set(row) != {"path", "sha256", "packages", "roles"}:
            raise ValueError("native linked file fields mismatch")
        path = pathlib.Path(row["path"])
        if (
            not path.is_absolute()
            or ".." in path.parts
            or str(path) != row["path"]
            or row["path"] in paths
            or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"])
        ):
            raise ValueError("invalid or duplicate native file evidence")
        paths.add(row["path"])
        owners = row["packages"]
        if owners:
            package_rows(owners, manager)
            if not {tuple(owner) for owner in owners} <= inventory:
                raise ValueError("native file owner not in installed inventory")
        linked.update(owner[0].split(":", 1)[0] for owner in owners)
        names = row["roles"]
        if not isinstance(names, list) or names != sorted(set(names)) or not set(names) <= set(RPM_NATIVE_COMMANDS):
            raise ValueError("invalid native runtime role")
        if set(names) & roles:
            raise ValueError("duplicate native runtime role")
        roles.update(names)
        if manager == "rpm" and names and not owners:
            raise ValueError("unowned Fedora native runtime binary")
        if manager == "rpm" and check_current:
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
                raise ValueError("native Fedora runtime binary/file drift")
            if package_owners(path, manager, identity["packages"]) != owners:
                raise ValueError("native Fedora runtime ownership drift")
            for name in names:
                actual = shutil.which(name)
                if not actual or pathlib.Path(actual).resolve(strict=True) != path:
                    raise ValueError("native Fedora runtime path drift")
    if manager == "rpm" and roles != set(RPM_NATIVE_COMMANDS):
        raise ValueError("missing native Fedora engine/runtime roles")
    return linked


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
    if read_json(path / "host-package-inventory.json") != observed["identity"]["packages"]:
        raise ValueError("native inventory evidence differs from host identity")
    verify_scanned_packages(observed, read_json(path / "os-sbom.json"))
    summary = read_json(path / "host-security-summary.json")
    linked = read_json(path / "linked-os-diagnostic.json")
    native_linked = verify_native_evidence(
        observed, read_json(path / "actual-host-native-libraries.json"), check_current=current_identity is not None
    )
    if linked.get("linked_packages") != sorted(native_linked) or linked.get("high_critical_tuples") != [
        row for row in summary["findings"]["os"] if row[2] in native_linked
    ]:
        raise ValueError("native linked findings do not match exact file owners")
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
    if len(runtime) < 30 or not runtime <= scanned or ("shahab-mcp-core", "0.2.7.dev58") not in runtime:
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
    snapshot = subs.add_parser("snapshot")
    snapshot.add_argument("identity", type=pathlib.Path)
    snapshot.add_argument("output", type=pathlib.Path)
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
    elif args.action == "snapshot":
        observed = read_json(args.identity)
        verify_identity(observed, capture())
        snapshot_package_database(observed, args.output)
        print("Native package database snapshot verified; no live authority granted.")
    else:
        p = args.evidence
        result = verify_evidence_directory(p)
        write_json(p / "navigator-host-qualification.json", result)
        print(json.dumps(result, sort_keys=True))
        if not result["full_host_security_pass"]:
            raise SystemExit("Full Host security gate remains blocked; no live authority.")


if __name__ == "__main__":
    main()
