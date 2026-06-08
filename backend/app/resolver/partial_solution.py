from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..semver.version import Version
from ..semver.constraint import VersionConstraint, VersionRange
from .term import Term
from .incompatibility import Incompatibility


@dataclass
class Assignment:
    term: Term
    decision_level: int
    cause: Optional[Incompatibility] = None
    index: int = 0
    is_decision: bool = False


class PartialSolution:
    def __init__(self):
        self.assignments: list[Assignment] = []
        self.decisions: dict[str, Version] = {}
        self._positive: dict[str, VersionConstraint] = {}
        self._negative: dict[str, VersionConstraint] = {}
        self._decision_level = 0
        self._next_index = 0

    @property
    def decision_level(self) -> int:
        return self._decision_level

    def decide(self, package: str, version: Version):
        self._decision_level += 1
        self.decisions[package] = version
        term = Term(package=package, constraint=VersionConstraint.exact(version), positive=True)
        assignment = Assignment(
            term=term,
            decision_level=self._decision_level,
            is_decision=True,
            index=self._next_index,
        )
        self._next_index += 1
        self.assignments.append(assignment)
        self._register(term)

    def derive(self, term: Term, cause: Incompatibility):
        assignment = Assignment(
            term=term,
            decision_level=self._decision_level,
            cause=cause,
            index=self._next_index,
        )
        self._next_index += 1
        self.assignments.append(assignment)
        self._register(term)

    def _register(self, term: Term):
        if term.positive:
            if term.package in self._positive:
                self._positive[term.package] = self._positive[term.package].intersect(
                    term.constraint
                )
            else:
                self._positive[term.package] = term.constraint
        else:
            if term.package in self._negative:
                self._negative[term.package] = self._negative[term.package].union(
                    term.constraint
                )
            else:
                self._negative[term.package] = term.constraint

    def get_allowed_range(self, package: str) -> VersionConstraint:
        pos = self._positive.get(package, VersionConstraint.any())
        neg = self._negative.get(package)
        if neg is None:
            return pos
        return pos.intersect(neg.negate())

    def satisfies(self, term: Term) -> bool:
        if term.positive:
            pkg_constraint = self._positive.get(term.package)
            if pkg_constraint is None:
                return False
            return pkg_constraint.intersect(term.constraint.negate()).is_empty()
        else:
            pkg_pos = self._positive.get(term.package)
            if pkg_pos is not None and not pkg_pos.allows_any(term.constraint):
                return True
            pkg_neg = self._negative.get(term.package)
            if pkg_neg is not None:
                neg_constraint = pkg_neg
                inter = term.constraint.intersect(neg_constraint.negate())
                if inter.is_empty():
                    return True
            return False

    def contradicts(self, term: Term) -> bool:
        return self.satisfies(term.negate())

    def relation(self, term: Term) -> str:
        if self.satisfies(term):
            return "satisfied"
        if self.contradicts(term):
            return "contradicted"
        return "undetermined"

    def undecided_packages(self) -> list[str]:
        decided = set(self.decisions.keys())
        all_packages = set(self._positive.keys())
        return [p for p in all_packages if p not in decided and p != "$root"]

    def backtrack(self, decision_level: int):
        while self.assignments and self.assignments[-1].decision_level > decision_level:
            removed = self.assignments.pop()
            if removed.is_decision:
                del self.decisions[removed.term.package]
        self._decision_level = decision_level
        self._rebuild_constraints()

    def _rebuild_constraints(self):
        self._positive = {}
        self._negative = {}
        for a in self.assignments:
            self._register(a.term)
