from __future__ import annotations

import re

from offerpilot.graph.state import GraphState


def route_intent_node(state: GraphState) -> dict:
    text = (state.get("user_input") or "").lower()
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "route_intent", "event": "start"})

    intent = "qa"
    skill_name = None
    if re.search(r"你好|谢谢|哈哈|在吗", text) and len(text) < 20:
        intent = "chitchat"
    elif re.search(r"诊断|简历|star|量化|问题清单|点评", text, re.I) or state.get("resume_parsed"):
        intent = "task"
        skill_name = "resume_diagnose"

    return {
        "intent": intent,
        "skill_name": skill_name,
        "node_trace": trace + [{"node": "route_intent", "event": "end", "intent": intent, "skill": skill_name}],
    }
