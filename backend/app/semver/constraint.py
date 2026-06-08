from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .version import Version, MIN_VERSION, MAX_VERSION


@dataclass(frozen=True)
class VersionRange:
    lower: Version = field(default_factory=lambda: MIN_VERSION)
    upper: Version = field(default_factory=lambda: MAX_VERSION)
    include_lower: bool = True
    include_upper: bool = False

    @classmethod
    def any(cls) -> VersionRange:
        return cls()

    @classmethod
    def exact(cls, v: Version) -> VersionRange:
        return cls(lower=v, upper=v, include_lower=True, include_upper=True)

    @classmethod
    def empty(cls) -> VersionRange:
        return cls(lower=MAX_VERSION, upper=MIN_VERSION)

    def is_empty(self) -> bool:
        if self.lower > self.upper:
            return True
        if self.lower == self.upper:
            return not (self.include_lower and self.include_upper)
        return False

    def contains(self, v: Version) -> bool:
        if self.is_empty():
            return False
        lower_ok = (v > self.lower) if not self.include_lower else (v >= self.lower)
        upper_ok = (v < self.upper) if not self.include_upper else (v <= self.upper)
        return lower_ok and upper_ok

    def intersect(self, other: VersionRange) -> VersionRange:
        if self.lower > other.lower:
            new_lower = self.lower
            inc_lower = self.include_lower
        elif self.lower < other.lower:
            new_lower = other.lower
            inc_lower = other.include_lower
        else:
            new_lower = self.lower
            inc_lower = self.include_lower and other.include_lower

        if self.upper < other.upper:
            new_upper = self.upper
            inc_upper = self.include_upper
        elif self.upper > other.upper:
            new_upper = other.upper
            inc_upper = other.include_upper
        else:
            new_upper = self.upper
            inc_upper = self.include_upper and other.include_upper

        return VersionRange(new_lower, new_upper, inc_lower, inc_upper)

    def allows_any(self, other: VersionRange) -> bool:
        return not self.intersect(other).is_empty()

    def __str__(self):
        if self.lower == MIN_VERSION and self.upper == MAX_VERSION:
            return "*"
        lb = "[" if self.include_lower else "("
        ub = "]" if self.include_upper else ")"
        return f"{lb}{self.lower}, {self.upper}{ub}"


@dataclass(frozen=True)
class VersionConstraint:
    ranges: tuple[VersionRange, ...] = (VersionRange.any(),)

    @classmethod
    def any(cls) -> VersionConstraint:
        return cls(ranges=(VersionRange.any(),))

    @classmethod
    def empty(cls) -> VersionConstraint:
        return cls(ranges=())

    @classmethod
    def exact(cls, v: Version) -> VersionConstraint:
        return cls(ranges=(VersionRange.exact(v),))

    @classmethod
    def from_range(cls, r: VersionRange) -> VersionConstraint:
        return cls(ranges=(r,))

    def contains(self, v: Version) -> bool:
        return any(r.contains(v) for r in self.ranges)

    def is_empty(self) -> bool:
        return all(r.is_empty() for r in self.ranges)

    def intersect(self, other: VersionConstraint) -> VersionConstraint:
        new_ranges = []
        for a in self.ranges:
            for b in other.ranges:
                inter = a.intersect(b)
                if not inter.is_empty():
                    new_ranges.append(inter)
        if not new_ranges:
            return VersionConstraint.empty()
        return VersionConstraint(ranges=tuple(new_ranges))

    def union(self, other: VersionConstraint) -> VersionConstraint:
        return VersionConstraint(ranges=self.ranges + other.ranges)

    def negate(self) -> VersionConstraint:
        if len(self.ranges) == 0:
            return VersionConstraint.any()
        result = _negate_range(self.ranges[0])
        for r in self.ranges[1:]:
            neg = _negate_range(r)
            result = result.intersect(neg)
        return result

    def allows_any(self, other: VersionConstraint) -> bool:
        for a in self.ranges:
            for b in other.ranges:
                if a.allows_any(b):
                    return True
        return False

    def __str__(self):
        if not self.ranges:
            return "<empty>"
        return " || ".join(str(r) for r in self.ranges)


