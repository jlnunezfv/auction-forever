# Revisión crítica del prototipo v2

**Fecha:** 20-12-2026. **Método:** recorrí las 49 pantallas en los 15 escenarios con las capturas de `png/`, la matriz de resoluciones y `check.js`, y contrasté todo con la lista de decisiones del PO y con los 5 problemas del asesor. Busqué sobre todo cifras que el sistema no puede justificar, contradicciones entre pantallas y reglas de integridad incumplidas.
**Resultado:** encontré 15 problemas y corregí 13 en el propio prototipo. Los demás, o quedan abiertos o dependen de decisiones del PO (§3).
**Límite:** es una revisión del mismo autor del prototipo y lo digo así. No sustituye a una revisión independiente de verdad ni a pruebas con usuarios.

## 1. Cumplimiento de la lista del PO

| Punto | Estado | Evidencia |
|---|---|---|
| UX-PO-01: arquitectura, Flips como única bandeja, Today como centro operativo, panel de detalle | ✓ | Barra lateral y subpáginas idénticas a la lista. Today sin filas de flips (comprobado por `check.js`). Paneles L2 en Flips y Positions; tarjeta de detalle en Sell queue |
| UX-PO-04: Lab detrás de Developer tools; App accuracy sencillo en Results | ✓ | `lab_gate`; Lab no aparece en la barra lateral si Developer tools está apagado; tarjeta en `overview` |
| UX-PO-06: preset con diff, impacto y Cancel | ✓ | `preset_diff`: 8 parámetros con valor anterior → nuevo y el impacto recalculado con los mismos datos |
| UX-PO-05: borrado de otros mercados con vista previa completa; la preferencia de descarga nunca borra | ✓ | `maintenance_preview` con los 9 elementos pedidos; confirmación sin marcar; texto «never deletes» |
| UX-PO-03: atajos nuevos, F1 y página Classic/New | ✓ | `shortcuts`, `preferences`, `whatmoved`; los atajos funcionan en el prototipo |
| Flips automáticos desactivados por defecto; presupuesto descrito con honestidad | ✓ | `shopping`, `essentials` |
| Exclusiones con motivo, fecha y reactivación; siguen visibles en Flips | ✓ | `exclusions`; filtro «Excluded by you»; Re-enable interactivo |
| Sell queue consumida solo por sus propias publicaciones | ✓ | `queue` y `check.js` («consumed only by its own posts») |
| Objetivo invalidado → «Checking live market…» sin precio provisional | ✓ | Escenario `invalidated` en 7 pantallas y `check.js` |
| WAIT nunca junto a una acción principal de venta o cola | ✓ | `check.js` lo revisa en filas, banners y tarjetas de todas las pantallas y escenarios |
| Cinco problemas del asesor | ✓ | CAMBIOS_V2 §2 |
| Escenarios (15) y simulación de resolución y escala etiquetada | ✓ | Selector; etiqueta «BROWSER SIMULATION … not a PySide6-on-Windows test» en cada vista y captura |
| Un conjunto de datos, ningún total escrito a mano, comprobación automática | ✓ | `assets/data.js`; `check.js`: 8.355 comprobaciones y 0 fallos. Se probó que detecta errores introducidos a propósito |
| Paquete sin conexión con portada y guía en español | ✓ | Probado al descomprimir en un directorio temporal y abrirlo por `file://` (§4) |

## 2. Problemas encontrados y corregidos

