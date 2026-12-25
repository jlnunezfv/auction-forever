# Prototipo UX v2.1: cambios respecto a la v2

**Fecha:** 20-12-2026. **Alcance:** solo diseño (HTML/JS, datos ficticios). No se ha tocado código de la app ni ningún repositorio git.
**Entregable:** `prototipo_v2_1.zip` (carpeta `prototipo_v2_1/`). Se abre con doble clic en `ABRIR_PROTOTIPO.html` y funciona sin conexión.
**Base:** copia de `proto2` en `proto21`; `proto2` no se ha modificado.

## 1. Resumen en cifras

| | v2 | v2.1 |
|---|---|---|
| `node check.js` | 8.355 comprobaciones, 15 escenarios × 49 pantallas | **19.142 comprobaciones, 0 fallos**, 16 escenarios × 51 pantallas |
| Prueba de mutación | — | `poissonTail` ingenuo de la v2 → 15 fallos; equilibrio redondeado al más cercano → 196 fallos; quitar el estado «SOME» del objetivo → 1 fallo |
| Comprobación automática de maquetación (Playwright) en 1366×768 a 100/125/150 % y 1280×720 | (medida sobre la v2) 1366@100: 22 cabeceras cortadas, 5 textos < 10 px · 1366@125: 18 cortadas, 18 tapados, 5 inalcanzables · 1366@150: 29 cortadas, 18 tapados, 5 inalcanzables · 1280: 23 cortadas, 1 tapado. Letra mínima 9 px | **0 fallos** en 69 variantes × 4 tamaños y en la matriz completa 51 pantallas × 16 escenarios × 4 tamaños (3.264 vistas). Letra mínima 10 px. Sin errores de página. Única excepción esperada: «All columns» pide desplazamiento horizontal a propósito |
| Escenarios | 15 | 16 (nuevo **Aging data**, 2 h 30 min) |
| Resoluciones | 4 | 5 (nueva **1280×720**) |

Herramientas: `tools/layout_check.js` (uso: `node layout_check.js salida.json [--matrix] [--quick]`), `tools/render_all.js`, `tools/to_webp.py`.

## 2. Decisiones del PO

### P-01 · Ventanas pequeñas
**Hecho.** Con *container queries* sobre la ventana simulada:
- < 1440 px lógicos: barra lateral de iconos (52 px) con botón ☰ que la despliega encima, con fondo que se cierra con clic o Esc. Las columnas secundarias (marcadas en el código con `~`) se ocultan; el botón **All columns** las enseña con desplazamiento horizontal. Today pasa a 2 columnas. La franja de contexto deja solo la señal principal y las de error.
- < 1366 px: **lista o detalle, nunca apilados**. Al elegir una fila el panel sustituye a la lista, con **Back to list** fijo arriba y Esc. Se conserva la posición de desplazamiento de cada pantalla al volver.
- < 1200 px: una columna; se ocultan búsqueda y parte de la barra de estado. < 960 px: celdas más compactas.
- Los textos largos de las celdas (motivos, avisos de precio) se parten en varias líneas en vez de ensanchar la tabla.

**Pendiente:** es una simulación en navegador; falta comprobarlo en Qt/PySide6 con escalado real de Windows.

### P-02 · Tamaño de texto y densidad
**Hecho.** Settings › Preferences: Text size 90/100/110/125/150 % y Density Comfortable/Compact, también en la columna izquierda (`ts=`, `dn=`). Se muestra el tamaño efectivo y una nota para 4K. El tamaño de texto reduce la ventana lógica disponible (equivale a más escala).
**Pendiente:** se simula con `zoom` de CSS; en Qt habrá que aplicarlo a la fuente base y comprobar los mínimos.

