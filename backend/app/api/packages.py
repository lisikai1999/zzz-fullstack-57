from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
import hashlib
import json

from ..database import get_db
from ..models import Package, PackageVersion, Dependency
from ..schemas import (
    PackageCreate,
    PackageResponse,
    VersionCreate,
    VersionResponse,
    VersionBrief,
    DependencySpec,
)
from ..semver.version import Version

router = APIRouter(prefix="/api/packages", tags=["packages"])


@router.get("", response_model=list[PackageResponse])
def list_packages(db: Session = Depends(get_db)):
    packages = db.query(Package).all()
    results = []
    for pkg in packages:
        results.append(PackageResponse(
            id=pkg.id,
            name=pkg.name,
            description=pkg.description,
            created_at=pkg.created_at,
            versions=[
                VersionBrief(
                    id=v.id,
                    version=v.version,
                    yanked=v.yanked,
                    published_at=v.published_at,
                )
                for v in pkg.versions
            ],
        ))
    return results


@router.post("", response_model=PackageResponse, status_code=201)
def create_package(data: PackageCreate, db: Session = Depends(get_db)):
    existing = db.query(Package).filter(Package.name == data.name).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Package '{data.name}' already exists")
    pkg = Package(name=data.name, description=data.description)
    db.add(pkg)
    db.commit()
    db.refresh(pkg)
    return PackageResponse(
        id=pkg.id,
        name=pkg.name,
        description=pkg.description,
        created_at=pkg.created_at,
        versions=[],
    )


@router.get("/{name}", response_model=PackageResponse)
def get_package(name: str, db: Session = Depends(get_db)):
    pkg = db.query(Package).filter(Package.name == name).first()
    if not pkg:
        raise HTTPException(status_code=404, detail=f"Package '{name}' not found")
    return PackageResponse(
        id=pkg.id,
        name=pkg.name,
        description=pkg.description,
        created_at=pkg.created_at,
        versions=[
            VersionBrief(
                id=v.id,
                version=v.version,
                yanked=v.yanked,
                published_at=v.published_at,
            )
            for v in pkg.versions
        ],
    )


@router.post("/{name}/versions", response_model=VersionResponse, status_code=201)
def publish_version(name: str, data: VersionCreate, db: Session = Depends(get_db)):
    pkg = db.query(Package).filter(Package.name == name).first()
    if not pkg:
        raise HTTPException(status_code=404, detail=f"Package '{name}' not found")

    try:
        v = Version.parse(data.version)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    existing = (
        db.query(PackageVersion)
        .filter(PackageVersion.package_id == pkg.id, PackageVersion.version == data.version)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail=f"Version '{data.version}' already exists for '{name}'")

    pv = PackageVersion(
        package_id=pkg.id,
        version=data.version,
        major=v.major,
        minor=v.minor,
        patch=v.patch,
        prerelease=".".join(v.prerelease) if v.prerelease else "",
        content_hash=data.content_hash or _generate_content_hash(
            name, data.version, data.dependencies
        ),
    )
    db.add(pv)
    db.flush()

    for dep in data.dependencies:
        d = Dependency(
            version_id=pv.id,
            dependency_name=dep.name,
            constraint_spec=dep.constraint,
        )
        db.add(d)

    db.commit()
    db.refresh(pv)

    return VersionResponse(
        id=pv.id,
        version=pv.version,
        major=pv.major,
        minor=pv.minor,
        patch=pv.patch,
        prerelease=pv.prerelease,
        yanked=pv.yanked,
        published_at=pv.published_at,
        dependencies=[
            DependencySpec(name=d.dependency_name, constraint=d.constraint_spec)
            for d in pv.dependencies
        ],
    )


@router.delete("/{name}/versions/{version}")
def yank_version(name: str, version: str, db: Session = Depends(get_db)):
    pkg = db.query(Package).filter(Package.name == name).first()
    if not pkg:
        raise HTTPException(status_code=404, detail=f"Package '{name}' not found")
    pv = (
        db.query(PackageVersion)
        .filter(PackageVersion.package_id == pkg.id, PackageVersion.version == version)
        .first()
    )
    if not pv:
        raise HTTPException(status_code=404, detail=f"Version '{version}' not found")
    pv.yanked = True
    db.commit()
    return {"detail": f"Version {version} of {name} has been yanked"}


@router.post("/{name}/versions/{version}/verify")
def verify_content(name: str, version: str, content_hash: str, db: Session = Depends(get_db)):
    pkg = db.query(Package).filter(Package.name == name).first()
    if not pkg:
        raise HTTPException(status_code=404, detail=f"Package '{name}' not found")
    pv = (
        db.query(PackageVersion)
        .filter(PackageVersion.package_id == pkg.id, PackageVersion.version == version)
        .first()
    )
    if not pv:
        raise HTTPException(status_code=404, detail=f"Version '{version}' not found")
    matches = pv.content_hash == content_hash
    return {
        "package": name,
        "version": version,
        "matches": matches,
        "stored_hash": pv.content_hash,
    }


def _generate_content_hash(name: str, version: str, deps: list[DependencySpec]) -> str:
    deps_json = json.dumps(
        sorted([{"name": d.name, "constraint": d.constraint} for d in deps], key=lambda x: x["name"]),
        sort_keys=True,
        separators=(",", ":"),
    )
    content = f"{name}@{version}:{deps_json}"
    return f"sha256:{hashlib.sha256(content.encode()).hexdigest()}"
