from __future__ import annotations

from dataclasses import dataclass

from ..semver.constraint import VersionConstraint


@dataclass(frozen=True)
class Term:
    package: str
    constraint: VersionConstraint
    positive: bool = True

    def negate(self) -> Term:
        return Term(
            package=self.package,
            constraint=self.constraint,
            positive=not self.positive,
        )

    @property
    def effective_constraint(self) -> VersionConstraint:
        if self.positive:
            return self.constraint
        return self.constraint.negate()

    def satisfies(self, other: Term) -> bool:
        if self.package != other.package:
            return False
        if self.positive == other.positive:
            return not self.constraint.intersect(other.constraint.negate()).allows_any(
                self.constraint
            )
        else:
            return not self.constraint.allows_any(other.constraint)

    def relation(self, other: Term) -> str:
        if self.package != other.package:
            return "disjoint"
        if self.positive and other.positive:
            inter = self.constraint.intersect(other.constraint)
            if inter.is_empty():
                return "disjoint"
            if self.constraint.intersect(other.constraint.negate()).is_empty():
                return "subset"
            return "overlap"
        elif self.positive and not other.positive:
            if not self.constraint.allows_any(other.constraint):
                return "subset"
            inter = self.constraint.intersect(other.constraint)
            if inter.is_empty():
                return "disjoint"
            return "overlap"
        elif not self.positive and other.positive:
            if not other.constraint.allows_any(self.constraint):
                return "subset"
            return "overlap"
        else:
            inter = self.constraint.intersect(other.constraint)
            if inter.is_empty():
                return "disjoint"
            return "overlap"

    def __str__(self):
        sign = "" if self.positive else "NOT "
        return f"{sign}{self.package} {self.constraint}"
