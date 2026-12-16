from __future__ import annotations

from uuid import UUID

from offerpilot.db import SessionLocal
from offerpilot.graph.state import GraphState
from offerpilot.memory.lg_store import store_append_event, store_get_profile, store_put_profile
from offerpilot.memory.profile_store import (
    append_memory,
    build_user_summary,
    extract_profile_delta_llm,
    merge_profile_delta,
    reflect_write,
)


def _rule_session_note(state: GraphState) -> tuple[dict, str]:
    """Episodic note + light structured hints when LLM extract is empty."""
    skill_out = state.get("skill_output") or {}
    nested = skill_out.get("output") if isinstance(skill_out.get("output"), dict) else {}
    diag = skill_out.get("diagnosis") or nested.get("diagnosis") or {}
    issue_count = len(diag.get("issues") or [])
    parsed = skill_out.get("parsed") or nested.get("parsed") or {}
    match = skill_out.get("match") or nested.get("match") or {}
    delta: dict = {
        "last_intent": state.get("intent"),
        "last_skill": state.get("skill_name"),
        "last_issue_count": issue_count,
    }
    if parsed.get("stack"):
        delta["target_stack"] = parsed.get("stack")
    if match.get("score") is not None:
        delta["last_match_score"] = match.get("score")
    gap = skill_out.get("gap_graph") or nested or skill_out
    interview_plan = skill_out.get("interview_plan") or nested
    salary = skill_out.get("salary") or nested
    app_rev = skill_out.get("application_review") or nested
    if state.get("skill_name") == "application_review" or app_rev.get("by_direction") is not None:
        delta["application_total"] = app_rev.get("total")
        delta["application_weight_delta"] = app_rev.get("weight_delta")
        note = (
            f"最近投递复盘：共 {app_rev.get('total', 0)} 条；"
            f"{(app_rev.get('actions') or ['继续回填投递状态'])[0]}"
        )
    elif state.get("skill_name") == "salary_plan" or salary.get("p50") is not None:
        delta["salary_ask"] = salary.get("ask")
        delta["salary_city"] = salary.get("city")
        note = (
            f"最近薪资测算：{salary.get('city')} {salary.get('role')} "
            f"P50={salary.get('p50')}K，建议要价 {salary.get('ask')}K。"
        )
    elif state.get("skill_name") == "mock_interview" or interview_plan.get("questions"):
        n = len(interview_plan.get("questions") or [])
        delta["last_interview_questions"] = n
        note = f"最近模拟面试：已生成 {n} 题，建议在 /interview 完成作答与复盘。"
    elif state.get("skill_name") == "gap_graph" or gap.get("gaps"):
        top = [g.get("skill_name") or g.get("skill") for g in (gap.get("gaps") or [])[:3]]
        delta["priority_gaps"] = top
        note = f"最近差距图谱优先补齐：{', '.join([str(x) for x in top if x])}。"
    elif state.get("skill_name") == "jd_analyze":
        note = (
            f"最近 JD 匹配：score={match.get('score', 'n/a')}，"
            f"栈={','.join((parsed.get('stack') or [])[:6])}。"
        )
    elif state.get("skill_name") == "resume_rewrite":
        note = "最近简历改写：已生成 diff，等待或已完成确认落库。"
    else:
        note = f"最近一次简历相关会话：intent={state.get('intent')}，问题数={issue_count}。"
    return delta, note


def reflect_write_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "reflect_write", "event": "start"})
    user_id = state.get("user_id")
    if not user_id:
        return {"node_trace": trace + [{"node": "reflect_write", "event": "end", "skipped": True}]}

    rule_delta, session_note = _rule_session_note(state)
    wrote_store = False
    conflicts: list = []
    extract_source = "rule"

    try:
        from langgraph.config import get_store

        store = get_store()
        core, _old_sum = store_get_profile(store, str(user_id))
        payload = dict(core or {})

        llm_delta = extract_profile_delta_llm(
            user_input=str(state.get("user_input") or ""),
            answer=str(state.get("answer") or ""),
            skill_name=state.get("skill_name"),
            skill_output=state.get("skill_output") if isinstance(state.get("skill_output"), dict) else {},
            current=payload,
        )
        if llm_delta:
            extract_source = "llm"
            # Never let skill/internal codes overwrite human stage labels
            from offerpilot.services.skills_filter import (
                filter_tech_skill_map,
                normalize_human_stage,
            )

            stage_v = llm_delta.get("stage")
            if isinstance(stage_v, str):
                fixed = normalize_human_stage(stage_v, default="")
                if not fixed or fixed != stage_v.strip():
                    llm_delta = {k: v for k, v in llm_delta.items() if k != "stage"}
                else:
                    llm_delta["stage"] = fixed
            sk = llm_delta.get("skills")
            if isinstance(sk, dict):
                cleaned = filter_tech_skill_map(sk, limit=20)
                if cleaned:
                    llm_delta["skills"] = cleaned
                else:
                    llm_delta = {k: v for k, v in llm_delta.items() if k != "skills"}
            merged_delta = {**rule_delta, **llm_delta}
        else:
            merged_delta = rule_delta

        new_payload, conflicts = merge_profile_delta(payload, merged_delta)
        new_payload = append_memory(
            new_payload,
            kind=str(rule_delta.get("last_skill") or rule_delta.get("last_intent") or "session"),
            text=session_note,
        )
        profile_summary = build_user_summary(new_payload)
        store_put_profile(store, str(user_id), new_payload, profile_summary)
        for c in conflicts:
            store_append_event(
                store,
                str(user_id),
                {
                    "kind": "profile_conflict",
                    "field": c.get("field"),
                    "old": c.get("old"),
                    "new": c.get("new"),
                    "text": f"画像字段 {c.get('field')} 被覆盖",
                },
            )
        store_append_event(
            store,
            str(user_id),
            {
                "kind": rule_delta.get("last_skill") or "session",
                "text": session_note,
                "delta": merged_delta,
                "extract_source": extract_source,
            },
        )
        wrote_store = True
    except Exception:  # noqa: BLE001
        wrote_store = False
        profile_summary = session_note
        merged_delta = rule_delta
        new_payload = None

    db = SessionLocal()
    try:
        reflect_write(db, UUID(str(user_id)), merged_delta, summary=session_note)
        if new_payload is None:
            profile_summary = session_note
        else:
            profile_summary = build_user_summary(new_payload)
    except Exception as exc:  # noqa: BLE001
        return {
            "profile_summary": session_note,
            "node_trace": trace
            + [
                {
                    "node": "reflect_write",
                    "event": "end",
                    "ok": False,
                    "store": wrote_store,
                    "error": str(exc)[:200],
                }
            ],
        }
    finally:
        db.close()
    return {
        "profile": new_payload if isinstance(new_payload, dict) else state.get("profile") or {},
        "profile_summary": profile_summary,
        "node_trace": trace
        + [
            {
                "node": "reflect_write",
                "event": "end",
                "ok": True,
                "store": wrote_store,
                "extract_source": extract_source,
                "conflicts": len(conflicts),
            }
        ],
    }
