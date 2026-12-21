# Prototipo UX v2: cambios respecto a la v1

**Fecha:** 20-12-2026. **Alcance:** solo diseño. No se ha cambiado código de la app ni se ha hecho ningún commit.
**Entregable:** `prototipo_v2.zip`. Se descomprime y se abre con doble clic en `ABRIR_PROTOTIPO.html`. Funciona sin conexión. Dentro están la guía `GUIA.md`, en español, y `check.js`.
**Datos:** todos ficticios. Salen de un único modelo, `assets/data.js`.

## 1. Resumen

| | v1 | v2 |
|---|---|---|
| Arquitectura | Alternativas A, B y C | Solo la arquitectura objetivo UX-PO-01: Today · Sell · Buy · Craft · Results · Market · Data · Settings · Help · Lab (este último solo con Developer tools) |
| Pantallas | 25 maquetas y 7 capturas | **49 pantallas** del producto, más la portada, la guía en español y 14 capturas actuales. Las 25 de la v1 están cubiertas (§5) |
| Datos | Cifras escritas a mano en cada pantalla | **Un solo conjunto de datos** del que salen todas las cifras de todas las pantallas. No hay ningún total escrito a mano |
| Coherencia | No se comprobaba | `node check.js` hace **8.355 comprobaciones** en 15 escenarios × 49 pantallas, con **0 fallos**. También se probó a propósito que detecta errores: si se quita la comisión salen 1.634 fallos, y si se cambia la fórmula de equilibrio, 56 |
| Escenarios | Uno, fijo | **15**: recent data, old data, unknown data, sync pending, sync error, empty inventory, large inventory, profitable positions, losing positions, blocked recommendations, invalidated resale targets, manual entries, accepted opportunities, partial buys, partial sales |
| Resolución | 1440×880 fijo | 1366×768, 1920×1080, 2560×1440 y 3840×2160 a 100, 125 y 150 %. Cada vista lleva la etiqueta **BROWSER SIMULATION**: no es una prueba de PySide6 en Windows |
| Interacción | Imágenes estáticas | Barra lateral, pestañas y filas que abren el panel de detalle (patrón de la alternativa C). También funcionan los filtros de Flips, excluir y reactivar, el preset con su diff, la vista previa de borrado y los atajos (Ctrl+1…8, F1, Ctrl+K, Esc) |
| Imágenes | 25 WebP | **104 WebP** en `png/`: las 49 pantallas, los 15 escenarios (con Today y su pantalla clave) y una matriz de 4 resoluciones × 3 escalas de Today y Positions, a píxeles físicos |

## 2. Los cinco problemas del asesor y cómo se han corregido

