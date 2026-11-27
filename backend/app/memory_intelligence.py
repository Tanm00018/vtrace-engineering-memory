"""Engineering memory: chunk -> offline hashed embeddings (SQLite) -> retrieve -> optional LLM."""
import hashlib
import json
import re
from pathlib import Path

import numpy as np

from backend.app import llm
from backend.app.database import changed_paths, get_connection, get_project_by_id

MIN_SIMILARITY = 0.08
DIM, CHUNK_SIZE, CHUNK_OVERLAP, MAX_FILE_BYTES = 512, 1400, 200, 1_000_000
LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock"}
IGNORED = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", ".next"}
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]+")
PARTS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
STOP = {"the", "and", "for", "why", "was", "what", "how", "does", "did", "this", "that", "with", "from", "are", "which"}

SYSTEM_PROMPT = (
    "You are VTrace, a repository analysis assistant. Use only the supplied repository evidence. "
    "Prefer actual source code over README descriptions. Sources named commit:<hash> are git commit "
    "records: use them to explain how the project changed and why, citing the short hash. Say clearly when "
    "a reason is not stated in the evidence instead of guessing. Do not merge separate functions or modules "
    "into one flow unless the code shows they are connected. Name exact file paths and function names."
)


def _tokens(text):
    out = []
    for word in WORD.findall(text):
        out.append(word.lower())
        out += [p.lower() for p in PARTS.findall(word.replace("_", " ")) if len(p) > 1]
    return [t for t in out if t not in STOP]


def embed(text):
    vec = np.zeros(DIM, dtype=np.float32)
    for token in _tokens(text):
        h = int(hashlib.md5(token.encode()).hexdigest()[:8], 16)
        vec[h % DIM] += 1.0 if (h >> 20) & 1 else -1.0
    vec = np.sign(vec) * np.log1p(np.abs(vec))
    norm = np.linalg.norm(vec)
    return vec / norm if norm else vec


