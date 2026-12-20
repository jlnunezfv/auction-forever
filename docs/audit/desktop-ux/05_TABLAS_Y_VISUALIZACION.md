# 05. Tablas y visualización de datos

**Estado:** auditoría del 20-12-2026 sobre `main` `e010d83`. Base: [especialistas/C_VISUAL.md](especialistas/C_VISUAL.md) §1–3 (inventario de tablas, revisión específica y política común). El sistema visual (tokens, contraste, tipografía) está en C §4–5 y no se repite. Ids de solución: [14_BACKLOG_UX.md](14_BACKLOG_UX.md).

**Etiquetas:** [Código] verificado en código (rutas relativas a `downloader/auction_forever/gui/`); [Captura] visto en [capturas/actual/](capturas/actual/) con base de datos ficticia; [Especialista C] dato del informe C; [Hipótesis]. **Los anchos en píxeles son estimaciones** del especialista C con la fórmula real de `widgets.py:385` (`max(70, ancho_título + 34)`) y ~7 px por carácter; no se midieron en pantalla. Los contrastes WCAG sí están calculados sobre los hex del tema [Especialista C] §4.1.

---

## 1. Qué funciona y se conserva

[Especialista C] §0 y §1.1, [Código] `widgets.py:286-650`:
- Un único componente `DataTable` en toda la app, con persistencia de anchos, orden y columnas ocultas por tabla.
- Menú de cabecera con columnas, "Default columns", "Default column order" y exportación.
- Exportación CSV/XLSX con las columnas visibles, el dinero en oro numérico y los porcentajes como fracción.
- Estado vacío con explicación (`set_empty`).
- Números alineados a la derecha; dinero `1,234g 05s 07c` con silver y copper a 2 dígitos, que alinea bien.
- Tooltips de cabecera en casi todas las columnas analíticas.
- La columna Decision con icono + verbo (no solo color) y la tendencia `+22% ▲`.

## 2. Inventario resumido

**52 instancias de `DataTable`**, 2 `QTableWidget` (heatmap de Analysis y vista previa de precios de Settings) y varias tablas HTML no ordenables (App accuracy, Promised vs achieved). Solo **3 tablas** usan columnas Pro: `flips`, `my_listed`, `my_flips` [Código] `grep pro=True`; [Especialista C] §1.2.

Ancho útil estimado para la tabla: ≈1095 px a 1366 y ≈1650 px a 1920 (ventana − barra lateral 210 − márgenes) [Especialista C] §1.2. Nota: en las capturas la ventana nunca bajó de ≈1413 px de ancho, así que la versión "1366" real es aún más ancha que la pantalla [Captura] `capturas/actual/1366/*`.

| Tabla | Página | Columnas visibles en Simple (total) | Ancho Simple (est.) | Scroll 1366 / 1920 | Captura |
|---|---|---|---|---|---|
| `crafting` | Buy › Crafting | **25** (37) | **≈2985 px** | sí / **sí** | [crafting](capturas/actual/1920-oscuro/buy_crafting.webp) |
| `market` | Explore › Market | 18 (28) | ≈2170 px | sí / **sí** | [market](capturas/actual/1920-oscuro/explore_market.webp) |
| `shuffle` | Buy › Crafting Shuffle | 15 (21) | ≈1995 px | sí / **sí** | [shuffle](capturas/actual/1920-oscuro/buy_shuffle.webp) |
| `my_flips` | Results › My flips | 17 (23) | ≈1855 px | sí / **sí** | [my flips](capturas/actual/1920-oscuro/results_myflips.webp) |
| `my_selling` | My auctions › Selling results | 16 (21) | ≈1827 px | sí / **sí** | — |
| `watchlist` | Buy › Watchlist | 12 (14) | ≈1515 px | sí / no | [watchlist](capturas/actual/1920-oscuro/buy_watchlist.webp) |
| `flips` | Buy › Flips | 11 (23; 10 Pro) | ≈1482 px (Pro ≈2209) | sí / no (Pro sí/sí) | [flips](capturas/actual/1920-oscuro/buy_flips.webp), [Pro](capturas/actual/pro/pro_buy_flips.webp) |
| `pf_holdings` | Sell › In your bags | 12 (13) | ≈1345 px | sí / no | [bags](capturas/actual/1920-oscuro/sell_bags.webp) |
| `pf_shopping` | Buy › Buy list | 10 (10) | ≈1135 px | sí / no | [buy list](capturas/actual/1920-oscuro/buy_list.webp) |
| `my_listed` | Sell › My auctions | 9 (24; 11 Pro) | ≈1102 px (Pro ≈2399) | límite / no | [auctions](capturas/actual/1920-oscuro/sell_auctions.webp), [Pro](capturas/actual/pro/pro_sell_auctions.webp) |
| `today_actions` | Today | 6 (7) | ≈910 px | no / no | [today](capturas/actual/1920-oscuro/today_today.webp) |
| `sell_queue` | Sell › Sell queue | 6 (7) | ≈646 px | no / no | [queue](capturas/actual/1920-oscuro/sell_queue.webp) |

