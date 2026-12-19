from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from offerpilot.models import SkillEdge, SkillNode
from offerpilot.services.jd_analyze import TECH_PATTERNS, match_resume_jd

# Soft domain hubs: unmapped tokens that look related can attach here
_DOMAIN_HINTS: list[tuple[str, list[str]]] = [
    ("object_detection", ["detect", "detection", "bbox", "mmdet", "detr", "yolo", "dino"]),
    ("computer_vision", ["vision", "visual", "opencv", "image", "cv"]),
    ("transformer", ["transformer", "vit", "attention", "bert"]),
    ("pytorch", ["torch", "cuda", "gpu train"]),
    ("rag", ["retrieval", "embedding", "vector", "chunk"]),
    ("agent", ["agent", "tool calling", "function call", "langgraph"]),
    ("fastapi", ["api", "rest", "uvicorn"]),
    ("kubernetes", ["k8s", "helm", "pod"]),
]

_MAX_GAPS = 8
_MAX_NODES = 18


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_/]+", "", s.lower())


_ALIAS_CACHE: dict[str, str] | None = None
_ALIAS_CACHE_N: int = -1


def _alias_index(db: Session) -> dict[str, str]:
    global _ALIAS_CACHE, _ALIAS_CACHE_N
    n = db.query(SkillNode).count()
    if _ALIAS_CACHE is not None and _ALIAS_CACHE_N == n:
        return _ALIAS_CACHE
    idx: dict[str, str] = {}
    for node in db.query(SkillNode).all():
        idx[_norm(node.id)] = node.id
        idx[_norm(node.name)] = node.id
        for a in node.aliases or []:
            idx[_norm(str(a))] = node.id
    for t in TECH_PATTERNS:
        key = _norm(t)
        if key in {"postgres", "postgresql"}:
            idx[key] = "postgresql"
        elif key == "k8s":
            idx[key] = "kubernetes"
        elif key in {"yolov5", "yolov8", "yolov9", "yolo"}:
            idx[key] = "yolo"
        elif key in {"objectdetection", "object detection"}:
            idx["objectdetection"] = "object_detection"
        elif key in {"computervision", "computer vision"}:
            idx["computervision"] = "computer_vision"
    _ALIAS_CACHE = idx
    _ALIAS_CACHE_N = n
    return idx


def _extract_resume_skills(resume: dict[str, Any]) -> set[str]:
    raw = list(resume.get("skills") or [])
    blob = " ".join(
        raw
        + [b for e in (resume.get("experiences") or []) for b in (e.get("bullets") or [])]
        + [b for p in (resume.get("projects") or []) for b in (p.get("bullets") or [])]
    ).lower()
    found: set[str] = set()
    for t in TECH_PATTERNS:
        if t in blob or t in " ".join(raw).lower():
            found.add(t)
    for s in raw:
        found.add(str(s))
    return found


# Chinese / display aliases → seed skill ids (before DB alias index)
_CN_ALIASES: dict[str, str] = {
    "向量库": "vector_db",
    "向量数据库": "vector_db",
    "检索增强": "rag",
    "大模型": "llm",
    "大语言模型": "llm",
    "智能体": "agent",
    "提示词": "prompt",
    "提示工程": "prompt",
    "目标检测": "object_detection",
    "计算机视觉": "computer_vision",
    "视觉": "computer_vision",
    "后端": "fastapi",
    "微服务": "kubernetes",
    "模型部署": "model_deploy",
    "推理加速": "tensorrt",
    "异步任务": "celery",
    "单元测试": "pytest",
    "持续集成": "ci_cd",
}


