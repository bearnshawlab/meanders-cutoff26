"""Validated word families and cutoff-six/eight symbolic certificates.

All enclosures use integer arithmetic on a dyadic grid. The finite shift
grammar has no infinite-substitution tail. Exact overlap elimination handles
the square-zero cutoff-six matrix and the symmetric cutoff-eight two-cycle.
This is a certification baseline, not an improvement on known growth bounds.
Larger families are packaged data. Reusable SCC and grouped certificates
live in growth_bounds.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
import json

from meanders.family_resources import open_family_resource


REPRESENTATIVES = ("UD", "ULLDRD", "ULURRD", "URRDLD", "URULLD")
PRIMITIVES = ((-1, "ULD"), (1, "URD"), (-2, "UULLDD"), (2, "UURRDD"))
REPRESENTATIVES_EIGHT = REPRESENTATIVES + (
    "ULLDLDRD", "ULLDURRD", "ULLLDDRD", "ULLLDRRD", "ULLURRRD",
    "ULURURRD", "ULUURRRD", "URRDRDLD", "URRDULLD", "URRRDDLD",
    "URRRDLLD", "URRULLLD", "URULULLD", "URUULLLD",
)
PRIMITIVES_EIGHT = PRIMITIVES + (
    (0, "ULLURRDD"), (0, "URRULLDD"), (0, "UULLDRRD"), (0, "UURRDLLD"),
)
REPRESENTATIVES_TEN = REPRESENTATIVES_EIGHT + (
    "ULLDLDLDRD", "ULLDLDURRD", "ULLDLLDDRD", "ULLDLLDRRD", "ULLDLURRRD",
    "ULLDRRRDLD", "ULLDRRULLD", "ULLDURURRD", "ULLDUURRRD", "ULLLDDLDRD",
    "ULLLDDURRD", "ULLLDLDDRD", "ULLLDLDRRD", "ULLLDRURRD", "ULLLDURRRD",
    "ULLLLDDDRD", "ULLLLDDRRD", "ULLLLDRDRD", "ULLLLDRRRD", "ULLLURRDDD",
    "ULLLURRDRD", "ULLLURRRRD", "ULLURRURRD", "ULLURURRRD", "ULLUURRDRD",
    "ULLUURRRRD", "ULULLDDDRD", "ULULLDDRRD", "ULULLDRRDD", "ULULLDRRRD",
    "ULULURRRDD", "ULULURRRRD", "ULURRRRDLD", "ULURRRULLD", "ULURURURRD",
    "ULURUURRRD", "ULUURRURRD", "ULUURURRRD", "ULUUURRDRD", "ULUUURRRRD",
    "URRDLLLDRD", "URRDLLURRD", "URRDRDRDLD", "URRDRDULLD", "URRDRRDDLD",
    "URRDRRDLLD", "URRDRULLLD", "URRDULULLD", "URRDUULLLD", "URRRDDRDLD",
    "URRRDDULLD", "URRRDLULLD", "URRRDRDDLD", "URRRDRDLLD", "URRRDULLLD",
    "URRRRDDDLD", "URRRRDDLLD", "URRRRDLDLD", "URRRRDLLLD", "URRRULLDDD",
    "URRRULLDLD", "URRRULLLLD", "URRULLULLD", "URRULULLLD", "URRUULLDLD",
    "URRUULLLLD", "URULLLLDRD", "URULLLURRD", "URULULULLD", "URULUULLLD",
    "URURRDDDLD", "URURRDDLLD", "URURRDLLDD", "URURRDLLLD", "URURULLLDD",
    "URURULLLLD", "URUULLULLD", "URUULULLLD", "URUUULLDLD", "URUUULLLLD",
    "UULLLDRDRD", "UULLURRDRD", "UURRRDLDLD", "UURRULLDLD", "UUULLDRRRD",
    "UUURRDLLLD",
)
PRIMITIVES_TEN = PRIMITIVES_EIGHT + (
    (1, "ULURRRDLD"), (-1, "URULLLDRD"),
    (-3, "UUULLLDDD"), (3, "UUURRRDDD"),
    (-2, "ULLURRDLLD"), (2, "ULUURRDRDD"),
    (2, "URRULLDRRD"), (-2, "URUULLDLDD"),
    (-2, "UULULLDDRD"), (2, "UULURRRDDD"),
    (-2, "UURULLLDDD"), (2, "UURURRDDLD"),
    (-2, "UUULLLDRDD"), (2, "UUURRRDLDD"),
)
CERTIFICATE_RADIUS = Fraction(27554061, 100000000)
CERTIFICATE_UPPER_BOUND = Fraction(13171304, 1000000)
CERTIFICATE_RADIUS_EIGHT = Fraction(27645809, 100000000)
CERTIFICATE_UPPER_BOUND_EIGHT = Fraction(13084026, 1000000)


@lru_cache(maxsize=None)
def _larger_family(cutoff: int) -> tuple[tuple[str, ...], tuple[tuple[int, str], ...]]:
    if cutoff not in (12, 14, 16, 18, 20, 22, 24, 26):
        raise ValueError("supported family cutoffs are 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, and 26")
    with open_family_resource(cutoff) as handle:
        record = json.load(handle)
    if record["cutoff"] != cutoff:
        raise ValueError("word-family cutoff does not match its resource")
    return tuple(record["representatives"]), tuple((d, word) for d, word in record["primitives"])


def representative_family(cutoff: int = 6) -> tuple[str, ...]:
    if cutoff == 6:
        return REPRESENTATIVES
    if cutoff == 8:
        return REPRESENTATIVES_EIGHT
    if cutoff == 10:
        return REPRESENTATIVES_TEN
    return _larger_family(cutoff)[0]


def primitive_family(cutoff: int = 6) -> tuple[tuple[int, str], ...]:
    if cutoff in (6, 8, 10):
        return {6: PRIMITIVES, 8: PRIMITIVES_EIGHT, 10: PRIMITIVES_TEN}[cutoff]
    return _larger_family(cutoff)[1]


@dataclass(frozen=True, slots=True)
class DyadicInterval:
    """Closed interval [lower/2**bits, upper/2**bits], with outward rounding."""

    lower: int
    upper: int
    bits: int = 160

    def __post_init__(self):
        if not all(isinstance(value, int) for value in (self.lower, self.upper, self.bits)):
            raise TypeError("dyadic endpoints and precision must be integers")
        if self.bits < 1 or self.lower > self.upper:
            raise ValueError("invalid dyadic interval")

    @classmethod
    def enclose(cls, number: int | Fraction, bits: int = 160) -> DyadicInterval:
        if not isinstance(number, (int, Fraction)):
            raise TypeError("only exact integers and fractions are accepted")
        value = Fraction(number) * (1 << bits)
        return cls(value.numerator // value.denominator,
                   -((-value.numerator) // value.denominator), bits)

    def _coerce(self, other: int | DyadicInterval) -> DyadicInterval:
        if isinstance(other, int):
            return self.enclose(other, self.bits)
        if not isinstance(other, DyadicInterval):
            raise TypeError("interval operations require integers or intervals")
        if self.bits != other.bits:
            raise ValueError("interval precisions must agree")
        return other

    def __add__(self, other: int | DyadicInterval) -> DyadicInterval:
        other = self._coerce(other)
        return DyadicInterval(self.lower + other.lower, self.upper + other.upper, self.bits)

    __radd__ = __add__

    def __neg__(self) -> DyadicInterval:
        return DyadicInterval(-self.upper, -self.lower, self.bits)

    def __sub__(self, other: int | DyadicInterval) -> DyadicInterval:
        return self + -self._coerce(other)

    def __rsub__(self, other: int | DyadicInterval) -> DyadicInterval:
        return self._coerce(other) - self

    def __mul__(self, other: int | DyadicInterval) -> DyadicInterval:
        if isinstance(other, int):
            lower, upper = self.lower * other, self.upper * other
            return DyadicInterval(min(lower, upper), max(lower, upper), self.bits)
        other = self._coerce(other)
        scale = 1 << self.bits
        if self.lower == self.upper and self.lower in (0, scale, -scale):
            return other * (self.lower // scale)
        if other.lower == other.upper:
            if other.lower in (0, scale, -scale):
                return self * (other.lower // scale)
            products = (self.lower * other.lower, self.upper * other.lower)
        else:
            products = (self.lower * other.lower, self.lower * other.upper,
                        self.upper * other.lower, self.upper * other.upper)
        return DyadicInterval(min(products) // scale,
                              -((-max(products)) // scale), self.bits)

    __rmul__ = __mul__

    def __pow__(self, exponent: int) -> DyadicInterval:
        if not isinstance(exponent, int) or exponent < 0:
            raise ValueError("exponent must be a nonnegative integer")
        result = self.enclose(1, self.bits)
        for _ in range(exponent):
            result = result * self
        return result

    def endpoints(self) -> tuple[Fraction, Fraction]:
        return Fraction(self.lower, 1 << self.bits), Fraction(self.upper, 1 << self.bits)


@dataclass(frozen=True, slots=True)
class Jet:
    """Enclosures of a polynomial and its derivative at one exact point."""

    value: DyadicInterval
    derivative: DyadicInterval

    def __post_init__(self):
        if self.value.bits != self.derivative.bits:
            raise ValueError("value and derivative precisions must agree")

    @classmethod
    def constant(cls, value: int, bits: int) -> Jet:
        return cls(DyadicInterval.enclose(value, bits), DyadicInterval.enclose(0, bits))

    def _coerce(self, other: int | Jet) -> Jet:
        if isinstance(other, int):
            return self.constant(other, self.value.bits)
        if not isinstance(other, Jet):
            raise TypeError("jet operations require integers or jets")
        return other

    def __add__(self, other: int | Jet) -> Jet:
        other = self._coerce(other)
        return Jet(self.value + other.value, self.derivative + other.derivative)

    __radd__ = __add__

    def __neg__(self) -> Jet:
        return Jet(-self.value, -self.derivative)

    def __sub__(self, other: int | Jet) -> Jet:
        return self + -self._coerce(other)

    def __rsub__(self, other: int | Jet) -> Jet:
        return self._coerce(other) - self

    def __mul__(self, other: int | Jet) -> Jet:
        other = self._coerce(other)
        return Jet(self.value * other.value,
                   self.derivative * other.value + self.value * other.derivative)

    __rmul__ = __mul__

    def __pow__(self, exponent: int) -> Jet:
        if not isinstance(exponent, int) or exponent < 0:
            raise ValueError("exponent must be a nonnegative integer")
        result = self.constant(1, self.value.bits)
        for _ in range(exponent):
            result = result * self
        return result


def _shift_sum(one_jump: Jet, two_jump: Jet, max_jumps: int,
               zero_jump: Jet | None = None) -> dict[int, Jet]:
    """Coefficients of sum_{m=0}^K (c+a(x+x^-1)+b(x^2+x^-2))^m.

    Reflection symmetry lets us store nonnegative displacements only.
    Every convolution coefficient is still an ordered-word multiplicity.
    """
    bits = one_jump.value.bits
    zero = Jet.constant(0, bits)
    current = {0: Jet.constant(1, bits)}
    total = dict(current)
    for step in range(1, max_jumps + 1):
        following = {}
        for displacement in range(2 * step + 1):
            coefficient = (
                (current.get(abs(displacement - 1), zero)
                 + current.get(displacement + 1, zero)) * one_jump
                + (current.get(abs(displacement - 2), zero)
                   + current.get(displacement + 2, zero)) * two_jump
            )
            if zero_jump is not None:
                coefficient = coefficient + current.get(displacement, zero) * zero_jump
            if coefficient.value.upper or coefficient.derivative.upper:
                following[displacement] = coefficient
                total[displacement] = total.get(displacement, zero) + coefficient
        current = following
    return total


def shift_weights(radius: Fraction, *, max_jumps: int = 50,
                  rounds: int = 20, bits: int = 160,
                  cutoff: int = 6) -> tuple[Jet, ...]:
    """Evaluate the finite shift grammar and its derivative.

    Base shifts concatenate at most max_jumps lateral letters. Each round
    substitutes the previous shifts into ULD, URD, UULLDD, and UURRDD, then
    concatenates at most max_jumps jumps. Cutoff eight also includes the four
    zero-displacement primitives. Missing displacements have weight 0.
    Return displacements 0..2 at cutoff six and 0..3 at cutoff eight.
    """
    if cutoff not in (6, 8):
        raise ValueError("this specialized shift evaluator supports only cutoffs six and eight")
    if not isinstance(radius, Fraction):
        raise TypeError("radius must be an exact Fraction")
    if not all(isinstance(value, int) for value in (max_jumps, rounds, bits)):
        raise TypeError("jump limit, rounds, and precision must be integers")
    if radius < 0 or max_jumps < 1 or rounds < 0 or bits < 1:
        raise ValueError("require nonnegative radius/rounds and positive jump limit/precision")
    t = Jet(DyadicInterval.enclose(radius, bits), DyadicInterval.enclose(1, bits))
    zero = Jet.constant(0, bits)
    shifts = _shift_sum(t, zero, max_jumps)
    for _ in range(rounds):
        s0, s1, s2 = (shifts.get(i, zero) for i in range(3))
        one_jump = t + t ** 2 * s1
        two_jump = t ** 4 * s0 ** 2 * s2
        zero_jump = 4 * t ** 4 * s0 * s2 ** 2 if cutoff == 8 else None
        shifts = _shift_sum(one_jump, two_jump, max_jumps, zero_jump)
    return tuple(shifts.get(i, zero) for i in range(3 if cutoff == 6 else 4))


@lru_cache(maxsize=None)
def representative_overlap_groups(cutoff: int = 6):
    """Factor overlap incidence through shared proper-prefix target sets.

    Return (target_groups, rows), where a row entry (group, prefix) means
    one overlap-prefix weight times the sum of coordinates in that group.
    This requires no expansion to all pairwise overlaps.
    """
    words = representative_family(cutoff)
    suffixes = {word[length:] for word in words for length in range(1, len(word))}
    prefixes = {}
    for j, word in enumerate(words):
        for length in range(1, len(word)):
            prefix = word[:length]
            if prefix in suffixes:
                prefixes.setdefault(prefix, []).append(j)
    names = tuple(sorted(prefixes))
    group_indices = {prefix: i for i, prefix in enumerate(names)}
    groups = tuple(tuple(prefixes[prefix]) for prefix in names)
    rows = tuple(tuple((group_indices[word[length:]], word[:length])
                       for length in range(1, len(word)) if word[length:] in prefixes)
                 for word in words)
    return groups, rows


def overlap_edge_count(cutoff: int = 6) -> int:
    # Lazy import keeps the explicit small overlap oracle independent of
    # the compact production representation without an import cycle.
    from meanders.overlap_index import compact_overlap_index
    return compact_overlap_index(cutoff).pairwise_edges


@lru_cache(maxsize=None)
def representative_overlaps(cutoff: int = 6) -> tuple[tuple[int, int, str], ...]:
    """Expand prefix-indexed overlaps in the original pairwise ordering."""
    groups, rows = representative_overlap_groups(cutoff)
    edges = []
    for i, row in enumerate(rows):
        expanded = [(j, prefix) for group, prefix in row for j in groups[group]]
        edges.extend((i, j, prefix) for j, prefix in
                     sorted(expanded, key=lambda pair: (pair[0], -len(pair[1]))))
    return tuple(edges)


def overlap_components(cutoff: int = 6) -> tuple[tuple[int, ...], ...]:
    """Strongly connected components, computed independently of elimination.

    Reachability closure is sufficient for the small fixed graphs here.
    The reusable solver uses a separate iterative SCC implementation.
    """
    size = len(representative_family(cutoff))
    reachable = [{i} for i in range(size)]
    for source, target, _ in representative_overlaps(cutoff):
        reachable[source].add(target)
    for via in range(size):
        for source in range(size):
            if via in reachable[source]:
                reachable[source].update(reachable[via])
    remaining = set(range(size))
    components = []
    while remaining:
        source = min(remaining)
        component = tuple(sorted(target for target in remaining
                                 if target in reachable[source] and source in reachable[target]))
        components.append(component)
        remaining.difference_update(component)
    return tuple(components)


# Sparse integer polynomials in (t, s0, s1, s2, s3). These small symbolic
# objects record exact elimination, before substituting the shift grammar.
Monomial = tuple[int, int, int, int, int]
Polynomial = dict[Monomial, int]
_UNIT: Monomial = (0, 0, 0, 0, 0)
_T: Monomial = (1, 0, 0, 0, 0)


def compressed_word_descriptor(word: str, *, overlap_prefix: bool = False) -> tuple[int, tuple[int, ...]]:
    """Fixed-letter count and signed gaps of a standard word or overlap prefix.

    A prefix includes its final shift slot, even when that slot is empty.
    A complete word has no shift slot after its last structural letter.
    """
    if not word or word[0] not in "UD" or any(letter not in "UDLR" for letter in word):
        raise ValueError("expected a nonempty standard word starting in U/D")
    form = word + "U" if overlap_prefix else word
    if form[-1] not in "UD":
        raise ValueError("a complete standard word must end in U/D")
    fixed_letters = sum(letter in "UD" for letter in word)
    gaps = []
    position = 1
    while position < len(form):
        start = position
        while form[position] in "LR":
            position += 1
        block = form[start:position]
        if len(set(block)) > 1:
            raise ValueError("standard lateral blocks must have a single direction")
        gaps.append(block.count("R") - block.count("L"))
        position += 1
    return fixed_letters, tuple(gaps)


def compressed_weight_monomial(word: str, *, overlap_prefix: bool = False) -> Monomial:
    """Specialized cutoff-eight weight in (t, s0, s1, s2, s3)."""
    fixed_letters, gaps = compressed_word_descriptor(word, overlap_prefix=overlap_prefix)
    powers = [fixed_letters, 0, 0, 0, 0]
    for gap in gaps:
        if abs(gap) > 3:
            raise ValueError("only shift displacements through three are supported")
        powers[abs(gap) + 1] += 1
    return tuple(powers)


def _poly_sum(*polynomials: Polynomial) -> Polynomial:
    result = {}
    for polynomial in polynomials:
        for powers, coefficient in polynomial.items():
            result[powers] = result.get(powers, 0) + coefficient
    return {powers: coefficient for powers, coefficient in result.items() if coefficient}


def _poly_scale(polynomial: Polynomial, scalar: int) -> Polynomial:
    return {powers: scalar * coefficient for powers, coefficient in polynomial.items()
            if scalar * coefficient}


def _poly_product(first: Polynomial, second: Polynomial) -> Polynomial:
    result = {}
    for a, ca in first.items():
        for b, cb in second.items():
            powers = tuple(x + y for x, y in zip(a, b))
            result[powers] = result.get(powers, 0) + ca * cb
    return {powers: coefficient for powers, coefficient in result.items() if coefficient}


@dataclass(frozen=True)
class ClusterElimination:
    """Exact x_i = numerators[i]/multiplier and F = numerator/multiplier."""

    multiplier: Polynomial
    numerators: tuple[Polynomial, ...]
    numerator: Polynomial
    cyclic_components: tuple[tuple[int, ...], ...]


def cutoff_eight_elimination() -> ClusterElimination:
    """Eliminate the symmetric two-cycle, then all remaining dependencies.

    Every row of (I+A)z = (1+q)b is checked as an integer polynomial identity.
    Since A(0)=0, the resulting rational functions are the unique formal
    cluster solution. The multiplier 1+q is positive on the positive axis.
    """
    words = representative_family(8)
    edges = representative_overlaps(8)
    cyclic = tuple(component for component in overlap_components(8)
                   if len(component) > 1 or any(i == j == component[0] for i, j, _ in edges))
    if cyclic != ((6, 13),):
        raise ArithmeticError("unexpected cutoff-eight cyclic components")
    rows = [[] for _ in words]
    for i, j, prefix in edges:
        rows[i].append((j, {compressed_weight_monomial(prefix, overlap_prefix=True): 1}))
    rhs = [{compressed_weight_monomial(word): 1} for word in words]
    cycle = cyclic[0]
    couplings, remainders = [], []
    for source, partner in (cycle, tuple(reversed(cycle))):
        coupling = _poly_sum(*(weight for target, weight in rows[source] if target == partner))
        outside = [(target, weight) for target, weight in rows[source] if target != partner]
        if any(rows[target] for target, _ in outside):
            raise ArithmeticError("cycle has a nonterminal outside dependency")
        remainder = _poly_sum(rhs[source], *(
            _poly_scale(_poly_product(weight, rhs[target]), -1) for target, weight in outside
        ))
        couplings.append(coupling)
        remainders.append(remainder)
    if couplings[0] != couplings[1] or remainders[0] != remainders[1]:
        raise ArithmeticError("two-cycle reflection symmetry failed")
    q = couplings[0]
    if q != {(2, 1, 0, 1, 0): 1}:
        raise ArithmeticError("unexpected cycle coupling")
    multiplier = _poly_sum({_UNIT: 1}, q)
    solved = {i: remainders[0] for i in cycle}
    active = set()

    def solve(i: int) -> Polynomial:
        if i not in solved:
            if i in active:
                raise ArithmeticError("unexpected residual dependency cycle")
            active.add(i)
            solved[i] = _poly_sum(_poly_product(multiplier, rhs[i]), *(
                _poly_scale(_poly_product(weight, solve(j)), -1) for j, weight in rows[i]
            ))
            active.remove(i)
        return solved[i]

    numerators = tuple(solve(i) for i in range(len(words)))
    for i, row in enumerate(rows):
        left = _poly_sum(numerators[i], *(
            _poly_product(weight, numerators[j]) for j, weight in row
        ))
        if left != _poly_product(multiplier, rhs[i]):
            raise ArithmeticError("symbolic cluster residual is nonzero")
    numerator = _poly_sum(_poly_product(multiplier, {_UNIT: 1, _T: -4}), *numerators)
    return ClusterElimination(multiplier, numerators, numerator, cyclic)


def _evaluate_polynomial(polynomial: Polynomial, variables: tuple[Jet, ...]) -> Jet:
    result = Jet.constant(0, variables[0].value.bits)
    for powers, coefficient in sorted(polynomial.items()):
        term = Jet.constant(coefficient, variables[0].value.bits)
        for variable, power in zip(variables, powers):
            term = term * variable ** power
        result = result + term
    return result


@dataclass(frozen=True, slots=True)
class GrowthCertificate:
    radius: Fraction
    upper_bound: Fraction
    max_jumps: int
    rounds: int
    denominator: DyadicInterval
    positive_derivative: DyadicInterval
    shifts: tuple[Jet, ...]
    cutoff: int = 6

    def verify(self) -> bool:
        """Check sufficient inequalities; evaluation provenance is checked separately."""
        derivative_upper = self.positive_derivative.endpoints()[1]
        return (self.radius > 0 and self.upper_bound * self.radius ** 2 >= 1
                and self.denominator.lower > 0 and derivative_upper < 4)


def certify_cutoff_six(*, radius: Fraction = CERTIFICATE_RADIUS,
                       upper_bound: Fraction = CERTIFICATE_UPPER_BOUND,
                       max_jumps: int = 50, rounds: int = 20,
                       bits: int = 160) -> GrowthCertificate:
    """Produce and check an upper bound from a positive denominator on [0,r].

    At cutoff six F=1-4t+G-N, where G=t^2*s0+4*t^3*s1*s2 and
    N=2*t^4*s1^2*s2 have nonnegative polynomial coefficients. Thus
    G'(r)<4 and F(r)>0 imply F(t)>0 throughout [0,r].
    """
    if not isinstance(upper_bound, Fraction):
        raise TypeError("upper bound must be an exact Fraction")
    overlaps = representative_overlaps()
    if overlaps != ((2, 3, "UL"), (4, 1, "UR")):
        raise ArithmeticError("unexpected cutoff-six overlap structure")
    # No overlap target is an overlap source: the overlap matrix squares to 0.
    if {target for _, target, _ in overlaps} & {source for source, _, _ in overlaps}:
        raise ArithmeticError("overlap matrix is not square-zero")
    shifts = shift_weights(radius, max_jumps=max_jumps, rounds=rounds, bits=bits)
    s0, s1, s2 = shifts
    t = Jet(DyadicInterval.enclose(radius, bits), DyadicInterval.enclose(1, bits))
    positive = t ** 2 * s0 + 4 * t ** 3 * s1 * s2
    negative = 2 * t ** 4 * s1 ** 2 * s2
    denominator = 1 - 4 * t + positive - negative
    certificate = GrowthCertificate(radius, upper_bound, max_jumps, rounds,
                                    denominator.value, positive.derivative, shifts)
    if not certificate.verify():
        raise ArithmeticError("insufficient enclosure: no growth bound certified")
    return certificate


def certify_cutoff_eight(*, radius: Fraction = CERTIFICATE_RADIUS_EIGHT,
                         upper_bound: Fraction = CERTIFICATE_UPPER_BOUND_EIGHT,
                         max_jumps: int = 50, rounds: int = 20,
                         bits: int = 160) -> GrowthCertificate:
    """Certify H(r)>0 and G'(r)<4 for H=(1+q)F=1-4t+G-N.

    The avoidance series is (1+q)/H, not 1/H. Its numerator is positive
    on the nonnegative axis, and exact polynomial elimination has no tail.
    """
    if not isinstance(upper_bound, Fraction):
        raise TypeError("upper bound must be an exact Fraction")
    elimination = cutoff_eight_elimination()
    polynomial = elimination.numerator
    if (polynomial.get(_UNIT) != 1 or polynomial.get(_T) != -4
            or any(powers[0] < 2 for powers in polynomial if powers not in (_UNIT, _T))):
        raise ArithmeticError("unexpected constant/linear numerator structure")
    shifts = shift_weights(radius, max_jumps=max_jumps, rounds=rounds, bits=bits, cutoff=8)
    t = Jet(DyadicInterval.enclose(radius, bits), DyadicInterval.enclose(1, bits))
    variables = (t, *shifts)
    denominator = _evaluate_polynomial(polynomial, variables)
    positive = _evaluate_polynomial({powers: coefficient for powers, coefficient in polynomial.items()
                                     if coefficient > 0 and powers != _UNIT}, variables)
    certificate = GrowthCertificate(radius, upper_bound, max_jumps, rounds,
                                    denominator.value, positive.derivative, shifts, cutoff=8)
    if not certificate.verify():
        raise ArithmeticError("insufficient enclosure: no growth bound certified")
    return certificate


def certificate_record(certificate: GrowthCertificate) -> dict:
    """Return the exact, JSON-compatible mathematical certificate fields."""
    if certificate.cutoff not in (6, 8):
        raise ValueError("this record format supports only the two symbolic certificates")
    record = {
        "schema_version": 1,
        "model": ("cutoff-six-finite-shift-grammar" if certificate.cutoff == 6
                  else "cutoff-eight-finite-shift-grammar"),
        "radius": str(certificate.radius),
        "claimed_mu_upper": str(certificate.upper_bound),
        "max_jumps": certificate.max_jumps,
        "substitution_rounds": certificate.rounds,
        "bits": certificate.denominator.bits,
        "denominator": {
            "lower_numerator": str(certificate.denominator.lower),
            "upper_numerator": str(certificate.denominator.upper),
        },
        "positive_derivative": {
            "lower_numerator": str(certificate.positive_derivative.lower),
            "upper_numerator": str(certificate.positive_derivative.upper),
        },
    }
    if certificate.cutoff == 8:
        elimination = cutoff_eight_elimination()
        record["overlap_elimination"] = {
            "representatives": len(REPRESENTATIVES_EIGHT),
            "overlap_edges": len(representative_overlaps(8)),
            "cyclic_components": [list(component) for component in elimination.cyclic_components],
            "variable_order": ["t", "s0", "s1", "s2", "s3"],
            "multiplier_terms": [
                {"powers": list(powers), "coefficient": coefficient}
                for powers, coefficient in sorted(elimination.multiplier.items())
            ],
            "numerator_terms": [
                {"powers": list(powers), "coefficient": coefficient}
                for powers, coefficient in sorted(elimination.numerator.items())
            ],
        }
    return record


def verify_certificate_record(record: dict) -> GrowthCertificate:
    """Recompute every enclosure; never trust supplied endpoint inequalities."""
    producers = {"cutoff-six-finite-shift-grammar": certify_cutoff_six,
                 "cutoff-eight-finite-shift-grammar": certify_cutoff_eight}
    if record.get("schema_version") != 1 or record.get("model") not in producers:
        raise ValueError("unknown certificate schema or model")
    certificate = producers[record["model"]](
        radius=Fraction(record["radius"]),
        upper_bound=Fraction(record["claimed_mu_upper"]),
        max_jumps=record["max_jumps"],
        rounds=record["substitution_rounds"],
        bits=record["bits"],
    )
    if certificate_record(certificate) != record:
        raise ValueError("stored certificate does not match recomputed enclosures")
    return certificate
