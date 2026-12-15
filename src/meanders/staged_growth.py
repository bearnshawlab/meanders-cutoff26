"""Exact solve-boundary checkpoints for the experimental large-family campaign.

The standard certificate producer/verifier is unchanged. This path rebuilds
setup per job and resumes only completed solves from one pinned local run.
Fresh verification must use a separate run and fresh graph-audit manifest.
"""

from dataclasses import replace
from fractions import Fraction
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import sys
import uuid

from meanders import certified_linear, cluster_bounds, growth_bounds, overlap_index, sparse_intervals
from meanders.certified_linear import BlockSolution, prepare_interval_blocks
from meanders.cluster_bounds import DyadicInterval, representative_family
from meanders.family_provenance import family_checksums
from meanders.growth_bounds import (
    BlockGrowthCertificate, _block_record, _evaluated_compact_cluster, block_certificate_record,
)
from meanders.sharded_audit import file_hash, publish_json, reduce_audit, require
from meanders.sparse_intervals import PackedIntervals
from meanders.candidate_validation import completed_candidate

STAGES = ("cluster", "majorant", "majorant_derivative")


def source_identity():
    hashes = {path.name: file_hash(path) for path in sorted(Path(__file__).parent.glob("*.py"))}
    return {"python": sys.version, "source_sha256": hashes}


def matching_checks(cutoff):
    from meanders.connectivity import matching_pair_is_connected
    from meanders.noncrossing import noncrossing_matchings
    from meanders.words import matching_pair_word, matchings_from_word
    representatives = tuple(w for w in representative_family(cutoff) if len(w) <= 10)
    total = 0
    for order in range(1, 7):
        matchings, seen = noncrossing_matchings(order), set()
        for upper in matchings:
            for lower in matchings:
                word = matching_pair_word(upper, lower)
                require(matchings_from_word(word) == (upper, lower), "matching round-trip failed")
                require(word not in seen, "duplicate matching word")
                seen.add(word)
                if matching_pair_is_connected(upper, lower):
                    require(word.startswith("U") and word.endswith("D")
                            and not any(factor in word[1:-1] for factor in representatives),
                            "matching forbidden-factor check failed")
                total += 1
    require(total == 19414, "matching coverage mismatch")
    return total


def compare_runs(production, production_sha256, verification, verification_sha256):
    runs = [load_run(production, production_sha256), load_run(verification, verification_sha256)]
    require(runs[0]["run_id"] != runs[1]["run_id"]
            and runs[0]["audit_manifest_sha256"] != runs[1]["audit_manifest_sha256"],
            "fresh numerical run and fresh graph audit required")
    require(runs[0]["parameters"] == runs[1]["parameters"] and runs[0]["family"] == runs[1]["family"],
            "verification parameters or family mismatch")
    first = completed_candidate(production, production_sha256, runs[0])
    second = completed_candidate(verification, verification_sha256, runs[1])
    require(first == second, "fresh numerical certificate differs")
    require(family_checksums(first["cutoff"]) == runs[1]["family"], "verification input changed")
    return {"status": "passed_fresh_staged_verification", "production_run_sha256": production_sha256,
            "verification_run_sha256": verification_sha256,
            "candidate_binding": "completed_stage_receipts",
            "production_completion_sha256": file_hash(Path(production) / 'candidate-complete.json'),
            "verification_completion_sha256": file_hash(Path(verification) / 'candidate-complete.json'),
            "matching_word_pairs_checked": matching_checks(first["cutoff"]),
            "candidate_sha256": file_hash(Path(production) / "candidate.json")}


def initialize(directory, *, parameters, audit_manifest, audit_sha256):
    """Recheck all global audit gates before binding a numerical run to input."""
    cutoff = parameters["cutoff"]
    require(cutoff in range(6, 27, 2), "unsupported cutoff")
    require(Fraction(parameters["radius"]) > 0, "radius must be positive")
    for key in ("bits", "max_jumps", "iterations"):
        require(type(parameters[key]) is int and parameters[key] > 0, f"invalid {key}")
    require(type(parameters["rounds"]) is int and parameters["rounds"] >= 0, "invalid rounds")
    directory = Path(directory)
    directory.mkdir()
    audit = reduce_audit(audit_manifest, audit_sha256, directory / "audit.json")
    require(audit["cutoff"] == cutoff, "audit cutoff mismatch")
    hashes = family_checksums(cutoff)
    require(audit["family_sha256"] == hashes["family_sha256"], "audit does not match loaded family")
    if hashes["family_file_sha256"] is not None:
        require(audit["family_file_sha256"] == hashes["family_file_sha256"], "audit raw input mismatch")
    record = {"schema_version": 1, "run_id": str(uuid.uuid4()), "parameters": parameters,
              "identity": source_identity(), "family": hashes, "audit_manifest_sha256": audit_sha256,
              "audit_result_sha256": file_hash(directory / "audit.json")}
    publish_json(directory / "run.json", record)
    return file_hash(directory / "run.json")


