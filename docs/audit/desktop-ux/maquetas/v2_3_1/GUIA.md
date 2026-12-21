# Guía · Auction Forever · prototipo UX v2.3.1

**Novedades v2.3.1**: ver `CAMBIOS_V2_3_1.md` (base v2.3: `CAMBIOS_V2_3.md`). Guion de aceptación: `GUION_ACEPTACION_V2_3_1.md`. Resultados: `RESULTADOS_PRUEBAS_V2_3_1.md`. Guion de 10 minutos: `GUION_PRUEBA_10MIN.md`. Pruebas automáticas: `RESULTADOS_PRUEBAS_V2_3.md`. Las capturas de main e010d83 son **históricas** (antes de la fase 1), no la base verificada 2.0.619 (beec461). Los botones con la marca **SIM** no tienen efecto real.

**Todos los datos son ficticios.** Es un prototipo de diseño (HTML/JS), no la app ni código de producción. No se ha probado en Windows con PySide6: resolución, escala y tamaño de texto son una **simulación en navegador**.

## Abrir

1. Descomprimir `prototipo_v2_1.zip`.
2. Doble clic en **`ABRIR_PROTOTIPO.html`** (o `prototipo.html`). Funciona sin conexión; no usa red, CDN ni fuentes externas.

## Controles (columna izquierda)

| Control | Qué hace |
|---|---|
| Pantallas | 51 pantallas según la arquitectura objetivo, más «States & dialogs» y «Current app» (capturas reales) |
| Scenario | 16 escenarios sobre el mismo conjunto de datos; todas las pantallas se recalculan |
| Resolution · Windows scale | 1280×720, 1366×768, 1920×1080, 2560×1440, 3840×2160 a 100/125/150 %. Ventana = resolución ÷ escala − 48 px |
| Text size · Density | Preferencia de la app (P-02): 90–150 %, Comfortable / Compact |
| Fit / 1:1, tema, Compare with current, Developer tools | Como en la v2 |

Enlace directo: `prototipo.html#s=positions&sc=old&r=1366x768&z=150&d=1`. Parámetros nuevos: `ts` (texto), `dn=compact`, `d=1` (detalle abierto), `side=1` (barra lateral desplegada), `cols=1` (todas las columnas). `?bare=1` oculta la columna izquierda.

## Recorrido (10 min)

1. **Today** a 1920×1080: situación (Capital at cost, Estimated exit value, Cash flow), acciones, riesgos.
2. **Sell › Positions › Earthroot**: cantidades por ubicación, equilibrio confirmado (40c), pendiente, riesgo del próximo depósito, resultados con el vocabulario §5, valor de salida estimado 24 h y cobertura del objetivo.
3. **Buy › Flips**: P(all) principal, P(some) secundaria, «Not enough data». Pestañas **Vendor** y **Between AH** con ejemplos.
4. **Market › Earthroot**: WAIT; «Queue anyway at live price…» (excepción manual) es secundaria, pide confirmación y queda registrada como intervención del usuario.
5. **Help › Formulas**: caso histórico real de Earthroot (informe 45): 41,05c → **42c**.
6. Cambiar a **1366×768 a 150 %**: barra lateral plegada (botón ☰), lista o detalle («Back to list», Esc), botón «All columns».
7. Escenarios **Aging data** (aviso), **Old data** (sin consejo; última cifra marcada «historical»), **Invalidated resale targets** («Checking…»).

## Comprobaciones

- `node check.js` (Node 18+): más de 19.000 comprobaciones del modelo y de las 51 pantallas × 16 escenarios. Código 1 si algo falla.
- `png/`: capturas WebP (todas las pantallas a 1920 y la serie `small_*` de ventanas pequeñas).
- Cambios y pendientes: `CAMBIOS_V2_1.md`.
