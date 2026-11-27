import ast
import json
import re
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone

from backend.app.database import get_connection

DEPENDENCY_FILES = {
    "requirements.txt": "pypi",
    "pyproject.toml": "pypi",
    "Pipfile": "pypi",
    "package.json": "npm",
}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def extract_python_symbols(content):
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return []

    results = []

    def visit(nodes, parent=None):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if parent else (
                    "async_function" if isinstance(node, ast.AsyncFunctionDef)
                    else "function"
                )
                args = [arg.arg for arg in node.args.args]
                signature = f"{node.name}({', '.join(args)})"
                results.append({
                    "name": f"{parent}.{node.name}" if parent else node.name,
                    "kind": kind,
                    "line_start": node.lineno,
                    "line_end": getattr(node, "end_lineno", node.lineno),
                    "docstring": ast.get_docstring(node),
                    "signature": signature[:512],
                })
                if parent is None:
                    visit(node.body, node.name)

            elif isinstance(node, ast.ClassDef):
                results.append({
                    "name": node.name,
                    "kind": "class",
                    "line_start": node.lineno,
                    "line_end": getattr(node, "end_lineno", node.lineno),
                    "docstring": ast.get_docstring(node),
                    "signature": f"class {node.name}",
                })
                visit(node.body, node.name)

    visit(tree.body)
    return results


def parse_dependencies(path, content):
    name = path.name.lower()
    results = []

    if name == "requirements.txt":
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith(("#", "-")):
                continue
            match = re.match(
                r"^([A-Za-z0-9_.-]+)\s*(?:==|~=|>=|<=|!=|>|<)\s*([^\s;]+)",
                line,
            )
            if match:
                results.append((match.group(1), match.group(2), "pypi", False))
            else:
                match = re.match(r"^([A-Za-z0-9_.-]+)", line)
                if match:
                    results.append((match.group(1), None, "pypi", False))

    elif name == "package.json":
        try:
            data = json.loads(content)
            for section in ("dependencies", "devDependencies", "optionalDependencies"):
                for package, version in data.get(section, {}).items():
                    results.append((
                        package, str(version), "npm",
                        section == "devDependencies",
                    ))
        except (ValueError, AttributeError):
            pass

    elif name == "pipfile":
        section = None
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped.lower()
            elif "=" in stripped and section in ("[packages]", "[dev-packages]"):
                package, version = stripped.split("=", 1)
                results.append((
                    package.strip().strip('"'),
                    version.strip().strip('"'),
                    "pypi",
                    section == "[dev-packages]",
                ))

    elif name == "pyproject.toml":
        # Parse common PEP 621 dependency declarations without extra packages.
        in_project = False
        in_optional = False
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("["):
                in_project = stripped == "[project]"
                in_optional = stripped.startswith("[project.optional-dependencies]")
            if in_project and stripped.startswith("dependencies") and "=" in stripped:
                values = stripped.split("=", 1)[1]
                for package, version in re.findall(
                    r"""["']([A-Za-z0-9_.-]+)(?:\s*(?:==|~=|>=|<=|!=|>|<)\s*([^"' ;]+))?["']""",
                    values,
                ):
                    results.append((package, version or None, "pypi", False))
            elif in_optional and "=" in stripped:
                values = stripped.split("=", 1)[1]
                for package, version in re.findall(
                    r"""["']([A-Za-z0-9_.-]+)(?:\s*(?:==|~=|>=|<=|!=|>|<)\s*([^"' ;]+))?["']""",
                    values,
                ):
                    results.append((package, version or None, "pypi", True))

    return results


def index_project(project_id):
    connection = get_connection()
    created_at = timestamp()
    symbol_count = 0
    dependency_count = 0

    try:
        project = connection.execute(
            "SELECT path FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if not project:
            raise ValueError(f"Project not found: {project_id}")

        # Replace prior results so re-indexing never creates duplicates.
        connection.execute("DELETE FROM symbols WHERE project_id = ?", (project_id,))
        connection.execute("DELETE FROM dependencies WHERE project_id = ?", (project_id,))

        files = connection.execute(
            "SELECT id, path, language FROM files WHERE project_id = ?",
            (project_id,),
        ).fetchall()

        for file_record in files:
            relative_path = file_record["path"]
            absolute_path = Path(project["path"]) / relative_path

            try:
                content = absolute_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue

            if absolute_path.suffix.lower() == ".py":
                symbols = extract_python_symbols(content)
                for symbol in symbols:
                    connection.execute(
                        """INSERT INTO symbols
                        (id, project_id, file_id, name, kind, line_start,
                         line_end, docstring, signature, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            str(uuid4()), project_id, file_record["id"],
                            symbol["name"], symbol["kind"],
                            symbol["line_start"], symbol["line_end"],
                            symbol["docstring"], symbol["signature"], created_at,
                        ),
                    )
                    symbol_count += 1

            if absolute_path.name.lower() in DEPENDENCY_FILES:
                for package, version, ecosystem, is_dev in parse_dependencies(
                    absolute_path, content
                ):
                    connection.execute(
                        """INSERT INTO dependencies
                        (id, project_id, name, version, source_file,
                         ecosystem, is_dev, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            str(uuid4()), project_id, package, version,
                            relative_path, ecosystem, is_dev, created_at,
                        ),
                    )
                    dependency_count += 1

        connection.execute(
            """UPDATE projects
               SET dependency_count = ?, updated_at = ?
               WHERE id = ?""",
            (dependency_count, created_at, project_id),
        )
        connection.commit()
        return {
            "project_id": project_id,
            "symbols_indexed": symbol_count,
            "dependencies_indexed": dependency_count,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
