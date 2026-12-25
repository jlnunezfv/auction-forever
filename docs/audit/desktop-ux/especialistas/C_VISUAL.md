# C — Diseño visual y visualización de datos (app de escritorio Auction Forever 2.0)

Especialista C · 2026-12-20 · repo `/home/user/auction-forever` @ `e010d83` · rutas GUI relativas a `downloader/auction_forever/gui/`.

Convención de evidencia: **[Código]** = verificado en código, **[Captura]** = verificado en captura (no había ninguna en `/home/user/uxaudit/shots/` durante el trabajo, así que no hay ninguna afirmación de este tipo), **[Hipótesis]** = inferencia no observada. Los anchos en píxeles son **estimaciones**: aplican la fórmula real de `widgets.py:385` (`max(70, ancho_título + 34)` cuando la columna no fija `width`) con unos 7 px por carácter en Segoe UI de 10 pt. Ningún ancho se ha medido en pantalla. Los contrastes WCAG **sí están calculados** con la fórmula de luminancia relativa de WCAG 2.x sobre los hex de `theme.py` (script en `/tmp/cvis/contrast.py`).

---

## ALERTA

**No hay ningún P0 confirmado de pérdida directa de oro atribuible a la capa visual.** Hay dos riesgos cercanos que tratar primero. Los dos son P1 porque pueden llevar a decidir mal:

1. **C-01: Flips en vista Simple (la vista por defecto) enseña "Buy" + "Net profit" sin ningún indicador de riesgo.** Confidence, Return, Bad case (CVaR) y Exit (h) son columnas Pro-only (`page_lists.py:84-98`). Además, el filtro de la cabecera trabaja sobre Confidence (`page_lists.py:40-47`) y el Budget picker sobre Exit (h) (`page_lists.py:226-232`), dos columnas que el usuario no ve. **[Código]**
2. **C-02: En Today, una sola columna "Expected gold" mezcla magnitudes que no son comparables**: el valor bruto de un stock en bolsas (Sell), el beneficio neto de un flip (Buy) y el oro esperado si se repostea (Repost). La lista se ordena por esa columna (`page_home.py:22-59`, orden en `:59`). **[Código]** Se detalla también en "Posibles problemas económicos".

---

## 0. Resumen ejecutivo

La base técnica de las tablas es buena y hay que conservarla:
- un único `DataTable` con persistencia de anchos, orden y columnas ocultas, y menú de cabecera con columnas, restablecer y exportar;
- exportación numérica, con el oro en una columna aparte;
- estado vacío con explicación;
- alineación a la derecha de las columnas numéricas;
- formato de dinero `1,234g 05s 07c` con silver y copper siempre de 2 dígitos, que alinea bien a la derecha;
- tooltips de cabecera en casi todas las columnas analíticas.

Los problemas tienen **cinco causas raíz**:

1. **Simple/Pro está a medio implantar y mal nombrado.** Solo 3 tablas de 52 tienen columnas Pro, más la fila de tarjetas de la ficha de ítem. El interruptor se llama "Pro columns (every table)", pero oculta tarjetas, y no está en las páginas más anchas: Crafting tiene 25 columnas visibles, Market 18, Shuffle 15 y My flips 17 (C-03, C-04).
2. **No hay vocabulario de columnas.** El mismo concepto recibe hasta 7 nombres distintos y la misma palabra ("Result", "Margin", "Net") designa conceptos distintos (C-05).
3. **No hay política de formato numérico.** Las probabilidades llegan a "100%", "Sales / hour" muestra "0.0", "Days of stock" lleva 2 decimales, la cabecera "Exit (h)" convive con valores como "2.3 days", el ROI aparece con 0 o 1 decimal según el sitio y los negativos no tienen signo positivo ni color de celda (C-06, C-07).
4. **El color carece de semántica estable.** El naranja significa a la vez riesgo, cancelación, auction propia, "slow", sell-through < 50 % y "push failed". El verde significa "auction nueva" en el navegador de auctions. Algunos colores están hardcodeados fuera del tema, y el tema claro suspende WCAG en selección, en el botón primario y en el acento como texto: 2,76:1 (C-08, C-09, C-10).
5. **La densidad no se adapta a 1366 px.** El ancho de columna se deriva del título y no del contenido, lo que trunca las fechas. Hay scroll horizontal en al menos 12 tablas a 1366 px y en 7 a 1920 px. Las tarjetas grandes se comen la altura y la ventana por defecto (1400×860) es mayor que una pantalla de 1366×768 (C-11, C-12, C-13).

Propongo una **política común de tablas** (§3) y un **sistema visual con tokens** contrastados para el tema claro y el oscuro (§5), coherente con el `Style.lua` de los addons.

---

## 1. Inventario de tablas

### 1.1 Comportamiento común (todas las `DataTable`, `widgets.py:286-650`) [Código]

| Aspecto | Comportamiento actual |
|---|---|
| Ordenación | Clic en cabecera, ordenación en cliente sobre el valor bruto; los vacíos van siempre al final (`:241-249`). Sin orden inicial salvo que se pase `sort=` (`:327`). El Auction browser ordena en servidor (`server_sort`). |
| Selección | Una fila por defecto (`SingleSelection`). Multiselección solo en `crafting`, `flip_picks`, `sell_queue` y `stored_downloads`. El Buy list usa en su lugar una columna de casillas (`check`): **dos paradigmas** de selección múltiple. |
| Menú de cabecera | Columns (lista ordenada como se ve; las Pro aparecen deshabilitadas como "X (Pro)" en vista Simple), Default columns, Default column order, "Pro columns (every table)" (solo si la tabla tiene Pro) y Export (`:456-487`). |
| Menú de fila | Acciones de la página + "Pro columns" + Export (`:615-630`). |
| Tooltips | Cabecera: `Col.tip`. Celda: solo texto de más de 25 caracteres (`:193`) y columnas `dot`. |
| Persistencia | `prefs.column_widths`, `column_order`, `hidden_columns` por clave de tabla y `pro_columns` global (`prefs.py:41`, por defecto `False` = Simple). |
| Exportación | CSV/XLSX con las columnas visibles en el orden mostrado. El dinero se exporta en oro numérico con el sufijo "(gold)" y los porcentajes como fracción (`export.py:15-36`). **Bien diseñado.** |
| Vacío | Texto superpuesto en el viewport (`set_empty`). |
| Densidad | Fila de 26 px, zebra (`alt`), rejilla completa (`gridline-color`), cabecera en negrita con padding 5/6. |
| Activación | Doble clic o Enter. Ctrl+E exporta la tabla principal. |
| Colores de fila | `set_style(row -> (bg, fg))` colorea **toda la fila**, incluido el nombre del ítem. |

### 1.2 Inventario por tabla [Código; anchos = estimación]

Leyenda: **T** = columnas totales, **S** = visibles en Simple por defecto, **P** = Pro-only, **H** = ocultas por defecto, **px S/P** = ancho estimado de las columnas visibles. Scroll horizontal a 1366 / 1920: ancho útil estimado ≈ 1095 px / 1650 px (ventana − sidebar 210 − márgenes de página 40 − marco y scrollbar ≈ 20; estimación).

