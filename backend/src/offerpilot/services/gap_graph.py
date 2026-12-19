"""差距图谱：资深技术链路为中心；默认 LLM（≈30s）；无关简历基础节点不上图。"""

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
_LLM_TIMEOUT = 30.0
_LLM_MAX_TOKENS = 1600

# Role → default senior chain (seed ids) when LLM unavailable
_ROLE_SENIOR_DEFAULTS: list[tuple[tuple[str, ...], list[str]]] = [
    (
        ("后端", "backend", "python", "fastapi", "服务端"),
        ["python", "http", "fastapi", "sql", "postgresql", "redis", "docker", "kubernetes", "ci_cd"],
    ),
    (
        ("java", "spring"),
        ["java", "spring", "sql", "mysql", "redis", "docker", "kubernetes"],
    ),
    (
        ("前端", "frontend", "react"),
        ["typescript", "react", "http", "git", "ci_cd"],
    ),
    (
        ("视觉", "检测", "cv", "detection", "yolo", "detr"),
        ["python", "pytorch", "opencv", "computer_vision", "object_detection", "yolo", "cuda", "onnx"],
    ),
    (
        ("agent", "llm", "rag", "大模型"),
        ["python", "llm", "prompt", "vector_db", "rag", "langchain", "langgraph", "agent", "fastapi"],
    ),
]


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
        if not key or key in seen or len(key) < 2 or len(t) > 48:
            continue
        seen.add(key)
        out.append(t)
    return out


def _map_to_node(token: str, alias_idx: dict[str, str]) -> str | None:
    raw = (token or "").strip()
    if not raw:
        return None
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
    candidates: list[tuple[int, str]] = []
    for k, v in alias_idx.items():
        if not k or len(k) < 3:
            continue
        if k == n:
            return v
        if len(k) >= 4 and (k in n or n in k):
            if min(len(k), len(n)) < 4:
                continue
            ratio = min(len(k), len(n)) / max(len(k), len(n))
            if ratio < 0.45 and abs(len(k) - len(n)) > 6:
                continue
            candidates.append((len(k), v))
    if candidates:
        candidates.sort(key=lambda x: -x[0])
        return candidates[0][1]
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
    chain: list[str] = []
    used_edges: list[dict[str, Any]] = []
    visited: set[str] = set()
    edge_seen: set[tuple[str, str, str]] = set()

    def dfs(sid: str, d: int) -> None:
        if d <= 0 or sid in visited:
            return
        visited.add(sid)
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
                chain.append(e.src_id)
        if sid not in chain:
            chain.append(sid)

    dfs(skill_id, depth)
    if skill_id in chain:
        chain = [c for c in chain if c != skill_id] + [skill_id]
    return chain, used_edges


def _match_gap_boost(match_gaps: list[dict[str, Any]] | None) -> dict[str, float]:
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


def _seed_catalog(db: Session) -> list[dict[str, str]]:
    rows = db.query(SkillNode).all()
    return [
        {"id": r.id, "name": r.name or r.id, "category": str(r.category or "")}
        for r in rows
    ]


def _resume_brief(resume: dict[str, Any]) -> dict[str, Any]:
    bullets: list[str] = []
    for e in (resume.get("experiences") or [])[:4]:
        for b in (e.get("bullets") or [])[:3]:
            bullets.append(str(b)[:120])
    for p in (resume.get("projects") or [])[:3]:
        for b in (p.get("bullets") or [])[:2]:
            bullets.append(str(b)[:120])
    return {
        "skills": list(resume.get("skills") or [])[:24],
        "bullets": bullets[:12],
    }


def _role_default_chain(role: str, known: set[str]) -> list[str]:
    low = (role or "").lower()
    for keys, chain in _ROLE_SENIOR_DEFAULTS:
        if any(k.lower() in low or k in (role or "") for k in keys):
            return [s for s in chain if s in known]
    return [s for s in _ROLE_SENIOR_DEFAULTS[0][1] if s in known]


def _rule_learning_path(gaps: list[dict[str, Any]], *, role: str) -> list[dict[str, Any]]:
    path: list[dict[str, Any]] = []
    step = 1
    seen: set[str] = set()
    for g in gaps:
        chain = [c for c in (g.get("prereq_chain") or []) if c]
        ordered = [c for c in chain if c != g.get("skill")] + (
            [g.get("skill")] if g.get("skill") else []
        )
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


