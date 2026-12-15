from __future__ import annotations
import argparse, json, os, sys
from pathlib import Path
from .engine import AuditorIntegral, AuditorIntegralError

def main(argv=None):
    p=argparse.ArgumentParser(description='Auditor integral Gemini, por etapas y de solo lectura')
    p.add_argument('--root',default='.'); p.add_argument('--question',default='Auditoría exhaustiva: código, seguridad, arquitectura, lógica, persistencia, integraciones, workflows, rendimiento, pruebas y documentación.')
    a=p.parse_args(argv); root=Path(a.root).resolve()
    if not root.is_dir(): p.error(f'No existe: {root}')
    try:
        report=AuditorIntegral(root).audit(a.question); out=Path(os.getenv('GEMINI_AUDIT_DIR','.auditor_integral'))
        if not out.is_absolute(): out=root/out
        folder=out/'reports'; folder.mkdir(parents=True,exist_ok=True); stamp=report['created_at'].replace(':','').replace('-','')
        (folder/f'audit-{stamp}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        lines=[f"# Auditoría integral: {report['status']}",'',report['summary'],'',f"Archivos: {report['files_analyzed']} | Lotes IA: {report['batches_analyzed']}",'','## Cobertura',*['- '+x for x in report['coverage']],'','## No verificado',*['- '+x for x in report['not_verified']],'','## Hallazgos']
        for f in report['findings']: lines += [f"### [{f['severidad']}] {f['titulo']}",f"- {f['clasificacion']} | Confianza {f['confianza']:.0%}",f"- Archivos: {', '.join(f['archivos'])}",f"- Evidencia: {'; '.join(f['evidencia'])}",f"- {f['descripcion']}",f"- Impacto: {f['impacto']}",f"- Recomendación: {f['recomendacion']}",'']
        lines += ['## Limitaciones',*['- '+x for x in report['limitations']]]
        (folder/f'audit-{stamp}.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        print(f"Auditoría {report['audit_id']} | {report['status']} | {report['files_analyzed']} archivos | {len(report['findings'])} hallazgos"); print(f'Informes: {folder}'); return 0
    except AuditorIntegralError as e: print(f'ERROR: {e}',file=sys.stderr); return 1
    except Exception as e: print(f'ERROR inesperado: {type(e).__name__}: {e}',file=sys.stderr); return 1
if __name__=='__main__': raise SystemExit(main())