Inventario completo de las 35 filas (incluidas las tablas de Gold, de la ficha, de In-game scans y de Database): [Especialista C] §1.2. Conclusión: hay scroll horizontal en al menos **12 tablas a 1366** y **7 a 1920** [Especialista C] §0 (UX-024).

**Comportamientos comunes con problema** [Especialista C] §1.1:
- Dos paradigmas de selección múltiple: `ExtendedSelection` en 4 tablas y casillas `check` en Buy list.
- El color de estado tiñe **la fila entera**, incluido el nombre del ítem (`set_style`) (UX-031).
- Ninguna tabla declara un orden visible salvo excepciones; Flips ordena por un `flip_score` invisible e irrecuperable (UX-038).
- Al refrescar, `set_rows` reinicia el modelo y se pierden selección y scroll salvo en las tablas que pasan `keep` [Código] `widgets.py:243-248` (UX-015).

---

## 3. Simple frente a Pro

Mecanismo [Código]: `prefs["pro_columns"]` global, `False` por defecto (`prefs.py:41`); `set_pro_view` muestra u oculta las columnas `pro=True` y los widgets `pro_only` (`widgets.py:62-74`). El interruptor está en 4 sitios: barra de Flips, cabecera de My auctions, Settings › Window › Tables y el menú de las tablas con columnas Pro.

| Problema | Evidencia | UX |
|---|---|---|
| El rótulo "Pro columns (every table)" afecta a 3 tablas de 52; en Crafting, Market, Shuffle o Watchlist no cambia nada. | [Código] `widgets.py:481` | UX-020 |
| Oculta algo que no son columnas: las 8 tarjetas de la ficha (`pro_only`), y la ficha no tiene interruptor. | [Código] `page_item.py:198-201`; [Captura] `item_earthroot_0_sell` frente a [Pro](capturas/actual/pro/pro_item_earthroot_0_sell.webp) | UX-020 |
| Es todo o nada: no se puede activar solo "Bad case". | [Código] `widgets.py:466` | UX-020 |
| En Flips esconde lo esencial para decidir (Confidence, Return, Bad case, Exit) mientras los filtros actúan sobre Confidence y el Budget picker sobre Exit. | [Código] `page_lists.py:40-47, 84-98, 226-232`; [Captura] `buy_flips` | UX-004, UX-020 |
| En My auctions muestra "Sells in 24 h" y esconde "Sells in time left", más relevante para una subasta ya puesta. | [Especialista C] §1.3.2 | UX-020 |

**Propuesta** [Especialista C] §2.1 → UX-020: renombrar a **"Analyst columns"** / vista **"Simple | Analyst"** en un sitio fijo; aplicar `pro=True` a todas las tablas anchas; permitir activar columnas Analyst una a una; Confidence y Worst case siempre visibles en Simple.

---

## 4. Vocabulario de columnas

El mismo concepto recibe hasta 7 nombres, y la misma palabra designa conceptos distintos [Especialista C] §2.2 (C-05 → UX-041).

