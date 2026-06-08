import pytest
from app.semver.version import Version
from app.semver.constraint import parse_constraint


class TestVersionParsing:
    def test_basic(self):
        v = Version.parse("1.2.3")
        assert v.major == 1
        assert v.minor == 2
        assert v.patch == 3

    def test_prerelease(self):
        v = Version.parse("1.0.0-alpha.1")
        assert v.prerelease == ("alpha", "1")
        assert v.is_prerelease

    def test_build_metadata(self):
        v = Version.parse("1.0.0+build.42")
        assert v.build == "build.42"

    def test_comparison(self):
        assert Version.parse("2.0.0") > Version.parse("1.9.9")
        assert Version.parse("1.0.0") > Version.parse("1.0.0-alpha")
        assert Version.parse("1.0.0-beta") > Version.parse("1.0.0-alpha")
        assert Version.parse("1.0.0-alpha.2") > Version.parse("1.0.0-alpha.1")

    def test_invalid(self):
        with pytest.raises(ValueError):
            Version.parse("not.a.version")


class TestConstraints:
    def test_caret(self):
        c = parse_constraint("^1.2.3")
        assert c.contains(Version.parse("1.2.3"))
        assert c.contains(Version.parse("1.9.9"))
        assert not c.contains(Version.parse("2.0.0"))

    def test_caret_zero_major(self):
        c = parse_constraint("^0.2.3")
        assert c.contains(Version.parse("0.2.5"))
        assert not c.contains(Version.parse("0.3.0"))

    def test_tilde(self):
        c = parse_constraint("~1.2.3")
        assert c.contains(Version.parse("1.2.5"))
        assert not c.contains(Version.parse("1.3.0"))

    def test_gte(self):
        c = parse_constraint(">=2.0.0")
        assert c.contains(Version.parse("2.0.0"))
        assert c.contains(Version.parse("3.0.0"))
        assert not c.contains(Version.parse("1.9.9"))

    def test_lt(self):
        c = parse_constraint("<2.0.0")
        assert c.contains(Version.parse("1.9.9"))
        assert not c.contains(Version.parse("2.0.0"))

    def test_or(self):
        c = parse_constraint(">=1.0.0 <2.0.0 || >=3.0.0")
        assert c.contains(Version.parse("1.5.0"))
        assert not c.contains(Version.parse("2.5.0"))
        assert c.contains(Version.parse("3.0.0"))

    def test_range_intersection(self):
        c = parse_constraint(">=1.0.0 <3.0.0")
        assert c.contains(Version.parse("2.0.0"))
        assert not c.contains(Version.parse("3.0.0"))

    def test_intersect(self):
        a = parse_constraint(">=1.0.0")
        b = parse_constraint("<2.0.0")
        c = a.intersect(b)
        assert c.contains(Version.parse("1.5.0"))
        assert not c.contains(Version.parse("2.5.0"))


