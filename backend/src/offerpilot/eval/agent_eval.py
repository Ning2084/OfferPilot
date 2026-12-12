"""Minimal agent eval skeleton for resume diagnose path."""

from __future__ import annotations

from offerpilot.services.diagnose import diagnose_resume
from offerpilot.schemas import ResumeJSON


SAMPLE_CASES = [
    {
        "name": "missing_metrics",
        "parsed": {
            "user_id": "sample",
            "version": 1,
            "name": "张三",
            "educations": [],
            "experiences": [
                {
                    "company": "某公司",
                    "title": "工程师",
                    "start": None,
                    "end": None,
                    "bullets": ["负责后端开发与接口联调"],
                }
            ],
            "projects": [],
            "skills": ["Python", "FastAPI"],
            "parse_warnings": [],
            "source_file": "",
            "created_at": "",
        },
    }
]


def run_smoke() -> dict:
    results = []
    for case in SAMPLE_CASES:
        diag = diagnose_resume(ResumeJSON.model_validate(case["parsed"]))
        results.append(
            {
                "case": case["name"],
                "issue_count": len(diag.issues),
                "ok": diag.ok,
            }
        )
    return {"cases": results, "pass": all(r["issue_count"] > 0 for r in results)}


if __name__ == "__main__":
    print(run_smoke())
