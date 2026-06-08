from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
)
from sqlalchemy.orm import relationship

from .database import Base


class Package(Base):
    __tablename__ = "packages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False, unique=True, index=True)
    description = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    versions = relationship("PackageVersion", back_populates="package", cascade="all, delete-orphan")


class PackageVersion(Base):
    __tablename__ = "package_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    package_id = Column(Integer, ForeignKey("packages.id", ondelete="CASCADE"), nullable=False)
    version = Column(String, nullable=False)
    major = Column(Integer, nullable=False)
    minor = Column(Integer, nullable=False)
    patch = Column(Integer, nullable=False)
    prerelease = Column(String, default="")
    yanked = Column(Boolean, default=False)
    content_hash = Column(String, nullable=True)
    published_at = Column(DateTime, default=datetime.utcnow)

    package = relationship("Package", back_populates="versions")
    dependencies = relationship("Dependency", back_populates="version_entry", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_versions_semver", "package_id", "major", "minor", "patch"),
        Index("uq_pkg_version", "package_id", "version", unique=True),
    )


class Dependency(Base):
    __tablename__ = "dependencies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    version_id = Column(Integer, ForeignKey("package_versions.id", ondelete="CASCADE"), nullable=False)
    dependency_name = Column(String, nullable=False)
    constraint_spec = Column(String, nullable=False)

    version_entry = relationship("PackageVersion", back_populates="dependencies")

    __table_args__ = (
        Index("idx_deps_version", "version_id"),
        Index("idx_deps_name", "dependency_name"),
    )


class Resolution(Base):
    __tablename__ = "resolutions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    root_requirements = Column(Text, nullable=False)
    lockfile_json = Column(Text, nullable=False)
    success = Column(Boolean, nullable=False)
    conflict_explanation = Column(Text, nullable=True)
    resolved_at = Column(DateTime, default=datetime.utcnow)