def _extract_target_skills(jd: dict[str, Any]) -> list[str]:
    """Prefer stack_canon / stack / must tech; keep order, drop soft noise."""
    targets: list[str] = []
    for key in ("stack_canon", "_stack_canon"):
        for x in jd.get(key) or []:
            targets.append(str(x))
    for x in jd.get("stack") or []:
        targets.append(str(x))
    for m in (jd.get("must") or [])[:24]:
        text = str(m)
        if len(text) <= 40:
            targets.append(text)
        low = text.lower()
        for t in TECH_PATTERNS:
            if t in low:
                targets.append(t)
        for cn, sid in _CN_ALIASES.items():
            if cn in text:
                targets.append(sid)
    # plus: short tech only
    for p in (jd.get("plus") or [])[:12]:
        text = str(p).strip()
        if len(text) <= 28 and re.search(r"[A-Za-z\u4e00-\u9fff]", text):
            targets.append(text)
            for t in TECH_PATTERNS:
                if t in text.lower():
                    targets.append(t)

    out: list[str] = []
    seen: set[str] = set()
    for t in targets:
        key = _norm(t)
        if not key or key in seen:
            continue
        if len(key) < 2:
            continue
        if len(t) > 48:
            continue
        seen.add(key)
        out.append(t)
    return out


def _map_to_node(token: str, alias_idx: dict[str, str]) -> str | None:
    """Strict-first mapping: CN alias → exact → alias → bounded containment (min len 4)."""
    raw = (token or "").strip()
    if not raw:
        return None
    # Direct Chinese / display alias
    if raw in _CN_ALIASES:
        sid = _CN_ALIASES[raw]
        return alias_idx.get(_norm(sid), sid) if _norm(sid) in alias_idx or sid in alias_idx.values() else sid
    for cn, sid in _CN_ALIASES.items():
        if cn in raw:
            if _norm(sid) in alias_idx or sid in set(alias_idx.values()):
                return alias_idx.get(_norm(sid), sid)
    n = _norm(token)
    if not n:
        return None
    if n in alias_idx:
        return alias_idx[n]
    # Prefer longer alias keys to avoid "go" in "golang" style mistakes handled by seed ids
    candidates: list[tuple[int, str]] = []
    for k, v in alias_idx.items():
        if not k or len(k) < 3:
            continue
        if k == n:
            return v
        if len(k) >= 4 and (k in n or n in k):
            # reject ultra-short containment like "ai" in "fastapi"
            if min(len(k), len(n)) < 4:
                continue
            # ratio guard: avoid "co" matching random
            ratio = min(len(k), len(n)) / max(len(k), len(n))
            if ratio < 0.45 and abs(len(k) - len(n)) > 6:
                continue
            candidates.append((len(k), v))
    if candidates:
        candidates.sort(key=lambda x: -x[0])
        return candidates[0][1]
    # Mine TECH_PATTERNS from long token
    low = raw.lower()
    for t in TECH_PATTERNS:
        if t in low and _norm(t) in alias_idx:
            return alias_idx[_norm(t)]
    return None


def _domain_hub(token: str, alias_idx: dict[str, str]) -> str | None:
    n = _norm(token)
    low = token.lower()
    known = set(alias_idx.values())
    for hub_id, hints in _DOMAIN_HINTS:
        if hub_id not in known and _norm(hub_id) not in alias_idx:
            continue
        if any(h.replace(" ", "") in n or h in low for h in hints):
            return alias_idx.get(_norm(hub_id), hub_id)
    return None


def _prereq_expand(
    db: Session, skill_id: str, have: set[str], depth: int = 4
) -> tuple[list[str], list[dict[str, Any]]]:
    """Return (ordered chain ending with skill, real graph edges used)."""
    chain: list[str] = []
    used_edges: list[dict[str, Any]] = []
    visited: set[str] = set()
    edge_seen: set[tuple[str, str, str]] = set()

    def dfs(sid: str, d: int) -> None:
        if d <= 0 or sid in visited:
            return
        visited.add(sid)
        # 仅 requires 作为前置依赖；co_occurs 不进入学习前置链
        rows = (
            db.query(SkillEdge)
            .filter(SkillEdge.dst_id == sid, SkillEdge.rel == "requires")
            .all()
        )
        rows = sorted(rows, key=lambda e: -float(e.weight or 0))
        for e in rows[:4]:
            key = (e.src_id, e.dst_id, e.rel)
            if key not in edge_seen:
                edge_seen.add(key)
                used_edges.append(
                    {
                        "src": e.src_id,
                        "dst": e.dst_id,
                        "rel": e.rel,
                        "weight": float(e.weight or 0.7),
                    }
                )
            if e.src_id not in have:
                dfs(e.src_id, d - 1)
                if e.src_id not in chain:
                    chain.append(e.src_id)
            elif e.src_id not in chain:
                # keep have nodes that directly support this skill
                chain.append(e.src_id)
        if sid not in chain:
            chain.append(sid)

    dfs(skill_id, depth)
    # stable: prerequisites then target (target last)
    if skill_id in chain:
        chain = [c for c in chain if c != skill_id] + [skill_id]
    return chain, used_edges