| # | Tabla (clave) | Página | T | S | P | H | px S / P | Orden por defecto | Filtros / búsqueda | Multi / bulk | Estilo de fila | Scroll 1366 / 1920 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `today_actions` | Today | 7 | 6 | 0 | 1 | 910 | Calculado (`ACTION_ORDER`, luego −gold) sin indicador | — | No; botón "Add the Sell rows to the sell queue" | — | no / no |
| 2 | `today_days` | Today | 5 | 5 | 0 | 0 | 570 | — | — | — | — | no / no |
| 3 | `flips` | Buy › Flips | 23 | 11 | 10 | 5 | 1482 / 2209 | SQL `flip_ok DESC, flip_score DESC` (score invisible) | Confidence A/B/C, near misses | No | Picked = amarillo; Skip = muted | **sí** / no (Pro: sí/sí) |
| 4 | `flip_picks` | Buy › Flips (budget) | 13 | 11 | 0 | 2 | 1282 | flipbudget | Budget, Flip time | Extended; Add selected / Add all | — | sí / no |
| 5 | `vendor_flips` | Buy › Flips › Vendor | 6 | 5 | 0 | 1 | 640 | SQL `vendor_profit DESC` | — | — | — | no / no |
| 6 | `spreads` | Buy › Flips › Between AH | 11 | 10 | 0 | 1 | 1225 | SQL | — | — | — | sí / no |
| 7 | `my_flips` | Results › My flips | 23 | 17 | 1 | 5 | 1855 / 1994 | — | (periodo en tarjetas) | — | verde/rojo de fila completa | **sí / sí** |
| 8 | `watchlist` | Buy › Watchlist | 14 | 12 | 0 | 2 | 1515 | — | — | — (3 botones de fila) | verde = alerta | sí / no |
| 9 | `crafting` | Buy › Crafting | **37** | **25** | 0 | 12 | **2985** | — | Profession, Known, Only profitable (combo), búsqueda, coste min/max, profit min | Extended | verde/naranja/muted texto | **sí / sí** |
| 10 | `crafting_reagents` | Crafting detalle | 15 | 13 | 0 | 2 | ~1500 | — | — | — | — | sí / no |
| 11 | `craft_list` | Crafting lista | 7 | 6 | 0 | 1 | 712 | — | — | — | — | no / no |
| 12 | `craft_list_reagents` | Crafting lista | 18 | 16 | 0 | 2 | ~1900 | — | — | — | — | sí / sí |
| 13 | `shuffle` | Buy › Crafting Shuffle | 21 | 15 | 0 | 6 | 1995 | — | 2 combos, Only disenchantable, Only profitable (checkbox), búsqueda | — | verde/naranja/muted | **sí / sí** |
| 14 | `shuffle_reagents` | Shuffle detalle | 11 | 9 | 0 | 2 | 1034 | — | — | — | — | (en splitter) sí / no |
| 15 | `shuffle_materials` | Shuffle detalle | 11 | 10 | 0 | 1 | 1198 | — | — | — | — | sí / no |
| 16 | `my_listed` | Sell › My auctions | 24 | 9 | 11 | 4 | 1102 / 2399 | — | — | — | tono rojo/ámbar/verde de fila completa | límite / no (Pro: sí/sí) |
| 17 | `my_ended` | My auctions › Ended | 9 | 8 | 0 | 1 | 927 | — | — | — | — | no / no |
| 18 | `my_history` | My auctions › History | 12 | 11 | 0 | 1 | 1214 | — | — | — | naranja si sell-through < 50 % | sí / no |
| 19 | `my_selling` | My auctions › Selling results | 21 | 16 | 0 | 5 | 1827 | — | — | — | verde/rojo/naranja | **sí / sí** |
| 20 | `pf_holdings` | Sell › In your bags | 13 | 12 | 0 | 1 | 1345 | — | Personaje (combo) | — | — | sí / no |
| 21 | `pf_shopping` | Buy › Buy list | 10 | 10 | 0 | 0 | 1135 | — | Personaje | Casillas `check` | verde = a la venta / muted | sí / no |
| 22 | `pf_buys` | Buy list › Purchases | 6 | 6 | 0 | 0 | 632 | — | — | — | — | no / no |
| 23 | `pf_days` / `pf_items` / `pf_paper` | Results › Profit | 5 / 7 / 10 | 5 / 6 / 10 | 0 | 0-1 | 580 / 770 / 1178 | — | periodo | — | — | no / no / sí |
| 24 | `sell_queue` | Sell › Sell queue | 7 | 6 | 0 | 1 | 646 | posición | — | Extended; Remove selected, Clear | — | no / no |
| 25 | `market` | Explore › Market | 28 | 18 | 0 | 10 | ~2170 | `total_value` desc | Filtro por nombre + botón, "One row per modifier" | — | — | **sí / sí** |
| 26 | `home_factions` / `home_sellers` | Market › Overview | 6 / 5 | 6 / 5 | 0 | 0 | 734 / 682 | — | — | — | — | no / no |
| 27 | `auctions` | Explore › Auction browser | 14 | 11 | 0 | 3 | ~1270 + panel de detalle | `auction_id` asc (servidor) | 3 campos de ID/nombre, resultado | — | verde = nueva… | **sí / sí** (con panel) |
| 28 | `scans_*` | Auction browser (descargas) | 8-10 | 8-9 | 0 | 0-1 | ~900 | `taken_at` desc | — | — | — | no / no |
| 29 | `book_at` | Diálogo "book at that time" | 11 | 11 | 0 | 0 | 1320 | — | — | — | auction propia resaltada | diálogo |
| 30 | `book`, `assistant2`, `sell_curve`, `compare`, `stats` | Ficha de ítem (pestañas) | 11 / 8 / 4 / 2+n / 3 | 10 / 8 / 4 / n / 3 | 0 | 0-1 | 1154 / 1184 / 496 / – / 760 | — | — | — | — | límite / no |
| 31 | `analysis_*` (6 tablas) | Ficha › Analysis | 3-10 | todas | 0 | 0 | hasta 1379 | — | — | — | — | `analysis_horizons` sí / no |
| 32 | `gold_sources`, `gold_chars`, `gold_sold`, `gold_bought`, `gold_zones`, `gold_days`, `gold_ledger` | Results › Gold | 8 / 13 / 8 / 8 / 5 / 8 / 9 | todas (salvo ID) | 0 | 0-1 | 1094 / 1418 / ~880×2 lado a lado / 663 / 910 / 1180 | — | personaje, fuente, periodo | — | — | sold/bought lado a lado: **sí / sí** |
| 33 | `ingame_scans` / `ingame_auctions` | Data › In-game scans | 15 / 14 | 13 / 12 | 0 | 2 | 1496 / 1468 | — | filtro de texto + combo | — | — | sí / no |
| 34 | `progress` | Data › Downloads | 11 | 11 | 0 | 0 | 1274 | orden | — | — | — | sí / no |
| 35 | `stored_downloads` | Data › Database | 15 | 14 | 0 | 1 | ~1500 | `taken_at` desc | — | Extended (borrar) | — | sí / no |
| — | Tablas HTML en `QLabel` | App accuracy (`page_checks.py:64-77`), Selling results (`page_myauctions.py:280-305`) | — | — | — | — | — | — | sin ordenar, filtrar ni exportar | — | colores hardcodeados | — |
| — | `QTableWidget` heatmap | Ficha › Analysis §6 (`item_analysis.py:197`) | 24 | | | | ~980 | — | — | — | verde/rojo alfa | límite / no |

**Total:** 52 instancias de `DataTable`, más 2 `QTableWidget` (heatmap y vista previa de Settings pricing) y varias tablas HTML. **Solo 3 tablas (`flips`, `my_listed`, `my_flips`) usan `pro=True`.** [Código: `grep pro=True`]

### 1.3 Análisis de las tablas principales

Para cada tabla: E = esencial, S = secundaria, A = solo analítica. "Quitar de la vista por defecto" significa ocultar por defecto o pasar a Pro.

#### 1.3.1 Flips (`flips`, `page_lists.py:60-100`)
Orden actual de las 23 columnas: Decision · [Item ID] · Item · [Modifier] · Buy units · Pay at most · Cost · Resell at · Sells in time · Net profit · Recent support · Bought at resale · *Recent sales at* · *Return* · *Bad case* · *Exit (h)* · *Signal (z)* · [*Fair value*] · [*Half-life*] · [*Stake*] · *Sales / hour* · *Confidence* · Why not. (Cursiva = Pro; [] = oculta.)
- **E:** Decision, Item, Pay at most, Buy units, Resell at, Net profit, Return, Sells in time, Confidence, Exit (h).
- **S:** Cost, Recent support (como icono o palabra corta), Bought at resale, Why not (solo con near misses).
- **A:** Recent sales at, Bad case, Signal (z), Fair value, Half-life, Stake, Sales / hour.
- **Problemas:**
  - El riesgo y la confianza quedan ocultos en Simple (C-01).
  - "Recent support" muestra códigos internos `supported` / `low_volume` / `low_activity` / `stale` (`flipsupport.py:52`, renderizado como texto bruto en `widgets.py:cell_text`) [Código].
  - "Exit (h)" muestra `1h 01m` o `2.3 days` (`fmt.duration`), lo que contradice la unidad de la cabecera.
  - "Why not" (260 px) ocupa espacio también cuando el usuario no ha activado near misses y la columna está vacía.
  - El ranking por defecto (`flip_score`) no se ve en ninguna columna, no tiene indicador de orden y **no se puede recuperar** tras pulsar otra cabecera (C-14).
- **Orden óptimo propuesto (Simple, 11 columnas):** Decision · Item · Net profit · Return · Sells in time · Exit · Confidence · Pay at most · Buy units · Resell at · Support (icono). Cost y Bought at resale pasan a S (ocultas por defecto) y Why not se muestra solo con near misses activado. Estimación: ~1050 px, cabe a 1366.
- **Formato:** Return con signo y 0 decimales ("+18%"). Sells in time en "83%" con tope ">99%". Exit en horas compactas ("6 h", "1.5 d") con la cabecera "Exit". Confidence como letra con tooltip.

#### 1.3.2 My auctions › Listed now (`my_listed`, `page_myauctions.py:60-100`)
- La vista Simple (9 columnas) es razonable: Decision, Item, Character, Units, My price / unit, Lowest of others, Sells in 24 h, Suggested price, When to sell.
- **Problema:** "Sells in time left" (Pro) es más relevante para decidir que "Sells in 24 h" en una auction ya puesta. "vs lowest" (Pro) es texto y no un número, así que no ordena por diferencia. "Expected gold" está en Pro pero aparece en la tarjeta. La fila completa se tiñe de rojo, ámbar o verde.
- **Orden propuesto:** Decision · Item · Units · My price · Lowest of others · vs lowest (%, con signo) · Suggested price · Sells in time left · When to sell · Character. "Sells in 24 h" pasa a Pro.

#### 1.3.3 Market (`market`, `page_market.py:29-40` + `fmt.KPI_FIELDS`)
- Muestra 18 columnas sin ninguna Pro. "Item ID" está visible (70 px de nada para el jugador).
- **Duplicado:** aparecen a la vez "Lowest price" (`min_price`) y "Lowest now" (`min_price_now`), que son el mismo concepto en la misma tabla [Código].
- "Item + modifier" y "Modifier" se muestran juntas (otro duplicado).
- **E:** Item + modifier, Lowest now, Now vs usual, Sales / hour, Sells in 8 h, Max price, Confidence.
- **S:** Units, Auctions, Days of stock, Sale P50, Trend.
- **A:** Total value, Units below max, Min price, P25/P75/P90, Cancelled, Best hours, Time to sell, Sample.
- **Propuesta:** 9 columnas en Simple (~1000 px) y el resto en Pro. El orden por defecto por "Total value" favorece los ítems caros y abundantes, no los que interesan para operar; pero es una vista de exploración y es aceptable.

#### 1.3.4 Crafting (`crafting`, `page_crafting.py:134-206`)
- Es la tabla más ancha de la app: **25 columnas visibles, ~2985 px estimados**, que obligan a 2-3 pantallas de scroll horizontal incluso a 1920. No tiene concepto Pro.
- Mezcla cuatro tareas distintas en una tabla:
  - rentabilidad: AH value, Material cost, Profit, Margin, Profit at 80 %, Chance of profit;
  - cuándo comprar los materiales: Mats vs usual, Buy mats;
  - tamaño de lote: Best batch, Batch profit;
  - aprender la receta: Learn from, Learn cost, Pays back after.
- "Margin" = Profit / material cost, que es un **ROI y no un margen**. Flips llama "Return" al mismo ratio (C-05).
- **Simple propuesto (10 columnas):** Known (icono + texto) · Recipe · Profit · Margin→Return · Chance of profit · Sells in (days) · Material cost · AH value · Buy mats · Confidence.
- Profession pasa a filtro (ya existe) y Batch y Learn pasan a Pro o al panel de detalle.

#### 1.3.5 My flips (`my_flips`, `page_lists.py:128-160`)
- Muestra 17 columnas visibles. Tiene bien separados el resultado realizado (Profit / loss) y la estimación (If stock sells), y eso hay que **conservarlo**.
- **Problemas:**
  - Bought, Sold, Left y Expired compiten en anchura con lo importante.
  - La fila completa se tiñe de verde o rojo; "unsold" también va en rojo, igual que una pérdida (`_mine_style`, `page_lists.py:337-340`).
  - "Result" (texto de estado) y "Profit / loss" (dinero) aparecen lado a lado, mientras que en `pf_paper` "Result" es dinero.
