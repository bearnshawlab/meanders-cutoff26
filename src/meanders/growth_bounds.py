"""Finite shift grammars and reusable SCC-based growth certificates.

The fixed validated word families live in cluster_bounds. Unlike its small
symbolic eliminations, this evaluator derives each grammar from its
primitive descriptors and solves every cyclic block by a residual theorem.
Grouped operators factor overlapping target sets through auxiliary prefix
sums, avoiding expansion to pairwise edges. All certification arithmetic
is exact integer/rational or outward-rounded.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import hashlib
from itertools import islice
import json

from meanders.certified_linear import (
    BlockSolution, prepare_interval_blocks,
)
from meanders.cluster_bounds import (
    DyadicInterval, Jet, compressed_word_descriptor, overlap_edge_count, primitive_family,
    representative_family, representative_overlap_groups, representative_overlaps,
)
from meanders.overlap_index import compact_overlap_index, weight_descriptor
from meanders.sparse_intervals import SparseIntervalMatrix, SparseStructure


CERTIFICATE_RADIUS_TEN = Fraction(27718669, 100000000)
CERTIFICATE_UPPER_BOUND_TEN = Fraction(13015333, 1000000)


def _word_weight(descriptor: tuple[int, tuple[int, ...]], t: Jet,
                 shifts: dict[int, Jet] | tuple[Jet, ...]) -> Jet:
    fixed, gaps = descriptor
    result = t ** fixed
    for gap in gaps:
        result = result * shifts[abs(gap)]
    return result


def _shift_sum(jumps: dict[int, Jet], max_jumps: int) -> dict[int, Jet]:
    """Symmetric Laurent polynomial sum of powers, retaining all displacements."""
    bits = next(iter(jumps.values())).value.bits
    zero = Jet.constant(0, bits)
    current = {0: Jet.constant(1, bits)}
    total = dict(current)
    span = max(jumps)
    for step in range(1, max_jumps + 1):
        following = {}
        for displacement in range(span * step + 1):
            coefficient = zero
            for jump, weight in jumps.items():
                previous = current.get(abs(displacement - jump), zero)
                if jump:
                    previous = previous + current.get(displacement + jump, zero)
                coefficient = coefficient + previous * weight
            if coefficient.value.upper or coefficient.derivative.upper:
                following[displacement] = coefficient
                total[displacement] = total.get(displacement, zero) + coefficient
        current = following
    return total


def finite_shift_weights(radius: Fraction, *, cutoff: int = 10, max_jumps: int = 50,
                         rounds: int = 20, bits: int = 160) -> tuple[Jet, ...]:
    """Evaluate the exact finite grammar from the model's primitive words.

    No hand-written cutoff-specific recurrence is used. Reflection closure
    is checked before using symmetric displacement storage. Missing shift
    coefficients are exactly zero, not discarded tails.
    """
    words, primitives = representative_family(cutoff), primitive_family(cutoff)
    if not isinstance(radius, Fraction):
        raise TypeError("radius must be an exact Fraction")
    if (not all(isinstance(value, int) for value in (max_jumps, rounds, bits))
            or radius < 0 or max_jumps < 1 or rounds < 0 or bits < 1):
        raise ValueError("invalid finite grammar parameters")
    reflected = str.maketrans("LR", "RL")
    primitive_set = set(primitives)
    if (len(primitive_set) != len(primitives)
            or any((-d, word.translate(reflected)) not in primitive_set for d, word in primitives)):
        raise ArithmeticError("primitive family is not distinct and reflection-closed")
    descriptions = [(d, compressed_word_descriptor(word)) for d, word in primitives]
    required = max(abs(gap) for word in (*words, *(word for _, word in primitives))
                   for gap in compressed_word_descriptor(word)[1])
    t = Jet(DyadicInterval.enclose(radius, bits), DyadicInterval.enclose(1, bits))
    zero = Jet.constant(0, bits)
    shifts = _shift_sum({1: t}, max_jumps)
    for _ in range(rounds):
        available = {i: shifts.get(i, zero) for i in range(required + 1)}
        jumps = {1: t}
        for displacement, descriptor in descriptions:
            if displacement >= 0:
                jumps[displacement] = jumps.get(displacement, zero) + _word_weight(descriptor, t, available)
        shifts = _shift_sum(jumps, max_jumps)
    return tuple(shifts.get(i, zero) for i in range(required + 1))


def evaluated_cluster(radius: Fraction, *, cutoff: int = 10, max_jumps: int = 50,
                      rounds: int = 20, bits: int = 160, grouped: bool = False):
    """Return jets b,K for (I+K)x=b, optionally with auxiliary prefix sums.

    The grouped operator is K=[[0,W],[-T,0]], representing x+Wy=b,
    y=Tx. Its absolute majorant is [[0,W],[T,0]]. The original matrix
    A=WT is never expanded in grouped mode.
    """
    shifts = finite_shift_weights(radius, cutoff=cutoff, max_jumps=max_jumps,
                                  rounds=rounds, bits=bits)
    t = Jet(DyadicInterval.enclose(radius, bits), DyadicInterval.enclose(1, bits))
    rhs = tuple(_word_weight(compressed_word_descriptor(word), t, shifts)
                for word in representative_family(cutoff))
    rows = [[] for _ in rhs]
    weights = {}

    def weight(prefix):
        if prefix not in weights:
            weights[prefix] = _word_weight(
                compressed_word_descriptor(prefix, overlap_prefix=True), t, shifts)
        return weights[prefix]

    if grouped:
        groups, grouped_rows = representative_overlap_groups(cutoff)
        size = len(rhs)
        for i, row in enumerate(grouped_rows):
            rows[i].extend((size + group, weight(prefix)) for group, prefix in row)
        rows.extend([(j, Jet.constant(-1, bits)) for j in targets] for targets in groups)
        rhs += (Jet.constant(0, bits),) * len(groups)
    else:
        for i, j, prefix in representative_overlaps(cutoff):
            rows[i].append((j, weight(prefix)))
    return rhs, tuple(tuple(row) for row in rows)


def _evaluated_compact_cluster(radius, *, cutoff, max_jumps, rounds, bits, grouped):
    """Shared CSR value/derivative views; retain the explicit small oracle above."""
    if grouped:
        index = compact_overlap_index(cutoff)
        shifts = finite_shift_weights(radius, cutoff=cutoff, max_jumps=max_jumps,
                                      rounds=rounds, bits=bits)
        t = Jet(DyadicInterval.enclose(radius, bits), DyadicInterval.enclose(1, bits))
        cache = {}

        def weight(descriptor):
            if descriptor not in cache:
                cache[descriptor] = _word_weight(descriptor, t, shifts)
            return cache[descriptor]

        rhs = tuple(weight(weight_descriptor(word)) for word in representative_family(cutoff))
        rhs += (Jet.constant(0, bits),) * index.auxiliary_size
        coefficients = tuple(weight(descriptor) for descriptor in index.descriptors)
        coefficients += (Jet.constant(-1, bits),)
        structure = index.structure
    else:
        # The expanded small systems remain an independent overlap/evaluation
        # path; only their solver storage is changed.
        rhs, rows = evaluated_cluster(radius, cutoff=cutoff, max_jumps=max_jumps,
                                     rounds=rounds, bits=bits)
        coefficients, identifiers = [], {}

        def indexed_rows():
            for row in rows:
                converted = []
                for j, entry in row:
                    identifier = identifiers.get(entry)
                    if identifier is None:
                        identifier = len(coefficients)
                        identifiers[entry] = identifier
                        coefficients.append(entry)
                    converted.append((j, identifier))
                yield converted

        structure = SparseStructure.from_rows(indexed_rows(), len(rhs))
    values = SparseIntervalMatrix(structure, tuple(a.value for a in coefficients), bits)
    # Every polynomial has a fixed sign; only the incidence constant -1
    # is negative. Its derivative is exactly zero.
    derivatives = SparseIntervalMatrix(
        structure, tuple(-a.derivative if a.value.upper < 0 else a.derivative
                         for a in coefficients), bits)
    return rhs, values, derivatives


@dataclass(frozen=True, slots=True)
class BlockGrowthCertificate:
    cutoff: int
    radius: Fraction
    upper_bound: Fraction
    max_jumps: int
    rounds: int
    iterations: int
    denominator: DyadicInterval
    derivative_majorant: DyadicInterval
    global_row_norm_upper: Fraction
    cluster: BlockSolution
    majorant: BlockSolution
    majorant_derivative: BlockSolution
    grouped: bool = False

    def verify(self) -> bool:
        """Check final inequalities; the producer certifies the block solves."""
        return (self.radius > 0 and self.upper_bound * self.radius ** 2 >= 1
                and self.denominator.lower > 0
                and self.derivative_majorant.endpoints()[1] < 4)


def certify_block_growth_bound(*, cutoff: int = 10,
                               radius: Fraction = CERTIFICATE_RADIUS_TEN,
                               upper_bound: Fraction = CERTIFICATE_UPPER_BOUND_TEN,
                               max_jumps: int = 50, rounds: int = 20,
                               bits: int = 160, iterations: int = 32,
                               grouped: bool = False, progress=None) -> BlockGrowthCertificate:
    """Certify F(r)>0 and a uniform bound sum_i |x_i'(t)| < 4 on [0,r].

    For A,b with nonnegative polynomial coefficients, let
      v=(I-A(r))^-1 b(r), w=(I-A(r))^-1 (b'(r)+A'(r)v).
    Contractive SCC blocks prove inverse existence on the whole interval.
    The Neumann majorant gives |x'(t)| <= w for 0<=t<=r. Thus F'(t)<0
    when sum(w)<4. In grouped mode use the signed augmented operator K
    and its absolute majorant C, summing original coordinates only. This
    avoids a cutoff-specific symbolic numerator.
    """
    if not isinstance(upper_bound, Fraction):
        raise TypeError("upper bound must be an exact Fraction")

    def report(message):
        if progress is not None:
            progress(message)

    report("evaluating the finite shift grammar and overlap weights")
    rhs, rows, derivatives = _evaluated_compact_cluster(
        radius, cutoff=cutoff, max_jumps=max_jumps, rounds=rounds, bits=bits, grouped=grouped)
    values = tuple(value.value for value in rhs)
    report("finding and verifying rational contraction weights")
    plan = prepare_interval_blocks(rows, auto_weights=True)
    report("certifying the signed cluster solution")
    cluster = plan.solve(values, iterations=iterations)
    report("certifying the nonnegative solution majorant")
    majorant = plan.solve(values, operator_sign=-1, absolute_operator=True, iterations=iterations)
    zero = DyadicInterval.enclose(0, bits)
    derivative_rhs = derivatives.apply(majorant.values, base=tuple(a.derivative for a in rhs))
    report("certifying the whole-interval derivative majorant")
    derivative = plan.solve(derivative_rhs, operator_sign=-1, absolute_operator=True,
                            iterations=iterations)
    size = len(representative_family(cutoff))
    denominator = (1 - 4 * DyadicInterval.enclose(radius, bits)
                   + sum(islice(cluster.values, size), zero))
    bound = sum(islice(derivative.values, size), zero)
    global_norm = rows.maximum_absolute_row_sum()
    certificate = BlockGrowthCertificate(cutoff, radius, upper_bound, max_jumps, rounds,
                                         iterations, denominator, bound, global_norm,
                                         cluster, majorant, derivative, grouped)
    if not certificate.verify():
        raise ArithmeticError("insufficient enclosure: no growth bound certified")
    return certificate


def _interval_record(interval: DyadicInterval) -> dict:
    return {"lower_numerator": str(interval.lower), "upper_numerator": str(interval.upper)}


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode("ascii")).hexdigest()


def _block_record(block, solution, *, compact=False):
    weights = [str(solution.weights[i]) for i in block.indices]
    record = {
        "norm_upper": str(block.norm_upper),
        "residual_upper": str(block.residual_upper),
        "error_upper": str(block.error_upper),
        "iterations": block.iterations,
    }
    if compact:
        record.update(size=len(block.indices), indices_sha256=_digest(block.indices),
                      weights_sha256=_digest(weights),
                      min_weight=str(min(solution.weights[i] for i in block.indices)),
                      max_weight=str(max(solution.weights[i] for i in block.indices)))
    else:
        record.update(indices=list(block.indices), weights=weights)
    return record


def block_certificate_record(certificate: BlockGrowthCertificate) -> dict:
    """Reproducible record of the model, residual bounds, and final inequalities."""
    words = representative_family(certificate.cutoff)
    primitives = primitive_family(certificate.cutoff)
    from meanders.family_provenance import family_checksums
    family_sha256 = family_checksums(certificate.cutoff)["family_sha256"]
    solves = {}
    for name, solution in (("cluster", certificate.cluster), ("majorant", certificate.majorant),
                           ("majorant_derivative", certificate.majorant_derivative)):
        solves[name] = {
            "operator_sign": solution.operator_sign,
            "direct_blocks": sum(block.norm_upper == 0 for block in solution.blocks),
            "cyclic_blocks": [
                _block_record(block, solution, compact=certificate.grouped)
                for block in solution.blocks if block.norm_upper
            ],
        }
    record = {
        "schema_version": 1,
        "model": ("scc-residual-grouped-finite-shift-grammar" if certificate.grouped
                  else "scc-residual-finite-shift-grammar"),
        "cutoff": certificate.cutoff,
        "family_sha256": family_sha256,
        "representatives": len(words),
        "primitive_jumps": len(primitives),
        "overlap_edges": overlap_edge_count(certificate.cutoff),
        "radius": str(certificate.radius),
        "claimed_mu_upper": str(certificate.upper_bound),
        "max_jumps": certificate.max_jumps,
        "substitution_rounds": certificate.rounds,
        "bits": certificate.denominator.bits,
        "iterations": certificate.iterations,
        "denominator": _interval_record(certificate.denominator),
        "derivative_majorant": _interval_record(certificate.derivative_majorant),
        "global_row_norm_upper": str(certificate.global_row_norm_upper),
        "solves": solves,
    }
    if certificate.grouped:
        index = compact_overlap_index(certificate.cutoff)
        record.update(auxiliary_prefix_sums=index.auxiliary_size,
                      grouped_operator_edges=index.operator_edges,
                      overlap_groups=index.overlap_groups)
    return record


def verify_block_certificate_record(record: dict, *, progress=None) -> BlockGrowthCertificate:
    """Recompute every enclosure and residual; never trust stored bounds."""
    models = ("scc-residual-finite-shift-grammar", "scc-residual-grouped-finite-shift-grammar")
    if record.get("schema_version") != 1 or record.get("model") not in models:
        raise ValueError("unknown block certificate schema or model")
    certificate = certify_block_growth_bound(
        cutoff=record["cutoff"], radius=Fraction(record["radius"]),
        upper_bound=Fraction(record["claimed_mu_upper"]),
        max_jumps=record["max_jumps"], rounds=record["substitution_rounds"],
        bits=record["bits"], iterations=record["iterations"],
        grouped=record["model"] == models[1], progress=progress,
    )
    if block_certificate_record(certificate) != record:
        raise ValueError("stored certificate does not match recomputed block bounds")
    return certificate
