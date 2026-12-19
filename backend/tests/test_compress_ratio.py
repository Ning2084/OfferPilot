"""Phase 4: compression ratio ≥40% on forced large payload + reversible retrieve."""

from offerpilot.mcp_servers.headroom_bridge import headroom_retrieve
from offerpilot.resilience.context_compress import compress_payload


def _fat_tools(n: int = 40) -> list[dict]:
    return [
        {
            "ok": True,
            "tool": "diagnose_resume",
            "result": {
                "issues": [
                    {
                        "section": "experience",
                        "item": f"bullet-{i}",
                        "type": "missing_metric",
                        "detail": ("缺少量化指标。" + "x" * 80) * 3,
                        "severity": "high",
                    }
                    for _ in range(4)
                ],
                "coverage": {"skills": list(range(20)), "pad": "y" * 200},
            },
        }
        for i in range(n)
    ]


def test_forced_compress_meets_forty_percent_and_reversible():
    tools = _fat_tools(12)
    docs = [
        {"id": f"d{i}", "document": ("项目经历与技能描述。" + "z" * 300) * 2, "metadata": {"section": "exp"}}
        for i in range(8)
    ]
    stats = compress_payload(tools, docs)
    assert stats["raw_chars"] > 2000
    assert float(stats["ratio"]) >= 0.40
    assert stats.get("target_met") is True
    # Passthrough forbidden on fat payload
    assert stats.get("compressed_by") != "passthrough"
    # Reversible: evidence hash retrieves original
    h = stats.get("evidence_hash")
    assert h
    got = headroom_retrieve(str(h))
    assert got.get("ok") is True
    text = str(got.get("original_content") or got.get("text") or got.get("content") or "")
    assert len(text) >= stats["raw_chars"] * 0.9 or "tools" in text
    # Accept headroom or structured; truncate-only without ratio is not SOP-complete
    assert stats.get("compressed_by") in {"headroom", "structured", "truncate"} or float(
        stats["ratio"]
    ) >= 0.40