| # | Problema | Corrección en la v2 | Cómo se comprueba |
|---|---|---|---|
| 1 | Today dejaba sin usar buena parte de la ventana | Today sigue la jerarquía que pidió el PO: 1 situación económica (franja de 7 cifras), 2 acciones prioritarias, 3 riesgos, 4 oportunidades de compra (solo resumen), 5 oportunidades de venta, 6 inversiones y 7 sincronización. La rejilla cambia con el ancho de la ventana mediante *container queries*: 2 columnas por debajo de 1440 px lógicos, 3 hasta 1900, 4 hasta 2500 y 6 u 8 por encima. Las tablas ocupan el alto que queda. El conjunto de datos base es más realista: 9 artículos para vender y 4 posiciones | Capturas `res_*_today.webp` (12 combinaciones) |
| 2 | 200 Mageweave Cloth a 1s 18c aparecían como «2g 36s after cut», que es el importe bruto | Siempre se enseñan las tres cifras: **bruto 2g 36s 00c · AH cut 5 % −11s 80c · neto tras comisión 2g 24s 20c**, en Today, Sell queue y Formulas. Es una regla general: `net = gross − round(gross × 0.05)` | `check.js` compara bruto y neto en cada fila y fija el caso Mageweave: 23.600c brutos y 22.420c netos |
| 3 | Flips usaba una probabilidad fija del 80 % | La probabilidad se **calcula para cada artículo** a partir de sus entradas: ventas a ese precio o más en 24 h, tamaño medio de venta, unidades anunciadas por debajo y unidades propias. La fórmula es `P(Poisson(λ) ≥ k)`. El panel L2 muestra las entradas y la fórmula. Sin datos suficientes (menos de 3 ventas o antigüedad desconocida) aparece «—» con el motivo, nunca una cifra inventada. Ejemplos en el escenario base: Arthas' Tears 89 %, Vision Dust 86 %, Stranglekelp 68 % y Silk Cloth < 1 %. La columna «Profit (80 %)» de Craft también se ha sustituido por la probabilidad calculada | `check.js` recalcula cada probabilidad con una implementación independiente y falla si todas son iguales |
| 4 | La ficha de Earthroot ponía WAIT junto a la acción principal «Add to Sell queue» | Con WAIT, la línea de decisión **no lleva ninguna acción principal de venta ni de cola**. Ofrece «Open position» y «Alert me when it recovers». Poner en cola contra el consejo queda como excepción manual: botón secundario, marcado y registrado. Con SELL (Khadgar's Whisker) sí hay acción principal | `check.js` revisa cada fila, banner y tarjeta de las 49 pantallas en los 15 escenarios: ningún WAIT aparece junto a un botón principal que venda o ponga en cola, y ninguna fila WAIT ofrece un botón de venta |
| 5 | En Positions no cuadraban la liquidación y el equilibrio | El panel de cada posición concilia: lotes (su suma es el coste) → + depósitos perdidos = capital invertido → − recuperado con ventas confirmadas = pendiente → − ventas sin confirmar = por recuperar → equilibrio = por recuperar ÷ (unidades × 0,95) → liquidación = unidades × precio × 0,95 (est.) → resultado si se vende ahora = liquidación − por recuperar = realizado + no realizado. Earthroot: coste 15g 91s 74c, depósitos perdidos 6s 04c, equilibrio 39,1c (se muestra 40c), liquidación a 38c = 15g 53s 02c, resultado −44s 76c (realizado −6s 04c y no realizado −38s 72c) | `check.js` comprueba unas 15 identidades por posición, entre ellas que el signo del resultado coincida con «precio de liquidación ≥ equilibrio» |

## 3. Decisiones del PO aplicadas

| Decisión | Dónde se ve |
|---|---|
| UX-PO-01: arquitectura objetivo; Flips como única bandeja de oportunidades; Today como centro operativo; panel de detalle | Barra lateral; Flips (con Held back y Excluded by you como filtros); Today sin filas de flips ni botón Accept; paneles L2 en Flips, Positions y Sell queue |
| UX-PO-04: Validation Center, validación interna y profiling en Lab; «App accuracy» sencillo en Results | Results › Overview (tarjeta App accuracy); Lab solo con Developer tools; pantalla «Lab gate» |
| UX-PO-06: el preset de riesgo muestra parámetros, valor anterior → nuevo, impacto y Cancel antes de guardar | Settings › Essentials → «Risk preset change». El impacto se recalcula con los mismos datos: Normal → Careful pasa de 3 a 1 flips ofrecidos, de 580 a 220 unidades y avisa de que Vision Dust, ya aceptado, quedaría retenido en la próxima exportación |
| UX-PO-05: «Delete history of other markets» en Data › Maintenance con vista previa completa | Muestra mercados, qué se borra y qué se conserva, registros, periodo, espacio, ficheros originales, destino y alcance de la copia, si se puede recuperar y una casilla de confirmación sin marcar que activa el botón. La preferencia de descarga dice «never deletes» en Downloads y en Essentials |
| UX-PO-03: atajos nuevos, F1 para la ayuda y página de atajos con «Classic / New» | Help › Shortcuts (tabla Classic/New con los cambios marcados y selector); Preferences; diálogo «What moved». En el prototipo los atajos funcionan |
| Flips automáticos desactivados por defecto | Shopping list y Essentials: «Automatic flips: Off (default)», con las 7 condiciones |
| Presupuesto por exportación descrito con honestidad | «The most this export authorises AF-Buy to spend… a ceiling, not a promise… purchases you make by hand are not counted»; se enseña el gasto máximo calculado frente al presupuesto |
| Lista de exclusiones | Filtro «Excluded by you» de Flips y diálogo Exclusions: motivo, fecha y «Re-enable» por artículo. Los artículos excluidos siguen visibles en Flips |
| Las entradas de Sell queue solo se consumen con publicaciones hechas desde ellas | Columnas Queued / Posted from entry / Remaining, y dos tablas: publicaciones hechas desde entradas y publicaciones directas que no consumen ninguna |
| Objetivo de reventa invalidado → «Checking live market…» sin precio provisional | Escenario «Invalidated resale targets»: Today, Positions, Sell queue, Inventory, My auctions, la ficha y Flips (que retiene el flip) |
| WAIT nunca junto a una acción principal que vende o pone en cola | Regla que `check.js` comprueba en todas las pantallas (ver el problema 4) |

## 4. El conjunto de datos

- **Comisión del AH:** 5 % sobre el precio de venta. **Depósito:** precio de venta al vendedor × 15 / 30 / 60 % por unidad (12, 24 o 48 h). Se devuelve si la subasta se vende y se pierde si caduca. Es un modelo ficticio.
- **Fuentes:** artículos (ventas de 24 h y anuncios de otros vendedores), lotes, publicaciones (con ventas confirmadas por correo y sin confirmar), Sell queue, Shopping list, exclusiones, otros movimientos de oro, recetas, mercados y ajustes de los presets (los mismos valores que `riskpreset.py` y `tuning.py`).
- **Cifras derivadas:** flips (unidades, coste empezando por los anuncios más baratos, ganancia tras la comisión, peor caso, esperado (est.), probabilidad); posiciones (coste FIFO, realizado solo con ventas confirmadas, liquidación); libro de oro (oro actual = saldo inicial + todos los movimientos); flujo de caja; capital en juego; precisión.
- **Escenarios:** cada uno modifica las entradas y el modelo lo recalcula todo, sin parches en las pantallas.

## 5. Dónde quedan las 25 pantallas de la v1

| v1 | v2 |
|---|---|
| A_main, B_main, C_main, C_today | `today` |
| A_buy, B_buy, C_buy | `flips` |
| B_blocked | `flips_held` |
| A_sell, B_sell | `auctions` |
| B_queue | `queue` |
| B_inventory | `inventory` |
| B_positions, C_sell (Book) | `positions`, `trades` |
| B_shopping | `shopping`, `purchases` |
| B_item | `item` (Earthroot / Khadgar's Whisker / Arthas' Tears) |
| B_craft | `recipes` (además, `shuffle` y `craftlist`) |
| B_watch | `watchlist` |
| B_results | `overview` |
| B_market | `items` |
| B_data | `status` |
| B_settings | `essentials` (además, `preferences`, `strategy`, `advanced` y `files`) |
| B_accuracy | `lab_accuracy` |
| B_syncerr | `state_syncerr` |
| B_stale | `state_old` |
| Paleta de C | `palette` |

Pantallas nuevas: `exclusions`, `preset_diff`, `maintenance` y `maintenance_preview`, `downloads`, `ingame`, `addonsync`, `log`, `profit`, `ledger`, `start`, `workflow`, `glossary`, `formulas`, `shortcuts`, `release`, `lab_gate`, `lab_validation`, `lab_profiling`, `state_checking`, `state_empty` y `whatmoved`.

## 6. Preguntas abiertas para el PO

1. **Fórmula del equilibrio.** El encargo la escribe como `coste / (1 − cut) + depósitos por unidad`. El prototipo usa `(coste + depósitos perdidos) / (1 − cut)` porque los depósitos también hay que recuperarlos con ventas que pagan comisión. En Earthroot la diferencia es de 0,007c por unidad (39,088c frente a 39,095c). `check.js` lo indica en una nota. ¿Cuál es la definición canónica?
2. **Modelo de probabilidad.** Es sencillo y explicable (Poisson sobre las ventas de 24 h), pero no es el modelo de producción (soporte PR #148). ¿Qué debe significar «chance» en la interfaz: vender **todas** las unidades dentro del horizonte, que es lo que muestra el prototipo, o vender alguna?
3. **Liquidación.** Se calcula al precio más alto con al menos un 50 % de probabilidad de vender todo en 24 h. ¿Ese umbral y ese horizonte deben ir en Strategy?
4. **Ventana mínima.** 1920×1080 al 150 % deja 1280×672 y 1366×768 al 125 % deja 1093×566, por debajo del mínimo de 1280×720 del doc 08. ¿La app debe bloquear, avisar o adaptarse, como hace el prototipo con barras de desplazamiento y una o dos columnas?
5. **Excepciones manuales con WAIT** («Use my price anyway…», «Queue anyway at live price…»). Son secundarias, están marcadas y quedan registradas. ¿Deben existir?
6. **Datos viejos.** Entre 1 y 6 h, las liquidaciones y los precios se atenúan pero se muestran. ¿Deberían ocultarse?
7. **Ventas sin confirmar.** Reducen el «Still to recover» (est.), pero no cuentan como realizado. Los depósitos perdidos cuentan como realizado en cuanto caducan. ¿Se confirma?
8. **Presupuesto por exportación.** ¿AF-Buy aplica un tope total entre entradas, o solo «pay at most» por entrada? El prototipo enseña las dos cosas sin prometer gasto.
9. `flip_fdr` aparece en el diff del preset, pero su efecto no está modelado (se dice en pantalla).
10. Las 48 previsiones de App accuracy son sintéticas y no salen de los trades del conjunto de datos.
11. Las pestañas Vendor y Between auction houses de Flips no tienen datos en el prototipo.

## 7. Ficheros

- `/home/user/uxaudit/proto2/prototipo_v2.zip`: contiene ABRIR_PROTOTIPO.html, index.html, prototipo.html, assets/ (data.js, ui-core.js, screens-a/b/c.js, guide.js, app.js y current/ con las capturas WebP), GUIA.md, check.js, CAMBIOS_V2.md y REVISION_V2.md.
- `/home/user/uxaudit/proto2/png/`: 104 WebP. `screen_*` son las 49 pantallas a 1920×1080, DSF 2; `scenario_*` son los escenarios; `res_*` son las resoluciones y escalas a píxeles físicos.
- `/home/user/uxaudit/proto2/tools/`: render_all.js, shot.js, smoke.js, probe.js y test_zip.js.
