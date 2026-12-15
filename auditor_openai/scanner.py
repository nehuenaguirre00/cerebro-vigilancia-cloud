from __future__ import annotations

import ast
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__",
    "node_modules", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "dist", "build", ".tox", ".auditor_openai",
}
SECRET_NAMES = {
    ".env", ".env.local", ".env.production", ".env.development",
    "id_rsa", "id_ed25519", "credentials.json",
}
SAFE_TEXT_SUFFIXES = {
    ".py", ".md", ".rst", ".txt", ".toml", ".yaml", ".yml", ".json",
    ".ini", ".cfg", ".conf", ".gs", ".sh", ".sql", ".properties",
    ".lock", ".gitignore", ".example",
}


def is_sensitive_path(path: Path) -> bool:
    name = path.name.lower()
    if name in SECRET_NAMES or name.endswith((".pem", ".key", ".p12", ".pfx")):
        return True
    if name.startswith(".env") and name not in {".env.example", ".env.template"}:
        return True
    if any(part.lower() in {"secrets", "credentials", "private"} for part in path.parts):
        return True
    return False


def iter_repo_files(root: Path, max_files: int = 1500):
    root = root.resolve()
    count = 0
    for path in sorted(root.rglob("*")):
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        if any(part in IGNORED_DIRS for part in rel.parts):
            continue
        if path.is_symlink() or not path.is_file() or is_sensitive_path(rel):
            continue
        if path.suffix.lower() not in SAFE_TEXT_SUFFIXES and path.name not in {".gitignore", "Dockerfile", "Makefile"}:
            continue
        yield path
        count += 1
        if count >= max_files:
            break


def _git(root: Path, args: list[str], timeout: int = 8) -> str:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def git_context(root: Path) -> dict[str, Any]:
    remote = _git(root, ["config", "--get", "remote.origin.url"])
    repository = ""
    if remote:
        import re
        match = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", remote)
        if match:
            repository = match.group(1)
    return {
        "commit": _git(root, ["rev-parse", "HEAD"]) or "unknown",
        "branch": _git(root, ["branch", "--show-current"]) or "unknown",
        "working_tree": _git(root, ["status", "--short"]) or "clean_or_unavailable",
        "recent_commits": _git(root, ["log", "-5", "--date=short", "--pretty=format:%h %ad %s"]) or "",
        "github_repository": repository,
    }


def repository_overview(root: Path) -> dict[str, Any]:
    root = root.resolve()
    extensions: Counter[str] = Counter()
    python_files: list[str] = []
    top_level = sorted(
        child.name + ("/" if child.is_dir() else "")
        for child in root.iterdir()
        if child.name not in IGNORED_DIRS and not is_sensitive_path(Path(child.name))
    ) if root.exists() else []

    total = 0
    total_bytes = 0
    for path in iter_repo_files(root):
        total += 1
        try:
            total_bytes += path.stat().st_size
        except OSError:
            pass
        suffix = path.suffix.lower() or "[sin extensión]"
        extensions[suffix] += 1
        if suffix == ".py":
            python_files.append(path.relative_to(root).as_posix())

    return {
        "root": str(root),
        "top_level": top_level[:100],
        "indexed_text_files": total,
        "indexed_size_bytes": total_bytes,
        "extensions": dict(extensions.most_common()),
        "python_files": python_files[:300],
        "git": git_context(root),
        "limits": {
            "max_indexed_files": 1500,
            "secret_files_excluded": True,
            "file_contents_loaded_on_demand": True,
        },
    }


def inspect_python_source(path: Path) -> dict[str, Any]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    imports: list[dict[str, Any]] = []
    definitions: list[dict[str, Any]] = []
    global_names: list[dict[str, Any]] = []

    for node in tree.body:
        if isinstance(node, ast.Import):
            imports.extend(
                {"module": alias.name, "line": node.lineno, "kind": "import"}
                for alias in node.names
            )
        elif isinstance(node, ast.ImportFrom):
            imports.append({
                "module": node.module or "",
                "line": node.lineno,
                "kind": "from",
                "level": node.level,
                "names": [alias.name for alias in node.names],
            })
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            definitions.append({
                "name": node.name,
                "kind": type(node).__name__,
                "line": node.lineno,
                "end_line": getattr(node, "end_lineno", None),
            })
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    global_names.append({"name": target.id, "line": node.lineno})

    return {
        "path": path.as_posix(),
        "line_count": len(source.splitlines()),
        "imports": imports,
        "top_level_definitions": definitions,
        "top_level_names": global_names,
    }
