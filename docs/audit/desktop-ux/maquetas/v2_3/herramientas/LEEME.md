# Herramientas del prototipo v2.3

Requieren Node con Playwright (Chromium). Las rutas son relativas a esta carpeta: `../prototipo.html`.

| Script | Qué hace |
|---|---|
| `node pruebas_v23.js <carpeta-del-prototipo> <etiqueta> [salida.json]` | 32 pruebas de interacción; la misma batería sobre v2.2 (`../../v2_2`) y v2.3 (`..`) |
| `node metricas_v23.js <carpeta> <etiqueta> <salida.json>` | 7 tareas × 9 ventanas: pasos, desplazamiento, errores |
| `python3 informe.py <dir-resultados> <salida.md>` | Genera RESULTADOS_PRUEBAS_V2_3.md desde los JSON |
| `node comparar.js <v2_2> <v2_3> <dir>` + `python3 componer.py <dir> <salida>` | Comparativa antes/después |
| `node render_all.js <dir>` + `python3 to_webp.py <dir> ../png` | Las 142 capturas de pantallas y escenarios |
| `node layout_check.js <salida.json> [--quick]` | Solapes, botones alcanzables, cabeceras cortadas, letra mínima |
| `node smoke.js ../prototipo.html` | Todas las pantallas × escenarios sin errores |
| `node ../check.js` | Coherencia de las cifras ficticias |
