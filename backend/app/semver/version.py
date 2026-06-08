from __future__ import annotations

import re
from dataclasses import dataclass
from functools import total_ordering
from typing import Optional


SEMVER_RE = re.compile(
    r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<prerelease>(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+(?P<build>[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)


def _compare_prerelease_id(a: str, b: str) -> int:
    a_numeric = a.isdigit()
    b_numeric = b.isdigit()
    if a_numeric and b_numeric:
        ai, bi = int(a), int(b)
        return (ai > bi) - (ai < bi)
    if a_numeric:
        return -1
    if b_numeric:
        return 1
    return (a > b) - (a < b)


@total_ordering
@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: str = ""

    @classmethod
    def parse(cls, version_str: str) -> Version:
        m = SEMVER_RE.match(version_str.strip())
        if not m:
            raise ValueError(f"Invalid semver: {version_str!r}")
        pre = tuple(m.group("prerelease").split(".")) if m.group("prerelease") else ()
        return cls(
            major=int(m.group("major")),
            minor=int(m.group("minor")),
            patch=int(m.group("patch")),
            prerelease=pre,
            build=m.group("build") or "",
        )

    @property
    def is_prerelease(self) -> bool:
        return len(self.prerelease) > 0

    def _cmp_tuple(self):
        return (self.major, self.minor, self.patch)

    def __eq__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return (
            self._cmp_tuple() == other._cmp_tuple()
            and self.prerelease == other.prerelease
        )

    def __hash__(self):
        return hash((self._cmp_tuple(), self.prerelease))

    def __lt__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        if self._cmp_tuple() != other._cmp_tuple():
            return self._cmp_tuple() < other._cmp_tuple()
        if not self.prerelease and not other.prerelease:
            return False
        if not self.prerelease:
            return False
        if not other.prerelease:
            return True
        for a, b in zip(self.prerelease, other.prerelease):
            c = _compare_prerelease_id(a, b)
            if c != 0:
                return c < 0
        return len(self.prerelease) < len(other.prerelease)

    def __le__(self, other):
        return self == other or self < other

    def __gt__(self, other):
        if not isinstance(other, Version):
            return NotImplemented
        return other < self

    def __ge__(self, other):
        return self == other or self > other

    def __str__(self):
        s = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            s += "-" + ".".join(self.prerelease)
        if self.build:
            s += "+" + self.build
        return s

    def __repr__(self):
        return f"Version({self!s})"

    def next_major(self) -> Version:
        return Version(self.major + 1, 0, 0)

    def next_minor(self) -> Version:
        return Version(self.major, self.minor + 1, 0)

    def next_patch(self) -> Version:
        return Version(self.major, self.minor, self.patch + 1)


MIN_VERSION = Version(0, 0, 0, prerelease=("0",))
MAX_VERSION = Version(99999999, 99999999, 99999999)
