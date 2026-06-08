import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Resolution
from ..schemas import (
    ResolveRequest,
    ResolveResponse,
    ConflictPairSchema,
    GraphData,
    GraphNode,
    GraphLink,
)
from ..resolver.pubgrub import PubGrubSolver, PackageSource
from ..lockfile.generator import LockfileGenerator

router = APIRouter(prefix="/api", tags=["resolve"])


@router.post("/resolve", response_model=ResolveResponse)
def resolve_dependencies(req: ResolveRequest, db: Session = Depends(get_db)):
    source = PackageSource(db)
    solver = PubGrubSolver(source)
    result = solver.solve(req.requirements)

    lockfile = None
    graph_data = None

    if result.success:
        generator = LockfileGenerator(db)
        lockfile = generator.generate(result.decisions, req.requirements)
        graph_data = _build_graph(result.decisions, req.requirements, source)
    else:
        graph_data = _build_conflict_graph(req.requirements, source)

    resolution = Resolution(
        root_requirements=json.dumps(req.requirements),
        lockfile_json=json.dumps(lockfile) if lockfile else "{}",
        success=result.success,
        conflict_explanation=result.explanation if not result.success else None,
    )
    db.add(resolution)
    db.commit()
    db.refresh(resolution)

    return ResolveResponse(
        success=result.success,
        resolution_id=resolution.id,
        lockfile=lockfile,
        conflict_explanation=result.explanation if not result.success else None,
        conflict_pairs=[ConflictPairSchema(**p) for p in result.conflict_pairs] if result.conflict_pairs else [],
        graph=graph_data,
        circular_dependencies=result.circular_dependencies,
        diamond_dependencies=result.diamond_dependencies,
    )


@router.get("/resolutions/{resolution_id}")
def get_resolution(resolution_id: int, db: Session = Depends(get_db)):
    res = db.query(Resolution).filter(Resolution.id == resolution_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Resolution not found")
    return {
        "id": res.id,
        "success": res.success,
        "root_requirements": json.loads(res.root_requirements),
        "lockfile": json.loads(res.lockfile_json),
        "conflict_explanation": res.conflict_explanation,
        "resolved_at": res.resolved_at.isoformat() if res.resolved_at else None,
    }


def _build_graph(
    decisions: dict, requirements: dict, source: PackageSource
) -> GraphData:
    nodes = []
    links = []

    nodes.append(GraphNode(id="$root", version="*", status="root"))

    for pkg_name, version in decisions.items():
        status = "root" if pkg_name in requirements else "resolved"
        nodes.append(GraphNode(id=pkg_name, version=str(version), status=status))

    for pkg_name in requirements:
        links.append(GraphLink(
            source="$root",
            target=pkg_name,
            constraint=requirements[pkg_name],
            conflict=False,
        ))

    for pkg_name, version in decisions.items():
        deps = source.get_dependencies(pkg_name, version)
        for dep_name, constraint_spec in deps:
            links.append(GraphLink(
                source=pkg_name,
                target=dep_name,
                constraint=constraint_spec,
                conflict=False,
            ))

    return GraphData(nodes=nodes, links=links)


def _build_conflict_graph(requirements: dict, source: PackageSource) -> GraphData:
    nodes = [GraphNode(id="$root", version="*", status="root")]
    links = []

    visited = set()
    for pkg_name, constraint_spec in requirements.items():
        _explore_package(pkg_name, source, nodes, links, visited)
        links.append(GraphLink(
            source="$root",
            target=pkg_name,
            constraint=constraint_spec,
            conflict=False,
        ))

    return GraphData(nodes=nodes, links=links)


def _explore_package(pkg_name, source, nodes, links, visited, depth=0):
    if pkg_name in visited or depth > 5:
        return
    visited.add(pkg_name)

    versions = source.available_versions(pkg_name)
    if versions:
        nodes.append(GraphNode(id=pkg_name, version=str(versions[0]), status="conflict"))
        deps = source.get_dependencies(pkg_name, versions[0])
        for dep_name, constraint_spec in deps:
            links.append(GraphLink(
                source=pkg_name,
                target=dep_name,
                constraint=constraint_spec,
                conflict=True,
            ))
            _explore_package(dep_name, source, nodes, links, visited, depth + 1)
    else:
        nodes.append(GraphNode(id=pkg_name, version="?", status="conflict"))
