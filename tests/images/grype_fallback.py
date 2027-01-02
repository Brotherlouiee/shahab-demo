"""Owner-approved PR-only vulnerability scan when official Trivy DB is unavailable.

Never qualifies a production release. Catalog exact daemon image IDs, compare OS
and Python inventories independently, and require fresh database AND input feeds.
"""
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

TOOLS = {
    "grype": ("0.124.0", "eac3d7bfde660dcf286c32da3e470e1dd957fe5fe31bf4b32967587b35fb28fe"),
    "syft": ("1.58.0", "8bf6b1b9f1cd0b9eaca595f8f4b45f5d2815850a5b0f78d31fac0023772d24e8"),
}
DB_ORIGIN = "https://grype.anchore.io/databases/v6/"
PROVIDERS = {"alpine", "github", "nvd", "eol", "govulndb"}
# Reviewed Alpine vendor-supported main branches, not a generic EOL assertion.
# https://alpinelinux.org/releases/
ALPINE_EOL = {"3.22": date(2027, 5, 1), "3.23": date(2027, 11, 1),
              "3.24": date(2028, 6, 1), "3.25": date(2028, 11, 1)}
LEVELS = ("UNKNOWN", "NEGLIGIBLE", "LOW", "MEDIUM", "HIGH", "CRITICAL")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fresh_time(value, now):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or not timedelta(0) <= now - parsed <= timedelta(hours=24):
        raise ValueError("Grype DB or input provider is stale/future-dated")
    return parsed


def validate_db(status, providers, now):
    if status.get("valid") is not True or not re.fullmatch(r"v6\.\d+\.\d+", status.get("schemaVersion", "")):
        raise ValueError("Unrecognized or invalid Grype DB")
    built = fresh_time(status["built"], now)
    url = urllib.parse.urlparse(status["from"])
    if (url.scheme != "https" or url.netloc != "grype.anchore.io" or
            not re.fullmatch(r"/databases/v6/vulnerability-db_v6\.\d+\.\d+_[A-Za-z0-9:._-]+\.tar\.zst", url.path)
            or url.fragment or not re.fullmatch(r"sha256:[0-9a-f]{64}", urllib.parse.parse_qs(url.query).get("checksum", [""])[0])):
        raise ValueError("Unverified Grype DB distribution")
    names = [p["name"] for p in providers]
    if len(names) != len(set(names)) or not PROVIDERS <= set(names):
        raise ValueError("Missing or duplicate DB input providers")
    for p in providers:
        if p["name"] in PROVIDERS:
            captured = fresh_time(p["dateCaptured"], now)
            if captured > built or not re.fullmatch(r"(?:xxh64:[0-9a-f]{16}|sha256:[0-9a-f]{64})", p["inputDigest"]):
                raise ValueError("Invalid provider input identity")
    return built


def validate_distro(distro, now):
    version = distro.get("versionID", "")
    if distro.get("id") != "alpine" or not re.fullmatch(r"3\.\d+(?:\.\d+)?", version):
        raise ValueError("Unsupported fallback operating system")
    branch = ".".join(version.split(".")[:2])
    if branch not in ALPINE_EOL or now.date() >= ALPINE_EOL[branch]:
        raise ValueError("Alpine branch is not reviewed and supported")
    return version


def pkg_name(s):
    return re.sub(r"[-_.]+", "-", s).lower()


def apk_inventory(raw):
    pairs = set()
    for row in raw.split("\n\n"):
        if not row.strip():
            continue
        fields = {}
        for line in row.splitlines():
            if line.startswith(("P:", "V:")):
                key, val = line[0], line[2:]
                if key in fields:
                    raise ValueError("Malformed APK inventory")
                fields[key] = val
        pair = (fields.get("P"), fields.get("V"))
        if not all(pair) or pair in pairs:
            raise ValueError("Malformed or duplicate installed APK")
        pairs.add(pair)
    if not pairs:
        raise ValueError("Empty APK database")
    return pairs


