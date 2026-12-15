#!/usr/bin/env bash
# Step 7. Require completion binding and full equality with the pinned reference.
# Cutoff 26: use an allocation large enough to load the checkpoint bytes.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load "${1:?usage: final-check.sh WORK_DIR}"
: "${RUN_SHA256:?run init.sh first}"
[[ "$CUTOFF" == 26 ]] && export ABORT_MIB=294912 MAX_SECONDS=126000 || export ABORT_MIB=4096 MAX_SECONDS=3600
check_pins
"$PYTHON" - <<'PY'
import json, os
from pathlib import Path
from meanders.growth_preflight import resource_guard
from meanders.staged_growth import load_run
from meanders.candidate_validation import completed_candidate
root = Path(os.environ['WORK'])
with resource_guard(abort_bytes=int(os.environ['ABORT_MIB']) * 2**20, max_seconds=float(os.environ['MAX_SECONDS'])):
    profile = json.loads((root/'logs/majorant_derivative.json').read_text())
    assert profile['status'] == 'completed_within_resource_gates' and profile['exit_code'] == 0
    assert profile['reference_record_matches'] and profile['matching_word_pairs_checked'] == 19414
    run = load_run(root/'numerical', os.environ['RUN_SHA256'])
    candidate = completed_candidate(root/'numerical', os.environ['RUN_SHA256'], run)
    reference = json.loads(Path(os.environ['REFERENCE']).read_text())
    assert candidate == reference
print(f"Fresh audit and numerical recomputation match the pinned cutoff-{os.environ['CUTOFF']} reference "
      f"(mu <= {reference['claimed_mu_upper']}).")
PY
check_pins
