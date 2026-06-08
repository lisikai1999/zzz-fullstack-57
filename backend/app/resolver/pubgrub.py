from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from ..semver.version import Version
from ..semver.constraint import VersionConstraint, VersionRange, parse_constraint
from ..models import Package, PackageVersion, Dependency
from .term import Term
from .incompatibility import Incompatibility, RootCause, DependencyCause, ConflictCause
from .partial_solution import PartialSolution
from .conflict_resolver import ConflictResolver
from .explanation import ExplanationBuilder


class ResolutionError(Exception):
    def __init__(self, explanation: str, conflict_pairs: list[dict] = None):
        self.explanation = explanation
        self.conflict_pairs = conflict_pairs or []
        super().__init__(explanation)


class CircularDependencyError(Exception):
    def __init__(self, cycle: list[str]):
        self.cycle = cycle
        super().__init__(f"Circular dependency detected: {' -> '.join(cycle)}")


@dataclass
class ResolverResult:
    success: bool
    decisions: dict[str, Version]
    explanation: str = ""
    conflict_pairs: list[dict] = None
    circular_dependencies: list[list[str]] = None
    diamond_dependencies: list[dict] = None

    def __post_init__(self):
        if self.conflict_pairs is None:
            self.conflict_pairs = []
        if self.circular_dependencies is None:
            self.circular_dependencies = []
        if self.diamond_dependencies is None:
            self.diamond_dependencies = []


class PackageSource:
    def __init__(self, db: Session):
        self.db = db
        self._cache: dict[str, list[Version]] = {}
        self._deps_cache: dict[tuple[str, str], list[tuple[str, str]]] = {}

    def available_versions(self, package: str) -> list[Version]:
        if package in self._cache:
            return self._cache[package]

        pkg = self.db.query(Package).filter(Package.name == package).first()
        if not pkg:
            self._cache[package] = []
            return []

        pvs = (
            self.db.query(PackageVersion)
            .filter(PackageVersion.package_id == pkg.id, PackageVersion.yanked == False)
            .all()
        )

        # Explicit prefer-newest: sort in-memory by semver descending
        # This ensures correctness regardless of DB insertion or index order
        versions = [Version.parse(pv.version) for pv in pvs]
        versions.sort(reverse=True)
        self._cache[package] = versions
        return versions

    def get_dependencies(self, package: str, version: Version) -> list[tuple[str, str]]:
        key = (package, str(version))
        if key in self._deps_cache:
            return self._deps_cache[key]

        pkg = self.db.query(Package).filter(Package.name == package).first()
        if not pkg:
            return []

        pv = (
            self.db.query(PackageVersion)
            .filter(
                PackageVersion.package_id == pkg.id,
                PackageVersion.version == str(version),
            )
            .first()
        )
        if not pv:
            return []

        deps = self.db.query(Dependency).filter(Dependency.version_id == pv.id).all()
        result = [(d.dependency_name, d.constraint_spec) for d in deps]
        self._deps_cache[key] = result
        return result

    def versions_matching(self, package: str, constraint: VersionConstraint) -> list[Version]:
        all_versions = self.available_versions(package)
        return [v for v in all_versions if constraint.contains(v)]


