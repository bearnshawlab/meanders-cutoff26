"""Connectivity of meandric systems and partition incidence graphs.

Inputs are valid zero-based permutations, perfect-matching partner arrays,
or partitions of range(size) with increasing nonempty blocks. No full input
validation is performed. Incidence components and meandric components are
different notions in general. Empty systems have no components.
"""

from __future__ import annotations

Partition = tuple[tuple[int, ...], ...]
PartitionPair = tuple[Partition, Partition]
Matching = tuple[int, ...]
Permutation = tuple[int, ...]


def permutation_cycles(permutation: Permutation) -> tuple[tuple[int, ...], ...]:
    """Return cycles in traversal order, each starting at its least element."""
    seen = [False] * len(permutation)
    cycles = []
    for start in range(len(permutation)):
        if seen[start]:
            continue
        cycle = []
        current = start
        while not seen[current]:
            seen[current] = True
            cycle.append(current)
            current = permutation[current]
        cycles.append(tuple(cycle))
    return tuple(cycles)


def cycle_lengths(permutation: Permutation) -> tuple[int, ...]:
    """Return cycle lengths in increasing order of cycle minimum."""
    return tuple(map(len, permutation_cycles(permutation)))


def inverse_permutation(permutation: Permutation) -> Permutation:
    inverse = [0] * len(permutation)
    for element, image in enumerate(permutation):
        inverse[image] = element
    return tuple(inverse)


def relative_permutation(upper: Permutation, lower: Permutation) -> Permutation:
    """Return lower^{-1} composed with upper (apply upper first).

    upper composed with lower^{-1} is conjugate, but has different labels.
    """
    inverse = inverse_permutation(lower)
    return tuple(inverse[image] for image in upper)


def relative_permutation_on_domain(
    first: tuple[int, ...], second: tuple[int, ...]
) -> Permutation:
    """Return first^{-1} second on positions in a common ordered domain.

    Inputs list images of two bijections onto the same target set, whose
    labels need not be consecutive. The output uses domain positions.
    """
    inverse = {image: index for index, image in enumerate(first)}
    return tuple(inverse[image] for image in second)


def partition_permutation(partition: Partition, size: int) -> Permutation:
    """Return the increasing cyclic permutation associated with a partition."""
    permutation = list(range(size))
    for block in partition:
        for left, right in zip(block, block[1:] + block[:1]):
            permutation[left] = right
    return tuple(permutation)


def partition_pair_is_connected(
    upper: Partition, lower: Partition, size: int
) -> bool:
    """Test one meandric loop via the partition successor permutations."""
    relative = relative_permutation(
        partition_permutation(upper, size), partition_permutation(lower, size)
    )
    return len(permutation_cycles(relative)) == 1


def meandric_component_labels(upper: Matching, lower: Matching) -> tuple[int, ...]:
    """Label endpoints by loop, numbering loops by their least endpoint.

    This matching-edge traversal is independent of the permutation algorithm.
    Empty input returns an empty tuple.
    """
    labels = [-1] * len(upper)
    components = 0
    for start in range(len(upper)):
        if labels[start] >= 0:
            continue
        labels[start] = components
        frontier = [start]
        while frontier:
            vertex = frontier.pop()
            for neighbor in (upper[vertex], lower[vertex]):
                if labels[neighbor] < 0:
                    labels[neighbor] = components
                    frontier.append(neighbor)
        components += 1
    return tuple(labels)


def meandric_component_count(upper: Matching, lower: Matching) -> int:
    """Count components by traversing matching edges, independently of cycles."""
    return max(meandric_component_labels(upper, lower), default=-1) + 1


def matching_pair_is_connected(upper: Matching, lower: Matching) -> bool:
    """Return whether the union of matching edges has exactly one component."""
    return meandric_component_count(upper, lower) == 1


def incidence_components(
    upper: Partition, lower: Partition, size: int
) -> tuple[int, ...]:
    """Label block vertices: upper blocks first, then lower blocks.

    Component identifiers follow the first block vertex encountered. These
    are incidence-graph components, not meandric loop components.
    """
    upper_owner = {element: i for i, block in enumerate(upper) for element in block}
    lower_owner = {element: i for i, block in enumerate(lower) for element in block}
    offset = len(upper)
    adjacency = [set() for _ in range(offset + len(lower))]
    for element in range(size):
        left, right = upper_owner[element], offset + lower_owner[element]
        adjacency[left].add(right)
        adjacency[right].add(left)
    components = [-1] * len(adjacency)
    component = 0
    for start in range(len(adjacency)):
        if components[start] >= 0:
            continue
        components[start] = component
        frontier = [start]
        while frontier:
            vertex = frontier.pop()
            for neighbor in adjacency[vertex]:
                if components[neighbor] < 0:
                    components[neighbor] = component
                    frontier.append(neighbor)
        component += 1
    return tuple(components)


def incidence_component_signature(
    upper: Partition, lower: Partition, size: int
) -> tuple[tuple[int, ...], ...]:
    """Return sorted groups of edge labels in each incidence component."""
    labels = incidence_components(upper, lower, size)
    groups: dict[int, list[int]] = {}
    for index, block in enumerate(upper):
        groups.setdefault(labels[index], []).extend(block)
    return tuple(sorted(tuple(sorted(group)) for group in groups.values()))
