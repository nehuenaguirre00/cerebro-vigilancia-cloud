import base64
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import requests

ARCHIVOS_CLAVE_POR_ETIQUETA: Dict[str, List[str]] = {
    "REPO_SCRAPERS": [
        "core/supabase_sync.py",
        "core/procesos.py",
        "supervisor_guardian.py",
        "config.py",
    ],
    "REPO_AUDITOR": [
        "main_auditor.py",
        "core/supabase_dual.py",
        "core/config.py",
        "auditor/saneador_marcas.py",
        "auditor/normalizador_categorias.py",
    ],
}

KEYWORDS_LOG = (
    "[cierre limpio]",
    "[ronda #",
    "[maestro]",
    "[error",
    "[escalando al guardián]",
    "[guardián] tienda saltada",
    "[supabase delta]",
    "[supabase error",
    "[cola rotación]",
    "[espera activa]",
    "[watchdog]",
    "[corte preventivo]",
    "jsondecodeerror",
    "57014",
    "429",
    "resource_exhausted",
    "timeout",
    "error: process completed with exit code",
    "guardados:",
    "supabase delta:",
)


def _headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _extraer_diagnostico_log(texto_log: str, repo_name: str) -> Tuple[str, List[str]]:
    lineas = texto_log.splitlines()
    archivos_traceback: List[str] = []

    patron_file = re.compile(rf'File "[^"]*{re.escape(repo_name)}/([^"]+\.py)"')
    for ln in lineas:
        m = patron_file.search(ln)
        if m:
            rel = m.group(1).strip()
            if rel not in archivos_traceback:
                archivos_traceback.append(rel)

    bloque_tb = ""
    for i, ln in enumerate(lineas):
        if "Traceback (most recent call last):" in ln:
            bloque_tb = "\n".join(lineas[max(0, i - 3) : min(len(lineas), i + 45)])

    claves: List[str] = []
    for ln in lineas:
        limpia = re.sub(r"^\d{4}-\d{2}-\d{2}T[\d:.]+Z\s*", "", ln).strip()
        low = limpia.lower()
        if any(kw in low for kw in KEYWORDS_LOG):
            claves.append(limpia[:240])

    resumen_partes = []
    if bloque_tb:
        resumen_partes.append(f"--- TRACEBACK DETECTADO ---\n{bloque_tb[-3200:]}")
    if claves:
        resumen_partes.append("--- LÍNEAS CLAVE ---\n" + "\n".join(claves[-35:]))
    if not resumen_partes:
        tail = "\n".join(lineas[-40:])
        resumen_partes.append(f"--- ÚLTIMAS LÍNEAS ---\n{tail[-2500:]}")

    return "\n\n".join(resumen_partes), archivos_traceback


def obtener_archivo_repo(owner: str, repo: str, token: str, ruta_archivo: str) -> Optional[Tuple[str, str]]:
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{ruta_archivo}?ref=main"
    try:
        r = requests.get(url, headers=_headers(token), timeout=15)
        if r.status_code != 200:
            return None
        data = r.json()
        raw_b64 = data.get("content", "")
        contenido = base64.b64decode(raw_b64.encode("utf-8")).decode("utf-8", errors="replace")
        return contenido, str(data.get("sha") or "")
    except Exception:
        return None


