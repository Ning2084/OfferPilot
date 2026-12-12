from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from offerpilot.models import SkillEdge, SkillNode
from offerpilot.services.jd_analyze import TECH_PATTERNS, match_resume_jd


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_/]+", "", s.lower())


def _alias_index(db: Session) -> dict[str, str]:
    idx: dict[str, str] = {}
    for n in db.query(SkillNode).all():
        idx[_norm(n.id)] = n.id
        idx[_norm(n.name)] = n.id
        for a in n.aliases or []:
            idx[_norm(str(a))] = n.id
    # also map common tech patterns
    for t in TECH_PATTERNS:
        key = _norm(t)
        if key in {"postgres", "postgresql"} and "postgresql" in idx.values():
            idx[key] = "postgresql"
        elif key == "k8s":
            idx[key] = "kubernetes"
        elif key in idx:
            continue
        elif key.replace(".", "") in idx:
            idx[key] = idx[key.replace(".", "")]
    return idx


def _extract_resume_skills(resume: dict[str, Any]) -> set[str]:
    raw = list(resume.get("skills") or [])
    blob = " ".join(
        raw
        + [b for e in (resume.get("experiences") or []) for b in (e.get("bullets") or [])]
        + [b for p in (resume.get("projects") or []) for b in (p.get("bullets") or [])]
    ).lower()
    found = set()
    for t in TECH_PATTERNS:
        if t in blob or t in " ".join(raw).lower():
            found.add(t)
    for s in raw:
        found.add(_norm(s))
    return found


def _extract_target_skills(jd: dict[str, Any]) -> list[str]:
    targets: list[str] = []
    for x in (jd.get("stack") or []):
        targets.append(str(x))
    for m in (jd.get("must") or [])[:20]:
        for t in TECH_PATTERNS:
            if t in str(m).lower():
                targets.append(t)
    # unique preserve order
    out: list[str] = []
    for t in targets:
        if t not in out:
            out.append(t)
    return out


def _map_to_node(token: str, alias_idx: dict[str, str]) -> str | None:
    n = _norm(token)
    if n in alias_idx:
        return alias_idx[n]
    for k, v in alias_idx.items():
        if k and (k in n or n in k):
            return v
    return None


def _prereq_chain(db: Session, skill_id: str, have: set[str], depth: int = 4) -> list[str]:
    """Return prerequisites first, then skill itself."""
    chain: list[str] = []
    visited: set[str] = set()

    def dfs(sid: str, d: int) -> None:
        if d <= 0 or sid in visited:
            return
        visited.add(sid)
        edges = (
            db.query(SkillEdge)
            .filter(SkillEdge.dst_id == sid, SkillEdge.rel == "requires")
            .order_by(SkillEdge.weight.desc())
            .all()
        )
        for e in edges:
            if e.src_id not in have:
                dfs(e.src_id, d - 1)
                if e.src_id not in chain:
                    chain.append(e.src_id)
        if sid not in chain:
            chain.append(sid)

    dfs(skill_id, depth)
    return chain


def build_gap_graph(
    db: Session,
    resume: dict[str, Any],
    jd: dict[str, Any],
    *,
    role_hint: str | None = None,
) -> dict[str, Any]:
    alias_idx = _alias_index(db)
    have_raw = _extract_resume_skills(resume)
    have_ids: set[str] = set()
    for h in have_raw:
        mid = _map_to_node(h, alias_idx)
        if mid:
            have_ids.add(mid)

    targets = _extract_target_skills(jd)
    target_ids: list[str] = []
    unmapped: list[str] = []
    for t in targets:
        mid = _map_to_node(t, alias_idx)
        if mid:
            if mid not in target_ids:
                target_ids.append(mid)
        else:
            unmapped.append(t)

    missing = [t for t in target_ids if t not in have_ids]
    warnings: list[str] = []
    degraded = False

    nodes_map: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []

    def add_node(sid: str, status: str) -> None:
        node = db.get(SkillNode, sid)
        name = node.name if node else sid
        category = node.category if node else None
        if sid not in nodes_map or status == "missing":
            nodes_map[sid] = {
                "id": sid,
                "name": name,
                "category": category,
                "status": status,
            }
        elif nodes_map[sid]["status"] == "have" and status == "prereq":
            pass
        elif nodes_map[sid]["status"] != "missing":
            nodes_map[sid]["status"] = status

    for hid in have_ids:
        add_node(hid, "have")

    role = role_hint or "目标岗位"

    if not missing and not unmapped:
        # still return have nodes for visualization
        return {
            "nodes": list(nodes_map.values()),
            "edges": [],
            "gaps": [],
            "warnings": ["未发现明显技能缺口，或 JD 未抽取到可比对技能"],
            "degraded": False,
            "match_preview": match_resume_jd(resume, jd),
        }

    if missing:
        # priority by max requires-edge weight into this skill
        scored: list[tuple[float, str]] = []
        for mid in missing:
            w = (
                db.query(SkillEdge)
                .filter(SkillEdge.dst_id == mid, SkillEdge.rel == "requires")
                .count()
            )
            scored.append((float(w), mid))
        scored.sort(key=lambda x: (-x[0], x[1]))

        priority = 1
        for _, mid in scored:
            chain = _prereq_chain(db, mid, have_ids)
            for i, cid in enumerate(chain):
                st = "missing" if cid == mid else ("have" if cid in have_ids else "prereq")
                add_node(cid, st)
                if i > 0:
                    edges.append(
                        {
                            "src": chain[i - 1],
                            "dst": cid,
                            "rel": "requires",
                            "weight": 0.8,
                        }
                    )
            node = db.get(SkillNode, mid)
            gaps.append(
                {
                    "skill": mid,
                    "skill_name": node.name if node else mid,
                    "blocks_roles": [role],
                    "prereq_chain": chain,
                    "fix_targets": [
                        f"建议在项目/工作经历中补充与 {node.name if node else mid} 相关的可量化结果（勿编造）"
                    ],
                    "priority": priority,
                }
            )
            priority += 1
    else:
        degraded = True
        warnings.append("图谱无匹配节点，已降级为关键词差距链")
        for i, item in enumerate(unmapped[:12], 1):
            nid = _norm(item)[:32] or f"kw{i}"
            nodes_map[nid] = {"id": nid, "name": item, "category": "关键词", "status": "missing"}
            gaps.append(
                {
                    "skill": nid,
                    "skill_name": item,
                    "blocks_roles": [role],
                    "prereq_chain": [nid],
                    "fix_targets": [f"建议对照 JD 要求核对是否覆盖：{item}"],
                    "priority": i,
                }
            )

    if unmapped and missing:
        warnings.append(f"部分 JD 技能未入图谱，已忽略或仅作提示：{', '.join(unmapped[:6])}")

    # dedupe edges
    seen_e = set()
    uniq_edges = []
    for e in edges:
        key = (e["src"], e["dst"], e["rel"])
        if key in seen_e:
            continue
        seen_e.add(key)
        uniq_edges.append(e)

    return {
        "nodes": list(nodes_map.values()),
        "edges": uniq_edges,
        "gaps": gaps,
        "warnings": warnings,
        "degraded": degraded,
        "match_preview": match_resume_jd(resume, jd),
    }
