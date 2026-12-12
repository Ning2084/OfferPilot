from __future__ import annotations

import re

from offerpilot.graph.state import GraphState


def route_intent_node(state: GraphState) -> dict:
    text = (state.get("user_input") or "").lower()
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "route_intent", "event": "start"})

    intent = "qa"
    skill_name = None
    # honor explicit hint from /gap chat
    if state.get("skill_name") == "gap_graph" and state.get("intent") == "task":
        intent = "task"
        skill_name = "gap_graph"
    elif re.search(r"你好|谢谢|哈哈|在吗", text) and len(text) < 20:
        intent = "chitchat"
    elif re.search(r"模拟面试|面试题|开始面试|mock\s*interview|追问我|面试练习", text, re.I):
        intent = "task"
        skill_name = "mock_interview"
    elif re.search(r"差距|图谱|缺口|补齐|先学什么|因果|前置技能|补课", text, re.I):
        intent = "task"
        skill_name = "gap_graph"
    elif re.search(r"\bjd\b|岗位匹配|任职要求|岗位描述|适合我吗|招聘要求", text, re.I) or (
        state.get("jd_text") and re.search(r"匹配|解析", text, re.I)
    ):
        intent = "task"
        skill_name = "jd_analyze"
    elif re.search(r"诊断|简历|star|量化|问题清单|点评", text, re.I):
        intent = "task"
        skill_name = "resume_diagnose"
    elif state.get("jd_text") and state.get("resume_parsed"):
        intent = "task"
        skill_name = "gap_graph"
    elif state.get("resume_parsed"):
        intent = "task"
        skill_name = "resume_diagnose"

    return {
        "intent": intent,
        "skill_name": skill_name,
        "node_trace": trace
        + [{"node": "route_intent", "event": "end", "intent": intent, "skill": skill_name}],
    }
