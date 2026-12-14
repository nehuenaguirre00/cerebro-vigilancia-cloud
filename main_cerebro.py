import html
import json
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Dict, List
from analizador.cerebro_gemini import InformeCerebro, PropuestaCambioCritico, analizar_ecosistema_completo
from core.config import (
    COOLDOWN_ALERTA_HORAS,
    CREAR_PR_AUTOMATICO,
    REPO1_NAME,
    REPO1_OWNER,
    REPO1_TOKEN,
    REPO2_NAME,
    REPO2_OWNER,
    REPO2_TOKEN,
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
    t_sb = inspeccionar_ambos_supabase()
    historial = cargar_historial_cerebro()

    print(
        f"[TELEMETRÍA] Repo1 runs: {len(t_repo1.get('corridas_recientes', []))} | "
        f"Repo2 runs: {len(t_repo2.get('corridas_recientes', []))} | "
        f"Pendientes auditar: {t_sb.get('scrapers_db', {}).get('pendientes_auditoria', '?')}",
        flush=True,
    )

    informe, modelo = analizar_ecosistema_completo(t_repo1, t_repo2, t_sb, historial)
    st_gem = estadisticas_gemini()

    print(
        f"[GEMINI ({modelo})] Estado: {informe.estado_general} | "
        f"Alerta: {informe.requiere_alerta_telegram} | Propuestas: {len(informe.propuestas)} | "
        f"Tokens: In {st_gem['tokens_in']} / Out {st_gem['tokens_out']}",
        flush=True,
    )
    print(f"[RESUMEN] {informe.resumen_ejecutivo}", flush=True)

    alertas_prev = historial.setdefault("alertas_enviadas", {})
    propuestas_a_enviar = _filtrar_propuestas_nuevas(informe.propuestas, alertas_prev)

    if informe.requiere_alerta_telegram and propuestas_a_enviar:
        s1 = t_sb.get("scrapers_db", {})
        s2 = t_sb.get("maestro_db", {})
        icono = "🚨" if informe.estado_general == "CRITICO" else "⚠️"

        cabecera = (
            f"{icono} <b>CEREBRO ARQUITECTO — PROPUESTA CRÍTICA</b>\n"
            f"📊 <b>Pulso:</b> {s1.get('total_productos', 0):,} prod. ({s1.get('pendientes_auditoria', 0):,} sin auditar) | "
            f"Maestro: {s2.get('plantillas_categorias', 0):,} cats / {s2.get('diccionario_marcas', 0):,} marcas\n"
            f"🧠 <b>Análisis ({esc(modelo)}):</b> {esc(informe.resumen_ejecutivo)}\n"
        )
        enviar_telegram(cabecera)

        ahora_iso = datetime.now(timezone.utc).isoformat()
        for p in propuestas_a_enviar[:3]:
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

    guardar_historial_cerebro(historial)


if __name__ == "__main__":
    ejecutar_vigilancia_central()
