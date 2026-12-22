import json
import random
import urllib.request
import uuid
from pathlib import Path

BASE = "http://127.0.0.1:8011"
PROXY = "http://127.0.0.1:5173"


def req(method, path, data=None, token=None, form_file=None, base=BASE):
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
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(base + path, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=90) as resp:
        raw = resp.read()
        ctype = resp.headers.get("Content-Type", "")
        if "text/event-stream" in ctype or path.endswith("/stream"):
            return raw.decode("utf-8", errors="replace")
        if not raw:
            return None
        return json.loads(raw.decode("utf-8"))


def main() -> None:
    email = f"demo{random.randint(10000, 99999)}@example.com"
    username = f"user{random.randint(10000, 99999)}"
    reg = req(
        "POST",
        "/api/auth/register",
        {"email": email, "username": username, "password": "pass1234"},
    )
    token = reg["access_token"]
    print("REGISTER_OK", email)
    me = req("GET", "/api/auth/me", token=token)
    print("ME_OK", me["username"])

    repo_root = Path(__file__).resolve().parents[2]
    pdf = repo_root / "data" / "raw" / "smoke_resume.pdf"
    upload = req("POST", "/api/resume/upload", token=token, form_file=str(pdf))
    print(
        "UPLOAD_OK",
        upload["version"],
        "issues",
        len(upload["diagnosis"]["issues"]),
        upload["resume_id"],
    )
    lst = req("GET", "/api/resume", token=token)
    print("LIST_OK", len(lst))
    diag = req("POST", f"/api/resume/{upload['resume_id']}/diagnose", token=token)
    print("DIAG_OK", len(diag["issues"]))
    graph = req("GET", "/api/graph/mermaid")
    print("GRAPH_OK", "load_profile" in graph["mermaid"])
    chat = req(
        "POST",
        "/api/chat/stream",
        {"query": "请诊断我的简历", "resume_id": upload["resume_id"]},
        token=token,
    )
    print("CHAT_OK", "event: done" in chat, "len", len(chat))
    health = req("GET", "/api/health", base=PROXY)
    print("PROXY_OK", health)
    print("SMOKE_ALL_PASSED")


if __name__ == "__main__":
    main()
