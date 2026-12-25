# Resultados de pruebas · prototipo UX v2.3.1

Fecha: 21-12-2026. Simulación en navegador (Playwright Chromium) con **datos ficticios**. No es una prueba con usuarios.

Los scripts están en `herramientas/` y los resultados en bruto en `resultados/`.

## 1. Resumen

| Prueba | v2.3 (b6a42fc) | v2.3.1 |
|---|---|---|
| Regresión de los 5 problemas, revisión y E2E (`pruebas_v231.js`) | 1/17 | **17/17** |
| Pruebas de interacción de la v2.3 (`pruebas_v23.js`) | 32/32 | **32/32** |
| Métricas de tareas, 7 tareas × 9 ventanas (`metricas_v23.js`) | 63/63 | **63/63** |
| Coherencia de datos (`check.js`) | 19.478 / 0 fallos | **19.478 / 0 fallos** |
| Maquetación, 70 pantallas × 4 tamaños (`layout_check.js`) | 1 corte conocido | **1 corte conocido** (el mismo) |
| Humo, 52 pantallas × 16 escenarios (`smoke.js`) | sin errores | **sin errores** |

## 2. Reproducción antes de corregir, y resultado después

Mismo script, sin cambios, sobre los dos paquetes.

- **v2.3.** La única que «pasa» es P1c, una prueba de guarda: comprueba que no se reduce la tipografía, cosa que la v2.3 ya cumplía.
- **E2E.** Es un recorrido completo sin reinicios artificiales de estado entre acciones: aceptar, cambiar el límite, elegir instalación, ensayar un fallo, encolar, Retry, recargar el navegador, recibo, Ctrl+K, Esc, detalle de compra, cola y LOCKED.

| Id | Comprobación | v2.3 | v2.3.1 |
|---|---|---|---|
| P1a | Today < 1440 px: Sell opportunities justo después de Breakdown (orden visual = DOM = teclado) | falla: primera tarjeta tras Breakdown: a-act | pasa |
| P1b | Today: desplazamiento hasta el primer «Queue» en 9 tamaños (≤ 100 px; 0 en al menos 7) | falla: 1280x720@100 291, 1280x720@125 576, 1280x720@150 692, 1366x768@100 227, 1366x768@125 523,  | pasa |
| P1c | Today: sin reducir tipografía (KPI 2.ª línea y tabla igual que en la cabecera de v2.3) | pasa | pasa |
| P2a | Change limit: borrador 5g sobrevive 3 s de renderizados asíncronos y Confirm registra 5g (reproducción del asesor) | falla: el formulario empieza en 20 con límite 0 | pasa |
| P2b | Change limit: 0, 5, 20, vacío, negativo, decimales; antes/después real; nunca redondea al alza | falla: vacío aceptado: {"disabled":false,"after":"","err":"","cap":"0c"} | pasa |
| P2c | Selector de instalación y otros formularios conservan la elección durante renderizados asíncronos | falla: instalación elegida perdida: -1 | pasa |
| P3a | Sync error: Today no recomienda publicar mientras pide recuperar Data.lua; la cola sigue accesible | falla: sigue recomendando publicar: 2 | pasa |
| P3b | Etapas distintas: guardado, escribiendo, escrito pendiente de /reload, carga desconocida, cargado con recibo | falla: etapas vistas: saved,pending | pasa |
| P3c | Contador real de cambios pendientes (no fijo en 3) | falla: filas de cambios 0 → 0 | pasa |
| P3d | Recarga del navegador durante Writing: no se queda en Writing ni duplica la operación | falla: tras recargar: saved | pasa |
| P3e | Sync error < 1440 px: la tarjeta de recuperación va antes que Sell opportunities, que avisa de que Queue no llega al juego | falla: 1366x768@150: {"dom":true,"vis":true,"note":false} | pasa |
| P4 | Partial buys 1366×768 al 150 %: Enter en Wild Steelbloom muestra el detalle visible; Esc devuelve fila, foco y desplazamiento | falla: detalle fuera del área visible: {"ok":false,"below":138,"top":445} | pasa |
| P5 | Manual: el riesgo principal es accionable (Earthroot precio manual 16 d), no depósitos ya perdidos; estos siguen en Results | falla: riesgo principal: TOP RISK (1 OF 3) Lost deposits in 7 days: 6s 04c From listings that exp | pasa |
| R1 | Revisión: Ctrl+K conserva cursor y selección durante renderizados asíncronos (texto no desordenado) | falla: búsqueda: ril barmith | pasa |
| R2 | Revisión: con el detalle abierto, un renderizado asíncrono mantiene el foco en el detalle | falla: foco en TR | pasa |
| R3 | Revisión: separadores de miles, valores enormes; el riesgo Earthroot abre su entrada de la cola; numeración en orden de lectura | falla: page.fill: Error: Cannot type text into input[type=number] | pasa |
| E2E | Recorrido completo sin reiniciar estados: aceptar, límite, encolar, fallo, Retry, recibo, Ctrl+K, Esc, detalle, recarga | falla: límite inicial | pasa |