def _link_to_have(
    edges: list[dict[str, Any]],
    have_ids: set[str],
    target: str,
    db: Session,
) -> None:
    """仅连接种子图中真实存在的边，禁止捏造高置信 supports。"""
    if any(e["dst"] == target for e in edges):
        return
    for hid in have_ids:
        row = (
            db.query(SkillEdge)
            .filter(SkillEdge.src_id == hid, SkillEdge.dst_id == target)
            .first()
        )
        if row:
            edges.append(
                {
                    "src": hid,
                    "dst": target,
                    "rel": row.rel,
                    "weight": float(row.weight or 0.6),
                }
            )
            return


def _match_gap_boost(match_gaps: list[dict[str, Any]] | None) -> dict[str, float]:
    """从匹配 gaps 给技能 token 加分，强化 must/stack 优先级。"""
    boost: dict[str, float] = {}
    for g in match_gaps or []:
        if not isinstance(g, dict):
            continue
        item = str(g.get("item") or "")
        typ = str(g.get("type") or "")
        weight = 12.0 if typ == "missing_must" else 8.0 if typ == "missing_stack" else 3.0
        key = _norm(item)
        if key:
            boost[key] = max(boost.get(key, 0.0), weight)
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9\+#\.]{1,24}|[\u4e00-\u9fff]{2,12}", item):
            k = _norm(tok)
            if len(k) >= 2:
                boost[k] = max(boost.get(k, 0.0), weight * 0.6)
    return boost


def _rag_path_hints(
    *,
    user_id: str | None,
    role: str,
    missing_names: list[str],
    jd: dict[str, Any],
) -> list[str]:
    if not user_id or not missing_names:
        return []
    try:
        from offerpilot.rag.store import resume_chunk_store

        q = " ".join([role] + missing_names[:6] + [str(x) for x in (jd.get("stack") or [])[:4]])
        hits = resume_chunk_store.retrieve(
            user_id,
            q[:200],
            top_k=4,
            include_jd=True,
            include_knowledge=True,
            doc_types=["knowledge", "jd", "resume"],
        )
        out: list[str] = []
        for h in hits or []:
            t = (h.get("text") or h.get("document") or "").strip()
            if t:
                out.append(t[:320])
        return out[:4]
    except Exception:
        return []


def _rule_learning_path(
    gaps: list[dict[str, Any]],
    *,
    role: str,
) -> list[dict[str, Any]]:
    path: list[dict[str, Any]] = []
    step = 1
    seen: set[str] = set()
    for g in gaps:
        chain = [c for c in (g.get("prereq_chain") or []) if c]
        # 先前置后目标
        ordered = [c for c in chain if c != g.get("skill")] + ([g.get("skill")] if g.get("skill") else [])
        for sid in ordered:
            if not sid or sid in seen:
                continue
            seen.add(sid)
            name = g.get("skill_name") if sid == g.get("skill") else sid
            path.append(
                {
                    "step": step,
                    "skill_id": sid,
                    "title": f"掌握 {name}",
                    "why": f"服务「{role}」缺口优先级 #{g.get('priority')}",
                    "project_hint": (g.get("fix_targets") or ["补充可验证项目证据"])[0],
                    "depends_on": [c for c in ordered[: ordered.index(sid)] if c in seen][-2:],
                }
            )
            step += 1
            if step > 10:
                return path
    return path


