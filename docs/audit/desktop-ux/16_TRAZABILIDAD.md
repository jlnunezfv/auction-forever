# 16. Trazabilidad: de la app actual a la alternativa B

**Estado:** propuesta del 20-12-2026 sobre `main` `e010d83`. No hay implementación.

**Objetivo de este documento:** que **ninguna función actual desaparezca sin quedar registrada**. Cada página, pestaña, diálogo, acción global, indicador y grupo de ajustes del inventario ([01_INVENTARIO.md](01_INVENTARIO.md)) tiene aquí una fila con su destino en la **alternativa B** (recomendada, implantada por fases A→B) de [12_ALTERNATIVAS.md](12_ALTERNATIVAS.md).

**Fuentes de destino, por orden de prioridad:**
1. [12_ALTERNATIVAS.md](12_ALTERNATIVAS.md), alternativa B (árbol y lista de cambios).
2. [especialistas/A_IA.md](especialistas/A_IA.md) §7.3, para lo que 12 no fija. Esas filas llevan **(A)**.
3. [especialistas/E_DESKTOP.md](especialistas/E_DESKTOP.md) §2.2 (niveles de Settings) y [especialistas/C_VISUAL.md](especialistas/C_VISUAL.md) §3, marcadas **(E)** o **(C)**.

Cuando 12 y A discrepan, manda 12 y la discrepancia se anota en la columna Nota.

**Estados:**
- **Se mantiene**: mismo sitio y función (puede cambiar el detalle, indicado por su UX).
- **Movida**: misma función en otro sitio.
- **Fusionada**: se une con otra función en un sitio común.
- **Oculta (Lab)**: solo visible con "Show developer tools" (apagado por defecto; encendido en la instalación del PO).
- **Nueva**: no existe hoy.
- **Eliminada**: solo elementos **duplicados o de presentación**; ninguna función de usuario se elimina sin alternativa.

Los ids UX son los de [14_BACKLOG_UX.md](14_BACKLOG_UX.md). "—" = cambio derivado de la reorganización de B, sin fila propia en el backlog.

---

## 1. Destinos de la barra lateral y atajos

| Actual | Atajo actual | Destino B | Atajo B | Estado | UX |
|---|---|---|---|---|---|
| ⌂ Today | Ctrl+1 | Today | Ctrl+1 | Se mantiene | UX-007, UX-011 |
| $ Sell | Ctrl+2 | Sell | Ctrl+2 | Se mantiene | UX-010 |
| + Buy | Ctrl+3 | Buy (2 subpáginas) | Ctrl+3 | Se mantiene | UX-010 |
| — | — | **Craft** | Ctrl+4 | Nueva (con contenido movido de Buy) | — (A-13) |
| ◎ Results | Ctrl+4 | Results | **Ctrl+5** | Se mantiene (atajo cambia) | UX-011 |
| ▦ Explore | Ctrl+5 | **Market** | **Ctrl+6** | Movida y renombrada | UX-042 |
| Encabezado "APP" | — | "APP" | — | Se mantiene | — |
| ≡ Data & health | Ctrl+6 | **Data** | **Ctrl+7** | Se mantiene (renombrada, atajo cambia) | UX-032 |
| ⚙ Settings | Ctrl+7 | Settings | **Ctrl+8** | Se mantiene (atajo cambia) | UX-017 |
| ? Help | Ctrl+8 | Help | **F1** | Se mantiene (atajo cambia) | UX-028 |
| — | — | **[Lab]** | — | Nueva, Oculta (Lab) | UX-013 |

Cambian **5** atajos Ctrl+N (Ctrl+4 a Ctrl+8) y Help pasa a F1. B necesita una tabla de migración de `prefs.page` y `last_sub` y un aviso "What moved" en la primera apertura ([12](12_ALTERNATIVAS.md), alternativa B).

---

## 2. Today

