import json
import random
import urllib.request
import uuid
from pathlib import Path

BASE = "http://127.0.0.1:8011"


def req(method, path, data=None, token=None, form_file=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = None
    if form_file:
        boundary = uuid.uuid4().hex
        file_bytes = Path(form_file).read_bytes()
        filename = Path(form_file).name
        parts = [
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
            b"Content-Type: application/pdf\r\n\r\n",
            file_bytes,
            f"\r\n--{boundary}--\r\n".encode(),
        ]
        body = b"".join(parts)
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=90) as resp:
        raw = resp.read()
        if path.endswith("/stream"):
            return raw.decode("utf-8", errors="replace")
        return json.loads(raw.decode("utf-8"))


def main() -> None:
    email = f"jd{random.randint(10000, 99999)}@example.com"
    username = f"jduser{random.randint(10000, 99999)}"
    token = req(
        "POST",
        "/api/auth/register",
        {"email": email, "username": username, "password": "pass1234"},
    )["access_token"]
    print("REGISTER_OK")

    repo_root = Path(__file__).resolve().parents[2]
    pdf = repo_root / "data" / "raw" / "smoke_resume.pdf"
    if not pdf.exists():
        raise SystemExit("missing smoke pdf, run resume smoke first")
    upload = req("POST", "/api/resume/upload", token=token, form_file=str(pdf))
    print("RESUME_OK", upload["resume_id"])

    jd_text = """岗位：后端工程师
任职要求：
1. 熟悉 Python FastAPI，2-4 年经验
2. 熟悉 PostgreSQL Redis
3. 了解 Docker
加分项：LangGraph 经验
能承受一定压力，良好沟通
"""
    match = req(
        "POST",
        "/api/jd/match",
        {
            "raw_text": jd_text,
            "resume_id": upload["resume_id"],
            "title": "Backend",
        },
        token=token,
    )
    print("MATCH_OK", match["match"]["score"], "gaps", len(match["match"]["gaps"]))
    assert "parsed" in match and match["match"]["score"] >= 0

    lst = req("GET", "/api/jd", token=token)
    print("LIST_OK", len(lst))

    chat = req(
        "POST",
        "/api/chat/stream",
        {
            "query": "这份 JD 适合我吗",
            "resume_id": upload["resume_id"],
            "jd_text": jd_text,
        },
        token=token,
    )
    print("CHAT_OK", "event: done" in chat, "jd_analyze" in chat or "analyze_jd" in chat or "匹配" in chat)
    caps = req("GET", "/api/mcp/capabilities")
    assert any(t["name"] == "analyze_jd" for t in caps["tools"])
    assert any(r["name"] == "latest_jd" for r in caps["resources"])
    print("MCP_OK")
    print("JD_SMOKE_ALL_PASSED")


if __name__ == "__main__":
    main()