- **Simple propuesto (10 columnas):** Item · Bought · Status · Cost · Sales (after cut) · Profit / loss · Return · Left · Stock value · If stock sells.

#### 1.3.6 Today (`today_actions`, `page_home.py:108-135`)
- Tiene 6 columnas y cabe. **Problema semántico:** "Price" significa precio a publicar, máximo a pagar o precio actual según la fila, y "Expected gold" mezcla valor bruto y beneficio (C-02).
- **Propuesta:** dos columnas monetarias con nombre estable, "Price / unit" y "Gain", donde Gain = beneficio incremental cuando existe. Si no existe, la celda queda vacía con el tooltip "not estimated". Sell y Buy se agrupan en secciones separadas (cabeceras de grupo) en lugar de intercalarse.

---

## 2. Revisión específica

### 2.1 Vista Simple frente a columnas Pro [Código]

- **Mecanismo:**
  - `prefs["pro_columns"]` es global y vale `False` por defecto (`prefs.py:41`).
  - `set_pro_view` recorre `QApplication.allWidgets()` y oculta o muestra las columnas `pro=True` y cualquier widget con la propiedad `pro_only` (`widgets.py:62-74`).
  - Las preferencias propias del usuario sobre columnas Pro se conservan aparte (`set_column_visible`, `:441-454`). **Bien.**
- **Dónde está el control:**
  - casilla "Pro columns" en la cabecera de Opportunities (`page_lists.py:55`, dentro de la barra de filtros) y de My auctions (`page_myauctions.py:38`, junto al botón primario);
  - Settings › "Tables" (`page_settings.py:303`);
  - los menús contextuales de las tablas que tienen columnas Pro.
- **Problemas:**
  1. **Alcance real frente al rótulo.** "Pro columns (every table)" afecta a 3 tablas de 52. Crafting (25 columnas visibles), Market (18), Shuffle (15), My selling (16) y Watchlist (12) no tienen nada Pro: el usuario lo activa y no pasa nada visible en la mayoría de páginas.
  2. **Oculta algo que no son columnas.** La fila de 8 tarjetas de la ficha de ítem (Recommended, Sell in 2/8/24 h, When to sell, Buy now, Sales/hour, Flip) es `pro_only` (`page_item.py:200`). **La ficha no tiene interruptor** y sus tablas no tienen columnas Pro, así que su menú contextual tampoco ofrece la opción. Un usuario en Simple (el valor por defecto) **no puede descubrir esas tarjetas desde la ficha**.
  3. **Todo o nada.** En Simple las columnas Pro aparecen deshabilitadas en el menú, como "Bad case (Pro)" (`widgets.py:466`). No se puede añadir solo "Bad case" sin activar las 10 columnas Pro de todas las tablas.
  4. **Ubicación incoherente.** En Opportunities el interruptor está entre los filtros, en My auctions junto al primario y en el resto de páginas no existe.
  5. **Lo que se marca como Pro es discutible.** En Flips se esconden Confidence, Return y Exit, que son esenciales para decidir. En My auctions se esconde "Sells in time left" y se muestra "Sells in 24 h".
- **Recomendación:**
  - renombrarlo a **"Analyst view"** con el tooltip "Shows analyst columns and cards on every page";
  - sustituir la casilla por un control segmentado **"Simple | Analyst"** que viva siempre en el mismo sitio: la barra de contexto superior, a la derecha, junto a la búsqueda;
  - aplicar `pro=True` a todas las tablas anchas según §1.3;
  - dejar que el menú de columnas active columnas Pro una a una (cada una se guarda como preferencia del usuario).

### 2.2 Consistencia entre tablas: mismo concepto, nombres distintos [Código]

| Concepto | Nombres encontrados (archivo) | Propuesta única |
|---|---|---|
| Precio unitario más bajo publicado ahora | Lowest now (KPI, flips vendor, watchlist, shopping), Lowest price (market), Lowest listed (crafting), Lowest of others (my_listed), Cheapest other then (my_selling), Buy now (tarjeta de ficha) | **Lowest now** (y **Lowest of others** solo cuando se excluye lo propio) |
| Mediana de ventas | Sale P50 (KPI), Median sale (sellers, markets), Usual sale price (my_listed), Usual price (reagents, = mediana de mínimos diarios, **otro concepto**) | **Median sale** para p50 y **Usual lowest** para la mediana de mínimos |
| Ratio beneficio / coste | Return (flips, spreads, my flips, pf_items, picks), Margin (crafting = profit/material cost), Margin % (shuffle), Profitability (tarjeta de My flips) | **Return** (es un ROI). "Margin" solo si es profit/price. |
| Beneficio | Net profit (flips), Profit (vendor, spreads, crafting, pf_items), Profit / loss (my_flips), Result (pf_paper, today_days), Net (gold, my_selling), Net gold (my_history) | **Net profit** si es esperado; **Profit / loss** si es realizado |
| "Result" | estado textual (my_flips, my_ended, my_selling, auctions), dinero (pf_paper, today_days = cash) | **Status** para texto, **Profit / loss** o **Cash flow** para dinero |
| Cantidad | Units, Quantity (auctions browser), Buy units, Units (avg), Listed | **Units** |
| Precio unitario | Unit price, Price / unit, My price / unit, Price per unit, Buyout / unit, Paid / unit, Price (pf_buys), Average each | **Unit price** (con un prefijo de rol si hace falta: My / Paid) |
| Valor neto por horizonte | Net for all (assistant), Net for the stack (analysis), Net per unit | **Net (stack)** y **Net / unit** |
| Probabilidad de venta | Sells in time, Sells in 8 h, Sells in 24 h, Chance, Chance at suggested, Sells in time left | **Sells in N h** o **Sells in time** (consistente) |
| Tendencia | Trend 3d/14d, Trend 7 d, Now vs usual, vs usual | **Trend 3d/14d** y **Now vs usual** (con el mismo título en todas partes) |
| Fechas | Bought, When, Opened, Added, Posted, Seen, Last seen, Data time, Date and time, Mail, Ended | Verbo + "at" solo cuando hace falta; ancho fijo de fecha |
| Ítem | Item, Item + modifier, Recipe, Reagent, Disenchanting material | **Item** (con el modificador en la misma celda) |
| Máximo a pagar | Pay at most (flips), Most to pay (shopping), Max price (KPI = precio de venta máximo, **otro concepto**), Broker Buy limit | **Max buy** (compra) frente a **Max sell price** (KPI) |

**Duplicados dentro de una misma tabla:** Market tiene Lowest price + Lowest now e Item + modifier + Modifier. Flips tiene Cost = Pay at most × Buy units (derivable; puede pasar a S). [Código]

### 2.3 Decimales, negativos y unidades [Código]

| Tipo (`kind`) | Formato actual | Problema | Propuesta |
|---|---|---|---|
| `money` | `1,234g 05s 07c`; los negativos con "-" (`dashboard_data.py:90-103`) | Bueno para precios unitarios. En totales de miles de oro el silver y el copper son ruido (16-19 caracteres). Sin "+" ni color de celda. | Precios unitarios completos. Totales ≥ 1,000g: `12,345g` con el valor completo en tooltip. Cambios y beneficio con signo explícito `+1,234g` / `−1,234g` (U+2212) y color en la **celda** (texto). |
| `pct` | `83%` sin decimales | 0,996 se muestra como "100%" y 0,004 como "0%": se exagera la certeza. | Tope en ">99%" y "<1%". |
| `signed` | `+18%` | El ROI se muestra con 0 decimales en tablas y con 1 decimal en la tarjeta de Profitability (`page_lists.py:413`). | 0 decimales en tablas, 1 en tarjetas si |x| < 10 %. |
| `rate` | `0.0` cuando 0 < v < 0,05; `0` cuando v = 0 (`fmt.py:118`) | "Sales / hour 0.0" frente a "0" es confuso y los ítems lentos son indistinguibles. | Por debajo de 1/h, mostrar "/day": "0.8/day"; o columna "Sales / day". |
| `days` | `12.35`; "no sales" como texto en columna numérica (`fmt.py:121-124`) | Sobreprecisión. | 1 decimal por debajo de 10 y entero a partir de 10. "—" con tooltip "no sales". |
| `hours_dur` | `1h 01m`, `2.3 days`, `12.3s` | La cabecera "Exit (h)" contradice la unidad. | Cabecera sin unidad ("Exit") y formato `45 min` / `6 h` / `1.5 d`. |
| `trend` | `+22% ▲` con umbral ±15 % | Bien: no depende solo del color. | Conservar. |
| `time` | `2026-12-20 14:30` absoluto | Con anchos de 70-76 px se trunca a "2026-12-…" (C-11). Sin hora relativa. | `Dec 20 14:30` (12 caracteres) en tablas y relativa ("3 h ago") en columnas de frescura. |
| `num` | floats con 1 decimal | — | — |
| `dot` | ● verde o rojo | **Solo color** (Known sí/no) (C-09). | ✓ / – con color. |
| `decision` | icono + verbo | Bien (no solo color). Pero se exporta con el icono. | Exportar solo el verbo. |

**Unidad frente a stack:** está bien separado en la mayoría de sitios (`Buyout / unit` frente a `Buyout (stack)`, `Unit price` frente a `Total`). La excepción es Today: "Price" es unitario y "Expected gold" es del lote, y el título no lo indica. Market muestra "Total value", que es un valor del stock y no un precio. **Regla propuesta:** todo título monetario dice "/ unit" o "(stack)" / "(lot)" cuando no es evidente.

### 2.4 Comparación de precios, beneficio neto y ROI
- **Comparación de precios:** las comparaciones relativas (Now vs usual, Mats vs usual, vs cheapest) usan `signed` y se pueden ordenar. **Bien.** "vs lowest" en `my_listed` es texto ("Cheapest", "12% above"…) y no ordena; debería ser numérico con la palabra en el tooltip.
- **Beneficio neto:** casi siempre está claro "after the cut" en el tooltip. Pero "Profit" en Crafting es al precio de hoy y "Profit at 80 %" es el conservador: las dos versiones conviven sin jerarquía visual. Propuesta: el valor principal debe ser el conservador cuando exista, o mostrar "Profit" con una marca ⚠ cuando el conservador es ≤ 0 (hoy solo se indica con texto naranja en la fila, `page_crafting.py:487-495`).
- **ROI:** aparece con 4 nombres y en Simple Flips está oculto (C-01, C-05).

