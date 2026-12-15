from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import requests

from .config import AuditorConfig
from .scanner import SAFE_TEXT_SUFFIXES, inspect_python_source, is_sensitive_path, iter_repo_files

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
]


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


FUNCTION_TOOLS = [
    {"type": "function", "name": "list_files", "description": "Lista archivos de texto del repositorio, excluyendo secretos y cachés.",
     "strict": True, "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "max_files": {"type": "integer", "minimum": 1, "maximum": 200}}, "required": ["path", "max_files"], "additionalProperties": False}},
    {"type": "function", "name": "read_file", "description": "Lee un archivo permitido por rango de líneas; no lee secretos.",
     "strict": True, "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": ["integer", "null"]}, "end_line": {"type": ["integer", "null"]}, "max_chars": {"type": "integer", "minimum": 100, "maximum": 20000}}, "required": ["path", "start_line", "end_line", "max_chars"], "additionalProperties": False}},
    {"type": "function", "name": "search_code", "description": "Busca texto literal en código y documentación y devuelve ruta, línea y coincidencia.",
     "strict": True, "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "path": {"type": "string"}, "case_sensitive": {"type": "boolean"}, "max_results": {"type": "integer", "minimum": 1, "maximum": 80}}, "required": ["query", "path", "case_sensitive", "max_results"], "additionalProperties": False}},
    {"type": "function", "name": "inspect_python", "description": "Analiza imports, funciones, clases y variables globales de un módulo con AST sin ejecutarlo.",
     "strict": True, "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"], "additionalProperties": False}},
    {"type": "function", "name": "git_history", "description": "Consulta historial local de commits.",
     "strict": True, "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 30}}, "required": ["limit"], "additionalProperties": False}},
    {"type": "function", "name": "git_diff", "description": "Lee diff Git contra una referencia, sin modificar archivos.",
     "strict": True, "parameters": {"type": "object", "properties": {"base": {"type": "string"}}, "required": ["base"], "additionalProperties": False}},
    {"type": "function", "name": "github_actions_runs", "description": "Consulta corridas recientes de GitHub Actions del repositorio configurado.",
     "strict": True, "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 30}}, "required": ["limit"], "additionalProperties": False}},
    {"type": "function", "name": "github_job_logs", "description": "Lee logs de un job validando que pertenezca a la corrida indicada.",
     "strict": True, "parameters": {"type": "object", "properties": {"run_id": {"type": "integer"}, "job_id": {"type": "integer"}, "max_chars": {"type": "integer", "minimum": 100, "maximum": 15000}}, "required": ["run_id", "job_id", "max_chars"], "additionalProperties": False}},
    {"type": "function", "name": "run_tests", "description": "Ejecuta pytest/unittest con credenciales eliminadas. Solo si OPENAI_AUDITOR_ALLOW_TESTS=true.",
     "strict": True, "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}},
]


class RepositoryTools:
    def __init__(self, root: Path, config: AuditorConfig):
        self.root, self.config = root.resolve(), config

    def _path(self, raw: str) -> Path:
        p = Path(raw or ".")
        if p.is_absolute() or ".." in p.parts or is_sensitive_path(p):
            raise ValueError("Ruta no permitida.")
        target = (self.root / p).resolve()
        target.relative_to(self.root)
        return target

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        methods = {
            "list_files": self.list_files, "read_file": self.read_file,
            "search_code": self.search_code, "inspect_python": self.inspect_python,
            "git_history": self.git_history, "git_diff": self.git_diff,
            "github_actions_runs": self.github_actions_runs,
            "github_job_logs": self.github_job_logs, "run_tests": self.run_tests,
        }
        if name not in methods:
            return {"error": "Herramienta desconocida."}
        try:
            result = methods[name](**args)
            encoded = json.dumps(result, ensure_ascii=False, default=str)
            if len(encoded) > self.config.max_tool_result_chars:
                return {"result_truncated": encoded[:self.config.max_tool_result_chars]}
            return result
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {redact(str(exc))[:400]}"}

    def list_files(self, path: str = ".", max_files: int = 100) -> dict[str, Any]:
        base = self._path(path)
        if not base.is_dir():
            raise ValueError("No es un directorio.")
        files = [p.relative_to(self.root).as_posix() for p in iter_repo_files(base, max_files=max(1, min(200, max_files)))]
        return {"count": len(files), "files": files}

    def read_file(self, path: str, start_line: int | None = None, end_line: int | None = None, max_chars: int = 12000) -> dict[str, Any]:
        target = self._path(path)
        if not target.is_file() or (target.suffix.lower() not in SAFE_TEXT_SUFFIXES and target.name not in {"Dockerfile", "Makefile"}):
            raise ValueError("Archivo no permitido.")
        if target.stat().st_size > self.config.max_file_bytes:
            raise ValueError("Archivo supera OPENAI_MAX_FILE_BYTES; usa fragmentos/búsqueda.")
        lines = target.read_text(encoding="utf-8").splitlines()
        start = max(1, start_line or 1)
        end = min(len(lines), end_line or len(lines))
        if end < start:
            raise ValueError("Rango de líneas inválido.")
        content = "\n".join(f"{n}: {line}" for n, line in enumerate(lines[start-1:end], start))
        content = redact(content)
        limit = max(100, min(20000, max_chars))
        return {"path": target.relative_to(self.root).as_posix(), "start_line": start, "end_line": end,
                "total_lines": len(lines), "content": content[:limit], "truncated": len(content) > limit}

    def search_code(self, query: str, path: str = ".", case_sensitive: bool = False, max_results: int = 40) -> dict[str, Any]:
        if not query.strip() or len(query) > 200:
            raise ValueError("Consulta de búsqueda inválida.")
        base = self._path(path)
        candidates = [base] if base.is_file() else iter_repo_files(base)
        needle = query if case_sensitive else query.lower()
        found = []
        for candidate in candidates:
            if candidate.suffix.lower() not in SAFE_TEXT_SUFFIXES or is_sensitive_path(candidate.relative_to(self.root)):
                continue
            try:
                for line_no, line in enumerate(candidate.read_text(encoding="utf-8").splitlines(), 1):
                    hay = line if case_sensitive else line.lower()
                    if needle in hay:
                        found.append({"path": candidate.relative_to(self.root).as_posix(), "line": line_no, "text": redact(line[:300])})
                        if len(found) >= max(1, min(80, max_results)):
                            return {"count": len(found), "results": found}
            except (OSError, UnicodeDecodeError):
                continue
        return {"count": len(found), "results": found}

    def inspect_python(self, path: str) -> dict[str, Any]:
        target = self._path(path)
        if target.suffix != ".py" or target.stat().st_size > self.config.max_file_bytes:
            raise ValueError("Se requiere módulo Python dentro del límite.")
        return inspect_python_source(target)

    def _git(self, *args: str, timeout: int = 15) -> str:
        result = subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, timeout=timeout, check=False)
        if result.returncode:
            raise ValueError("Git no pudo completar la consulta.")
        return redact(result.stdout)

    def git_history(self, limit: int = 8) -> dict[str, Any]:
        count = max(1, min(30, limit))
        return {"commits": self._git("log", f"-{count}", "--date=iso-strict", "--pretty=format:%h %ad %s").splitlines()}

    def git_diff(self, base: str = "HEAD~1") -> dict[str, Any]:
        import re
        if not re.fullmatch(r"[A-Za-z0-9_./^@-]{1,100}", base) or base.startswith("-"):
            raise ValueError("Referencia Git inválida.")
        diff = self._git("diff", "--no-ext-diff", "--unified=3", base, "--")
        return {"base": base, "diff": diff[:self.config.max_tool_result_chars], "truncated": len(diff) > self.config.max_tool_result_chars}

    def _repo(self) -> str:
        import re
        repo = self.config.github_repository
        if not repo:
            remote = self._git("config", "--get", "remote.origin.url").strip()
            match = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", remote)
            repo = match.group(1) if match else ""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise ValueError("Configura AUDITOR_GITHUB_REPOSITORY=owner/repo.")
        return repo

    def _gh_get(self, url: str, timeout: tuple[int, int] = (5, 25)) -> requests.Response:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self.config.github_token:
            headers["Authorization"] = f"Bearer {self.config.github_token}"
        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()
        return response

    def github_actions_runs(self, limit: int = 10) -> dict[str, Any]:
        repo = self._repo()
        data = self._gh_get(f"https://api.github.com/repos/{repo}/actions/runs?per_page={max(1,min(30,limit))}").json()
        keys = ("id", "run_number", "name", "event", "status", "conclusion", "created_at", "updated_at", "head_branch", "head_sha", "html_url")
        return {"repository": repo, "runs": [{k: row.get(k) for k in keys} for row in data.get("workflow_runs", [])]}

    def github_job_logs(self, run_id: int, job_id: int, max_chars: int = 10000) -> dict[str, Any]:
        if run_id <= 0 or job_id <= 0 or not self.config.github_token:
            raise ValueError("IDs positivos y AUDITOR_GITHUB_TOKEN son obligatorios.")
        repo = self._repo()
        jobs = self._gh_get(f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100").json().get("jobs", [])
        job = next((j for j in jobs if int(j.get("id", 0)) == job_id), None)
        if not job:
            raise ValueError("El job no pertenece a esa corrida.")
        response = requests.get(
            f"https://api.github.com/repos/{repo}/actions/jobs/{job_id}/logs",
            headers={"Authorization": f"Bearer {self.config.github_token}"},
            allow_redirects=True, timeout=(5, 40),
        )
        response.raise_for_status()
        log = redact(response.text)
        limit = max(100, min(15000, max_chars))
        return {"run_id": run_id, "job_id": job_id, "job_name": job.get("name"), "conclusion": job.get("conclusion"),
                "log_excerpt": log[-limit:], "truncated": len(log) > limit}

    def run_tests(self) -> dict[str, Any]:
        if not self.config.allow_tests:
            return {"blocked": True, "message": "Requiere OPENAI_AUDITOR_ALLOW_TESTS=true."}
        pytest_available = False
        try:
            import importlib.util
            pytest_available = importlib.util.find_spec("pytest") is not None
        except (ImportError, ValueError):
            pass
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"] if pytest_available else [sys.executable, "-m", "unittest", "discover", "-v"]
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(self.root)}
        for key in ("SYSTEMROOT", "WINDIR", "PATHEXT"):
            if key in os.environ:
                env[key] = os.environ[key]
        with tempfile.TemporaryDirectory(prefix="auditor-tests-") as home:
            env["HOME"] = home
            try:
                result = subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True, timeout=300, check=False)
            except subprocess.TimeoutExpired:
                return {"command": command, "returncode": 124, "timed_out": True}
        return {"command": command, "returncode": result.returncode, "stdout": redact(result.stdout)[-10000:], "stderr": redact(result.stderr)[-5000:]}
