#!/usr/bin/env bash
# One shared, read-only qualification path for local Linux and CI.
set -euo pipefail
# Explicit paths, never infer paths from a hosted runner or change OS packages.
if [[ $# != 4 && $# != 5 ]]; then echo "Usage: bash scan_navigator_host.sh BACKEND_ROOT CORE_ROOT VENV_PYTHON OUTPUT_DIR [REVIEWED_WORKER_IMAGE_ID]" >&2; exit 2; fi
worker_image=${5:-}
# The current exact reviewed DEV58 image; never execute a tag or other image.
if [[ -n "$worker_image" && "$worker_image" != sha256:c4c794264549d1a6f666b58a86d4e22fc3b41471fd88625dfeeef8f79aecbfed ]]; then
  echo "Worker identity must be separately reviewed before changing the pinned image." >&2; exit 2
fi
root=$(realpath -e -- "$1")
core=$(realpath -e -- "$2")
# Keep the venv launcher path (realpath would discard the venv symlink).
py=$(realpath -m -s -- "$3")
out=$(realpath -m -- "$4")
test -x "$py"
test -f "$root/scripts/ci/navigator_host_qualification.py"
test -f "$core/scripts/unified_local_runtime.py"
umask 077
# Scanner environment overrides may suppress checks; only the pinned settings
# below are allowed. Keep conventional network proxy configuration intact.
for variable in $(compgen -e | grep -E '^(GRYPE_|SYFT_)' || true); do unset "$variable"; done
unset PYTHONOPTIMIZE PYTHONPATH PYTHONHOME || true
mkdir -- "$out"
work=$(mktemp -d "${TMPDIR:-/tmp}/shahab-host-scan.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export SHAHAB_CI_CORE_ROOT="$core"
"$py" -I -B "$root/scripts/ci/navigator_host_qualification.py" capture "$out/navigator-host-identity.json"
mkdir -p "$work/tools" "$work/db" "$work/os/var/lib/dpkg" "$work/os/etc"
cd "$work"
cp /var/lib/dpkg/status "$work/os/var/lib/dpkg/status"
cp -L /etc/os-release "$work/os/etc/os-release"
curl -fsSL https://github.com/anchore/grype/releases/download/v0.124.0/grype_0.124.0_linux_amd64.tar.gz -o grype.tar.gz
curl -fsSL https://github.com/anchore/syft/releases/download/v1.58.0/syft_1.58.0_linux_amd64.tar.gz -o syft.tar.gz
printf '%s\n' 'eac3d7bfde660dcf286c32da3e470e1dd957fe5fe31bf4b32967587b35fb28fe  grype.tar.gz' '8bf6b1b9f1cd0b9eaca595f8f4b45f5d2815850a5b0f78d31fac0023772d24e8  syft.tar.gz' | sha256sum -c -
tar -xzf grype.tar.gz -C tools grype
tar -xzf syft.tar.gz -C tools syft
export GRYPE_DB_CACHE_DIR="$work/db" GRYPE_DB_AUTO_UPDATE=false GRYPE_DB_MAX_ALLOWED_BUILT_AGE=24h GRYPE_DB_VALIDATE_AGE=true GRYPE_DB_VALIDATE_BY_HASH_ON_START=true GRYPE_CHECK_FOR_APP_UPDATE=false SYFT_CHECK_FOR_APP_UPDATE=false
curl -fsSL https://grype.anchore.io/databases/v6/latest.json -o listing.json
"$py" -I -B - <<'PY'
import json,datetime,pathlib,re
x=json.load(open('listing.json')); now=datetime.datetime.now(datetime.timezone.utc)
t=datetime.datetime.fromisoformat(x['built'].replace('Z','+00:00'))
assert x['status']=='active' and x['schemaVersion'].startswith('v6.') and datetime.timedelta(0)<=now-t<=datetime.timedelta(hours=24)
assert re.fullmatch(r'vulnerability-db_[A-Za-z0-9_.:\-]+\.tar\.zst',x['path'])
assert re.fullmatch(r'sha256:[a-f0-9]{64}',x['checksum'])
pathlib.Path('db-path').write_text(x['path'])
pathlib.Path('db-sha').write_text(x['checksum'].split(':')[1]+'  db.tar.zst\n')
PY
curl -fsSL "https://grype.anchore.io/databases/v6/$(cat db-path)" -o db.tar.zst
sha256sum -c db-sha
tools/grype db import db.tar.zst
tools/grype db status -o json > "$out/db-status.json"
tools/grype db providers -o json > "$out/db-providers.json"
cp listing.json "$out/"
"$py" -I -B - "$out" <<'PY'
import sys,pathlib,json,datetime
p=pathlib.Path(sys.argv[1]);now=datetime.datetime.now(datetime.timezone.utc)
assert json.loads((p/'db-status.json').read_text())['valid'] is True
providers={v['name']:v for v in json.loads((p/'db-providers.json').read_text())}
for k in ('ubuntu','debian','github','nvd','eol','govulndb') if json.loads((p/'navigator-host-identity.json').read_text())['identity']['os']['ID']=='debian' else ('ubuntu','github','nvd','eol','govulndb'):
    dt=datetime.datetime.fromisoformat(providers[k]['dateCaptured'].replace('Z','+00:00'))
    assert datetime.timedelta(0)<=now-dt<=datetime.timedelta(hours=24),k
PY
# Record the actually loaded native Host libraries after importing the
# same production modules. This is a diagnostic inside the full gate,
# never a substitute for scanning the full runner package inventory.
"$py" -I -B - "$out" "$root" <<'PY'
import sys,os,pathlib,json,subprocess,hashlib,shutil,ssl,sqlite3
out=pathlib.Path(sys.argv[1]);root=pathlib.Path(sys.argv[2]).resolve()
sys.path[:0]=[str(root),str(pathlib.Path(os.environ['SHAHAB_CI_CORE_ROOT'])/'scripts')]
import unified_local_runtime
from backend.app.main import create_app
from backend.app.application import ordinary_browser_orchestration,ordinary_browser_gateway,ordinary_browser_host_control,ordinary_browser_host_authority
from backend.app.accounts import public_read
from backend.app.api.v1 import adviser
import cryptography,uvicorn,mcp,httpx,fastapi,psycopg,redis
import cryptography.hazmat.bindings._rust
import psycopg_binary.pq
ssl.create_default_context()
paths=set()
for line in pathlib.Path('/proc/self/maps').read_text().splitlines():
    fields=line.split(maxsplit=5)
    if len(fields)==6 and fields[5].startswith('/'):
        q=pathlib.Path(fields[5])
        if q.is_file() and ('.so' in q.name or q==pathlib.Path(sys.executable).resolve()):
            paths.add(q.resolve())
for name in ('docker','dockerd','containerd','runc'):
    binary=shutil.which(name)
    if binary:
        q=pathlib.Path(binary).resolve(); paths.add(q)
        rd=subprocess.run(['ldd',str(q)],capture_output=True,text=True)
        import re
        for lib in re.findall(r'(?:=>\s*)?(/[^\s]+)\s+\(',rd.stdout):
            f=pathlib.Path(lib)
            if f.is_file(): paths.add(f.resolve())
rows=[]
for q in sorted(paths):
    owners=set()
    for candidate in {str(q),str(q).removeprefix('/usr') if str(q).startswith('/usr/lib') else str(q)}:
        a=subprocess.run(['dpkg-query','-S',candidate],capture_output=True,text=True)
        if a.returncode==0:
            owners.update(v.split(': ',1)[0].split(':',1)[0] for v in a.stdout.splitlines() if ': ' in v)
    rows.append({'path':str(q),'sha256':hashlib.sha256(q.read_bytes()).hexdigest(),'deb_packages':sorted(owners)})
(out/'actual-host-native-libraries.json').write_text(json.dumps(rows,indent=2))
print('Actual mapped/native linked files:',len(rows),'owned packages:',len({n for row in rows for n in row['deb_packages']}))
PY
base=$("$py" -I -c 'import sys;print(sys.base_prefix)')
venv=$("$py" -I -c 'import sys;print(sys.prefix)')
"$py" -I -B -c 'import importlib.metadata as m,json;print(json.dumps(sorted((d.metadata["Name"],d.version) for d in m.distributions())))' > "$out/host-python-inventory.json"
dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' | awk '$1=="ii"{print $2}' | sort > "$out/host-dpkg-inventory.txt"
printf '%s\n' '{"include-matcher-suppressions":true}' > grype.json
for src in os python venv; do
  case "$src" in os) path="$work/os";; python) path="$base";; venv) path="$venv";; esac
  tools/syft scan "dir:$path" -o syft-json="$out/$src-sbom.json"
  tools/grype -c grype.json "sbom:$out/$src-sbom.json" -o json > "$out/$src-grype.json"
