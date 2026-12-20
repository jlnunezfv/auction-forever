# Herramientas del prototipo v2.2

Se ejecutan desde esta carpeta del repositorio (las rutas apuntan a `../prototipo.html`). Necesitan Node y Playwright con Chromium.

- `node render_all.js <carpeta>`: todas las capturas PNG; `python to_webp.py <png> <webp>` las convierte.
- `node layout_check.js --quick`: solapes, desbordes y tamaño mínimo de letra por pantalla.
- `node ../check.js`: comprobaciones de cálculo y de renderizado (19.304 en v2.2, 0 fallos).
- `node shot.js`, `smoke.js`, `probe.js`, `test_zip.js`: capturas sueltas, prueba rápida, sondeo de datos y prueba del ZIP.
