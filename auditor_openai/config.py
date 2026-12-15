from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

VALID_REASONING_EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})


def _as_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def _as_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


@dataclass(frozen=True)
class AuditorConfig:
    api_key: str
    model: str
    reasoning_effort: str
    timeout_seconds: int
    max_retries: int
    max_tool_calls: int
    max_output_tokens: int
    max_file_bytes: int
    max_tool_result_chars: int
    audit_dir: Path
    allow_tests: bool
    github_token: str
    github_repository: str

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> "AuditorConfig":
        root = (base_dir or Path.cwd()).resolve()
        effort = os.getenv("OPENAI_REASONING_EFFORT", "high").strip().lower()
        if effort not in VALID_REASONING_EFFORTS:
            allowed = ", ".join(sorted(VALID_REASONING_EFFORTS))
            raise ValueError(
                f"OPENAI_REASONING_EFFORT inválido: {effort!r}. Valores admitidos: {allowed}"
            )

        audit_dir = Path(os.getenv("OPENAI_AUDIT_DIR", ".auditor_openai")).expanduser()
        if not audit_dir.is_absolute():
            audit_dir = root / audit_dir

        return cls(
            api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            model=os.getenv("OPENAI_MODEL", "gpt-6.3-astra").strip(),
            reasoning_effort=effort,
            timeout_seconds=_as_int("OPENAI_TIMEOUT_SECONDS", 180, 10, 900),
            max_retries=_as_int("OPENAI_MAX_RETRIES", 2, 0, 6),
            max_tool_calls=_as_int("OPENAI_MAX_TOOL_CALLS", 24, 1, 100),
            max_output_tokens=_as_int("OPENAI_MAX_OUTPUT_TOKENS", 12000, 1000, 50000),
            max_file_bytes=_as_int("OPENAI_MAX_FILE_BYTES", 40000, 1000, 200000),
            max_tool_result_chars=_as_int("OPENAI_MAX_TOOL_RESULT_CHARS", 20000, 1000, 60000),
            audit_dir=audit_dir.resolve(),
            allow_tests=_as_bool("OPENAI_AUDITOR_ALLOW_TESTS", False),
            github_token=(
                os.getenv("AUDITOR_GITHUB_TOKEN", "").strip()
                or os.getenv("GITHUB_TOKEN", "").strip()
            ),
            github_repository=(
                os.getenv("AUDITOR_GITHUB_REPOSITORY", "").strip()
                or os.getenv("GITHUB_REPOSITORY", "").strip()
            ),
        )
