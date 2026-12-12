from __future__ import annotations

from offerpilot.graph.state import GraphState
from offerpilot.skills.registry import get_skill


def generate_node(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "generate", "event": "start"})

    intent = state.get("intent")
    if intent == "chitchat":
        answer = "你好，我是 OfferPilot。可做简历诊断、JD 匹配、差距图谱与模拟面试。"
        return {"answer": answer, "node_trace": trace + [{"node": "generate", "event": "end"}]}

    skill_output = dict(state.get("skill_output") or {})
    tool_results = state.get("tool_results") or []

    for tr in tool_results:
        if not tr.get("ok"):
            continue
        if tr.get("tool") == "diagnose_resume":
            skill_output["diagnosis"] = tr.get("result")
        if tr.get("tool") == "analyze_jd":
            skill_output["parsed"] = tr.get("result")
        if tr.get("tool") == "match_resume_jd":
            skill_output["match"] = tr.get("result")
        if tr.get("tool") == "build_gap_graph":
            skill_output["gap_graph"] = tr.get("result")
        if tr.get("tool") == "plan_mock_interview":
            skill_output["interview_plan"] = tr.get("result")

    need_skill = state.get("skill_name") and not any(
        k in skill_output
        for k in ("diagnosis", "parsed", "match", "gap_graph", "nodes", "gaps", "interview_plan", "questions")
    )
    if need_skill or (
        state.get("skill_name") == "gap_graph" and "gap_graph" not in skill_output and "gaps" not in skill_output
    ):
        if "gaps" not in skill_output and "nodes" not in (skill_output.get("output") or {}):
            skill = get_skill(state.get("skill_name"))
            if skill:
                result = skill.run(state)  # type: ignore[arg-type]
                skill_output = {**skill_output, **result.model_dump(), **(result.output or {})}
                if not result.ok:
                    return {
                        "answer": "；".join(result.warnings) or "执行失败",
                        "degraded": True,
                        "degraded_reason": "skill_failed",
                        "skill_output": skill_output,
                        "node_trace": trace + [{"node": "generate", "event": "end"}],
                    }

    # Gap graph path
    gap = skill_output.get("gap_graph") or skill_output
    if state.get("skill_name") == "gap_graph" or ("nodes" in gap and "gaps" in gap):
        nodes = gap.get("nodes") or []
        gaps = gap.get("gaps") or []
        lines = [f"差距图谱：节点 {len(nodes)}，缺口 {len(gaps)}。"]
        for g in gaps[:8]:
            chain = " → ".join(g.get("prereq_chain") or [])
            lines.append(
                f"{g.get('priority')}. {g.get('skill_name') or g.get('skill')} "
                f"（卡：{','.join(g.get('blocks_roles') or [])}）补齐链：{chain}"
            )
            for ft in (g.get("fix_targets") or [])[:1]:
                lines.append(f"   · {ft}")
        if gap.get("warnings"):
            lines.append("警告：" + "；".join(gap.get("warnings") or []))
        if gap.get("degraded") or state.get("degraded"):
            lines.append(f"（降级：{state.get('degraded_reason') or 'graph_fallback'}）")
        return {
            "answer": "\n".join(lines),
            "skill_output": {**skill_output, **gap},
            "degraded": bool(gap.get("degraded") or state.get("degraded")),
            "degraded_reason": state.get("degraded_reason")
            or ("graph_fallback" if gap.get("degraded") else None),
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    # Mock interview path
    interview_plan = skill_output.get("interview_plan") or skill_output.get("output") or skill_output
    if state.get("skill_name") == "mock_interview" or interview_plan.get("questions"):
        qs = interview_plan.get("questions") or []
        lines = [
            f"已按简历+JD 生成模拟面试题 {len(qs)} 道（规则题库，可降级运行）。",
            "完整逐题作答与评分请打开 /interview 模块。题目预览：",
        ]
        for q in qs[:6]:
            lines.append(f"{q.get('index')}. [{q.get('track')}] {q.get('q')}")
        lines.append("提示：在模块页提交答案可触发追问与四维评分。")
        return {
            "answer": "\n".join(lines),
            "skill_output": {**skill_output, "interview_plan": interview_plan},
            "degraded": True,
            "degraded_reason": "rule_interview",
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    # JD path
    if state.get("skill_name") == "jd_analyze" or skill_output.get("match"):
        parsed = skill_output.get("parsed") or (skill_output.get("output") or {}).get("parsed") or {}
        match = skill_output.get("match") or (skill_output.get("output") or {}).get("match")
        lines = ["JD 解析完成："]
        lines.append(
            f"- 必备要点 {len(parsed.get('must') or [])} 条，技术栈："
            f"{', '.join(parsed.get('stack') or []) or '未识别'}"
        )
        if parsed.get("implicit"):
            lines.append("- 隐性要求：" + "；".join(parsed.get("implicit") or []))
        if match:
            lines.append(
                f"- 匹配分：{match.get('score')}（skill={match.get('breakdown', {}).get('skill')}）"
            )
            gaps = match.get("gaps") or []
            lines.append(f"- 差距项 {len(gaps)} 条：")
            for i, g in enumerate(gaps[:10], 1):
                lines.append(f"  {i}. [{g.get('type')}] {g.get('item')} — {g.get('detail')}")
        answer = "\n".join(lines)
        return {
            "answer": answer,
            "skill_output": skill_output,
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    diag = skill_output.get("diagnosis")
    if isinstance(diag, dict) and "issues" in diag:
        issues = diag.get("issues") or []
        lines = [f"共发现 {len(issues)} 个问题："]
        for i, issue in enumerate(issues[:12], 1):
            lines.append(
                f"{i}. [{issue.get('severity')}] {issue.get('type')} — {issue.get('detail')}"
            )
        return {
            "answer": "\n".join(lines),
            "skill_output": {**skill_output, "diagnosis": diag},
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    answer = "未生成明确结果。可尝试：诊断简历 / JD 匹配 / 差距图谱 / 模拟面试。"
    return {
        "answer": answer,
        "skill_output": skill_output,
        "node_trace": trace + [{"node": "generate", "event": "end"}],
    }
