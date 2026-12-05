import ipaddress

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain.common import jdump
from src.domain.findings import node_risk
from src.domain.schemas import AssetIn, AssetOut, AssetPatch, PortIn, PortOut
from src.server import serialize
from src.server.deps import get_or_404, get_project, require_auth

router = APIRouter(prefix="/projects/{project_id}/assets", tags=["assets"], dependencies=[Depends(require_auth)])


def _validate(data: dict) -> None:
    ip = data.get("ip_address")
    if ip:
        try:
            ipaddress.ip_address(ip)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"IP inválido: {ip}") from exc
    if data.get("url") and not data["url"].startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="A URL deve começar com http:// ou https://")


@router.get("", response_model=list[AssetOut])
def list_assets(
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
    q: str | None = Query(None, max_length=200),
):
    query = db.query(models.Node).filter_by(project_id=project.id)
    if q:
        like = f"%{q}%"
        query = query.filter(
            models.Node.ip_address.like(like)
            | models.Node.hostname.like(like)
            | models.Node.url.like(like)
            | models.Node.os_info.like(like)
        )
    nodes = query.all()
    nodes.sort(key=lambda n: _sort_key(n))
    return serialize.assets_list(db, project.id, nodes)


def _sort_key(n: models.Node):
    try:
        return (0, int(ipaddress.ip_address(n.ip_address)), "")
    except (ValueError, TypeError):
        return (1, 0, n.url or n.hostname or "")


@router.post("", response_model=AssetOut, status_code=201)
def create_asset(payload: AssetIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    data = payload.model_dump()
    if not (data["ip_address"] or data["hostname"] or data["url"]):
        raise HTTPException(status_code=422, detail="Informe IP, hostname ou URL.")
    _validate(data)
    if (
        data["ip_address"]
        and db.query(models.Node).filter_by(project_id=project.id, ip_address=data["ip_address"]).first()
    ):
        raise HTTPException(status_code=409, detail="Já existe um ativo com esse IP.")
    data["tags"] = jdump(data["tags"])
    node = models.Node(project_id=project.id, **data)
    db.add(node)
    db.commit()
    db.refresh(node)
    return serialize.assets_list(db, project.id, [node])[0]


@router.get("/graph")
def graph(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    """Cytoscape elements grouped by /24 (IPv4) or /64 (IPv6) subnet; web assets by domain."""
    nodes = db.query(models.Node).filter_by(project_id=project.id).all()
    risk = node_risk(db, project.id)
    elements, groups = [], {}
    for n in nodes:
        group = "Outros"
        try:
            ip = ipaddress.ip_address(n.ip_address)
            net = ipaddress.ip_network(f"{ip}/{24 if ip.version == 4 else 64}", strict=False)
            group = str(net)
        except (ValueError, TypeError):
            if n.hostname or n.url:
                host = (n.hostname or n.url.split("//")[-1].split("/")[0]).split(":")[0]
                group = ".".join(host.split(".")[-2:]) if "." in host else host
        gid = f"g:{group}"
        groups.setdefault(gid, {"data": {"id": gid, "label": group, "type": "group", "count": 0}})
        groups[gid]["data"]["count"] += 1
        elements.append(
            {
                "data": {
                    "id": f"n:{n.id}",
                    "parent": gid,
                    "label": serialize.asset_label(n),
                    "hostname": n.hostname,
                    "type": "asset",
                    "db_id": n.id,
                    "risk": risk.get(n.id) or "none",
                    "open_ports": sum(1 for p in n.ports if p.state == "open"),
                    "in_scope": n.in_scope,
                }
            }
        )
    return {"elements": list(groups.values()) + elements}


@router.get("/{asset_id}", response_model=AssetOut)
def read_asset(asset_id: int, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    node = get_or_404(db, models.Node, asset_id, project.id, "Ativo")
    return serialize.assets_list(db, project.id, [node], with_ports=True)[0]


@router.patch("/{asset_id}", response_model=AssetOut)
def update_asset(
    asset_id: int, payload: AssetPatch, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    node = get_or_404(db, models.Node, asset_id, project.id, "Ativo")
    data = payload.model_dump(exclude_unset=True)
    _validate(data)
    if "tags" in data:
        data["tags"] = jdump(data["tags"] or [])
    for k, v in data.items():
        setattr(node, k, v)
    db.query(models.NodeExplanation).filter_by(node_id=node.id).update({"invalidated": True})
    db.commit()
    return serialize.assets_list(db, project.id, [node], with_ports=True)[0]


@router.delete("/{asset_id}", status_code=204)
def delete_asset(asset_id: int, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    node = get_or_404(db, models.Node, asset_id, project.id, "Ativo")
    db.delete(node)
    db.commit()


@router.post("/{asset_id}/ports", response_model=PortOut, status_code=201)
def add_port(
    asset_id: int, payload: PortIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    node = get_or_404(db, models.Node, asset_id, project.id, "Ativo")
    if (
        db.query(models.Port)
        .filter_by(node_id=node.id, port_number=payload.port_number, protocol=payload.protocol)
        .first()
    ):
        raise HTTPException(status_code=409, detail="Essa porta já existe no ativo.")
    p = models.Port(node_id=node.id, **payload.model_dump())
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


@router.delete("/{asset_id}/ports/{port_id}", status_code=204)
def delete_port(
    asset_id: int, port_id: int, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    node = get_or_404(db, models.Node, asset_id, project.id, "Ativo")
    port = db.get(models.Port, port_id)
    if port is None or port.node_id != node.id:
        raise HTTPException(status_code=404, detail="Porta não encontrada.")
    db.delete(port)
    db.commit()
