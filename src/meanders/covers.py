"""Ordered meander cover graphs and optional local cut features."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import NamedTuple

from .connectivity import Partition, PartitionPair, incidence_components
from .noncrossing import (
    is_partition_cover,
    meander_partition_pairs,
    noncrossing_partitions,
)


Edge = tuple[int, Partition, Partition]
CutFeature = tuple[int, int, int]


class CoverGraph(NamedTuple):
    """Sources, targets, and ordered target indices for each source."""

    sources: list[PartitionPair]
    targets: list[PartitionPair]
    adjacency: list[list[int]]


class FeaturedCoverGraph(NamedTuple):
    """Cover edges with aligned (split, merge, cut) product features."""

    size: int
    rank: int
    sources: list[PartitionPair]
    targets: list[PartitionPair]
    adjacency: list[list[Edge]]
    features: list[list[CutFeature]]


def paired_cover_separates(
    upper: Partition,
    lower: Partition,
    next_upper: Partition,
    next_lower: Partition,
    size: int,
) -> bool:
    """Test the incidence-tree separation criterion for a paired cover."""
    assert is_partition_cover(next_upper, upper)
    assert is_partition_cover(lower, next_lower)

    next_lower_owner = {
        element: index
        for index, block in enumerate(next_lower)
        for element in block
    }
    merged_groups: dict[int, list[int]] = defaultdict(list)
    for index, block in enumerate(lower):
        merged_groups[next_lower_owner[block[0]]].append(index)
    merged = [group for group in merged_groups.values() if len(group) > 1]
    assert len(merged) == 1 and len(merged[0]) == 2

    components = incidence_components(next_upper, lower, size)
    assert len(set(components)) == 2
    lower_offset = len(next_upper)
    first, second = merged[0]
    return components[lower_offset + first] != components[lower_offset + second]


def build_cover_graph(
    size: int,
    rank: int,
    *,
    verify_separation_criterion: bool = False,
) -> CoverGraph:
    """Build ordered cover adjacency, optionally auditing every candidate.

    Vertices follow meander enumeration order. Neighbors follow upper splits
    then lower merges, each in noncrossing partition enumeration order.
    Returned lists are fresh and are not cached.
    """
    if size < 1 or not 0 <= rank < size:
        raise ValueError("require size >= 1 and 0 <= rank < size")
    partitions = noncrossing_partitions(size)
    by_block_count: dict[int, list[Partition]] = defaultdict(list)
    for partition in partitions:
        by_block_count[len(partition)].append(partition)

    meanders = meander_partition_pairs(size)
    meander_set = set(meanders)
    sources = [pair for pair in meanders if len(pair[0]) == rank + 1]
    targets = [pair for pair in meanders if len(pair[0]) == rank + 2]
    target_index = {pair: index for index, pair in enumerate(targets)}

    source_uppers = {upper for upper, _ in sources}
    source_lowers = {lower for _, lower in sources}
    finer_covers = {
        upper: tuple(
            candidate
            for candidate in by_block_count[len(upper) + 1]
            if is_partition_cover(candidate, upper)
        )
        for upper in source_uppers
    }
    coarser_covers = {
        lower: tuple(
            candidate
            for candidate in by_block_count[len(lower) - 1]
            if is_partition_cover(lower, candidate)
        )
        for lower in source_lowers
    }

    adjacency: list[list[int]] = []
    for upper, lower in sources:
        neighbors = []
        for next_upper in finer_covers[upper]:
            for next_lower in coarser_covers[lower]:
                candidate = (next_upper, next_lower)
                connected = candidate in meander_set
                if verify_separation_criterion:
                    assert paired_cover_separates(
                        upper, lower, next_upper, next_lower, size
                    ) == connected
                if connected:
                    neighbors.append(target_index[candidate])
        assert len(set(neighbors)) == len(neighbors)
        adjacency.append(neighbors)
    return CoverGraph(sources, targets, adjacency)


def build_featured_cover_graph(size: int, rank: int) -> FeaturedCoverGraph:
    """Build the same graph, adding cut features only for its accepted edges.

    An edge is (target index, next upper partition, next lower partition).
    Its feature is the product of upper child sizes, the product of lower
    parent sizes, and the product of component edge counts after the split.
    Neither the vertex order nor the neighbor order changes.
    """
    graph = build_cover_graph(size, rank)
    adjacency: list[list[Edge]] = []
    features: list[list[CutFeature]] = []
    for (upper, lower), neighbors in zip(graph.sources, graph.adjacency):
        upper_blocks, lower_blocks = set(upper), set(lower)
        split_cache: dict[Partition, tuple[int, int]] = {}
        merge_cache: dict[Partition, int] = {}
        source_edges: list[Edge] = []
        source_features: list[CutFeature] = []
        for target_index in neighbors:
            next_upper, next_lower = graph.targets[target_index]
            if next_upper not in split_cache:
                children = [
                    block for block in next_upper if block not in upper_blocks
                ]
                assert len(children) == 2
                split_product = len(children[0]) * len(children[1])
                components = incidence_components(next_upper, lower, size)
                component_ids = sorted(set(components))
                assert len(component_ids) == 2
                edge_counts: Counter[int] = Counter()
                for index, block in enumerate(next_upper):
                    edge_counts[components[index]] += len(block)
                cut_product = (
                    edge_counts[component_ids[0]] * edge_counts[component_ids[1]]
                )
                split_cache[next_upper] = split_product, cut_product
            if next_lower not in merge_cache:
                merged = [
                    block for block in next_lower if block not in lower_blocks
                ]
                assert len(merged) == 1
                merged_elements = set(merged[0])
                parents = [
                    block for block in lower if set(block) <= merged_elements
                ]
                assert len(parents) == 2
                merge_cache[next_lower] = len(parents[0]) * len(parents[1])
            split_product, cut_product = split_cache[next_upper]
            source_edges.append((target_index, next_upper, next_lower))
            source_features.append(
                (split_product, merge_cache[next_lower], cut_product)
            )
        adjacency.append(source_edges)
        features.append(source_features)
    return FeaturedCoverGraph(
        size, rank, graph.sources, graph.targets, adjacency, features
    )
