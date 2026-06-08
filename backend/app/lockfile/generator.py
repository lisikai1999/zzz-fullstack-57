from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..semver.version import Version
from ..models import Package, PackageVersion, Dependency


class LockfileGenerator:
    def __init__(self, db: Session):
        self.db = db
        self._integrity_cache: dict[str, str] = {}

    def generate(
        self,
        decisions: dict[str, Version],
        root_requirements: dict[str, str],
    ) -> dict:
        packages = {}

        for pkg_name in sorted(decisions.keys()):
            version = decisions[pkg_name]
            deps = self._get_dependencies(pkg_name, version)
            integrity = self._compute_content_integrity(pkg_name, version, deps, decisions)

            packages[pkg_name] = {
                "version": str(version),
                "integrity": integrity,
                "dependencies": {d[0]: d[1] for d in sorted(deps, key=lambda x: x[0])},
            }

        lockfile = {
            "lockfile_version": 1,
            "resolved_at": datetime.now(timezone.utc).isoformat(),
            "root_requirements": dict(sorted(root_requirements.items())),
            "packages": packages,
        }

        # Add a global content hash covering the entire resolution
        lockfile["content_hash"] = self._compute_global_hash(lockfile["packages"])
        return lockfile

    def _get_dependencies(self, package: str, version: Version) -> list[tuple[str, str]]:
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
        return [(d.dependency_name, d.constraint_spec) for d in deps]

    def _compute_content_integrity(
        self,
        package: str,
        version: Version,
        deps: list[tuple[str, str]],
        decisions: dict[str, Version],
    ) -> str:
        """
        Compute integrity based on actual package content.

        If a content_hash is stored on the PackageVersion (provided at publish time
        or auto-generated), it becomes the primary integrity input. This means if
        a package is re-published with different content at the same version, the
        integrity will change.

        The final hash covers: this package's content_hash + all transitive
        dependency content_hashes, so any change anywhere in the tree propagates up.
        """
        cache_key = f"{package}@{version}"
        if cache_key in self._integrity_cache:
            return self._integrity_cache[cache_key]

        # Get the stored content_hash for this package version
        pkg_content_hash = self._get_content_hash(package, str(version))

        content_parts = [f"{package}@{version}"]
        if pkg_content_hash:
            content_parts.append(f"content:{pkg_content_hash}")

        # Include direct dependency resolved versions and their content hashes
        for dep_name, constraint in sorted(deps, key=lambda x: x[0]):
            resolved_version = decisions.get(dep_name)
            if resolved_version:
                dep_hash = self._get_content_hash(dep_name, str(resolved_version))
                content_parts.append(f"  dep:{dep_name}@{resolved_version}={constraint}")
                if dep_hash:
                    content_parts.append(f"  dep_content:{dep_hash}")
            else:
                content_parts.append(f"  dep:{dep_name}=?={constraint}")

        # Include transitive deps with their content hashes
        transitive = self._collect_transitive_deps(package, version, decisions, set())
        for t_name, t_version in sorted(transitive):
            t_hash = self._get_content_hash(t_name, t_version)
            content_parts.append(f"  transitive:{t_name}@{t_version}")
            if t_hash:
                content_parts.append(f"  transitive_content:{t_hash}")

        content = "\n".join(content_parts)
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        result = f"sha256:{digest}"
        self._integrity_cache[cache_key] = result
        return result

    def _get_content_hash(self, package: str, version: str) -> Optional[str]:
        """Retrieve the stored content_hash for a package version."""
        pkg = self.db.query(Package).filter(Package.name == package).first()
        if not pkg:
            return None
        pv = (
            self.db.query(PackageVersion)
            .filter(
                PackageVersion.package_id == pkg.id,
                PackageVersion.version == version,
            )
            .first()
        )
        if not pv:
            return None
        return pv.content_hash

    def _collect_transitive_deps(
        self,
        package: str,
        version: Version,
        decisions: dict[str, Version],
        visited: set[str],
    ) -> list[tuple[str, str]]:
        """Recursively collect all transitive dependencies with their resolved versions."""
        if package in visited:
            return []
        visited.add(package)

        result = []
        deps = self._get_dependencies(package, version)
        for dep_name, _ in deps:
            dep_version = decisions.get(dep_name)
            if dep_version and dep_name not in visited:
                result.append((dep_name, str(dep_version)))
                result.extend(
                    self._collect_transitive_deps(dep_name, dep_version, decisions, visited)
                )
        return result

    def _compute_global_hash(self, packages: dict) -> str:
        """Compute a single hash over the entire resolved package set for quick comparison."""
        canonical = json.dumps(packages, sort_keys=True, separators=(",", ":"))
        return f"sha256:{hashlib.sha256(canonical.encode()).hexdigest()}"


def diff_lockfiles(
    old_lockfile: Optional[dict], new_lockfile: Optional[dict]
) -> list[dict]:
    """Diff two lockfiles and return the list of package changes."""
    changes = []
    old_pkgs = old_lockfile.get("packages", {}) if old_lockfile else {}
    new_pkgs = new_lockfile.get("packages", {}) if new_lockfile else {}

    all_names = sorted(set(list(old_pkgs.keys()) + list(new_pkgs.keys())))

    for name in all_names:
        old_entry = old_pkgs.get(name)
        new_entry = new_pkgs.get(name)

        if old_entry is None and new_entry is not None:
            changes.append({
                "package": name,
                "old_version": None,
                "new_version": new_entry["version"],
                "change_type": "added",
            })
        elif old_entry is not None and new_entry is None:
            changes.append({
                "package": name,
                "old_version": old_entry["version"],
                "new_version": None,
                "change_type": "removed",
            })
        elif old_entry["version"] != new_entry["version"]:
            old_v = Version.parse(old_entry["version"])
            new_v = Version.parse(new_entry["version"])
            change_type = "upgraded" if new_v > old_v else "downgraded"
            changes.append({
                "package": name,
                "old_version": old_entry["version"],
                "new_version": new_entry["version"],
                "change_type": change_type,
            })

    return changes