def _enhance_with_llm(
    out: dict[str, Any],
    *,
    resume: dict[str, Any],
    jd: dict[str, Any],
    role: str,
    rag_hints: list[str],
) -> dict[str, Any]:
    from offerpilot.services.llm import llm_ready, safe_chat_json
    from offerpilot.services.plain_text import to_chat_plain

    gaps = out.get("gaps") or []
    if not llm_ready() or not gaps:
        out["learning_path"] = _rule_learning_path(gaps, role=role)
        return out

    allowed = {str(n.get("id")) for n in (out.get("nodes") or [])}
    data = safe_chat_json(
        system=(
            "你是资深技术导师。基于差距图谱候选，输出可执行技术路线。"
            "要求：1) learning_path 只使用给定 skill_id 白名单；"
            "2) 顺序体现依赖（先基础后专项），服务目标岗位而非空泛建议；"
            "3) why/project_hint 要具体，可引用检索证据，禁止编造简历没有的经历；"
            "4) 同步润色各缺口 fix_targets。"
            "输出 JSON："
            '{"learning_path":[{"step":1,"skill_id":str,"title":str,"why":str,'
            '"project_hint":str,"depends_on":[str]}],'
            '"gaps":[{"skill":str,"fix_targets":[str]}]}'
        ),
        user=str(
            {
                "role": role,
                "allowed_skill_ids": sorted(allowed),
                "gaps": [
                    {
                        "skill": g.get("skill"),
                        "skill_name": g.get("skill_name"),
                        "prereq_chain": g.get("prereq_chain"),
                        "priority": g.get("priority"),
                        "fix_targets": g.get("fix_targets"),
                    }
                    for g in gaps[:10]
                ],
                "jd": {
                    "must": (jd.get("must") or [])[:10],
                    "stack": (jd.get("stack") or [])[:10],
                },
                "resume_skills": (resume.get("skills") or [])[:16],
                "rag_hints": rag_hints,
            }
        )[:10000],
    )
    if not isinstance(data, dict):
        out["learning_path"] = _rule_learning_path(gaps, role=role)
        return out

    path_in = data.get("learning_path")
    path: list[dict[str, Any]] = []
    if isinstance(path_in, list):
        step = 1
        seen: set[str] = set()
        for item in path_in[:10]:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("skill_id") or "")
            if sid not in allowed or sid in seen:
                continue
            seen.add(sid)
            deps = [d for d in (item.get("depends_on") or []) if str(d) in allowed]
            path.append(
                {
                    "step": step,
                    "skill_id": sid,
                    "title": to_chat_plain(str(item.get("title") or sid))[:80],
                    "why": to_chat_plain(str(item.get("why") or ""))[:160],
                    "project_hint": to_chat_plain(str(item.get("project_hint") or ""))[:160],
                    "depends_on": [str(d) for d in deps][:4],
                }
            )
            step += 1
    out["learning_path"] = path or _rule_learning_path(gaps, role=role)

    polished = data.get("gaps")
    if isinstance(polished, list):
        by_skill = {
            str(g.get("skill")): g.get("fix_targets")
            for g in polished
            if isinstance(g, dict) and g.get("skill")
        }
        for g in out["gaps"]:
            ft = by_skill.get(str(g.get("skill")))
            if isinstance(ft, list) and ft:
                g["fix_targets"] = [to_chat_plain(str(x)) for x in ft[:4] if x]
        out["provider"] = "rules+rag+llm" if rag_hints else "rules+llm"
    elif rag_hints:
        out["provider"] = "rules+rag"
    return out


