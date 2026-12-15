from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from .config import AuditorConfig
from .engine import AuditorError, OpenAIAuditor
from .reportes import encode_json, render_markdown

DEFAULT_QUESTION = (
    "Audita arquitectura, seguridad, concurrencia, persistencia, integraciones, workflows y manejo de errores. "
    "Investiga interacciones entre módulos y aporta evidencia concreta. Ejecuta tests solo si están habilitados. "
    "No modifiques archivos ni datos."
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auditor independiente OpenAI de solo lectura.")
    parser.add_argument("--root", default=".")
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        parser.error(f"No existe el directorio: {root}")
    config = AuditorConfig.from_env(root)
    if not config.api_key:
        print("ERROR: falta OPENAI_API_KEY; configúrala como secreto.", file=sys.stderr)
        return 2
    try:
        report = OpenAIAuditor(root, config).audit(args.question)
    except AuditorError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR inesperado: {type(exc).__name__}", file=sys.stderr)
        return 1

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = config.audit_dir / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    json_path, md_path = folder / f"audit-{stamp}.json", folder / f"audit-{stamp}.md"
    json_path.write_text(encode_json(report), encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    print(f"Auditoría: {report['audit_id']} | Estado: {report['overall_status']} | Hallazgos: {len(report['findings'])}")
    print(f"Modelo: {report['model']} ({report['reasoning_effort']})")
    print(f"Tokens: entrada={report['usage']['input_tokens']} salida={report['usage']['output_tokens']}")
    print(f"JSON: {json_path}\nMarkdown: {md_path}\nMemoria: {config.audit_dir / 'history.sqlite3'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
