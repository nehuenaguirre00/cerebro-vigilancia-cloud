import json
from typing import Any, Dict, List, Tuple
from pydantic import BaseModel, Field
from core.gemini_client import consultar_gemini


class PropuestaCambioCritico(BaseModel):
    id_unico: str = Field(
        description="Slug corto y estable del problema para evitar duplicados"
    )
    severidad: str = Field(description="'CRITICO' o 'IMPORTANTE'")
    sistema_afectado: str = Field(description="'REPO_SCRAPERS', 'REPO_AUDITOR', 'SUPABASE' o 'ARQUITECTURA'")
    titulo: str = Field(description="Título directo del hallazgo en máximo 80 caracteres")
    diagnostico_cruzado: str = Field(
        description="Explicación concreta cruzando logs, commits, métricas de Supabase y código fuente"
    )
    impacto_continuidad: str = Field(description="Qué pasa si no se aplica este cambio")
    archivo_objetivo: str = Field(
        default="",
        description="Ruta relativa exacta del archivo en el repo si aplica parche de código",
    )
    codigo_antes: str = Field(
        default="",
        description="Bloque literal exacto presente en `codigo_archivos_revisados`",
    )
    codigo_despues: str = Field(
        default="",
        description="Bloque corregido en Python 3.11 válido listo para reemplazar `codigo_antes`",
    )


class InformeCerebro(BaseModel):
    estado_general: str = Field(description="'SALUDABLE', 'DEGRADADO' o 'CRITICO'")
    requiere_alerta_telegram: bool = Field(
        description="True si hay fallos, estancamiento de datos nuevos, disparadores detenidos, cuellos de botella o bugs lógicos en el código revisado."
    )
    resumen_ejecutivo: str = Field(description="Resumen de 2 líneas del pulso conjunto Scraper + Auditor + Supabase")
    propuestas: List[PropuestaCambioCritico] = Field(default_factory=list)


def analizar_ecosistema_completo(
    telemetria_repo1: Dict[str, Any],
    telemetria_repo2: Dict[str, Any],
    telemetria_supabase: Dict[str, Any],
    historial_alertas: Dict[str, Any],
) -> Tuple[InformeCerebro, str]:
    contexto = {
        "repo_1_scrapers": telemetria_repo1,
        "repo_2_auditor": telemetria_repo2,
        "supabase_cruzado": telemetria_supabase,
        "alertas_recientes_ya_enviadas": list((historial_alertas.get("alertas_enviadas") or {}).keys()),
    }

    prompt = (
        "Eres el Arquitecto Principal y SRE autónomo de un pipeline de datos distribuido en la nube.\n"
        "Tienes visibilidad completa de:\n"
        "1. REPO #1 (`scraper-normalizador-cloud-test`): genera y ejecuta scrapers y sube productos a Supabase #1.\n"
        "2. REPO #2 (`nehuenaguirre2002/auditor`): auditor vigente; procesa productos pendientes (`auditado=false`) desde Supabase y normaliza marcas/categorías con Gemini.\\n"
        "3. SUPABASE #1 Y #2: crecimiento neto, velocidad por hora, backlog sin auditar (`auditado=false` y `auditado=null`) y cola de ejecución.\n\n"
        "AUDITORÍA OBLIGATORIA (NO PASES NADA POR ALTO):\n"
        "- Disparadores detenidos: para el scraper usa `minutos_desde_ultima_corrida`; para el auditor usa exclusivamente `minutos_desde_ultima_corrida_programada`, nunca PRs ni ejecuciones manuales. Si supera 45 min, alerta que el cron del auditor se detuvo.\\n"
        "- Estancamiento silencioso: si `ciclos_consecutivos_sin_crecimiento` >= 3 o si `productos_tocados_ultima_1h` es alto pero `delta_neto_productos` es 0 (los scrapers re-escriben lo mismo sin sumar EANs nuevos), repórtalo como `CRITICO`.\n"
        "- Registros invisibles: si `ocultos_auditado_null` > 0, alerta de inmediato porque el auditor los ignora.\n"
        "- Auditor bloqueado: si `pendientes_auditoria` > 100 y `productos_auditados_ultima_1h` == 0, o si hay `corridas_simultaneas_activas` > 1 en el auditor, repórtalo.\n"
        "- Auditoría de código fuente: revisa `codigo_archivos_revisados` buscando race conditions, upserts que no resetean `auditado=False`, timeouts o bloqueos de concurrencia. Si encuentras un fallo real, entrega `archivo_objetivo`, `codigo_antes` (literal exacto) y `codigo_despues`.\n"
        "- Solo pon `requiere_alerta_telegram = false` si ambos repos corrieron hace menos de 45 min, entran productos nuevos reales y el auditor los procesa sin errores.\n\n"
        f"TELEMETÍA COMPLETA:\n{json.dumps(contexto, ensure_ascii=False, separators=(',', ':'))}"
    )

    raw_json, modelo_usado = consultar_gemini(prompt, schema_cls=InformeCerebro)
    informe = InformeCerebro.model_validate_json(raw_json)
    return informe, modelo_usado