done
"$py" -I -B - "$out" <<'PY'
import json,pathlib,sys,re,collections
p=pathlib.Path(sys.argv[1])
rt={(re.sub(r'[-_.]+','-',n).lower(),v) for n,v in json.loads((p/'host-python-inventory.json').read_text())}
assert ('shahab-mcp-core','0.2.7.dev58') in rt
venv=json.loads((p/'venv-sbom.json').read_text())
found={(re.sub(r'[-_.]+','-',a['name']).lower(),a['version']) for a in venv['artifacts'] if a['type']=='python'}
assert rt<=found, sorted(rt-found)
osbom=json.loads((p/'os-sbom.json').read_text()); expected=json.loads((p/'navigator-host-identity.json').read_text()); assert osbom['distro']['id']==expected['identity']['os']['ID']
debs={a['name'] for a in osbom['artifacts'] if a['type']=='deb'}
assert set((p/'host-dpkg-inventory.txt').read_text().splitlines())==debs
linked={p for row in json.loads((p/'actual-host-native-libraries.json').read_text()) for p in row['deb_packages']}
bad={}
actual_native_findings=[]
for src in ('os','python','venv'):
    j=json.loads((p/f'{src}-grype.json').read_text())
    matches=set()
    for m in j['matches']+j.get('ignoredMatches',[]):
        for v in [m['vulnerability'],*m.get('relatedVulnerabilities',[])]:
            if v.get('severity','').lower() in ('high','critical'):
                matches.add((v['id'],v['severity'],m['artifact']['name']))
    bad[src]=sorted(matches)
    if src=='os': actual_native_findings=sorted(m for m in matches if m[2] in linked)
    print(src, 'primary severities:',collections.Counter(m['vulnerability']['severity'] for m in j['matches']), 'all high/critical tuples:',len(matches))
