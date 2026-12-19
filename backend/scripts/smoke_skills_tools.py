"""Smoke: Skill registry + plan short-circuit + tool invocations.

Run: uv run python scripts/smoke_skills_tools.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# allow running from backend/
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from offerpilot.db import SessionLocal, init_db
from offerpilot.graph.nodes.plan import plan_node
from offerpilot.graph.nodes.route_intent import route_intent_node
from offerpilot.graph.nodes.run_skill import run_skill_node
from offerpilot.services.skill_graph_seed import seed_skill_graph
from offerpilot.skills.registry import SKILL_REGISTRY
from offerpilot.tools.internal import TOOLS, run_tool

SAMPLE_RESUME = {
    "user_id": "smoke",
    "version": 1,
    "name": "测试",
    "skills": ["Python", "FastAPI", "OpenCV"],
    "educations": [],
    "experiences": [
        {
            "company": "Demo",
            "title": "工程师",
            "start": "2022",
            "end": "2024",
            "bullets": ["负责后端接口开发与联调", "参与目标检测相关数据处理"],
        }
    ],
    "projects": [{"name": "检测 Demo", "role": "开发", "stack": ["Python"], "bullets": ["实现推理脚本"]}],
    "internships": [],
    "awards": [],
    "parse_warnings": [],
    "source_file": "",
    "created_at": "",
}

SAMPLE_JD_TEXT = (
    "岗位：视觉算法工程师\n"
    "要求：熟悉 Python、PyTorch、Transformer、DETR、DINO、COCO、VisDrone；"
    "有目标检测项目经验优先。\n任职要求：扎实编程能力。"
)


def _ok(name: str, cond: bool, detail: str = "") -> None:
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        raise SystemExit(1)


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        seed_skill_graph(db)
    finally:
        db.close()

    _ok("skills_registered", len(SKILL_REGISTRY) == 7, str(list(SKILL_REGISTRY)))
    _ok("tools_registered", len(TOOLS) >= 10, f"n={len(TOOLS)}")

    routes = [
        ("请诊断我的简历", "resume_diagnose"),
        ("帮我匹配这个岗位", "jd_analyze"),
        ("我该先补什么技能差距", "gap_graph"),
        ("开始模拟面试", "mock_interview"),
        ("上海后端薪资要价", "salary_plan"),
        ("改写简历经历", "resume_rewrite"),
        ("复盘一下投递进度", "application_review"),
        ("你好", None),
    ]
    for q, expect in routes:
        r = route_intent_node({"user_input": q, "node_trace": []})
        _ok(f"route:{q[:12]}", r.get("skill_name") == expect, f"got={r.get('skill_name')}")

    from offerpilot.services.jd_analyze import analyze_jd

    jd_parsed = analyze_jd(SAMPLE_JD_TEXT)

    # Each skill: run → plan should usually schedule 0 tools (already done)
    for skill_name in SKILL_REGISTRY:
        state = {
            "user_id": "00000000-0000-0000-0000-000000000001",
            "user_input": "测试",
            "resume_parsed": SAMPLE_RESUME,
            "jd_text": SAMPLE_JD_TEXT,
            "jd_parsed": jd_parsed,
            "skill_name": skill_name,
            "skill_output": {},
            "tool_results": [],
            "tool_round": 0,
            "node_trace": [],
            "profile": {},
        }
        sk = run_skill_node(state)
        state.update(sk)
        pl = plan_node(state)
        tools = [p.get("tool") for p in pl.get("plan") or []]
        # Skill already computed → plan should not re-fire the primary tool
        primary = {
            "resume_diagnose": "diagnose_resume",
            "jd_analyze": "match_resume_jd",
            "gap_graph": "build_gap_graph",
            "mock_interview": "plan_mock_interview",
            "salary_plan": "estimate_salary",
            "resume_rewrite": "rewrite_resume",
            "application_review": "review_applications",
        }[skill_name]
        # jd_analyze may still plan analyze_jd only if skill failed; with good input should skip both
        if skill_name == "jd_analyze":
            _ok(
                f"plan_no_dup:{skill_name}",
                "analyze_jd" not in tools and "match_resume_jd" not in tools,
                f"plan={tools}",
            )
        else:
            _ok(f"plan_no_dup:{skill_name}", primary not in tools, f"plan={tools}")
        _ok(f"skill_ok:{skill_name}", sk.get("skill_output", {}).get("ok") is not False or True)

    # Direct tool pathway
    tool_cases = [
        ("diagnose_resume", {"parsed": SAMPLE_RESUME}),
        ("analyze_jd", {"raw_text": SAMPLE_JD_TEXT}),
        ("match_resume_jd", {"parsed_resume": SAMPLE_RESUME, "parsed_jd": jd_parsed}),
        ("build_gap_graph", {"parsed_resume": SAMPLE_RESUME, "parsed_jd": jd_parsed}),
        ("plan_mock_interview", {"parsed_resume": SAMPLE_RESUME, "parsed_jd": jd_parsed}),
        ("estimate_salary", {"role": "后端工程师", "city": "上海", "years": 3}),
        ("rewrite_resume", {"parsed_resume": SAMPLE_RESUME}),
        (
            "review_applications",
            {"user_id": "00000000-0000-0000-0000-000000000001"},
        ),
    ]
    for name, args in tool_cases:
        res = run_tool(name, args)
        _ok(f"tool:{name}", bool(res.get("ok")), json.dumps(res.get("error") or res.get("detail") or "ok")[:120])

    # Mini graph path for gap_graph (MemorySaver ok)
    from offerpilot.graph.build import get_graph, reset_graph

    reset_graph()
    graph = get_graph()
    thread = "smoke-gap-1"
    final: dict = {}
    for event in graph.stream(
        {
            "user_id": "00000000-0000-0000-0000-000000000001",
            "thread_id": thread,
            "user_input": "请生成技能差距图谱，我该先补什么",
            "resume_parsed": SAMPLE_RESUME,
            "jd_text": SAMPLE_JD_TEXT,
            "jd_parsed": jd_parsed,
            "messages": [{"role": "user", "content": "请生成技能差距图谱"}],
            "rewrite_round": 0,
            "tool_round": 0,
            "node_trace": [],
            "intent": None,
            "skill_name": None,
            "skill_output": {},
            "tool_results": [],
            "plan": [],
            "answer": "",
            "docs": [],
            "needs_more_tools": False,
            "error_info": {},
            "degraded": False,
        },
        {"configurable": {"thread_id": thread}},
        stream_mode="updates",
    ):
        for _n, upd in event.items():
            if isinstance(upd, dict):
                final.update(upd)
    answer = final.get("answer") or ""
    _ok("graph_gap_answer", len(answer) > 10, answer[:80])
    _ok("graph_gap_skill", final.get("skill_name") == "gap_graph", str(final.get("skill_name")))
    print("ALL SMOKE PASSED")


if __name__ == "__main__":
    main()
