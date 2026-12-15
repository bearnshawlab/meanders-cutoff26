#!/usr/bin/env bash
# Step 5. Initialize the numerical run, deriving every parameter from the pinned reference.
# Cutoff 26: allocate up to 320 GiB, one CPU and 36 hours; it stops at 288 GiB or 35 hours.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load "${1:?usage: init.sh WORK_DIR}"
: "${AUDIT_SHA256:?run prepare.sh first}"
[[ "$CUTOFF" == 26 ]] && LIMITS=(--abort-mib 294912 --max-seconds 126000) || LIMITS=(--abort-mib 4096 --max-seconds 3600)
check_pins
fresh init.json init.log
read -r C RADIUS BITS JUMPS ROUNDS ITERATIONS < <(json "$REFERENCE" cutoff radius bits max_jumps substitution_rounds iterations)
"$PYTHON" tools/staged_growth.py "${LIMITS[@]}" --profile "$WORK/logs/init.json" init \
  --directory "$WORK/numerical" --audit-manifest "$WORK/shards/manifest.json" \
  --audit-sha256 "$AUDIT_SHA256" --cutoff "$C" --radius "$RADIUS" --bits "$BITS" \
  --max-jumps "$JUMPS" --rounds "$ROUNDS" --iterations "$ITERATIONS" > "$WORK/logs/init.log"
retain RUN_SHA256 "$(json "$WORK/logs/init.json" run_sha256)"
check_pins
echo "Numerical run initialized."
