from offerpilot.memory.profile_schema import (
    build_retrieval_hint,
    downweight_docs,
    normalize_profile,
)
from offerpilot.memory.profile_store import build_user_summary, recompress_summary


def test_normalize_legacy_fields():
    p = normalize_profile(
        {
            "target_role": "Python后端",
            "salary_city": "杭州",
            "salary_ask": 28,
            "preference_note": "不接受大小周",
        }
    )
    assert p["target_roles"] == ["Python后端"]
    assert p["location_pref"] == ["杭州"]
    assert p["salary_expect"]["min"] == 28
    assert "不接受大小周" in p["constraints"]


def test_summary_template():
    s = build_user_summary({"target_roles": ["后端"], "stage": "面试中", "years": 3})
    assert s.startswith("【求职画像】")
    assert "后端" in s
    assert "面试中" in s


def test_recompress_not_bare_slice_only():
    long_payload = {
        "target_roles": ["A" * 40, "B" * 40],
        "skills": {f"skill{i}": "熟练" for i in range(20)},
        "constraints": [f"c{i}" * 30 for i in range(10)],
        "pending": [f"p{i}" * 30 for i in range(10)],
        "rejected_directions": [f"r{i}" * 20 for i in range(8)],
        "stage": "求职中",
    }
    s = build_user_summary(long_payload)
    assert len(s) <= 500
    assert "【求职画像】" in s
    # recompress API keeps template head
    again = recompress_summary(s + "x" * 200, long_payload)
    assert len(again) <= 500


def test_retrieval_hint_campus_and_downweight():
    hint = build_retrieval_hint(
        {"years": 0, "target_roles": ["后端"], "rejected_directions": ["测试开发"], "stage": "校招"}
    )
    assert hint["level"] == "campus"
    assert "校招" in hint["expand_queries"]
    assert "测试开发" in hint["downweight"]
    docs = [
        {"document": "校招后端培养"},
        {"document": "测试开发岗位说明"},
    ]
    ordered = downweight_docs(docs, hint)
    assert ordered[-1].get("profile_downweighted") is True