def inspeccionar_repositorio(etiqueta: str, owner: str, repo: str, token: str) -> Dict[str, Any]:
    if not owner or not repo or not token:
        return {"etiqueta": etiqueta, "error": "Faltan credenciales (OWNER/REPO/TOKEN)."}

    base = f"https://api.github.com/repos/{owner}/{repo}"
    hdr = _headers(token)
    resultado: Dict[str, Any] = {
        "etiqueta": etiqueta,
        "repo": f"{owner}/{repo}",
        "minutos_desde_ultima_corrida": None,
        "corridas_simultaneas_activas": 0,
        "corridas_recientes": [],
        "corridas_colgadas": [],
        "ultimos_commits": [],
        "logs_relevantes": [],
        "codigo_archivos_revisados": {},
    }

    try:
        r_runs = requests.get(f"{base}/actions/runs?per_page=8", headers=hdr, timeout=15)
        if r_runs.status_code != 200:
            resultado["error"] = f"GitHub API HTTP {r_runs.status_code}"
            return resultado
        runs = r_runs.json().get("workflow_runs") or []
    except Exception as e:
        resultado["error"] = f"Error leyendo workflow_runs: {e}"
        return resultado

    ahora = datetime.now(timezone.utc)
    # Para el auditor interesa el cron real, no una ejecución manual o de PR.
    # Primero reutilizamos el listado reciente y consultamos el filtro schedule
    # solo cuando no aparece ningún evento programado entre esas corridas.
    resultado["ultima_corrida_programada"] = None
    resultado["minutos_desde_ultima_corrida_programada"] = None
    corridas_programadas = [run for run in runs if run.get("event") == "schedule"]
    if not corridas_programadas:
        try:
            r_schedule = requests.get(
                f"{base}/actions/runs?event=schedule&per_page=1",
                headers=hdr,
                timeout=15,
            )
            if r_schedule.status_code == 200:
                corridas_programadas = r_schedule.json().get("workflow_runs") or []
            else:
                resultado["error_corridas_programadas"] = (
                    f"GitHub API HTTP {r_schedule.status_code} al consultar eventos schedule"
                )
        except Exception as e_schedule:
            resultado["error_corridas_programadas"] = (
                f"Error leyendo ejecuciones schedule: {e_schedule}"
            )

    if corridas_programadas:
        ultima_programada = corridas_programadas[0]
        resultado["ultima_corrida_programada"] = {
            "run_id": ultima_programada.get("id"),
            "status": ultima_programada.get("status"),
            "conclusion": ultima_programada.get("conclusion"),
            "inicio": ultima_programada.get("created_at"),
            "url": ultima_programada.get("html_url"),
        }
        try:
            inicio_programada = datetime.fromisoformat(
                str(ultima_programada.get("created_at") or "").replace("Z", "+00:00")
            )
            resultado["minutos_desde_ultima_corrida_programada"] = round(
                (ahora - inicio_programada).total_seconds() / 60.0, 1
            )
        except (TypeError, ValueError):
            resultado["error_corridas_programadas"] = (
                "La última ejecución schedule no contiene created_at válido."
            )
    archivos_sospechosos: List[str] = []
    logs_completados_descargados = 0
    activas = 0

    for idx, run in enumerate(runs):
        run_id = run.get("id")
        status = run.get("status")
        conclusion = run.get("conclusion")
        created_at = run.get("created_at") or ""
        updated_at = run.get("updated_at") or ""

        duracion_min = 0.0
        try:
            t0 = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            if idx == 0:
                resultado["minutos_desde_ultima_corrida"] = round((ahora - t0).total_seconds() / 60.0, 1)
            t1 = ahora if status == "in_progress" else datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
            duracion_min = round((t1 - t0).total_seconds() / 60.0, 1)
        except Exception:
            pass

        if status in ("in_progress", "queued"):
            activas += 1

        info_run = {
            "run_id": run_id,
            "workflow": run.get("name"),
            "event": run.get("event"),
            "status": status,
            "conclusion": conclusion,
            "duracion_min": duracion_min,
            "inicio": created_at,
            "url": run.get("html_url"),
        }
        resultado["corridas_recientes"].append(info_run)

        if status == "in_progress" and duracion_min > 25.0:
            resultado["corridas_colgadas"].append(info_run)

        es_fallo = conclusion in ("failure", "timed_out", "cancelled")
        if status == "completed" and (es_fallo or logs_completados_descargados < 2) and len(resultado["logs_relevantes"]) < 4:
            try:
                r_jobs = requests.get(f"{base}/actions/runs/{run_id}/jobs", headers=hdr, timeout=15)
                jobs = (r_jobs.json().get("jobs") or []) if r_jobs.status_code == 200 else []
                for job in jobs[:2]:
                    job_id = job.get("id")
                    r_log = requests.get(
                        f"{base}/actions/jobs/{job_id}/logs",
                        headers=hdr,
                        allow_redirects=True,
                        timeout=20,
                    )
                    if r_log.status_code == 200 and r_log.text:
                        diag, archivos_tb = _extraer_diagnostico_log(r_log.text, repo)
                        resultado["logs_relevantes"].append(
                            {
                                "run_id": run_id,
                                "conclusion": conclusion,
                                "duracion_min": duracion_min,
                                "extracto": diag,
                            }
                        )
                        for a in archivos_tb:
                            if a not in archivos_sospechosos:
                                archivos_sospechosos.append(a)
                        if not es_fallo:
                            logs_completados_descargados += 1
            except Exception as e_log:
                resultado["logs_relevantes"].append({"run_id": run_id, "error_log": str(e_log)})

    resultado["corridas_simultaneas_activas"] = activas

    # Auditar archivos con Traceback + archivos centrales de arquitectura
    rutas_a_auditar = list(dict.fromkeys(archivos_sospechosos + ARCHIVOS_CLAVE_POR_ETIQUETA.get(etiqueta, [])))
    for ruta_py in rutas_a_auditar[:5]:
        obtenido = obtener_archivo_repo(owner, repo, token, ruta_py)
        if obtenido:
            contenido, _sha = obtenido
            resultado["codigo_archivos_revisados"][ruta_py] = contenido[:11000]

    try:
        r_com = requests.get(f"{base}/commits?per_page=5", headers=hdr, timeout=15)
        if r_com.status_code == 200:
            for c in r_com.json():
                msg = (c.get("commit", {}).get("message") or "").splitlines()[0]
                fecha = c.get("commit", {}).get("author", {}).get("date") or ""
                resultado["ultimos_commits"].append(
                    {
                        "sha": str(c.get("sha") or "")[:7],
                        "fecha": fecha,
                        "mensaje": msg[:140],
                    }
                )
    except Exception:
        pass

    return resultado


