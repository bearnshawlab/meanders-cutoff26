#!/usr/bin/env bash
# Cutoff-14 pilot: every step of scripts/verify/, run at cutoff 14 in one process.
#
# Audits the packaged cutoff-14 family against the cutoff-12 prefix certificate,
# recomputes the four numerical stages, and requires the result to equal the archived
# cutoff-14 certificate.  It takes about a minute and well under 1 GiB.  It exercises
# the same scripts as the cutoff-26 route; it is not a verification of the cutoff-26 bound.
#
# Usage: scripts/pilot14.sh NEW_WORK_DIRECTORY        (set PYTHON to choose an interpreter)
set -euo pipefail
WORK="${1:?usage: scripts/pilot14.sh NEW_WORK_DIRECTORY}"
V="$(cd "$(dirname "${BASH_SOURCE[0]}")/verify" && pwd -P)"
"$V/setup.sh" "$WORK" --pilot14
"$V/prepare.sh" "$WORK"
"$V/audit-slot.sh" "$WORK" 0
"$V/reduce.sh" "$WORK"
"$V/init.sh" "$WORK"
for STAGE in setup cluster majorant majorant_derivative; do
  "$V/stage.sh" "$WORK" "$STAGE"
done
"$V/final-check.sh" "$WORK"
