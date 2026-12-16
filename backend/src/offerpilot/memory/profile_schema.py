"""SOP §7.2 profile schema helpers + retrieval hints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

# Structured core keys (SOP 7.2). Episodic / session keys live alongside but are not conflict-tracked the same way.
SCHEMA_CORE_KEYS = (
    "target_roles",
    "skills",
    "years",
    "education",
    "location_pref",
    "salary_expect",
    "constraints",
    "stage",
    "rejected_directions",
    "pending",
)

SKILL_LEVEL_ORDER = {"精通": 4, "熟练": 3, "熟悉": 2, "了解": 1}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_profile(user_id: str | None = None) -> dict[str, Any]:
    return {
        "user_id": user_id or "",
        "target_roles": [],
        "skills": {},
        "years": None,
        "education": {},
        "location_pref": [],
        "salary_expect": {},
        "constraints": [],
        "stage": "求职中",
        "rejected_directions": [],
        "pending": [],
        "updated_at": _now(),
    }


def normalize_profile(payload: dict[str, Any] | None, *, user_id: str | None = None) -> dict[str, Any]:
    """Migrate legacy flat fields into SOP 7.2 shape; idempotent."""
    raw = dict(payload or {})
    out = empty_profile(user_id or str(raw.get("user_id") or ""))

    # Preserve non-schema keys (memories, last_*, etc.)
    for k, v in raw.items():
        if k not in out:
            out[k] = v

    roles = raw.get("target_roles")
    if isinstance(roles, list) and roles:
        out["target_roles"] = [str(x) for x in roles if x][:12]
    elif raw.get("target_role"):
        out["target_roles"] = [str(raw["target_role"])]
        out["target_role"] = str(raw["target_role"])  # keep legacy mirror

    from offerpilot.services.skills_filter import (
        filter_tech_skill_map,
        filter_tech_skills,
        normalize_human_stage,
    )

    skills = raw.get("skills")
    if isinstance(skills, dict):
        cleaned: dict[str, str] = {}
        for k, v in list(skills.items())[:40]:
            key = str(k).strip()
            if not key:
                continue
            if v is None or str(v).strip() in {"", "None", "null"}:
                cleaned[key] = "熟悉"
            else:
                cleaned[key] = str(v).strip()
        out["skills"] = filter_tech_skill_map(cleaned, limit=20)
    elif isinstance(skills, list):
        kept = filter_tech_skills([str(s) for s in skills if s], limit=20)
        out["skills"] = {s: "熟悉" for s in kept}

    if raw.get("years") is not None:
        try:
            out["years"] = int(raw["years"])
        except (TypeError, ValueError):
            out["years"] = raw["years"]

    edu = raw.get("education")
    if isinstance(edu, dict):
        out["education"] = {
            "degree": edu.get("degree") or "",
            "school": edu.get("school") or "",
            "major": edu.get("major") or "",
        }

    locs = raw.get("location_pref")
    if isinstance(locs, list) and locs:
        out["location_pref"] = [str(x) for x in locs if x][:8]
    elif raw.get("salary_city"):
        out["location_pref"] = [str(raw["salary_city"])]
        out["salary_city"] = str(raw["salary_city"])

    sal = raw.get("salary_expect")
    if isinstance(sal, dict) and sal:
        out["salary_expect"] = {
            "min": sal.get("min"),
            "max": sal.get("max"),
            "unit": sal.get("unit") or "k*14",
        }
    elif raw.get("salary_ask") is not None:
        try:
            ask = float(raw["salary_ask"])
            out["salary_expect"] = {"min": ask, "max": ask, "unit": "k*14"}
            out["salary_ask"] = ask
        except (TypeError, ValueError):
            pass

    cons = raw.get("constraints")
    if isinstance(cons, list):
        out["constraints"] = [str(x) for x in cons if x][:12]
    note = raw.get("preference_note")
    if note and str(note) not in out["constraints"]:
        out["constraints"] = [*out["constraints"], str(note)][:12]
        out["preference_note"] = str(note)

    if raw.get("stage"):
        out["stage"] = normalize_human_stage(str(raw["stage"]))
    else:
        out["stage"] = normalize_human_stage(out.get("stage"))

    rej = raw.get("rejected_directions")
    if isinstance(rej, list):
        out["rejected_directions"] = [str(x) for x in rej if x][:12]

    pending = raw.get("pending")
    if isinstance(pending, list):
        out["pending"] = [str(x) for x in pending if x][:10]

    # Cap skills / pending per SOP
    if isinstance(out.get("skills"), dict) and len(out["skills"]) > 20:
        items = sorted(
            out["skills"].items(),
            key=lambda kv: SKILL_LEVEL_ORDER.get(str(kv[1]), 0),
            reverse=True,
        )[:20]
        out["skills"] = dict(items)
    if isinstance(out.get("pending"), list) and len(out["pending"]) > 10:
        out["pending"] = out["pending"][-10:]

    out["updated_at"] = _now()
    if user_id:
        out["user_id"] = str(user_id)
    return out


def years_to_level(years: Any) -> str:
    try:
        y = float(years)
    except (TypeError, ValueError):
        return "unknown"
    if y <= 1:
        return "campus"
    if y <= 3:
        return "junior"
    if y <= 5:
        return "mid"
    return "senior"


def build_retrieval_hint(profile: dict[str, Any] | None) -> dict[str, Any]:
    """SOP §7.5 — profile-driven retrieval weights."""
    p = normalize_profile(profile or {})
    level = years_to_level(p.get("years"))
    hint: dict[str, Any] = {
        "must_roles": list(p.get("target_roles") or []),
        "city": list(p.get("location_pref") or []),
        "level": level,
        "downweight": list(p.get("rejected_directions") or []),
        "expand_queries": [],
    }
    if level == "campus" or (p.get("stage") or "").find("校招") >= 0:
        hint["expand_queries"].extend(["校招", "实习", "培养机制", "应届"])
    if (p.get("stage") or "").find("转行") >= 0 or level == "unknown":
        stack = p.get("target_stack") or list((p.get("skills") or {}).keys())[:4]
        if stack:
            hint["expand_queries"].append("技能迁移路径 " + " ".join(str(x) for x in stack[:4]))
    return hint


def apply_retrieval_hint_to_query(query: str, hint: dict[str, Any] | None) -> str:
    if not hint:
        return query
    parts = [query.strip()]
    roles = hint.get("must_roles") or []
    if roles:
        parts.append("目标岗位 " + " ".join(str(r) for r in roles[:3]))
    cities = hint.get("city") or []
    if cities:
        parts.append("城市 " + " ".join(str(c) for c in cities[:2]))
    for eq in hint.get("expand_queries") or []:
        parts.append(str(eq))
    return " ".join(p for p in parts if p)


def downweight_docs(
    docs: list[dict[str, Any]],
    hint: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Push rejected-direction hits toward the end; keep relative order otherwise."""
    if not docs or not hint:
        return docs
    downs = [str(x).lower() for x in (hint.get("downweight") or []) if x]
    if not downs:
        return docs

    def is_rejected(doc: dict[str, Any]) -> bool:
        text = " ".join(
            [
                str(doc.get("document") or ""),
                str(doc.get("text") or ""),
                str(doc.get("content") or ""),
                str((doc.get("metadata") or {}).get("title") or ""),
            ]
        ).lower()
        return any(d in text for d in downs)

    kept = [d for d in docs if not is_rejected(d)]
    penalized = [d for d in docs if is_rejected(d)]
    for d in penalized:
        d = dict(d)
        d["profile_downweighted"] = True
    return kept + [{**d, "profile_downweighted": True} for d in penalized]


def diff_core(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Return conflict records where core keys change (old value retained for events)."""
    conflicts: list[dict[str, Any]] = []
    for key in SCHEMA_CORE_KEYS:
        ov, nv = old.get(key), new.get(key)
        if ov == nv:
            continue
        if ov in (None, "", [], {}) and nv in (None, "", [], {}):
            continue
        if ov != nv:
            conflicts.append({"field": key, "old": ov, "new": nv})
    return conflicts