### P-03 · Equilibrio canónico y caso histórico de Earthroot
**Hecho.** Una única definición en todas las pantallas:
`por recuperar = coste de adquisición + depósitos perdidos − ventas netas confirmadas`; `equilibrio = el precio entero más bajo p tal que unidades × p − ceil(unidades × p × comisión) ≥ por recuperar` (redondeo hacia arriba, con la comisión redondeada en contra). Estados: ok · recovered · n/a · unknown-cost (coste desconocido: «—» y motivo, nunca 0).
El **próximo depósito no se suma**: se enseña aparte como riesgo («Risk estimate»).
Caso real del informe 45 (Formulas, tarjeta «REAL · REPORT 45»): 4.302 Earthroot × 37c, adquisición 15g 91s 74c, depósitos perdidos 86s 04c, comisión 5 % → 41,0526c → **42c**. `check.js` lo fija, junto con 300 casos aleatorios comparados con una implementación independiente. El Earthroot ficticio del prototipo (depósitos perdidos 6s 04c) da 39,0952c → 40c.
Se separan «Break-even (confirmed)» (solo ventas confirmadas) y la estimación que incluye ventas pendientes.

### P-04 · Probabilidad
**Hecho.** Cifra principal **P(all)**: probabilidad de vender todas las unidades en el horizonte (24 h por defecto). **P(some)** solo como dato secundario, más pequeño. Con menos de 3 ventas a ese precio o datos no actuales aparece **«Not enough data · motivo»**, nunca una cifra. El modelo de Poisson lleva la etiqueta **«prototype-only simulation»** en panel, ficha y Formulas.
Ejemplos (Recent): Arthas' Tears 89 %, Vision Dust 86 %, Stranglekelp 68 %, Silk Cloth < 1 %, Swiftthistle > 99 %.

### P-05 · Excepciones manuales contra WAIT
**Hecho.** En la ficha del artículo y en la cola: bloque «Manual exception · your decision, not the app's» con botón secundario («Queue anyway at live price…», «Use my price … anyway…»). Abre un diálogo que dice que **no es una recomendación**, que el consejo sigue siendo WAIT y que se registra en el Journal como **user intervention**; el botón de confirmar está desactivado hasta marcar la casilla. `check.js` comprueba que WAIT nunca va junto a una acción principal de venta y que el diálogo contiene esos textos (23 comprobaciones).

### P-06 · Antigüedad de los datos
**Hecho.** Cuatro niveles: **fresh** ≤ 1 h · **aging** 1–6 h (aviso ámbar «Market data is X old», cifras marcadas) · **stale** > 6 h (sin consejo: **NO ADVICE**; valores de mercado sustituidos por la última cifra calculada con la etiqueta «last calc. DD-MM HH:MM · historical») · **unknown** (sin consejo, sin probabilidades). Nuevo escenario «Aging data». `check.js` verifica que ningún valor de salida de datos viejos aparece fuera de la marca «historical» en Today, Positions, Overview, ficha y estado.

### P-07 · Cantidades
**Hecho.** Cada posición desglosa: adquiridas, vendidas confirmadas, vendidas pendientes, en bolsas / banco / correo, publicadas, **disponibles** y restantes. La ficha indica «Quantity used on this sheet: N units» frente al total de la posición. Inventario y subastas muestran la ubicación. `check.js` comprueba las identidades (restantes = adquiridas − vendidas; restantes = bolsas + banco + correo + publicadas…) en todos los escenarios (918 comprobaciones).

### P-08 · Ejemplos de Vendor y Between AH; parámetros simulados
**Hecho.**
- **Vendor:** Large Fang, 17 unidades compradas por 33s 60c en total y vendidas al NPC por 42s 50c → ganancia 8s 90c (26 %), sin comisión ni depósito.
- **Between AH:** Arcane Crystal, 3 unidades compradas en PvE Horde por 29g 40s, a la venta en la casa neutral a 13g cada una: bruto 39g, comisión 15 % −5g 85s, depósito ×5 (supuesto del prototipo), ganancia 3g 75s; P(all) 94 % con su propia historia de mercado.
- El diálogo de preset y Strategy/Advanced tienen la columna «In this prototype»: simulado o **not modelled** (`flip_fdr`).
- «App accuracy» (Results y Lab) lleva la etiqueta **SYNTHETIC**.

**Pendiente:** el depósito ×5 de la casa neutral es un supuesto; hay que confirmarlo.

