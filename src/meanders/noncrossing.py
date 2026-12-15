"""Noncrossing matchings, partitions, refinement, and meander enumeration.

Objects use zero-based labels. Enumeration preserves the recursive Catalan
order used by the research scripts; partition blocks and their elements are
sorted. Inputs to conversion and order predicates are assumed valid.
"""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from .connectivity import (
    Partition,
    PartitionPair,
    partition_pair_is_connected,
    permutation_cycles,
)


@lru_cache(maxsize=None)
def noncrossing_matchings(size: int) -> tuple[tuple[int, ...], ...]:
    """Return partner arrays for matchings of positions 0 through 2*size-1."""
    if size == 0:
        return ((),)

    matchings: list[tuple[int, ...]] = []
    for inside_size in range(size):
        partner_of_zero = 2 * inside_size + 1
        outside_size = size - inside_size - 1
        for inside in noncrossing_matchings(inside_size):
            for outside in noncrossing_matchings(outside_size):
                partner = [-1] * (2 * size)
                partner[0] = partner_of_zero
                partner[partner_of_zero] = 0
                for vertex, mate in enumerate(inside):
                    partner[vertex + 1] = mate + 1
                offset = partner_of_zero + 1
                for vertex, mate in enumerate(outside):
                    partner[vertex + offset] = mate + offset
                matchings.append(tuple(partner))
    return tuple(matchings)


def rank_parameter(matching: tuple[int, ...]) -> int:
    """Count arches whose smaller endpoint is odd in one-based indexing."""
    return sum(
        vertex % 2 == 0
        for vertex, mate in enumerate(matching)
        if vertex < mate
    )


def partition_from_matching(matching: tuple[int, ...]) -> Partition:
    """Invert the fattening map from noncrossing partitions to matchings."""
    size = len(matching) // 2
    assert len(matching) == 2 * size
    permutation = tuple(matching[2 * index + 1] // 2 for index in range(size))
    return tuple(
        sorted(tuple(sorted(cycle)) for cycle in permutation_cycles(permutation))
    )


@lru_cache(maxsize=None)
def noncrossing_partitions(size: int) -> tuple[Partition, ...]:
    """Return all noncrossing partitions through inverse fattening."""
    partitions = tuple(
        partition_from_matching(matching)
        for matching in noncrossing_matchings(size)
    )
    assert len(set(partitions)) == len(partitions)
    return partitions


def refines(fine: Partition, coarse: Partition) -> bool:
    """Return whether every fine block is contained in one coarse block."""
    coarse_owner = {
        element: index
        for index, block in enumerate(coarse)
        for element in block
    }
    return all(
        len({coarse_owner[element] for element in block}) == 1
        for block in fine
    )


def is_partition_cover(fine: Partition, coarse: Partition) -> bool:
    """Test a cover in the noncrossing-partition refinement order."""
    return len(fine) == len(coarse) + 1 and refines(fine, coarse)


@lru_cache(maxsize=None)
def meander_partition_pairs(size: int) -> tuple[PartitionPair, ...]:
    """Enumerate connected partition pairs, grouped by the turning identity."""
    partitions = noncrossing_partitions(size)
    by_block_count: dict[int, list[Partition]] = defaultdict(list)
    for partition in partitions:
        by_block_count[len(partition)].append(partition)
    return tuple(
        (upper, lower)
        for upper in partitions
        for lower in by_block_count[size + 1 - len(upper)]
        if partition_pair_is_connected(upper, lower, size)
    )