| Elemento actual | Destino B | Estado | UX |
|---|---|---|---|
| Tabla "What to do now" (Repost/Alert/Sell/Buy mezclados) | Today › bloques **Fix now · Sell now · Flips (resumen con enlace, no bandeja) · Watch**, columna "Gain after cut" | Se mantiene (reorganizada) | UX-011 |
| — | Today › **Next best action** | Nueva | — |
| Botón primario "Add the Sell rows to the sell queue" | Diálogo **"Review sell list…"** con el resumen de A1 #154 (nuevas, conservadas, omitidas, en conflicto); solo inventario vendible; REPOST lleva a My auctions | Se mantiene (con control) | UX-001; decisión 11 |
| Línea "Prices sent to the addon: …" | Barra superior "Written to Data.lua 14:07 — type /reload" y Data › Status (App → game) | Movida | UX-008 |
| Aviso de datos viejos / problema de Settings / casas nuevas | Banda de estado sobre las tablas + indicador superior | Se mantiene | UX-009 |
| Tarjeta To fix | Bloque Fix now (análisis en segundo plano) | Se mantiene | UX-007 |
| Tarjeta Worth selling | Bloque Sell now | Fusionada | UX-011 |
| Tarjeta Flips to buy | Resumen Flips de Today (mismo recuento que Flips; sin aceptar desde Today) | Fusionada | UX-012; decisión 2 |
| Tarjeta Made in 7 days | Franja "Business": Realised profit 7 d, Cash flow 7 d, Gold now, Capital at work | Se mantiene (redefinida) | UX-011 |
| Tarjeta In game | Indicador superior "In-game 13:40" | Movida | UX-009 |
| Menú de fila (Add to sell queue, Open the item sheet, Sell) | Igual, con el menú común de tablas | Se mantiene | — (C §3) |
| Doble clic → My auctions / ficha / asistente | Igual | Se mantiene | — |
| — | Checklist de setup hasta completar la instalación | Nueva | UX-034 |

---

## 3. Sell

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| My auctions › Listed now | Sell › My auctions › Listed now | Se mantiene | UX-007, UX-015 |
| My auctions › Ended lately | Sell › My auctions › Ended lately | Se mantiene | — |
| My auctions › My results (30 days) | Results › **Trades** | Movida | UX-011 |
| My auctions › Selling results | Results › **Trades** | Movida | UX-011 |
| My auctions, tarjetas (Listed, Need attention, Expected gold, Gold made 7/30 d, Sold 30 d) | Atención y esperado: My auctions; Gold made: Results › Overview | Movida (parcial) | UX-011 |
| My auctions, "Analyse again" | Análisis en segundo plano + "checked HH:MM"; el botón queda como refresco | Se mantiene | UX-007 |
| My auctions, casilla "Pro columns" | Control global "Simple \| Analyst" | Fusionada | UX-020 |
| My auctions, "Repost lower" sin acción de cancelar | "Cancel then repost" + lista de cancelación al addon (fase posterior, requiere addon) | Nueva | UX-019 |
| In your bags (Holdings) | Sell › **Inventory** (+ origen, coste, edad, "Target selling?") | Movida (renombrada) | UX-010, UX-023 |
| In your bags, Period + 5 tarjetas de Portfolio | Results › Overview / Profit | Eliminada de Sell (vive en Results) | UX-010 |
| In your bags, filtro Character | Inventory | Se mantiene | — |
| — | Sell › **Positions** (Bought → Posted → Sold, coste, objetivo, Target status, edad, "Stuck only") | Nueva | UX-019, UX-005 |
| Sell queue | Sell › Sell queue (+ estado App → game, sin precio fijo por defecto, edad del precio manual) | Se mantiene | UX-001, UX-006 |
| Sell queue, "Send to Price Broker now" | "Write to Data.lua now" (verbo único) | Se mantiene | UX-008 |
| Sell queue, Remove selected / Clear the queue | Igual, con confirmación o deshacer y reenvío automático | Se mantiene | UX-018, UX-006 |

A propone renombrar Sell queue a "Post queue"; 12 conserva "Sell queue". Se sigue 12.

---

