#!/usr/bin/env python3
"""Check generated counts/order/nesting before staging; not a graph audit."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import time

from meanders.cluster_bounds import primitive_family, representative_family
from meanders.growth_preflight import ResourceLimitExceeded, peak_resident_bytes, resource_guard


def check_family(record, cutoff):
    if record.get("cutoff") != cutoff:
        raise ValueError("generated cutoff does not match requested cutoff")
    words = record["representatives"]
    jumps = [tuple(jump) for jump in record["primitives"]]
    counts = {10: (105, 22), 22: (5232259, 194972), 24: (34104521, 1028316)}
    if (len(words), len(jumps)) != counts[cutoff]:
        raise ValueError("generated counts do not match archived counts")
    if len(set(words)) != len(words) or len({word for _, word in jumps}) != len(jumps):
        raise ValueError("generated words are not unique")
    if any(not isinstance(w, str) or len(w) > cutoff or set(w) - set("UDLR") for w in words):
        raise ValueError("invalid representative syntax")
    for displacement, word in jumps:
        if not isinstance(displacement, int) or not isinstance(word, str) or len(word) > cutoff or set(word) - set("UDLR"):
            raise ValueError("invalid primitive syntax")
    if any((len(a), a) >= (len(b), b) for a, b in zip(words, words[1:])):
        raise ValueError("representative order differs from the generator convention")
    if any((len(a[1]), a[1]) >= (len(b[1]), b[1]) for a, b in zip(jumps, jumps[1:])):
        raise ValueError("primitive order differs from the generator convention")
    previous = {10: 10, 22: 20, 24: 22}[cutoff]
    old_words, old_jumps = representative_family(previous), primitive_family(previous)
    if tuple(words[:len(old_words)]) != old_words or tuple(jumps[:len(old_jumps)]) != old_jumps:
        raise ValueError("generated family does not preserve the exact packaged prefixes")
    digest = hashlib.sha256()
    for chunk in json.JSONEncoder(separators=(",", ":")).iterencode([words, jumps]):
        digest.update(chunk.encode("ascii"))
    return {"representatives": len(words), "primitive_jumps": len(jumps),
            "family_sha256": digest.hexdigest(), "prefix_cutoff": previous,
            "graph_audit_completed": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff", type=int, choices=(10, 22, 24), required=True)
    parser.add_argument("--abort-mib", type=int, default=7168)
    parser.add_argument("--max-seconds", type=int, default=300)
    parser.add_argument("--family", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--stage", type=Path)
    args = parser.parse_args(argv)
    if args.abort_mib <= 0 or args.max_seconds <= 0:
        parser.error("resource limits must be positive")
    if args.profile.exists() or (args.stage and os.path.lexists(args.stage)):
        parser.error("refusing to overwrite a profile or staged family")
    if not __debug__:
        parser.error("assertions must be enabled")
    started = time.perf_counter()
    report = {"cutoff": args.cutoff, "python": platform.python_version(),
              "platform": platform.platform(), "graph_audit_completed": False}
    code = 1
    with args.profile.open("x") as output:
        try:
            with resource_guard(abort_bytes=args.abort_mib * 2**20, max_seconds=args.max_seconds):
                with args.family.open("rb") as handle:
                    report["family_file_sha256"] = hashlib.file_digest(handle, "sha256").hexdigest()
                report["family_bytes"] = args.family.stat().st_size
                with args.family.open() as handle:
                    report.update(check_family(json.load(handle), args.cutoff))
            if args.stage:
                os.link(args.family, args.stage)
            report["status"] = "passed_structural_checks_not_graph_audit"
            code = 0
        except ResourceLimitExceeded as error:
            code = 2
            report.update(status="stopped_at_resource_gate", error=str(error))
        except KeyboardInterrupt:
            code = 130
            report.update(status="interrupted")
        except Exception as error:
            report.update(status="failed_structural_checks", error=f"{type(error).__name__}: {error}")
        finally:
            report.update(elapsed_seconds=time.perf_counter() - started,
                          peak_resident_bytes=peak_resident_bytes(), exit_code=code)
            json.dump(report, output, indent=2)
            output.write("\n")
    print(json.dumps(report), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