def build_gap_graph(
    db: Session,
    resume: dict[str, Any],
    jd: dict[str, Any],
    *,
    role_hint: str | None = None,
    user_id: str | None = None,
    match_gaps: list[dict[str, Any]] | None = None,
    match_preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    alias_idx = _alias_index(db)
    known_ids = set(alias_idx.values())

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
        if mid and (mid in known_ids or db.get(SkillNode, mid)):
            if mid not in target_ids:
                target_ids.append(mid)
        else:
            hub = _domain_hub(t, alias_idx)
            if hub and (hub in known_ids or db.get(SkillNode, hub)):
                if hub not in target_ids:
                    target_ids.append(hub)
            else:
                unmapped.append(t)

    # Pre-resolve remaining unmapped via domain hubs BEFORE deciding degrade
    still_unmapped: list[str] = []
    hub_notes: list[str] = []
    for item in unmapped:
        hub = _domain_hub(item, alias_idx)
        if hub and (hub in known_ids or db.get(SkillNode, hub)):
            if hub not in target_ids:
                target_ids.append(hub)
            hub_notes.append(f"{item}→{hub}")
        else:
            still_unmapped.append(item)
    unmapped = still_unmapped

    missing = [t for t in target_ids if t not in have_ids]
    warnings: list[str] = []
    degraded = False
    if hub_notes:
        warnings.append(f"未入表技能已归并到相关图谱节点（{len(hub_notes)}）")

    nodes_map: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []

    def add_node(sid: str, status: str) -> None:
        node = db.get(SkillNode, sid)
        name = node.name if node else sid
        category = node.category if node else None
        prev = nodes_map.get(sid)
        if not prev:
            nodes_map[sid] = {"id": sid, "name": name, "category": category, "status": status}
            return
        rank = {"missing": 3, "prereq": 2, "have": 1}
        if rank.get(status, 0) >= rank.get(str(prev.get("status")), 0):
            nodes_map[sid]["status"] = status

    for hid in have_ids:
        add_node(hid, "have")

    role = role_hint or "目标岗位"

    # 优先复用岗位匹配快照，避免再跑 match（RAG+LLM）
    preview = match_preview if isinstance(match_preview, dict) and match_preview else None
    effective_gaps = match_gaps
    if effective_gaps is None and preview:
        raw_gaps = preview.get("gaps")
        effective_gaps = raw_gaps if isinstance(raw_gaps, list) else []
    if preview is None and effective_gaps is None:
        # 无快照才补算：规则分即可，跳过 polish/retrieve
        preview = match_resume_jd(resume, jd, polish=False, retrieve=False)
        effective_gaps = preview.get("gaps") if isinstance(preview, dict) else []
    elif preview is None:
        preview = {"score": None, "gaps": effective_gaps or [], "breakdown": {}}
    gap_boost = _match_gap_boost(effective_gaps)

    if not missing and not unmapped:
        return {
            "nodes": list(nodes_map.values())[:_MAX_NODES],
            "edges": [],
            "gaps": [],
            "learning_path": [],
            "warnings": warnings or ["未发现明显技能缺口，或 JD 未抽取到可比对技能"],
            "degraded": False,
            "match_preview": preview,
            "provider": "rules",
        }

    # Prefer real seed-graph gaps whenever any mapped missing exists
    if missing:
        scored: list[tuple[float, str]] = []
        for mid in missing:
            node = db.get(SkillNode, mid)
            req_n = (
                db.query(SkillEdge)
                .filter(SkillEdge.dst_id == mid, SkillEdge.rel == "requires")
                .count()
            )
            name_keys = [_norm(mid)]
            if node:
                name_keys.append(_norm(node.name or ""))
                for a in node.aliases or []:
                    name_keys.append(_norm(str(a)))
            boost = max((gap_boost.get(k, 0.0) for k in name_keys if k), default=0.0)
            # must/stack 命中优先，其次依赖深度
            scored.append((boost + float(req_n) * 0.5, mid))
        scored.sort(key=lambda x: (-x[0], x[1]))

        priority = 1
        for score, mid in scored[:_MAX_GAPS]:
            chain, chain_edges = _prereq_expand(db, mid, have_ids)
            if len(chain) > 6:
                chain = chain[-6:]
            for cid in chain:
                st = "missing" if cid == mid else ("have" if cid in have_ids else "prereq")
                add_node(cid, st)
            for ce in chain_edges:
                if ce["src"] in chain or ce["dst"] in chain:
                    edges.append(ce)
                    if ce["src"] in have_ids or ce["src"] in nodes_map:
                        add_node(ce["src"], "have" if ce["src"] in have_ids else "prereq")
                    if ce["dst"] in have_ids or ce["dst"] in nodes_map:
                        add_node(
                            ce["dst"],
                            "have"
                            if ce["dst"] in have_ids
                            else ("missing" if ce["dst"] == mid else "prereq"),
                        )
            _link_to_have(edges, have_ids, mid, db)
            node = db.get(SkillNode, mid)
            skill_label = node.name if node else mid
            why_src = "匹配缺口优先" if score >= 6 else "岗位技能差集"
            gaps.append(
                {
                    "skill": mid,
                    "skill_name": skill_label,
                    "blocks_roles": [role],
                    "prereq_chain": chain,
                    "fix_targets": [
                        f"对照「{role}」补齐 {skill_label} 的可验证项目证据（指标/链路/职责，勿编造）"
                    ],
                    "priority": priority,
                    "priority_reason": why_src,
                }
            )
            priority += 1
        # Leftover unmapped: warn only (do NOT flip whole graph to keyword degrade)
        if unmapped:
            warnings.append(
                f"以下技能暂无图谱节点且无法归并（已跳过孤立点）：{', '.join(unmapped[:6])}"
            )
            unmapped = []
    else:
        # Zero seed hits — last resort keyword chain
        degraded = True
        warnings.append("图谱无匹配节点，已降级为关键词差距链（已生成关联边，建议扩充技能种子）")
        kw_ids: list[str] = []
        for i, item in enumerate(unmapped[:_MAX_GAPS], 1):
            nid = f"kw:{_norm(item)[:40] or i}"
            kw_ids.append(nid)
            nodes_map[nid] = {"id": nid, "name": item, "category": "关键词", "status": "missing"}
            gaps.append(
                {
                    "skill": nid,
                    "skill_name": item,
                    "blocks_roles": [role],
                    "prereq_chain": [nid],
                    "fix_targets": [f"对照 JD 要求核对是否覆盖：{item}"],
                    "priority": i,
                }
            )
        for i in range(1, len(kw_ids)):
            edges.append({"src": kw_ids[i - 1], "dst": kw_ids[i], "rel": "then_learn", "weight": 0.4})
        if have_ids and kw_ids:
            edges.append(
                {
                    "src": next(iter(have_ids)),
                    "dst": kw_ids[0],
                    "rel": "supports",
                    "weight": 0.3,
                }
            )
        unmapped = []

    # Cap nodes: keep have (limited) + all gap-related
    gap_ids = {g["skill"] for g in gaps}
    chain_ids: set[str] = set()
    for g in gaps:
        chain_ids.update(g.get("prereq_chain") or [])
    keep = set(gap_ids) | set(chain_ids)
    have_keep = [h for h in have_ids if h in keep] or list(have_ids)[:4]
    keep |= set(have_keep)
    # also keep edge endpoints that touch keep
    for e in edges:
        if e["src"] in keep or e["dst"] in keep:
            keep.add(e["src"])
            keep.add(e["dst"])

    nodes = [n for n in nodes_map.values() if n["id"] in keep]
    if len(nodes) > _MAX_NODES:
        # prioritize missing/prereq
        nodes.sort(key=lambda n: ({"missing": 0, "prereq": 1, "have": 2}.get(n["status"], 3), n["name"]))
        nodes = nodes[:_MAX_NODES]
        keep = {n["id"] for n in nodes}

    uniq_edges: list[dict[str, Any]] = []
    seen_e: set[tuple[str, str, str]] = set()
    for e in edges:
        if e["src"] not in keep or e["dst"] not in keep:
            continue
        if e["src"] == e["dst"]:
            continue
        key = (e["src"], e["dst"], e["rel"])
        if key in seen_e:
            continue
        seen_e.add(key)
        uniq_edges.append(e)

    # Ensure every missing node has ≥1 edge when possible
    for n in nodes:
        if n["status"] != "missing":
            continue
        if any(e["dst"] == n["id"] or e["src"] == n["id"] for e in uniq_edges):
            continue
        _link_to_have(uniq_edges, {x for x in have_keep if x in keep}, n["id"], db)

    gaps = sorted(gaps, key=lambda g: int(g.get("priority") or 99))[:_MAX_GAPS]
    # re-number priority
    for i, g in enumerate(gaps, 1):
        g["priority"] = i

    out: dict[str, Any] = {
        "nodes": nodes,
        "edges": uniq_edges,
        "gaps": gaps,
        "learning_path": [],
        "warnings": warnings,
        "degraded": degraded,
        "match_preview": preview,
        "provider": "rules",
    }

    missing_names = [str(g.get("skill_name") or g.get("skill") or "") for g in gaps]
    rag_hints = _rag_path_hints(
        user_id=user_id,
        role=role,
        missing_names=missing_names,
        jd=jd,
    )
    if rag_hints:
        out["rag_hint_count"] = len(rag_hints)
        out["provider"] = "rules+rag"

    return _enhance_with_llm(
        out,
        resume=resume,
        jd=jd,
        role=role,
        rag_hints=rag_hints,
    )
