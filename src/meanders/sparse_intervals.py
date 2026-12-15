"""Immutable compact storage for sparse, exact dyadic interval arithmetic.

CSR indices and packed endpoints are backed by bytes, not writable arrays.
Coefficient views share the same sparsity structure. No floating-point
conversion, endpoint truncation, or matrix-entry aggregation is performed.
"""

from __future__ import annotations

from array import array
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from operator import index

from meanders.cluster_bounds import DyadicInterval


INDEX_MAX = (1 << (8 * array("I").itemsize)) - 1
OFFSET_MAX = (1 << (8 * array("Q").itemsize)) - 1


def check_sparse_capacity(size: int, *, coefficient_count: int = 0, edges: int = 0):
    """Reject unrepresentable dimensions before allocating packed structures."""
    for name, value, maximum in (("coordinates", size, INDEX_MAX + 1),
                                 ("coefficients", coefficient_count, INDEX_MAX + 1),
                                 ("edges", edges, OFFSET_MAX)):
        if type(value) is not int or value < 0:
            raise ValueError(f"invalid {name} count")
        if value > maximum:
            raise OverflowError(f"{name} exceed packed integer capacity: {value} > {maximum}")


def frozen_array(typecode: str, values: Iterable[int]) -> memoryview:
    """Copy integers into a read-only, bytes-backed native-width array."""
    return memoryview(array(typecode, values).tobytes()).cast(typecode)


def product_bounds(al: int, au: int, bl: int, bu: int, bits: int) -> tuple[int, int]:
    """Exactly the endpoints of an outward-rounded dyadic product."""
    if bl == bu:
        low, high = al * bl, au * bl
        if low > high:
            low, high = high, low
    else:
        products = al * bl, al * bu, au * bl, au * bu
        low, high = min(products), max(products)
    return low >> bits, -((-high) >> bits)


class PackedIntervals(Sequence[DyadicInterval]):
    """A lossless interval sequence using fixed-width signed integer bytes.

    The width is selected from the actual endpoints, not the precision:
    intervals larger than one and arbitrarily large integers are supported.
    Indexing materializes just one interval; slicing returns a tuple.
    """

    __slots__ = ("_data", "_bits", "_width", "_size")

    def __init__(self, lower: Sequence[int], upper: Sequence[int], bits: int):
        if not isinstance(bits, int) or bits < 1 or len(lower) != len(upper):
            raise ValueError("invalid packed interval shape or precision")
        largest = 0
        for lo, hi in zip(lower, upper):
            if not isinstance(lo, int) or not isinstance(hi, int) or lo > hi:
                raise ValueError("invalid packed interval endpoints")
            largest = max(largest, abs(lo).bit_length(), abs(hi).bit_length())
        width = (largest + 8) // 8
        data = bytearray(2 * width * len(lower))
        for i, (lo, hi) in enumerate(zip(lower, upper)):
            offset = 2 * width * i
            data[offset:offset + width] = lo.to_bytes(width, "little", signed=True)
            data[offset + width:offset + 2 * width] = hi.to_bytes(width, "little", signed=True)
        object.__setattr__(self, "_data", bytes(data))
        object.__setattr__(self, "_bits", bits)
        object.__setattr__(self, "_width", width)
        object.__setattr__(self, "_size", len(lower))

    def __setattr__(self, name, value):
        raise AttributeError("packed interval sequences are immutable")

    @property
    def bits(self):
        return self._bits

    @property
    def storage_bytes(self):
        return len(self._data)

    def storage_record(self):
        """Exact immutable endpoint bytes and portable layout metadata."""
        return self._data, {"bits": self.bits, "width": self._width, "size": len(self)}

    @classmethod
    def from_storage(cls, data: bytes, *, bits: int, width: int, size: int):
        """Restore checked little-endian signed endpoints without float conversion."""
        if (not isinstance(data, bytes) or any(type(v) is not int for v in (bits, width, size))
                or bits < 1 or width < 1 or size < 0 or len(data) != 2 * width * size):
            raise ValueError("invalid packed checkpoint layout")
        result = object.__new__(cls)
        for name, value in (("_data", data), ("_bits", bits), ("_width", width), ("_size", size)):
            object.__setattr__(result, name, value)
        for i in range(size):
            lo, hi = result.numerators(i)
            if lo > hi:
                raise ValueError("reversed packed checkpoint endpoints")
        return result

    def __len__(self):
        return self._size

    def numerators(self, position: int) -> tuple[int, int]:
        position = index(position)
        if position < 0:
            position += len(self)
        if not 0 <= position < len(self):
            raise IndexError("interval index out of range")
        offset, width = 2 * self._width * position, self._width
        return (int.from_bytes(self._data[offset:offset + width], "little", signed=True),
                int.from_bytes(self._data[offset + width:offset + 2 * width], "little", signed=True))

    def __getitem__(self, position):
        if isinstance(position, slice):
            return tuple(self[i] for i in range(*position.indices(len(self))))
        return DyadicInterval(*self.numerators(position), self.bits)