| Concepto | Nombres actuales | Nombre único propuesto |
|---|---|---|
| Precio unitario más bajo publicado | Lowest now, Lowest price, Lowest listed, Lowest of others, Cheapest other then, Buy now | `Lowest now` (`Lowest of others` si excluye lo propio) |
| Mediana de ventas | Sale P50, Median sale, Usual sale price; "Usual price" = mediana de mínimos (otro concepto) | `Median sale`; `Usual lowest` para la mediana de mínimos |
| Beneficio / coste | Return, Margin (Crafting), Margin %, Profitability | `Return` (es un ROI) |
| Beneficio | Net profit, Profit, Profit / loss, Result, Net, Net gold | `Net profit` (esperado) / `Profit / loss` (realizado) |
| "Result" | Estado textual en unas tablas, dinero en otras | `Status` (texto) / `Profit / loss` o `Cash flow` (dinero) |
| Cantidad | Units, Quantity, Buy units, Listed | `Units` |
| Precio unitario | Unit price, Price / unit, My price / unit, Buyout / unit, Paid / unit, Price, Average each | `Unit price` con prefijo de rol (`My`, `Paid`) |
| Probabilidad de venta | Sells in time, Sells in 8 h, Sells in 24 h, Chance, Chance at suggested | `Sells in N h` / `Sells in time` |
| Máximo a pagar | Pay at most, Most to pay, Broker Buy limit; "Max price" = precio de venta máximo (otro concepto) | `Max buy` frente a `Max sell price` |

Duplicados dentro de una tabla: Market muestra "Lowest price" y "Lowest now", e "Item + modifier" y "Modifier" [Especialista C] §2.2.

En Today, "Price" significa precio a publicar, máximo a pagar o precio actual según la fila, y "Expected gold" mezcla valor bruto del stack y beneficio neto; la lista se ordena por esa columna [Código] `page_home.py:22-59`; [Captura] `today_today` (C-02 → UX-011). Propuesta: `Price / unit` y `Gain` (beneficio incremental o vacío con "not estimated"), con secciones separadas para Sell y Buy, como en [B · Today](maquetas/png/B_main.webp) ("Gain after cut").

---

## 5. Unidades, decimales y signos

[Especialista C] §2.3 (C-06, C-07, C-22 → UX-039):

| Tipo | Hoy | Problema | Regla propuesta |
|---|---|---|---|
| Dinero unitario | `1,234g 05s 07c` | — | Se conserva |
| Dinero total | `12,345g 67s 89c` | Silver y copper son ruido en miles de oro | `12,345g`, valor completo en tooltip |
| Cambio / beneficio | `-1g…` sin "+" ni color de celda | Signo y tono poco visibles | `+1,234g` / `−1,234g` (U+2212) y color en la **celda** |
| Probabilidad | `83%`; 0,996 → "100%" | Exagera certeza; [Captura] `buy_flips` "Sells in time 100%", `item_earthroot_0_sell` "0%" | Tope `>99%` / `<1%` |
| ROI | 0 decimales en tablas, 1 en tarjetas | Inconsistente | 0 en tablas; 1 en tarjetas si \|x\| < 10 % |
| Ritmo | `0.0` si 0 < v < 0,05 | "Sales / hour 0.0" frente a "0" | Por debajo de 1/h, `0.8/day` |
| Días | `12.35`; "no sales" como texto | Sobreprecisión | 1 decimal < 10, entero ≥ 10; "—" con tooltip |
| Duración | `1h 01m`, `2.3 days` bajo "Exit (h)" | Cabecera contradice la unidad | Cabecera `Exit`; `45 min` / `6 h` / `1.5 d` |
| Fecha | `2026-12-20 14:30` en 70-76 px | Se trunca | `Dec 20 14:30`; relativa ("3 h ago") en frescura |
| Booleano `dot` | ● verde/rojo | Solo color | `✓` / `–` con color |

**Unidad frente a stack:** bien separado casi siempre (`Buyout / unit` frente a `Buyout (stack)`), salvo en Today. Regla: todo título monetario dice `/ unit` o `(stack)` cuando no es evidente. Otras incoherencias de captura: "1 units" en la ficha de Earthroot [Captura] `item_earthroot_0_sell` (UX-021).

**Truncado por ancho:** el ancho se deriva del título y no del contenido, por eso se truncan fechas y cabeceras ("ance of pro", "Bought at resale") [Especialista C] C-11; [Captura] `buy_flips` (UX-024).

---

## 6. Incertidumbre y riesgo