def _dedupe_edges(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    uniq: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for e in edges:
        src, dst = str(e.get("src") or ""), str(e.get("dst") or "")
        rel = str(e.get("rel") or "requires")
        if not src or not dst or src == dst:
            continue
        key = (src, dst, rel)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(
            {
                "src": src,
                "dst": dst,
                "rel": rel,
                "weight": float(e.get("weight") or 0.7),
            }
        )
    return uniq


def _prune_senior_centric(
    *,
    senior_ids: set[str],
    senior_order: list[str],
    have_ids: set[str],
    nodes_map: dict[str, dict[str, Any]],
    edges: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep all senior nodes; keep have only if edged to senior subgraph; drop isolates."""
    edges = _dedupe_edges(edges)
    # Ensure consecutive seniors stay linked so seniors are rarely orphaned
    senior_list = [s for s in senior_order if s in senior_ids and s in nodes_map]
    if not senior_list:
        senior_list = [s for s in senior_ids if s in nodes_map]
    for i in range(1, len(senior_list)):
        a, b = senior_list[i - 1], senior_list[i]
        if not any(
            (e["src"] == a and e["dst"] == b) or (e["src"] == b and e["dst"] == a) for e in edges
        ):
            edges.append({"src": a, "dst": b, "rel": "then_learn", "weight": 0.45})

    # Have kept only when connected to a senior endpoint
    keep_have: set[str] = set()
    for e in edges:
        src, dst = e["src"], e["dst"]
        if src in have_ids and (dst in senior_ids or dst in have_ids):
            if dst in senior_ids or src in senior_ids:
                keep_have.add(src)
        if dst in have_ids and src in senior_ids:
            keep_have.add(dst)
        if src in have_ids and dst in senior_ids:
            keep_have.add(src)

    keep = set(senior_ids) | keep_have
    edges = [e for e in edges if e["src"] in keep and e["dst"] in keep]

    # Degree filter: drop non-senior with degree 0; seniors always kept
    degree: dict[str, int] = {k: 0 for k in keep}
    for e in edges:
        degree[e["src"]] = degree.get(e["src"], 0) + 1
        degree[e["dst"]] = degree.get(e["dst"], 0) + 1
    keep = {nid for nid in keep if nid in senior_ids or degree.get(nid, 0) > 0}
    edges = [e for e in edges if e["src"] in keep and e["dst"] in keep]

    nodes = [nodes_map[nid] for nid in keep if nid in nodes_map]
    if len(nodes) > _MAX_NODES:
        nodes.sort(
            key=lambda n: (
                0 if n["id"] in senior_ids else 1,
                {"missing": 0, "prereq": 1, "have": 2}.get(n["status"], 3),
                n["name"],
            )
        )
        nodes = nodes[:_MAX_NODES]
        keep = {n["id"] for n in nodes}
        # re-add then_learn among remaining seniors
        seniors = [n["id"] for n in nodes if n["id"] in senior_ids]
        edges = [e for e in edges if e["src"] in keep and e["dst"] in keep]
        for i in range(1, len(seniors)):
            a, b = seniors[i - 1], seniors[i]
            if not any(e["src"] == a and e["dst"] == b for e in edges):
                edges.append({"src": a, "dst": b, "rel": "then_learn", "weight": 0.45})
    return nodes, _dedupe_edges(edges)


def _node_meta(db: Session, sid: str) -> tuple[str, str | None]:
    node = db.get(SkillNode, sid)
    if node:
        return node.name or sid, node.category
    return sid, None


def _llm_senior_graph(
    *,
    db: Session,
    resume: dict[str, Any],
    jd: dict[str, Any],
    role: str,
    have_ids: set[str],
    catalog: list[dict[str, str]],
    rag_hints: list[str],
    match_gaps: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """Single senior-perspective call (~30s). Returns assembled pieces or None."""
    from offerpilot.services.llm import llm_ready, safe_chat_json
    from offerpilot.services.plain_text import to_chat_plain

    if not llm_ready():
        return None

    allowed = {c["id"] for c in catalog}
    have_list = sorted(have_ids & allowed)
    data = safe_chat_json(
        system=(
            "你是目标岗位的资深工程师兼技术导师。"
            "任务：画出该岗位核心技术链路，并对照候选人简历给出可执行补齐建议。"
            "硬约束："
            "1) senior_chain / edges / bridges / learning_path 的 skill_id 只能来自白名单；"
            "2) senior_chain 是岗位核心能力有序列表（6~10 个），即使简历没有也要保留；"
            "3) bridges 只能从简历已有技能(have_ids)连到资深节点，禁止伪造已有能力；"
            "4) edges 描述资深节点之间的 requires 或 then_learn；"
            "5) why/project_hint/fix_targets 必须具体，禁止空泛「多做项目」，禁止编造简历没有的经历；"
            "6) 不要输出关键词降级链。"
            "输出 JSON："
            '{"senior_chain":[str],'
            '"edges":[{"src":str,"dst":str,"rel":"requires|then_learn","weight":0.0~1.0}],'
            '"bridges":[{"src":str,"dst":str,"rel":"supports","weight":0.0~1.0}],'
            '"gaps":[{"skill":str,"fix_targets":[str],"why":str}],'
            '"learning_path":[{"step":1,"skill_id":str,"title":str,"why":str,'
            '"project_hint":str,"depends_on":[str]}]}'
        ),
        user=str(
            {
                "role": role,
                "whitelist": catalog[:80],
                "have_ids": have_list,
                "resume": _resume_brief(resume),
                "jd": {
                    "title": jd.get("title") or jd.get("role") or role,
                    "must": (jd.get("must") or [])[:12],
                    "stack": (jd.get("stack") or [])[:12],
                },
                "match_gaps": (match_gaps or [])[:10],
                "rag_hints": rag_hints[:4],
            }
        )[:11000],
        timeout=_LLM_TIMEOUT,
        max_tokens=_LLM_MAX_TOKENS,
    )
    if not isinstance(data, dict):
        return None

    senior_chain: list[str] = []
    for sid in data.get("senior_chain") or []:
        s = str(sid)
        if s in allowed and s not in senior_chain:
            senior_chain.append(s)
    if len(senior_chain) < 3:
        return None

    edges: list[dict[str, Any]] = []
    for raw in data.get("edges") or []:
        if not isinstance(raw, dict):
            continue
        src, dst = str(raw.get("src") or ""), str(raw.get("dst") or "")
        if src not in allowed or dst not in allowed:
            continue
        rel = str(raw.get("rel") or "requires")
        if rel not in {"requires", "then_learn", "supports", "co_occurs"}:
            rel = "then_learn"
        edges.append({"src": src, "dst": dst, "rel": rel, "weight": float(raw.get("weight") or 0.7)})

    for raw in data.get("bridges") or []:
        if not isinstance(raw, dict):
            continue
        src, dst = str(raw.get("src") or ""), str(raw.get("dst") or "")
        if src not in have_ids or dst not in allowed:
            continue
        edges.append(
            {
                "src": src,
                "dst": dst,
                "rel": str(raw.get("rel") or "supports"),
                "weight": float(raw.get("weight") or 0.55),
            }
        )

    # Prefer real seed requires when both ends are seniors
    for sid in senior_chain:
        _chain, seed_edges = _prereq_expand(db, sid, have_ids, depth=2)
        for se in seed_edges:
            if se["src"] in allowed and se["dst"] in allowed:
                edges.append(se)

    gaps_out: list[dict[str, Any]] = []
    llm_gaps = data.get("gaps") if isinstance(data.get("gaps"), list) else []
    by_fix = {
        str(g.get("skill")): g
        for g in llm_gaps
        if isinstance(g, dict) and g.get("skill")
    }
    priority = 1
    for sid in senior_chain:
        if sid in have_ids:
            continue
        name, _cat = _node_meta(db, sid)
        ginfo = by_fix.get(sid) or {}
        ft = ginfo.get("fix_targets") if isinstance(ginfo.get("fix_targets"), list) else None
        why = to_chat_plain(str(ginfo.get("why") or f"「{role}」核心能力缺口"))[:160]
        gaps_out.append(
            {
                "skill": sid,
                "skill_name": name,
                "blocks_roles": [role],
                "prereq_chain": [sid],
                "fix_targets": (
                    [to_chat_plain(str(x))[:160] for x in (ft or [])[:4] if x]
                    or [f"对照「{role}」补齐 {name} 的可验证项目证据（指标/链路/职责，勿编造）"]
                ),
                "priority": priority,
                "priority_reason": why,
            }
        )
        priority += 1
        if priority > _MAX_GAPS:
            break

    path: list[dict[str, Any]] = []
    path_in = data.get("learning_path")
    if isinstance(path_in, list):
        step = 1
        seen: set[str] = set()
        for item in path_in[:10]:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("skill_id") or "")
            if sid not in allowed or sid in seen:
                continue
            if sid in have_ids and sid not in senior_chain:
                continue
            seen.add(sid)
            deps = [str(d) for d in (item.get("depends_on") or []) if str(d) in allowed][:4]
            path.append(
                {
                    "step": step,
                    "skill_id": sid,
                    "title": to_chat_plain(str(item.get("title") or sid))[:80],
                    "why": to_chat_plain(str(item.get("why") or ""))[:160],
                    "project_hint": to_chat_plain(str(item.get("project_hint") or ""))[:160],
                    "depends_on": deps,
                }
            )
            step += 1

    return {
        "senior_chain": senior_chain,
        "edges": edges,
        "gaps": gaps_out,
        "learning_path": path or _rule_learning_path(gaps_out, role=role),
        "provider": "llm+rag" if rag_hints else "llm",
    }


def _rule_senior_fallback(
    *,
    db: Session,
    role: str,
    have_ids: set[str],
    alias_idx: dict[str, str],
    known_ids: set[str],
    jd: dict[str, Any],
    match_gaps: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Silent rule path: JD/match → seed seniors; no keyword degrade chain."""
    targets: list[str] = []
    for t in _extract_target_skills(jd):
        mid = _map_to_node(t, alias_idx) or _domain_hub(t, alias_idx)
        if mid and mid in known_ids and mid not in targets:
            targets.append(mid)
    boost = _match_gap_boost(match_gaps)
    for g in match_gaps or []:
        if not isinstance(g, dict):
            continue
        item = str(g.get("item") or "")
        mid = _map_to_node(item, alias_idx) or _domain_hub(item, alias_idx)
        if mid and mid in known_ids and mid not in targets:
            targets.append(mid)

    missing = [t for t in targets if t not in have_ids]
    if not missing:
        # Role default seniors still shown even if resume looks complete
        defaults = _role_default_chain(role, known_ids)
        missing = [s for s in defaults if s not in have_ids][:6]
        senior_chain = [s for s in defaults if s in have_ids][:3] + missing
    else:
        scored: list[tuple[float, str]] = []
        for mid in missing:
            name_keys = [_norm(mid)]
            node = db.get(SkillNode, mid)
            if node:
                name_keys.append(_norm(node.name or ""))
            b = max((boost.get(k, 0.0) for k in name_keys if k), default=0.0)
            scored.append((b, mid))
        scored.sort(key=lambda x: (-x[0], x[1]))
        missing = [m for _, m in scored[:_MAX_GAPS]]
        # Include a few have anchors that seed-link into missing
        senior_chain = list(missing)

    edges: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    for i, mid in enumerate(missing, 1):
        chain, chain_edges = _prereq_expand(db, mid, have_ids)
        if len(chain) > 6:
            chain = chain[-6:]
        for ce in chain_edges:
            edges.append(ce)
        # bridge: any seed edge between have and target (either direction → supports)
        bridged = False
        for hid in have_ids:
            row = (
                db.query(SkillEdge)
                .filter(
                    ((SkillEdge.src_id == hid) & (SkillEdge.dst_id == mid))
                    | ((SkillEdge.src_id == mid) & (SkillEdge.dst_id == hid))
                )
                .first()
            )
            if row:
                edges.append(
                    {
                        "src": hid,
                        "dst": mid,
                        "rel": "supports",
                        "weight": float(row.weight or 0.55),
                    }
                )
                bridged = True
                break
        if not bridged:
            # weak anchor: first overlapping have in prereq chain
            for cid in chain:
                if cid in have_ids:
                    edges.append(
                        {"src": cid, "dst": mid, "rel": "supports", "weight": 0.4}
                    )
                    break
        name, _ = _node_meta(db, mid)
        gaps.append(
            {
                "skill": mid,
                "skill_name": name,
                "blocks_roles": [role],
                "prereq_chain": chain,
                "fix_targets": [
                    f"对照「{role}」补齐 {name} 的可验证项目证据（指标/链路/职责，勿编造）"
                ],
                "priority": i,
                "priority_reason": "规则种子链路",
            }
        )
        for cid in chain:
            if cid not in senior_chain and cid not in have_ids:
                senior_chain.append(cid)

    # Unique senior order
    ordered: list[str] = []
    for s in senior_chain:
        if s not in ordered:
            ordered.append(s)

    return {
        "senior_chain": ordered[:_MAX_NODES],
        "edges": edges,
        "gaps": gaps[:_MAX_GAPS],
        "learning_path": _rule_learning_path(gaps, role=role),
        "provider": "rules",
    }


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
    """资深链路中心构图：默认 LLM≈30s；无关 have 不上图；无用户可见降级文案。"""
    alias_idx = _alias_index(db)
    known_ids = set(alias_idx.values())
    catalog = _seed_catalog(db)

    have_raw = _extract_resume_skills(resume)
    have_ids: set[str] = set()
    for h in have_raw:
        mid = _map_to_node(h, alias_idx)
        if mid and mid in known_ids:
            have_ids.add(mid)

    role = role_hint or str(jd.get("title") or jd.get("role") or "目标岗位")

    preview = match_preview if isinstance(match_preview, dict) and match_preview else None
    effective_gaps = match_gaps
    if effective_gaps is None and preview:
        raw_gaps = preview.get("gaps")
        effective_gaps = raw_gaps if isinstance(raw_gaps, list) else []
    if preview is None and effective_gaps is None:
        preview = match_resume_jd(resume, jd, polish=False, retrieve=False)
        effective_gaps = preview.get("gaps") if isinstance(preview, dict) else []
    elif preview is None:
        preview = {"score": None, "gaps": effective_gaps or [], "breakdown": {}}

    # Light RAG for LLM context (non-blocking best-effort)
    hint_names = [
        str(g.get("item") or "")
        for g in (effective_gaps or [])[:6]
        if isinstance(g, dict)
    ] or list(_extract_target_skills(jd))[:6]
    rag_hints = _rag_path_hints(
        user_id=user_id, role=role, missing_names=hint_names, jd=jd
    )

    llm_pack = _llm_senior_graph(
        db=db,
        resume=resume,
        jd=jd,
        role=role,
        have_ids=have_ids,
        catalog=catalog,
        rag_hints=rag_hints,
        match_gaps=effective_gaps if isinstance(effective_gaps, list) else None,
    )
    if llm_pack is None:
        llm_pack = _rule_senior_fallback(
            db=db,
            role=role,
            have_ids=have_ids,
            alias_idx=alias_idx,
            known_ids=known_ids,
            jd=jd,
            match_gaps=effective_gaps if isinstance(effective_gaps, list) else None,
        )
        if rag_hints and llm_pack.get("provider") == "rules":
            llm_pack["provider"] = "rules+rag"

    senior_chain: list[str] = list(llm_pack.get("senior_chain") or [])
    senior_ids = set(senior_chain)
    edges: list[dict[str, Any]] = list(llm_pack.get("edges") or [])
    gaps: list[dict[str, Any]] = list(llm_pack.get("gaps") or [])

    nodes_map: dict[str, dict[str, Any]] = {}

    def add_node(sid: str, status: str) -> None:
        name, category = _node_meta(db, sid)
        prev = nodes_map.get(sid)
        if not prev:
            nodes_map[sid] = {
                "id": sid,
                "name": name,
                "category": category,
                "status": status,
            }
            return
        rank = {"missing": 3, "prereq": 2, "have": 1}
        if rank.get(status, 0) >= rank.get(str(prev.get("status")), 0):
            nodes_map[sid]["status"] = status

    for sid in senior_chain:
        st = "have" if sid in have_ids else "missing"
        add_node(sid, st)
    # Prereq seniors that appear only on edges
    for e in edges:
        for endpoint in (e.get("src"), e.get("dst")):
            ep = str(endpoint or "")
            if not ep or ep in nodes_map:
                continue
            if ep in known_ids:
                if ep in have_ids:
                    add_node(ep, "have")
                elif ep in senior_ids:
                    add_node(ep, "missing")
                else:
                    # treat as prereq only if linked toward a senior
                    add_node(ep, "prereq")
                    senior_ids.add(ep)

    # Explicit have anchors referenced by bridges/edges
    for e in edges:
        src = str(e.get("src") or "")
        if src in have_ids:
            add_node(src, "have")

    nodes, edges = _prune_senior_centric(
        senior_ids=senior_ids,
        senior_order=senior_chain,
        have_ids=have_ids,
        nodes_map=nodes_map,
        edges=edges,
    )
    keep = {n["id"] for n in nodes}
    gaps = [g for g in gaps if str(g.get("skill")) in keep]
    for i, g in enumerate(gaps, 1):
        g["priority"] = i
        # trim prereq_chain to visible nodes
        g["prereq_chain"] = [c for c in (g.get("prereq_chain") or []) if c in keep] or [
            g["skill"]
        ]

    learning_path = list(llm_pack.get("learning_path") or [])
    learning_path = [s for s in learning_path if str(s.get("skill_id")) in keep]
    if not learning_path:
        learning_path = _rule_learning_path(gaps, role=role)

    provider = str(llm_pack.get("provider") or "rules")
    return {
        "nodes": nodes,
        "edges": edges,
        "gaps": gaps,
        "learning_path": learning_path,
        "warnings": [],  # internal degrade/keyword messages never exposed
        "degraded": False,
        "match_preview": preview,
        "provider": provider,
    }
