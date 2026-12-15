#!/usr/bin/env bash
# Cutoff-14 pilot: the verification route of the cutoff-26 release, run at cutoff 14.
#
# Fingerprints and audits the packaged cutoff-14 family against the cutoff-12 prefix
# certificate, recomputes the four numerical stages, and requires the result to equal
# the archived cutoff-14 certificate.  It takes about a minute and well under 1 GiB.
# It exercises the code path only; it is not a verification of the cutoff-26 bound.
#
# Usage: scripts/pilot14.sh NEW_WORK_DIRECTORY        (set PYTHON to choose an interpreter)
set -euo pipefail
WORK="${1:?usage: scripts/pilot14.sh NEW_WORK_DIRECTORY}"
PYTHON="${PYTHON:-python3}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
mkdir "$WORK"          # must be new: never reuse earlier outputs
WORK="$(cd "$WORK" && pwd -P)"
mkdir "$WORK/logs"
cd "$ROOT"
export PYTHONPATH="$ROOT/src" PYTHONDONTWRITEBYTECODE=1 PYTHONOPTIMIZE=0
"$PYTHON" scripts/check_frozen_subset.py
json() { "$PYTHON" -c 'import json,sys; v=json.load(open(sys.argv[1])); print(*(v[k] for k in sys.argv[2:]))' "$@"; }

REFERENCE="$ROOT/data/growth_bound_cutoff14.json"
FAMILY=src/meanders/data/cluster_family14.json
RAW_SHA256="$(sha256sum "$FAMILY" | cut -d ' ' -f 1)"
FAMILY_SHA256="$(json "$REFERENCE" family_sha256)"

echo "Audit the cutoff-14 family"
"$PYTHON" tools/audit_word_shards.py --abort-mib 2048 --max-seconds 3600 prepare \
  --source "$FAMILY" --cutoff 14 --directory "$WORK/shards" --shard-size 1000 \
  --raw-sha256 "$RAW_SHA256" --family-sha256 "$FAMILY_SHA256" \
  --prefix-certificate data/growth_bound_cutoff12.json > "$WORK/logs/prepare.json"
AUDIT_SHA256="$(json "$WORK/logs/prepare.json" manifest_sha256)"
for INDEX in $("$PYTHON" -c 'import json,sys; print(*[s["index"] for s in json.load(open(sys.argv[1]))["shards"]])' "$WORK/shards/manifest.json"); do
  "$PYTHON" tools/audit_word_shards.py --abort-mib 2048 --max-seconds 3600 work \
    --manifest "$WORK/shards/manifest.json" --manifest-sha256 "$AUDIT_SHA256" \
    --index "$INDEX" > "$WORK/logs/shard-$INDEX.json"
done
"$PYTHON" tools/audit_word_shards.py --abort-mib 2048 --max-seconds 3600 reduce \
  --manifest "$WORK/shards/manifest.json" --manifest-sha256 "$AUDIT_SHA256" \
  --output "$WORK/audit.json" > "$WORK/logs/reduce.json"

echo "Recompute the numerical stages"
read -r CUTOFF RADIUS BITS JUMPS ROUNDS ITERATIONS < <(json "$REFERENCE" cutoff radius bits max_jumps substitution_rounds iterations)
"$PYTHON" tools/staged_growth.py --abort-mib 4096 --max-seconds 3600 --profile "$WORK/logs/init.json" \
  init --directory "$WORK/numerical" --audit-manifest "$WORK/shards/manifest.json" \
  --audit-sha256 "$AUDIT_SHA256" --cutoff "$CUTOFF" --radius "$RADIUS" --bits "$BITS" \
  --max-jumps "$JUMPS" --rounds "$ROUNDS" --iterations "$ITERATIONS" > "$WORK/logs/init.log"
RUN_SHA256="$(json "$WORK/logs/init.json" run_sha256)"
for STAGE in setup cluster majorant majorant_derivative; do
  EXTRA=()
  [[ "$STAGE" == majorant_derivative ]] && EXTRA=(--reference-certificate "$REFERENCE")
  "$PYTHON" tools/staged_growth.py --abort-mib 4096 --max-seconds 3600 --profile "$WORK/logs/$STAGE.json" \
    stage --directory "$WORK/numerical" --run-sha256 "$RUN_SHA256" --stage "$STAGE" "${EXTRA[@]}" \
    > "$WORK/logs/$STAGE.log"
  echo "  $STAGE: $(json "$WORK/logs/$STAGE.json" status)"
done

echo "Compare with the archived cutoff-14 certificate"
WORK="$WORK" RUN_SHA256="$RUN_SHA256" REFERENCE="$REFERENCE" "$PYTHON" - <<'PY'
import json, os
from pathlib import Path
from meanders.growth_preflight import resource_guard
from meanders.staged_growth import load_run
from meanders.candidate_validation import completed_candidate
root = Path(os.environ['WORK'])
with resource_guard(abort_bytes=4096 * 2**20, max_seconds=3600):
    profile = json.loads((root/'logs/majorant_derivative.json').read_text())
    assert profile['status'] == 'completed_within_resource_gates' and profile['exit_code'] == 0
    assert profile['reference_record_matches'] is True
    run = load_run(root/'numerical', os.environ['RUN_SHA256'])
    candidate = completed_candidate(root/'numerical', os.environ['RUN_SHA256'], run)
    assert candidate == json.loads(Path(os.environ['REFERENCE']).read_text())
    print('Pilot passed: fresh audit and recomputation equal the archived cutoff-14 certificate',
          '(mu <=', candidate['claimed_mu_upper'] + ').')
PY
