from __future__ import annotations

import re
from datetime import date
from typing import Any
from uuid import UUID

from offerpilot.graph.state import GraphState
from offerpilot.services.plain_text import to_chat_plain
from offerpilot.skills.registry import get_skill

_WEEKDAY = ("一", "二", "三", "四", "五", "六", "日")
_PLAIN_STYLE = (
    "输出纯文本，禁止 Markdown："
    "不要使用 # 标题、**加粗**、*斜体*、`代码`、表格 |、代码块或链接语法；"
    "分点用「1.」「2.」或「·」。"
)


def _profile_block(state: GraphState) -> str:
    """SOP #10: inject 求职画像 into system prompt (default path)."""
    summary = (state.get("profile_summary") or "").strip()
    if summary and summary not in {"暂无画像摘要。", "匿名会话，无画像。", "画像已加载（无摘要）。"}:
        return f"\n\n用户画像（须据此调整详略与侧重点，勿无视）：\n{summary[:900]}"
    profile = state.get("profile") if isinstance(state.get("profile"), dict) else {}
    if profile:
        from offerpilot.memory.profile_store import build_user_summary

        return (
            "\n\n用户画像（须据此调整详略与侧重点，勿无视）：\n"
            + build_user_summary(profile)[:900]
        )
    return ""


def _chitchat_answer(user_input: str) -> str:
    text = (user_input or "").strip()
    if re.search(r"今天|日期|几号|星期几|周几|today'?s?\s*date|what\s*day", text, re.I):
        today = date.today()
        return f"今天是 {today.isoformat()}（星期{_WEEKDAY[today.weekday()]}）。"
    if re.search(r"几点|现在时间|what\s*time", text, re.I):
        from datetime import datetime

        return f"当前时间大约是 {datetime.now().strftime('%H:%M')}（以服务器时间为准）。"
    return (
        "你好，我是 OfferPilot。可做：简历诊断、改写、JD 匹配、差距图谱、模拟面试、薪资与投递复盘。"
        "直接说需求即可，例如「请诊断我的简历」。"
    )


def _qa_fallback(user_input: str) -> str:
    q = (user_input or "").strip()
    tip = f"你刚才问的是：「{q}」。" if q else ""
    return (
        f"{tip}我这边主要处理求职相关任务。可以说：\n"
        "· 请诊断我的简历\n"
        "· 改写简历\n"
        "· JD 匹配 / 差距图谱 / 模拟面试\n"
        "· 薪资测算 / 投递复盘"
    )


def _qa_with_llm(state: GraphState) -> str | None:
    """Open career QA via DeepSeek when no Skill matched."""
    from offerpilot.services.llm import safe_chat

    resume = state.get("resume_parsed") or {}
    docs = state.get("docs") or []
    snippets = []
    for d in docs[:3]:
        t = str(d.get("text") or d.get("content") or d.get("document") or "").strip()
        if t:
            snippets.append(t[:160])
    compressed = (state.get("compressed_context") or "").strip()
    if compressed:
        snippets.insert(0, f"[compressed_context]{compressed[:800]}")
    resume_brief = {
        "name": resume.get("name"),
        "skills": (resume.get("skills") or [])[:20],
        "projects": [
            {"name": p.get("name"), "bullets": (p.get("bullets") or [])[:2]}
            for p in (resume.get("projects") or [])[:4]
            if isinstance(p, dict)
        ],
        "experiences": [
            {"company": e.get("company"), "title": e.get("title")}
            for e in (resume.get("experiences") or [])[:4]
            if isinstance(e, dict)
        ],
    }
    return safe_chat(
        system=(
            "你是 OfferPilot 求职顾问。根据简历与问题给出务实建议："
            "可推荐适配岗位方向、相对某目标（如 Agent 开发）的能力差距与补齐顺序。"
            "禁止编造简历没有的经历；不确定处明确说明。用简洁中文分点回答。"
            + _PLAIN_STYLE
            + _profile_block(state)
        ),
        user=(
            f"用户问题：{state.get('user_input') or ''}\n"
            f"简历摘要：{resume_brief}\n"
            f"检索摘录：{snippets or '无'}"
        ),
        max_tokens=1200,
    )


