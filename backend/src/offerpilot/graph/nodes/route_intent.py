from __future__ import annotations

import re

from offerpilot.graph.state import GraphState


def route_intent_node(state: GraphState) -> dict:
    from offerpilot.skills.registry import SKILL_REGISTRY

    text = (state.get("user_input") or "").strip()
    text_l = text.lower()
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "route_intent", "event": "start"})

    intent = "qa"
    skill_name = None

    # Module API / invoke_task: honor pre-set task + registered skill
    preset = state.get("skill_name")
    if state.get("intent") == "task" and preset and preset in SKILL_REGISTRY:
        intent = "task"
        skill_name = str(preset)
    elif state.get("skill_name") == "gap_graph" and state.get("intent") == "task":
        intent = "task"
        skill_name = "gap_graph"
    elif re.search(
        r"^(你好|您好|嗨|hi|hello|谢谢|感谢|在吗|早上好|中午好|晚上好)[\s!！.。～~]*$",
        text_l,
    ) or (re.search(r"你好|谢谢|哈哈|在吗", text_l) and len(text) < 16):
        intent = "chitchat"
    elif re.search(r"今天|日期|几号|星期几|周几|几点|现在几点|what\s*day|today'?s?\s*date", text_l):
        # 闲聊/时间类：不得落入简历诊断
        intent = "chitchat"
    elif re.search(r"改写简历|优化简历|润色简历|重写.*简历|简历改写", text, re.I):
        intent = "task"
        skill_name = "resume_rewrite"
    elif re.search(r"投递|复盘投递|投递进度|被拒|投递跟踪|申请进度|投了几家", text, re.I):
        intent = "task"
        skill_name = "application_review"
    elif re.search(r"薪资|待遇|要价|谈判|涨薪|包\.?月|年薪|谈薪", text, re.I):
        intent = "task"
        skill_name = "salary_plan"
    elif re.search(r"模拟面试|面试题|开始面试|mock\s*interview|追问我|面试练习", text, re.I):
        intent = "task"
        skill_name = "mock_interview"
    elif re.search(
        r"差距|图谱|缺口|不足|短板|补齐|先学什么|因果|前置技能|补课|"
        r"能力差距|技能差距|还差什么|缺什么|哪些不足",
        text,
        re.I,
    ):
        intent = "task"
        skill_name = "gap_graph"
    elif re.search(
        r"\bjd\b|岗位匹配|匹配.*岗位|岗位.*匹配|任职要求|岗位描述|适合我吗|招聘要求|"
        r"适配.*岗位|适合.*岗位|岗位.*适配|对应.*岗位|推荐.*岗位|什么岗位|解析.*jd|解析岗位",
        text,
        re.I,
    ) or (state.get("jd_text") and re.search(r"匹配|解析", text, re.I)):
        # 「适配岗位 + 不足」优先差距图谱；仅问岗位适配时走 JD 分析
        if re.search(r"不足|差距|缺口|短板|缺什么", text, re.I):
            intent = "task"
            skill_name = "gap_graph"
        else:
            intent = "task"
            skill_name = "jd_analyze"
    elif re.search(
        r"诊断|问题清单|点评.*简历|检查.*简历|简历.*问题|帮我看.*简历|分析.*简历|简历诊断",
        text,
        re.I,
    ) or re.search(r"\bstar\b|量化结果|量化指标", text_l):
        # 明确诊断意图才走 Skill（不再因「有简历」或单字「简历」误触发）
        intent = "task"
        skill_name = "resume_diagnose"
    # SOP：分类失败 → 通用问答（retrieve → plan → generate），禁止默认诊断

    return {
        "intent": intent,
        "skill_name": skill_name,
        "node_trace": trace
        + [{"node": "route_intent", "event": "end", "intent": intent, "skill": skill_name}],
    }
