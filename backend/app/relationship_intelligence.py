import ast
import json
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone

from backend.app.database import get_connection


def extract_relationships(content, file_path):
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return []

    results = []
    module = str(Path(file_path).with_suffix("")).replace("/", ".")

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.scope = []

        def visit_Import(self, node):
            for alias in node.names:
                results.append({
                    "source_type": "file",
                    "source_id": file_path,
                    "target_type": "module",
                    "target_id": alias.name,
                    "relation_type": "imports",
                    "metadata": {"line": node.lineno},
                })

        def visit_ImportFrom(self, node):
            imported = "." * (node.level or 0) + (node.module or "")
            for alias in node.names:
                results.append({
                    "source_type": "file",
                    "source_id": file_path,
                    "target_type": "module",
                    "target_id": imported,
                    "relation_type": "imports",
                    "metadata": {
                        "name": alias.name,
                        "line": node.lineno,
                    },
                })

        def visit_ClassDef(self, node):
            class_name = ".".join(self.scope + [node.name])
            for base in node.bases:
                if isinstance(base, ast.Name):
                    target = base.id
                elif isinstance(base, ast.Attribute):
                    target = ast.unparse(base)
                else:
                    continue
                results.append({
                    "source_type": "class",
                    "source_id": f"{module}:{class_name}",
                    "target_type": "class",
                    "target_id": target,
                    "relation_type": "inherits",
                    "metadata": {"line": node.lineno},
                })
            self.scope.append(node.name)
            for child in node.body:
                self.visit(child)
            self.scope.pop()

        def visit_FunctionDef(self, node):
            self._visit_function(node)

        def visit_AsyncFunctionDef(self, node):
            self._visit_function(node)

        def _visit_function(self, node):
            name = ".".join(self.scope + [node.name])
            self.scope.append(node.name)
            for child in node.body:
                self.visit(child)
            self.scope.pop()

        def visit_Call(self, node):
            if isinstance(node.func, ast.Name):
                target = node.func.id
            elif isinstance(node.func, ast.Attribute):
                target = ast.unparse(node.func)
            else:
                target = None

            if target and self.scope:
                results.append({
                    "source_type": "symbol",
                    "source_id": f"{module}:{'.'.join(self.scope)}",
                    "target_type": "symbol",
                    "target_id": target,
                    "relation_type": "calls",
                    "metadata": {"line": node.lineno},
                })

            self.generic_visit(node)

    Visitor().visit(tree)
    return results


def index_relationships(project_id):
    connection = get_connection()
    created_at = datetime.now(timezone.utc).isoformat()
    count = 0

    try:
        project = connection.execute(
            "SELECT path FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if not project:
            raise ValueError(f"Project not found: {project_id}")

        files = connection.execute(
            "SELECT path FROM files WHERE project_id = ? AND extension = '.py'",
            (project_id,),
        ).fetchall()

        # Rebuild this project's relationships to avoid duplicates.
        connection.execute(
            "DELETE FROM relationships WHERE project_id = ?",
            (project_id,),
        )

        for row in files:
            relative_path = row["path"]
            absolute_path = Path(project["path"]) / relative_path
            try:
                content = absolute_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue

            for relation in extract_relationships(content, relative_path):
                connection.execute(
                    """INSERT INTO relationships
                    (id, project_id, source_type, source_id, target_type,
                     target_id, relation_type, metadata_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        str(uuid4()), project_id,
                        relation["source_type"], relation["source_id"],
                        relation["target_type"], relation["target_id"],
                        relation["relation_type"],
                        json.dumps(relation["metadata"]), created_at,
                    ),
                )
                count += 1

        connection.commit()
        return {"project_id": project_id, "relationships_indexed": count}
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
