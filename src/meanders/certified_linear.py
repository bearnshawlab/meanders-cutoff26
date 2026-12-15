"""Sparse interval solves with reusable SCC-local weighted residual bounds.

For each diagonal block B, q = ||B||_w < 1 proves invertibility of I +/- B.
An arbitrary dyadic candidate with residual norm e is enclosed with error
e/(1-q). Candidate iteration is not itself a certificate. The immutable
prepared operator shares its graph, weights and norms across solves.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass
from fractions import Fraction
from math import lcm
from typing import Sequence

from meanders.cluster_bounds import DyadicInterval
from meanders.sparse_intervals import (
    PackedIntervals, SparseIntervalMatrix, SparseStructure, frozen_array, product_bounds,
)


SparseRows = Sequence[Sequence[tuple[int, DyadicInterval]]]


def _components(offsets, targets):
    """Iterative Kosaraju using packed forward/reverse adjacency and stacks."""
    size = len(offsets) - 1
    reverse_offsets = array("Q", [0]) * (size + 1)
    for target in targets:
        reverse_offsets[target + 1] += 1
    for i in range(size):
        reverse_offsets[i + 1] += reverse_offsets[i]
    cursor = array("Q", reverse_offsets)
    reverse_targets = array("I", [0]) * len(targets)
    for source in range(size):
        for edge in range(offsets[source], offsets[source + 1]):
            target = targets[edge]
            reverse_targets[cursor[target]] = source
            cursor[target] += 1
    del cursor
    visited, finished = bytearray(size), array("I")
    for root in range(size):
        if visited[root]:
            continue
        pending = array("q", [root])
        while pending:
            vertex = pending.pop()
            if vertex < 0:
                finished.append(~vertex)
            elif not visited[vertex]:
                visited[vertex] = 1
                pending.append(~vertex)
                for edge in range(offsets[vertex + 1] - 1, offsets[vertex] - 1, -1):
                    target = targets[edge]
                    if not visited[target]:
                        pending.append(target)
    visited, components = bytearray(size), []
    for root in reversed(finished):
        if visited[root]:
            continue
        component, pending = [], array("I", [root])
        visited[root] = 1
        while pending:
            vertex = pending.pop()
            component.append(vertex)
            for edge in range(reverse_offsets[vertex], reverse_offsets[vertex + 1]):
                target = reverse_targets[edge]
                if not visited[target]:
                    visited[target] = 1
                    pending.append(target)
        components.append(tuple(sorted(component)))
    return tuple(reversed(components))


def dependency_components(graph: Sequence[Sequence[int]]) -> tuple[tuple[int, ...], ...]:
    """Iterative Kosaraju decomposition, ordered with dependencies first."""
    offsets, targets = array("Q", [0]), array("I")
    for row in graph:
        for target in row:
            if not isinstance(target, int) or not 0 <= target < len(graph):
                raise ValueError("graph target is outside the vertex set")
            targets.append(target)
        offsets.append(len(targets))
    return _components(offsets, targets)


def absolute_upper(interval: DyadicInterval) -> Fraction:
    return Fraction(max(abs(interval.lower), abs(interval.upper)), 1 << interval.bits)


@dataclass(frozen=True, slots=True)
class BlockResidual:
    indices: tuple[int, ...]
    norm_upper: Fraction
    residual_upper: Fraction
    error_upper: Fraction
    iterations: int


@dataclass(frozen=True, slots=True)
class BlockSolution:
    values: Sequence[DyadicInterval]
    blocks: tuple[BlockResidual, ...]
    weights: tuple[Fraction, ...]
    operator_sign: int


@dataclass(frozen=True, slots=True)
class PreparedIntervalBlocks:
    """Analysis bound to one immutable operator and its absolute majorant.

    A caller cannot supply a different matrix to solve(): the cached norms
    always apply to the operator being solved. Absolute coefficients have
    the same support and absolute upper endpoints, so share this analysis.
    """

    matrix: SparseIntervalMatrix
    absolute_matrix: SparseIntervalMatrix
    internal: SparseStructure
    component_of: memoryview
    weights: tuple[Fraction, ...]
    blocks: tuple[BlockResidual, ...]

    def solve(self, rhs: Sequence[DyadicInterval], *, operator_sign: int = 1,
              absolute_operator: bool = False, iterations: int = 32) -> BlockSolution:
        if operator_sign not in (-1, 1):
            raise ValueError("operator sign must be -1 or 1")
        if not isinstance(iterations, int) or iterations < 0:
            raise ValueError("iterations must be a nonnegative integer")
        matrix = self.absolute_matrix if absolute_operator else self.matrix
        size, bits = len(matrix), matrix.bits
        if len(rhs) != size or (
                rhs.bits != bits if isinstance(rhs, PackedIntervals)
                else any(not isinstance(a, DyadicInterval) or a.bits != bits for a in rhs)):
            raise ValueError("RHS intervals must match matrix size and precision")
        rhs_endpoints = (rhs.numerators if isinstance(rhs, PackedIntervals)
                         else lambda i: (rhs[i].lower, rhs[i].upper))
        lower, upper = [0] * size, [0] * size
        proofs = []
        structure, internal = matrix.structure, self.internal
        coefficients = tuple((a.lower, a.upper) for a in matrix.coefficients)

        def point_product_sums(i, candidate):
            low, high = 0, 0
            for edge in range(internal.offsets[i], internal.offsets[i + 1]):
                al, au = coefficients[internal.coefficient_ids[edge]]
                point = candidate[internal.targets[edge]]
                pl, pu = product_bounds(al, au, point, point, bits)
                low, high = low + pl, high + pu
            return low, high

        for block_id, block in enumerate(self.blocks):
            component = block.indices
            reduced_lower, reduced_upper = [], []
            for i in component:
                lo, hi = rhs_endpoints(i)
                for edge in range(structure.offsets[i], structure.offsets[i + 1]):
                    j = structure.targets[edge]
                    al, au = coefficients[structure.coefficient_ids[edge]]
                    if (al or au) and self.component_of[j] != block_id:
                        if self.component_of[j] > block_id:
                            raise ArithmeticError("components are not in dependency order")
                        pl, pu = product_bounds(al, au, lower[j], upper[j], bits)
                        if operator_sign == 1:
                            lo, hi = lo - pu, hi - pl
                        else:
                            lo, hi = lo + pl, hi + pu
                reduced_lower.append(lo)
                reduced_upper.append(hi)
            if not block.norm_upper:
                for i, lo, hi in zip(component, reduced_lower, reduced_upper):
                    lower[i], upper[i] = lo, hi
                proofs.append(block)  # Share the direct-substitution proof.
                continue
            candidate = [0] * len(component)
            for _ in range(iterations):
                following = []
                for k, i in enumerate(component):
                    pl, pu = point_product_sums(i, candidate)
                    following.append((reduced_lower[k] + reduced_upper[k]
                                      - operator_sign * (pl + pu)) // 2)
                candidate = following
            residual = Fraction(0)
            for k, i in enumerate(component):
                pl, pu = point_product_sums(i, candidate)
                if operator_sign == 1:
                    lo, hi = reduced_lower[k] - candidate[k] - pu, reduced_upper[k] - candidate[k] - pl
                else:
                    lo, hi = reduced_lower[k] - candidate[k] + pl, reduced_upper[k] - candidate[k] + pu
                residual = max(residual, Fraction(max(abs(lo), abs(hi)), 1 << bits) / self.weights[i])
            error = residual / (1 - block.norm_upper)
            for k, i in enumerate(component):
                scaled = error * self.weights[i] * (1 << bits)
                outward = -((-scaled.numerator) // scaled.denominator)
                lower[i], upper[i] = candidate[k] - outward, candidate[k] + outward
            proofs.append(BlockResidual(component, block.norm_upper, residual, error, iterations))
        return BlockSolution(PackedIntervals(lower, upper, bits), tuple(proofs),
                             self.weights, operator_sign)


def prepare_interval_blocks(rows: SparseRows | SparseIntervalMatrix, *, bits: int | None = None,
                            weights: Sequence[int | Fraction] | None = None,
                            auto_weights: bool = False,
                            max_weight_iterations: int = 64) -> PreparedIntervalBlocks:
    """Analyze a square operator once, verifying all local contraction norms.

    By default use unit weights, as solve_interval_blocks historically did.
    Automatic weights use the same deterministic integer-grid search as the
    original verifier; each accepted candidate is checked exactly.
    """
    if not len(rows):
        raise ValueError("require a nonempty square system")
    if (not isinstance(max_weight_iterations, int) or max_weight_iterations < 1
            or (auto_weights and weights is not None)):
        raise ValueError("invalid weight search options")
    if bits is None:
        bits = (rows.bits if isinstance(rows, SparseIntervalMatrix)
                else next((a.bits for row in rows for _, a in row
                           if isinstance(a, DyadicInterval)), 160))
    matrix = SparseIntervalMatrix.from_rows(rows, bits=bits)
    structure, size = matrix.structure, len(matrix)
    magnitudes = tuple(max(abs(a.lower), abs(a.upper)) for a in matrix.coefficients)
    offsets, targets = array("Q", [0]), array("I")
    for i in range(size):
        targets.extend(sorted({structure.targets[edge]
                               for edge in range(structure.offsets[i], structure.offsets[i + 1])
                               if magnitudes[structure.coefficient_ids[edge]]}))
        offsets.append(len(targets))
    components = _components(offsets, targets)
    del offsets, targets
    component_of, local_index = array("I", [0]) * size, array("I", [0]) * size
    for block_id, component in enumerate(components):
        for k, i in enumerate(component):
            component_of[i], local_index[i] = block_id, k

    def internal_rows():
        for i in range(size):
            yield ((local_index[structure.targets[edge]], structure.coefficient_ids[edge])
                   for edge in range(structure.offsets[i], structure.offsets[i + 1])
                   if component_of[i] == component_of[structure.targets[edge]]
                   and magnitudes[structure.coefficient_ids[edge]])

    internal = SparseStructure.from_rows(internal_rows(), size)
    del local_index
    if weights is None:
        selected = [Fraction(1)] * size
    elif (len(weights) != size
          or any(not isinstance(w, (int, Fraction)) or w <= 0 for w in weights)):
        raise ValueError("weights must be positive exact numbers, one per vertex")
    else:
        selected = [w if isinstance(w, Fraction) else Fraction(w) for w in weights]
    scale, grid = 1 << bits, 1 << 12

    def products(component, candidate):
        return [sum(magnitudes[internal.coefficient_ids[edge]] * candidate[internal.targets[edge]]
                    for edge in range(internal.offsets[i], internal.offsets[i + 1]))
                for i in component]

    zero, proofs = Fraction(0), []
    for component in components:
        if all(internal.offsets[i] == internal.offsets[i + 1] for i in component):
            proofs.append(BlockResidual(component, zero, zero, zero, 0))
            continue
        if auto_weights and any(value >= scale for value in products(component, [1] * len(component))):
            candidate = [grid] * len(component)
            for _ in range(max_weight_iterations):
                multiplied = products(component, candidate)
                if all(8 * value <= 7 * scale * weight for value, weight in zip(multiplied, candidate)):
                    for i, value in zip(component, candidate):
                        selected[i] = Fraction(value, grid)
                    break
                candidate = [grid - ((-4 * value) // (3 * scale)) for value in multiplied]
            else:
                raise ArithmeticError(f"no verified weights found for block of size {len(component)}")
        denominator = lcm(*(selected[i].denominator for i in component))
        integers = [selected[i].numerator * (denominator // selected[i].denominator) for i in component]
        norm = max(Fraction(value, scale * weight)
                   for value, weight in zip(products(component, integers), integers))
        if norm >= 1:
            raise ArithmeticError(f"block of size {len(component)} has no contraction certificate: norm >= 1")
        proofs.append(BlockResidual(component, norm, zero, zero, 0))
    return PreparedIntervalBlocks(matrix, matrix.absolute(), internal, frozen_array("I", component_of),
                                  tuple(selected), tuple(proofs))


def contraction_weights(rows: SparseRows | SparseIntervalMatrix, *,
                        max_iterations: int = 64) -> tuple[Fraction, ...]:
    """Find positive rational SCC weights and verify their contraction."""
    return prepare_interval_blocks(rows, auto_weights=True,
                                   max_weight_iterations=max_iterations).weights


def solve_interval_blocks(rows: SparseRows | SparseIntervalMatrix,
                          rhs: Sequence[DyadicInterval], *, operator_sign: int = 1,
                          iterations: int = 32,
                          weights: Sequence[int | Fraction] | None = None) -> BlockSolution:
    """Enclose (I + operator_sign*A)x = rhs using local residual bounds.

    Zero iterations is valid: the residual bound, not convergence, is the
    certificate. For repeated solves use prepare_interval_blocks().solve().
    """
    if not rhs or len(rows) != len(rhs) or not isinstance(rhs[0], DyadicInterval):
        raise ValueError("require a nonempty square interval system")
    plan = prepare_interval_blocks(rows, bits=rhs[0].bits, weights=weights)
    return plan.solve(rhs, operator_sign=operator_sign, iterations=iterations)
