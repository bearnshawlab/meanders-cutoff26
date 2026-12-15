#!/usr/bin/env python3
"""Guarded exact setup/solve stages with a mandatory completed shard audit."""

import argparse
import json
from pathlib import Path
import time

from meanders.growth_preflight import peak_resident_bytes, resource_guard
from meanders import staged_growth as staged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--abort-mib", type=int, default=960)
    parser.add_argument("--max-seconds", type=float, default=600)
    parser.add_argument("--profile", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    initialize = commands.add_parser("init")
    initialize.add_argument("--directory", type=Path, required=True)
    initialize.add_argument("--audit-manifest", type=Path, required=True)
    initialize.add_argument("--audit-sha256", required=True)
    initialize.add_argument("--cutoff", type=int, required=True)
    initialize.add_argument("--radius", required=True)
    for key, default in (("bits", 160), ("max-jumps", 50), ("rounds", 20), ("iterations", 64)):
        initialize.add_argument('--' + key, type=int, default=default)
    stage = commands.add_parser("stage")
    stage.add_argument("--directory", type=Path, required=True)
    stage.add_argument("--run-sha256", required=True)
    stage.add_argument("--stage", choices=("setup", *staged.STAGES), required=True)
    stage.add_argument("--reference-certificate", type=Path)
    compare = commands.add_parser("compare")
    for name in ("production", "verification"):
        compare.add_argument('--' + name, type=Path, required=True)
        compare.add_argument('--' + name + '-sha256', required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions must be enabled")
    started, events = time.perf_counter(), []
    report = {"command": args.command, "events": events}
    def progress(stage):
        event = {"stage": stage, "elapsed_seconds": time.perf_counter() - started,
                 "peak_resident_bytes": peak_resident_bytes()}
        events.append(event)
        print(json.dumps(event), flush=True)
    code = 1
    with args.profile.open('x') as output:
        try:
            with resource_guard(abort_bytes=args.abort_mib * 2**20, max_seconds=args.max_seconds):
                if args.command == "init":
                    parameters = {key: getattr(args, key) for key in
                                  ("cutoff", "radius", "bits", "max_jumps", "rounds", "iterations")}
                    report["run_sha256"] = staged.initialize(args.directory, parameters=parameters,
                        audit_manifest=args.audit_manifest, audit_sha256=args.audit_sha256)
                elif args.command == "stage":
                    report["result"] = staged.run_stage(args.directory, args.run_sha256, args.stage, progress=progress)
                    if args.reference_certificate:
                        if args.stage != "majorant_derivative":
                            raise ValueError("reference comparison requires the final stage")
                        candidate = json.loads((args.directory / "candidate.json").read_text())
                        if candidate != json.loads(args.reference_certificate.read_text()):
                            raise ValueError("staged certificate differs from saved reference")
                        report["reference_record_matches"] = True
                        report["matching_word_pairs_checked"] = staged.matching_checks(candidate["cutoff"])
                else:
                    report["result"] = staged.compare_runs(args.production, args.production_sha256,
                                                          args.verification, args.verification_sha256)
            code = 0
            report["status"] = "completed_within_resource_gates"
        except KeyboardInterrupt:
            code = 130
            report["status"] = "interrupted"
        except Exception as error:
            report.update(status="failed_or_stopped", error=f"{type(error).__name__}: {error}")
        report.update(exit_code=code, elapsed_seconds=time.perf_counter() - started,
                      peak_resident_bytes=peak_resident_bytes())
        json.dump(report, output, indent=2)
        output.write('\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'events'}), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
