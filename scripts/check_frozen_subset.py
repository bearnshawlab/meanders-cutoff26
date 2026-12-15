#!/usr/bin/env python3
"""Check that this repository's frozen files are byte-identical to the cutoff-26 release.

Without arguments, compares every file listed in FROZEN-SUBSET.json with its
recorded SHA-256.  With --kit-manifest, also checks the recorded hashes against
verification/source-files.json extracted from the public verification kit,
after pinning that manifest's own SHA-256.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kit-manifest', type=Path,
                        help='verification/source-files.json from the public verification kit')
    args = parser.parse_args()
    record = json.loads((ROOT/'FROZEN-SUBSET.json').read_text())
    bad = [name for name, entry in record['files'].items() if sha256(ROOT/name) != entry['sha256']]
    if args.kit_manifest:
        if sha256(args.kit_manifest) != record['frozen_manifest_sha256']:
            raise SystemExit('kit manifest hash does not match the pinned frozen manifest')
        frozen = json.loads(args.kit_manifest.read_bytes())
        bad += [name for name, entry in record['files'].items() if frozen.get(name) != entry['sha256']]
    if bad:
        raise SystemExit('frozen files differ: ' + ', '.join(sorted(set(bad))))
    print(f"{len(record['files'])} frozen files match"
          + (' the public verification kit manifest' if args.kit_manifest else ' FROZEN-SUBSET.json'))


if __name__ == '__main__':
    main()
