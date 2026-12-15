from __future__ import annotations

import json
import re
from typing import Any

from .models import AuditPayload


class InvalidAuditReport(ValueError):
    pass


def parse_audit_payload(raw_text: str) -> AuditPayload:
    text = (raw_text or "").strip()
    text = re.sub(r"^\s*\x60\x60\x60(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\x60\x60\x60\s*$", "", text)
    try:
        return AuditPayload.model_validate_json(text)
    except Exception as exc:
        raise InvalidAuditReport("La respuesta final no cumple el esquema de auditoría.") from exc


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Informe de auditoría OpenAI",
        "",
        f"- **ID:** {report['audit_id']}",
        f"- **Fecha:** {report['created_at']}",
        f"- **Repositorio:** {report['repository']}",
        f"- **Commit:** {report['commit_sha']}",
        f"- **Modelo:** {report['model']} ({report['reasoning_effort']})",
        f"- **Estado:** {report['overall_status']}",
        "",
        "## Resumen",
        "",
        report["summary"],
        "",
        "## Hallazgos",
        "",
    ]
    findings = report.get("findings", [])
    if not findings:
        lines.append("No se registraron hallazgos. Esto no equivale a certificar ausencia total de defectos.")
    for finding in findings:
        lines.extend([
            f"### {finding['title']}",
            "",
            f"- **ID:** {finding['id']}",
            f"- **Clasificación:** {finding['classification']}",
            f"- **Gravedad:** {finding['severity']}",
            f"- **Confianza:** {finding['confidence']:.0%}",
            f"- **Área:** {finding['area']}",
            f"- **Relación histórica:** {finding['historical_relation']}",
            f"- **Archivos:** {', '.join(finding['files']) or 'No determinados'}",
            "",
            finding["description"],
            "",
            "**Evidencia**",
            "",
        ])
        lines.extend([f"- {item}" for item in finding["evidence"]] or ["- No se aportó evidencia concreta."])
        lines.extend([
            "",
            f"**Causa raíz:** {finding['root_cause']}",
            "",
            f"**Impacto:** {finding['impact']}",
            "",
            f"**Reproducción:** {finding['reproduction']}",
            "",
            f"**Recomendación:** {finding['recommendation']}",
            "",
            "**Pruebas de validación**",
            "",
        ])
        lines.extend([f"- {item}" for item in finding["validation_tests"]] or ["- Pendientes de definir."])
        lines.append("")
    usage = report.get("usage", {})
    lines.extend([
        "## Consumo",
        "",
        f"- Solicitudes: {usage.get('requests', 0)}",
        f"- Tokens de entrada: {usage.get('input_tokens', 0)}",
        f"- Tokens de salida: {usage.get('output_tokens', 0)}",
        f"- Tokens de razonamiento informados: {usage.get('reasoning_tokens', 0)}",
        f"- Tokens de entrada cacheados: {usage.get('cached_input_tokens', 0)}",
        f"- Herramientas ejecutadas: {len(report.get('tool_calls', []))}",
        "",
        "> Los tokens se informan desde la API. El costo monetario depende del modelo, nivel de servicio, descuentos y tarifas vigentes de la cuenta.",
        "",
    ])
    return "\n".join(lines)


def encode_json(report: dict[str, Any]) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2) + "\n"