(p/'host-security-summary.json').write_text(json.dumps({'rpm_or_deb':len(debs),'python_runtime':len(rt),'findings':bad,'scope':'native Host preflight; no live request'},indent=2))
(p/'linked-os-diagnostic.json').write_text(json.dumps({'linked_packages':sorted(linked),'high_critical_tuples':actual_native_findings,'full_host_gate_unchanged':True},indent=2))
print('Actual linked OS High/Critical tuples:',len(actual_native_findings))
print(*actual_native_findings,sep='\n')
print('Native Host installed packages:',len(debs),'Python:',len(rt))
PY
# Optional exact already-loaded Worker qualification; no pull, export, or source traffic.
if [[ -n "$worker_image" ]]; then
  worker="$out/worker"
  mkdir -- "$worker"
  cp db-status.json db-providers.json listing.json "$worker/"
  docker=(docker --host unix:///var/run/docker.sock)
  actual=$("${docker[@]}" image inspect --format '{{.Id}}' "$worker_image")
  test "$actual" = "$worker_image"
  printf '%s\n' "$actual" > "$worker/image-id.txt"
  run=("${docker[@]}" run --rm --pull never --network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 10001:10001 "$actual")
  "${run[@]}" rpm -qa --qf '%{NAME}\n' | sort > "$worker/runtime-rpm-inventory.txt"
  "${run[@]}" python -I -B -c 'import importlib.metadata as m,json;print(json.dumps(sorted((d.metadata["Name"],d.version) for d in m.distributions())))' > "$worker/runtime-python-inventory.json"
  "${run[@]}" sh -c 'sha256sum -c /opt/shahab/browser-binary.sha256 >&2 && cat /opt/shahab/browser-binary.sha256' > "$worker/browser-binary.sha256"
  export DOCKER_HOST=unix:///var/run/docker.sock
  unset DOCKER_CONTEXT || true
  tools/syft scan "docker:$actual" -o syft-json="$worker/sbom.json"
  tools/grype -c grype.json "sbom:$worker/sbom.json" -o json > "$worker/report.json"
  "$py" -I -B - "$root" "$worker" "$actual" <<'PYWORKER'
import sys,pathlib
sys.path.insert(0,str(pathlib.Path(sys.argv[1])/'scripts/ci'))
import navigator_host_qualification as q
p=pathlib.Path(sys.argv[2])
result=q.verify_worker_evidence(p,sys.argv[3],actual_binary=(p/'browser-binary.sha256').read_text().split()[0])
q.write_json(p/'qualification.json',result)
print('Exact Worker scanned; no live authority.')
PYWORKER
fi
"$py" -I -B "$root/scripts/ci/navigator_host_qualification.py" capture "$out/navigator-host-after-scan.json"
"$py" -I -B "$root/scripts/ci/navigator_host_qualification.py" verify "$out/navigator-host-identity.json" "$out/navigator-host-after-scan.json"
"$py" -I -B "$root/scripts/ci/navigator_host_qualification.py" report "$out"