### 2.5 Incertidumbre
- Hay **seis lenguajes** para la incertidumbre: letras A/B/C ("Confidence"), "Interval" como texto (assistant), "Profit at 80 %", "Chance of profit", "Bad case (CVaR)" y "Recent support" con códigos.
- Ninguno es visual: no hay barras de intervalo ni opacidad reducida para "C".
- La propuesta es un **sistema único de confianza**: un chip de 1 carácter (A, B o C) con fondo neutro y, en grado C, texto de la fila en `--text-muted` + el icono "~" delante del valor principal.
- Los intervalos se muestran como "12g 40s (11g–14g)" solo en el detalle, nunca en columna.

### 2.6 Tendencias, anomalías, gráficos frente a tablas
- **Chart** (ficha, `widgets.py:722-900`):
  - líneas de precio con barras de unidades en un eje secundario, marcadores de eventos y tooltip de hover;
  - es correcto y sobrio;
  - **problemas:**
    - la leyenda se pinta en la zona del gráfico sin reservar espacio;
    - en el tema claro el color de barras `#9ccfa8` tiene un contraste de **1,76:1** con el fondo (WCAG 1.4.11 pide 3:1 para elementos gráficos) y la línea dorada `#c8922a` 2,76:1;
    - no hay banda de "usual" ni marca del precio recomendado, que es lo que el jugador quiere comparar.
- **Gold charts** (`goldcharts.py`):
  - Earned en azul y Spent en naranja: buena elección, evita el par rojo/verde;
  - `BarList` con barras horizontales para el desglose: es correcto;
  - **en el tema claro, 6 de 8 colores de la serie categórica quedan por debajo de 3:1** sobre blanco (2,05–2,88).
- **Heatmap** (Analysis §6, `item_analysis.py:469-478`):
  - diverge en **verde = más caro y rojo = más barato**: semántica ambigua (más caro es bueno para vender y malo para comprar) y la peor combinación para daltonismo deuteranope;
  - el texto sobre las celdas fuertes tiene un contraste de **2,47–4,10:1** (calculado sobre el color mezclado con alfa 200);
  - propuesta: escala divergente azul↔naranja, texto siempre `--text` y la intensidad limitada a un alfa de 120.
- **Anomalías:** no hay ningún marcador de anomalía en las tablas. Un `price_vs_normal` de −60 % se ve igual que uno de −16 % salvo por el número. La flecha ▲▼ solo existe en Trend. Propuesta: una marca "!" (en el idioma de marcas de §5.6) cuando |Now vs usual| supera 2σ, solo en Market y Watchlist.
- **Tablas HTML** (App accuracy, Promised vs achieved): no se pueden ordenar ni exportar y usan colores hardcodeados (C-10). Para datos con más de 5 filas deberían ser `DataTable`.

---

## 3. Política común de tablas (propuesta)

1. **Tres capas de columnas por tabla:** *Essential* (Simple, ≤ 10 columnas, debe caber en 1095 px), *Secondary* (ocultas por defecto y activables una a una) y *Analyst* (`pro=True`, se muestran con la vista Analyst y también se pueden activar una a una).
2. **Orden canónico de izquierda a derecha:** Decisión/estado → Item → **métrica de valor** (Net profit / Gain) → métrica de eficiencia (Return) → probabilidad/tiempo → confianza → términos de la acción (precio, unidades) → contexto (personaje, AH) → explicación (Why/Note, última columna, estirable).
3. **Alineación:** números, dinero, porcentajes y duraciones a la derecha; texto a la izquierda; iconos y estado centrados; cabecera alineada como su contenido (hoy siempre a la izquierda, `QHeaderView` por defecto [Hipótesis: no se fija `setDefaultAlignment`]).
4. **Anchos por contenido, no por título:** cada `kind` tiene un ancho mínimo (`money` unit 110, `money` total 100 compacto, `time` 104, `pct` 64, `signed` 64, `decision` 120, `item` 200-240) y el título se ajusta al ancho con tooltip.
5. **Color de celda, no de fila:**
   - el tono (positivo, negativo, aviso) colorea **solo la celda** que lo motiva (Profit / loss, Decision);
   - la fila completa solo cambia por estado de selección o "picked" (fondo suave);
   - el texto del ítem siempre en `--text`.
6. **Nunca solo color:** toda celda con tono lleva signo, icono o palabra (§5.6).
7. **Orden por defecto visible:** cada tabla declara `sort=` con un indicador visible. Si el ranking es un score interno, este se muestra como columna "Rank" (1, 2, 3…) y el menú ofrece "Recommended order".
8. **Filtros:** una barra de filtros con la misma anatomía en todas las tablas:
   - `[Search…] [chips de filtro] ··· [N of M items] [Simple|Analyst]`;
   - la búsqueda filtra en vivo y en cliente cuando hay menos de 5000 filas;
   - los filtros activos se muestran como chips con ×;
   - "Only profitable" es siempre una casilla.
9. **Selección múltiple:** `ExtendedSelection` en toda tabla con acciones en lote; las casillas solo cuando la selección persiste (Buy list). Barra de acciones en lote contextual: "3 selected · Add to buy list · Add to sell queue".
10. **Menú de fila mínimo y común:** Open item sheet · Order book · (acciones de la página) · Follow · — · Copy name · Export.
11. **Estados:** Loading (la tabla se queda con las filas anteriores, cabecera con spinner de texto "Updating…"), Empty (por qué + qué hacer, ya existe), Stale (banda superior `[!] Data 3 h old` + valores en `--text-muted`), Unavailable ("—" con tooltip "not estimated", nunca 0).
12. **Exportación:** se mantiene la actual y se exporta Decision sin icono.

### 3.1 Vistas guardadas / perfiles de columnas: coste frente a valor
- **Valor:** moderado para el analista experto (alternar entre "flip rápido" y "análisis"), bajo para el jugador principal. La persistencia actual por tabla (orden, anchos, ocultas) ya cubre el 80 % de la necesidad.
- **Coste:** M-L (UI de gestión, nombres, migración de prefs, pruebas de las 52 tablas) y riesgo de regresión en `_apply_order` / `set_column_visible`, que ya combinan tres fuentes de verdad (default, usuario, máscara Pro).
- **Recomendación:** **no implementar vistas con nombre ahora.** Hacer en su lugar:
  - los dos perfiles fijos (Simple / Analyst) aplicados de forma completa;
  - columnas Pro activables una a una;
  - "Reset this table" (ya existe).
- Reevaluar cuando haya evidencia de uso (por ejemplo, prefs con muchas columnas cambiadas).

---

## 4. Auditoría de consistencia visual

### 4.1 Contraste WCAG calculado (paletas de `theme.py`)

| Par | Claro | Oscuro | Veredicto |
|---|---|---|---|
| text / base | 16,13 | 12,98 | OK |
| text / window | 14,79 | 14,32 | OK |
| muted / base | 4,83 | 6,12 | OK |
| muted / window (subtítulos, estado) | **4,43** | 6,76 | Claro: falla AA por poco |
| muted / alt (filas zebra) | 4,55 | 5,68 | límite |
| green / base | 5,38 | 7,52 | OK |
| green / green_bg (banner Good, filas) | 4,54 | 5,88 | límite |
| orange / base | 5,02 | 7,44 | OK |
| orange / orange_bg (banner Notice, filas ámbar) | **4,17** | 6,20 | Claro: falla AA |
| red / base | 6,57 | 5,53 | OK |
| red / red_bg | 5,36 | 4,98 | OK |
| blue / base (links) | 5,17 | 6,68 | OK |
| **accent / base** (pestaña interna seleccionada, More ▸, (i), GroupHead) | **2,76** | 7,52 | Claro: **falla** incluso como texto grande (3:1) |
| accent / window (GroupHead 13 pt) | **2,53** | 8,30 | Claro: **falla** |
| **accent_text / accent** (**fila seleccionada**, botón Primary) | **2,76** | 8,30 | Claro: **falla** en cada fila seleccionada y en cada botón primario |
| sidebar_text / sidebar | 11,00 | 11,66 | OK |
| accent / sidebar_sel (ítem de nav seleccionado; QPushButton:checked) | **4,13** | 6,33 | Claro: falla AA |
| muted / pick_bg (flip Skip resaltado) | 3,89 | 3,31 | falla |
| border / base (bordes de inputs) | **1,37** | **1,42** | Falla 1.4.11 (3:1) para el contorno de campos |
| chart_bars / base | **1,76** | 3,12 | Claro: falla |
| series categórica / base | 2,05–5,61 (6 de 8 < 3) | 4,30–5,78 | Claro: falla |
| Hardcodeados `#2e9d4f` / `#d9822b` / `#d64545` (`page_myauctions.py:287-288`, `page_home.py:185`) | 3,47 / **2,93** / 4,38 | 4,59 / 5,45 / **3,64** | Fallan en algún tema |
| Heatmap: texto sobre celda fuerte | 3,57–4,10 | **2,47–3,34** | Falla |