def _negate_range(r: VersionRange) -> VersionConstraint:
    ranges = []
    if r.lower > MIN_VERSION or not r.include_lower:
        ranges.append(VersionRange(
            lower=MIN_VERSION,
            upper=r.lower,
            include_lower=True,
            include_upper=not r.include_lower,
        ))
    if r.upper < MAX_VERSION or not r.include_upper:
        ranges.append(VersionRange(
            lower=r.upper,
            upper=MAX_VERSION,
            include_lower=not r.include_upper,
            include_upper=True,
        ))
    if not ranges:
        return VersionConstraint.empty()
    return VersionConstraint(ranges=tuple(ranges))


COMPARATOR_RE = re.compile(
    r"([~^]|>=|<=|>|<|=)?\s*"
    r"(0|[1-9]\d*)"
    r"(?:\.(0|[1-9]\d*))?"
    r"(?:\.(0|[1-9]\d*))?"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
)


def parse_constraint(spec: str) -> VersionConstraint:
    spec = spec.strip()
    if spec == "*" or spec == "":
        return VersionConstraint.any()

    or_parts = [p.strip() for p in spec.split("||")]
    all_ranges = []

    for part in or_parts:
        comparators = _split_comparators(part)
        range_result = VersionRange.any()
        for comp in comparators:
            r = _parse_single_comparator(comp.strip())
            range_result = range_result.intersect(r)
        if not range_result.is_empty():
            all_ranges.append(range_result)

    if not all_ranges:
        return VersionConstraint.empty()
    return VersionConstraint(ranges=tuple(all_ranges))


def _split_comparators(part: str) -> list[str]:
    results = []
    current = ""
    i = 0
    while i < len(part):
        ch = part[i]
        if ch == " " and current:
            peek = part[i:].lstrip()
            if peek and (peek[0] in "~^><=0123456789"):
                results.append(current)
                current = ""
                i += 1
                continue
        current += ch
        i += 1
    if current.strip():
        results.append(current.strip())
    return results


def _parse_single_comparator(comp: str) -> VersionRange:
    m = COMPARATOR_RE.match(comp)
    if not m:
        raise ValueError(f"Invalid version constraint: {comp!r}")

    op = m.group(1) or "="
    major = int(m.group(2))
    minor = int(m.group(3)) if m.group(3) is not None else None
    patch = int(m.group(4)) if m.group(4) is not None else None
    pre_str = m.group(5) or ""
    pre = tuple(pre_str.split(".")) if pre_str else ()

    if patch is None:
        patch = 0
    if minor is None:
        minor = 0

    v = Version(major, minor, patch, prerelease=pre)

    if op == "=":
        return VersionRange.exact(v)
    elif op == ">=":
        return VersionRange(lower=v, upper=MAX_VERSION, include_lower=True, include_upper=True)
    elif op == ">":
        return VersionRange(lower=v, upper=MAX_VERSION, include_lower=False, include_upper=True)
    elif op == "<=":
        return VersionRange(lower=MIN_VERSION, upper=v, include_lower=True, include_upper=True)
    elif op == "<":
        return VersionRange(lower=MIN_VERSION, upper=v, include_lower=True, include_upper=False)
    elif op == "^":
        return _caret_range(v)
    elif op == "~":
        return _tilde_range(v)
    else:
        raise ValueError(f"Unknown operator: {op!r}")


def _caret_range(v: Version) -> VersionRange:
    if v.major != 0:
        upper = Version(v.major + 1, 0, 0)
    elif v.minor != 0:
        upper = Version(0, v.minor + 1, 0)
    else:
        upper = Version(0, 0, v.patch + 1)
    return VersionRange(lower=v, upper=upper, include_lower=True, include_upper=False)


def _tilde_range(v: Version) -> VersionRange:
    upper = Version(v.major, v.minor + 1, 0)
    return VersionRange(lower=v, upper=upper, include_lower=True, include_upper=False)