## 4. Buy y Craft

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| Buy › Flips › Flips | Buy › **Flips** › Resale (bandeja única; decisión 2) | Se mantiene | UX-012, UX-038 |
| Flips, panel Budget picker (Add selected / Add all) | Flips › Resale (+ % del presupuesto en un ítem, peor caso de la cesta) | Se mantiene | UX-036 |
| Flips, Confidence A/B/C | Flips (Confidence siempre visible) | Se mantiene | UX-020 |
| Flips, "Show near misses" | Flips, filtro **Held back** (con motivo legible, sin beneficio, "Add anyway…" como excepción manual) | Movida |  UX-025, UX-004 |
| Flips, casilla "Pro columns" | Control global "Simple \| Analyst" | Fusionada | UX-020 |
| Buy › Flips › Vendor | Buy › Flips › Vendor | Movida | — |
| Buy › Flips › Between auction houses | Buy › Flips › Between auction houses | Movida | — |
| — | Panel de detalle L2 (why, need, worst case, changes if) en Flips | Nueva | UX-040 |
| Buy › Buy list › Buy list (manual) | Buy › **Shopping list** › Added by you | Fusionada | UX-002, UX-003 |
| Lista automática de flips (`AUTO_BUY_LIST`, hoy invisible) | Ya apagada por defecto en B1 #152; Shopping list › "Automatic flips: Off" con las 7 condiciones y enlace a Settings | Nueva (hacer visible) | UX-002; decisión 2 |
| Buy list, Remove selected / Remove not for sale / Clear buy list… | Shopping list, con patrón de confirmación único | Se mantiene | UX-018 |
| Buy › Buy list › Purchases | Buy › Shopping list › **Purchases** | Movida | UX-010, UX-022 |
| "Record a purchase…" | Shopping list › Purchases (con buscador de ítem) y menús de fila | Se mantiene | UX-022 |
| Buy › Crafting › Selected recipe | Craft › **Recipes** (detalle) | Movida | UX-037, UX-024 |
| Buy › Crafting › Craft list | Craft › **Craft list** + sección For crafting de Shopping list | Movida | UX-002 |
| Crafting, "Send to addon" | "Write to Data.lua now" | Se mantiene | UX-008 |
| Buy › Crafting Shuffle | Craft › **Shuffle** (+ "Add to craft list") | Movida | UX-037 |
| Buy › Watchlist | Market › **Watchlist** (alertas vigentes → Today) | Movida | UX-033, UX-042 |

Discrepancias: A coloca Purchases en Results; 12 la deja en Shopping list. Secciones de la Shopping list unificadas tras la revisión 19 (12, 14, 15 y maqueta coinciden): **Added by you · Flips you accepted · For crafting · Automatic flips (Off por defecto)** + Purchases, sobre la vista B1 "Prepared for addon".

---

## 5. Results

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| — | Results › **Overview** (Realised profit · Cash flow · Capital at work · Gold now · Reliability) | Nueva | UX-011 |
| Profit › Profit by item / Profit by day | Results › Profit › By item / By day | Se mantiene | UX-011 |
| Profit › Paper trades | Results › Trades | Movida | UX-011 |
| Profit, tarjetas Holdings worth / Not yet made | Overview › Capital at work / "Paper value" | Movida | UX-023 |
| Profit, tarjetas Profit made / Cash flow / Paper trades, selector Period | Overview y cabecera propia de Profit | Se mantiene (sin compartir widget) | UX-010 |
| Gold (7 pestañas: Overview · By source · Characters · Top items · Zones · By day · Ledger) | Results › **Gold ledger** (mismas pestañas) | Se mantiene (renombrada) | UX-011 |
| My flips (cerrados) | Results › **Trades** | Movida | UX-019 |
| My flips (unidades abiertas, "Left", Stock value) | Sell › Positions | Movida | UX-019 |
| My flips, filtros heredados de Flips | — | Eliminada (no filtraban nada) | UX-010 |
| App accuracy › Forecasts / Economic performance (resumen) | Overview › Reliability (3 indicadores) | Movida (resumen) | UX-013 |
| App accuracy completo (Market data · Forecasts · Strategy · Economic performance · Model Lab) | Lab › App accuracy | Oculta (Lab) | UX-013 |
| App accuracy › Learn (glosario, six ideas) | Help › Glossary | Movida | UX-028 |
| App accuracy, "Compute readiness" | Lab (un solo sitio) | Oculta (Lab); duplicado eliminado | UX-013 |
| App accuracy, "Reconfigure" por tarjeta → ventana Reconfigure | Lab › App accuracy → Reconfigure | Oculta (Lab) | UX-013 |

---

## 6. Explore → Market

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| Explore › Market › Items | Market › Items | Movida (destino renombrado) | UX-042, UX-024 |
| Explore › Market › Overview (todas las casas, best sellers) | Market › Items (pestaña Overview) | Se mantiene | UX-042 |
| Explore › Auction browser | Data › Downloads › **Download history** | Movida | UX-042 |
| Auction browser, "Book at that time" | Download history | Se mantiene | — |

