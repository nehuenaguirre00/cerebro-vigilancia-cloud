# Cerebro Vigilante y Arquitecto Cloud

Cerebro cruza la salud de GitHub Actions y Supabase para detectar fallas de extracción, sincronización, auditoría y normalización. Las reglas determinísticas generan alertas críticas; Gemini aporta diagnóstico y propuestas.

## Repositorios monitorizados

| Etiqueta | Repositorio vigente | Qué observa |
|---|---|---|
| `REPO_SCRAPERS` | [`nehuenaguirre1997-blip/scraper-normalizador-cloud-test`](https://github.com/nehuenaguirre1997-blip/scraper-normalizador-cloud-test) | Supervisor, scrapers, sincronización SQLite→Supabase, cola y extracción real. |
| `REPO_AUDITOR` | [`nehuenaguirre2002/auditor`](https://github.com/nehuenaguirre2002/auditor) | Worker que lee `auditado=false`, normaliza y aplica la RPC `aplicar_auditoria_lote`. |

**El auditor anterior `nehuenaguirre1998/auditor-normalizador-cloud` está obsoleto y ya no es el destino de vigilancia.** El workflow de Cerebro fija explícitamente el propietario y nombre actuales para que Secrets antiguos no los sobrescriban.

## Señal de vida del auditor

El auditor vigente ejecuta un cron cada 15 minutos. Cerebro consulta específicamente el evento GitHub Actions `schedule` para medir `minutos_desde_ultima_corrida_programada`. Una ejecución manual, un PR o un CI verde no se considera prueba de que el cron funcione.

El umbral de alerta es `MAX_MINUTOS_SIN_CORRIDA=45`. Cerebro registra en los logs el repositorio observado, la antigüedad de la última ejecución programada y el enlace al run.

## Secrets requeridos en este repositorio

- `REPO1_TOKEN`: token de GitHub con acceso de lectura a Actions, contenidos y logs del repositorio scraper. Para crear PRs automáticos sobre ese repositorio también requiere permisos de escritura en Contents y Pull requests.
- `REPO2_TOKEN`: token de GitHub con lectura de Actions, contenidos y logs de `nehuenaguirre2002/auditor`. Para que Cerebro pueda crear PRs automáticos allí, debe tener además permisos de escritura en Contents y Pull requests y el usuario del token debe tener acceso de escritura a ese repositorio.
- `SUPABASE_SCRAPERS_URL` / `SUPABASE_SCRAPERS_KEY`: acceso al estado del Cerebro y lectura de métricas del catálogo.
- `SUPABASE_MAESTRO_URL` / `SUPABASE_MAESTRO_KEY`: acceso al catálogo maestro de categorías y marcas.
- `GEMINI_API_KEY` (y opcionalmente `GEMINI_API_KEY_2`): análisis cruzado.
- `TELEGRAM_TOKEN` / `TELEGRAM_CHAT_ID`: alertas.

Los Secrets `REPO2_OWNER` y `REPO2_NAME` ya no se consumen desde el workflow. El destino queda fijado como `nehuenaguirre2002/auditor`. El token `REPO2_TOKEN` sigue siendo secreto y no debe imprimirse en logs ni guardarse en el repositorio.

## Ejecución

- Workflow principal: `.github/workflows/cerebro_cloud.yml`.
- Frecuencia de vigilancia: cada 25 minutos.
- Ejecución manual: GitHub Actions → Cerebro Vigilante y Arquitecto Cloud → Run workflow.
- Cerebro consulta métricas y genera alertas/propuestas. Los cambios sugeridos sobre repositorios se publican como pull requests, no como commits directos a `main`.

## Regla de interpretación de métricas

El éxito del scraper se mide con EAN únicos nuevos confirmados en `public.productos`, no con URLs visitadas, filas re-raspadas o timestamps de actividad. El backlog `auditado=false` es distinto del crecimiento neto. Una corrida que lee cero pendientes puede ser saludable solo si se verifica la sincronización previa del scraper y el cron real del auditor.

## Desarrollo y pruebas

Las pruebas se ejecutan con:

```bash
python -m compileall -q .
python -m unittest discover -s tests -v
```
