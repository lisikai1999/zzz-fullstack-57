from __future__ import annotations

from typing import Optional

from ..semver.constraint import VersionConstraint
from .term import Term
from .incompatibility import Incompatibility, ConflictCause
from .partial_solution import PartialSolution, Assignment


class ConflictResolver:
    """
    PubGrub conflict resolution.

    When a conflict is detected (all terms of an incompatibility are satisfied),
    resolution repeatedly resolves the conflicting incompatibility with the causes
    of its most recent satisfiers until:
    - The incompatibility is empty (failure — the problem is unsolvable)
    - The most recent satisfier is a decision (backtrack before it)
    """

    def __init__(self, solution: PartialSolution):
        self.solution = solution

    def resolve(self, incompatibility: Incompatibility) -> tuple[Incompatibility, int]:
        """
        Perform PubGrub conflict resolution.
        Returns (learned_clause, backtrack_level).
        If learned_clause.is_failure, resolution is impossible.
        """
        if incompatibility.is_failure:
            return incompatibility, 0

        current = incompatibility
        max_iterations = 500
        seen_clauses: set[int] = set()

        for _ in range(max_iterations):
            if current.is_failure:
                return current, 0

            if current.id in seen_clauses:
                return Incompatibility(terms=[], cause=ConflictCause(current, current)), 0
            seen_clauses.add(current.id)

            satisfier, satisfied_term = self._most_recent_satisfier_with_term(current)

            if satisfier is None:
                return Incompatibility(terms=[], cause=ConflictCause(current, current)), 0

            if satisfier.is_decision:
                # Decision satisfier: backtrack before it.
                # Backtrack level = highest level among OTHER terms' satisfiers.
                backtrack_level = 0
                for term in current.terms:
                    if term.package == satisfied_term.package:
                        continue
                    sat = self._find_satisfier(term)
                    if sat is not None:
                        backtrack_level = max(backtrack_level, sat.decision_level)
                return current, backtrack_level

            if satisfier.cause is None:
                backtrack_level = max(0, satisfier.decision_level - 1)
                return current, backtrack_level

            # The satisfier is a derivation. Resolve with its cause.
            resolved = self._resolve_on(current, satisfier.cause, satisfier.term.package)

            # After resolution, check 1UIP: if exactly one term in the resolved
            # clause has its satisfier at the current decision level and all
            # others are at strictly lower levels, we have a valid cut point.
            satisfier_level = satisfier.decision_level
            terms_at_level = 0
            highest_below = 0
            has_lower = False
            for term in resolved.terms:
                sat = self._find_satisfier(term)
                if sat is None:
                    continue
                if sat.decision_level >= satisfier_level:
                    terms_at_level += 1
                else:
                    has_lower = True
                    highest_below = max(highest_below, sat.decision_level)

            if terms_at_level <= 1 and has_lower:
                return resolved, highest_below

            current = resolved

        return Incompatibility(terms=[], cause=ConflictCause(current, current)), 0

    def _most_recent_satisfier_with_term(
        self, incompat: Incompatibility
    ) -> tuple[Optional[Assignment], Optional[Term]]:
        """Find the most recent assignment that satisfies a term in the incompatibility."""
        best: Optional[Assignment] = None
        best_term: Optional[Term] = None
        for term in incompat.terms:
            assignment = self._find_satisfier(term)
            if assignment is None:
                continue
            if best is None or assignment.index > best.index:
                best = assignment
                best_term = term
        return best, best_term

    def _find_satisfier(self, term: Term) -> Optional[Assignment]:
        """
        Find the assignment that makes this term satisfied in the solution.

        For positive terms: find the most recent positive assignment whose
        constraint is within the term's range (typically a decision).

        For negative terms: find the tipping-point assignment where the
        cumulative constraint state excludes the term's range entirely.
        This handles multi-decision-level crossing where several assignments
        at different levels together satisfy a negative term.
        """
        pkg = term.package

        if term.positive:
            # Positive term "pkg in range" is satisfied when the package has
            # been assigned to a version within that range. Walk forward
            # accumulating the positive constraint until it's within range.
            cumulative_pos = VersionConstraint.any()
            for assignment in self.solution.assignments:
                if assignment.term.package != pkg:
                    continue
                if assignment.term.positive:
                    cumulative_pos = cumulative_pos.intersect(assignment.term.constraint)
                    # If the positive constraint is now within term's range, this
                    # assignment is the satisfier
                    if cumulative_pos.intersect(term.constraint.negate()).is_empty() and not cumulative_pos.is_empty():
                        return assignment
            return None
        else:
            # Negative term "NOT pkg in range" is satisfied when the allowed
            # versions for pkg have no overlap with term.constraint.
            # Walk forward, accumulating constraints, to find the tipping point.
            cumulative = VersionConstraint.any()
            for assignment in self.solution.assignments:
                if assignment.term.package != pkg:
                    continue
                if assignment.term.positive:
                    cumulative = cumulative.intersect(assignment.term.constraint)
                else:
                    cumulative = cumulative.intersect(assignment.term.constraint.negate())
                # Check: does cumulative still overlap term.constraint?
                if not cumulative.allows_any(term.constraint):
                    return assignment
            return None

    def _resolve_on(
        self, clause_a: Incompatibility, clause_b: Incompatibility, pivot_package: str
    ) -> Incompatibility:
        """
        Resolution: combine two clauses, eliminating the pivot package.
        """
        new_terms: dict[str, Term] = {}

        for term in clause_a.terms:
            if term.package == pivot_package:
                continue
            if term.package in new_terms:
                existing = new_terms[term.package]
                merged = self._merge_terms(existing, term)
                new_terms[term.package] = merged
            else:
                new_terms[term.package] = term

        for term in clause_b.terms:
            if term.package == pivot_package:
                continue
            if term.package in new_terms:
                existing = new_terms[term.package]
                merged = self._merge_terms(existing, term)
                new_terms[term.package] = merged
            else:
                new_terms[term.package] = term

        result_terms = list(new_terms.values())
        if not result_terms:
            return Incompatibility(terms=[], cause=ConflictCause(clause_a, clause_b))

        return Incompatibility(
            terms=result_terms,
            cause=ConflictCause(clause_a, clause_b),
        )

    def _merge_terms(self, a: Term, b: Term) -> Term:
        """Merge two terms for the same package."""
        if a.positive == b.positive:
            if a.positive:
                # Both positive: union (either constraint triggers the incompatibility)
                return Term(
                    package=a.package,
                    constraint=a.constraint.union(b.constraint),
                    positive=True,
                )
            else:
                # Both negative: intersect (both must be excluded)
                return Term(
                    package=a.package,
                    constraint=a.constraint.intersect(b.constraint),
                    positive=False,
                )
        # Different polarities: keep the positive one
        return a if a.positive else b
