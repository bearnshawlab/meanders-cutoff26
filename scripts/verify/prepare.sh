#!/usr/bin/env bash
# Step 2. Restore the family (cutoff 26 only), fingerprint it, and prepare the audit shards.
# Cutoff 26: allocate at least 4 GiB; each command stops at 2-3 GiB or two hours.
# Restoring writes about 7.23 GiB to src/meanders/data/cluster_family26.json.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load "${1:?usage: prepare.sh WORK_DIR}"
check_pins
fresh fingerprint.json prepare.json
[[ "$CUTOFF" != 26 ]] || fresh restore.json
if [[ "$CUTOFF" == 26 ]]; then
  "$PYTHON" tools/family_bundle.py --abort-mib 2048 --max-seconds 7200 restore \
    --manifest "$BUNDLE_MANIFEST" --manifest-sha256 "$BUNDLE_SHA256" \
    --output "$FAMILY" --max-raw-gib 16 > "$WORK/logs/restore.json"
fi
"$PYTHON" tools/audit_word_shards.py --abort-mib 2048 --max-seconds 7200 fingerprint \
  --source "$FAMILY" --cutoff "$CUTOFF" > "$WORK/logs/fingerprint.json"
"$PYTHON" - <<'PY'
import json, os
from pathlib import Path
r = json.loads((Path(os.environ['WORK'])/'logs/fingerprint.json').read_text())
c = json.loads(Path(os.environ['REFERENCE']).read_text())
assert r['status'] == 'completed_within_resource_gates' and r['exit_code'] == 0
f = r['fingerprint']
assert f['family_file_sha256'] == os.environ['RAW_SHA256']
assert f['family_sha256'] == os.environ['FAMILY_SHA256'] == c['family_sha256']
assert f['counts'] == {'representatives': c['representatives'], 'primitives': c['primitive_jumps']}
assert c['cutoff'] == int(os.environ['CUTOFF']) and c['model'] == 'scc-residual-grouped-finite-shift-grammar'
PY
"$PYTHON" tools/audit_word_shards.py --abort-mib 3072 --max-seconds 7200 prepare \
  --source "$FAMILY" --cutoff "$CUTOFF" --directory "$WORK/shards" --shard-size "$SHARD_SIZE" \
  --raw-sha256 "$RAW_SHA256" --family-sha256 "$FAMILY_SHA256" \
  --prefix-certificate "$PREFIX_CERTIFICATE" > "$WORK/logs/prepare.json"
retain AUDIT_SHA256 "$(json "$WORK/logs/prepare.json" manifest_sha256)"
check_pins
echo "Prepared $("$PYTHON" -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["shards"]))' "$WORK/shards/manifest.json") shards; run audit-slot.sh for slots 0 to $((SLOTS - 1))."
