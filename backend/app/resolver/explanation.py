from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .incompatibility import (
    Incompatibility,
    RootCause,
    DependencyCause,
    ConflictCause,
)
from .term import Term


@dataclass
class ConflictPair:
    """The minimal pair of constraints that are mutually exclusive."""
    package: str
    constraint_a: str
    source_a: str
    path_a: list[str]
    constraint_b: str
    source_b: str
    path_b: list[str]


class ExplanationBuilder:
    def __init__(self):
        self._conflict_pairs: list[ConflictPair] = []

    @property
    def conflict_pairs(self) -> list[ConflictPair]:
        return self._conflict_pairs

    def explain(self, root_incompat: Incompatibility) -> str:
        """Walk the derivation tree to produce a human-readable explanation."""
        lines: list[str] = []
        visited: set[int] = set()
        self._walk(root_incompat, lines, visited)
        if not lines:
            return "Version solving failed due to unresolvable constraints."
        return "\n".join(lines)

    def _walk(self, incompat: Incompatibility, lines: list[str], visited: set[int], depth: int = 0):
        if incompat.id in visited:
            return
        visited.add(incompat.id)
        cause = incompat.cause
        indent = "  " * depth

        if isinstance(cause, RootCause):
            user_terms = [t for t in incompat.terms if t.package != "$root"]
            if user_terms:
                parts = [self._fmt_term(t) for t in user_terms]
                lines.append(f"{indent}Your project requires: {', '.join(parts)}")

        elif isinstance(cause, DependencyCause):
            dep_terms = [t for t in incompat.terms if t.package != cause.package]
            deps = [self._fmt_term(t) for t in dep_terms]
            lines.append(f"{indent}{cause.package}@{cause.version} requires: {', '.join(deps)}")

        elif isinstance(cause, ConflictCause):
            self._walk(cause.left, lines, visited, depth)
            self._walk(cause.right, lines, visited, depth)
            if incompat.is_failure:
                lines.append(f"{indent}=> No solution exists.")

    @staticmethod
    def explain_from_pairs(pairs: list[ConflictPair]) -> str:
        """Format conflict pairs into a structured explanation."""
        if not pairs:
            return "Version solving failed due to unresolvable constraints."

        lines = []
        seen_packages: set[str] = set()
        for pair in pairs:
            if pair.package in seen_packages:
                continue
            seen_packages.add(pair.package)

            lines.append(f"CONFLICT on '{pair.package}':")
            lines.append("")
            if pair.path_a:
                lines.append(f"  {pair.source_a} requires {pair.package} {pair.constraint_a}")
                lines.append(f"    (via: {' → '.join(pair.path_a)})")
            else:
                lines.append(f"  {pair.source_a} requires {pair.package} {pair.constraint_a}")
            lines.append("")
            if pair.path_b:
                lines.append(f"  {pair.source_b} requires {pair.package} {pair.constraint_b}")
                lines.append(f"    (via: {' → '.join(pair.path_b)})")
            else:
                lines.append(f"  {pair.source_b} requires {pair.package} {pair.constraint_b}")
            lines.append("")
            lines.append(f"  These two constraints have no overlapping versions.")

        return "\n".join(lines)

    def _fmt_term(self, t: Term) -> str:
        if t.package == "$root":
            return "your project"
        if t.positive:
            return f"{t.package} {t.constraint}"
        else:
            return f"{t.package} {t.constraint}"
