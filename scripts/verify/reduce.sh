#!/usr/bin/env bash
# Step 4. After every slot succeeds, run the global reducer.
# Cutoff 26: allocate 4 GiB and nine hours; it stops at 3 GiB or eight hours.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load "${1:?usage: reduce.sh WORK_DIR}"
: "${AUDIT_SHA256:?run prepare.sh first}"
check_pins
fresh reduce.json
"$PYTHON" tools/audit_word_shards.py --abort-mib 3072 --max-seconds 28800 reduce \
  --manifest "$WORK/shards/manifest.json" --manifest-sha256 "$AUDIT_SHA256" \
  --output "$WORK/audit.json" > "$WORK/logs/reduce.json"
check_pins
echo "Audit reduced: $(json "$WORK/logs/reduce.json" status)"
