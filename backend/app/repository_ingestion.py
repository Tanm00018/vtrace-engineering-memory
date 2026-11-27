import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from git import Repo, GitCommandError
from backend.app.database import PROJECT_ROOT, get_connection

REPOSITORIES_DIR = PROJECT_ROOT / "data" / "repositories"
IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    "dist", "build", ".next", ".idea"
}
MAX_FILE_BYTES = 1_000_000
MAX_FILES = 5000

LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
    ".c": "C", ".h": "C", ".cpp": "C++", ".go": "Go",
    ".rs": "Rust", ".rb": "Ruby", ".php": "PHP",
    ".html": "HTML", ".css": "CSS", ".sql": "SQL",
    ".sh": "Shell", ".json": "JSON", ".md": "Markdown",
}


def clone_github_repository(url: str) -> dict:
    parsed = urlparse(url.strip())

    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Provide a public HTTPS GitHub repository URL.")

    parts = parsed.path.strip("/").split("/")
    if len(parts) != 2:
        raise ValueError("Use https://github.com/owner/repository")

    owner, name = parts
    if name.endswith(".git"):
        name = name[:-4]

    if not all(
        part and all(c.isalnum() or c in "._-" for c in part)
        for part in (owner, name)
    ):
        raise ValueError("Invalid GitHub repository owner or name.")

    normalized_url = f"https://github.com/{owner}/{name}.git"

    existing_conn = get_connection()
    try:
        existing = existing_conn.execute(
            "SELECT id, name, url, path, file_count, commit_count FROM projects WHERE url = ?",
            (normalized_url,),
        ).fetchone()
    finally:
        existing_conn.close()
    if existing and Path(existing["path"]).is_dir():
        return {**dict(existing), "already_indexed": True}

    project_id = str(uuid4())
    destination = REPOSITORIES_DIR / project_id
    now = datetime.now(timezone.utc).isoformat()
    connection = None

    try:
        REPOSITORIES_DIR.mkdir(parents=True, exist_ok=True)
        repo = Repo.clone_from(
            normalized_url, str(destination), multi_options=["--depth=100"]
        )

        head_hash = repo.head.commit.hexsha
        files = []
        language_stats = {}

        for root, dirs, filenames in os.walk(destination):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)

            for filename in sorted(filenames):
                path = Path(root) / filename

                try:
                    if path.is_symlink() or path.stat().st_size > MAX_FILE_BYTES:
                        continue
                    content = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue

                relative = path.relative_to(destination).as_posix()
                extension = path.suffix.lower()
                language = LANGUAGES.get(extension)

                if language:
                    language_stats[language] = language_stats.get(language, 0) + 1

                files.append((
                    str(uuid4()), project_id, relative, path.name, extension,
                    language, path.stat().st_size,
                    path.parent.relative_to(destination).as_posix(),
                    "source" if language else "other",
                    len(content.splitlines()), None, content[:4000], now
                ))

                if len(files) >= MAX_FILES:
                    break

            if len(files) >= MAX_FILES:
                break

        commits = []
        for commit in repo.iter_commits(max_count=100):
            try:
                stats = commit.stats.total
                changed_files = list(commit.stats.files.keys())
                additions = stats.get("insertions", 0)
                deletions = stats.get("deletions", 0)
            except Exception:
                changed_files = []
                additions = 0
                deletions = 0

            commits.append((
                str(uuid4()), project_id, commit.hexsha,
                commit.author.name or "",
                commit.author.email or "",
                datetime.fromtimestamp(
                    commit.committed_date, timezone.utc
                ).isoformat(),
                commit.message.strip(),
                json.dumps([parent.hexsha for parent in commit.parents]),
                json.dumps(changed_files),
                additions,
                deletions,
                now
            ))

        connection = get_connection()
        connection.execute(
            """INSERT INTO projects
            (id, name, url, path, is_local, status, progress, current_step,
             error_message, file_count, commit_count, dependency_count,
             language_stats, last_analyzed_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                project_id, name, normalized_url, str(destination),
                False, "COMPLETED", 100, "Repository indexed", None,
                len(files), len(commits), 0, json.dumps(language_stats),
                now, now, now
            )
        )

        connection.executemany(
            """INSERT INTO files
            (id, project_id, path, filename, extension, language, size_bytes,
             directory, file_type, line_count, ast_data, content_preview, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            files
        )

        connection.executemany(
            """INSERT INTO commits
            (id, project_id, commit_hash, author_name, author_email, timestamp,
             message, parent_hashes, changed_files, additions, deletions, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            commits
        )

        connection.commit()

        return {
            "id": project_id,
            "name": name,
            "url": normalized_url,
            "path": str(destination),
            "head_commit": head_hash,
            "file_count": len(files),
            "commit_count": len(commits),
            "language_stats": language_stats
        }

    except Exception as exc:
        if connection is not None:
            connection.rollback()
        if destination.exists():
            import shutil
            shutil.rmtree(destination, ignore_errors=True)

        if isinstance(exc, (ValueError, RuntimeError)):
            raise
        if isinstance(exc, (GitCommandError, OSError)):
            raise RuntimeError(f"Repository ingestion failed: {exc}") from exc
        raise
    finally:
        if connection is not None:
            connection.close()