Hay **seis lenguajes** distintos para la incertidumbre: letra A/B/C ("Confidence"), "Interval" como texto, "Profit at 80 %", "Chance of profit", "Bad case (CVaR)" y "Recent support" con códigos internos (`supported`, `low_volume`…) [Especialista C] §2.5; [Captura] `buy_flips` muestra "supported" crudo (UX-025). Ninguno es visual.

Problemas con consecuencia económica:
- Las filas bloqueadas ("Skip", near misses) muestran beneficio y probabilidad como válidos, y en Pro el "Bad case" puede ser positivo [Código] `page_lists.py:60-100`, según UX-004 (el CVaR positivo es ECO-01). (La captura de near misses no se obtuvo: el script capturó por error la pestaña "Between auction houses".)
- "Not yet made" y "Holdings worth" se pintan en verde, como oro ganado [Captura] `sell_bags` (UX-023, UX-005).

Propuesta [Especialista C] §2.5:
- Un **chip de confianza** de 1 carácter (A/B/C) con fondo neutro; en C, fila en texto atenuado y "~" delante del valor principal.
- Intervalos ("12g 40s (11g–14g)") solo en el panel de detalle, nunca en columna.
- Filas bloqueadas con "—" y tooltip "Not valid: <reason>"; columna `Worst case` visible en Simple.
- Valoraciones teóricas como `Paper value`, en color neutro.

Ver cómo lo resuelve la alternativa B: [B · flip bloqueado](maquetas/png/B_blocked.webp), [B · Positions](maquetas/png/B_positions.webp) ("Target status: ✕ no sales at target").

---

## 7. Gráficos

[Especialista C] §2.6:

| Gráfico | Lo que funciona | Problema | Propuesta | UX |
|---|---|---|---|---|
| Precio del ítem (`widgets.py:722-900`) | Líneas + barras de unidades, eventos, tooltip | Leyenda sobre el área de dibujo; en tema claro barras 1,76:1 y línea dorada 2,76:1 (WCAG 1.4.11 pide 3:1); **no hay banda "usual" ni marca del precio recomendado** | Banda usual + línea del recomendado; tokens contrastados | UX-043, UX-030 |
| Gold (`goldcharts.py`) | Earned azul / Spent naranja (evita rojo/verde); barras horizontales para desglose | En tema claro, 6 de 8 colores de serie < 3:1 | Paleta categórica contrastada | UX-030 |
| Heatmap (Analysis §6) | — | Verde = caro, rojo = barato: semántica ambigua y mala para deuteranopía; texto 2,47–4,10:1 | Divergente azul ↔ naranja, alfa ≤ 120, texto siempre `--text` | UX-031 |
| Tablas HTML (App accuracy, Promised vs achieved) | — | No se ordenan ni exportan; colores fijos | `DataTable` si > 5 filas | UX-043 |
| Anomalías | Flecha ▲▼ en Trend | −60 % se ve igual que −16 % | Marca "!" si \|Now vs usual\| > 2σ (Market, Watchlist) | UX-043 |

Capturas de referencia: [Price chart](capturas/actual/1920-oscuro/item_earthroot_1_price.webp), [Analysis](capturas/actual/1920-oscuro/item_earthroot_3_analysis.webp), [Gold](capturas/actual/1920-oscuro/results_gold.webp) y en tema claro [Price chart claro](capturas/actual/1920-claro/item_earthroot_1_price.webp), [Gold claro](capturas/actual/1920-claro/results_gold.webp).

**Tabla o gráfico:** la app acierta al usar tablas para decidir y gráficos para el contexto de precio. No se recomienda añadir gráficos a las listas de decisión; sí sparklines opcionales de tendencia en Market y Watchlist como mejora posterior [Hipótesis de diseño].

---

## 8. Política común de tablas (propuesta)

De [Especialista C] §3; es la referencia para UX-024, UX-020, UX-031, UX-038 y UX-039.