---

## 7. Data & health → Data

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| — | Data › **Status** (Blizzard → app · Game → app · App → game, con acción por problema) | Nueva | UX-008, UX-032 |
| Downloads ("Download status") | Data › Downloads (+ Download history) | Se mantiene | UX-041 |
| Validation Center (Test Center, evidence packages, revisión, aceptación del PO, readiness) | Lab › Validation Center | Oculta (Lab) | UX-013 |
| Sync & health | Data › Status (resumen) + Data › **Addon sync** (detalle) | Fusionada / Movida | UX-008, UX-032 |
| In-game scans | Data › In-game scans | Se mantiene | — |
| Badge "(N new)" de escaneos | — (badge solo para errores) | Eliminada | UX-032 |
| Log | Data › Log | Se mantiene | — |
| Log, "Activate profiling" | Lab › Profiling | Oculta (Lab) | UX-013 |
| Database ("Maintenance") | Data › **Maintenance** (nombre único) | Se mantiene (renombrada) | UX-041 |
| Maintenance: Wowhead names, Unify, archivos, descargas guardadas, Clear database | Data › Maintenance | Se mantiene | UX-018 |
| Maintenance: "Events on the item charts" | Ficha › Price chart › "Add event…" **(A)** | Movida | — (A-10) |
| Pestaña "Sync & health" pintada "Sync _health" | Escribir "&&" | Se mantiene (corregida) | UX-032 |

E §2.3 propone dejar Data en 3 entradas y llevar también el Log a Developer tools; 12 conserva el Log en Data. Se sigue 12.

---

## 8. Settings

### 8.1 Cabecera y vistas

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| Vista Simple / Advanced (2 botones) | Niveles **Essentials · Preferences · Strategy · Advanced · Files & addons** | Se mantiene (reorganizada) | UX-017 |
| First-time setup… | Settings › Essentials | Se mantiene | UX-034 |
| Undo changes | Igual; más aviso "Unsaved changes" | Se mantiene | UX-015 |
| Open config.json / Reload config.json | Menú "⋯" **(A)** | Movida | UX-017 |
| Save settings | Save con diff y confirmación de ajustes que borran | Se mantiene | UX-017 |
| Búsqueda de Advanced | Advanced (+ "Show only changed" **(E)**) | Se mantiene | UX-017 |

### 8.2 Grupos de la vista Simple

| Grupo actual | Destino B | Estado | UX |
|---|---|---|---|
| Your game (casa + Change…, personajes, AddOns folder, Install / update both addons) | Essentials; la casa mostrada → chip superior | Movida | UX-014, UX-034 |
| Selling (Sell within, Chance to sell, craft floor) | Strategy | Movida | UX-017 |
| Buying (flipping) (Budget, Risk preset) | Strategy (Risk preset con tabla de lo que cambia) | Movida | UX-017 |
| Window (Theme, Item names) | Preferences | Movida | — |

### 8.3 Pestañas de Advanced (13)

| Pestaña (nº ajustes) | Destino B | Estado | UX |
|---|---|---|---|
| General (25 + 1): API keys, región, locale | Essentials | Movida | UX-017 |
| General: descargas, qué descargar, Wowhead | Advanced | Se mantiene | UX-017 |
| General: Your auction houses / only_my_house | Essentials (con confirmación de consecuencia: borra datos) | Movida | UX-017 |
| Files and addons (11 + 9 acciones) | Settings › Files & addons | Se mantiene | UX-034 |
| Files and addons, "Send prices now…" | Files & addons + Data › Status (App → game) | Se mantiene | UX-008 |
| Window: Theme, Item names, Pro columns | Preferences; Pro → control "Simple \| Analyst" | Movida | UX-020 |
| Window: My auction house | Essentials | Movida | UX-014 |
| Window: Auction house shown now | Chip de contexto en la barra superior | Movida | UX-014 |
| Window: Reset column order | Preferences (+ "Reset this table" en cada tabla) | Se mantiene | — (C §3.1) |
| Window: lista de atajos | Help › Shortcuts | Movida | UX-028 |
| Price algorithm (69) | Advanced (los de uso diario, a Strategy) | Se mantiene | UX-017 |
| Duration and timing (21) | Advanced | Se mantiene | UX-017 |
| Market statistics (9) | Advanced | Se mantiene | UX-017 |
| Calibration and my results (55) | Advanced (E propone "Experiments", solo lectura) | Se mantiene | UX-017 |
| Flipping (50) | Strategy (4-6 ajustes de uso diario) + Advanced (resto) | Se mantiene | UX-017 |
| My auctions and alerts (9) | Strategy / Preferences (alertas, "Data is old after") | Movida | UX-017 |
| Patterns and events (5) | Advanced | Se mantiene | UX-017 |
| Crafting (41) | Advanced | Se mantiene | UX-017 |
| Gold (13) | Advanced | Se mantiene | UX-017 |
| Background work (29) | Advanced (E propone Diagnostics tras Developer tools) | Se mantiene | UX-017 |

