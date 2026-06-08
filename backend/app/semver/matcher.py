from __future__ import annotations

from .version import Version
from .constraint import VersionConstraint, VersionRange, parse_constraint


class Matcher:
    @staticmethod
    def satisfies(version: Version, constraint: VersionConstraint) -> bool:
        return constraint.contains(version)

    @staticmethod
    def filter_versions(
        versions: list[Version], constraint: VersionConstraint
    ) -> list[Version]:
        return [v for v in versions if constraint.contains(v)]

    @staticmethod
    def intersect(
        a: VersionConstraint, b: VersionConstraint
    ) -> VersionConstraint:
        return a.intersect(b)

    @staticmethod
    def allows_any(a: VersionConstraint, b: VersionConstraint) -> bool:
        return a.allows_any(b)

    @staticmethod
    def parse(spec: str) -> VersionConstraint:
        return parse_constraint(spec)