def validate_inventory(sbom, image_id, name, installed_apks, installed_python, actual_os, now):
    source = sbom.get("source", {})
    meta = source.get("metadata", {})
    config = sbom.get("descriptor", {})
    if (source.get("type") != "image" or meta.get("imageID") != image_id or
            meta.get("os") != "linux" or meta.get("architecture") != "amd64" or
            config.get("name") != "syft" or config.get("version") != TOOLS["syft"][0]):
        raise ValueError("SBOM source or cataloger identity mismatch")
    expected_os = validate_distro(sbom.get("distro", {}), now)
    if actual_os != expected_os:
        raise ValueError("SBOM and runtime OS differ")
    artifacts = sbom.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("Missing SBOM packages")
    apk, python = set(), set()
    ids = set()
    for package in artifacts:
        if not all(isinstance(package.get(k), str) and package[k] for k in ("id", "name", "version", "type")):
            raise ValueError("Malformed SBOM package")
        if package["id"] in ids:
            raise ValueError("Duplicate package ID")
        ids.add(package["id"])
        if package["type"] == "apk":
            apk.add((package["name"], package["version"]))
        if package["type"] == "python":
            python.add((pkg_name(package["name"]), package["version"]))
    if not installed_apks or apk != installed_apks:
        raise ValueError("APK inventory coverage mismatch")
    if name == "api" and (not installed_python or not installed_python <= python or any(p[0] == "pip" for p in python)):
        raise ValueError("Python runtime inventory mismatch")
    # Reuse the exact existing patched-package assertions without presenting
    # this normalized inventory as a Trivy scan report.
    from security_gate import assess_runtime_inventory
    assess_runtime_inventory({"Results": [
        {"Class": "os-pkgs", "Packages": [{"Name": n, "Version": v} for n, v in sorted(apk)]},
        {"Class": "lang-pkgs", "Packages": [{"Name": n, "Version": v} for n, v in sorted(python)]},
    ]}, name)
    return ids


def assess_grype(report, image_id, sbom, ids, status, providers, now):
    descriptor = report.get("descriptor", {})
    source = report.get("source", {})
    if (descriptor.get("name") != "grype" or descriptor.get("version") != TOOLS["grype"][0] or
            source.get("type") != "image" or source.get("target", {}).get("imageID") != image_id or
            source.get("target") != sbom["source"]["metadata"]):
        raise ValueError("Grype report image or scanner identity mismatch")
    if report.get("distro", {}).get("name") != "alpine" or report["distro"].get("version") != sbom["distro"]["versionID"]:
        raise ValueError("Grype distro mismatch")
    conf = descriptor["configuration"]
    if (conf.get("only-fixed") is not False or conf.get("only-notfixed") is not False or
            conf.get("ignore-wontfix") != "" or conf.get("exclude") or
            conf.get("include-matcher-suppressions") is not True):
        raise ValueError("Grype report filters or suppression settings unsafe")
    # The scanner includes built-in exclusions for RPM/DEB kernel headers.
    # No user ignore rule or rule affecting the reviewed APK/Python images.
    for rule in conf.get("ignore", []):
        pkg = rule.get("package", {})
        if (pkg.get("type"), pkg.get("name"), rule.get("match-type")) not in {
            ("rpm", "kernel-headers", "exact-indirect-match"),
            ("deb", "linux(-.*)?-headers-.*", "exact-indirect-match"),
            ("deb", "linux-libc-dev", "exact-indirect-match"),
            ("deb", "linux-kbuild-.*", "exact-indirect-match"),
        }:
            raise ValueError("Unexpected Grype ignore rule")
    if report.get("ignoredMatches"):
        raise ValueError("Suppressed matches present; no acceptance")
    db = descriptor["db"]
    if db["status"] != status:
        raise ValueError("Grype DB changed during scan")
    validate_db(status, providers, now)
    for provider in providers:
        if provider["name"] in PROVIDERS:
            actual = db["providers"][provider["name"]]
            if actual["input"] != provider["inputDigest"] or fresh_time(actual["captured"], now).replace(microsecond=0) != fresh_time(provider["dateCaptured"], now).replace(microsecond=0):
                raise ValueError("Grype input identity mismatch")
    matches = report.get("matches")
    if not isinstance(matches, list):
        raise ValueError("Missing vulnerability match list")
    counts = {lvl: 0 for lvl in LEVELS}
    for match in matches:
        if match["artifact"]["id"] not in ids:
            raise ValueError("Match is not bound to catalogued package")
        vuln = match["vulnerability"]
        if not vuln.get("id") or not isinstance(vuln.get("fix"), dict):
            raise ValueError("Malformed finding")
        severities = [vuln["severity"].upper()] + [
            related["severity"].upper() for related in match.get("relatedVulnerabilities", [])
        ]
        if any(s not in LEVELS for s in severities):
            raise ValueError("Unknown vulnerability severity label")
        counts[max(severities, key=LEVELS.index)] += 1
    return counts


