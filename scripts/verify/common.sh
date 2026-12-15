# Shared settings for the stage scripts; sourced, not run.
#
# The stage scripts transcribe the verification guide in the release's verification
# kit (verification/verification.md), which remains authoritative.  They differ in one
# respect: the guide checks all 45 frozen files in the kit's source/ tree, while these
# scripts run from this repository and check the 28 frozen files present here against
# the kit's manifest (scripts/check_frozen_subset.py).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
export PYTHONPATH="$ROOT/src" PYTHONDONTWRITEBYTECODE=1 PYTHONOPTIMIZE=0

die() { echo "error: $*" >&2; exit 1; }

# Read keys from a JSON file: json FILE KEY...
json() { "$PYTHON" -c 'import json,sys; v=json.load(open(sys.argv[1])); print(*(v[k] for k in sys.argv[2:]))' "$@"; }

# Pins of the cutoff-26 release, copied from the verification guide.
PINS_26() {
  SOURCE_JSON_SHA256=0262c7a22485bfea6cda98ba41b3414dc4a878146b067e536a244adab21f8ca2
  PLANNING_CONFIG_SHA256=0acb3edf7f9f1d1e7bc9b739f204a17c8cd32f96874f2ae1128d5ad9fe6aff25
  BUNDLE_SHA256=d88e84491dc95905aed8243db6093e0f1e210fd7c78c5e95c5ac2c4fc4bca04d
  RAW_SHA256=8e7f6b048f148f8f7cf2fe908b25f146cb992457acb2e5d6aa9ee7042d33d450
  FAMILY_SHA256=8669a1b78ce18e8254e3ecb2f3d3ec27fe0e878d400ae2572ab8b3155069f03a
  REFERENCE_SHA256=48b6cee180668672b7f1775a4e4e751e1912948bbecad5fe15afec01628cb547
}

# load WORK: read the configuration written by setup.sh.
load() {
  WORK="$(cd "${1:?work directory required}" && pwd -P)"
  [[ -f "$WORK/config.env" ]] || die "$WORK was not created by scripts/verify/setup.sh"
  set -a                     # export every recorded value to the Python checks
  # shellcheck disable=SC1091
  source "$WORK/config.env"
  if [[ -f "$WORK/pins.env" ]]; then source "$WORK/pins.env"; fi
  set +a
  export WORK
  cd "$ROOT"
}

# Record a value needed by later allocations (never overwritten).
retain() {
  grep -q "^$1=" "$WORK/pins.env" 2>/dev/null && die "$1 is already recorded in $WORK/pins.env"
  printf '%s=%s\n' "$1" "$2" >> "$WORK/pins.env"
  export "$1=$2"
}

# Refuse to overwrite evidence: every log is written once.  Call before the command.
fresh() { local n; for n in "$@"; do [[ ! -e "$WORK/logs/$n" ]] || die "refusing to overwrite $WORK/logs/$n"; done; }

# Run before and after every command, as the guide's check_pins does.
check_pins() {
  if [[ "$CUTOFF" == 26 ]]; then
    "$PYTHON" scripts/check_frozen_subset.py --kit-manifest "$KIT_MANIFEST" > /dev/null
    printf '%s  %s\n' "$PLANNING_CONFIG_SHA256" "$PLANNING_CONFIG" | sha256sum --quiet -c -
  else
    "$PYTHON" scripts/check_frozen_subset.py > /dev/null
  fi
  printf '%s  %s\n' "$REFERENCE_SHA256" "$REFERENCE" | sha256sum --quiet -c -
}
