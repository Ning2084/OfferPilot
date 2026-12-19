from __future__ import annotations

from typing import Any

from offerpilot.config import get_settings
from offerpilot.graph.state import GraphState
from offerpilot.services.jd_analyze import analyze_jd


def _wants_gap(text: str) -> bool:
    q = (text or "").lower()
    return any(k in q for k in ("差距", "补齐", "gap", "图谱", "缺口"))


def _done_tools(state: GraphState) -> set[str]:
    return {str(r.get("tool")) for r in (state.get("tool_results") or []) if r.get("tool")}


def _skill_payload(skill_out: dict[str, Any] | None) -> dict[str, Any]:
    """SkillResult.model_dump() nests business data under output."""
    if not isinstance(skill_out, dict):
        return {}
    nested = skill_out.get("output")
    return nested if isinstance(nested, dict) else {}


def _payload_degraded(payload: dict[str, Any], skill_out: dict[str, Any] | None = None) -> bool:
    """True when skill graph/match is missing or marked degraded (allow tool re-run)."""
    if isinstance(skill_out, dict) and skill_out.get("ok") is False:
        return True
    if payload.get("degraded"):
        return True
    # Keyword-only gaps (kw:*) mean seed graph failed — re-run tool after mapping fixes
    gaps = payload.get("gaps")
    if isinstance(gaps, list) and gaps:
        kw_only = all(str(g.get("skill") or "").startswith("kw:") for g in gaps if isinstance(g, dict))
        if kw_only:
            return True
    return False


def _jd_from_state(state: GraphState) -> dict | None:
    if state.get("jd_parsed"):
        return state.get("jd_parsed")
    payload = _skill_payload(state.get("skill_output"))
    parsed = payload.get("parsed")
    if isinstance(parsed, dict) and (parsed.get("stack") or parsed.get("must")):
        return parsed
    for tr in state.get("tool_results") or []:
        if tr.get("tool") == "analyze_jd" and tr.get("ok") and isinstance(tr.get("result"), dict):
            return tr["result"]
    return None