Ningún ajuste se elimina: los ≈351 siguen accesibles desde Advanced con búsqueda. 12 no detalla el reparto pieza a pieza; el reparto por nivel sigue E §2.2.

---

## 9. Help

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| Formulas & methodology, secciones 1–24 | Help › Formulas & methodology | Se mantiene | UX-028 |
| Formulas & methodology, secciones 25–46 (registro de PR y fases) | Help › Release notes y Lab › Technical notes | Movida | UX-028, UX-013 |
| "Save as HTML…", "Open settings" | Help › Formulas | Se mantiene | — |
| — | Help › Getting started · Game ↔ app loop · Glossary · Shortcuts | Nueva | UX-028 |
| — | "?" por página y en cabeceras de columna con enlace a su sección | Nueva | UX-028 |

12 lista a la vez "Release notes" en Help y "Technical notes" en Lab sin decir qué va a cada uno; se propone: notas para el jugador en Help, notas técnicas de PR en Lab.

---

## 10. Ficha de ítem

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| ← Back (solo en la ficha) | ◀ ▶ globales en la barra superior + XButton1/2; historial con id y pestaña | Movida | UX-027 |
| Modifier | Igual | Se mantiene | — |
| Primario "Add to sell queue" | Primario según el origen (desde Buy: "Add to shopping list") | Se mantiene (contextual) | UX-027, UX-001 |
| ☆ Follow · Alert… | "Watch" · Alert… | Se mantiene (renombrado) | UX-041, UX-033 |
| Buy / track ▾ (buy list, Follow on paper, Record a purchase) | Igual; "Follow on paper…" → "Paper trade…" | Se mantiene | UX-041 |
| Open on Wowhead | Igual | Se mantiene | — |
| Línea de decisión | Manda sobre las tablas | Se mantiene | UX-021 |
| 8 tarjetas (solo Pro) | Vista Analyst, con interruptor accesible desde la ficha | Se mantiene | UX-020 |
| Pestañas Sell · Price chart · Order book · Analysis · Compare auction houses · All statistics | Las 6 se mantienen; pestaña inicial según el origen; Sell puede llamarse "Post" (A-07) | Se mantiene | UX-021, UX-027 |
| — | Price chart: banda "usual", precio recomendado, "Add event…" | Nueva | UX-043 |

---

## 11. Diálogos y ventanas

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| First-time setup (4 pasos) | Wizard con verificación por paso, sin token GitHub, "Close" ≠ "Done" | Se mantiene | UX-034 |
| Reconfigure | Desde Lab › App accuracy | Oculta (Lab) | UX-013 |
| TradeDialog | Igual, "Price you paid" vacío | Se mantiene | UX-022 |
| AlertDialog | Igual, "Alert when below" | Se mantiene | UX-033 |
| Export (Ctrl+E) | Igual; Decision sin icono | Se mantiene | — (C §3) |
| Keyboard shortcuts (F1) | Help › Shortcuts (F1 abre la ayuda de la página) | Movida | UX-028 |
| Book at that time | Data › Download history | Movida | UX-042 |
| Confirmaciones Yes/No | Diálogo que nombra la acción, o deshacer en lo reversible | Se mantiene (patrón único) | UX-018 |
| Prepare test session / Build evidence package / Record review / Record acceptance | Lab › Validation Center | Oculta (Lab) | UX-013 |
| — | "Review sell list…" | Nueva | UX-001 |
| — | Confirmación al añadir a la lista desde una fila Skip | Nueva | UX-003 |
| — | Aviso "What moved" (primera apertura) | Nueva | — |
| — | Aviso la primera vez que cerrar oculta en la bandeja | Nueva | UX-035 |

