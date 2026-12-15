# Cerebro Vigilancia Cloud

Sistema de vigilancia de repositorios, telemetría y alertas. Gemini continúa siendo el motor del análisis cruzado operativo existente.

## Auditor OpenAI independiente

Se incorpora `auditor_openai` como capacidad opcional de auditoría profunda mediante el SDK oficial de OpenAI y Responses API. No reemplaza Gemini, no modifica los repositorios inspeccionados ni escribe en bases de datos. Los tests están deshabilitados por defecto.

### Configuración local

1. Instala dependencias: `python -m pip install -r requirements.txt`.
2. Configura `OPENAI_API_KEY` en tu entorno (no la publiques ni la agregues al repositorio).
3. Opcionalmente define `OPENAI_MODEL` y `OPENAI_REASONING_EFFORT`.
4. Ejecuta: `python -m auditor_openai --root .`.

Variables principales: ver `.env.example`. El modelo por defecto configurado es `gpt-6.3-astra` con razonamiento `high`; el acceso depende de la cuenta de API. La facturación de API es independiente de ChatGPT.

### Herramientas de investigación

El modelo puede listar y leer archivos permitidos, buscar referencias, inspeccionar AST, consultar Git, leer GitHub Actions y logs (con token de lectura) y ejecutar tests si se habilitan explícitamente. No dispone de herramientas para escribir código, crear ramas, modificar PRs o alterar bases de datos.

Los resultados se limitan en tamaño. Se excluyen archivos de credenciales, claves privadas, `.env`, entornos virtuales, cachés y binarios. Los logs pasan por filtros de redacción; aun así, revisa la política de datos antes de enviar información a un proveedor externo.

### Informes y memoria

Cada auditoría guarda JSON y Markdown en `.auditor_openai/reports/` y memoria histórica SQLite en `.auditor_openai/history.sqlite3`. Se registran commit, branch, modelo, esfuerzo, evidencias, hallazgos y uso de tokens; no se almacena razonamiento privado.

Clasificaciones: `CONFIRMED_ERROR`, `POTENTIAL_RISK`, `HYPOTHESIS`, `IMPROVEMENT`. La memoria conserva reportes anteriores para comparar reapariciones y persistencia.

### GitHub Actions

El workflow existente de Gemini no se modifica ni depende de OpenAI. Para una auditoría manual se puede ejecutar el comando anterior en un runner o entorno local. Si se habilita en un workflow separado, configura `OPENAI_API_KEY` como secreto y concede al token GitHub solo `Actions: read` y `Contents: read` cuando sea necesario.

### Seguridad

- Solo lectura sobre el repositorio inspeccionado.
- Tests desactivados por defecto; al habilitarlos se ejecutan sin claves de API heredadas.
- Nunca proporciona acceso a escritura de GitHub ni a mutaciones de Supabase.
- No enviar datos sensibles ni logs con datos personales a la API.
- Revisa los hallazgos antes de implementar cualquier recomendación.

### Limitaciones de esta primera versión

La memoria es local al runner/host, no compartida entre ejecuciones efímeras salvo que se persista el directorio de auditoría. Los logs de Actions requieren token de lectura. No se ha validado una llamada con clave real ni la disponibilidad del modelo configurado en la cuenta.
