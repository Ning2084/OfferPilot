from __future__ import annotations

from uuid import UUID

from offerpilot.db import SessionLocal
from offerpilot.graph.state import GraphState
from offerpilot.memory.profile_store import reflect_write


def reflect_write_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "reflect_write", "event": "start"})
    user_id = state.get("user_id")
    if not user_id:
        return {"node_trace": trace + [{"node": "reflect_write", "event": "end", "skipped": True}]}

    skill_out = state.get("skill_output") or {}
    diag = skill_out.get("diagnosis") or {}
    issue_count = len(diag.get("issues") or [])
    parsed = skill_out.get("parsed") or (skill_out.get("output") or {}).get("parsed") or {}
    match = skill_out.get("match") or (skill_out.get("output") or {}).get("match") or {}
    delta = {
        "last_intent": state.get("intent"),
        "last_skill": state.get("skill_name"),
        "last_issue_count": issue_count,
    }
    if parsed.get("stack"):
        delta["target_stack"] = parsed.get("stack")
    if match.get("score") is not None:
        delta["last_match_score"] = match.get("score")
    gap = skill_out.get("gap_graph") or skill_out
    interview_plan = skill_out.get("interview_plan") or skill_out.get("output") or {}
    if state.get("skill_name") == "mock_interview" or interview_plan.get("questions"):
        n = len(interview_plan.get("questions") or [])
        delta["last_interview_questions"] = n
        summary = f"最近模拟面试：已生成 {n} 题，建议在 /interview 完成作答与复盘。"
    elif state.get("skill_name") == "gap_graph" or gap.get("gaps"):
        top = [g.get("skill_name") or g.get("skill") for g in (gap.get("gaps") or [])[:3]]
        delta["priority_gaps"] = top
        summary = f"最近差距图谱优先补齐：{', '.join([str(x) for x in top if x])}。"
    elif state.get("skill_name") == "jd_analyze":
        summary = (
            f"最近 JD 匹配：score={match.get('score', 'n/a')}，"
            f"栈={','.join((parsed.get('stack') or [])[:6])}。"
        )
    else:
        summary = f"最近一次简历相关会话：intent={state.get('intent')}，问题数={issue_count}。"
    db = SessionLocal()
    try:
        reflect_write(db, UUID(user_id), delta, summary=summary)
    finally:
        db.close()
    return {
        "profile_summary": summary,
        "node_trace": trace + [{"node": "reflect_write", "event": "end"}],
    }