class TestResolver:
    @pytest.fixture(autouse=True)
    def setup_db(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.database import Base
        from app.models import Package, PackageVersion, Dependency  # noqa: F401
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine)
        self.db = Session()
        yield
        self.db.close()

    def _create_pkg(self, name, versions_data):
        from app.models import Package, PackageVersion, Dependency
        pkg = Package(name=name)
        self.db.add(pkg)
        self.db.flush()
        for ver_str, deps in versions_data:
            v = Version.parse(ver_str)
            pv = PackageVersion(package_id=pkg.id, version=ver_str, major=v.major, minor=v.minor, patch=v.patch)
            self.db.add(pv)
            self.db.flush()
            for dep_name, dep_constraint in deps:
                d = Dependency(version_id=pv.id, dependency_name=dep_name, constraint_spec=dep_constraint)
                self.db.add(d)
        self.db.commit()

    def test_simple_resolve(self):
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("foo", [("1.0.0", []), ("2.0.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"foo": "^1.0.0"})
        assert result.success
        assert str(result.decisions["foo"]) == "1.0.0"

    def test_prefer_newest(self):
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("bar", [("1.0.0", []), ("1.5.0", []), ("2.0.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"bar": ">=1.0.0"})
        assert result.success
        assert str(result.decisions["bar"]) == "2.0.0"

    def test_transitive_deps(self):
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("a", [("1.0.0", [("b", "^1.0.0")])])
        self._create_pkg("b", [("1.0.0", [("c", "^1.0.0")]), ("1.1.0", [("c", "^1.0.0")])])
        self._create_pkg("c", [("1.0.0", []), ("1.2.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"a": "^1.0.0"})
        assert result.success
        assert "b" in result.decisions
        assert "c" in result.decisions
        assert str(result.decisions["b"]) == "1.1.0"
        assert str(result.decisions["c"]) == "1.2.0"

    def test_conflict_detection(self):
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("x", [("1.0.0", [("shared", ">=2.0.0")])])
        self._create_pkg("y", [("1.0.0", [("shared", "<2.0.0")])])
        self._create_pkg("shared", [("1.0.0", []), ("2.0.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"x": "^1.0.0", "y": "^1.0.0"})
        assert not result.success
        assert result.explanation

    def test_circular_dependency(self):
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("circ-a", [("1.0.0", [("circ-b", "^1.0.0")])])
        self._create_pkg("circ-b", [("1.0.0", [("circ-a", "^1.0.0")])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"circ-a": "^1.0.0"})
        assert not result.success
        assert result.circular_dependencies

    def test_diamond_detection(self):
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("da", [("1.0.0", [("shared", "^1.0.0")])])
        self._create_pkg("db", [("1.0.0", [("shared", "^1.0.0")])])
        self._create_pkg("shared", [("1.0.0", []), ("1.5.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"da": "^1.0.0", "db": "^1.0.0"})
        assert result.success
        assert len(result.diamond_dependencies) > 0


class TestComplexScenarios:
    """Complex multi-package conflict and deep transitive dependency scenarios."""

    @pytest.fixture(autouse=True)
    def setup_db(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.database import Base
        from app.models import Package, PackageVersion, Dependency  # noqa: F401
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine)
        self.db = Session()
        yield
        self.db.close()

    def _create_pkg(self, name, versions_data):
        from app.models import Package, PackageVersion, Dependency
        pkg = Package(name=name)
        self.db.add(pkg)
        self.db.flush()
        for ver_str, deps in versions_data:
            v = Version.parse(ver_str)
            pv = PackageVersion(package_id=pkg.id, version=ver_str, major=v.major, minor=v.minor, patch=v.patch)
            self.db.add(pv)
            self.db.flush()
            for dep_name, dep_constraint in deps:
                d = Dependency(version_id=pv.id, dependency_name=dep_name, constraint_spec=dep_constraint)
                self.db.add(d)
        self.db.commit()

    def test_multi_package_conflict_three_way(self):
        """Three packages contending for 'shared' with mutually exclusive constraints."""
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("a", [("1.0.0", [("shared", ">=3.0.0")])])
        self._create_pkg("b", [("1.0.0", [("shared", ">=2.0.0 <3.0.0")])])
        self._create_pkg("c", [("1.0.0", [("shared", "<2.0.0")])])
        self._create_pkg("shared", [("1.0.0", []), ("2.0.0", []), ("3.0.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"a": "^1.0.0", "b": "^1.0.0", "c": "^1.0.0"})
        assert not result.success
        assert result.explanation
        assert "shared" in result.explanation.lower() or result.conflict_pairs

    def test_deep_transitive_conflict(self):
        """4-level deep transitive conflict: root→A→B→C→shared vs root→D→shared."""
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("a", [("1.0.0", [("b", "^1.0.0")])])
        self._create_pkg("b", [("1.0.0", [("c", "^1.0.0")])])
        self._create_pkg("c", [("1.0.0", [("shared", ">=2.0.0")])])
        self._create_pkg("d", [("1.0.0", [("shared", "<2.0.0")])])
        self._create_pkg("shared", [("1.0.0", []), ("2.0.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"a": "^1.0.0", "d": "^1.0.0"})
        assert not result.success
        assert result.explanation

    def test_conflict_with_backtracking(self):
        """Solver must backtrack from A@3.0 to A@2.0 to find a valid solution."""
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        # A@3.0 requires shared>=3.0 (doesn't exist), A@2.0 requires shared>=2.0
        self._create_pkg("a", [
            ("1.0.0", [("shared", ">=1.0.0")]),
            ("2.0.0", [("shared", ">=2.0.0")]),
            ("3.0.0", [("shared", ">=3.0.0")]),
        ])
        self._create_pkg("b", [("1.0.0", [("shared", "<3.0.0")])])
        self._create_pkg("shared", [("1.0.0", []), ("2.0.0", []), ("2.5.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"a": ">=1.0.0", "b": "^1.0.0"})
        assert result.success
        # A@3.0 fails (needs shared>=3.0 but b needs <3.0 and max is 2.5)
        # A@2.0 works with shared@2.5
        assert str(result.decisions["a"]) == "2.0.0"
        assert str(result.decisions["shared"]) == "2.5.0"

    def test_diamond_with_version_narrowing(self):
        """Diamond: A→C ^1.0.0, B→C ^1.5.0 should resolve to C=1.8."""
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        self._create_pkg("a", [("1.0.0", [("c", "^1.0.0")])])
        self._create_pkg("b", [("1.0.0", [("c", "^1.5.0")])])
        self._create_pkg("c", [("1.0.0", []), ("1.5.0", []), ("1.8.0", []), ("2.0.0", [])])
        solver = PubGrubSolver(PackageSource(self.db))
        result = solver.solve({"a": "^1.0.0", "b": "^1.0.0"})
        assert result.success
        # ^1.0.0 allows [1.0, 2.0), ^1.5.0 allows [1.5, 2.0)
        # Intersection: [1.5, 2.0) → newest is 1.8
        assert str(result.decisions["c"]) == "1.8.0"

    def test_large_fan_out(self):
        """Stress test: root requires 5 packages each with 5 versions and 2 deps."""
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        import time

        # Create leaf packages
        for i in range(10):
            versions = [(f"{v}.0.0", []) for v in range(1, 6)]
            self._create_pkg(f"leaf-{i}", versions)

        # Create 5 top-level packages, each depending on 2 leaves
        for i in range(5):
            versions = []
            for v in range(1, 6):
                deps = [
                    (f"leaf-{i * 2}", f"^{v}.0.0"),
                    (f"leaf-{i * 2 + 1}", f"^{v}.0.0"),
                ]
                versions.append((f"{v}.0.0", deps))
            self._create_pkg(f"top-{i}", versions)

        solver = PubGrubSolver(PackageSource(self.db))
        start = time.time()
        result = solver.solve({f"top-{i}": ">=1.0.0" for i in range(5)})
        elapsed = time.time() - start

        assert result.success
        assert elapsed < 5.0  # Should resolve quickly
        # Should pick newest versions
        for i in range(5):
            assert str(result.decisions[f"top-{i}"]) == "5.0.0"

    def test_upgrade_impact_cascade(self):
        """Upgrading A from 1.0→2.0 cascades through B and C."""
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        from app.lockfile.generator import LockfileGenerator

        self._create_pkg("a", [
            ("1.0.0", [("b", "^1.0.0")]),
            ("2.0.0", [("b", "^2.0.0")]),
        ])
        self._create_pkg("b", [
            ("1.0.0", [("c", "^1.0.0")]),
            ("2.0.0", [("c", "^2.0.0")]),
        ])
        self._create_pkg("c", [("1.0.0", []), ("2.0.0", [])])

        source = PackageSource(self.db)

        # Solve with a@1.0
        old_solver = PubGrubSolver(source)
        old_result = old_solver.solve({"a": "^1.0.0"})
        assert old_result.success
        assert str(old_result.decisions["a"]) == "1.0.0"
        assert str(old_result.decisions["b"]) == "1.0.0"
        assert str(old_result.decisions["c"]) == "1.0.0"

        # Solve with a@2.0
        new_solver = PubGrubSolver(PackageSource(self.db))
        new_result = new_solver.solve({"a": "=2.0.0"})
        assert new_result.success
        assert str(new_result.decisions["a"]) == "2.0.0"
        assert str(new_result.decisions["b"]) == "2.0.0"
        assert str(new_result.decisions["c"]) == "2.0.0"

    def test_lockfile_integrity_changes_on_transitive_update(self):
        """Changing a leaf package version changes integrity hashes up the tree."""
        from app.resolver.pubgrub import PubGrubSolver, PackageSource
        from app.lockfile.generator import LockfileGenerator

        self._create_pkg("root-pkg", [("1.0.0", [("mid", "^1.0.0")])])
        self._create_pkg("mid", [("1.0.0", [("leaf", "^1.0.0")])])
        self._create_pkg("leaf", [("1.0.0", []), ("1.1.0", [])])

        source = PackageSource(self.db)

        # First lockfile with leaf=1.0.0
        from app.semver.version import Version as V
        decisions1 = {"root-pkg": V.parse("1.0.0"), "mid": V.parse("1.0.0"), "leaf": V.parse("1.0.0")}
        gen1 = LockfileGenerator(self.db)
        lockfile1 = gen1.generate(decisions1, {"root-pkg": "^1.0.0"})

        # Second lockfile with leaf=1.1.0
        decisions2 = {"root-pkg": V.parse("1.0.0"), "mid": V.parse("1.0.0"), "leaf": V.parse("1.1.0")}
        gen2 = LockfileGenerator(self.db)
        lockfile2 = gen2.generate(decisions2, {"root-pkg": "^1.0.0"})

        # Leaf integrity should differ (different version)
        assert lockfile1["packages"]["leaf"]["integrity"] != lockfile2["packages"]["leaf"]["integrity"]
        # Mid integrity should also differ (transitive dependency changed)
        assert lockfile1["packages"]["mid"]["integrity"] != lockfile2["packages"]["mid"]["integrity"]
        # Root-pkg integrity should also differ
        assert lockfile1["packages"]["root-pkg"]["integrity"] != lockfile2["packages"]["root-pkg"]["integrity"]
        # Global content hash should differ
        assert lockfile1["content_hash"] != lockfile2["content_hash"]
