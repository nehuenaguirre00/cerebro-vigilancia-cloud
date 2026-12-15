from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


class AuditMemory:
    """Memoria local persistente; guarda informes y evidencias, nunca razonamiento privado."""

    def __init__(self, database_path: Path):
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audits (
                    audit_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    repository TEXT NOT NULL,
                    commit_sha TEXT NOT NULL,
                    model TEXT NOT NULL,
                    report_json TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_audits_commit_created "
                "ON audits(commit_sha, created_at)"
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 15000")
        return connection

    def save(self, report: dict[str, Any]) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO audits
                (audit_id, created_at, repository, commit_sha, model, report_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    report["audit_id"],
                    report["created_at"],
                    report["repository"],
                    report["commit_sha"],
                    report["model"],
                    json.dumps(report, ensure_ascii=False),
                ),
            )

    def recent(self, limit: int = 5) -> list[dict[str, Any]]:
        limit = max(1, min(20, int(limit)))
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT report_json FROM audits ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                result.append(json.loads(row["report_json"]))
            except (TypeError, json.JSONDecodeError):
                continue
        return result
