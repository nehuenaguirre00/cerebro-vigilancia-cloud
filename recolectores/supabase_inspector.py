from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from supabase import Client, create_client
from core.config import (
    SUPABASE_MAESTRO_KEY,
    SUPABASE_MAESTRO_URL,
    SUPABASE_SCRAPERS_KEY,
    SUPABASE_SCRAPERS_URL,
)

_SB1: Optional[Client] = None
_SB2: Optional[Client] = None


def sb_scrapers() -> Client:
    global _SB1
    if _SB1 is None:
        _SB1 = create_client(SUPABASE_SCRAPERS_URL, SUPABASE_SCRAPERS_KEY)
    return _SB1


def sb_maestro() -> Client:
    global _SB2
    if _SB2 is None:
        _SB2 = create_client(SUPABASE_MAESTRO_URL, SUPABASE_MAESTRO_KEY)
    return _SB2


def cargar_historial_cerebro() -> Dict[str, Any]:
    try:
        resp = (
            sb_scrapers()
            .table("pipeline_estado")
            .select("payload")
            .eq("clave", "cerebro_vigilancia_estado")
            .limit(1)
            .execute()
        )
        if resp.data and isinstance(resp.data[0].get("payload"), dict):
            return resp.data[0]["payload"]
    except Exception:
        pass
    return {"alertas_enviadas": {}, "ultima_ejecucion": None}


def inspeccionar_ambos_supabase() -> Dict[str, Any]:
    datos: Dict[str, Any] = {
        "scrapers_db": {},
        "maestro_db": {},
    }

    try:
        s1 = sb_scrapers()
        ahora = datetime.now(timezone.utc)
        hace_1h = (ahora - timedelta(hours=1)).isoformat()
        hace_6h = (ahora - timedelta(hours=6)).isoformat()

        # count="estimated" evita timeouts 57014 bajo escritura concurrente
        tot_prod = s1.table("productos").select("ean", count="estimated", head=True).execute().count or 0
        pend_aud = (
            s1.table("productos").select("ean", count="exact", head=True).eq("auditado", False).execute().count or 0
        )
        null_aud = (
            s1.table("productos").select("ean", count="exact", head=True).is_("auditado", "null").execute().count or 0
        )
        movidos_1h = (
            s1.table("productos").select("ean", count="exact", head=True).gte("scraped_at", hace_1h).execute().count or 0
        )
        movidos_6h = (
            s1.table("productos").select("ean", count="exact", head=True).gte("scraped_at", hace_6h).execute().count or 0
        )
        tot_codigos = s1.table("scrapers_codigo").select("archivo", count="exact", head=True).execute().count or 0

        auditados_1h = -1
        try:
            auditados_1h = (
                s1.table("productos")
                .select("ean", count="exact", head=True)
                .eq("auditado", True)
                .gte("auditado_at", hace_1h)
                .execute()
                .count
                or 0
            )
        except Exception:
            pass

        muestra = (
            s1.table("productos")
            .select("tienda,marca,marca_norm,cat1,norm_cat1,auditado,scraped_at")
            .order("scraped_at", desc=True)
            .limit(400)
            .execute()
            .data
            or []
        )

        tiendas_activas = Counter()
        sin_marca_por_tienda = Counter()
        ultimo_scraped_iso = muestra[0].get("scraped_at") if muestra else None

        for r in muestra:
            t = str(r.get("tienda") or "desconocida")
            tiendas_activas[t] += 1
            mn = str(r.get("marca_norm") or "").strip().upper()
            if mn == "SIN MARCA":
                sin_marca_por_tienda[t] += 1

        estados = {}
        r_est = s1.table("pipeline_estado").select("clave,updated_at,payload").execute().data or []
        for row in r_est:
            cl = str(row.get("clave") or "")
            pl = row.get("payload") if isinstance(row.get("payload"), dict) else {}
            resumen_pl = {}
            if cl == "progreso_scrapers":
                resumen_pl = {
                    "completados": len(pl.get("completados") or []),
                    "saltados": len(pl.get("saltados") or []),
                    "descartados_triaje": len(pl.get("descartados_triaje") or []),
                    "cola_ejecucion": pl.get("cola_ejecucion") or [],
                }
            elif cl == "memoria_patrones":
                resumen_pl = {
                    "reglas_evolutivas": len(pl.get("reglas_evolutivas_globales") or []),
                    "anti_patrones_grupos": list((pl.get("anti_patrones") or {}).keys()),
                }
            estados[cl] = {
                "updated_at": row.get("updated_at"),
                "resumen": resumen_pl,
            }

        prev_hist = cargar_historial_cerebro()
        prev_tot = int(prev_hist.get("ultimo_total_productos") or 0)
        delta_neto = (tot_prod - prev_tot) if prev_tot > 0 else 0

        ciclos_estancado = int(prev_hist.get("ciclos_sin_crecimiento") or 0)
        if prev_tot > 0:
            ciclos_estancado = (ciclos_estancado + 1) if delta_neto <= 5 else 0

        cola_actual = (estados.get("progreso_scrapers", {}).get("resumen", {}) or {}).get("cola_ejecucion") or []

        datos["scrapers_db"] = {
            "total_productos": tot_prod,
            "total_productos_corrida_anterior": prev_tot,
            "delta_neto_productos": delta_neto,
            "ciclos_consecutivos_sin_crecimiento": ciclos_estancado,
            "productos_tocados_ultima_1h": movidos_1h,
            "productos_tocados_ultimas_6h": movidos_6h,
            "productos_auditados_ultima_1h": auditados_1h,
            "ultimo_scraped_at": ultimo_scraped_iso,
            "pendientes_auditoria": pend_aud,
            "ocultos_auditado_null": null_aud,
            "scrapers_respaldados": tot_codigos,
            "cola_ejecucion_actual": cola_actual,
            "top_tiendas_recientes": dict(tiendas_activas.most_common(10)),
            "tiendas_con_mas_sin_marca": dict(sin_marca_por_tienda.most_common(6)),
            "pipeline_estado": estados,
        }
    except Exception as e:
        datos["scrapers_db"]["error"] = str(e)

    try:
        s2 = sb_maestro()
        tot_cats = s2.table("mapeo_categorias").select("raw_cat1", count="exact", head=True).execute().count or 0
        tot_marcas = s2.table("mapeo_marcas").select("raw_marca", count="exact", head=True).execute().count or 0
        datos["maestro_db"] = {
            "plantillas_categorias": tot_cats,
            "diccionario_marcas": tot_marcas,
        }
    except Exception as e:
        datos["maestro_db"]["error"] = str(e)

    return datos


def guardar_historial_cerebro(estado: Dict[str, Any], telemetria_sb: Optional[Dict[str, Any]] = None) -> None:
    estado["ultima_ejecucion"] = datetime.now(timezone.utc).isoformat()
    s1 = (telemetria_sb or {}).get("scrapers_db", {})
    if isinstance(s1, dict) and not s1.get("error"):
        if s1.get("total_productos"):
            estado["ultimo_total_productos"] = int(s1["total_productos"])
        estado["ciclos_sin_crecimiento"] = int(s1.get("ciclos_consecutivos_sin_crecimiento") or 0)
        estado["ultima_cola_ejecucion"] = s1.get("cola_ejecucion_actual") or []

    try:
        sb_scrapers().table("pipeline_estado").upsert(
            {
                "clave": "cerebro_vigilancia_estado",
                "payload": estado,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            on_conflict="clave",
            returning="minimal",
        ).execute()
    except Exception as e:
        print(f"[CEREBRO ESTADO AVISO] {e}", flush=True)
