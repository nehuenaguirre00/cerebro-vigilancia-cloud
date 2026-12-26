import html
import json
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from analizador.cerebro_gemini import InformeCerebro, PropuestaCambioCritico, analizar_ecosistema_completo
from core.config import (
    COOLDOWN_ALERTA_HORAS,
    CREAR_PR_AUTOMATICO,
    MAX_CICLOS_SIN_PRODUCTOS_NUEVOS,
    MAX_MINUTOS_SIN_CORRIDA,
    REPO1_NAME,
    REPO1_OWNER,
    REPO1_TOKEN,
    REPO2_NAME,
    REPO2_OWNER,
    REPO2_TOKEN,
    REPO3_NAME,
    REPO3_OWNER,
    REPO3_TOKEN,
    TELEGRAM_CHAT_ID,
    TELEGRAM_TOKEN,
)
from core.gemini_client import estadisticas_gemini
from recolectores.github_inspector import crear_pull_request_parche, inspeccionar_repositorio
from recolectores.supabase_inspector import (
    cargar_historial_cerebro,
    guardar_historial_cerebro,
    inspeccionar_ambos_supabase,
)


def esc(txt: object) -> str:
    return html.escape(str(txt or ""))


def enviar_telegram(mensaje_html: str) -> bool:
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("[TELEGRAM] Faltan credenciales.", flush=True)
        return False
    texto = mensaje_html.strip()
    if len(texto) > 4000:
        texto = texto[:3975] + "\n...<i>(truncado)</i>"
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    body = json.dumps(
        {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": texto,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return bool(json.loads(resp.read().decode("utf-8", errors="ignore") or "{}").get("ok"))
    except Exception as e:
        print(f"[TELEGRAM ERROR] {e}", flush=True)
        return False


def _detectar_alertas_duras(
    t_repo1: Dict[str, Any],
    t_repo2: Dict[str, Any],
    t_sb: Dict[str, Any],
) -> List[PropuestaCambioCritico]:
    """Reglas determinísticas que nunca dependen del criterio de Gemini."""
    duras: List[PropuestaCambioCritico] = []
    s1 = t_sb.get("scrapers_db", {})
    s2 = t_sb.get("maestro_db", {})

    for etiqueta, rep in (("REPO_SCRAPERS", t_repo1), ("REPO_AUDITOR", t_repo2)):
        if rep.get("error"):
            duras.append(
                PropuestaCambioCritico(
                    id_unico=f"hard_api_{etiqueta.lower()}",
                    severidad="CRITICO",
                    sistema_afectado=etiqueta,
                    titulo=f"Sin visibilidad sobre {etiqueta}",
                    diagnostico_cruzado=f"Error consultando GitHub Actions: {rep['error']}",
                    impacto_continuidad="El cerebro no puede auditar las ejecuciones de este repositorio.",
                )
            )
            continue
        mins = rep.get("minutos_desde_ultima_corrida")
        if etiqueta == "REPO_AUDITOR":
            # No contar PRs ni workflow_dispatch como señal de vida del cron.
            mins = rep.get("minutos_desde_ultima_corrida_programada")
            if mins is None:
                detalle = rep.get("error_corridas_programadas") or (
                    "GitHub no devolvió ninguna ejecución del evento schedule."
                )
                duras.append(
                    PropuestaCambioCritico(
                        id_unico="hard_auditor_schedule_sin_evidencia",
                        severidad="CRITICO",
                        sistema_afectado=etiqueta,
                        titulo="No se encontró una ejecución programada del auditor",
                        diagnostico_cruzado=detalle,
                        impacto_continuidad="Cerebro no puede confirmar que el cron del auditor esté funcionando.",
                    )
                )
                continue
            titulo_disparador = "Cron programado del auditor"
        else:
            titulo_disparador = f"Disparador detenido en {etiqueta}"

        if isinstance(mins, (int, float)) and mins > MAX_MINUTOS_SIN_CORRIDA:
            if etiqueta == "REPO_AUDITOR":
                ultima = rep.get("ultima_corrida_programada") or {}
            else:
                corridas = rep.get("corridas_recientes") or []
                ultima = corridas[0] if corridas else {}
            url_run = ultima.get("url") or ""
            duras.append(
                PropuestaCambioCritico(
                    id_unico=f"hard_trigger_muerto_{etiqueta.lower()}",
                    severidad="CRITICO",
                    sistema_afectado=etiqueta,
                    titulo=f"{titulo_disparador} ({mins} min sin correr)",
                    diagnostico_cruzado=(
                        f"La última ejecución relevante inició hace {mins} minutos "
                        f"(tope: {MAX_MINUTOS_SIN_CORRIDA} min). {url_run}"
                    ),
                    impacto_continuidad="El pipeline dejó de ejecutarse automáticamente; revisar el cron/workflow.",
                )
            )

    if s1.get("error") or s2.get("error"):
        duras.append(
            PropuestaCambioCritico(
                id_unico="hard_supabase_error",
                severidad="CRITICO",
                sistema_afectado="SUPABASE",
                titulo="Fallo de consulta o timeout en Supabase",
                diagnostico_cruzado=f"Scrapers DB: {s1.get('error', 'OK')} | Maestro DB: {s2.get('error', 'OK')}",
                impacto_continuidad="Riesgo de pérdida de sincronización o bloqueo de auditoría.",
            )
        )
    else:
        ciclos_sin = int(s1.get("ciclos_consecutivos_sin_crecimiento") or 0)
        if ciclos_sin >= MAX_CICLOS_SIN_PRODUCTOS_NUEVOS:
            duras.append(
                PropuestaCambioCritico(
                    id_unico="hard_estancamiento_productos",
                    severidad="CRITICO",
                    sistema_afectado="REPO_SCRAPERS",
                    titulo=f"Base estancada: {ciclos_sin} ciclos sin productos nuevos reales",
                    diagnostico_cruzado=(
                        f"Total actual: {s1.get('total_productos', 0):,} | "
                        f"Tocados 1h: {s1.get('productos_tocados_ultima_1h', 0):,} | "
                        f"Cola actual: {s1.get('cola_ejecucion_actual', [])[:6]}"
                    ),
                    impacto_continuidad="Los scrapers están re-procesando datos viejos o la cola está bloqueada.",
                )
            )

        nulls = int(s1.get("ocultos_auditado_null") or 0)
        if nulls > 0:
            duras.append(
                PropuestaCambioCritico(
                    id_unico="hard_auditado_null",
                    severidad="CRITICO",
                    sistema_afectado="SUPABASE",
                    titulo=f"{nulls:,} productos atrapados con auditado = NULL",
                    diagnostico_cruzado="Hay filas sin DEFAULT FALSE en `auditado`; el auditor las ignora al consultar `auditado=false`.",
                    impacto_continuidad="Los productos nuevos nunca pasan a normalización.",
                )
            )

        pend = int(s1.get("pendientes_auditoria") or 0)
        aud_1h = int(s1.get("productos_auditados_ultima_1h") or -1)
        if pend > 100 and aud_1h == 0:
            duras.append(
                PropuestaCambioCritico(
                    id_unico="hard_auditor_frenado",
                    severidad="CRITICO",
                    sistema_afectado="REPO_AUDITOR",
                    titulo=f"Auditor frenado con {pend:,} pendientes (0 auditados en 1h)",
                    diagnostico_cruzado=f"Existen {pend:,} filas con `auditado=false` pero ninguna se procesó en la última hora.",
                    impacto_continuidad="Se acumula backlog sin normalizar.",
                )
            )

    return duras


def _filtrar_propuestas_nuevas(
    propuestas: List[PropuestaCambioCritico],
    alertas_enviadas: Dict[str, str],
) -> List[PropuestaCambioCritico]:
    ahora = datetime.now(timezone.utc)
    nuevas: List[PropuestaCambioCritico] = []
    for p in propuestas:
        ts_str = alertas_enviadas.get(p.id_unico)
        if ts_str:
            try:
                ts_prev = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                if (ahora - ts_prev) < timedelta(hours=COOLDOWN_ALERTA_HORAS):
                    continue
            except Exception:
                pass
        nuevas.append(p)
    return nuevas


def ejecutar_vigilancia_central() -> None:
    print("==================================================================", flush=True)
    print("CEREBRO VIGILANTE Y ARQUITECTO CLOUD INICIADO", flush=True)
    print("==================================================================", flush=True)

    t_repo1 = inspeccionar_repositorio("REPO_SCRAPERS", REPO1_OWNER, REPO1_NAME, REPO1_TOKEN)
    t_repo2 = inspeccionar_repositorio("REPO_AUDITOR", REPO2_OWNER, REPO2_NAME, REPO2_TOKEN)
    if REPO3_OWNER and REPO3_NAME and REPO3_TOKEN:
        t_repo2["repo_3_extractor_urls"] = inspeccionar_repositorio(
            "REPO_EXTRACTOR_URLS", REPO3_OWNER, REPO3_NAME, REPO3_TOKEN
        )

    t_sb = inspeccionar_ambos_supabase()
    historial = cargar_historial_cerebro()

    print(
        f"[GITHUB TARGETS] Scrapers={REPO1_OWNER}/{REPO1_NAME} | "
        f"Auditor vigente={REPO2_OWNER}/{REPO2_NAME}",
        flush=True,
    )
    edad_schedule = t_repo2.get("minutos_desde_ultima_corrida_programada")
    edad_schedule_txt = (
        f"{edad_schedule} min" if isinstance(edad_schedule, (int, float)) else "SIN DATO"
    )
    print(
        "[AUDITOR SCHEDULE] "
        f"última corrida programada hace {edad_schedule_txt} | "
        f"run={((t_repo2.get('ultima_corrida_programada') or {}).get('url') or 'sin URL')}",
        flush=True,
    )

    s1 = t_sb.get("scrapers_db", {})
    print(
        f"[TELEMETRÍA] Total: {s1.get('total_productos', '?')} (delta: {s1.get('delta_neto_productos', 0):+d}) | "
        f"Tocados 1h: {s1.get('productos_tocados_ultima_1h', '?')} | "
        f"Pendientes: {s1.get('pendientes_auditoria', '?')} | NULL: {s1.get('ocultos_auditado_null', '?')}",
        flush=True,
    )

    alertas_duras = _detectar_alertas_duras(t_repo1, t_repo2, t_sb)
    informe, modelo = analizar_ecosistema_completo(t_repo1, t_repo2, t_sb, historial)
    st_gem = estadisticas_gemini()

    print(
        f"[GEMINI ({modelo})] Estado: {informe.estado_general} | "
        f"Duras: {len(alertas_duras)} | Propuestas IA: {len(informe.propuestas)} | "
        f"Tokens: In {st_gem['tokens_in']} / Out {st_gem['tokens_out']}",
        flush=True,
    )
    print(f"[RESUMEN] {informe.resumen_ejecutivo}", flush=True)

    # Combinar alertas duras prioritarias con las propuestas detectadas por Gemini
    ids_vistos = set()
    todas_propuestas: List[PropuestaCambioCritico] = []
    for p in alertas_duras + (informe.propuestas if informe.requiere_alerta_telegram else []):
        if p.id_unico not in ids_vistos:
            ids_vistos.add(p.id_unico)
            todas_propuestas.append(p)

    alertas_prev = historial.setdefault("alertas_enviadas", {})
    propuestas_a_enviar = _filtrar_propuestas_nuevas(todas_propuestas, alertas_prev)

    if propuestas_a_enviar:
        s2 = t_sb.get("maestro_db", {})
        es_critico = bool(alertas_duras) or informe.estado_general == "CRITICO"
        icono = "🚨" if es_critico else "⚠️"

        cabecera = (
            f"{icono} <b>CEREBRO ARQUITECTO — ALERTA DE ECOSISTEMA</b>\n"
            f"📊 <b>Pulso:</b> {s1.get('total_productos', 0):,} prod. ({s1.get('delta_neto_productos', 0):+d} neto) | "
            f"1h: {s1.get('productos_tocados_ultima_1h', 0):,} tocados | "
            f"Pend: {s1.get('pendientes_auditoria', 0):,}\n"
            f"📚 <b>Maestro:</b> {s2.get('plantillas_categorias', 0):,} cats / {s2.get('diccionario_marcas', 0):,} marcas\n"
            f"🧠 <b>Análisis ({esc(modelo)}):</b> {esc(informe.resumen_ejecutivo)}\n"
        )
        enviar_telegram(cabecera)

        ahora_iso = datetime.now(timezone.utc).isoformat()
        for p in propuestas_a_enviar[:4]:
            pr_link = ""
            if CREAR_PR_AUTOMATICO and p.archivo_objetivo and p.codigo_antes and p.codigo_despues:
                cuerpo_pr = (
                    f"### Diagnóstico cruzado\n{p.diagnostico_cruzado}\n\n"
                    f"### Impacto en continuidad\n{p.impacto_continuidad}\n"
                )
                if p.sistema_afectado == "REPO_SCRAPERS":
                    pr_link = crear_pull_request_parche(
                        REPO1_OWNER,
                        REPO1_NAME,
                        REPO1_TOKEN,
                        p.archivo_objetivo,
                        p.codigo_antes,
                        p.codigo_despues,
                        p.titulo,
                        cuerpo_pr,
                    ) or ""
                elif p.sistema_afectado == "REPO_AUDITOR":
                    pr_link = crear_pull_request_parche(
                        REPO2_OWNER,
                        REPO2_NAME,
                        REPO2_TOKEN,
                        p.archivo_objetivo,
                        p.codigo_antes,
                        p.codigo_despues,
                        p.titulo,
                        cuerpo_pr,
                    ) or ""

            msg_prop = (
                f"🔹 <b>[{esc(p.severidad)}] {esc(p.titulo)}</b>\n"
                f"🎯 <b>Sistema:</b> <code>{esc(p.sistema_afectado)}</code>\n"
                f"🔎 <b>Diagnóstico:</b> {esc(p.diagnostico_cruzado)}\n"
                f"⚡ <b>Impacto:</b> {esc(p.impacto_continuidad)}"
            )
            if p.archivo_objetivo:
                msg_prop += f"\n📄 <b>Archivo:</b> <code>{esc(p.archivo_objetivo)}</code>"
            if pr_link:
                msg_prop += f"\n🔀 <b>PR creado:</b> <a href=\"{esc(pr_link)}\">Revisar Pull Request</a>"

            enviar_telegram(msg_prop)
            alertas_prev[p.id_unico] = ahora_iso

    guardar_historial_cerebro(historial, telemetria_sb=t_sb)


if __name__ == "__main__":
    ejecutar_vigilancia_central()