def _persist_resume_diagnosis(state: GraphState, diag: dict[str, Any]) -> None:
    """Write chat-path diagnosis back to Resume.diagnosis (same as rediagnose API)."""
    resume_id = state.get("resume_id")
    user_id = state.get("user_id")
    if not resume_id or not user_id or not isinstance(diag, dict):
        return
    try:
        from offerpilot.db import SessionLocal
        from offerpilot.models import Resume

        db = SessionLocal()
        try:
            row = db.get(Resume, UUID(str(resume_id)))
            if not row or str(row.user_id) != str(user_id):
                return
            row.diagnosis = diag
            db.commit()
        finally:
            db.close()
    except Exception:  # noqa: BLE001 — never fail chat answer on persist
        return


def generate_node(state: GraphState) -> dict:
    out = _generate_node_raw(state)
    if isinstance(out.get("answer"), str):
        out["answer"] = to_chat_plain(out["answer"])
    return out


def _generate_node_raw(state: GraphState) -> dict:
    trace = list(state.get("node_trace") or [])
    trace.append({"node": "generate", "event": "start"})

    intent = state.get("intent")
    skill_name = state.get("skill_name")
    if intent == "chitchat" or (not skill_name and intent != "task"):
        # 闲聊直答；通用问答优先 DeepSeek（有简历上下文），失败再菜单兜底
        if intent == "chitchat":
            answer = _chitchat_answer(state.get("user_input") or "")
        else:
            answer = _qa_with_llm(state) or _qa_fallback(state.get("user_input") or "")
        return {"answer": answer, "node_trace": trace + [{"node": "generate", "event": "end"}]}

    skill_output = dict(state.get("skill_output") or {})
    tool_results = state.get("tool_results") or []
    # Flatten SkillResult.output so diagnosis/issues are reachable without re-running
    nested_out = skill_output.get("output")
    if isinstance(nested_out, dict):
        for k, v in nested_out.items():
            skill_output.setdefault(k, v)
        if isinstance(nested_out.get("diagnosis"), dict):
            skill_output.setdefault("diagnosis", nested_out["diagnosis"])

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
        if tr.get("tool") in ("plan_mock_interview", "gen_questions"):
            skill_output["interview_plan"] = tr.get("result")
        if tr.get("tool") == "estimate_salary":
            skill_output["salary"] = tr.get("result")
        if tr.get("tool") == "rewrite_resume":
            skill_output["rewrite"] = tr.get("result")
        if tr.get("tool") == "review_applications":
            skill_output["application_review"] = tr.get("result")

    def _ready(*keys: str) -> bool:
        return any(k in skill_output and skill_output.get(k) not in (None, [], {}) for k in keys)

    need_skill = state.get("skill_name") and not _ready(
        "diagnosis",
        "parsed",
        "match",
        "gap_graph",
        "nodes",
        "gaps",
        "interview_plan",
        "questions",
        "salary",
        "p50",
        "by_direction",
        "weight_delta",
        "rewrite",
        "diff",
        "issues",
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
        from offerpilot.config import get_settings
        from offerpilot.services.llm import safe_chat

        nodes = gap.get("nodes") or []
        gaps = gap.get("gaps") or []
        path = gap.get("learning_path") or []
        lines = [f"差距图谱：节点 {len(nodes)}，缺口 {len(gaps)}。"]
        if path:
            lines.append("技术路线：")
            for step in path[:10]:
                lines.append(
                    f"{step.get('step')}. {step.get('title') or step.get('skill_id')}"
                    + (f"：{step.get('why')}" if step.get("why") else "")
                )
                if step.get("project_hint"):
                    lines.append(f"   · 项目锚点：{step.get('project_hint')}")
        else:
            for g in gaps[:10]:
                chain = " → ".join(g.get("prereq_chain") or [])
                lines.append(
                    f"{g.get('priority')}. {g.get('skill_name') or g.get('skill')} "
                    f"（卡：{','.join(g.get('blocks_roles') or [])}）补齐链：{chain}"
                )
                for ft in (g.get("fix_targets") or [])[:1]:
                    lines.append(f"   · {ft}")
        user_warnings = [
            w
            for w in (gap.get("warnings") or [])
            if w
            and not re.search(
                r"降级|关键词差距|图谱无匹配|已跳过孤立|归并到相关图谱",
                str(w),
            )
        ]
        if user_warnings:
            lines.append("说明：" + "；".join(user_warnings))

        rule_answer = "\n".join(lines)
        settings = get_settings()
        resume = state.get("resume_parsed") or {}
        polished = safe_chat(
            system=(
                "你是 OfferPilot 求职顾问。必须正面回应用户问题的每一部分："
                "1) 若问「你是什么模型」：说明你是 OfferPilot Agent，推理模型为当前配置的 DeepSeek；"
                "2) 简历核心卖点（只依据简历，不编造）；"
                "3) 不足与相对 Agent 开发市面要求的技术栈缺失（结合差距清单，把 RAG/LLM/Agent/"
                "Prompt/Function Calling/LlamaIndex/MCP 等一并讲清）；"
                "用简洁中文分点。可在末尾附「差距清单摘要」。"
                + _PLAIN_STYLE
                + _profile_block(state)
            ),
            user=(
                f"用户问题：{state.get('user_input') or ''}\n"
                f"当前模型配置：{settings.llm_model}\n"
                f"简历技能：{(resume.get('skills') or [])[:24]}\n"
                f"项目：{[p.get('name') for p in (resume.get('projects') or [])[:5] if isinstance(p, dict)]}\n"
                f"规则差距结果：\n{rule_answer[:3500]}"
            ),
            max_tokens=1600,
        )
        answer = polished or rule_answer
        if polished and gap.get("provider") != "deepseek":
            gap = {**gap, "provider": "deepseek"}

        return {
            "answer": answer,
            "skill_output": {**skill_output, **gap},
            "degraded": bool(gap.get("degraded") or state.get("degraded")),
            "degraded_reason": state.get("degraded_reason")
            or ("graph_fallback" if gap.get("degraded") else None),
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    # Resume rewrite path
    rewrite = skill_output.get("rewrite") or skill_output.get("output") or skill_output
    if state.get("skill_name") == "resume_rewrite" or rewrite.get("diff") is not None:
        changed = [d for d in (rewrite.get("diff") or []) if d.get("changed")]
        lines = [
            f"简历改写预览：共 {len(rewrite.get('diff') or [])} 条，建议修改 {len(changed)} 条。",
            "不会自动落库，请到「简历分析」确认后写入新版本。",
        ]
        for d in changed[:6]:
            lines.append(f"- 原文：{d.get('before')}")
            lines.append(f"  建议：{d.get('after')}")
        if rewrite.get("risk_flags"):
            lines.append("风险提示：" + "；".join(rewrite.get("risk_flags") or []))
        return {
            "answer": "\n".join(lines),
            "skill_output": {**skill_output, "rewrite": rewrite},
            "degraded": bool(rewrite.get("degraded")),
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    # Application review path
    app_rev = skill_output.get("application_review") or skill_output.get("output") or skill_output
    if state.get("skill_name") == "application_review" or app_rev.get("by_direction") is not None:
        labels = app_rev.get("status_labels") or {}
        lines = [f"投递复盘：共 {app_rev.get('total', 0)} 条记录。"]
        by_status = app_rev.get("by_status") or {}
        parts = [
            f"{labels.get(k, k)} {v}" for k, v in by_status.items() if v
        ]
        if parts:
            lines.append("状态分布：" + " · ".join(parts))
        for d in (app_rev.get("by_direction") or [])[:6]:
            lines.append(
                f"- {d.get('direction')}：{d.get('count')} 条，"
                f"进展率 {d.get('progress_rate')}，拒信率 {d.get('reject_rate')}"
            )
        if app_rev.get("weight_delta"):
            deltas = [f"{k} {v:+}" for k, v in (app_rev.get("weight_delta") or {}).items()]
            lines.append("方向权重建议：" + "；".join(deltas))
        lines.append("行动建议：")
        for i, a in enumerate(app_rev.get("actions") or [], 1):
            lines.append(f"  {i}. {a}")
        return {
            "answer": "\n".join(lines),
            "skill_output": {**skill_output, "application_review": app_rev},
            "degraded": bool(app_rev.get("degraded")),
            "degraded_reason": app_rev.get("degraded_reason"),
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    # Salary path
    salary = skill_output.get("salary") or skill_output.get("output") or skill_output
    if state.get("skill_name") == "salary_plan" or salary.get("p50") is not None:
        lines = [
            f"薪资测算（{salary.get('city')} · {salary.get('role')}）：",
            f"- 分位：P25={salary.get('p25')}K / P50={salary.get('p50')}K / P75={salary.get('p75')}K",
            f"- 建议要价：{salary.get('ask')}K；"
            f"三档 {salary.get('bands', {}).get('conservative')}/"
            f"{salary.get('bands', {}).get('target')}/"
            f"{salary.get('bands', {}).get('stretch')}K",
            "- 谈判话术：",
        ]
        for i, s in enumerate(salary.get("script") or [], 1):
            lines.append(f"  {i}. {s}")
        if salary.get("warnings"):
            lines.append("警告：" + "；".join(salary.get("warnings") or []))
        return {
            "answer": "\n".join(lines),
            "skill_output": {**skill_output, "salary": salary},
            "degraded": bool(salary.get("degraded")),
            "degraded_reason": "salary_table_fallback" if salary.get("degraded") else None,
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    # Mock interview path
    interview_plan = skill_output.get("interview_plan") or skill_output.get("output") or skill_output
    if state.get("skill_name") == "mock_interview" or interview_plan.get("questions"):
        qs = interview_plan.get("questions") or []
        plan_degraded = bool(interview_plan.get("degraded"))
        provider = str(interview_plan.get("provider") or ("rules" if plan_degraded else "llm"))
        label = "规则题库" if provider == "rules" or plan_degraded else "模型出题"
        lines = [
            f"已按简历+JD 生成模拟面试题 {len(qs)} 道（{label}）。",
            "完整逐题作答与评分请打开 /interview 模块。题目预览：",
        ]
        for q in qs[:6]:
            lines.append(f"{q.get('index')}. [{q.get('track')}] {q.get('q')}")
        lines.append("提示：在模块页提交答案可触发追问与四维评分。")
        return {
            "answer": "\n".join(lines),
            "skill_output": {**skill_output, "interview_plan": interview_plan},
            "degraded": plan_degraded,
            "degraded_reason": (
                interview_plan.get("degraded_reason")
                or ("rule_interview" if plan_degraded else None)
            ),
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
    if not isinstance(diag, dict) or "issues" not in diag:
        # SkillResult dumps diagnosis fields under output / top-level issues
        nested = skill_output.get("output")
        if isinstance(nested, dict) and "issues" in nested:
            diag = nested
        elif isinstance(skill_output.get("issues"), list):
            diag = skill_output
    # 仅当本轮意图是简历诊断时，才用 diagnosis 成文（防止同 thread 残留）
    if skill_name == "resume_diagnose" and isinstance(diag, dict) and "issues" in diag:
        from offerpilot.services.diagnose import format_diagnosis_answer

        issues = diag.get("issues") or []
        answer = format_diagnosis_answer(issues)
        # Persist so「问题清单」与会话诊断同源（与 POST /api/resume/{id}/diagnose 一致）
        _persist_resume_diagnosis(state, diag)
        return {
            "answer": answer,
            "skill_output": {**skill_output, "diagnosis": diag},
            "node_trace": trace + [{"node": "generate", "event": "end"}],
        }

    answer = _qa_fallback(state.get("user_input") or "")
    return {
        "answer": answer,
        "skill_output": skill_output,
        "node_trace": trace + [{"node": "generate", "event": "end"}],
    }
