# Resultados de pruebas automáticas · prototipo v2.3 frente a v2.2

**Pruebas automáticas, no con usuarios.** Un navegador (Chromium, Playwright) hace los clics y las teclas sobre datos ficticios. Es una simulación del tamaño de ventana en navegador, no una prueba de PySide6 en Windows. No se ha hecho ninguna prueba con usuarios: la del PO es el guion de 10 minutos (GUION_PRUEBA_10MIN.md).

- Pruebas de interacción: **v2.2 0/32**, **v2.3 32/32** (mismo script: `herramientas/pruebas_v23.js`).
- Tareas × 9 tamaños de ventana: **v2.2 11/63**, **v2.3 63/63** (`herramientas/metricas_v23.js`).

## 1. Pruebas de interacción

| Id | Prueba | v2.2 | v2.3 |
|---|---|---|---|
| T01 | Today 1366×768 al 150 %: sincronización, riesgo prioritario y siguiente acción segura sin desplazamiento | falla: no hay celda sync | pasa |
| T02 | Today: tres indicadores visibles (realizado, flujo de caja, a coste) y el resto en un desglose cerrado | falla: 7 indicadores visibles | pasa |
| T03 | Today: con fallo de Data.lua la siguiente acción es recuperar; con datos caducados, actualizar | falla: syncError: sin celda | pasa |
| T04 | Flips: aceptar Arthas' Tears (dos clics) deja UNA entrada en Shopping list que persiste al navegar | falla: filas de Arthas' Tears: antes 0, después 0 | pasa |
| T05 | Shopping list: los totales cambian al aceptar (no basta un mensaje) | falla: To buy 5 → 5 | pasa |
| T06 | Sincronización: guardado → escrito (pendiente de /reload); «cargado» solo con el recibo del addon | falla: etapa inicial null | pasa |
| T07 | Retry: ensayo de fallo de escritura y recuperación | falla: locator.click: Timeout 1500ms exceeded. | pasa |
| T08 | Today → Queue → Sell queue: una sola entrada, persiste y sale de oportunidades de venta | falla: sigue en oportunidades de venta | pasa |
| T09 | Partial buys: 220 autorizadas, 140 compradas, quedan 80 (dicho en la fila) | falla: no aparece «140 of 220 bought · 80 left» | pasa |
| T10-1280x720@100 | Wild Steelbloom muestra las 60 compradas antes, sin «All columns», a 1280x720 al 100 % | falla: las 60 unidades no son visibles | pasa |
| T10-1280x720@125 | Wild Steelbloom muestra las 60 compradas antes, sin «All columns», a 1280x720 al 125 % | falla: las 60 unidades no son visibles | pasa |
| T10-1280x720@150 | Wild Steelbloom muestra las 60 compradas antes, sin «All columns», a 1280x720 al 150 % | falla: las 60 unidades no son visibles | pasa |
| T10-1366x768@100 | Wild Steelbloom muestra las 60 compradas antes, sin «All columns», a 1366x768 al 100 % | falla: las 60 unidades no son visibles | pasa |
| T10-1366x768@125 | Wild Steelbloom muestra las 60 compradas antes, sin «All columns», a 1366x768 al 125 % | falla: las 60 unidades no son visibles | pasa |
| T10-1366x768@150 | Wild Steelbloom muestra las 60 compradas antes, sin «All columns», a 1366x768 al 150 % | falla: las 60 unidades no son visibles | pasa |
| T11 | Shopping list: cuatro cifras con etiquetas distintas | falla: faltan: Max cost of this list, Automatic spending this period | pasa |
| T12 | Shopping list: detalle accesible de una fila con todos los campos | falla: sin detalle por teclado | pasa |
| T13 | LOCKED idéntico en Today, Flips, Shopping list, Settings y ayuda | falla: sin LOCKED en today | pasa |
| T14 | Elegir instalación no sube el presupuesto; Cancel, ✕ y Esc no guardan; Confirm cambia y registra una vez; foco al origen | falla: locator.click: Timeout 1500ms exceeded. | pasa |
| T15 | Ninguna interacción activa las compras automáticas *(guarda)* | falla: locator.click: Timeout 1500ms exceeded. | pasa |
| T16 | Ctrl+K busca y Enter abre el resultado (Arthas' Tears) | falla: abrió: Today | pasa |
| T17 | Esc vuelve a la pantalla de origen conservando selección, filtro y desplazamiento | falla: Esc llevó a: Shopping list | pasa |
| T18 | Teclado: el menú lateral se alcanza con Tab, el foco es visible, flechas y Enter navegan | falla: Tab no llega al menú lateral | pasa |
| T19 | Pestañas y filas utilizables con teclado (flechas + Enter) | falla: lente offered | pasa |
| T20 | Barra compacta con nombres de tareas frecuentes en ventana estrecha (1366×768 al 150 %) | falla: falta Today | pasa |
| T21 | Earthroot: WAIT en Today, Inventory, ficha y Sell queue; sin precio accionable durante la comprobación | falla: recent/today: sin WAIT: Earthroot Posted · expired ×2 4,302 40c 38c −44s 76c (est.) ✕ No s | pasa |
| T22 | Excepción manual separada del consejo del modelo (sin botones sin efecto) | falla: texto de la excepción | pasa |
| T23 | Positions y FIFO identificados como demostración | falla: sin aviso de demostración | pasa |
| T24 | Maintenance separa conservar, archivar, restaurar y eliminar; retención 0 y 3 días | falla: falta keep | pasa |
| T25 | Botones sin efecto marcados como simulados | falla: 20 botones sin efecto sin marcar | pasa |
| T26 | Capturas e010d83 identificadas como históricas | falla: la lista no dice histórico | pasa |
| T27 | Disponibilidad separada: 2.0.619, propuesto en B2a, depende de B2b / FIFO | falla: falta Available in 2.0.619 | pasa |

*(guarda)*: comprueba que algo NO ocurre (activar compras automáticas). En v2.2 falla porque faltan los controles que la prueba usa, no porque v2.2 las active.

## 2. Métricas por tarea y tamaño de ventana

Pasos = clics y teclas que necesitó el script (incluye llegar a la pantalla). Desplazamiento = píxeles lógicos que hay que desplazar para ver el objetivo (0 = visible sin desplazar). Errores = expectativas fallidas o errores de JavaScript.

### 1 Today: sync, risk, next action

| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |
|---|---|---|
| 1280x720 al 100 % | 0 · 747 px · 0 ✗  | 0 · 0 px · 0 |
| 1280x720 al 125 % | 0 · 994 px · 0 ✗  | 0 · 0 px · 0 |
| 1280x720 al 150 % | 0 · 1106 px · 0 ✗  | 0 · 0 px · 0 |
| 1366x768 al 100 % | 0 · 629 px · 0 ✗  | 0 · 0 px · 0 |
| 1366x768 al 125 % | 0 · 956 px · 0 ✗  | 0 · 0 px · 0 |
| 1366x768 al 150 % | 0 · 1074 px · 0 ✗  | 0 · 0 px · 0 |
| 1920x1080 al 100 % | 0 · 0 px · 0 | 0 · 0 px · 0 |
| 1920x1080 al 125 % | 0 · 0 px · 0 | 0 · 0 px · 0 |
| 1920x1080 al 150 % | 0 · 747 px · 0 ✗  | 0 · 0 px · 0 |

### 2 Accept Arthas' Tears → Shopping list

| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |
|---|---|---|
| 1280x720 al 100 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 0 px · 0 |
| 1280x720 al 125 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 53 px · 0 |
| 1280x720 al 150 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 211 px · 0 |
| 1366x768 al 100 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 0 px · 0 |
| 1366x768 al 125 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 15 px · 0 |
| 1366x768 al 150 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 147 px · 0 |
| 1920x1080 al 100 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 0 px · 0 |
| 1920x1080 al 125 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 0 px · 0 |
| 1920x1080 al 150 % | 4 · — px · 2 ✗ Arthas' Tears rows: 0; sync stage null | 4 · 0 px · 0 |

### 3 Today → Queue (Khadgar's Whisker) → Sell queue

| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |
|---|---|---|
| 1280x720 al 100 % | 2 · 70 px · 1 ✗ queue entries: 0 | 2 · 291 px · 0 |
| 1280x720 al 125 % | 2 · 317 px · 1 ✗ queue entries: 0 | 2 · 576 px · 0 |
| 1280x720 al 150 % | 2 · 429 px · 1 ✗ queue entries: 0 | 2 · 692 px · 0 |
| 1366x768 al 100 % | 2 · 0 px · 1 ✗ queue entries: 0 | 2 · 227 px · 0 |
| 1366x768 al 125 % | 2 · 279 px · 1 ✗ queue entries: 0 | 2 · 523 px · 0 |
| 1366x768 al 150 % | 2 · 397 px · 1 ✗ queue entries: 0 | 2 · 660 px · 0 |
| 1920x1080 al 100 % | 2 · 0 px · 1 ✗ queue entries: 0 | 2 · 0 px · 0 |
| 1920x1080 al 125 % | 2 · 0 px · 1 ✗ queue entries: 0 | 2 · 0 px · 0 |
| 1920x1080 al 150 % | 2 · 70 px · 1 ✗ queue entries: 0 | 2 · 291 px · 0 |

### 4 Wild Steelbloom: 60 bought before

| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |
|---|---|---|
| 1280x720 al 100 % | 1 · 0 px · 2 ✗ cannot click All columns; 60 not visible | 1 · 0 px · 0 |
| 1280x720 al 125 % | 1 · 0 px · 2 ✗ cannot click All columns; 60 not visible | 1 · 0 px · 0 |
| 1280x720 al 150 % | 1 · 0 px · 2 ✗ cannot click All columns; 60 not visible | 1 · 106 px · 0 |
| 1366x768 al 100 % | 1 · 0 px · 2 ✗ cannot click All columns; 60 not visible | 1 · 0 px · 0 |
| 1366x768 al 125 % | 1 · 0 px · 2 ✗ cannot click All columns; 60 not visible | 1 · 0 px · 0 |
| 1366x768 al 150 % | 1 · 0 px · 2 ✗ cannot click All columns; 60 not visible | 1 · 60 px · 0 |
| 1920x1080 al 100 % | 1 · 0 px · 0 | 1 · 0 px · 0 |
| 1920x1080 al 125 % | 0 · 0 px · 3 ✗ cannot click nav shopping; cannot click All columns; 60 not visible | 1 · 0 px · 0 |
| 1920x1080 al 150 % | 1 · 0 px · 2 ✗ cannot click All columns; 60 not visible | 1 · 0 px · 0 |

### 5 Partial buys 220/140/80

| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |
|---|---|---|
| 1280x720 al 100 % | 1 · 0 px · 0 | 1 · 0 px · 0 |
| 1280x720 al 125 % | 1 · 0 px · 0 | 1 · 0 px · 0 |
| 1280x720 al 150 % | 1 · 0 px · 0 | 1 · 106 px · 0 |
| 1366x768 al 100 % | 1 · 0 px · 0 | 1 · 0 px · 0 |
| 1366x768 al 125 % | 1 · 0 px · 0 | 1 · 0 px · 0 |
| 1366x768 al 150 % | 1 · 0 px · 0 | 1 · 60 px · 0 |
| 1920x1080 al 100 % | 1 · 0 px · 0 | 1 · 0 px · 0 |
| 1920x1080 al 125 % | 0 · 0 px · 2 ✗ cannot click nav shopping; 220/140/80 not all visible in the row | 1 · 0 px · 0 |
| 1920x1080 al 150 % | 1 · 0 px · 0 | 1 · 0 px · 0 |

### 6 Earthroot: Today → sheet → Sell queue, WAIT kept

| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |
|---|---|---|
| 1280x720 al 100 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 4 · 0 px · 0 |
| 1280x720 al 125 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 4 · 0 px · 0 |
| 1280x720 al 150 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 4 · 48 px · 0 |
| 1366x768 al 100 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 4 · 0 px · 0 |
| 1366x768 al 125 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 4 · 0 px · 0 |
| 1366x768 al 150 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 4 · 7 px · 0 |
| 1920x1080 al 100 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 5 · 0 px · 0 |
| 1920x1080 al 125 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 5 · 0 px · 0 |
| 1920x1080 al 150 % | 9 · 0 px · 1 ✗ Ctrl+K did not open the sheet | 4 · 0 px · 0 |

### 7 B2a: choose installation, limit stays 0g

| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |
|---|---|---|
| 1280x720 al 100 % | 3 · 128 px · 2 ✗ no separate installation choice; limit null | 4 · 162 px · 0 |
| 1280x720 al 125 % | 3 · 296 px · 2 ✗ no separate installation choice; limit null | 4 · 405 px · 0 |
| 1280x720 al 150 % | 3 · 425 px · 2 ✗ no separate installation choice; limit null | 4 · 529 px · 0 |
| 1366x768 al 100 % | 3 · 80 px · 2 ✗ no separate installation choice; limit null | 4 · 114 px · 0 |
| 1366x768 al 125 % | 3 · 258 px · 2 ✗ no separate installation choice; limit null | 4 · 351 px · 0 |
| 1366x768 al 150 % | 3 · 376 px · 2 ✗ no separate installation choice; limit null | 4 · 474 px · 0 |
| 1920x1080 al 100 % | 3 · 0 px · 2 ✗ no separate installation choice; limit null | 4 · 0 px · 0 |
| 1920x1080 al 125 % | 0 · 0 px · 2 ✗ cannot click nav shopping; cannot click Choose installation | 4 · 0 px · 0 |
| 1920x1080 al 150 % | 3 · 128 px · 2 ✗ no separate installation choice; limit null | 4 · 162 px · 0 |

## 3. Otras comprobaciones

- `node check.js` (coherencia de cifras, 16 escenarios × 52 pantallas): 19 478 comprobaciones, 0 fallos.
- `layout_check.js` (solapes, botones alcanzables, cabeceras cortadas, letra ≥ 10 px) a 1366×768 al 100/125/150 % y 1280×720 al 100 %, 70 pantallas cada una: 0 fallos salvo uno conocido: con tamaño de texto de la app 125 % a 1366×768 al 150 %, la cabecera «Status» de la tabla de inversiones de Today queda tras el desplazamiento horizontal de la tabla.
- `smoke.js`: todas las pantallas × escenarios sin errores de JavaScript ni «undefined/NaN» (ver resultado en el PR).