class PubGrubSolver:
    def __init__(self, source: PackageSource):
        self.source = source
        self.solution = PartialSolution()
        self.incompatibilities: dict[str, list[Incompatibility]] = {}

    def solve(self, requirements: dict[str, str]) -> ResolverResult:
        for pkg_name, constraint_spec in requirements.items():
            constraint = parse_constraint(constraint_spec)
            incompat = Incompatibility(
                terms=[
                    Term(package="$root", constraint=VersionConstraint.exact(Version(0, 0, 0)), positive=True),
                    Term(package=pkg_name, constraint=constraint, positive=False),
                ],
                cause=RootCause(),
            )
            self._add_incompatibility(incompat)

        root_constraint = VersionConstraint.exact(Version(0, 0, 0))
        self.solution.derive(
            Term(package="$root", constraint=root_constraint, positive=True),
            cause=Incompatibility(terms=[], cause=RootCause()),
        )
        self.solution.decisions["$root"] = Version(0, 0, 0)

        try:
            self._propagate("$root")
            next_pkg = self._choose_package()
            while next_pkg is not None:
                version = self._choose_version(next_pkg)

                if version is None:
                    allowed = self.solution.get_allowed_range(next_pkg)
                    incompat = Incompatibility(
                        terms=[Term(package=next_pkg, constraint=allowed, positive=True)],
                        cause=RootCause(),
                    )
                    self._add_incompatibility(incompat)
                    self._propagate(next_pkg)
                else:
                    self.solution.decide(next_pkg, version)
                    self._add_dependencies(next_pkg, version)
                    self._propagate(next_pkg)

                next_pkg = self._choose_package()

        except ResolutionError as e:
            return ResolverResult(
                success=False, decisions={}, explanation=e.explanation,
                conflict_pairs=e.conflict_pairs,
            )
        except CircularDependencyError as e:
            return ResolverResult(
                success=False,
                decisions={},
                explanation=str(e),
                circular_dependencies=[e.cycle],
            )

        decisions = {k: v for k, v in self.solution.decisions.items() if k != "$root"}
        result = ResolverResult(success=True, decisions=decisions)
        result.diamond_dependencies = self._detect_diamonds(requirements)
        return result

    def _add_incompatibility(self, incompat: Incompatibility):
        for term in incompat.terms:
            if term.package not in self.incompatibilities:
                self.incompatibilities[term.package] = []
            self.incompatibilities[term.package].append(incompat)

    def _propagate(self, package: str):
        changed = {package}
        conflict_count = 0
        max_conflicts = 200
        while changed:
            pkg = changed.pop()
            for incompat in list(self.incompatibilities.get(pkg, [])):
                result = self._propagate_incompat(incompat)
                if result == "conflict":
                    conflict_count += 1
                    if conflict_count > max_conflicts:
                        self._raise_resolution_error(incompat)
                    root_cause = self._resolve_conflict(incompat)
                    if root_cause.is_failure:
                        self._raise_resolution_error(root_cause)
                    # After backtrack, restart propagation from learned clause packages
                    changed = set()
                    for t in root_cause.terms:
                        changed.add(t.package)
                    break
                elif result is not None:
                    changed.add(result)

    def _raise_resolution_error(self, incompat: Incompatibility):
        from .explanation import ConflictPair
        pairs = self._build_conflict_pairs()
        explanation = ExplanationBuilder.explain_from_pairs(pairs)
        raise ResolutionError(
            explanation,
            [
                {
                    "package": p.package,
                    "constraint_a": p.constraint_a,
                    "source_a": p.source_a,
                    "path_a": p.path_a,
                    "constraint_b": p.constraint_b,
                    "source_b": p.source_b,
                    "path_b": p.path_b,
                }
                for p in pairs
            ],
        )

    def _build_conflict_pairs(self) -> list:
        """
        Scan all stored incompatibilities to find packages with contradictory
        constraints from different sources. For each pair, trace the dependency
        path from root to the source package.
        """
        from .explanation import ConflictPair
        from ..semver.constraint import parse_constraint as pc

        # Collect all required constraints per dependency package
        # Incompatibility (A pos, dep neg) with DependencyCause means: A requires dep in range
        pkg_requirements: dict[str, list[tuple[str, str, str]]] = {}
        for incompat_list in self.incompatibilities.values():
            for inc in incompat_list:
                if isinstance(inc.cause, DependencyCause):
                    source = f"{inc.cause.package}@{inc.cause.version}"
                    for term in inc.terms:
                        if term.package == inc.cause.package or term.package == "$root":
                            continue
                        if not term.positive:
                            if term.package not in pkg_requirements:
                                pkg_requirements[term.package] = []
                            pkg_requirements[term.package].append(
                                (str(term.constraint), source, inc.cause.package)
                            )
                elif isinstance(inc.cause, RootCause) and len(inc.terms) == 1:
                    # "No versions" incompatibility — not a dep requirement
                    pass
                elif isinstance(inc.cause, RootCause):
                    for term in inc.terms:
                        if term.package == "$root":
                            continue
                        if not term.positive:
                            if term.package not in pkg_requirements:
                                pkg_requirements[term.package] = []
                            pkg_requirements[term.package].append(
                                (str(term.constraint), "your project", "$root")
                            )

        # Find contradictory pairs
        results: list[ConflictPair] = []
        seen_packages: set[str] = set()
        for pkg, reqs in pkg_requirements.items():
            if len(reqs) < 2 or pkg in seen_packages:
                continue
            for i in range(len(reqs)):
                for j in range(i + 1, len(reqs)):
                    c1_str, s1, src_pkg1 = reqs[i]
                    c2_str, s2, src_pkg2 = reqs[j]
                    if s1 == s2:
                        continue
                    # Check if constraints have no overlapping versions
                    versions = self.source.available_versions(pkg)
                    try:
                        c1 = pc(c1_str)
                        c2 = pc(c2_str)
                        if any(c1.contains(v) and c2.contains(v) for v in versions):
                            continue
                    except Exception:
                        pass
                    # Found a real conflict — trace paths
                    path_a = self._trace_requirement_path(src_pkg1)
                    path_b = self._trace_requirement_path(src_pkg2)
                    results.append(ConflictPair(
                        package=pkg,
                        constraint_a=c1_str,
                        source_a=s1,
                        path_a=path_a,
                        constraint_b=c2_str,
                        source_b=s2,
                        path_b=path_b,
                    ))
                    seen_packages.add(pkg)
                    break
                if pkg in seen_packages:
                    break
        return results

    def _trace_requirement_path(self, target_pkg: str) -> list[str]:
        """BFS from $root through dependency incompatibilities to trace how target_pkg is required."""
        if target_pkg == "$root":
            return []
        from collections import deque

        # Build adjacency: package -> list of packages it depends on (from DependencyCause)
        dep_graph: dict[str, set[str]] = {"$root": set()}
        for inc in self.incompatibilities.get("$root", []):
            if isinstance(inc.cause, RootCause):
                for term in inc.terms:
                    if term.package != "$root" and not term.positive:
                        dep_graph["$root"].add(term.package)

        for incompat_list in self.incompatibilities.values():
            for inc in incompat_list:
                if isinstance(inc.cause, DependencyCause):
                    src = inc.cause.package
                    if src not in dep_graph:
                        dep_graph[src] = set()
                    for term in inc.terms:
                        if term.package != src and not term.positive:
                            dep_graph[src].add(term.package)

        # BFS
        queue = deque([("$root", [])])
        visited = {"$root"}
        while queue:
            current, path = queue.popleft()
            for neighbor in dep_graph.get(current, set()):
                if neighbor == target_pkg:
                    full_path = path + [current, neighbor]
                    # Remove $root from display path, format with versions
                    return [self._pkg_with_version(p) for p in full_path if p != "$root"]
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [current]))
        return [self._pkg_with_version(target_pkg)]

    def _pkg_with_version(self, pkg: str) -> str:
        """Format package with its decided version if available."""
        if pkg in self.solution.decisions:
            return f"{pkg}@{self.solution.decisions[pkg]}"
        return pkg

    def _propagate_incompat(self, incompat: Incompatibility) -> Optional[str]:
        undetermined_term: Optional[Term] = None
        undetermined_count = 0

        for term in incompat.terms:
            rel = self.solution.relation(term)
            if rel == "contradicted":
                return None
            elif rel == "undetermined":
                undetermined_count += 1
                undetermined_term = term
                if undetermined_count > 1:
                    return None

        if undetermined_count == 0:
            return "conflict"

        derived = undetermined_term.negate()
        self.solution.derive(derived, incompat)
        return derived.package

    def _resolve_conflict(self, incompat: Incompatibility) -> Incompatibility:
        resolver = ConflictResolver(self.solution)
        learned, backtrack_level = resolver.resolve(incompat)

        if learned.is_failure:
            return learned

        self.solution.backtrack(backtrack_level)
        self._add_incompatibility(learned)

        # After backtracking, try to derive from the learned clause
        derived = self._try_derive_from(learned)
        if derived is not None:
            self.solution.derive(derived, learned)

        # Check: if we're at level 0 and this immediately conflicts again,
        # it means the problem is unsolvable
        if self.solution.decision_level == 0:
            result = self._propagate_incompat(learned)
            if result == "conflict":
                return Incompatibility(
                    terms=[],
                    cause=ConflictCause(learned, incompat),
                )

        return learned

    def _try_derive_from(self, incompat: Incompatibility) -> Optional[Term]:
        """If the incompatibility is unit (1 undetermined term), return the derivation."""
        undetermined_term = None
        undetermined_count = 0
        for term in incompat.terms:
            rel = self.solution.relation(term)
            if rel == "contradicted":
                return None
            elif rel == "undetermined":
                undetermined_count += 1
                undetermined_term = term
                if undetermined_count > 1:
                    return None
        if undetermined_count == 1:
            return undetermined_term.negate()
        return None

    def _choose_package(self) -> Optional[str]:
        undecided = self.solution.undecided_packages()
        if not undecided:
            return None
        return min(
            undecided,
            key=lambda pkg: len(
                self.source.versions_matching(pkg, self.solution.get_allowed_range(pkg))
            ),
        )

    def _choose_version(self, package: str) -> Optional[Version]:
        """Select the newest version that satisfies current constraints."""
        allowed = self.solution.get_allowed_range(package)
        versions = self.source.versions_matching(package, allowed)
        if not versions:
            return None
        # Explicit sort: newest first (redundant with source order, but guarantees correctness)
        versions.sort(reverse=True)
        return versions[0]

    def _add_dependencies(self, package: str, version: Version):
        deps = self.source.get_dependencies(package, version)
        for dep_name, constraint_spec in deps:
            if self._has_circular_dep(package, dep_name):
                cycle = self._trace_cycle(package, dep_name)
                raise CircularDependencyError(cycle)

            constraint = parse_constraint(constraint_spec)
            incompat = Incompatibility(
                terms=[
                    Term(
                        package=package,
                        constraint=VersionConstraint.exact(version),
                        positive=True,
                    ),
                    Term(package=dep_name, constraint=constraint, positive=False),
                ],
                cause=DependencyCause(package=package, version=str(version)),
            )
            self._add_incompatibility(incompat)

    def _has_circular_dep(self, from_pkg: str, to_pkg: str) -> bool:
        visited = set()
        return self._dep_reaches(to_pkg, from_pkg, visited)

    def _dep_reaches(self, start: str, target: str, visited: set) -> bool:
        if start == target:
            return True
        if start in visited:
            return False
        visited.add(start)
        if start in self.solution.decisions:
            version = self.solution.decisions[start]
            deps = self.source.get_dependencies(start, version)
            for dep_name, _ in deps:
                if self._dep_reaches(dep_name, target, visited):
                    return True
        return False

    def _trace_cycle(self, from_pkg: str, to_pkg: str) -> list[str]:
        path = [from_pkg]
        visited = set()

        def dfs(current: str) -> bool:
            if current == from_pkg and len(path) > 1:
                return True
            if current in visited:
                return False
            visited.add(current)
            if current in self.solution.decisions:
                version = self.solution.decisions[current]
                deps = self.source.get_dependencies(current, version)
                for dep_name, _ in deps:
                    path.append(dep_name)
                    if dfs(dep_name):
                        return True
                    path.pop()
            return False

        path.append(to_pkg)
        visited.add(from_pkg)
        dfs(to_pkg)
        return path

    def _detect_diamonds(self, requirements: dict[str, str]) -> list[dict]:
        dep_graph: dict[str, list[str]] = {}
        for pkg_name, version in self.solution.decisions.items():
            if pkg_name == "$root":
                continue
            deps = self.source.get_dependencies(pkg_name, version)
            dep_graph[pkg_name] = [d[0] for d in deps]
        dep_graph["$root"] = list(requirements.keys())

        diamonds = []
        all_packages = set(dep_graph.keys())
        for target in all_packages:
            paths_to_target = self._find_all_paths("$root", target, dep_graph)
            if len(paths_to_target) >= 2:
                sources = set()
                for path in paths_to_target:
                    if len(path) >= 2:
                        sources.add(path[-2])
                if len(sources) >= 2:
                    diamonds.append({
                        "package": target,
                        "sources": list(sources),
                        "paths": [list(p) for p in paths_to_target[:3]],
                    })
        return diamonds

    def _find_all_paths(
        self, start: str, end: str, graph: dict[str, list[str]], max_paths: int = 5
    ) -> list[list[str]]:
        if start == end:
            return [[start]]
        paths = []
        visited = set()

        def dfs(current: str, path: list[str]):
            if len(paths) >= max_paths:
                return
            if current == end:
                paths.append(list(path))
                return
            visited.add(current)
            for neighbor in graph.get(current, []):
                if neighbor not in visited:
                    path.append(neighbor)
                    dfs(neighbor, path)
                    path.pop()
            visited.discard(current)

        dfs(start, [start])
        return paths
