"""Compact overlap incidence for the certified word-avoidance operator.

A proper-prefix target set is a contiguous range of lexicographically
ordered words. Find only suffixes with a nonempty such range, then stream
the two factors W,T into one CSR structure. Neither all proper suffixes
nor pairwise overlaps are retained.
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from functools import lru_cache

from meanders.cluster_bounds import compressed_word_descriptor, representative_family
from meanders.sparse_intervals import SparseStructure, check_sparse_capacity


def weight_descriptor(word: str, *, overlap_prefix: bool = False):
    """Reflection-symmetric descriptor, preserving multiplication order."""
    fixed, gaps = compressed_word_descriptor(word, overlap_prefix=overlap_prefix)
    return fixed, tuple(abs(gap) for gap in gaps)


@dataclass(frozen=True, slots=True)
class OverlapIndex:
    structure: SparseStructure
    descriptors: tuple[tuple[int, tuple[int, ...]], ...]
    original_size: int
    auxiliary_size: int
    pairwise_edges: int

    @property
    def overlap_groups(self):
        return self.structure.offsets[self.original_size]

    @property
    def operator_edges(self):
        return len(self.structure.targets)


@lru_cache(maxsize=None)
def compact_overlap_index(cutoff: int = 6) -> OverlapIndex:
    words = representative_family(cutoff)
    check_sparse_capacity(len(words))
    order = sorted(range(len(words)), key=words.__getitem__)
    sorted_words = [words[i] for i in order]
    ranges = {}
    initial_letters = {word[0] for word in words}
    for word in words:
        for cut in range(1, len(word)):
            if word[cut] not in initial_letters:
                continue
            suffix = word[cut:]
            if suffix in ranges:
                continue
            # Exclude an exact word: the target prefix must be proper.
            start = bisect_right(sorted_words, suffix)
            successor = suffix[:-1] + chr(ord(suffix[-1]) + 1)
            end = bisect_left(sorted_words, successor)
            if start < end:
                ranges[suffix] = (start, end)
    names = sorted(ranges)
    check_sparse_capacity(len(words) + len(names))
    group_ids = {name: group for group, name in enumerate(names)}
    descriptors, descriptor_ids = [], {}
    pairwise_edges = 0

    def rows():
        nonlocal pairwise_edges
        for word in words:
            row = []
            for cut in range(1, len(word)):
                suffix = word[cut:]
                group = group_ids.get(suffix)
                if group is None:
                    continue
                descriptor = weight_descriptor(word[:cut], overlap_prefix=True)
                identifier = descriptor_ids.get(descriptor)
                if identifier is None:
                    identifier = len(descriptors)
                    descriptor_ids[descriptor] = identifier
                    descriptors.append(descriptor)
                row.append((len(words) + group, identifier))
                start, end = ranges[suffix]
                pairwise_edges += end - start
            yield row
        # The final coefficient is the constant -1 of the -T factor.
        incidence_coefficient = len(descriptors)
        for name in names:
            start, end = ranges[name]
            yield ((order[position], incidence_coefficient) for position in range(start, end))

    structure = SparseStructure.from_rows(rows(), len(words) + len(names))
    return OverlapIndex(structure, tuple(descriptors), len(words), len(names), pairwise_edges)