def crear_pull_request_parche(
    owner: str,
    repo: str,
    token: str,
    archivo_objetivo: str,
    codigo_antes: str,
    codigo_despues: str,
    titulo_pr: str,
    cuerpo_pr: str,
) -> Optional[str]:
    if not (owner and repo and token and archivo_objetivo and codigo_antes.strip() and codigo_despues.strip()):
        return None

    obtenido = obtener_archivo_repo(owner, repo, token, archivo_objetivo)
    if not obtenido:
        return None
    contenido_actual, sha_archivo = obtenido

    if codigo_antes not in contenido_actual:
        return None

    nuevo_contenido = contenido_actual.replace(codigo_antes, codigo_despues, 1)
    if archivo_objetivo.endswith(".py"):
        try:
            compile(nuevo_contenido, archivo_objetivo, "exec")
        except SyntaxError:
            return None

    base = f"https://api.github.com/repos/{owner}/{repo}"
    hdr = _headers(token)

    try:
        r_ref = requests.get(f"{base}/git/ref/heads/main", headers=hdr, timeout=15)
        if r_ref.status_code != 200:
            return None
        sha_main = r_ref.json()["object"]["sha"]

        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        rama = f"cerebro-fix/{ts}"

        r_branch = requests.post(
            f"{base}/git/refs",
            headers=hdr,
            json={"ref": f"refs/heads/{rama}", "sha": sha_main},
            timeout=15,
        )
        if r_branch.status_code not in (200, 201):
            return None

        b64_nuevo = base64.b64encode(nuevo_contenido.encode("utf-8")).decode("utf-8")
        r_put = requests.put(
            f"{base}/contents/{archivo_objetivo}",
            headers=hdr,
            json={
                "message": f"fix(cerebro): {titulo_pr[:72]}",
                "content": b64_nuevo,
                "sha": sha_archivo,
                "branch": rama,
            },
            timeout=15,
        )
        if r_put.status_code not in (200, 201):
            return None

        r_pr = requests.post(
            f"{base}/pulls",
            headers=hdr,
            json={
                "title": f"🧠 [Cerebro] {titulo_pr}",
                "head": rama,
                "base": "main",
                "body": cuerpo_pr,
            },
            timeout=15,
        )
        if r_pr.status_code in (200, 201):
            return str(r_pr.json().get("html_url") or "")
    except Exception:
        return None
    return None