## 3. Desplazamiento en Today hasta el primer «Queue» (px lógicos, `medir_scroll.js`)

| Ventana | Recent v2.3 | Recent v2.3.1 | Aging v2.3 | Aging v2.3.1 |
|---|---|---|---|---|
| 1280x720 al 100 % | 291 | 0 | 293 | 0 |
| 1280x720 al 125 % | 576 | 0 | 634 | 11 |
| 1280x720 al 150 % | 692 | 100 | 740 | 102 |
| 1366x768 al 100 % | 227 | 0 | 243 | 0 |
| 1366x768 al 125 % | 523 | 0 | 566 | 0 |
| 1366x768 al 150 % | 660 | 68 | 708 | 70 |
| 1920x1080 al 100 % | 0 | 0 | 0 | 0 |
| 1920x1080 al 125 % | 0 | 0 | 0 | 0 |
| 1920x1080 al 150 % | 291 | 0 | 293 | 0 |

- **Recent.** 7 de 9 tamaños sin desplazamiento; el máximo es 100 px. Coincide con la medición CSS del asesor (694 → 100 y 649 → 71).
- **Aging.** 6 de 9 sin desplazamiento (11 px a 1280×720 al 125 %).

## 4. Riesgos residuales

1. **Aging a 1280×720 al 125 %.** Hay que desplazarse 11 px, por una línea más en la cabecera de riesgos. Si se exige 0, el arreglo es acortar ese texto.
2. **Error de sincronización.** Con ventanas de menos de 1440 px, las acciones («Recover») van antes que las ventas, así que hay que desplazarse para llegar a «Queue» (116 a 361 px, medido por el revisor). Es una decisión de diseño a propósito, porque publicar con Data.lua sin escribir no es seguro, pero **requiere tu visto bueno**.
3. **Corte de texto conocido** (heredado de la v2.3). A 1366×768 al 150 % y con el texto de la app al 125 %, la cabecera «Status» de Investments en Today se corta.
4. **Persistencia simulada.** El estado se guarda por pestaña (sessionStorage). La «escritura de Data.lua» es simulada: en producción, la reanudación tras un cierre debe basarse en el estado real del archivo y del recibo, no en la pestaña.
5. **Ventanas de 1440 px o más.** Mantienen el diseño ancho de la v2.3 (ventas debajo de compras). A 1920×1080 no hay desplazamiento, pero el orden de lectura difiere del de ventanas pequeñas.
6. **Alcance de las pruebas.** La visibilidad se comprueba con elementFromPoint en Chromium. No se ha probado con lectores de pantalla reales, ni en Firefox o Safari.
7. **Separadores de miles.** «1,000» y «1.000» se rechazan por ambiguos. En producción conviene decidir un formato según el idioma.

## 5. Revisión independiente

- La hizo un agente nuevo, sin acceso a mis conclusiones, solo al código y al navegador.
- Resultado: **APRUEBA CON OBSERVACIONES**.
  - 0 P0.
  - P1-1: Ctrl+K desordenaba el texto. Corregido (prueba R1).
  - P1-2: el foco del detalle se perdía. Corregido (prueba R2).
  - P2 1, 2, 3, 4, 5 y 7: corregidos (prueba R3 y textos).
  - P2-6: es el riesgo residual 2.