### P-10 · Validación del objetivo de reventa
**Hecho.** Cobertura = unidades vendidas a ese precio o más en 24 h − unidades de otros por debajo. Estados, por orden: CHECKING (precio invalidado) → CLOSED → OLD (datos viejos) → NO EVIDENCE (antigüedad desconocida o calidad C) → **No sales observed** → **Some sales** (< 3 ventas) → **Fully supported** / **Partly supported** (≥ 25 %) / **Insufficient**. Marca adicional «low evidence» con < 5 ventas. Los umbrales (3 ventas, 25 %, 24 h) están en `HYP` como **hipótesis de diseño**.
Los 4 casos pedidos están en `check.js` más pruebas de umbral (239 comprobaciones). En los datos: Earthroot «No sales observed», Thick Leather «Partly supported», Arthas' Tears y Goldthorn «Fully supported».

### P-11 · `poissonTail` estable
**Hecho.** Gamma incompleta regularizada (serie y fracción continua de Lentz en espacio logarítmico, `lgamma` de Lanczos). Ejemplo: `poissonTail(2000, 1000)` = 3,06e-170 (la v2 devolvía 1). `check.js` lo compara con una suma de referencia en logaritmos en 335 casos, incluidos k y λ de hasta 40.000, colas extremas y monotonía.

### P-12 · Pruebas de escenario viejo
**Hecho.** En «Old data» y «Unknown data age» el modelo no da consejo (NO ADVICE en Today, cola, subastas, recetas y ficha), las probabilidades pasan a «Not enough data», el valor de salida actual queda vacío y la última cifra se enseña solo como histórica. Comprobado en 923 casos (grupo P-06/P-12) y en las capturas `scenario_old_*` y `small_*_old`.

### P-13 · Patrón para ventanas pequeñas y comprobación automática
**Hecho.** Ver P-01. `tools/layout_check.js` mide en cada vista: controles solapados, controles tapados (hit-test en su centro), cabeceras de tabla cortadas, elementos recortados por un contenedor sin desplazamiento, controles inalcanzables tras desplazar, títulos recortados, letra < 10 px (teniendo en cuenta el tamaño de texto), lista y detalle apilados y desplazamiento horizontal de la página. Resultados en la tabla del §1. Se revisaron a mano las capturas `small_*`.

## 3. Vocabulario de resultados (§5)

Términos usados en todas las pantallas, el glosario y Formulas, y prohibidos los anteriores (`check.js` falla si reaparecen «Capital at work», «Result if sold now», «Deposits lost», «Realised profit» sin calificar, «Cost basis», «immediate», «liquidation»…):

| Término | Definición en el prototipo |
|---|---|
| Gross sales | Importe de venta antes de la comisión |
| Net sales | Bruto − comisión (lo que llega al correo) |
| Realised trading profit before lost deposits | Ventas netas confirmadas − coste de las unidades vendidas |
| Lost deposits | Depósitos de subastas caducadas o canceladas |
| Net realised profit | Anterior − depósitos perdidos |
| Cash flow | Entradas − salidas de dinero en el periodo |
| Capital at cost | Coste de las unidades restantes (incluidas las vendidas sin confirmar) |
| Estimated exit value | Unidades × precio al que P(all) ≥ 50 % en 24 h × (1 − comisión); solo con datos actuales |
| Estimated total result | Ventas netas (confirmadas + pendientes) + valor de salida estimado − coste − depósitos perdidos |

Diferencias con el informe 46: ver el informe final del agente (y §4).

## 4. Pendiente y abierto

- Simulación en navegador, no Qt: falta validar en Windows con PySide6 y escalado real.
- El tamaño de texto se simula con `zoom`.
- El Earthroot ficticio imita a propósito las 4.302 unidades reales; los depósitos perdidos ficticios (6s 04c) no son los reales (86s 04c), y por eso el equilibrio del prototipo es 40c y el histórico 42c.
- Elixir of Agility sigue con SELL y un precio manual sin ventas (heredado de la v2); conviene decidir si un precio manual sin evidencia debe mostrar aviso.
- Depósito ×5 en la casa neutral: supuesto.
- La prueba 4 de P-10 se clasifica «Fully supported» con la marca «low evidence»; confirmar si el PO prefiere un estado propio.
- Umbrales de `HYP` (50 %, 24 h, 3 ventas, 25 %): hipótesis de diseño, sin validar con datos reales.
- Vocabulario: alinear con el informe 46 (deposits, capital recovered, exit value, if sold now, estados del objetivo).