---

## 12. Acciones globales, barra superior, tiles, barra de estado y bandeja

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| Búsqueda de ítems (Ctrl+F) | Igual; más adelante ítems, páginas y ajustes (Ctrl+K) | Se mantiene | UX-044 |
| F5, Ctrl+D, Ctrl+E, Ctrl+L | Iguales | Se mantiene | — |
| Alt+Left | Igual + ◀ ▶ + botones de ratón | Se mantiene | UX-027 |
| Ctrl+Q | Igual, con aviso si hay tareas en curso | Se mantiene | UX-018 |
| F1 (lista de atajos) | F1 = Help | Movida | UX-028 |
| — | Ctrl+Tab, Esc, zoom Ctrl+= / Ctrl+− | Nueva | UX-029 |
| — | Chip de casa "PvE Horde · EU ▾" | Nueva | UX-014 |
| — | Indicador "● Data 12 min (scan 14:02) · In-game 13:40 · Written to Data.lua 14:07 — type /reload" | Nueva | UX-009, UX-008 |
| Pie "Showing: <casa>" | Chip de casa | Movida | UX-014 |
| Tile Download API | Indicador superior (Data) + Data › Status (Blizzard → app) | Movida | UX-008 |
| Tile Import in-game | Indicador superior (In-game) + Data › Status (Game → app) | Movida | UX-008 |
| — | Flujo **App → game** ("Written to Data.lua — type /reload"; "Loaded in game" solo con el futuro PR D) | Nueva | UX-008 |
| Menús de tiles (clic derecho) | Acciones visibles en Data › Status y "⋯" | Movida | UX-008 |
| Tiles Scanner / Price Broker (versión) | Versión en el pie; botón solo si hay actualización (confirmando) | Se mantiene (reducida) | UX-018 |
| Badge Sell (atención) | Igual | Se mantiene | UX-007 |
| Badge Buy / Flips | Igual, con el mismo recuento que la página Flips | Se mantiene | UX-012 |
| Badge Watchlist (alertas) | Market › Watchlist + bloque Watch de Today | Movida | UX-033 |
| — | Badge de Today (acciones pendientes) | Nueva | — |
| Luz de datos por página | Indicador superior único | Fusionada | UX-009 |
| Barra de estado: progreso de tarea (→ Log) | Igual | Se mantiene | — |
| Barra de estado: mensaje | Igual, con texto para el jugador; excepción solo en el Log | Se mantiene | UX-026 |
| Barra de estado: "Wowhead names" | Igual | Se mantiene | — |
| Barra de estado: "Data: hh:mm" / "⚠ Old data" | Indicador superior | Movida | UX-009 |
| Barra de estado: "API: N requests in the last hour" | Tooltip del indicador de datos | Movida | UX-013 |
| Bandeja: Open window · Download now · Check in-game scans now · Open data folder · Quit | Igual | Se mantiene | — |
| Notificación de flips (clic → Watchlist) | Clic → Buy › Flips; texto con confianza | Se mantiene (corregida) | UX-012 |
| Notificación de alerta de precio | Clic → Market › Watchlist | Se mantiene | UX-012 |
| Título de la ventana sin estado | "AF · 2 to fix · data 12 min" | Nueva | UX-035 |

---

## 13. Menús contextuales y controles comunes de tabla

| Actual | Destino B | Estado | UX |
|---|---|---|---|
| Menú de cabecera (columnas, defaults, Export) | Igual | Se mantiene | — |
| "Pro columns (every table)" en menús | "Analyst columns", activables una a una | Se mantiene (renombrado) | UX-020 |
| Menús de fila por página (§6 de [01](01_INVENTARIO.md)) | Menú común: Open item sheet · Order book · acciones de la página · Watch · Copy name · Export **(C)** | Se mantiene (unificado) | UX-041 |
| "Follow (watchlist)" | "Watch" | Se mantiene (renombrado) | UX-041 |
| "Follow on paper…" | "Paper trade…" | Se mantiene (renombrado) | UX-041 |
| Remove / Delete / Stop following / Clear sin confirmar | Confirmación o deshacer | Se mantiene | UX-018 |
| — | Barra de acciones en lote ("3 selected · …") | Nueva | — (C §3) |
| — | Barra de filtros común y "Sort: best first ▾" | Nueva | UX-038 |

