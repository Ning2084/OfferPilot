from __future__ import annotations

import re
from typing import Any

# Base monthly pre-tax KCNY for mid-level (≈3y) by city × role family
CITY_BASE: dict[str, float] = {
    "北京": 1.15,
    "上海": 1.12,
    "深圳": 1.1,
    "杭州": 1.05,
    "广州": 1.0,
    "成都": 0.88,
    "南京": 0.92,
    "武汉": 0.85,
    "西安": 0.82,
    "苏州": 0.95,
    "默认": 0.9,
}

ROLE_P50: dict[str, float] = {
    "后端": 28,
    "前端": 26,
    "全栈": 27,
    "算法": 35,
    "数据": 30,
    "客户端": 27,
    "测试": 22,
    "运维": 24,
    "产品": 25,
    "默认": 26,
}


def _norm_city(city: str) -> str:
    c = (city or "").strip()
    for k in CITY_BASE:
        if k != "默认" and k in c:
            return k
    return "默认"


def _norm_role(role: str) -> str:
    r = (role or "").lower()
    mapping = [
        ("算法", "算法"),
        ("机器学习", "算法"),
        ("ml", "算法"),
        ("数据", "数据"),
        ("前端", "前端"),
        ("react", "前端"),
        ("后端", "后端"),
        ("python", "后端"),
        ("java", "后端"),
        ("go", "后端"),
        ("全栈", "全栈"),
        ("客户端", "客户端"),
        ("ios", "客户端"),
        ("android", "客户端"),
        ("测试", "测试"),
        ("qa", "测试"),
        ("运维", "运维"),
        ("sre", "运维"),
        ("产品", "产品"),
    ]
    for key, fam in mapping:
        if key in r:
            return fam
    # Chinese role without lower
    raw = role or ""
    for key, fam in mapping:
        if key in raw:
            return fam
    return "默认"


def _years_factor(years: float | None) -> float:
    y = 3.0 if years is None else max(0.0, float(years))
    if y <= 1:
        return 0.72
    if y <= 2:
        return 0.85
    if y <= 3:
        return 1.0
    if y <= 5:
        return 1.18
    if y <= 8:
        return 1.35
    return 1.5


def estimate_salary(
    *,
    role: str,
    city: str,
    years: float | None = None,
    expect: float | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    city_key = _norm_city(city)
    role_key = _norm_role(role)
    base = ROLE_P50[role_key] * CITY_BASE[city_key] * _years_factor(years)
    level_l = (level or "").lower()
    if any(x in level_l for x in ("senior", "高", "p7", "p8", "专家")):
        base *= 1.2
    elif any(x in level_l for x in ("junior", "初", "应届", "p5")):
        base *= 0.85

    p50 = round(base)
    p25 = round(base * 0.82)
    p75 = round(base * 1.22)
    warnings: list[str] = []
    degraded = city_key == "默认" or role_key == "默认"
    if city_key == "默认":
        warnings.append(f"城市「{city or '未填'}」无精确样本，已按默认城市系数估算")
    if role_key == "默认":
        warnings.append(f"岗位「{role or '未填'}」归入通用档，建议写明后端/前端等")

    # suggested ask: between p50 and p75, nudged by expect
    ask = round(p50 + (p75 - p50) * 0.45)
    if expect is not None and expect > 0:
        # pull ask toward expect but clamp into [p25, p75*1.05]
        ask = round(0.55 * ask + 0.45 * float(expect))
        ask = int(max(p25, min(round(p75 * 1.05), ask)))

    bands = {
        "conservative": max(p25, ask - max(2, round((ask - p25) * 0.35))),
        "target": ask,
        "stretch": min(round(p75 * 1.08), ask + max(3, round((p75 - ask) * 0.6) + 2)),
    }

    sample = 80 if degraded else 120 + (0 if city_key == "默认" else 40)
    y_label = f"{years} 年" if years is not None else "约 3 年口径"
    scripts = [
        f"开场：基于 {city_key if city_key != '默认' else city or '目标城市'} "
        f"{role_key if role_key != '默认' else role or '本岗位'} {y_label} 市场，"
        f"我了解到中位大约 {p50}K，我的目标总包希望落在 {bands['target']}K 左右。",
        f"锚定：如果职责包含核心链路/带人，我更希望按 {bands['stretch']}K 讨论；"
        f"底线我会守在 {bands['conservative']}K。",
        "交换条件：若现金略低，可谈签字费、年终倍数、远程弹性或职级评审周期。",
        "收尾：我可以先确认职级与考核口径，再给出最终接受区间，方便双方对齐预期。",
    ]

    out: dict[str, Any] = {
        "role": role or role_key,
        "role_family": role_key,
        "city": city or city_key,
        "city_key": city_key,
        "years": years,
        "level": level,
        "expect": expect,
        "p25": p25,
        "p50": p50,
        "p75": p75,
        "ask": ask,
        "bands": bands,
        "script": scripts,
        "currency": "K/月·税前（示意）",
        "sample_size": sample,
        "degraded": degraded,
        "warnings": warnings,
        "method": "builtin_city_role_table",
        "provider": "rules",
    }

    from offerpilot.services.llm import llm_ready, safe_chat_json

    if llm_ready():
        polished = safe_chat_json(
            system=(
                "基于给定薪资分位，生成 4 条中文谈判话术。"
                '输出 JSON：{"script":[str,str,str,str]}。不要改动数字本身。'
            ),
            user=str({k: out[k] for k in ("city", "role", "p25", "p50", "p75", "ask", "bands")}),
        )
        if isinstance(polished, dict) and isinstance(polished.get("script"), list) and polished["script"]:
            from offerpilot.services.plain_text import to_chat_plain

            out["script"] = [to_chat_plain(str(s)) for s in polished["script"][:6] if s]
            out["provider"] = "deepseek"
            # 话术已增强；城市/岗位缺省仍保留 degraded 标记
    return out


def parse_salary_query(text: str) -> dict[str, Any]:
    """Best-effort extract role/city/years from free text."""
    city = "上海"
    for c in CITY_BASE:
        if c != "默认" and c in text:
            city = c
            break
    years = None
    m = re.search(r"(\d+(?:\.\d+)?)\s*年", text)
    if m:
        years = float(m.group(1))
    role = "后端工程师"
    for key in ("算法", "前端", "后端", "全栈", "数据", "测试", "运维", "产品", "客户端"):
        if key in text:
            role = f"{key}工程师" if key != "产品" else "产品经理"
            break
    expect = None
    em = re.search(r"期望\s*(\d+)\s*[kK千]?", text)
    if em:
        expect = float(em.group(1))
    return {"role": role, "city": city, "years": years, "expect": expect}