1. **Tres capas de columnas:** *Essential* (Simple, ≤ 10 columnas, cabe en ≈1095 px), *Secondary* (ocultas, activables una a una) y *Analyst* (`pro=True`, con la vista Analyst o una a una).
2. **Orden canónico de izquierda a derecha:** decisión/estado → Item → valor (`Net profit` / `Gain`) → eficiencia (`Return`) → probabilidad/tiempo → confianza → términos de la acción (precio, unidades) → contexto (personaje, casa) → explicación (`Why`, última y estirable).
3. **Alineación:** números a la derecha, texto a la izquierda, iconos centrados; la cabecera, como su contenido.
4. **Anchos por tipo de dato**, no por título (dinero unitario 110, fecha 104, % 64, decisión 120, ítem 200-240 px); título ajustado con tooltip.
5. **Color de celda, no de fila:** solo la celda que motiva el tono; el nombre del ítem siempre en color normal.
6. **Nunca solo color:** todo tono lleva signo, icono o palabra.
7. **Orden por defecto visible**; si es un score interno, columna `Rank` y opción "Recommended order".
8. **Barra de filtros común:** `[Search…] [chips de filtro] ··· [N of M items] [Simple|Analyst]`; búsqueda en vivo; "Only profitable" siempre casilla.
9. **Selección múltiple** `ExtendedSelection` donde haya acciones en lote, con barra contextual ("3 selected · Add to buy list"); casillas solo donde la selección persiste.
10. **Menú de fila común:** Open item sheet · Order book · (acciones de la página) · Watch · — · Copy name · Export.
11. **Estados:** Loading (se mantienen las filas, "Updating…"), Empty (por qué + qué hacer), **Stale** (banda `[!] Data 3 h old` y valores atenuados; UX-009), Unavailable ("—", nunca 0).
12. **Exportación:** se conserva; Decision sin icono.

**Vistas guardadas con nombre:** no ahora. Valor moderado para el analista, coste M-L y riesgo en la lógica de columnas. Basta con los dos perfiles fijos (Simple / Analyst), columnas Analyst una a una y "Reset this table" [Especialista C] §3.1.

### Simple propuesto para las tablas principales

| Tabla | Columnas Essential propuestas | Ancho est. |
|---|---|---|
| Flips | Decision · Item · Net profit · Return · Sells in time · Exit · Confidence · Pay at most · Buy units · Resell at · Support | ≈1050 px |
| My auctions › Listed | Decision · Item · Units · My price · Lowest of others · vs lowest (%) · Suggested price · Sells in time left · When to sell · Character | — |
| Market | Esenciales: Item + modifier · Lowest now · Now vs usual · Sales / hour · Sells in 8 h · Max price · Confidence (C propone 9 visibles en Simple) | ≈1000 px |
| Crafting | Known · Recipe · Profit · Return · Chance of profit · Sells in (days) · Material cost · AH value · Buy mats · Confidence | — |
| My flips | Item · Bought · Status · Cost · Sales (after cut) · Profit / loss · Return · Left · Stock value · If stock sells | — |
| Today | Decision · Item · Units · Why · Price / unit · Gain (por secciones) | — |

Fuente: [Especialista C] §1.3.

---

## 9. Correspondencia con el backlog

| Hallazgo C | UX | Hallazgo C | UX |
|---|---|---|---|
| C-01 riesgo oculto en Flips Simple | UX-004, UX-020 | C-12 tarjetas y ventana no caben | UX-016 |
| C-02 "Expected gold" no comparable | UX-011 | C-13 seis vocabularios de iconos | UX-031 |
| C-03 "Pro columns" no cumple | UX-020 | C-14 orden por defecto invisible | UX-038 |
| C-04 tablas demasiado anchas | UX-024, UX-037, UX-016 | C-15 códigos de "Recent support" | UX-025 |
| C-05 vocabulario de columnas | UX-041 | C-16 destructivas sin confirmar | UX-018 |
| C-06 % que exageran certeza | UX-039, UX-004 | C-17 dato viejo no llega a tablas | UX-009 |
| C-07 unidades y precisión | UX-039 | C-18 tono de fila completa | UX-031 |
| C-08 contraste del tema claro | UX-030 | C-19 primarios sin regla | UX-043 |
| C-09 semántica de color cruzada | UX-031 | C-20 feedback en el contador | UX-043 |
| C-10 colores fuera del tema | UX-043 | C-21 gráficos sin referencia "usual" | UX-043 |
| C-11 ancho derivado del título | UX-024 | C-22 seis formatos de incertidumbre | UX-039 |
