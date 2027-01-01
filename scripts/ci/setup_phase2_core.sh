#!/usr/bin/env bash
# CI-only installation of the one canonical unified DEV58 wheel. Nothing is rebuilt.
set -euo pipefail
repo="$RUNNER_TEMP/shahab-core-ci"
venv="$RUNNER_TEMP/shahab-backend-ci-venv"
ref=1e39b64a4bdabdcb9330b05d6cbc7c9193dc9c53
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
  -r "$core/requirements-0.2.7.dev58.lock" \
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
manifest = root / "mcp core/reports/POST-READ-UNIFIED/wheel-0.2.7.dev58-manifest.json"
raw = manifest.read_bytes()
assert hashlib.sha256(raw).hexdigest() == "ee1aef1206275f70a69475f1714d0218446a106d2b3aa3be14501f5b48e4799b"
data = json.loads(raw)
assert len(data["build"]["inputs"]) == 72
for item in [*data["build"]["inputs"], data["lock"], data["legacy_lock"], data["format_lock"], data["optional_lock"], data["wheel"]]:
    blob = (root / item["path"]).read_bytes()
    assert len(blob) == item["size_bytes"] and hashlib.sha256(blob).hexdigest() == item["sha256"], item["path"]
PY
"$py" -m pip install --no-deps dist/shahab_mcp_core-0.2.7.dev58-py3-none-any.whl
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
