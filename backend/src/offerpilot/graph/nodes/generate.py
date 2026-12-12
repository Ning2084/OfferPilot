from __future__ import annotations

import json

from offerpilot.graph.state import GraphState
from offerpilot.skills.registry import get_skill


def generate_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "generate", "event": "start"})

    intent = state.get("intent")
    if intent == "chitchat":
        answer = "你好，我是 OfferPilot。上传简历后我可以帮你做结构化诊断。"
        return {"answer": answer, "node_trace": trace + [{"node": "generate", "event": "end"}]}

    # Prefer skill direct run for resume_diagnose if tool path empty
    skill_output = state.get("skill_output") or {}
    tool_results = state.get("tool_results") or []
    diag = None
    for tr in tool_results:
        if tr.get("tool") == "diagnose_resume" and tr.get("ok"):
            diag = tr.get("result")
            break

    if diag is None and state.get("skill_name"):
        skill = get_skill(state.get("skill_name"))
        if skill:
            result = skill.run(state)  # type: ignore[arg-type]
            skill_output = result.model_dump()
            diag = result.output if result.ok else None
            if not result.ok:
                return {
                    "answer": "；".join(result.warnings) or "诊断失败",
                    "degraded": True,
                    "degraded_reason": "skill_failed",
                    "skill_output": skill_output,
                    "node_trace": trace + [{"node": "generate", "event": "end"}],
                }

    if diag:
        issues = diag.get("issues") or []
        lines = [f"共发现 {len(issues)} 个问题："]
        for i, issue in enumerate(issues[:12], 1):
            lines.append(
                f"{i}. [{issue.get('severity')}] {issue.get('type')} — {issue.get('detail')}"
            )
        if state.get("degraded") and state.get("degraded_reason"):
            lines.append(f"\n（降级标注：{state.get('degraded_reason')}）")
        answer = "\n".join(lines)
    else:
        docs = state.get("docs") or []
        answer = "已检索到相关简历片段，但未生成诊断结果。请先上传简历或明确说「诊断简历」。"
        if docs:
            answer += "\n命中 section: " + ", ".join(
                sorted({d.get("metadata", {}).get("section", "?") for d in docs})
            )

    return {
        "answer": answer,
        "skill_output": {**skill_output, "diagnosis": diag} if diag else skill_output,
        "node_trace": trace + [{"node": "generate", "event": "end"}],
    }
