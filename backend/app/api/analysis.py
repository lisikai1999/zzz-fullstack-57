import json
from collections import deque

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..schemas import (
    UpgradeImpactRequest,
    UpgradeImpactResponse,
    PackageChange,
)
from ..semver.constraint import parse_constraint
from ..semver.version import Version
from ..resolver.pubgrub import PubGrubSolver, PackageSource
from ..lockfile.generator import LockfileGenerator, diff_lockfiles

router = APIRouter(prefix="/api", tags=["analysis"])


@router.post("/upgrade-impact", response_model=UpgradeImpactResponse)
def analyze_upgrade_impact(req: UpgradeImpactRequest, db: Session = Depends(get_db)):
    source = PackageSource(db)

    old_solver = PubGrubSolver(source)
    old_result = old_solver.solve(req.current_requirements)

    old_lockfile = None
    old_decisions = {}
    if old_result.success:
        old_decisions = old_result.decisions
        generator = LockfileGenerator(db)
        old_lockfile = generator.generate(old_decisions, req.current_requirements)

    if req.target_version:
        new_constraint = f"={req.target_version}"
    else:
        versions = source.available_versions(req.package_to_upgrade)
        if not versions:
            return UpgradeImpactResponse(
                feasible=False,
                conflict_explanation=f"Package '{req.package_to_upgrade}' not found",
            )
        new_constraint = f"={versions[0]}"

    new_requirements = dict(req.current_requirements)
    new_requirements[req.package_to_upgrade] = new_constraint

    new_source = PackageSource(db)
    new_solver = PubGrubSolver(new_source)
    new_result = new_solver.solve(new_requirements)

    if not new_result.success:
        return UpgradeImpactResponse(
            feasible=False,
            conflict_explanation=new_result.explanation,
        )

    new_decisions = new_result.decisions
    generator = LockfileGenerator(db)
    new_lockfile = generator.generate(new_decisions, new_requirements)

    changes_raw = diff_lockfiles(old_lockfile, new_lockfile)
    changes = [PackageChange(**c) for c in changes_raw]

    impact_chains = _build_impact_chains(
        req.package_to_upgrade, old_decisions, new_decisions, new_source
    )

    impact_tree = _build_impact_tree(
        req.package_to_upgrade, old_decisions, new_decisions, new_source
    )

    return UpgradeImpactResponse(
        feasible=True,
        new_lockfile=new_lockfile,
        changed_packages=changes,
        impact_chains=impact_chains,
        impact_tree=impact_tree,
    )


def _build_impact_chains(
    root_pkg: str,
    old_decisions: dict[str, Version],
    new_decisions: dict[str, Version],
    source: PackageSource,
) -> list[dict]:
    """
    For each package that changed, trace ALL dependency chains from root_pkg
    that caused it to change (not just shortest path).
    """
    chains = []

    changed_pkgs = set()
    for pkg in set(list(old_decisions.keys()) + list(new_decisions.keys())):
        old_v = old_decisions.get(pkg)
        new_v = new_decisions.get(pkg)
        if old_v != new_v:
            changed_pkgs.add(pkg)

    for target in changed_pkgs:
        if target == root_pkg:
            chains.append({
                "target": target,
                "old_version": str(old_decisions[target]) if target in old_decisions else None,
                "new_version": str(new_decisions[target]) if target in new_decisions else None,
                "chain": [root_pkg],
                "all_chains": [[root_pkg]],
                "reason": "direct upgrade target",
            })
            continue

        all_paths = _find_all_dependency_paths(root_pkg, target, new_decisions, source, max_paths=5)
        if all_paths:
            old_v = str(old_decisions[target]) if target in old_decisions else None
            new_v = str(new_decisions[target]) if target in new_decisions else None
            reason = _determine_change_reason(target, old_decisions, new_decisions, all_paths[0], source)
            chains.append({
                "target": target,
                "old_version": old_v,
                "new_version": new_v,
                "chain": all_paths[0],
                "all_chains": all_paths,
                "reason": reason,
            })

    return chains


def _find_all_dependency_paths(
    start: str, end: str, decisions: dict[str, Version], source: PackageSource, max_paths: int = 5
) -> list[list[str]]:
    """DFS-based search for all dependency paths from start to end (up to max_paths)."""
    results: list[list[str]] = []

    def dfs(current: str, path: list[str], visited: set[str]):
        if len(results) >= max_paths:
            return
        if current not in decisions:
            return
        version = decisions[current]
        deps = source.get_dependencies(current, version)
        for dep_name, _ in deps:
            if dep_name in visited:
                continue
            new_path = path + [dep_name]
            if dep_name == end:
                results.append(new_path)
                if len(results) >= max_paths:
                    return
            elif dep_name in decisions:
                visited.add(dep_name)
                dfs(dep_name, new_path, visited)
                visited.discard(dep_name)

    dfs(start, [start], {start})
    return results


def _build_impact_tree(
    root_pkg: str,
    old_decisions: dict[str, Version],
    new_decisions: dict[str, Version],
    source: PackageSource,
) -> dict:
    """Build a nested tree showing the full cascade of changes rooted at root_pkg."""
    changed_pkgs = set()
    for pkg in set(list(old_decisions.keys()) + list(new_decisions.keys())):
        if old_decisions.get(pkg) != new_decisions.get(pkg):
            changed_pkgs.add(pkg)

    def build_node(pkg: str, visited: set[str]) -> dict:
        old_v = str(old_decisions[pkg]) if pkg in old_decisions else None
        new_v = str(new_decisions[pkg]) if pkg in new_decisions else None
        node = {
            "package": pkg,
            "old_version": old_v,
            "new_version": new_v,
            "children": [],
        }
        if pkg not in new_decisions:
            return node
        version = new_decisions[pkg]
        deps = source.get_dependencies(pkg, version)
        for dep_name, _ in deps:
            if dep_name in changed_pkgs and dep_name not in visited:
                visited.add(dep_name)
                child = build_node(dep_name, visited)
                node["children"].append(child)
                visited.discard(dep_name)
        return node

    return build_node(root_pkg, {root_pkg})


def _determine_change_reason(
    target: str,
    old_decisions: dict[str, Version],
    new_decisions: dict[str, Version],
    path: list[str],
    source: PackageSource,
) -> str:
    """Determine why a transitive dependency changed."""
    if target not in old_decisions:
        return "newly required"
    if target not in new_decisions:
        return "no longer required"

    for i in range(len(path) - 1):
        pkg = path[i]
        old_v = old_decisions.get(pkg)
        new_v = new_decisions.get(pkg)
        if old_v != new_v:
            if old_v:
                old_deps = dict(source.get_dependencies(pkg, old_v))
            else:
                old_deps = {}
            if new_v:
                new_deps = dict(source.get_dependencies(pkg, new_v))
            else:
                new_deps = {}

            next_pkg = path[i + 1] if i + 1 < len(path) else target
            old_constraint = old_deps.get(next_pkg, "")
            new_constraint = new_deps.get(next_pkg, "")
            if old_constraint != new_constraint:
                return f"constraint changed: {pkg}@{new_v} now requires {next_pkg} {new_constraint} (was {old_constraint or 'not required'})"

    return "transitive dependency cascade"
