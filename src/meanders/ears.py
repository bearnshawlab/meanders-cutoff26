"""Canonical leftmost-lower-ear generation of connected meanders.

Matchings are valid noncrossing partner arrays with zero-based labels. Unless
noted otherwise, pairs are connected and nonempty. No full input validation is
performed. The exact counting state keeps the full upper matching and only the
initial ascent length of the lower matching; it is not a finite-state model.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping

from .connectivity import Matching


Arch = tuple[int, int]
Meander = tuple[Matching, Matching]
EarState = tuple[Matching, int]
INITIAL_EAR_STATE: EarState = ((1, 0), 1)


def initial_ascent(matching: Matching) -> int:
    """Return the first closing endpoint, or the lower Dyck initial height."""
    if not matching:
        raise ValueError("an empty matching has no ear")
    return next(vertex for vertex, mate in enumerate(matching) if mate < vertex)


def visible_upper_arches(upper: Matching) -> tuple[tuple[Arch, ...], ...]:
    """List arches incident with each gap's face, in opening-endpoint order.

    The face walk follows the dual plane tree of the upper matching. Gaps run
    from zero through len(upper), including both exterior gaps. Empty input
    gives one gap with no incident arches.
    """
    incident: list[list[Arch]] = [[]]
    stack = [0]
    gap_faces = [0]
    for vertex, mate in enumerate(upper):
        if vertex < mate:
            arch = (vertex, mate)
            incident[stack[-1]].append(arch)
            stack.append(len(incident))
            incident.append([arch])
        else:
            stack.pop()
        gap_faces.append(stack[-1])
    faces = tuple(tuple(arches) for arches in incident)
    return tuple(faces[face] for face in gap_faces)


def _insert_upper(upper: Matching, gap: int, arch: Arch) -> Matching:
    """Splice a visible arch through the two new endpoints at gap."""
    left, right = arch
    result = [-1] * (len(upper) + 2)
    for vertex, mate in enumerate(upper):
        if vertex not in arch:
            result[vertex + 2 * (vertex >= gap)] = mate + 2 * (mate >= gap)
    # Inside the arch, the two pieces become disjoint. Outside it, they nest.
    first, second = (gap, gap + 1) if left < gap <= right else (gap + 1, gap)
    shifted_left = left + 2 * (left >= gap)
    shifted_right = right + 2 * (right >= gap)
    result[shifted_left], result[first] = first, shifted_left
    result[shifted_right], result[second] = second, shifted_right
    return tuple(result)


def upper_ear_insertions(upper: Matching, height: int) -> Iterator[tuple[int, Matching]]:
    """Yield (gap, new upper) for every canonical choice, with multiplicity.

    Each incident arch at each gap from zero through height gives one choice.
    A lower matching with initial ascent height has new initial ascent gap+1.
    """
    if not 1 <= height <= len(upper) // 2:
        raise ValueError("height must lie between one and the matching order")
    visible = visible_upper_arches(upper)
    for gap in range(height + 1):
        for arch in visible[gap]:
            yield gap, _insert_upper(upper, gap, arch)


def _insert_lower(lower: Matching, gap: int) -> Matching:
    result = [-1] * (len(lower) + 2)
    for vertex, mate in enumerate(lower):
        result[vertex + 2 * (vertex >= gap)] = mate + 2 * (mate >= gap)
    result[gap], result[gap + 1] = gap + 1, gap
    return tuple(result)


def canonical_children(upper: Matching, lower: Matching) -> Iterator[Meander]:
    """Generate each child once, with the inserted ear leftmost below."""
    for gap, new_upper in upper_ear_insertions(upper, initial_ascent(lower)):
        yield new_upper, _insert_lower(lower, gap)


def canonical_parent(upper: Matching, lower: Matching) -> Meander:
    """Delete the leftmost lower ear and splice its incident upper arches.

    The root of order one has no parent. A shared upper/lower ear at a larger
    order is rejected: it is a separate component, outside this API's domain.
    """
    if len(lower) <= 2:
        raise ValueError("the order-one root has no parent")
    left = initial_ascent(lower) - 1
    right = left + 1
    first, second = upper[left], upper[right]
    if first == right:
        raise ValueError("a shared ear is disconnected from the remaining points")
    new_upper = []
    new_lower = []
    for vertex in range(len(lower)):
        if vertex in (left, right):
            continue
        mate = second if vertex == first else first if vertex == second else upper[vertex]
        new_upper.append(mate - 2 * (mate > right))
        mate = lower[vertex]
        new_lower.append(mate - 2 * (mate > right))
    return tuple(new_upper), tuple(new_lower)


def ear_state(upper: Matching, lower: Matching) -> EarState:
    """Forget the lower matching except for its initial ascent length."""
    return upper, initial_ascent(lower)


def ear_state_children(state: EarState) -> Iterator[EarState]:
    """Exact child states; callers must retain transition multiplicities."""
    upper, height = state
    for gap, new_upper in upper_ear_insertions(upper, height):
        yield new_upper, gap + 1


def advance_ear_states(weights: Mapping[EarState, int]) -> dict[EarState, int]:
    """Aggregate the next counting layer without constructing lower matchings."""
    result: defaultdict[EarState, int] = defaultdict(int)
    for state, weight in weights.items():
        for child in ear_state_children(state):
            result[child] += weight
    return dict(result)
