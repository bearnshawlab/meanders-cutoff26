"""Deterministic component merging with a bounded reconstruction code.

Inputs are valid noncrossing perfect-matching partner arrays on the same
zero-based endpoint set. No full input validation is performed. Surgery keeps
the lower matching fixed and changes two upper arches through a common face.
See docs/COMPONENT_MERGING_ASYMPTOTICS.md for the all-order proofs.
"""

from __future__ import annotations

from collections.abc import Iterator
from math import comb
from typing import NamedTuple

from .connectivity import Matching, meandric_component_labels
from .ears import Arch, visible_upper_arches


class ReconstructionCode(NamedTuple):
    """Deleted output arches and an induced matching on their sorted endpoints."""

    removed_arches: tuple[Arch, ...]
    replacement: Matching


def component_merging_path(upper: Matching, lower: Matching) -> Iterator[Matching]:
    """Yield the input upper and each subsequent upper, ending connected.

    A system with K loops takes exactly K-1 switches. Choose the first pair
    with different loop labels in lexicographically ordered face incidences.
    Nonempty, equally sized matchings are required; order never changes.
    """
    if not upper or len(upper) != len(lower):
        raise ValueError("merging requires nonempty matchings of the same size")
    current = upper
    yield current
    while True:
        labels = meandric_component_labels(current, lower)
        if max(labels) == 0:
            return
        chosen = None
        for face in sorted(set(visible_upper_arches(current))):
            first = face[0]
            for second in face[1:]:
                if labels[first[0]] != labels[second[0]]:
                    chosen = first, second
                    break
            if chosen is not None:
                break
        if chosen is None:
            raise RuntimeError("disconnected system has no mixed-color face")
        a, b, c, d = sorted(vertex for arch in chosen for vertex in arch)
        new_arches = ((a, d), (b, c)) if current[a] == b else ((a, b), (c, d))
        result = list(current)
        for left, right in new_arches:
            result[left], result[right] = right, left
        current = tuple(result)
        yield current


def merge_components(upper: Matching, lower: Matching) -> Matching:
    """Return the connected upper matching from the deterministic path."""
    result = upper
    for result in component_merging_path(upper, lower):
        pass
    return result


def encode_reconstruction(original: Matching, merged: Matching) -> ReconstructionCode:
    """Encode the original upper relative to the merged upper, without history.

    For j removed arches, the replacement is a noncrossing matching on 2*j
    relabeled endpoints. The encoding also works for any equally sized pair
    of noncrossing matchings, whether or not produced by component merging.
    """
    if len(original) != len(merged):
        raise ValueError("reconstruction requires matchings of the same size")
    removed = tuple(
        (vertex, mate) for vertex, mate in enumerate(merged)
        if vertex < mate and original[vertex] != mate
    )
    endpoints = sorted(vertex for arch in removed for vertex in arch)
    relabel = {vertex: index for index, vertex in enumerate(endpoints)}
    replacement = tuple(relabel[original[vertex]] for vertex in endpoints)
    return ReconstructionCode(removed, replacement)


def decode_reconstruction(merged: Matching, code: ReconstructionCode) -> Matching:
    """Recover the original from a valid code for this merged upper.

    Arbitrary codes need not give a noncrossing matching compatible with the
    unchanged arches; counting them all is an upper bound, not a bijection.
    """
    endpoints = sorted(vertex for arch in code.removed_arches for vertex in arch)
    result = list(merged)
    for index, vertex in enumerate(endpoints):
        result[vertex] = endpoints[code.replacement[index]]
    return tuple(result)


def merging_fiber_bound(order: int, changed_arches: int) -> int:
    """Bound preimages of one connected pair at a fixed upper edit distance."""
    if not 0 <= changed_arches <= order:
        raise ValueError("require 0 <= changed_arches <= order")
    j = changed_arches
    return comb(order, j) * (comb(2 * j, j) // (j + 1))


def component_comparison_factor(order: int, max_components: int) -> int:
    """Return the proved multiplier bounding B[n,k] by M[n]."""
    if not 1 <= max_components <= order:
        raise ValueError("require 1 <= max_components <= order")
    return sum(
        merging_fiber_bound(order, j)
        for j in range(min(order, 2 * max_components - 2) + 1)
    )
