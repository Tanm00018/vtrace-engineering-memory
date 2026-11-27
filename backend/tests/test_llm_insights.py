import json, shutil, sqlite3, subprocess, sys, tempfile, threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.app import database, insights, llm, memory_intelligence as mem   # noqa: E402
from backend.app.config import settings                                          # noqa: E402

SEEN = {}


class Mock(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.update(path=self.path, headers={k.lower(): v for k, v in self.headers.items()}, body=body)
        if self.path.startswith("/err"):
            self.send_response(401); self.end_headers(); self.wfile.write(b'{"error":"bad key sk-secret"}'); return
        out = ({"content": [{"type": "text", "text": "claude says hi"}]} if self.path == "/v1/messages"
               else {"choices": [{"message": {"content": "openai-style says hi"}}]})
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps(out).encode())

    def log_message(self, *a):
        pass


@contextmanager
def server():
    srv = HTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_port}"
    finally:
        srv.shutdown()


@contextmanager
def cfg(**kw):
    old = {k: getattr(settings, k) for k in kw}
    for k, v in kw.items(): setattr(settings, k, v)
    try: yield
    finally:
        for k, v in old.items(): setattr(settings, k, v)


def test_openai_compatible_request_and_parse():
    with server() as url, cfg(llm_provider="gemini", llm_api_key="sk-test", llm_base_url=url + "/v1", llm_model="m1"):
        assert llm.complete("sys", "hello") == "openai-style says hi"
        assert SEEN["path"] == "/v1/chat/completions" and SEEN["headers"]["authorization"] == "Bearer sk-test"
        assert SEEN["body"]["model"] == "m1" and SEEN["body"]["messages"][0]["role"] == "system"


def test_anthropic_request_and_parse():
    with server() as url, cfg(llm_provider="anthropic", llm_api_key="sk-ant", llm_base_url=url, llm_model=""):
        assert llm.complete("be brief", "hello") == "claude says hi"
        assert SEEN["path"] == "/v1/messages" and SEEN["headers"]["x-api-key"] == "sk-ant"
        assert SEEN["headers"]["anthropic-version"] == "2023-06-01" and SEEN["body"]["system"] == "be brief"
        assert SEEN["body"]["model"] == "claude-haiku-5-5"


def test_missing_key_unreachable_and_secret_redaction():
    with cfg(llm_provider="openai", llm_api_key="", llm_base_url=""):
        try: llm.complete("s", "u"); assert False
        except llm.LLMError as e: assert "LLM_API_KEY" in str(e)
    with cfg(llm_provider="ollama", llm_api_key="", llm_base_url="http://127.0.0.1:9/v1"):
        try: llm.complete("s", "u"); assert False
        except llm.LLMError as e: assert "Could not reach" in str(e)
    with server() as url, cfg(llm_provider="openai", llm_api_key="sk-secret", llm_base_url=url + "/err"):
        try: llm.complete("s", "u"); assert False
        except llm.LLMError as e: assert "sk-secret" not in str(e) and "401" in str(e)


@contextmanager
def temp_project():
    tmp = Path(tempfile.mkdtemp())
    repo = tmp / "repo"; repo.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()
    run("init", "-q"); run("config", "user.email", "t@t"); run("config", "user.name", "Tester")
    (repo / "fetch.py").write_text("def fetch(url):\n    return get(url)\n"); run("add", "."); run("commit", "-qm", "Initial fetch helper")
    (repo / "fetch.py").write_text("def fetch(url):\n    for _ in range(3):\n        try:\n            return get(url)\n        except TimeoutError:\n            pass\n")
    run("commit", "-qam", "Add retry logic to fetch because the upstream API is flaky")
    head = run("rev-parse", "HEAD")
    db = tmp / "t.db"; shutil.copy(ROOT / "data" / "vtrace.db", db)
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO projects (id,name,path,language_stats) VALUES ('p1','demo',?,'{\"Python\": 1}')", (str(repo),))
    conn.execute("INSERT INTO files (id,project_id,path,filename,extension,language,content_preview) VALUES "
                 "('f1','p1','fetch.py','fetch.py','.py','Python','def fetch(url): ...')")
    conn.execute("INSERT INTO commits (id,project_id,commit_hash,author_name,timestamp,message,changed_files,additions,deletions) "
                 "VALUES ('c1','p1',?,'Tester','2026-10-01T00:00:00','Add retry logic to fetch because the upstream API is flaky','[\"fetch.py\"]',5,1)", (head,))
    conn.commit(); conn.close()
    old = database.DATABASE_PATH; database.DATABASE_PATH = db
    try: yield head
    finally: database.DATABASE_PATH = old


def test_explain_commit_sends_real_diff_then_caches():
    with temp_project() as head, cfg(llm_provider="local"):
        captured = {}
        orig = llm.complete
        llm.complete = lambda system, user, **kw: captured.update(user=user) or "It adds retries."
        try:
            r = insights.explain_commit("p1", head[:8])
            assert r["mode"] == "ai" and "retries" in r["explanation"]
            assert "range(3)" in captured["user"] and "flaky" in captured["user"]
            llm.complete = lambda *a, **k: (_ for _ in ()).throw(AssertionError("should be cached"))
            assert insights.explain_commit("p1", head)["cached"] is True
        finally:
            llm.complete = orig


def test_explain_and_overview_fall_back_without_llm():
    with temp_project() as head, cfg(llm_provider="none"):
        r = insights.explain_commit("p1", head)
        assert r["mode"] == "basic" and "fetch.py" in r["explanation"] and r["llm_error"]
        o = insights.repo_overview("p1")
        assert o["mode"] == "basic" and "demo" in o["overview"] and "Add retry logic" in o["overview"]
        try: insights.explain_commit("p1", "zz; rm -rf /"); assert False
        except ValueError: pass


def test_chat_retrieval_includes_commit_history():
    with temp_project(), cfg(llm_provider="none"):
        r = mem.retrieve_project_context("p1", "Why was retry logic added to fetch?")
        assert any(s["path"].startswith("commit:") for s in r["sources"]) and "AI model unavailable" in r["answer"]


if __name__ == "__main__":
    for n in [k for k in dict(globals()) if k.startswith("test_")]:
        globals()[n](); print("PASS", n)
