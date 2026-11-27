import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / "data" / "vtrace.db"


def get_connection():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"VTrace database not found: {DATABASE_PATH}"
        )

    connection = sqlite3.connect(str(DATABASE_PATH))
    connection.row_factory = sqlite3.Row
    return connection


def get_projects():
    connection = get_connection()

    try:
        rows = connection.execute(
            """
            SELECT
                id,
                name,
                url,
                path,
                is_local,
                status,
                progress,
                current_step,
                file_count,
                commit_count,
                dependency_count,
                last_analyzed_at,
                created_at,
                updated_at
            FROM projects
            ORDER BY created_at DESC
            """
        ).fetchall()

        return [dict(row) for row in rows]
    finally:
        connection.close()


def get_project_by_id(project_id):
    connection = get_connection()
    try:
        row = connection.execute(
            "SELECT * FROM projects WHERE id = ?",
            (project_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def get_project_records(project_id, table, limit=200):
    allowed_tables = {
        "files",
        "symbols",
        "commits",
        "dependencies",
        "relationships",
    }

    if table not in allowed_tables:
        raise ValueError("Unsupported table")

    limit = max(1, min(int(limit), 500))
    connection = get_connection()

    try:
        rows = connection.execute(
            f"SELECT * FROM {table} WHERE project_id = ? LIMIT ?",
            (project_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def changed_paths(raw):
    """changed_files is stored as JSON: a list of {"path": ...} dicts (older rows: plain strings)."""
    import json
    try:
        items = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except ValueError:
        return []
    return [i.get("path", "") if isinstance(i, dict) else str(i) for i in items]
