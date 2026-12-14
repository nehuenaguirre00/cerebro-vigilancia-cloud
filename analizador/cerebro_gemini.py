import json
from typing import Any, Dict, List, Tuple
from pydantic import BaseModel, Field
from core.gemini_client import consultar_gemini


class PropuestaCambioCritico(BaseModel):
    id_unico: str = Field(
        description="Slug corto y estable del problema para evitar duplicados (ej: 'repo1_jsondecode_memoria_evolutiva', 'cola_auditoria_atrasada')"
    )
    severidad: str = Field(description="'CRITICO' (rompe ejecución/continuidad) o 'IMPORTANTE' (cuello de botella o pérdida fuerte de calidad)")
    sistema_afectado: str = Field(description="'REPO_SCRAPERS', 'REPO_AUDITOR', 'SUPABASE' o 'ARQUITECTURA'")
    titulo: str = Field(description="Título directo del hallazgo en máximo 80 caracteres")
    diagnostico_cruzado: str = Field(
        description="Explicación concreta cruzando logs, commits, métricas de Supabase y código fuente"
    )
    impacto_continuidad: str = Field(description="Qué pasa si no se aplica este cambio")
    archivo_objetivo: str = Field(
        default="",
        description="Ruta relativa exacta del archivo en el repo si aplica parche de código (ej: 'core/memoria_evolutiva.py')",
    )
    codigo_antes: str = Field(
        default="",
        description="Bloque literal exacto presente en `codigo_archivos_con_error` (solo si el archivo fue proporcionado)",
    )
    codigo_despues: str = Field(
        default="",
        description="Bloque corregido en Python 3.11 válido listo para reemplazar `codigo_antes`",
    )


class InformeCerebro(BaseModel):
    estado_general: str = Field(description="'SALUDABLE', 'DEGRADADO' o 'CRITICO'")
    requiere_alerta_telegram: bool = Field(
        description="True SOLO si hay fallos reales, riesgo de detener la continuidad, cuellos de botella graves o mejoras críticas. False si todo opera normal."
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
        "Tienes visibilidad total sobre:\n"
        "1. REPO #1 (`scraper-normalizador-cloud-test`): genera scrapers con Gemini y sube productos crudos a Supabase #1.\n"
        "2. REPO #2 (`auditor-normalizador-cloud`): limpia marcas y categorías usando plantillas de Supabase #2 + Gemini y actualiza `pipeline_estado`.\n"
        "3. SUPABASE #1 Y #2: métricas en tiempo real de productos, backlog sin auditar (`auditado=false`), tiendas activas, diccionario maestro y estado compartido.\n\n"
        "TU MISIÓN:\n"
        "- Cruzar logs, tracebacks, últimos commits y métricas de base de datos de ambos repositorios.\n"
        "- Detectar cualquier error que amenace la continuidad 24/7 (ej. crashes en cierre limpio, race conditions, corridas colgadas >25 min, fallos de esquema Supabase, saturación de API, o acumulación creciente de `pendientes_auditoria`).\n"
        "- REGLA DE ORO ANTI-RUIDO: NO inventes alertas ni reportes mejoras estéticas menores. Si ambos sistemas están corriendo sin errores críticos ni cuellos de botella graves, pon `requiere_alerta_telegram = false` y `propuestas = []`.\n"
        "- Si detectas un fallo en un archivo cuyo código fuente aparece en `codigo_archivos_con_error`, incluí `archivo_objetivo`, `codigo_antes` (literal exacto) y `codigo_despues` (solución robusta en Python 3.11).\n\n"
        f"TELEMETRÍA COMPLETA:\n{json.dumps(contexto, ensure_ascii=False, separators=(',', ':'))}"
    )

    raw_json, modelo_usado = consultar_gemini(prompt, schema_cls=InformeCerebro)
    informe = InformeCerebro.model_validate_json(raw_json)
    return informe, modelo_usado
