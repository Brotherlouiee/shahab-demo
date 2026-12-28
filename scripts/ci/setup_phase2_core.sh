#!/usr/bin/env bash
# CI-only reconstruction of the existing unified DEV19 source. Nothing is published.
set -euo pipefail
repo="$RUNNER_TEMP/shahab-core-ci"
venv="$RUNNER_TEMP/shahab-backend-ci-venv"
ref=e319c3308bb94c837ab61d05d53f08b1163a696e
git init "$repo"
git -C "$repo" remote add origin https://github.com/Brotherlouiee/shahab-mcp.git
git -C "$repo" fetch --depth=1 origin "$ref"
git -C "$repo" checkout --detach FETCH_HEAD
test "$(git -C "$repo" rev-parse HEAD)" = "$ref"
core="$repo/mcp core"
python -m venv "$venv"
py="$venv/bin/python"
"$py" -m pip install --upgrade pip
"$py" -m pip install -e "$GITHUB_WORKSPACE[test,quality]" \
  -r "$core/requirements-0.2.7.dev19.lock" \
  -r "$core/scripts/requirements-post-optional-v2.lock" \
  -r "$core/scripts/requirements-post-legacy.lock" \
  -r "$core/scripts/requirements-post-formats.lock" \
  setuptools==84.2.1 mypy==1.20.2 ruff==0.17.8
cd "$core"
# Validate the actual accepted manifest and every build input before rebuilding.
# Linux metadata can differ from the accepted Windows wheel; the historical
# manifest stays intact in Git and is kept separately within this ephemeral job.
"$py" -I -B - "$RUNNER_TEMP" <<'PY'
import hashlib, json, pathlib, sys
root = pathlib.Path.cwd().parent
manifest = root / "mcp core/reports/POST-READ-UNIFIED/wheel-0.2.7.dev19-manifest.json"
raw = manifest.read_bytes()
assert hashlib.sha256(raw).hexdigest() == "372277dceaedaddd3b1a02ef27b72199c7542c1909225e9511056d6922c26aee"
data = json.loads(raw)
assert len(data["build"]["inputs"]) == 50
for item in [*data["build"]["inputs"], data["lock"], data["legacy_lock"], data["format_lock"], data["optional_lock"]]:
    blob = (root / item["path"]).read_bytes()
    assert len(blob) == item["size_bytes"] and hashlib.sha256(blob).hexdigest() == item["sha256"], item["path"]
manifest.rename(pathlib.Path(sys.argv[1]) / "dev19-accepted-manifest.json")
PY
mkdir -p dist
"$py" -I -B scripts/build_core_wheel.py --candidate
"$py" -m pip install --no-deps dist/shahab_mcp_core-0.2.7.dev19-py3-none-any.whl
"$py" -m pip check
"$py" -I -B -c 'import sys; sys.path[:0] = ["scripts", "tests_candidate"]; from test_p17_candidate_runtime import artifact; from run_post_candidate import verify; verify(**artifact())'
# No PYTHONPATH override and no source-checkout package shadowing.
{
  echo "SHAHAB_CI_CORE_ROOT=$core"
  echo "SHAHAB_CI_PYTHON=$py"
} >> "$GITHUB_ENV"