def _chunks(content):
    content, start, out = content.strip(), 0, []
    while start < len(content):
        end = min(start + CHUNK_SIZE, len(content))
        if end < len(content):
            cut = content.rfind("\n", start + CHUNK_SIZE // 2, end)
            end = cut if cut > start else end
        piece = content[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(content):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)
    return out


def _ensure_table(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS chunks (
        id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL,
        path TEXT NOT NULL, chunk INTEGER NOT NULL, source_type TEXT, text TEXT NOT NULL, vec BLOB NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_project ON chunks(project_id)")


def index_project_memory(project_id):
    project = get_project_by_id(project_id)
    if not project:
        raise ValueError("Project not found.")
    root = Path(project["path"]).expanduser() if project.get("path") else None
    root = root.resolve() if root and root.is_dir() else None
    conn = get_connection()
    try:
        _ensure_table(conn)
        rows = conn.execute("SELECT path, content_preview FROM files WHERE project_id = ?", (project_id,)).fetchall()
        conn.execute("DELETE FROM chunks WHERE project_id = ?", (project_id,))
        total = 0
        for row in rows:
            rel = row["path"]
            if any(part in IGNORED for part in Path(rel).parts) or Path(rel).name in LOCKFILES:
                continue
            text, source = "", "indexed_preview"
            if root:
                candidate = (root / rel).resolve()
                if root in candidate.parents and candidate.is_file() and candidate.stat().st_size <= MAX_FILE_BYTES:
                    try:
                        text, source = candidate.read_text(encoding="utf-8", errors="replace"), "repository_file"
                    except OSError:
                        pass
            text = text or (row["content_preview"] or "")
            for i, piece in enumerate(_chunks(text)):
                doc = f"File: {rel}\n\n{piece}"
                conn.execute("INSERT INTO chunks (project_id, path, chunk, source_type, text, vec) VALUES (?,?,?,?,?,?)",
                             (project_id, rel, i, source, doc, embed(doc).tobytes()))
                total += 1
        for c in conn.execute("SELECT commit_hash, author_name, timestamp, message, changed_files, additions, "
                              "deletions FROM commits WHERE project_id = ?", (project_id,)).fetchall():
            files = ", ".join(changed_paths(c["changed_files"])[:15])
            doc = (f"Commit {c['commit_hash'][:8]} by {c['author_name']} on {c['timestamp'][:10]}\n"
                   f"Message: {c['message']}\nFiles changed: {files} (+{c['additions']}/-{c['deletions']})")
            conn.execute("INSERT INTO chunks (project_id, path, chunk, source_type, text, vec) VALUES (?,?,?,?,?,?)",
                         (project_id, f"commit:{c['commit_hash'][:8]}", 0, "commit", doc, embed(doc).tobytes()))
            total += 1
        conn.commit()
        return {"project_id": project_id, "indexed_chunks": total}
    finally:
        conn.close()


def _evidence_summary(question, sources, reason=""):
    keys = set(_tokens(question))
    lines = [f"AI model unavailable ({reason or 'not configured'}). Most relevant repository evidence:"]
    for s in sources:
        body = [l.strip() for l in s["snippet"].splitlines()[2:] if l.strip()]
        best = sorted(body, key=lambda l: -len(keys & set(_tokens(l))))[:3]
        lines.append(f"\n{s['path']}\n" + "\n".join(f"  {l[:160]}" for l in best))
    return "\n".join(lines)


def _ask_llm(question, project, sources):
    context = "\n\n".join(f"Source: {s['path']} (chunk {s['chunk']})\n{s['snippet'][:850]}" for s in sources)
    user = (f"Repository: {project.get('name')}\nQuestion: {question}\n\nRetrieved repository evidence:\n{context}")
    return llm.complete(SYSTEM_PROMPT, user, max_tokens=700)


def retrieve_project_context(project_id, question, limit=5):
    question = (question or "").strip()
    if not question:
        raise ValueError("Question cannot be empty.")
    project = get_project_by_id(project_id)
    if not project:
        raise ValueError("Project not found.")

    conn = get_connection()
    try:
        _ensure_table(conn)
        have = conn.execute("SELECT COUNT(*) FROM chunks WHERE project_id = ?", (project_id,)).fetchone()[0]
    finally:
        conn.close()
    if not have:                                   # index once, not on every question
        index_project_memory(project_id)

    conn = get_connection()
    try:
        rows = conn.execute("SELECT path, chunk, source_type, text, vec FROM chunks WHERE project_id = ?",
                            (project_id,)).fetchall()
    finally:
        conn.close()
    base = {"project_id": project_id, "question": question}
    if not rows:
        return {**base, "mode": "no_content", "answer": "No searchable repository content was found.", "sources": []}

    scores = np.vstack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows]) @ embed(question)
    raw = scores.copy()                            # raw similarity, before path/code boosts
    named = [p.strip(".,;:?") for p in re.findall(r"[\w./-]+\.\w{1,5}", question)]
    history = bool(re.search(r"\\b(why|when|who|change[ds]?|commit|history|added|removed|fix(ed)?|introduc)", question, re.I))
    for i, r in enumerate(rows):
        if history and r["source_type"] == "commit":
            scores[i] += 0.08
        if any(r["path"].endswith(p) for p in named):
            scores[i] += 0.35
        elif r["path"].endswith((".py", ".js", ".jsx", ".ts", ".tsx")):
            scores[i] += 0.04

    sources, per_file = [], {}
    for i in np.argsort(-scores):
        r = rows[i]
        if raw[i] < MIN_SIMILARITY or per_file.get(r["path"], 0) >= 2:
            continue
        per_file[r["path"]] = per_file.get(r["path"], 0) + 1
        sources.append({"path": r["path"], "chunk": r["chunk"], "source_type": r["source_type"],
                        "distance": round(float(1 - scores[i]), 4), "snippet": r["text"][:1200]})
        if len(sources) >= max(1, min(int(limit), 8)):
            break
    if not sources:
        return {**base, "mode": "no_match", "answer": "Nothing in this repository matched that question.", "sources": []}

    try:
        return {**base, "mode": "rag", "answer": _ask_llm(question, project, sources), "sources": sources}
    except llm.LLMError as exc:
        return {**base, "mode": "retrieval_only", "llm_error": str(exc),
                "answer": _evidence_summary(question, sources, str(exc)), "sources": sources}
