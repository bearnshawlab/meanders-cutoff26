"""Four-letter sweep encoding of pairs of noncrossing matchings.

The left stack represents the upper matching after rotating the river.
U opens on both sides, D closes on both, R closes left and opens right,
and L opens left and closes right. Each letter represents one crossing.
"""

from __future__ import annotations

from .connectivity import Matching


def matching_pair_word(upper: Matching, lower: Matching) -> str:
    """Encode valid equally sized noncrossing matchings, including empty ones."""
    if len(upper) != len(lower):
        raise ValueError("matchings must have the same size")
    alphabet = {(True, True): "U", (False, False): "D",
                (False, True): "R", (True, False): "L"}
    return "".join(alphabet[vertex < first, vertex < second]
                   for vertex, (first, second) in enumerate(zip(upper, lower)))


def matchings_from_word(word: str) -> tuple[Matching, Matching]:
    """Decode a balanced legal sweep word; reject stack underflow or leftovers.

    Multiple closed components are allowed. Connectivity is a separate test.
    """
    if any(letter not in "UDRL" for letter in word):
        raise ValueError("sweep words use only U, D, R, and L")
    matchings = []
    for opening_letters in ("UL", "UR"):
        matching = [-1] * len(word)
        stack = []
        for vertex, letter in enumerate(word):
            if letter in opening_letters:
                stack.append(vertex)
            else:
                if not stack:
                    raise ValueError("sweep word closes an empty side")
                previous = stack.pop()
                matching[previous], matching[vertex] = vertex, previous
        if stack:
            raise ValueError("sweep word leaves unmatched endpoints")
        matchings.append(tuple(matching))
    return tuple(matchings)
