"""Bounded family/operator/block preflight, without solving a certificate.

Run explicitly with ``python -m meanders.growth_preflight --help``.
The RSS guard is a sampled early-abort threshold with headroom under a
planning budget, not a kernel-enforced hard resident-memory limit.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date
from fractions import Fraction
import json
from math import isfinite
from pathlib import Path
import platform
import resource
import signal
import sys
import time

from meanders.certified_linear import prepare_interval_blocks
from meanders.cluster_bounds import primitive_family, representative_family
from meanders.growth_bounds import _evaluated_compact_cluster
from meanders.family_provenance import family_checksums
from meanders.overlap_index import compact_overlap_index
from meanders.word_families import audit_word_family


class ResourceLimitExceeded(RuntimeError):
    """A planning resource threshold was reached, not a mathematical failure."""


def peak_resident_bytes():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return peak
    if sys.platform.startswith("linux"):
        return peak * 1024
    raise RuntimeError("preflight RSS units are supported only on macOS and Linux")


def check_resource_limits(started, *, abort_bytes, max_seconds):
    peak = peak_resident_bytes()
    if peak >= abort_bytes:
        raise ResourceLimitExceeded(f"peak RSS {peak} reached early-abort threshold {abort_bytes}")
    if time.perf_counter() - started >= max_seconds:
        raise ResourceLimitExceeded(f"elapsed time reached {max_seconds} seconds")


@contextmanager
def resource_guard(*, abort_bytes, max_seconds, sample_seconds=0.1):
    """Check even during long stages; always restore the caller's alarm state."""
    if (abort_bytes <= 0 or not isfinite(max_seconds) or max_seconds <= 0
            or not isfinite(sample_seconds) or sample_seconds <= 0):
        raise ValueError("resource thresholds must be positive")
    if signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0):
        raise ValueError("preflight cannot replace an already active interval timer")
    previous = signal.getsignal(signal.SIGALRM)
    started = time.perf_counter()

    def check(signum=None, frame=None):
        check_resource_limits(started, abort_bytes=abort_bytes, max_seconds=max_seconds)

    signal.signal(signal.SIGALRM, check)
    try:
        check()
        signal.setitimer(signal.ITIMER_REAL, sample_seconds, sample_seconds)
        yield
        check()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def preflight_growth_model(*, cutoff, radius, max_jumps=50, rounds=20, bits=160, progress=None):
    """Validate all words and prepare the exact operator, but never solve it."""
    def report(stage, **metadata):
        if progress is not None:
            progress(stage, **metadata)

    report("loading_family")
    words, primitives = representative_family(cutoff), primitive_family(cutoff)
    hashes = family_checksums(cutoff)
    report("family_loaded", representatives=len(words), primitive_jumps=len(primitives),
           **hashes)
    # Count agreement is not a substitute for graph-based validity.
    report("auditing_all_words")
    last_reported = {}

    def audit_progress(kind, completed, total):
        previous = last_reported.get(kind, 0)
        if completed == total or completed - previous >= 40000:
            last_reported[kind] = completed
            report("word_audit_progress", family=kind, completed=completed, total=total)

    counts = audit_word_family(words, primitives, cutoff=cutoff, progress=audit_progress)
    report("all_words_validated", **counts)
    report("building_compact_overlap_index")
    index = compact_overlap_index(cutoff)
    structure = index.structure
    report("compact_overlap_index_ready",
           original_coordinates=index.original_size, auxiliary_coordinates=index.auxiliary_size,
           coordinates=structure.size, overlap_groups=index.overlap_groups,
           operator_entries=index.operator_edges, pairwise_overlaps=index.pairwise_edges,
           weight_descriptors=len(index.descriptors),
           operator_csr_bytes=sum(a.nbytes for a in
                                  (structure.offsets, structure.targets, structure.coefficient_ids)))
    report("evaluating_finite_grammar_and_operator")
    rhs, operator, derivatives = _evaluated_compact_cluster(
        radius, cutoff=cutoff, max_jumps=max_jumps, rounds=rounds, bits=bits, grouped=True)
    # Retain the same RHS/derivative objects as the production certificate
    # function, so prepared-stage memory is comparable to a real solve.
    values = tuple(a.value for a in rhs)
    report("evaluated_operator_ready", coefficient_pool_size=len(operator.coefficients),
           shared_derivative_structure=operator.structure is derivatives.structure)
    report("preparing_blocks_and_verifying_weights")
    plan = prepare_interval_blocks(operator, auto_weights=True)
    cyclic = [block for block in plan.blocks if block.norm_upper]
    blocks = [{
        "size": len(block.indices),
        "original_coordinates": sum(i < index.original_size for i in block.indices),
        "norm_upper": str(block.norm_upper),
        "min_weight": str(min(plan.weights[i] for i in block.indices)),
        "max_weight": str(max(plan.weights[i] for i in block.indices)),
    } for block in cyclic]
    report("prepared_blocks_ready", direct_blocks=len(plan.blocks) - len(cyclic),
           cyclic_blocks=blocks, rhs_coordinates=len(values),
           internal_csr_bytes=sum(a.nbytes for a in
                                  (plan.internal.offsets, plan.internal.targets,
                                   plan.internal.coefficient_ids)),
           component_map_bytes=plan.component_of.nbytes)
    return {
        **hashes,
        "words_validated": counts,
        "coordinates": len(operator),
        "operator_entries": index.operator_edges,
        "overlap_groups": index.overlap_groups,
        "pairwise_overlaps": index.pairwise_edges,
        "cyclic_blocks": blocks,
        "all_block_norms_below_one": all(block.norm_upper < 1 for block in plan.blocks),
        "solves_performed": 0,
        "growth_bound_certified": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cutoff", type=int, required=True, choices=range(6, 25, 2))
    parser.add_argument("--radius", type=Fraction, required=True, help="exact rational test radius")
    parser.add_argument("--max-jumps", type=int, default=50)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--bits", type=int, default=160)
    parser.add_argument("--budget-mib", type=int, default=1024)
    parser.add_argument("--abort-mib", type=int, default=960)
    parser.add_argument("--max-seconds", type=float, default=1800)
    parser.add_argument("--output", type=Path, help="new JSON report; existing files are never overwritten")
    args = parser.parse_args(argv)
    if (not 0 < args.abort_mib < args.budget_mib or not isfinite(args.max_seconds) or args.max_seconds <= 0
            or args.max_jumps < 1 or args.rounds < 0 or args.bits < 1 or args.radius <= 0):
        parser.error("require valid grammar parameters and 0 < abort MiB < budget MiB")
    output = args.output.open("x", encoding="utf-8") if args.output else None
    started, events = time.perf_counter(), []
    record = {
        "schema_version": 1,
        "kind": "bounded-resource-preflight-not-a-certificate",
        "measurement_date": date.today().isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "parameters": {"cutoff": args.cutoff, "radius": str(args.radius), "bits": args.bits,
                       "max_jumps": args.max_jumps, "substitution_rounds": args.rounds},
        "limits": {"planning_budget_bytes": args.budget_mib * 2**20,
                   "early_abort_bytes": args.abort_mib * 2**20,
                   "wall_seconds": args.max_seconds, "sample_seconds": 0.1,
                   "kernel_hard_rss_limit": False},
        "events": events,
    }

    def report(stage, **metadata):
        event = {"stage": stage, "elapsed_seconds": time.perf_counter() - started,
                 "peak_resident_bytes": peak_resident_bytes(), **metadata}
        events.append(event)
        print(json.dumps(event), flush=True)

    code = 0
    try:
        with resource_guard(abort_bytes=args.abort_mib * 2**20, max_seconds=args.max_seconds):
            record["result"] = preflight_growth_model(
                cutoff=args.cutoff, radius=args.radius, bits=args.bits, max_jumps=args.max_jumps,
                rounds=args.rounds, progress=report)
        record["status"] = "passed_setup_preflight"
    except ResourceLimitExceeded as error:
        record.update(status="stopped_at_resource_gate", error=str(error))
        code = 2
    except (ArithmeticError, ValueError, MemoryError, OSError) as error:
        record.update(status="failed_preflight", error=str(error))
        code = 1
    finally:
        record.update(elapsed_seconds=time.perf_counter() - started,
                      peak_resident_bytes=peak_resident_bytes())
        if output is not None:
            json.dump(record, output, indent=2)
            output.write("\n")
            output.close()
    print(json.dumps({key: value for key, value in record.items() if key != "events"}), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
