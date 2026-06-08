from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class PackageCreate(BaseModel):
    name: str
    description: str = ""


class PackageResponse(BaseModel):
    id: int
    name: str
    description: str
    created_at: datetime
    versions: list[VersionBrief] = []

    class Config:
        from_attributes = True


class VersionBrief(BaseModel):
    id: int
    version: str
    yanked: bool
    published_at: datetime

    class Config:
        from_attributes = True


PackageResponse.model_rebuild()


class DependencySpec(BaseModel):
    name: str
    constraint: str


class VersionCreate(BaseModel):
    version: str
    dependencies: list[DependencySpec] = []
    content_hash: Optional[str] = None


class VersionResponse(BaseModel):
    id: int
    version: str
    major: int
    minor: int
    patch: int
    prerelease: str
    yanked: bool
    published_at: datetime
    dependencies: list[DependencySpec] = []

    class Config:
        from_attributes = True


class ResolveRequest(BaseModel):
    requirements: dict[str, str]


class GraphNode(BaseModel):
    id: str
    version: str
    status: str  # resolved, conflict, root


class GraphLink(BaseModel):
    source: str
    target: str
    constraint: str
    conflict: bool = False


class GraphData(BaseModel):
    nodes: list[GraphNode]
    links: list[GraphLink]


class ConflictPairSchema(BaseModel):
    package: str
    constraint_a: str
    source_a: str
    path_a: list[str] = []
    constraint_b: str
    source_b: str
    path_b: list[str] = []


class ResolveResponse(BaseModel):
    success: bool
    resolution_id: int
    lockfile: Optional[dict] = None
    conflict_explanation: Optional[str] = None
    conflict_pairs: list[ConflictPairSchema] = []
    graph: Optional[GraphData] = None
    circular_dependencies: list[list[str]] = []
    diamond_dependencies: list[dict] = []


class UpgradeImpactRequest(BaseModel):
    current_requirements: dict[str, str]
    package_to_upgrade: str
    target_version: Optional[str] = None


class PackageChange(BaseModel):
    package: str
    old_version: Optional[str]
    new_version: Optional[str]
    change_type: str  # added, removed, upgraded, downgraded


class ImpactChain(BaseModel):
    target: str
    old_version: Optional[str]
    new_version: Optional[str]
    chain: list[str]
    all_chains: list[list[str]] = []
    reason: str


class ImpactTree(BaseModel):
    package: str
    old_version: Optional[str]
    new_version: Optional[str]
    children: list[ImpactTree] = []


ImpactTree.model_rebuild()


class UpgradeImpactResponse(BaseModel):
    feasible: bool
    new_lockfile: Optional[dict] = None
    changed_packages: list[PackageChange] = []
    impact_chains: list[ImpactChain] = []
    impact_tree: Optional[dict] = None
    conflict_explanation: Optional[str] = None
