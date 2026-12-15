#!/usr/bin/env python3
"""Experimental sharded word audit; never certifies a numerical bound."""

import argparse
import json
from pathlib import Path
import time

from meanders import sharded_audit as audit
from meanders.growth_preflight import peak_resident_bytes, resource_guard


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--abort-mib", type=int, default=960)
    parser.add_argument("--max-seconds", type=float, default=600)
    commands = parser.add_subparsers(dest="command", required=True)
    fingerprint = commands.add_parser("fingerprint")
    fingerprint.add_argument("--source", type=Path, required=True)
    fingerprint.add_argument("--cutoff", type=int, required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("--source", type=Path, required=True)
    prepare.add_argument("--directory", type=Path, required=True)
    prepare.add_argument("--cutoff", type=int, required=True)
    prepare.add_argument("--raw-sha256", required=True)
    prepare.add_argument("--family-sha256", required=True)
    prepare.add_argument("--shard-size", type=int, default=100000)
    prepare.add_argument("--prefix-certificate", type=Path)
    for name in ("work", "reduce"):
        command = commands.add_parser(name)
        command.add_argument("--manifest", type=Path, required=True)
        command.add_argument("--manifest-sha256", required=True)
        if name == "work":
            command.add_argument("--index", type=int, required=True)
        else:
            command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    started = time.perf_counter()
    report = {"command": args.command, "growth_bound_certified": False}
    code = 1
    try:
        with resource_guard(abort_bytes=args.abort_mib * 2**20, max_seconds=args.max_seconds):
            if args.command == "fingerprint":
                report["fingerprint"] = audit.fingerprint(args.source, args.cutoff)
            elif args.command == "prepare":
                report["manifest_sha256"] = audit.prepare(
                    args.source, args.directory, cutoff=args.cutoff,
                    raw_sha256=args.raw_sha256, family_sha256=args.family_sha256,
                    shard_size=args.shard_size, prefix_certificate=args.prefix_certificate)
            elif args.command == "work":
                report["work_status"] = audit.audit_shard(args.manifest, args.manifest_sha256, args.index)
            else:
                report["result"] = audit.reduce_audit(args.manifest, args.manifest_sha256, args.output)
        code = 0
        report["status"] = "completed_within_resource_gates"
    except KeyboardInterrupt:
        code = 130
        report["status"] = "interrupted"
    except Exception as error:
        report.update(status="failed_or_stopped", error=f"{type(error).__name__}: {error}")
    report.update(elapsed_seconds=time.perf_counter() - started,
                  peak_resident_bytes=peak_resident_bytes(), exit_code=code)
    print(json.dumps(report), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
