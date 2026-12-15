#!/usr/bin/env bash
# Step 6. Run one numerical stage: setup, then cluster, majorant and majorant_derivative,
# in order, each in its own allocation.
# Cutoff 26: up to 320 GiB and one CPU; setup stops at 35 hours and each solve at 59
# hours within a 60-hour allocation, all at 288 GiB.  Before each solve the planning
# gate scales the measured setup profile by the reference profiles with a 25% margin;
# do not override a failed gate.  A completed stage's log is never overwritten.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load "${1:?usage: stage.sh WORK_DIR STAGE}"
STAGE="${2:?usage: stage.sh WORK_DIR (setup|cluster|majorant|majorant_derivative)}"
: "${RUN_SHA256:?run init.sh first}"
EXTRA=()
case "$STAGE" in
  setup) SECONDS_LIMIT=126000 ;;
  cluster|majorant) SECONDS_LIMIT=212400 ;;
  majorant_derivative) SECONDS_LIMIT=212400; EXTRA=(--reference-certificate "$REFERENCE") ;;
  *) die "unknown stage $STAGE" ;;
esac
[[ "$CUTOFF" == 26 ]] && LIMITS=(--abort-mib 294912 --max-seconds "$SECONDS_LIMIT") || LIMITS=(--abort-mib 4096 --max-seconds 3600)
check_pins
fresh "$STAGE.json" "$STAGE.log"
if [[ "$STAGE" != setup && "$CUTOFF" == 26 ]]; then
  STAGE="$STAGE" PLANNING_CONFIG="$PLANNING_CONFIG" "$PYTHON" - <<'PY'
import json, os
from pathlib import Path
read = lambda p: json.loads(Path(p).read_text())
setup = read(Path(os.environ['WORK'])/'logs/setup.json')
assert setup['status'] == 'completed_within_resource_gates' and setup['exit_code'] == 0
planning = read(os.environ['PLANNING_CONFIG'])['planning']
old_setup = planning['setup']
old_stage = planning[os.environ['STAGE']]
ratio = setup['result']['coordinates'] / old_setup['result']['coordinates']
seconds = 1.25 * (setup['elapsed_seconds'] + max(0, old_stage['elapsed_seconds'] - old_setup['elapsed_seconds']) * ratio)
memory = 1.25 * setup['peak_resident_bytes'] * max(1, old_stage['peak_resident_bytes'] / old_setup['peak_resident_bytes'])
assert seconds < 59 * 3600 and memory < 294912 * 2**20, 'resource planning gate failed'
print('Planning hours:', seconds / 3600, 'GiB:', memory / 2**30)
PY
fi
"$PYTHON" tools/staged_growth.py "${LIMITS[@]}" --profile "$WORK/logs/$STAGE.json" stage \
  --directory "$WORK/numerical" --run-sha256 "$RUN_SHA256" --stage "$STAGE" "${EXTRA[@]}" \
  > "$WORK/logs/$STAGE.log"
check_pins
echo "Stage $STAGE: $(json "$WORK/logs/$STAGE.json" status)"