def load_run(directory, expected_sha256):
    directory = Path(directory)
    require(file_hash(directory / "run.json") == expected_sha256, "numerical run checksum mismatch")
    run = json.loads((directory / "run.json").read_text())
    require(run["schema_version"] == 1 and run["identity"] == source_identity(), "stale numerical implementation")
    require(file_hash(directory / "audit.json") == run["audit_result_sha256"], "audit result changed")
    return run


def solution_record(solution):
    return {"operator_sign": solution.operator_sign,
            "direct_blocks": sum(block.norm_upper == 0 for block in solution.blocks),
            "cyclic_blocks": [_block_record(block, solution, compact=True)
                              for block in solution.blocks if block.norm_upper]}


def save_solution(directory, stage, solution, run_sha256):
    data, layout = solution.values.storage_record()
    directory = Path(directory)
    final = directory / (stage + ".bin." + uuid.uuid4().hex)
    partial = final.with_name(final.name + ".partial")
    with partial.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.link(partial, final)
    # A vector without a final metadata record is incomplete and never resumed.
    record = {"schema_version": 1, "stage": stage, "run_sha256": run_sha256,
              "layout": layout, "vector_file": final.name, "vector_sha256": hashlib.sha256(data).hexdigest(),
              "solution": solution_record(solution)}
    publish_json(directory / (stage + ".json"), record)


def load_solution(directory, stage, plan, run_sha256, iterations):
    directory = Path(directory)
    record = json.loads((directory / (stage + ".json")).read_text())
    require(record["schema_version"] == 1 and record["stage"] == stage
            and record["run_sha256"] == run_sha256, "checkpoint belongs to another run or stage")
    vector = directory / record["vector_file"]
    require(vector.resolve().parent == directory.resolve()
            and vector.name.startswith(stage + ".bin."), "invalid checkpoint vector path")
    data = vector.read_bytes()
    require(hashlib.sha256(data).hexdigest() == record["vector_sha256"], "checkpoint vector checksum mismatch")
    values = PackedIntervals.from_storage(data, **record["layout"])
    require(len(values) == len(plan.matrix) and values.bits == plan.matrix.bits, "checkpoint shape mismatch")
    sign = 1 if stage == "cluster" else -1
    saved = record["solution"]
    require(saved["operator_sign"] == sign, "checkpoint operator sign mismatch")
    dummy = BlockSolution(values, plan.blocks, plan.weights, sign)
    require(saved["direct_blocks"] == sum(not b.norm_upper for b in plan.blocks), "checkpoint direct blocks mismatch")
    cyclic = iter(saved["cyclic_blocks"])
    proofs = []
    for block in plan.blocks:
        if not block.norm_upper:
            proofs.append(block)
            continue
        item = next(cyclic, None)
        require(item is not None, "missing cyclic checkpoint proof")
        expected = _block_record(block, dummy, compact=True)
        for key in ("norm_upper", "size", "indices_sha256", "weights_sha256", "min_weight", "max_weight"):
            require(item[key] == expected[key], "checkpoint block structure or norm mismatch")
        residual, error = Fraction(item["residual_upper"]), Fraction(item["error_upper"])
        require(residual >= 0 and error == residual / (1 - block.norm_upper)
                and item["iterations"] == iterations, "invalid checkpoint residual proof")
        proofs.append(replace(block, residual_upper=residual, error_upper=error, iterations=iterations))
    require(next(cyclic, None) is None, "extra cyclic checkpoint proof")
    return BlockSolution(values, tuple(proofs), plan.weights, sign)