def pinned_tools(folder):
    for tool, (version, digest) in TOOLS.items():
        filename = f"{tool}_{version}_linux_amd64.tar.gz"
        archive = folder / filename
        url = f"https://github.com/anchore/{tool}/releases/download/v{version}/{filename}"
        with urllib.request.urlopen(url, timeout=120) as response, archive.open("xb") as out:
            for block in iter(lambda: response.read(1024 * 1024), b""):
                out.write(block)
        if sha(archive) != digest:
            raise ValueError("Scanner binary archive checksum mismatch")
        with tarfile.open(archive, "r:gz") as tar:
            entry = tar.getmember(tool)
            if not entry.isfile():
                raise ValueError("Invalid scanner executable")
            (folder / tool).write_bytes(tar.extractfile(entry).read())
        (folder / tool).chmod(0o755)


def scanner_env(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GRYPE_", "SYFT_"))}
    env.update(GRYPE_DB_CACHE_DIR=str(folder / "db"), GRYPE_DB_MAX_ALLOWED_BUILT_AGE="24h",
               GRYPE_DB_VALIDATE_AGE="true", GRYPE_DB_VALIDATE_BY_HASH_ON_START="true",
               GRYPE_DB_AUTO_UPDATE="false", GRYPE_CHECK_FOR_APP_UPDATE="false",
               SYFT_CHECK_FOR_APP_UPDATE="false")
    return env


def fallback_scan(smoke, source, out, root, run):
    # Owner approved this as test evidence only. No protected publish/merge
    # workflow may substitute this report for its existing Trivy contract.
    if os.environ.get("GITHUB_EVENT_NAME") != "pull_request" or os.environ.get("SHAHAB_GRYPE_FALLBACK") != "true":
        raise ValueError("Grype fallback is restricted to approved PR testing")
    with tempfile.TemporaryDirectory(prefix="shahab-grype-") as temp:
        folder = Path(temp)
        pinned_tools(folder)
        conf = folder / "config.json"
        conf.write_text(json.dumps({"include-matcher-suppressions": True}))
        syft_conf = folder / "syft.json"
        syft_conf.write_text("{}")
        env = scanner_env(folder)

        def tool(*args):
            return subprocess.run(args, cwd=root, env=env, check=True, text=True, stdout=subprocess.PIPE).stdout

        grype = (str(folder / "grype"), "-c", str(conf))
        syft = (str(folder / "syft"), "-c", str(syft_conf))
        tool(*grype, "db", "update")
        status = json.loads(tool(*grype, "db", "status", "-o", "json"))
        providers = json.loads(tool(*grype, "db", "providers", "-o", "json"))
        validate_db(status, providers, datetime.now(UTC))
        # Check the actual local DB file, not only its reported timestamp.
        db_path = Path(status["path"]).resolve()
        if not db_path.is_relative_to((folder / "db").resolve()):
            raise ValueError("Unexpected Grype database path")
        db_sha = sha(db_path)
        (out / "grype-db.json").write_text(json.dumps({"status": status, "providers": providers, "sha256": db_sha}, indent=2))
        evidence = {"sourceSha": source, "scannerKind": "grype", "testOnly": True,
                    "scanner": {"version": TOOLS["grype"][0], "database": status, "databaseSha256": db_sha},
                    "policy": "All HIGH/CRITICAL (including unfixed and related); no suppressed matches; 24h DB and inputs; PR only",
                    "images": [], "published": False, "deployed": False}
        for name, image_id in zip(("api", "web"), smoke["imageIds"], strict=True):
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
                raise ValueError("Invalid daemon image ID")
            info = json.loads(run("docker", "image", "inspect", image_id))[0]
            meta = json.loads((out / f"{name}-build.json").read_text())
            if info["Id"] != image_id or info["Config"]["Labels"]["org.opencontainers.image.revision"] != source or meta["containerimage.config.digest"] != image_id or not meta.get("buildx.build.provenance"):
                raise ValueError("Image provenance mismatch")
            docker = ("docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
                      "--cap-drop", "ALL", "--security-opt", "no-new-privileges")
            apk = apk_inventory(run(*docker, "--entrypoint", "/bin/cat", image_id, "/lib/apk/db/installed"))
            osrelease = run(*docker, "--entrypoint", "/bin/cat", image_id, "/etc/os-release")
            version = dict(line.split("=", 1) for line in osrelease.splitlines() if "=" in line).get("VERSION_ID", "").strip('"')
            python = set()
            if name == "api":
                for exe in ("/usr/local/bin/python", "/opt/venv/bin/python"):
                    packages = json.loads(run(*docker, "--entrypoint", exe, image_id, "-I", "-c",
                        "import importlib.metadata as m,json;print(json.dumps([(x.metadata['Name'],x.version) for x in m.distributions()]))"))
                    python.update((pkg_name(n), v) for n, v in packages)
            sbom_path, cdx_path = out / f"{name}-syft.json", out / f"{name}-sbom.cdx.json"
            tool(*syft, "scan", "docker:" + image_id, "-o", f"syft-json={sbom_path}", "-o", f"cyclonedx-json={cdx_path}")
            sbom = json.loads(sbom_path.read_text())
            ids = validate_inventory(sbom, image_id, name, apk, python, version, datetime.now(UTC))
            cdx = json.loads(cdx_path.read_text())
            if cdx.get("bomFormat") != "CycloneDX" or not cdx.get("components"):
                raise ValueError("Missing CycloneDX SBOM")
            report_path = out / f"{name}-grype-scan.json"
            report_path.write_text(tool(*grype, "sbom:" + str(sbom_path), "-o", "json"))
            counts = assess_grype(json.loads(report_path.read_text()), image_id, sbom, ids, status, providers, datetime.now(UTC))
            evidence["images"].append({"name": name, "imageId": image_id, "buildDigest": meta["containerimage.digest"],
                "counts": counts, "reportSha256": sha(report_path), "sbomSha256": sha(sbom_path), "cycloneDxSha256": sha(cdx_path),
                "apkCount": len(apk), "pythonCount": len(python)})
        if json.loads(tool(*grype, "db", "status", "-o", "json")) != status or sha(db_path) != db_sha:
            raise ValueError("Grype DB identity changed during scan")
        validate_db(status, providers, datetime.now(UTC))
        evidence["scannedAt"] = datetime.now(UTC).isoformat()
        blocked = any(i["counts"]["HIGH"] or i["counts"]["CRITICAL"] for i in evidence["images"])
        evidence["status"] = "blocked" if blocked else "passed"
        (out / "security-summary.json").write_text(json.dumps(evidence, indent=2) + "\n")
        print(json.dumps(evidence))
        if blocked:
            raise SystemExit("Grype fallback blocked: HIGH/CRITICAL findings")