[Especialista B] §3.1 cuestiona "Add to sell queue" en las filas Buy del menú de Today; no tiene id propio y aquí se mantiene hasta que se decida.

---

## 14. Comprobación de cobertura

| Grupo del inventario | Elementos | Con destino | Eliminados (solo duplicados o presentación) |
|---|---|---|---|
| Destinos | 8 | 8 | 0 (Explore pasa a Market) |
| Subpáginas | 23 | 23 | 0 |
| Pestañas internas (sin Settings) | 30 | 30 | 0 |
| Pestañas de Settings Advanced | 13 | 13 | 0 |
| Grupos de Settings Simple | 4 | 4 | 0 |
| Pestañas de la ficha | 6 | 6 | 0 |
| Diálogos y ventanas | 9 tipos | 9 | 0 |
| Tiles, badges, barra de estado, bandeja | 17 | 17 | Badge "N new"; filtros heredados de My flips; Period y tarjetas de Portfolio dentro de Sell; "Compute readiness" duplicado |

Funciones que **cambian de visibilidad** (no desaparecen): App accuracy completo, Validation Center, Reconfigure, profiling y notas técnicas, todas en **Lab** detrás de "Show developer tools" (UX-013).

---

## Anexo. Decisiones del PO (informe 45 §16) → pantalla, maqueta y PR

Añadido tras la [revisión 19](19_REVISION_INDEPENDIENTE.md) §4.2. Detalle de cada decisión en el [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §16.1.

| Decisión | Dónde se cumple en B | Maqueta | PR |
|---|---|---|---|
| 1 Procedencia, nada automático sustituye una decisión expresa | Vocabulario Saved / Written to Data.lua / Loaded (PR D) | [B_data](maquetas/png/B_data.webp) | C1 #155; D (no autorizado) |
| 2 Lista automática Off; Flips bandeja única; 7 condiciones | Buy › Flips; Today solo resume; Shopping list "Automatic flips: Off" | [B_buy](maquetas/png/B_buy.webp), [B_main](maquetas/png/B_main.webp), [B_shopping](maquetas/png/B_shopping.webp), [B_settings](maquetas/png/B_settings.webp) | B1 #152 |
| 3 Modos Live (defecto) / Minimum / Manual | Sell queue; Settings (Manual nunca por defecto) | [B_queue](maquetas/png/B_queue.webp) | A1 #154; A2b (editor) |
| 4 Wait: caja vacía, "Use my price" registrado, "Use minimum price" | Sell queue, tarjeta de la fila | [B_queue](maquetas/png/B_queue.webp) | A2b (no autorizado) |
| 5 y 6 Caducidades; precio manual 72 h / 14 d; manuales se conservan | Sell queue (edad); Shopping list (sin caducidad, aviso 12 h en aceptados) | [B_queue](maquetas/png/B_queue.webp), [B_shopping](maquetas/png/B_shopping.webp) | A0 #151 (edad), B1, B2 |
| 7 "Add anyway" diferenciado; crafting sin controles de flip | Flips › Held back; Shopping list | [B_blocked](maquetas/png/B_blocked.webp), [B_shopping](maquetas/png/B_shopping.webp) | B1 (parte), UX-Q1 |
| 8 y 10 Contador por mercado + objeto + sufijo + intención | Shopping list: Recommended / Authorised / Bought / Remaining | [B_shopping](maquetas/png/B_shopping.webp) | B1 (parte), B2 |
| 9 Precios de cola antiguos conservados, no exportados | Sell queue | — | A1 #154 |
| 11 Botón de Today solo inventario vendible; REPOST → My auctions | Today › Sell now | [B_main](maquetas/png/B_main.webp) | A1 #154 |
| 12 Objetivo de reventa como referencia histórica | Panel L2, Positions, My auctions | [B_sell](maquetas/png/B_sell.webp), [B_positions](maquetas/png/B_positions.webp) | A2a #153 |
| 13 Aviso único al actualizar | Diálogo de B1 + Settings | — | B1 #152 |
| 14 Mercado de la fila | Columna Market en Sell queue y Shopping list | [B_queue](maquetas/png/B_queue.webp), [B_shopping](maquetas/png/B_shopping.webp) | A1 #154, C1 #155 |
