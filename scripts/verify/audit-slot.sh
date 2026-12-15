#!/usr/bin/env bash
# Step 3. Audit every shard assigned to one slot.
# Cutoff 26 uses eight slots, 0 to 7, each a single CPU with 4 GiB and up to 64 hours;
# each shard command stops at 3 GiB or four hours.  Do not reuse production receipts.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load "${1:?usage: audit-slot.sh WORK_DIR SLOT}"
SLOT="${2:?usage: audit-slot.sh WORK_DIR SLOT}"
[[ "$SLOT" =~ ^[0-9]+$ && "$SLOT" -lt "$SLOTS" ]] || die "SLOT must be 0 to $((SLOTS - 1))"
: "${AUDIT_SHA256:?run prepare.sh first}"
check_pins
mapfile -t INDICES < <("$PYTHON" -c 'import json,sys; m=json.load(open(sys.argv[1])); print(*[s["index"] for s in m["shards"]][int(sys.argv[2])::int(sys.argv[3])], sep="\n")' "$WORK/shards/manifest.json" "$SLOT" "$SLOTS")
for INDEX in "${INDICES[@]}"; do fresh "shard-$INDEX.json"; done
for INDEX in "${INDICES[@]}"; do
  "$PYTHON" tools/audit_word_shards.py --abort-mib 3072 --max-seconds 14400 work \
    --manifest "$WORK/shards/manifest.json" --manifest-sha256 "$AUDIT_SHA256" \
    --index "$INDEX" > "$WORK/logs/shard-$INDEX.json"
done
check_pins
echo "Slot $SLOT audited ${#INDICES[@]} shards."
