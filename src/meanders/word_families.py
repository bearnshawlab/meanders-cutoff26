"""Independent graph-based validation of compressed forbidden-word families.

This oracle literally traverses the swept graph. It does not use the
external generator's rollback union-find or the numerical cluster equations.
Completeness is not required for an upper bound, but validity of every
supplied forbidden representative and primitive shift is required.
"""

from functools import lru_cache


@lru_cache(maxsize=100000)
def graph_effect(word):
    """Return (shift displacement or None, closure positions, closes first U)."""
    if any(letter not in "UDRL" for letter in word):
        raise ValueError("sweep words use only U, D, R, and L")
    depth = len(word) + 1
    left, right = list(reversed(range(depth))), list(reversed(range(depth, 2 * depth)))
    adjacency = [[] for _ in range(2 * depth + len(word))]
    closures = []
    closes_first = False

    def component(vertex):
        reached, pending = {vertex}, [vertex]
        while pending:
            for neighbor in adjacency[pending.pop()]:
                if neighbor not in reached:
                    reached.add(neighbor)
                    pending.append(neighbor)
        return reached

    def edge(first, second):
        adjacency[first].append(second)
        adjacency[second].append(first)

    for position, letter in enumerate(word):
        vertex = 2 * depth + position
        if letter == "U":
            left.append(vertex)
            right.append(vertex)
        elif letter == "R":
            edge(left.pop(), vertex)
            right.append(vertex)
        elif letter == "L":
            edge(right.pop(), vertex)
            left.append(vertex)
        else:
            first, second = left.pop(), right.pop()
            reached = component(first)
            if second in reached:
                closures.append(position)
                closes_first = 2 * depth in reached
            edge(first, vertex)
            edge(second, vertex)
    displacement = depth - len(left)
    expected_left = list(reversed(range(depth)))
    expected_right = list(reversed(range(depth, 2 * depth)))
    for _ in range(abs(displacement)):
        if displacement > 0:
            expected_right.append(expected_left.pop())
        else:
            expected_left.append(expected_right.pop())
    owners = []
    for vertex in left + right:
        external = [v for v in component(vertex) if v < 2 * depth]
        owners.append(external[0] if len(external) == 1 else None)
    shift = (not closures and owners == expected_left + expected_right
             and len(left) == len(expected_left) and len(right) == len(expected_right))
    return displacement if shift else None, tuple(closures), closes_first


def minimal_submeander(word):
    _, closures, closes_first = graph_effect(word)
    return (word.startswith("U") and word.endswith("D")
            and closures == (len(word) - 1,) and closes_first)


def only_lateral_shift_factors(word):
    for left in range(len(word)):
        for right in range(left + 2, len(word) + 1):
            if left == 0 and right == len(word):
                continue
            factor = word[left:right]
            if set(factor) in ({"L"}, {"R"}):
                continue
            if graph_effect(factor)[0] is not None:
                return False
    return True


def audit_word_family(representatives, primitives, *, cutoff, progress=None):
    """Check every supplied word; do not assume completeness from a count."""
    representatives, primitives = tuple(representatives), tuple(primitives)
    reflection = str.maketrans("LR", "RL")
    primitive_set = set(primitives)
    if (not representatives or len(set(representatives)) != len(representatives)
            or len(primitive_set) != len(primitives)):
        raise ValueError("word families must be nonempty and distinct")
    if any((-d, word.translate(reflection)) not in primitive_set for d, word in primitives):
        raise ValueError("primitive family must be reflection-closed")
    for number, word in enumerate(representatives, 1):
        if (len(word) > cutoff or not minimal_submeander(word)
                or not only_lateral_shift_factors(word)):
            raise ValueError(f"invalid standard forbidden representative: {word}")
        if number % 2000 == 0:
            graph_effect.cache_clear()
        if progress is not None and (number % 2000 == 0 or number == len(representatives)):
            progress("representatives", number, len(representatives))
    for number, (displacement, word) in enumerate(primitives, 1):
        if (not word.startswith("U") or not word.endswith("D") or len(word) > cutoff
                or graph_effect(word)[0] != displacement
                or any(graph_effect(word[:end])[0] is not None for end in range(1, len(word)))
                or not only_lateral_shift_factors(word)):
            raise ValueError(f"invalid primitive shift: {(displacement, word)}")
        if progress is not None and (number % 2000 == 0 or number == len(primitives)):
            progress("primitives", number, len(primitives))
    graph_effect.cache_clear()
    return {"representatives": len(representatives), "primitive_jumps": len(primitives)}
