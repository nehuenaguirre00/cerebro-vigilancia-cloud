from collections import Counter
from datetime import datetime, timezone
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


def inspeccionar_ambos_supabase() -> Dict[str, Any]:
    datos: Dict[str, Any] = {
        "scrapers_db": {},
        "maestro_db": {},
    }

    # 1) Supabase #1 (Scrapers)
    try:
        s1 = sb_scrapers()
        tot_prod = s1.table("productos").select("ean", count="exact", head=True).execute().count or 0
        pend_aud = (
            s1.table("productos").select("ean", count="exact", head=True).eq("auditado", False).execute().count or 0
        )
        tot_codigos = s1.table("scrapers_codigo").select("archivo", count="exact", head=True).execute().count or 0

        # Muestra reciente para ver qué tiendas están cargando y su calidad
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
        for r in muestra:
            t = str(r.get("tienda") or "desconocida")
            tiendas_activas[t] += 1
            mn = str(r.get("marca_norm") or "").strip().upper()
            if mn == "SIN MARCA":
                sin_marca_por_tienda[t] += 1

        # Estado de pipeline_estado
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

        datos["scrapers_db"] = {
            "total_productos": tot_prod,
            "pendientes_auditoria": pend_aud,
            "porcentaje_auditado": round(((tot_prod - pend_aud) / tot_prod) * 100, 1) if tot_prod else 100.0,
            "scrapers_respaldados": tot_codigos,
            "top_tiendas_recientes": dict(tiendas_activas.most_common(10)),
            "tiendas_con_mas_sin_marca": dict(sin_marca_por_tienda.most_common(6)),
            "pipeline_estado": estados,
        }
    except Exception as e:
        datos["scrapers_db"]["error"] = str(e)

    # 2) Supabase #2 (Maestro)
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


def guardar_historial_cerebro(estado: Dict[str, Any]) -> None:
    estado["ultima_ejecucion"] = datetime.now(timezone.utc).isoformat()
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
