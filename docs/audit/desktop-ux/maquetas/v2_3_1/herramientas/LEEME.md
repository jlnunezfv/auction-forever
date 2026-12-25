# Herramientas del prototipo v2.3.1

Requieren Node con Playwright (Chromium). Las rutas son relativas a esta carpeta: `../prototipo.html`. Todos los datos son ficticios.

| Script | Qué hace |
|---|---|
| `node pruebas_v231.js <carpeta-del-prototipo> <etiqueta> [salida.json]` | 17 pruebas de regresión de los 5 problemas, de la revisión (R1-R3) y un E2E sin reinicios; la misma batería sobre v2.3 (`../../v2_3`) y v2.3.1 (`..`) |
| `node pruebas_v23.js <carpeta> <etiqueta> [salida.json]` | Las 32 pruebas de interacción de la v2.3 |
| `node metricas_v23.js <carpeta> <etiqueta> <salida.json>` | 7 tareas × 9 ventanas: pasos, desplazamiento, errores |
| `node medir_scroll.js <carpeta> [escenario]` | Desplazamiento en Today hasta el primer «Queue» en los 9 tamaños |
| `node comparar_v231.js <v2_3> <v2_3_1> <dir>` + `python3 componer.py <dir> <salida> A B "ANTES · v2.3 (b6a42fc)" "DESPUÉS · v2.3.1"` | Comparativa antes/después de los 5 problemas |
| `node render_all.js <dir>` + `python3 to_webp.py <dir> ../png` | Las 142 capturas de pantallas y escenarios |
| `node layout_check.js <salida.json> [--quick]` | Solapes, botones alcanzables, cabeceras cortadas, letra mínima |
| `node smoke.js [prototipo.html]` | 52 pantallas × 16 escenarios sin errores JS |
| `node ../check.js` (desde `..`) | Coherencia de cifras y fórmulas (19.478 comprobaciones) |

Una prueba de «recarga del navegador» quita el parámetro de prueba `fresh=1` antes de recargar, como haría un usuario real.