def plan_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "plan", "event": "start"})
    plan: list[dict] = []
    skill = state.get("skill_name")
    skill_out = state.get("skill_output") or {}
    payload = _skill_payload(skill_out)
    done = _done_tools(state)
    tool_round = int(state.get("tool_round") or 0)
    max_rounds = max(int(get_settings().max_tool_rounds or 2), 1)
    user_input = state.get("user_input") or ""

    # Follow-up round: only schedule tools not yet run
    if tool_round > 0:
        if (
            _wants_gap(user_input)
            and "build_gap_graph" not in done
            and state.get("resume_parsed")
            and not (isinstance(payload.get("gaps"), list) and payload.get("gaps"))
        ):
            jd_parsed = _jd_from_state(state)
            if not jd_parsed:
                jd_text = (state.get("jd_text") or "").strip()
                if len(jd_text) < 20 and len(user_input.strip()) >= 8:
                    jd_text = "目标方向/岗位要求（由用户问题提炼）：\n" + user_input
                if jd_text:
                    jd_parsed = analyze_jd(jd_text)
            if jd_parsed:
                plan.append(
                    {
                        "tool": "build_gap_graph",
                        "args": {
                            "parsed_resume": state.get("resume_parsed"),
                            "parsed_jd": jd_parsed,
                            "user_id": str(state.get("user_id") or "") or None,
                            "role_hint": state.get("role_hint") or "目标岗位",
                        },
                    }
                )
        return {
            "plan": plan,
            "needs_more_tools": False,
            "node_trace": trace
            + [
                {
                    "node": "plan",
                    "event": "end",
                    "steps": len(plan),
                    "tool_round": tool_round,
                    "follow_up": True,
                }
            ],
        }

    if skill == "resume_diagnose" and state.get("resume_parsed"):
        # Skill already produced diagnosis → do not re-call tool
        already = payload.get("diagnosis") or payload
        if not (isinstance(already, dict) and isinstance(already.get("issues"), list)):
            plan.append(
                {
                    "tool": "diagnose_resume",
                    "args": {"parsed": state.get("resume_parsed"), "jd_text": state.get("jd_text")},
                }
            )
    elif skill == "jd_analyze":
        jd_text = state.get("jd_text") or state.get("user_input") or ""
        parsed = payload.get("parsed")
        # Skill may already call tools; only schedule if missing from both skill + tool_results
        if not parsed and "analyze_jd" not in done:
            plan.append({"tool": "analyze_jd", "args": {"raw_text": jd_text}})
            parsed = {"must": [], "stack": [], "plus": [], "implicit": []}
        has_match = isinstance(payload.get("match"), dict)
        if (
            state.get("resume_parsed")
            and "match_resume_jd" not in done
            and (not has_match or _payload_degraded(payload.get("match") or {}, skill_out))
        ):
            plan.append(
                {
                    "tool": "match_resume_jd",
                    "args": {
                        "parsed_resume": state.get("resume_parsed"),
                        "parsed_jd": parsed or _jd_from_state(state) or {},
                    },
                }
            )
        if (
            _wants_gap(user_input)
            and state.get("resume_parsed")
            and "build_gap_graph" not in done
            and tool_round + 1 < max_rounds
        ):
            pass
        elif (
            _wants_gap(user_input)
            and state.get("resume_parsed")
            and "build_gap_graph" not in done
        ):
            jd_for_gap = parsed if isinstance(parsed, dict) else _jd_from_state(state)
            if jd_for_gap:
                plan.append(
                    {
                        "tool": "build_gap_graph",
                        "args": {
                            "parsed_resume": state.get("resume_parsed"),
                            "parsed_jd": jd_for_gap,
                            "user_id": str(state.get("user_id") or "") or None,
                            "role_hint": state.get("role_hint") or "目标岗位",
                        },
                    }
                )
    elif skill == "gap_graph" and state.get("resume_parsed"):
        already = isinstance(payload.get("gaps"), list) and (
            payload.get("gaps") or payload.get("nodes") is not None
        )
        # Skill already built a healthy graph → skip; degraded/kw-only → re-run tool
        if already and not _payload_degraded(payload, skill_out):
            pass
        elif "build_gap_graph" not in done:
            jd_parsed = state.get("jd_parsed") or payload.get("parsed")
            if not isinstance(jd_parsed, dict) or not (jd_parsed.get("stack") or jd_parsed.get("must")):
                jd_parsed = _jd_from_state(state)
            if not jd_parsed:
                jd_text = (state.get("jd_text") or "").strip()
                if len(jd_text) < 20:
                    user_q = user_input.strip()
                    if len(user_q) >= 8:
                        jd_text = "目标方向/岗位要求（由用户问题提炼）：\n" + user_q
                if jd_text:
                    from offerpilot.tools.internal import run_tool

                    ar = run_tool("analyze_jd", {"raw_text": jd_text})
                    jd_parsed = (ar.get("result") if ar.get("ok") else None) or analyze_jd(jd_text)
            if jd_parsed:
                plan.append(
                    {
                        "tool": "build_gap_graph",
                        "args": {
                            "parsed_resume": state.get("resume_parsed"),
                            "parsed_jd": jd_parsed,
                            "user_id": str(state.get("user_id") or "") or None,
                            "role_hint": state.get("role_hint") or "目标岗位",
                        },
                    }
                )
    elif skill == "mock_interview" and state.get("resume_parsed"):
        if "plan_mock_interview" not in done and not payload.get("questions"):
            jd_parsed = state.get("jd_parsed") or payload.get("parsed")
            if not jd_parsed:
                jd_text = state.get("jd_text") or ""
                if jd_text.strip():
                    jd_parsed = analyze_jd(jd_text)
                else:
                    jd_parsed = {"stack": [], "must": []}
            plan.append(
                {
                    "tool": "plan_mock_interview",
                    "args": {
                        "parsed_resume": state.get("resume_parsed"),
                        "parsed_jd": jd_parsed,
                        "difficulty": "medium",
                    },
                }
            )
    elif skill == "salary_plan":
        if "estimate_salary" not in done and payload.get("p50") is None:
            from offerpilot.services.salary_plan import parse_salary_query

            q = parse_salary_query(user_input)
            plan.append(
                {
                    "tool": "estimate_salary",
                    "args": {
                        "role": q.get("role") or "后端工程师",
                        "city": q.get("city") or "北京",
                        "years": q.get("years"),
                        "expect": q.get("expect"),
                    },
                }
            )
    elif skill == "resume_rewrite" and state.get("resume_parsed"):
        already_rw = payload.get("diff") is not None
        if "rewrite_resume" not in done and not already_rw:
            jd = state.get("jd_parsed") or {}
            plan.append(
                {
                    "tool": "rewrite_resume",
                    "args": {
                        "parsed_resume": state.get("resume_parsed"),
                        "gaps": (payload.get("gaps") or [])[:8],
                        "jd_keywords": list(jd.get("stack") or [])[:20],
                    },
                }
            )
    elif skill == "application_review" and state.get("user_id"):
        if "review_applications" not in done and payload.get("by_direction") is None:
            plan.append(
                {
                    "tool": "review_applications",
                    "args": {"user_id": state.get("user_id")},
                }
            )

    # MCP Headroom tools on the graph tool table (explicit ask / follow-up)
    q_low = user_input.lower()
    if (
        "headroom_stats" not in done
        and any(k in q_low for k in ("压缩比", "压缩统计", "token节省", "headroom", "compress stats"))
    ):
        plan.append({"tool": "headroom_stats", "args": {}})
    evidence = (state.get("skill_output") or {}).get("evidence_hash") or ""
    if (
        "headroom_retrieve" not in done
        and evidence
        and any(k in q_low for k in ("取回原文", "retrieve", "evidence_hash", "还原压缩"))
    ):
        plan.append({"tool": "headroom_retrieve", "args": {"hash": evidence}})

    needs_more = False
    if (
        plan
        and tool_round + 1 < max_rounds
        and skill == "jd_analyze"
        and _wants_gap(user_input)
        and "build_gap_graph" not in {p.get("tool") for p in plan}
        and "build_gap_graph" not in done
        and state.get("resume_parsed")
    ):
        needs_more = True

    return {
        "plan": plan,
        "needs_more_tools": needs_more,
        "node_trace": trace
        + [
            {
                "node": "plan",
                "event": "end",
                "steps": len(plan),
                "tool_round": tool_round,
                "needs_more_tools": needs_more,
            }
        ],
    }
