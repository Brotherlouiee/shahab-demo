#!/usr/bin/env bash
# CI-only installation of the one canonical unified DEV36 wheel. Nothing is rebuilt.
set -euo pipefail
repo="$RUNNER_TEMP/shahab-core-ci"
venv="$RUNNER_TEMP/shahab-backend-ci-venv"
ref=9d4ab974c454730455b5f15186c2669411da7f00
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
  -r "$core/requirements-browser-render.lock" \
  -r "$core/requirements-0.2.7.dev36.lock" \
  -r "$core/scripts/requirements-post-optional-v2.lock" \
  -r "$core/scripts/requirements-post-legacy.lock" \
  -r "$core/scripts/requirements-post-formats.lock" \
  setuptools==84.2.1 mypy==1.20.2 ruff==0.17.8
cd "$core"
# Validate the canonical manifest, build inputs and exact Wheel bytes.
# Install the identical candidate, never build a second active package.
"$py" -I -B - <<'PY'
import hashlib, json, pathlib
root = pathlib.Path.cwd().parent
manifest = root / "mcp core/reports/POST-READ-UNIFIED/wheel-0.2.7.dev36-manifest.json"
raw = manifest.read_bytes()
assert hashlib.sha256(raw).hexdigest() == "1f16c9c0275adc742c777b9524c4469184dc7dda4f31e272d281a39e2af73f03"
data = json.loads(raw)
assert len(data["build"]["inputs"]) == 55
for item in [*data["build"]["inputs"], data["lock"], data["legacy_lock"], data["format_lock"], data["optional_lock"], data["wheel"]]:
    blob = (root / item["path"]).read_bytes()
    assert len(blob) == item["size_bytes"] and hashlib.sha256(blob).hexdigest() == item["sha256"], item["path"]
PY
"$py" -m pip install --no-deps dist/shahab_mcp_core-0.2.7.dev36-py3-none-any.whl
"$py" -m pip check
"$py" -I -B -c 'import sys; sys.path[:0] = ["scripts", "tests_candidate"]; from test_p17_candidate_runtime import artifact; from run_post_candidate import verify; verify(**artifact())'
# No PYTHONPATH override and no source-checkout package shadowing.
{
  echo "SHAHAB_CI_CORE_ROOT=$core"
  echo "SHAHAB_CI_PYTHON=$py"
} >> "$GITHUB_ENV"
