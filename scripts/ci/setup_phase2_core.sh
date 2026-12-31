#!/usr/bin/env bash
# CI-only installation of the one canonical unified DEV52 wheel. Nothing is rebuilt.
set -euo pipefail
repo="$RUNNER_TEMP/shahab-core-ci"
venv="$RUNNER_TEMP/shahab-backend-ci-venv"
ref=7ef43fc275c81f0472470e1020349ed740f5107a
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
  -r "$core/requirements-0.2.7.dev52.lock" \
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
manifest = root / "mcp core/reports/POST-READ-UNIFIED/wheel-0.2.7.dev52-manifest.json"
raw = manifest.read_bytes()
assert hashlib.sha256(raw).hexdigest() == "37ce5d0e5ce8d624bac6346e337ca533ad2986ad13df402e971ef300d7541bf7"
data = json.loads(raw)
assert len(data["build"]["inputs"]) == 71
for item in [*data["build"]["inputs"], data["lock"], data["legacy_lock"], data["format_lock"], data["optional_lock"], data["wheel"]]:
    blob = (root / item["path"]).read_bytes()
    assert len(blob) == item["size_bytes"] and hashlib.sha256(blob).hexdigest() == item["sha256"], item["path"]
PY
"$py" -m pip install --no-deps dist/shahab_mcp_core-0.2.7.dev52-py3-none-any.whl
"$py" -m pip install --require-hashes --only-binary=:all: -r requirements-ocr-onnx.lock
"$py" -m pip check
"$py" -I -B scripts/prepare_persian_ocr_models.py "$RUNNER_TEMP/shahab-ocr-models"
"$py" -I -B -c 'import sys; sys.path[:0] = ["scripts", "tests_candidate"]; from test_p17_candidate_runtime import artifact; from run_post_candidate import verify; verify(**artifact())'
# No PYTHONPATH override and no source-checkout package shadowing.
{
  echo "SHAHAB_OCR_MODEL_DIR=$RUNNER_TEMP/shahab-ocr-models"
  echo "SHAHAB_CI_CORE_ROOT=$core"
  echo "SHAHAB_CI_PYTHON=$py"
} >> "$GITHUB_ENV"