def run_stage(directory, run_sha256, stage, *, progress=None):
    """Perform one setup or solve stage; completed predecessor solves are reused."""
    require(stage in ("setup", *STAGES), "unknown numerical stage")
    directory = Path(directory)
    run = load_run(directory, run_sha256)
    p = run["parameters"]
    require(family_checksums(p["cutoff"]) == run["family"], "numerical input changed")

    def report(name):
        if progress is not None:
            progress(name)

    report("evaluating_grammar_and_operator")
    radius = Fraction(p["radius"])
    rhs, rows, derivatives = _evaluated_compact_cluster(radius, cutoff=p["cutoff"],
        max_jumps=p["max_jumps"], rounds=p["rounds"], bits=p["bits"], grouped=True)
    report("preparing_verified_blocks")
    plan = prepare_interval_blocks(rows, auto_weights=True)
    if stage == "setup":
        result = {"run_sha256": run_sha256, "status": "passed_staged_setup", "coordinates": len(rows),
                  "operator_edges": len(rows.structure.targets), "coefficient_count": len(rows.coefficients),
                  "all_block_norms_below_one": all(b.norm_upper < 1 for b in plan.blocks),
                  "growth_bound_certified": False}
        publish_json(directory / "setup.json", result)
        return result
    setup = json.loads((directory / "setup.json").read_text())
    require(setup["run_sha256"] == run_sha256 and setup["status"] == "passed_staged_setup"
            and setup["all_block_norms_below_one"], "matching setup required")
    solutions = {}
    for name in STAGES[:STAGES.index(stage)]:
        report("loading_" + name)
        solutions[name] = load_solution(directory, name, plan, run_sha256, p["iterations"])
    if (directory / (stage + ".json")).exists():
        report("resuming_completed_" + stage)
        solution = load_solution(directory, stage, plan, run_sha256, p["iterations"])
    else:
        values = tuple(a.value for a in rhs)
        if stage == "majorant_derivative":
            report("constructing_derivative_rhs")
            values = derivatives.apply(solutions["majorant"].values, base=tuple(a.derivative for a in rhs))
        report("solving_" + stage)
        solution = plan.solve(values, operator_sign=1 if stage == "cluster" else -1,
                              absolute_operator=stage != "cluster", iterations=p["iterations"])
        report("saving_" + stage)
        save_solution(directory, stage, solution, run_sha256)
    if stage != "majorant_derivative":
        return {"status": "completed_numerical_stage", "stage": stage, "growth_bound_certified": False}
    solutions[stage] = solution
    count, zero = len(representative_family(p["cutoff"])), DyadicInterval.enclose(0, p["bits"])
    denominator = 1 - 4 * DyadicInterval.enclose(radius, p["bits"]) + sum(islice(solutions["cluster"].values, count), zero)
    bound = sum(islice(solution.values, count), zero)
    scaled = Fraction(10**6, 1) / radius**2
    upper = Fraction(-(-scaled.numerator // scaled.denominator), 10**6)
    certificate = BlockGrowthCertificate(p["cutoff"], radius, upper, p["max_jumps"], p["rounds"],
        p["iterations"], denominator, bound, rows.maximum_absolute_row_sum(),
        solutions["cluster"], solutions["majorant"], solution, True)
    require(certificate.verify(), "exact final inequalities failed; no bound certified")
    record = block_certificate_record(certificate)
    require(record["family_sha256"] == run["family"]["family_sha256"], "certificate family changed")
    if (directory / "candidate.json").exists():
        require(json.loads((directory / "candidate.json").read_text()) == record, "candidate changed")
    else:
        publish_json(directory / "candidate.json", record)
    raw_candidate = (directory / "candidate.json").read_bytes()
    require(json.loads(raw_candidate) == record, "candidate changed before completion")
    completion = {"schema_version": 1, "status": "completed_staged_candidate", "run_sha256": run_sha256,
                  "candidate_sha256": hashlib.sha256(raw_candidate).hexdigest(),
                  "checkpoint_sha256": {name: file_hash(directory / (name + ".json")) for name in STAGES},
                  "setup_sha256": file_hash(directory / "setup.json")}
    if (directory / "candidate-complete.json").exists():
        require(json.loads((directory / "candidate-complete.json").read_text()) == completion,
                "candidate completion receipt changed")
    else:
        publish_json(directory / "candidate-complete.json", completion)
    return {"status": "produced_not_independently_verified", "claimed_mu_upper": str(upper),
            "candidate_sha256": completion['candidate_sha256'],
            "completion_sha256": file_hash(directory / "candidate-complete.json")}