@dataclass(frozen=True, slots=True)
class SparseStructure:
    offsets: memoryview
    targets: memoryview
    coefficient_ids: memoryview

    def __post_init__(self):
        # Reject writable buffers, even a read-only view of a mutable array.
        for values, format_ in ((self.offsets, "Q"), (self.targets, "I"),
                                (self.coefficient_ids, "I")):
            if (not isinstance(values, memoryview) or not isinstance(values.obj, bytes)
                    or values.format != format_ or values.ndim != 1):
                raise ValueError("CSR indices must be immutable packed integer arrays")
        if (not len(self.offsets) or self.offsets[0] != 0
                or self.offsets[-1] != len(self.targets)
                or len(self.targets) != len(self.coefficient_ids)
                or any(a > b for a, b in zip(self.offsets, self.offsets[1:]))
                or any(target >= self.size for target in self.targets)):
            raise ValueError("invalid square CSR structure")

    @property
    def size(self):
        return len(self.offsets) - 1

    @classmethod
    def from_rows(cls, rows: Iterable[Iterable[tuple[int, int]]], size: int):
        check_sparse_capacity(size)
        offsets, targets, coefficients = array("Q", [0]), array("I"), array("I")
        for row in rows:
            for target, coefficient in row:
                if (not isinstance(target, int) or not 0 <= target < size
                        or not isinstance(coefficient, int) or coefficient < 0):
                    raise ValueError("invalid sparse target or coefficient index")
                if coefficient > INDEX_MAX:
                    raise OverflowError("coefficient index exceeds packed integer capacity")
                targets.append(target)
                coefficients.append(coefficient)
            if len(targets) > OFFSET_MAX:
                raise OverflowError("edge count exceeds packed integer capacity")
            offsets.append(len(targets))
        if len(offsets) != size + 1:
            raise ValueError("incorrect number of sparse rows")
        return cls(frozen_array("Q", offsets), frozen_array("I", targets),
                   frozen_array("I", coefficients))


@dataclass(frozen=True, slots=True)
class SparseIntervalMatrix:
    structure: SparseStructure
    coefficients: tuple[DyadicInterval, ...]
    bits: int

    def __post_init__(self):
        if (not isinstance(self.bits, int) or self.bits < 1
                or not isinstance(self.coefficients, tuple)
                or any(not isinstance(a, DyadicInterval) or a.bits != self.bits
                       for a in self.coefficients)
                or any(i >= len(self.coefficients) for i in self.structure.coefficient_ids)):
            raise ValueError("invalid interval coefficient pool or precision")

    def __len__(self):
        return self.structure.size

    def row(self, i: int):
        structure = self.structure
        for edge in range(structure.offsets[i], structure.offsets[i + 1]):
            yield structure.targets[edge], self.coefficients[structure.coefficient_ids[edge]]

    @classmethod
    def from_rows(cls, rows, *, bits: int):
        if isinstance(rows, cls):
            if rows.bits != bits:
                raise ValueError("matrix intervals must match RHS precision")
            return rows
        coefficients, identifiers = [], {}

        def indexed():
            for row in rows:
                converted = []
                for target, value in row:
                    if not isinstance(value, DyadicInterval) or value.bits != bits:
                        raise ValueError("matrix intervals must match RHS precision")
                    identifier = identifiers.get(value)
                    if identifier is None:
                        identifier = len(coefficients)
                        identifiers[value] = identifier
                        coefficients.append(value)
                    converted.append((target, identifier))
                yield converted

        structure = SparseStructure.from_rows(indexed(), len(rows))
        return cls(structure, tuple(coefficients), bits)

    def absolute(self):
        def magnitude(value):
            if value.lower >= 0:
                return value
            if value.upper <= 0:
                return -value
            return DyadicInterval(0, max(-value.lower, value.upper), self.bits)
        return SparseIntervalMatrix(self.structure, tuple(map(magnitude, self.coefficients)), self.bits)

    def maximum_absolute_row_sum(self) -> Fraction:
        magnitudes = tuple(max(abs(a.lower), abs(a.upper)) for a in self.coefficients)
        structure = self.structure
        return Fraction(max(sum(magnitudes[structure.coefficient_ids[edge]]
                                for edge in range(structure.offsets[i], structure.offsets[i + 1]))
                            for i in range(len(self))), 1 << self.bits)

    def apply(self, values: Sequence[DyadicInterval], *,
              base: Sequence[DyadicInterval]) -> PackedIntervals:
        """Enclose base + A*values, rounding each product before summation."""
        if (len(values) != len(self) or len(base) != len(self)
                or any(v.bits != self.bits for v in base)
                or (values.bits != self.bits if isinstance(values, PackedIntervals)
                    else any(v.bits != self.bits for v in values))):
            raise ValueError("incompatible matrix/vector dimensions or precision")
        numerators = (values.numerators if isinstance(values, PackedIntervals)
                      else lambda j: (values[j].lower, values[j].upper))
        lower, upper = [], []
        for i, initial in enumerate(base):
            lo, hi = initial.lower, initial.upper
            for j, coefficient in self.row(i):
                if coefficient.lower or coefficient.upper:
                    pl, pu = product_bounds(coefficient.lower, coefficient.upper,
                                            *numerators(j), self.bits)
                    lo, hi = lo + pl, hi + pu
            lower.append(lo)
            upper.append(hi)
        return PackedIntervals(lower, upper, self.bits)
