from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


FindingClass = Literal[
    "CONFIRMED_ERROR",
    "POTENTIAL_RISK",
    "HYPOTHESIS",
    "IMPROVEMENT",
]
FindingSeverity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
HistoricalRelation = Literal[
    "NEW",
    "PERSISTING",
    "REAPPEARED",
    "POSSIBLY_RESOLVED",
    "NOT_APPLICABLE",
]


class AuditFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Identificador estable y único del hallazgo.")
    title: str
    classification: FindingClass
    severity: FindingSeverity
    confidence: float = Field(ge=0.0, le=1.0)
    area: str
    files: list[str]
    description: str
    evidence: list[str]
    root_cause: str
    impact: str
    reproduction: str
    recommendation: str
    validation_tests: list[str]
    historical_relation: HistoricalRelation


class AuditPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_status: Literal["HEALTHY", "DEGRADED", "CRITICAL", "INCONCLUSIVE"]
    summary: str
    findings: list[AuditFinding]