| # | Problema | Gravedad | Corrección |
|---|---|---|---|
| R-01 | A 1366×720, las tarjetas de Today se solapaban y cortaban texto: la rejilla se encogía en lugar de desplazarse | Alta | Por debajo de 1440 px, la rejilla toma su altura natural y la página se desplaza |
| R-02 | A 1536 px (1920 al 125 %), la tabla de venta de Today cortaba los botones | Media | Precio y probabilidad comparten columna, el botón pasa a ser «Queue» y la fila central es más alta |
| R-03 | En «Profitable positions», la entrada manual de Earthroot a 1s 46c mostraba 11g 73s brutos, aunque no había ninguna venta a ese precio: un beneficio que el sistema no podía justificar | **Alta** | Una cifra a precio manual solo se muestra si la probabilidad a ese precio es de al menos el 5 %. Si no, aparece «not shown: no recent sales at your price» |
| R-04 | Con el objetivo de Arthas' Tears invalidado, Flips seguía ofreciendo el flip con su probabilidad y su ganancia | **Alta** | Flips retiene el artículo: «Checking live market…», sin probabilidad ni ganancia |
| R-05 | El escenario «Invalidated» no afectaba a la Sell queue: los artículos invalidados no estaban en la cola | Media | Ahora afecta a Arthas' Tears y Earthroot, y la entrada Q4 aparece como «Checking live market…» |
| R-06 | La casilla de confirmación del borrado de otros mercados venía marcada | **Alta** | Viene desmarcada y el botón destructivo está desactivado hasta marcarla |
| R-07 | En «Partial buys», las 140 unidades compradas seguían anunciadas por otros vendedores, y «Authorised» se calculaba como máx(recomendado, comprado) | Media | Las unidades compradas salen de los anuncios; Authorised = comprado + recomendado ahora (140 + 80 = 220). Los lotes comprados se suman a la posición (260 unidades) |
| R-08 | La nota de Wild Steelbloom («held back: price falling») estaba escrita a mano y no coincidía con el primer motivo de Flips | Baja | La nota se construye con los motivos que calcula Flips |
| R-09 | El equilibrio de Goldthorn (3c) parecía un error en la tabla | Media | En la tabla se añade «(cost mostly back)» y en el panel, la explicación |
| R-10 | Las probabilidades de los flips ofrecidos eran 89, 86 y 85 %: tan parecidas que parecían fijas | Media | Datos de Stranglekelp más realistas (68 %). Las probabilidades siguen siendo calculadas y `check.js` exige que haya valores distintos |
| R-11 | La ficha ponía «no cost basis» en horizontes sin precio | Baja | Ahora muestra «—» |
| R-12 | Las cifras de la franja de KPIs salían en letra pequeña (selector CSS demasiado amplio) | Baja | Selector `.kpi>span` |
| R-13 | Overview, Positions, Sell queue y la ficha dejaban media pantalla vacía (el mismo problema que el asesor vio en Today) | Media | Se añaden «Where the trading gold went» (suma igual al flujo de caja), beneficio realizado por artículo, posiciones cerradas, tablas de publicaciones desde la cola y directas, ventas de 24 h y anuncios de otros |

Además, durante la revisión, Today pasó a incluir las alertas de Watchlist disparadas en «Buy opportunities», porque la Watchlist decía que aparecían en Today y no era así.

## 3. Pendiente

| # | Tema | Por qué sigue abierto |
|---|---|---|
| P-01 | Ventanas por debajo del mínimo (1920 al 150 % → 1280×672; 1366 al 125 % y al 150 %) | El prototipo se adapta con 1–2 columnas y desplazamiento. La política (bloquear, avisar o adaptarse) la decide el PO (CAMBIOS §6.4). Positions necesita desplazamiento horizontal a 1280 px: conviene definir qué columnas se ocultan por defecto |
| P-02 | 3840×2160 al 100 % | La rejilla de 8 columnas aprovecha el ancho, pero con pocos datos las tablas siguen teniendo espacio libre y el texto es diminuto, como en Windows real. Es una configuración poco realista: la recomendación es al menos el 150 % |
| P-03 | Fórmula del equilibrio | El prototipo usa `(coste + depósitos perdidos) / (1 − cut)` y el encargo escribe `coste / (1 − cut) + depósitos por unidad` (diferencia de 0,007c por unidad en Earthroot) |
| P-04 | El modelo de probabilidad es deliberadamente sencillo | Hay que alinearlo con el modelo de producción y su significado (todas las unidades o alguna) |
| P-05 | Excepciones manuales con WAIT | Cumplen la regla (son secundarias y quedan registradas), pero el PO puede preferir que no existan |
| P-06 | Con datos viejos (1–6 h) se muestran liquidaciones atenuadas | Falta decidir si se ocultan |
| P-07 | Las cantidades de la ficha y de Positions son distintas | La ficha calcula con las unidades no anunciadas (3.900) y Positions con todas las que tienes (4.302). Las dos lo dicen, pero el precio puede variar 1c |
| P-08 | Vendor y Between AH sin datos; `flip_fdr` sin modelar; previsiones de App accuracy sintéticas | Están señalados en pantalla y en CAMBIOS §6 |
| P-09 | Ni pruebas con usuarios ni prueba real en Windows/PySide6 | Fuera del alcance de esta tarea |

## 4. Pruebas ejecutadas

- `node check.js`: 8.355 comprobaciones, 0 fallos, 15 escenarios × 49 pantallas. Pruebas de mutación: quitar la comisión produce 1.634 fallos y cambiar la fórmula de equilibrio, 56.
- `tools/smoke.js`: las 49 pantallas × 15 escenarios en Chromium, sin errores de consola ni textos «undefined» o «NaN».
- `tools/test_zip.js`: descomprime el ZIP en un directorio temporal, abre `ABRIR_PROTOTIPO.html` por `file://`, sigue la redirección hasta la portada, recorre todas las pantallas, prueba los atajos (Ctrl+3, F1 y Ctrl+K), la comparación con la captura actual y las imágenes, y comprueba que no hay errores de consola ni peticiones de red fuera de `file://`.
