"""AI repository overview and 'why was this change made?' explanations (cached in SQLite)."""
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from backend.app import llm
from backend.app.database import changed_paths, get_connection, get_project_by_id

MAX_DIFF_CHARS = 12_000
OVERVIEW_SYSTEM = (
    "You are VTrace, an assistant that helps developers understand a repository they did not write. "
    "Using ONLY the supplied evidence, write a clear overview with these headings: Purpose, Architecture, "
    "Key files and modules, Technology, How it has evolved (from the commits), Where to start reading. "
    "Be concrete, name real files, and say 'not clear from the evidence' instead of guessing."
)
COMMIT_SYSTEM = (
    "You are VTrace. Explain a single git commit to a developer who is new to the project. Use ONLY the "
    "commit message and diff provided. Give: 1) What changed (plain English), 2) Why it was probably made - "
    "clearly separate the reason STATED in the commit message from anything you are INFERRING, "
    "3) What else in the code may be affected. Keep it under 250 words."
)


def _ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS insights (
        project_id TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, content TEXT NOT NULL,
        model TEXT, created_at TEXT, PRIMARY KEY (project_id, kind, key))""")


def _cached(project_id, kind, key):
    conn = get_connection()
    try:
        _ensure(conn)
        return conn.execute("SELECT content, model FROM insights WHERE project_id=? AND kind=? AND key=?",
                            (project_id, kind, key)).fetchone()
    finally:
        conn.close()


def _store(project_id, kind, key, content, model):
    conn = get_connection()
    try:
        _ensure(conn)
        conn.execute("INSERT OR REPLACE INTO insights VALUES (?,?,?,?,?,?)",
                     (project_id, kind, key, content, model, datetime.now(timezone.utc).isoformat()))
        conn.commit()
    finally:
        conn.close()


def _rows(sql, params):
    conn = get_connection()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _overview_context(project):
    pid = project["id"]
    files = _rows("SELECT path, filename, content_preview FROM files WHERE project_id=? ORDER BY path", (pid,))
    readme = next((f["content_preview"] for f in files if f["filename"].lower().startswith("readme")), "") or ""
    deps = _rows("SELECT DISTINCT name FROM dependencies WHERE project_id=? LIMIT 30", (pid,))
    syms = _rows("SELECT name, kind FROM symbols WHERE project_id=? AND kind IN ('class','function') LIMIT 40", (pid,))
    commits = _rows("SELECT message, author_name, timestamp FROM commits WHERE project_id=? "
                    "ORDER BY timestamp DESC LIMIT 20", (pid,))
    langs = json.loads(project.get("language_stats") or "{}") if isinstance(project.get("language_stats"), str) else {}
    parts = [f"Repository: {project['name']}", f"Languages (file counts): {langs}",
             "README (start):\n" + readme[:3000],
             "Files:\n" + "\n".join(f["path"] for f in files[:80]),
             "Dependencies: " + ", ".join(d["name"] for d in deps),
             "Main classes/functions: " + ", ".join(s["name"] for s in syms),
             "Recent commits (newest first):\n" + "\n".join(
                 f"- {c['timestamp'][:10]} {c['author_name']}: {c['message'].splitlines()[0][:120]}" for c in commits)]
    return "\n\n".join(parts)[:14_000], files, deps, commits, langs


def _basic_overview(project, files, deps, commits, langs):
    entry = [f["path"] for f in files if f["filename"] in
             {"main.py", "app.py", "manage.py", "index.js", "server.js", "App.jsx", "index.html"}]
    lines = [f"{project['name']}", f"Files: {len(files)} · Commits indexed: {len(commits)}+ · "
             f"Dependencies: {len(deps)}", "Languages: " + (", ".join(f"{k} ({v})" for k, v in langs.items()) or "n/a")]
    if entry:
        lines.append("Likely entry points: " + ", ".join(entry[:6]))
    if deps:
        lines.append("Key dependencies: " + ", ".join(d["name"] for d in deps[:12]))
    lines.append("\nRecent changes:")
    lines += [f"- {c['timestamp'][:10]} {c['message'].splitlines()[0][:100]} ({c['author_name']})" for c in commits[:8]]
    lines.append("\nConnect an AI model in .env (LLM_PROVIDER / LLM_API_KEY) to get a written explanation "
                 "of the purpose and architecture.")
    return "\n".join(lines)


def repo_overview(project_id, refresh=False):
    project = get_project_by_id(project_id)
    if not project:
        raise ValueError("Project not found.")
    if not refresh:
        hit = _cached(project_id, "overview", "main")
        if hit:
            return {"overview": hit["content"], "mode": "ai", "model": hit["model"], "cached": True}
    context, files, deps, commits, langs = _overview_context(project)
    try:
        text = llm.complete(OVERVIEW_SYSTEM, context, max_tokens=1100)
        model = llm.status()["model"]
        _store(project_id, "overview", "main", text, model)
        return {"overview": text, "mode": "ai", "model": model, "cached": False}
    except llm.LLMError as exc:
        return {"overview": _basic_overview(project, files, deps, commits, langs), "mode": "basic",
                "llm_error": str(exc)}


def _git_show(repo_path, commit_hash):
    root = Path(repo_path)
    if not root.is_dir():
        return ""
    try:
        out = subprocess.run(["git", "-C", str(root), "show", "--no-color", "--stat", "--patch",
                              "--format=fuller", "-n", "1", commit_hash],
                             capture_output=True, text=True, timeout=20, check=True).stdout
    except (subprocess.SubprocessError, OSError):
        return ""
    return out[:MAX_DIFF_CHARS] + ("\n... [diff truncated]" if len(out) > MAX_DIFF_CHARS else "")


def explain_commit(project_id, commit_hash, refresh=False):
    if not re.fullmatch(r"[0-9a-fA-F]{7,64}", commit_hash or ""):
        raise ValueError("Invalid commit hash.")
    project = get_project_by_id(project_id)
    if not project:
        raise ValueError("Project not found.")
    rows = _rows("SELECT * FROM commits WHERE project_id=? AND commit_hash LIKE ? LIMIT 1",
                 (project_id, commit_hash.lower() + "%"))
    if not rows:
        raise ValueError("Commit not found in this project.")
    commit = dict(rows[0])
    full = commit["commit_hash"]
    if not refresh:
        hit = _cached(project_id, "commit", full)
        if hit:
            return {"commit_hash": full, "explanation": hit["content"], "mode": "ai", "cached": True}

    changed = changed_paths(commit.get("changed_files"))
    diff = _git_show(project["path"], full)
    facts = (f"Commit {full[:8]} by {commit['author_name']} on {commit['timestamp'][:10]}\n"
             f"Message: {commit['message']}\nFiles changed ({len(changed)}): {', '.join(changed[:20])}\n"
             f"Lines: +{commit['additions']} / -{commit['deletions']}")
    try:
        text = llm.complete(COMMIT_SYSTEM, facts + "\n\nDiff:\n" + (diff or "(diff not available locally)"),
                            max_tokens=700)
        _store(project_id, "commit", full, text, llm.status()["model"])
        return {"commit_hash": full, "explanation": text, "mode": "ai", "cached": False}
    except llm.LLMError as exc:
        basic = facts + ("\n\nNo AI model is available, so this is the recorded information only. "
                         "Add an API key in .env for a plain-English explanation of why this was changed.")
        return {"commit_hash": full, "explanation": basic, "mode": "basic", "llm_error": str(exc)}