**Conclusión:** el tema oscuro es sólido salvo en las celdas fuertes del heatmap y en los colores hardcodeados. El **tema claro reutiliza un dorado medio (#c8922a) como texto y como fondo de texto blanco**, y eso afecta a la selección de filas y al botón primario de todas las páginas (C-08).

### 4.2 Tipografía [Código]

Tamaños en uso:
- 8 pt: cabeceras de sección del sidebar, SyncSub, Badge, "Source";
- 9 pt: CardTitle, CardSub, vintage;
- 10 pt: base;
- 11 pt: sidebar, SyncTime, "What to do now";
- 12 pt: BlockTitle, valor de bloque, el icono de info de pricing;
- 13 pt: GroupHead, ItemDecision;
- 14 pt: AppTitle;
- 15 pt: CardValue;
- **15 px**: títulos de Analysis (`item_analysis.py:40`, la única unidad en px);
- 16 pt: PageTitle;
- 18 pt: Big.

Eso suma **10 tamaños**, varios fijados por `setStyleSheet` inline (12 archivos con `setStyleSheet`; `page_checks.py` tiene 6). No hay escala definida. "SectionTitle" se usa como `objectName` en Today y en Analysis con tamaños distintos (11 pt frente a 15 px) y sin regla en `STYLE`.

### 4.3 Espaciado y densidad [Código]
- Márgenes de página 20/16/20/12 con espaciado vertical de 10. Card con padding 14/10, espaciado 10 entre tarjetas y valor a 15 pt: cada fila de tarjetas ocupa unos 70-80 px (estimación).
- Hay tarjetas en Today (5), My auctions (6), Item (8, Pro), My flips (5), Downloads (4), Ingame (4), Gold (6) y Analysis (20).
- **Presupuesto vertical a 1366×768** (estimación):
  - área cliente ≈ 700 px;
  - barras de contexto + subnav + título + subtítulo + tarjetas + nota + pestañas + barra de estado ≈ 290 px;
  - quedan unos **400 px para la tabla, ≈ 14 filas**;
  - en Flips, el splitter fija la tabla en 430/690 del alto (`page_lists.py:188`): unas **9-10 filas** visibles a 768 px.
- La **ventana se abre a 1400×860** (`main_window.py:103`), que es mayor que 1366×768, cuando no hay geometría guardada [Código]. Que Windows la recorte o la deje fuera de pantalla es [Hipótesis].
- La rejilla completa + zebra + fondos de tono = tres capas de ruido. Para una herramienta densa basta con líneas horizontales y zebra.

### 4.4 Iconos y marcas de estado [Código]

Conviven **seis vocabularios de marcas**:
1. Sidebar: `⌂ $ + ◎ ▦ ≡ ⚙ ?` (`main_window.py:46-79`). Mezcla ASCII (`$ + ?`) y geométricos con pesos y alturas distintos; "?" significa Help en el sidebar y "Not enough data" en Decision.
2. Decision: `+ – $ ✓ ! ↓ ‖ ? ↻ ★` (`widgets.py:42-46`). "!" = "Repost lower" (un consejo).
3. App accuracy y Reconfigure: `● ▲ ■ ○` (`page_checks.py:31`, `reconfigure_window.py:29`).
4. In-game: `✓ ≈ – …` (`page_ingame.py:19`).
5. Corchetes ASCII `[OK] [!] [X] [?] [...] [i]`, en textos de accuracy, synchealth, validationcenter y methodology (51 apariciones).
6. Barra de estado `⚠ Old data`, follow `★/☆`, settings `●` = cambiado.

Coherencia con el sistema de los addons (`31_10G2_UX_DESIGN_SYSTEM.md` §3.4, §4.2): el addon prohíbe usar `[!]` en un consejo para que WAIT (naranja) no se confunda con un aviso. **La app usa "!" precisamente para el consejo "Repost lower"**, y el naranja también para avisos. Además, el addon usa marcas ASCII por limitación de fuentes; la app puede usar glifos, pero debería **mapear 1:1** los mismos siete estados.

### 4.5 Botones, formularios, pestañas, menús, diálogos [Código]
- **Primary:**
  - My auctions marca como primario "Analyse again" (un refresco) (`page_myauctions.py:35`);
  - Flips marca "Add all to the buy list" (acción en lote sin confirmación) (`page_lists.py:265`);
  - Settings, setup_wizard y tools tienen 2 primarios cada uno.
  - La regla del addon ("one primary per view, a verb for the next action") no se cumple de forma uniforme.
- **Danger:**
  - solo se usa en `page_tools.py`;
  - "Clear the queue" (`page_sellqueue.py:46-47, 75-77`) borra sin confirmación ni deshacer y con estilo normal;
  - "Delete" de compras (`page_portfolio.py:328-330`) borra un registro contable sin confirmación;
  - "Stop following" en Watchlist es inmediato.
- **Checked** (`QPushButton:checked`): usa `sidebar_sel` (gris pizarra oscuro) incluso en el tema claro, con lo que el botón "★ Following" de la ficha se vuelve un bloque oscuro en una UI clara (contraste del texto 4,13).
- **Refrescos:** "Refresh" (Crafting, Shuffle, Validation), "Analyse again" (My auctions), "Filter" (Market, Auctions) y F5 global: cuatro maneras de lo mismo.
- **Filtros:** "Only profitable" es un combo en Crafting y una casilla en Shuffle. Market filtra al pulsar Enter o "Filter" y Crafting en vivo [Hipótesis sobre Crafting: no verificado si es `textChanged`].
- **Pestañas:** hay tres niveles (sidebar → SubNav `QTabBar` → `QTabWidget` interno → pestañas de la ficha → secciones numeradas de Analysis). SubNav selecciona con texto `text` + subrayado de acento (bien). `QTabBar` interno selecciona con texto `accent` (2,76 en claro).
- **Diálogos:** `QMessageBox` estándar (18 usos). InfoDialog de 680×600 con HTML.
- **Feedback de acciones:** se escribe en el label de conteo ("Added to the buy list…", `page_lists.py:354-358`), que `_count()` sobrescribe al cambiar de pestaña. No hay toast ni zona de mensajes estable.
- **Notificaciones:** bandeja del sistema para flips, alertas y escaneos (`app.py:394, 632, 638`).

### 4.6 Progreso y frescura [Código]
- Hay un "Loading…" textual junto al título (`page.py:103`), la barra de 160 px en la barra de estado, la barra de 4 px en las tiles de sync y el punto de datos de 14 px a la izquierda del título (`page.py:44-50`).
- La frescura aparece en tres sitios con lenguajes distintos (punto de color sin palabra, tile del sidebar con hora relativa, barra de estado con "⚠ Old data" en rojo). **Dentro de las tablas nunca se marca el dato viejo**: un "Buy" calculado sobre datos de 3 h se ve igual que uno de 5 min [Código para la UI; que el dominio lo filtre o no queda fuera de mi alcance].
- El punto de frescura transmite estado **solo por color**; el texto está en el tooltip.

### 4.7 Coherencia app ↔ addons

| Tema | Addon (`Style.lua`) | App | Valoración |
|---|---|---|---|
| Acento | gold `#f2c55c` | `#c8922a` (claro) / `#e0a93b` (oscuro) | Familia coherente; en claro no sirve como texto |
| ok / warning / error / info | `#4fd16a` / `#f0a030` / `#ff6464` / `#6aa8ff` | oscuro `#5cc77a` / `#f0a03c` / `#f27066` / `#7aa7ff` | Muy próximos; conviene unificar nombres de token |
| Estados con marca | 7 marcas fijas | 6 vocabularios | Incoherente |
| Consejo frente a aviso | WAIT naranja sin `[!]` | "Repost lower" = "!" | Contradice §4.2 del addon |
| Un primario por vista | Regla | No se cumple de forma uniforme | — |
| Confirmación: qué cambia, cuánto dura, cómo deshacer | Regla | Ausente en Clear queue y Delete purchase | — |
| Números a la derecha, dinero con formato de monedas | Regla | Cumple | Bien |
| Estimado / live / not recorded | Regla §4.3 | No se distingue en las tablas (vacío = "" en vez de "—"/"not estimated") | — |

---

## 5. Sistema de diseño visual propuesto (app de escritorio)

Principios: denso, sobrio, numérico, decisión primero; nada de tarjetas grandes; color con significado único y siempre acompañado de signo, icono o palabra. Todos los pares texto/fondo de abajo están **calculados ≥ 4,5:1** salvo que se indique otra cosa.

### 5.1 Tokens de color

```css
/* ===== LIGHT ===== */
:root[data-theme="light"] {
  --bg-window:      #f4f5f7;  /* page background */
  --bg-surface:     #ffffff;  /* tables, inputs, panels */
  --bg-surface-alt: #f7f8fa;  /* zebra row, header */
  --bg-sidebar:     #20242c;  /* sidebar stays dark in both themes */
  --bg-sidebar-sel: #343a46;
  --border:         #d9dce1;  /* dividers, grid (decorative, 1.37:1) */
  --border-strong:  #8c929c;  /* input outlines, focusable edges: 3.13:1 on surface (WCAG 1.4.11) */

  --text:           #1d2129;  /* 16.1 on surface */
  --text-muted:     #5f6673;  /* 5.78 surface / 5.30 window / 5.44 alt (was #6b7280: 4.43 on window) */
  --text-disabled:  #8c929c;  /* never the only cue */
  --text-on-sidebar:#d6d9df;  /* 11.0 */

  --accent:         #c8922a;  /* brand gold: FILLS ONLY (buttons, underline, focus ring) */
  --accent-fg:      #1d2129;  /* text on accent: 5.84 (was white: 2.76) */
  --accent-text:    #8a5a00;  /* gold used AS TEXT (selected tab, links-like, headings): 5.93 surface / 5.43 window */
  --selection-bg:   #fbe7b5;  /* selected row */
  --selection-fg:   #1d2129;  /* 13.2 */
  --pick-bg:        #ffe680;  /* "picked for budget" rows; text 12.97 */

  --positive:       #1f7a3a;  /* 5.38 surface */
  --positive-bg:    #e3f4e7;  /* text on it: 4.70 */
  --warning:        #a14a00;  /* 6.01 surface (was #b45309: 4.17 on its bg) */
  --warning-bg:     #fdebd3;  /* warning on it: 5.15 */
  --negative:       #b42318;  /* 6.57 */
  --negative-bg:    #fde2e0;  /* 5.36 */
  --info:           #1d5fd1;  /* 5.82 */
  --info-bg:        #e6eefc;

  /* charts (graphic objects need >= 3:1 on surface) */
  --chart-1: #2563eb; /* 5.17 */  --chart-2: #c2410c; /* 5.18 */
  --chart-3: #0f766e; /* 5.47 */  --chart-4: #7c3aed; /* 5.70 */
  --chart-5: #9a6700; /* 4.87 */  --chart-6: #be185d; /* 6.04 */
  --chart-volume: #8c929c;  /* volume bars, 3.13 (was #9ccfa8: 1.76) */
  --diverge-neg: #2563eb;   /* heatmap: cheaper  (blue)   */
  --diverge-pos: #c2410c;   /* heatmap: dearer   (orange) */
}

/* ===== DARK ===== */
:root[data-theme="dark"] {
  --bg-window:      #17191e;
  --bg-surface:     #1f2228;
  --bg-surface-alt: #24282f;
  --bg-sidebar:     #111317;
  --bg-sidebar-sel: #2a2f39;
  --border:         #363b45;
  --border-strong:  #767d8a;  /* 3.85 on surface */

  --text:           #e6e8eb;  /* 12.98 */
  --text-muted:     #9aa1ac;  /* 6.12 surface / 5.68 alt */
  --text-disabled:  #6b7280;  /* 3.30, never the only cue */
  --text-on-sidebar:#c9cdd4;

  --accent:         #e0a93b;
  --accent-fg:      #17191e;  /* 8.30 */
  --accent-text:    #e0a93b;  /* 7.52 */
  --selection-bg:   #3a3020;  /* dark gold tint; text 10.54, accent-text 6.10 */
  --selection-fg:   #e6e8eb;
  --pick-bg:        #5c4a0a;  /* text 7.01 */

  --positive:       #5cc77a;  /* 7.52 */  --positive-bg: #1d3a26;  /* 5.88 */
  --warning:        #f0a03c;  /* 7.44 */  --warning-bg:  #3f2c12;  /* 6.20 */
  --negative:       #f27066;  /* 5.53 */  --negative-bg: #43201e;  /* 4.98 */
  --info:           #7aa7ff;  /* 6.68 */  --info-bg:     #1e2a44;

  --chart-1: #338ced; --chart-2: #e76624; --chart-3: #00a888;
  --chart-4: #9887ef; --chart-5: #d28e05; --chart-6: #e24d8b;  /* all 4.3-5.8 */
  --chart-volume: #5a6170;
  --diverge-neg: #7aa7ff;  --diverge-pos: #f0a03c;
}
```

**Semántica fija (una sola por color):**
- `--positive` = ganas o va bien (beneficio, se vende, Buy/Sell recomendado).
- `--negative` = pierdes o hay un error (pérdida, fallo, bloqueado).
- `--warning` = requiere atención (dato viejo, riesgo alto, near miss, Wait).
- `--info` = información o pendiente.
- **Auction propia** = no lleva color: icono "◆ You" + `--accent-text`.
- **Cancelación o expiración** = `--text-muted` + palabra; no es naranja.
- **Nueva en el navegador de auctions** = chip "NEW" neutro; no es verde.

### 5.2 Tipografía

```css
--font-ui:   "Segoe UI", system-ui, sans-serif;
--font-num:  "Segoe UI", system-ui;  font-variant-numeric: tabular-nums;  /* Segoe UI digits are tabular */
--fs-xs:   8pt;   /* sidebar group labels, badges          */
--fs-sm:   9pt;   /* muted meta, source lines, chips        */
--fs-base: 10pt;  /* body, table cells, inputs, buttons     */
--fs-md:   11pt;  /* section headings inside a page, sidebar items */
--fs-lg:   13pt;  /* page title (was 16pt), decision line on item sheet */
--fs-xl:   15pt;  /* KPI value in a stat strip (only place)  */
--fw-regular: 400;  --fw-semibold: 600;
--lh-tight: 1.2;  --lh-base: 1.35;
```

Se pasa de 10 tamaños a 6. Se prohíben `px` y los tamaños inline: todo va por `objectName` en `STYLE`.

### 5.3 Espaciado y tamaños

```css
--sp-1: 2px; --sp-2: 4px; --sp-3: 8px; --sp-4: 12px; --sp-5: 16px; --sp-6: 24px;  /* mirrors addon xs..xl */
--page-pad: 12px 16px 8px 16px;   /* was 16/20/12/20 */
--gap-block: 8px;                 /* between page blocks (was 10) */
--row-h: 24px;                    /* table row (was 26); 22px in "Compact density" */
--header-h: 26px;
--control-h: 26px;                /* inputs, buttons, combos */
--radius-sm: 3px;  --radius-md: 4px;   /* was 6-8: flatter, denser */
--sidebar-w: 200px;               /* collapsible to 48px icon rail at < 1440 px */
--min-window: 1280x720;  --default-window: fit 90% of the available screen
```

### 5.4 Componentes

- **Botones:**
  - `primary`: fondo `--accent` con texto `--accent-fg`. Uno por vista y con un verbo que nombra la siguiente acción, nunca un refresco.
  - `secondary`: fondo `--bg-surface`, borde `--border-strong` y texto `--text`.
  - `destructive`: texto `--negative` con borde `--border-strong`. Nunca es primario y siempre confirma.
  - `ghost`: sin borde, para "More ▸" y los iconos.
  - Estados: `:hover` con borde `--accent`; `:focus` con anillo de 2 px `--accent` (hoy los botones no lo definen); `:pressed` con fondo `--bg-surface-alt`; `:disabled` con texto `--text-disabled` y el motivo en tooltip; `:checked` (toggle) con fondo `--selection-bg` y texto `--selection-fg` (no `sidebar_sel`).
- **Selección de fila:**
  - fondo `--selection-bg` y texto `--selection-fg`;
  - borde izquierdo de 2 px `--accent` en la fila actual;
  - **el tono de celda se mantiene visible** dentro de la selección, porque el fondo es claro.
- **Franja de KPIs** (sustituye a las tarjetas):
  - una sola línea de 28-32 px de alto;
  - `Label  Value  ·  Label  Value…` con `--fs-sm` muted + `--fs-base`/semibold;
  - el valor clicable lleva subrayado al pasar el ratón.
  - Las tarjetas grandes solo se mantienen en Today (máximo 5) y en una ficha de ítem con el modo Analyst.
- **Banners:**
  - una línea con icono y texto: `[!] Prices are 3 h old — Download now`;
  - fondos `--warning-bg` / `--negative-bg` / `--positive-bg` / `--info-bg`;
  - una acción a la derecha como máximo.
- **Chips:** 18 px de alto, `--fs-sm`, borde `--border-strong`, para filtros activos, Confidence A/B/C y NEW/You.

### 5.5 Estados

| Estado | Patrón |
|---|---|
| Loading (primera carga) | Esqueleto: tabla con 6 filas en `--bg-surface-alt` y el texto "Loading flips…" en la cabecera de la tabla |
| Loading (refresco) | Se conservan las filas; la cabecera de la tabla muestra "Updating…" en `--text-muted` y la barra de estado la tarea |
| Empty | Ya existe; se conserva. Formato: **qué** + **por qué** + **acción** (un enlace o botón) |
| Warning | Banner `[!]` con la acción |
| Error | Banner `[X]` en `--negative` con el motivo y "Retry" / "Open log" |
| Success | Toast no modal en la esquina inferior derecha del área de contenido, 4 s, `[OK] Added 3 items to the buy list` + "Undo" cuando sea posible. Sustituye a escribir en el label de conteo |
| Data unavailable | Celda "—" en `--text-muted` con el tooltip "Not estimated: <reason>". Nunca "" ni 0 |
| Stale data | Banda superior de la tabla `[!] Data 3 h 12 min old` + valores derivados en `--text-muted` + la columna Decision con un sufijo "(old data)". La luz de frescura añade una palabra ("Fresh", "Old", "No data") |
| Estimated frente a live | Los valores estimados llevan "~" delante en la ficha (no en las tablas, donde la cabecera ya lo indica) |

### 5.6 Marcas de estado (unificadas con los addons)

| Estado | Glifo app | ASCII (addon/export) | Color |
|---|---|---|---|
| OK / Ready | ✓ | [OK] | positive |
| Info | i | [i] | info |
| Pending | … | [...] | info |
| Attention | ! | [!] | warning |
| Blocked / Failed | ✕ | [X] | negative |
| Unknown | ? | [?] | muted |
| Off | – | [-] | muted |

**Consejos (Decision) sin reutilizar esas marcas:** Buy `▲`, Sell `▼`… o mejor solo el verbo en negrita con el color semántico y un chip de forma: `BUY`, `SELL`, `WAIT`, `REPOST`, `KEEP`, `SKIP`. "Repost lower" deja de usar "!". Los iconos del sidebar se sustituyen por un set de iconos SVG monocromos de 16 px (p. ej. Lucide o Fluent, con licencia compatible) [Hipótesis: hoy no hay iconos SVG en el repo].

### 5.7 Patrones

- **Confirmación** (igual que en el addon §4.7):
  - diálogo con **qué cambia, cuánto dura y cómo deshacer**;
  - el botón confirma con el nombre de la acción ("Clear 12 items");
  - para borrados de un clic (Remove, Stop following) se usa *Undo toast* en lugar de diálogo.
- **Ayuda contextual:**
  - tooltip de cabecera de 3 líneas como máximo;
  - el botón (i) solo en bloques;
  - "More ▸" en el subtítulo (ya existe; conservar);
  - enlaces a "Formulas & methodology §N".
- **Navegación:** sidebar (destinos) → SubNav (subpáginas) → como máximo **un** nivel de pestañas en la página. Las secciones numeradas de Analysis se convierten en un índice lateral fijo.
- **Patrón de ficha de ítem:**
  1. cabecera de 1 línea: nombre + modificador + chips (Confidence, Following);
  2. **línea de decisión** (verbo en color + motivo);
  3. **franja de términos** (Recommended · Sell 2/8/24 h · Lowest now · Sales/day) siempre visible, compacta y **no Pro-only**;
  4. pestañas Sell · Chart · Order book · Analysis · Compare.
  - Un solo primario: "Add to sell queue" (como hoy).
- **Tabla + filtro común:** §3, punto 8.
- **Gráficos:**
  - leyenda fuera del área de trazado;
  - ejes en `--text-muted` de 9 pt;
  - rejilla `--border`;
  - volumen en `--chart-volume`;
  - banda "usual" sombreada al 8 % y línea discontinua del precio recomendado;
  - hover con crosshair y tooltip (ya existe).

---

## 6. Hallazgos

### C-01 — Flips Simple: el riesgo y la confianza están ocultos y los filtros actúan sobre columnas invisibles · **P1**
- **Evidencia [Código]:**
  - `page_lists.py:84-98`: `flip_roi`, `flip_cvar`, `flip_exit_h`, `flip_z`, `velocity_per_hour` y `grade` llevan `pro=True`, y `pro_columns` vale `False` por defecto (`prefs.py:41`);
  - el filtro "Confidence: A B C" está en `page_lists.py:40-47`;
  - el Budget picker "Flip time" usa "the Exit (h) column" según su propio tooltip (`page_lists.py:226-232`).
- **Impacto:** en la vista por defecto el jugador ve "Buy" con su Net profit, pero no ve la confianza, el peor caso, el tiempo de salida ni el ROI. Prioriza por beneficio absoluto sin saber cuánto capital inmoviliza ni durante cuánto tiempo.
- **Propuesta:** Return, Confidence y Exit pasan a Simple (§1.3.1). Bad case queda en Pro, pero un chip "⚠ High risk" aparece en Decision cuando el CVaR es menor que −X % del coste [definir X con dominio].
- **Esfuerzo:** S · **Riesgo de regresión:** bajo (cambiar flags; test_gui puede comprobar las columnas por defecto).

### C-02 — Today mezcla en "Price" y "Expected gold" magnitudes no comparables y ordena por ellas · **P1**
- **Evidencia [Código]:**
  - `page_home.py:22-59`: Sell → `gold = h["value"]` (valor del stock tras el corte, no ganancia); Buy → `gold = flip_profit` (beneficio neto); Repost → `repost_net or expected_net`;
  - el orden es `(-gold)` dentro del mismo grupo (`:59`, Sell y Buy comparten el grupo 3);
  - el tooltip de la columna lo admite (`:117-118`).
- **Impacto:** un stock de 5,000g en el banco aparece por encima de un flip de +400g netos, aunque vender ese stock no "genera" 5,000g de ganancia. La columna invita a comparar peras con manzanas.
- **Propuesta:** separar en dos grupos con su propia cabecera ("Sell from your bags", "Buy (flips)") o usar una columna "Gain" homogénea más "Value" aparte. Renombrar "Price" a "Unit price".
- **Esfuerzo:** S-M · **Riesgo:** bajo.

### C-03 — El interruptor "Pro columns" no cumple lo que promete (alcance, nombre, ubicación) · **P1**
- **Evidencia [Código]:**
  - solo `flips`, `my_listed` y `my_flips` tienen `pro=True` (grep);
  - el rótulo dice "every table" (`widgets.py:79-84, 478-484`);
  - la fila de tarjetas de la ficha es `pro_only` (`page_item.py:200`), pero en la ficha no hay interruptor y sus tablas no tienen columnas Pro;
  - el control solo existe en `page_lists.py:55`, `page_myauctions.py:38` y `page_settings.py:303`.
- **Impacto:** las tablas más anchas siguen anchas y el usuario no tiene forma de simplificarlas. En la ficha, las 8 tarjetas (Recommended, Sell in 2/8/24 h, Buy now…) están ocultas por defecto y no se pueden descubrir desde allí. La casilla parece rota en la mayoría de páginas.
- **Propuesta:** §2.1 (control global "Simple | Analyst" en la barra de contexto, Pro aplicado a todas las tablas anchas, activación columna a columna). La franja de términos de la ficha **no** debe ser Pro (§5.7).
- **Esfuerzo:** M · **Riesgo:** medio (persistencia de columnas: `set_column_visible` combina tres fuentes; añadir tests).

### C-04 — Tablas demasiado anchas para 1366 px (y algunas para 1920 px) · **P1**
- **Evidencia [Código + estimación]:** anchos visibles estimados de crafting ~2985 px (25 columnas), market ~2170 (18), shuffle ~1995, my_flips ~1855, my_selling ~1827, watchlist ~1515, flips Simple ~1482 y Pro ~2209, my_listed Pro ~2399. El ancho útil estimado es de ~1095 px a 1366 y de ~1650 px a 1920.
- **Impacto:** el jugador pierde de vista la columna Item al desplazarse; no hay columnas congeladas.
- **Propuesta:** aplicar la política de tres capas (§3.1) con ≤ 10 columnas Essential. **Congelar Decision e Item** (una segunda `QTableView` superpuesta o `frozen column`). Los anchos por `kind` (§3.4).
- **Esfuerzo:** M (congelado: M-L) · **Riesgo:** medio.

### C-05 — Vocabulario de columnas incoherente (mismo concepto con nombres distintos y mismo nombre para conceptos distintos) · **P2**
- **Evidencia [Código]:** tabla de §2.2. Los casos más graves:
  - "Margin" = ROI en Crafting (`page_crafting.py:156, 291`) frente a "Margin %" en Shuffle (`page_shuffle.py:107`) y "Return" en Flips;
  - "Result" como texto en 4 tablas y como dinero en 2;
  - "Max price" (máximo de venta, KPI) frente a "Pay at most" / "Most to pay" (compra);
  - Market muestra a la vez "Lowest price" y "Lowest now", que son el mismo dato.
- **Impacto:** se interpreta mal al cambiar de página y se pierde tiempo comparando.
- **Propuesta:** un glosario único en `fmt.py` (`COLUMN_TITLES[key]`) que usen todas las `Col`, con test que impida títulos distintos para la misma clave. Eliminar el duplicado de Market.
- **Esfuerzo:** M · **Riesgo:** bajo (las claves de prefs no cambian, solo los títulos).

### C-06 — Formato de porcentajes y probabilidades que exagera la certeza · **P2**
- **Evidencia [Código]:** `fmt.pct` redondea a 0 decimales (`fmt.py:53-56`): 0,996 → "100%" y 0,004 → "0%".
- **Impacto:** "Sells in time 100%" invita a sobredimensionar el lote.
- **Propuesta:** `>99%` / `<1%`. Además, hacer coherentes los decimales del ROI (la tarjeta de Profitability usa `+.1%`, `page_lists.py:413`).
- **Esfuerzo:** S · **Riesgo:** bajo (revisar los tests de `fmt`).

### C-07 — Unidades y precisión inconsistentes (Exit (h), Sales/hour, Days of stock, dinero largo) · **P2**
- **Evidencia [Código]:**
  - "Exit (h)" con `hours_dur` → `fmt.duration` produce "1h 01m" o "2.3 days" (`fmt.py:35-45, 114-115`);
  - `rate` produce "0.0" para valores < 0,05 (`fmt.py:116-117`);
  - `days` usa `.2f` (`:121-124`);
  - el dinero siempre aparece completo (`dashboard_data.py:90-103`).
- **Impacto:** lectura lenta y unidades que contradicen la cabecera; los ítems lentos no se distinguen entre sí.
- **Propuesta:** §2.3.
- **Esfuerzo:** S-M · **Riesgo:** bajo.

### C-08 — El tema claro suspende WCAG en la selección de filas, el botón primario y el acento como texto · **P2**
- **Evidencia [calculado]:**
  - `accent_text` `#ffffff` sobre `accent` `#c8922a` = **2,76:1**: es la selección de todas las tablas (`theme.py:146`) y el botón Primary (`:138`);
  - `accent` como texto sobre base = 2,76 y sobre window = 2,53 (GroupHead 13 pt, pestaña seleccionada `:152`, More ▸, (i));
  - `muted`/`window` = 4,43; `orange`/`orange_bg` = 4,17; los bordes de inputs = 1,37.
- **Impacto:** la fila seleccionada (donde está la atención) es la menos legible del tema claro.
- **Propuesta:** tokens de §5.1 (`--accent-fg` oscuro, `--selection-bg` pálido, `--accent-text` #8a5a00, `--text-muted` #5f6673, `--warning` #a14a00, `--border-strong`).
- **Esfuerzo:** S · **Riesgo:** bajo (cambiar el diccionario `LIGHT`; repasar los usos de `accent` como texto).

### C-09 — El color tiene semánticas cruzadas y a veces es el único portador de información · **P2**
- **Evidencia [Código]:**
  - el docstring de `theme.py:3-4` ("green = sells soon / good, orange = your auction or a cancellation, red = a problem") se incumple:
    - el naranja significa riesgo en Crafting (`page_crafting.py:492-494`), lento o arriesgado en Shuffle (`page_shuffle.py:259-260`), sell-through < 50 % (`page_myauctions.py:389-394`), expirado (`:380-381`), ámbar = repost (`:370-372`) y fallo del push (`page_home.py:185`);
    - el verde significa "new auction" (`page_auctions.py:691-692`), alerta alcanzada (watchlist) y "for sale" (shopping);
    - el rojo se usa para "unsold" igual que para pérdida (`page_lists.py:339`);
  - la columna `dot` (Known) es un ● verde o rojo con significado solo cromático (`widgets.py:113, 182-185`);
  - la luz de frescura es solo color (`page.py:44-50`);
  - el heatmap usa rojo/verde (`item_analysis.py:473`).
- **Impacto:** el jugador aprende un significado en una página y lo aplica mal en otra. Es inaccesible para deuteranopía (≈ 6-8 % de los hombres).
- **Propuesta:** semántica fija de §5.1, color de celda en vez de fila (§3.5), marcas de §5.6, heatmap azul↔naranja, ✓/– en Known y palabra junto a la luz.
- **Esfuerzo:** M · **Riesgo:** bajo-medio (sobre todo visual; tests de estilo).

### C-10 — Colores, tamaños y tablas fuera del tema · **P3**
- **Evidencia [Código]:**
  - `#2e9d4f`, `#d9822b`, `#d64545` (`page_myauctions.py:287-288`) y `#d9822b` (`page_home.py:185`), con contrastes de 2,93–4,38 en uno u otro tema;
  - `color:gray` en `page_checks.py:36`;
  - `15px` en `item_analysis.py:40`;
  - 12 archivos con `setStyleSheet` inline;
  - tablas HTML sin ordenar ni exportar (`page_checks.py:64-77`, `page_myauctions.py:280-305`).
- **Impacto:** no siguen el tema (oscuro/claro), el contraste falla y la tipografía queda desigual.
- **Propuesta:** todo vía tokens y `objectName`, `DataTable` para las tablas de más de 5 filas, y un test que prohíba `#[0-9a-f]{6}` fuera de `theme.py`.
- **Esfuerzo:** S-M · **Riesgo:** bajo.

### C-11 — El ancho de columna se deriva del título: fechas y valores truncados · **P2**
- **Evidencia [Código + estimación]:** `widgets.py:384-385`, con `max(70, título + 34)`. Las columnas `time` con títulos cortos (When, Ended, Added, Seen, Bought, Posted, Opened, Closes) salen de 70-76 px frente a unos 105-115 px necesarios para `2026-12-20 14:30` (estimación). También afecta a "Value" de `stored_downloads` (dinero total sin ancho fijado).
- **Impacto:** fechas cortadas ("2026-12-…") en Purchases, My flips, Sell queue y Gold ledger hasta que el usuario redimensiona.
- **Propuesta:** anchos mínimos por `kind` (§3.4) y formato de fecha compacto (`Dec 20 14:30`).
- **Esfuerzo:** S · **Riesgo:** bajo (los anchos guardados del usuario prevalecen).

### C-12 — Las tarjetas grandes y la cabecera consumen la altura; la ventana por defecto no cabe en 1366×768 · **P2**
- **Evidencia:**
  - [Código] Card con padding 14/10 y valor a 15 pt (`widgets.py:656-681`, `theme.py:118-120`);
  - [Código] 6 tarjetas en My auctions, 5 en Today y en My flips, 20 en Analysis;
  - [Código] `resize(1400, 860)` en `main_window.py:103`;
  - [Estimación] unas 14 filas visibles a 768 px y 9-10 en Flips.
- **Impacto:** el jugador que alterna con el juego (a menudo con la ventana en un segundo monitor pequeño o la mitad de la pantalla) ve muy pocas filas.
- **Propuesta:** franja de KPIs de una línea (§5.4), `--row-h` de 24 px, densidad "Compact" opcional de 22 px y ventana inicial al 90 % de la pantalla disponible.
- **Esfuerzo:** M · **Riesgo:** medio (los tests de GUI pueden buscar `Card`).

### C-13 — Seis vocabularios de iconos y marcas de estado, incoherentes con los addons · **P3**
- **Evidencia [Código]:** §4.4. En particular "!" para el consejo "Repost lower" (`widgets.py:43`), contra la regla §4.2 de `31_10G2_UX_DESIGN_SYSTEM.md`.
- **Impacto:** las marcas no se aprenden y el mismo glifo cambia de significado entre la app y el addon.
- **Propuesta:** el mapa de §5.6 y un set de iconos SVG para el sidebar.
- **Esfuerzo:** S-M · **Riesgo:** bajo.

### C-14 — El ranking por defecto de Flips es invisible e irrecuperable · **P2**
- **Evidencia [Código]:**
  - `market.py:321` ordena por `flip_ok DESC, flip_score DESC`;
  - `flip_score` no es una columna;
  - `DataTable` arranca sin indicador de orden (`widgets.py:327`);
  - tras pulsar una cabecera no hay opción para volver al orden original.
  - El mismo patrón se da en `today_actions` y `flip_picks`.
- **Impacto:** el usuario no sabe por qué una fila va primero y pierde el criterio recomendado al explorar.
- **Propuesta:** columna "Rank" (o "Score" en Analyst) con el indicador activo + la acción "Recommended order" en el menú de cabecera.
- **Esfuerzo:** S · **Riesgo:** bajo.

### C-15 — "Recent support" muestra códigos internos · **P2**
- **Evidencia [Código]:** los valores `supported`, `low_volume`, `low_activity` y `stale` (`flipsupport.py:52`) se pintan tal cual (`widgets.py:cell_text`, kind `text`). El tooltip de la cabecera (`page_lists.py:74-78`) los explica en jerga.
- **Impacto:** jerga de desarrollador en una columna de decisión de la vista Simple.
- **Propuesta:** mapear a "✓ Sold recently" / "! Thin volume" / "? Too quiet" / "! Old data", con sus tonos.
- **Esfuerzo:** S · **Riesgo:** bajo.

### C-16 — Acciones destructivas sin confirmación ni deshacer y sin estilo de peligro · **P2**
- **Evidencia [Código]:**
  - "Clear the queue" (`page_sellqueue.py:46-47, 75-77`);
  - "Delete" de una compra registrada (`page_portfolio.py:328-330`; altera Profit/FIFO);
  - "Stop following" (`page_lists.py:516-520`);
  - "Add all to the buy list" es primario y no confirma (`page_lists.py:265-266`).
- **Impacto:** pérdida de datos de contabilidad o del trabajo de preparar la cola por un clic accidental.
- **Propuesta:** el patrón de §5.7 (diálogo con consecuencias para Clear y Delete purchase; toast con Undo para Remove y Stop following); "Add all" pasa a secundario o muestra un resumen.
- **Esfuerzo:** S-M · **Riesgo:** bajo.

### C-17 — La señal de dato viejo no llega a las tablas · **P2**
- **Evidencia [Código]:**
  - la frescura se muestra en el punto de la página (solo color), en las tiles del sidebar y en la barra de estado ("⚠ Old data" en rojo, `main_window.py:648-655`);
  - las tablas de Flips, Today y My auctions no cambian de aspecto.
- **Impacto:** un "Buy" calculado sobre datos viejos tiene el mismo aspecto que uno fresco. [Hipótesis: el dominio puede marcar `stale` en `flip_support`, pero solo en Flips.]
- **Propuesta:** estado "Stale" de §5.5 en las tablas de decisión.
- **Esfuerzo:** M · **Riesgo:** bajo.

### C-18 — Tono de fila completa en lugar de tono de celda · **P3**
- **Evidencia [Código]:** `set_style` devuelve `(bg, fg)` para toda la fila (`widgets.py:158-163`). Lo usan my_listed, my_selling, my_history, my_flips, watchlist, crafting, shuffle, shopping y auctions.
- **Impacto:** el nombre del ítem y todos los números quedan teñidos, se pierde jerarquía y la lectura de columnas largas cansa; se suma a la zebra y a la rejilla.
- **Propuesta:** `cell_tone(col, row)` y un fondo de fila solo para picked o selected. Quitar la rejilla vertical.
- **Esfuerzo:** M · **Riesgo:** medio (afecta a todas las páginas).

### C-19 — Primarios y controles equivalentes sin regla común · **P3**
- **Evidencia [Código]:**
  - el primario "Analyse again" (refresco) en My auctions (`page_myauctions.py:35`);
  - 2 primarios en Settings, setup_wizard y tools;
  - "Only profitable" como combo en Crafting y como casilla en Shuffle;
  - Refresh, Analyse again, Filter y F5 coexisten;
  - el estilo `QPushButton:checked` usa el color del sidebar en el tema claro (`theme.py:141`).
- **Impacto:** el botón dorado deja de significar "la acción siguiente".
- **Propuesta:** §5.4 y la regla "one primary per view" del addon.
- **Esfuerzo:** S · **Riesgo:** bajo.

### C-20 — El feedback de acción se escribe en el label de conteo · **P3**
- **Evidencia [Código]:** `page_lists.py:354-358` (`self.count.setText("Added to the buy list…")`), que `_count()` sobrescribe al cambiar de pestaña (`:418-440`).
- **Impacto:** la confirmación es efímera y se puede perder.
- **Propuesta:** el toast de §5.5.
- **Esfuerzo:** S · **Riesgo:** bajo.

### C-21 — Gráficos: contraste y escala de color en el tema claro; falta la referencia "usual" o "recommended" · **P3**
- **Evidencia [calculado + Código]:**
  - las barras de volumen `#9ccfa8` = 1,76:1;
  - la línea dorada = 2,76:1;
  - 6 de 8 colores de `series` (claro) < 3:1;
  - el heatmap con texto a 2,47–4,10:1;
  - `Chart` no traza ninguna banda de precio usual ni el precio recomendado (`widgets.py:756-870`).
- **Impacto:** las series se distinguen peor y el gráfico no responde a la pregunta "¿está caro ahora?".
- **Propuesta:** la paleta `--chart-*` (§5.1) y la banda usual + línea recomendada.
- **Esfuerzo:** S (colores) / M (bandas) · **Riesgo:** bajo.

### C-22 — Incertidumbre presentada en seis formatos distintos · **P3**
- **Evidencia [Código]:** §2.5.
- **Impacto:** no se forma un modelo mental de "cuánto fiarme".
- **Propuesta:** el chip A/B/C único + muted para C + "~" en los estimados de la ficha + intervalos solo en el detalle.
- **Esfuerzo:** M · **Riesgo:** bajo.

---

## 7. Posibles problemas económicos (fuera del alcance de corrección; con evidencia)

1. **Priorización de Today** (`page_home.py:59`): ordena dentro del mismo grupo el valor bruto de un stock (Sell) frente al beneficio neto de un flip (Buy). Es un criterio de ranking discutible (ver C-02).
2. **"Margin" de Crafting = Profit / material cost** (`page_crafting.py:156`): es un ROI. Si en alguna parte del dominio o en un umbral se interpreta como margen sobre el precio de venta, los umbrales quedarían mal calibrados [Hipótesis; no he revisado los usos en el dominio].
3. **Flips ordenados por `flip_score` oculto** (`market.py:321`): el usuario no puede auditar si el score pondera riesgo y tiempo de salida o solo el beneficio [Hipótesis sobre su composición].

---

## 8. Lo que funciona bien y hay que conservar

- `DataTable` común con persistencia de anchos, orden y ocultas, "Default columns / order", reordenar arrastrando y menú de cabecera (`widgets.py`).
- La exportación XLSX/CSV numérica, con el oro como número y la unidad en el título (`export.py`).
- El formato de dinero con silver y copper de 2 dígitos, que alinea a la derecha; la alineación numérica a la derecha.
- Columna Decision con icono + verbo (no solo color), tendencias con ▲▼ además del signo.
- Estados vacíos con texto que explica qué hacer (`set_empty` en casi todas las tablas).
- Tooltips de cabecera ricos y precisos en las columnas analíticas.
- En My flips, separación entre resultado realizado y estimación (Profit / loss frente a If stock sells).
- Gold charts con azul/naranja para ingresos y gastos (no rojo/verde) y hover con valores.
- Subtítulo de una línea + "More ▸", y la SubNav con subrayado de acento.
- El tema oscuro, con contrastes de texto ≥ 4,98 en todos los pares de texto.
- Las preferencias del usuario sobre columnas Pro se conservan cuando la vista Simple las oculta.

---

## 9. Prioridad sugerida (orden de ataque)

1. C-01, C-02, C-15, C-06 (S, alto impacto en decisiones).
2. C-08, C-11, C-14, C-16 (S, consistencia básica y seguridad).
3. C-03 + C-04 (M, la reforma Simple/Analyst + congelar columnas) junto con C-05 (glosario).
4. C-09, C-18, C-17, C-12 (M, sistema visual).
5. C-10, C-13, C-19, C-20, C-21, C-22 (pulido).
