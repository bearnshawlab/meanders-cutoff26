#!/usr/bin/env bash
# Step 1. Create the work directory and record the pinned inputs.
#
#   scripts/verify/setup.sh NEW_WORK_DIR RELEASE_DIR     cutoff 26
#   scripts/verify/setup.sh NEW_WORK_DIR --pilot14       cutoff-14 pilot
#
# RELEASE_DIR is where the five release downloads were checked and extracted as the
# verification guide describes, so that it contains bundle/ and verification/.
# Set PYTHON to the interpreter to use; cutoff 26 requires CPython 3.14.5, as the guide
# does.  Every later step takes the work directory as its first argument.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
WORK="${1:?usage: setup.sh NEW_WORK_DIR (RELEASE_DIR | --pilot14)}"
TARGET="${2:?usage: setup.sh NEW_WORK_DIR (RELEASE_DIR | --pilot14)}"
PYTHON="$(command -v "${PYTHON:-python3}")" || die "PYTHON not found"
if [[ "$TARGET" == --pilot14 ]]; then
  CUTOFF=14
  mkdir "$WORK" || die "the work directory must be new"
  WORK="$(cd "$WORK" && pwd -P)"
  mkdir "$WORK/logs"
  REFERENCE="$ROOT/data/growth_bound_cutoff14.json"
  read -r REFERENCE_SHA256 RAW_SHA256 < <("$PYTHON" -c 'import json,sys; f=json.load(open(sys.argv[1]))["files"]; print(f["data/growth_bound_cutoff14.json"]["sha256"], f["src/meanders/data/cluster_family14.json"]["sha256"])' "$ROOT/FROZEN-SUBSET.json")
  FAMILY_SHA256="$(json "$REFERENCE" family_sha256)"
  cat > "$WORK/config.env" <<EOF
CUTOFF=14
PYTHON=$PYTHON
REFERENCE=$REFERENCE
REFERENCE_SHA256=$REFERENCE_SHA256
RAW_SHA256=$RAW_SHA256
FAMILY_SHA256=$FAMILY_SHA256
FAMILY=$ROOT/src/meanders/data/cluster_family14.json
PREFIX_CERTIFICATE=data/growth_bound_cutoff12.json
SHARD_SIZE=1000
SLOTS=1
EOF
else
  RELEASE_DIR="$(cd "$TARGET" && pwd -P)"
  [[ -f "$RELEASE_DIR/bundle/manifest.json" && -f "$RELEASE_DIR/verification/source-files.json" ]] \
    || die "$RELEASE_DIR must contain the extracted bundle/ and verification/"
  "$PYTHON" -c 'import sys; assert sys.version_info[:3] == (3, 14, 5), sys.version' \
    || die "cutoff 26 requires CPython 3.14.5, as the verification guide does"
  PINS_26
  printf '%s  %s\n' "$SOURCE_JSON_SHA256" "$RELEASE_DIR/verification/source-files.json" | sha256sum --quiet -c -
  printf '%s  %s\n' "$BUNDLE_SHA256" "$RELEASE_DIR/bundle/manifest.json" | sha256sum --quiet -c -
  mkdir "$WORK" || die "the work directory must be new"
WORK="$(cd "$WORK" && pwd -P)"
mkdir "$WORK/logs"
  cat > "$WORK/config.env" <<EOF
CUTOFF=26
PYTHON=$PYTHON
RELEASE_DIR=$RELEASE_DIR
KIT_MANIFEST=$RELEASE_DIR/verification/source-files.json
REFERENCE=$RELEASE_DIR/verification/growth_bound_cutoff26.json
REFERENCE_SHA256=$REFERENCE_SHA256
PLANNING_CONFIG=$RELEASE_DIR/verification/planning-config.json
PLANNING_CONFIG_SHA256=$PLANNING_CONFIG_SHA256
BUNDLE_MANIFEST=$RELEASE_DIR/bundle/manifest.json
BUNDLE_SHA256=$BUNDLE_SHA256
RAW_SHA256=$RAW_SHA256
FAMILY_SHA256=$FAMILY_SHA256
FAMILY=$ROOT/src/meanders/data/cluster_family26.json
PREFIX_CERTIFICATE=data/growth_bound_cutoff24.json
SHARD_SIZE=100000
SLOTS=8
EOF
fi
load "$WORK"
check_pins
echo "Work directory ready for cutoff $CUTOFF: $WORK"
