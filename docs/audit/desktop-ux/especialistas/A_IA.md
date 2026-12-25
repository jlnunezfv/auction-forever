# A. Estrategia de producto y arquitectura de información (IA): Auction Forever, app de escritorio

Especialista A, auditoría UX del 2026-12-20. Repo `/home/user/auction-forever` en `e010d83` (app 2.0.572).
Prefijo de hallazgos: **A-**. Rutas de código relativas a `downloader/auction_forever/` salvo que se indique otra.
Etiquetas: **[Verificado en código]**, **[Verificado en captura]**, **[Hipótesis]**. Durante el trabajo no había capturas en `/home/user/uxaudit/shots/` (carpeta vacía), así que nada de este informe está verificado en captura. Todo lo que digo sobre lo que se ve en pantalla es una deducción del código.

---

## ALERTA

**ALERTA-1 (P1, posible pérdida de oro; el impacto real es [Hipótesis]). Las notificaciones de flips y el contador de la barra lateral incluyen flips de confianza C, que la lista de Flips oculta por defecto. Además, al pulsar la notificación se abre el Watchlist.**
- La notificación de Windows (`gui/app.py:626-633`) usa `flip_notices` (`market.py:377-383`): `flip_ok = 1 AND flip_profit >= ?`, **sin filtro de grade**. El texto dice "buy N up to X, profit Y" y no muestra la confianza. [Verificado en código]
- El contador "Buy (N)" / "Flips (N)" usa `flip_count` (`market.py:371-375`), también sin filtro de grade. [Verificado en código]
- La página Flips desmarca C por defecto ("C = little data", `gui/page_lists.py:41-46`), y Today también la excluye (`market.py:309-310`, grades por defecto `("A","B")`). En `flipping.py` no se calcula `flip_ok` en función del grade: no aparece la palabra "grade". [Verificado en código]
- `tray.messageClicked` → `window.go("watchlist")` para **cualquier** notificación, también la de flips (`gui/app.py:656`). El jugador que pulsa "Auction Forever: flips" llega a una lista que no contiene esos flips. [Verificado en código]
- Riesgo: un jugador que alterna juego y app puede comprar en el juego desde la notificación ("up to X") un flip que la propia app considera poco fiable, sin ver ni la confianza ni la columna "Why not". La notificación es justo el canal de "mirar unos segundos". Corrección en A-02.

No he encontrado en la arquitectura de información nada más que haga perder oro de forma directa. El resto de hallazgos afectan a encontrar cosas, a la comprensión y al tiempo.

---

## 0. Resumen ejecutivo

1. El esqueleto 2.0 (Today / Sell / Buy / Results / Explore + Data & health / Settings / Help) es **sensato y hay que conservarlo**. Separa el trabajo diario de la administración, recuerda la última subpágina de cada destino (`main_window.py:452`, `:368`) y abre la app donde se dejó (`:160`). Su defecto principal está en la implementación: **dos páginas internas se reparten entre varios destinos**: Portfolio en Sell, Buy y Results, y Opportunities en Buy y Results. Cada trozo arrastra la cabecera, las tarjetas, los filtros y el subtítulo de la página completa (A-01).
2. **"Resultados" está fragmentado y no tiene una cifra canónica.** Hay al menos 8 métricas de "lo que gané" con nombres y fórmulas distintas, repartidas entre Today, Sell › My auctions, Results › Profit, Results › Gold, Results › My flips y App accuracy (A-03).
3. **Funciones de desarrollo y gobierno del producto quedan a la vista del jugador**: Validation Center ("Record acceptance: your decision as Product Owner"), Model Lab ("Challengers: [?] Arrives in G5"), readiness gate, evidence packages, y una ayuda de 46 secciones donde la mitad son el registro de cambios de los PR ("Phase 0, PR 10F"). Además, App accuracy está en **Results**, la zona diaria (A-04, A-11).
4. **El contexto de la casa de subastas está escondido** en Settings › Advanced › Window, aparece en 3 sitios de Settings y un tooltip señala una ruta que no existe (A-05). Como el usuario solo tiene en la práctica una casa (114, PvE Horde), **no recomiendo un selector global prominente**, sino un "chip" de contexto en la barra superior (§3, P17).
5. La lista de la compra del juego (pestaña AF-Buy) se alimenta desde **tres** sitios de la app con dos conceptos distintos de "buy list" (A-06). La sincronización app → juego ("Send prices") no tiene tile, aunque las otras dos direcciones sí (A-09).
6. **Volver atrás funciona solo a medias**: el historial guarda páginas y no ítems, no apila ítem → ítem y solo hay botón Back en la ficha (A-08).

---

## 1. Inventario de la arquitectura de información actual (verificado en código)

### 1.1 Árbol de navegación (texto indentado, para convertir en mapa)

```
Auction Forever (ventana principal, main_window.py)
├─ Barra superior (ContextBar)
│   └─ Search an item by name or ID (Ctrl+F) → autocompletar → Ficha de ítem
│      (el combo de casa de subastas se crea aquí pero NO se añade a la barra; vive en Settings › Advanced › Window)
├─ Barra lateral (210 px)
│   ├─ ⌂ Today ......................................... Ctrl+1   [página home]
│   │    ├─ Línea "price push" (última escritura a Price Broker)
│   │    ├─ Aviso (datos viejos / problema de Settings / casas nuevas)
│   │    ├─ Tarjetas: To fix · Worth selling · Flips to buy · Made in 7 days · In game (clic → otra subpágina)
│   │    ├─ Tabla "What to do now" (Decision/Item/Units/Why/Price/Expected gold)
│   │    └─ Botón: Add the Sell rows to the sell queue
│   ├─ $ Sell ........................................... Ctrl+2
│   │    ├─ My auctions            [myauctions]  (badge: need attention)
│   │    │    ├─ Listed now
│   │    │    ├─ Ended lately
│   │    │    ├─ My results (30 days)
│   │    │    └─ Selling results
│   │    ├─ In your bags           [portfolio, solo pestaña "Holdings"]
│   │    └─ Sell queue             [sellqueue]
│   ├─ + Buy ............................................ Ctrl+3
│   │    ├─ Flips                  [opportunities: Flips | Vendor | Between auction houses]  (badge: flips)
│   │    │    └─ Flips = lista + panel "Budget picker" (splitter)
│   │    ├─ Buy list               [portfolio: Buy list | Purchases]
│   │    ├─ Crafting               [crafting: Selected recipe | Craft list]
│   │    ├─ Crafting Shuffle       [shuffle]
│   │    └─ Watchlist              [watchlist]  (badge: alertas disparadas)
│   ├─ ◎ Results ........................................ Ctrl+4
│   │    ├─ Profit                 [portfolio: Profit by item | Profit by day | Paper trades]
│   │    ├─ Gold                   [gold: Overview | By source | Characters | Top items | Zones | By day | Ledger]
│   │    ├─ My flips               [opportunities, solo pestaña "My flips"]
│   │    └─ App accuracy           [checks: Market data | Forecasts | Strategy | Economic performance | Model Lab | Learn]
│   │         └─ (botón por tarjeta) → ventana Reconfigure (no modal)
│   ├─ ▦ Explore ........................................ Ctrl+5
│   │    ├─ Market                 [market: Items | Overview]
│   │    └─ Auction browser        [auctions]
│   ├─ APP (título no clicable)
│   ├─ ≡ Data & health .................................. Ctrl+6  (badge "(N new)" de in-game scans)
│   │    ├─ Downloads              [downloads, título "Download status"]
│   │    ├─ Validation Center      [validation]
│   │    ├─ Sync & health          [synchealth]
│   │    ├─ In-game scans          [ingame]
│   │    ├─ Log                    [log]
│   │    └─ Database               [tools, título "Maintenance"]
│   ├─ ⚙ Settings ....................................... Ctrl+7
│   │    ├─ [Simple]  Your game · Selling · Buying (flipping) · Window
│   │    └─ [Advanced] búsqueda + 13 pestañas:
│   │         General · Files and addons · Window · Price algorithm · Duration and timing ·
│   │         Market statistics · Calibration and my results · Flipping · My auctions and alerts ·
│   │         Patterns and events · Crafting · Gold · Background work
│   ├─ ? Help ........................................... Ctrl+8
│   │    └─ Formulas & methodology (46 secciones)
│   ├─ Pie: "Showing: <casa>" (tooltip: "Change it in Settings > Window")
│   └─ Tiles fijos: [Scanner vX] [Price Broker vX] [Download API hh:mm] [Import in-game hh:mm]
│        (clic = acción; clic derecho = menú)
├─ Ficha de ítem (fuera de la barra lateral; sin subnav)
│   ├─ ← Back · Modifier · Add to sell queue · ☆ Follow · Alert... · Buy / track ▾ · Open on Wowhead
│   ├─ Línea de decisión + (Pro) 8 tarjetas
│   └─ Pestañas: Sell · Price chart · Order book · Analysis · Compare auction houses · All statistics
├─ Barra de estado: [progreso de tarea → Log] [mensaje] [Wowhead names] [Data: hh:mm / ⚠ Old data] [API: N requests]
├─ Ventanas/diálogos: First-time setup (4 pasos) · Reconfigure · TradeDialog (buy list / paper / purchase) ·
│   AlertDialog · Export (guardar archivo) · Keyboard shortcuts (F1) · confirmaciones (Clear buy list,
│   Clear database, Delete downloads, Unify, Move data, Import settings) · Prepare test session · Evidence package
└─ Bandeja del sistema: Open window · Download now · Check in-game scans now · Open data folder · Quit
     + notificaciones "flips" y "price alert" (clic → Watchlist)
```

Datos estructurales [Verificado en código, `main_window.py:44-84`]: **8 destinos** (5 + 3), **23 subpáginas**, **20 páginas** más la ficha de ítem. Hay **30 pestañas internas** de tercer nivel (sin contar Settings) y **13+1 pestañas en Settings**. Profundidad máxima: destino → subpágina → pestaña interna → tarjeta → ventana Reconfigure → Settings (pestaña concreta) = **5 saltos**.

### 1.2 Destinos y subpáginas

Frecuencia = estimación mía de uso por un jugador activo (**[Hipótesis]**). Importancia y riesgo de error son mi juicio.

| Destino › Subpágina | Archivo / página | Objetivo del usuario | Acción principal | Secundarias | Información mostrada | Dependencias | Accesos | Frecuencia (est.) | Import. | Riesgo error | Solapes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Today | page_home.py:63 | ¿Qué hago ahora? | Doble clic: actuar (assistant/ficha/My auctions) | Add the Sell rows to the sell queue; menú contextual | Push a Price Broker, avisos, 5 tarjetas, lista priorizada Repost/Alert/Sell/Buy | API, Price Broker (bolsas), Scanner (mis subastas), stats | Ctrl+1, arranque, barra lateral | Cada sesión, muchas veces | Muy alta | Medio (prioriza por oro, mezcla compra y venta) | My auctions, In your bags, Flips, Watchlist |
| Sell › My auctions | page_myauctions.py:25 | ¿Están bien de precio mis subastas? | Add to sell queue / Sell (assistant) | Analyse again, Pro | 6 tarjetas (Listed, Need attention, Expected gold, Gold made 7/30 d, Sold 30 d); 4 pestañas | Escaneo in-game + descarga + buzón | Tarjeta To fix, filas Repost de Today, Ctrl+2 | Diaria, alta | Muy alta | Medio | Today; "My results"/"Selling results" ≈ Results |
| Sell › In your bags | page_portfolio.py (Holdings) | ¿Qué tengo que vale la pena vender? | Add to sell queue / Sell | Filtro Character | Tabla holdings **y además** Period + 5 tarjetas de cartera (Profit made, Cash flow, Paper trades) | Price Broker (bolsas, banco, correo) | Tarjeta Worth selling, Ctrl+2 | Diaria | Alta | Bajo | Today "Sell" |
| Sell › Sell queue | page_sellqueue.py:14 | Ordenar lo que Price Broker publica | Send to Price Broker now | Remove selected, Clear the queue (sin confirmar) | Cola ordenada | Price Broker | Ctrl+2, menús "Add to sell queue" | Diaria | Alta | Medio (Clear sin confirmar) | Today (botón) |
| Buy › Flips | page_lists.py:26 | ¿Qué compro para revender? | Menú: Add to the buy list… | Confidence A/B/C, near misses, Pro, Budget picker (Add selected/all), Vendor, Between AH | Lista de flips + panel de presupuesto | stats, flipping | Tarjeta Flips to buy, badge, Ctrl+3 | Diaria | Muy alta | **Alto** (decisión de compra) | Today "Buy"; notificación; ficha "Flip" |
| Buy › Buy list | page_portfolio.py (Buy list, Purchases) | Gestionar lo que AF-Buy compra / registrar compras | Remove selected / Remove not for sale | Clear buy list…, Record a purchase… | Lista, estado "For sale now"; compras | Price Broker (export) | Ctrl+3; mensajes "Buy, Buy list" | Diaria/semanal | Alta | Medio | Craft list (Crafting), Budget picker |
| Buy › Crafting | page_crafting.py:43 | ¿Qué receta paga? | Add to craft list | Filtros, Crafts, Buy list for: (personajes), Send | Tabla de 30 columnas; Selected recipe; Craft list | Recetas capturadas por PB, TSM, order book | Ctrl+3 | Semanal (profesionales) | Media | Medio | Shuffle (mismo coste) |
| Buy › Crafting Shuffle | page_shuffle.py:20 | Craft → disenchant → vender materiales | Open on the Crafting page | Refresh, filtros | Márgenes de shuffle | TSM disenchant | Ctrl+3 | Ocasional | Baja-media | Medio | Crafting |
| Buy › Watchlist | page_lists.py:443 | Seguir ítems y avisos de precio | Alert… | Open item sheet, Stop following | Precio vs usual, alertas | stats | Notificación de alerta, Ctrl+3 | Semanal | Media | Bajo | Today "Alert" |
| Results › Profit | page_portfolio.py | ¿Cuánto gané con el comercio? | (consulta) | Period, Paper trades › Delete | 5 tarjetas + by item / by day / paper | compras + buzón | Tarjeta Made in 7 days | Semanal | Alta | Medio (varias definiciones) | Gold, My auctions, My flips |
| Results › Gold | page_gold.py:33 | ¿Cómo evoluciona mi oro y de dónde viene? | (consulta) | Period, fechas, Characters, Realm, Faction, Source, Bars | 6 tarjetas + 7 pestañas | Ledger de PB ≥1.11 | Ctrl+4 | Semanal | Media | Bajo | Profit (Profit by day) |
| Results › My flips | page_lists.py (My flips) | ¿Cómo acabaron mis flips? | Open item sheet | **(filtros heredados de Flips)** | 5 tarjetas + tabla de flips reales | Compras + buzón | Ctrl+4 | Semanal | Alta | Bajo | Profit, Buy list › Purchases |
| Results › App accuracy | page_checks.py:184 | ¿Puedo fiarme de la app? | Reconfigure (por tarjeta) | Compute readiness, Validation Center, Formulas | Strip de estado + 6 pestañas de tarjetas | journal, backtests, ledger | Ctrl+4 | Rara (jugador); frecuente (PO/analista) | Media | Medio (Reconfigure toca Settings) | Validation Center, Help |
| Explore › Market | page_market.py:44 | Explorar todo lo listado | Doble clic → ficha | Filter, One row per modifier, menú (buy list, purchase, follow) | Items, Overview (todas las casas, best sellers) | stats | Ctrl+5 | Ocasional | Media | Bajo | Auction browser |
| Explore › Auction browser | page_auctions.py:430 | Ver subastas de una descarga concreta | Seleccionar descarga → subasta | Latest/Last N/All, Book at that time | Subastas nuevas o desaparecidas | descargas | Ctrl+5; texto de Downloads | Rara | Baja | Bajo | Market, Downloads |
| Data & health › Downloads | page_downloads.py:25 | ¿Va la descarga? | Download now | – | 4 tarjetas, casa por casa | API | Tile Download API (si está ocupado), Ctrl+6 | Rara | Media | Bajo | Tile, barra de estado |
| › Validation Center | page_validation.py:21 | (PO) pruebas, evidencias, aceptación | Prepare test session | Compute readiness, Build evidence package, Record review/acceptance | HTML de estado | Test Center del addon | Botón en App accuracy | Rara (jugador ≈ 0) | Baja para el jugador | **Alto** (registra decisiones de PO) | App accuracy › Model Lab |
| › Sync & health | page_synchealth.py:17 | ¿Están sincronizados juego y app? | Refresh | – | HTML de estado + tarjeta "ops week" | archivos del addon | Ctrl+6 | Rara | Media | Bajo | In-game scans, tiles |
| › In-game scans | page_ingame.py:62 | ¿Se importan y emparejan mis escaneos? | Check now | Copied files, menú (API auction details) | Tarjetas + escaneos + emparejado | Scanner | Tile Import in-game, tarjeta In game, badge | Ocasional | Media | Bajo | Sync & health |
| › Log | page_log.py:28 | ¿Qué hace la app? | Clear | Open log file, Activate profiling | Registro | – | Clic en la barra de estado | Rara | Baja | Bajo | – |
| › Database | page_tools.py:32 | Mantenimiento | Clear database… / Delete selected… | Wowhead names, Unify…, **Events on the item charts**, Open data folder/log | Grupos | – | Ctrl+6 | Muy rara | Baja | **Alto** (borrados) | Bandeja (Open data folder) |
| Settings | page_settings.py:43 | Configurar | Save settings | Simple/Advanced, First-time setup…, Undo, Open/Reload config.json | Simple 4 grupos; Advanced 13 pestañas + búsqueda | config.json, prefs.json | Ctrl+7, tiles, avisos | Semanal→rara | Alta | Medio | Reconfigure, Methodology "Open settings" |
| Help › Formulas & methodology | page_methodology.py:12 | Entender cálculos | Save as HTML… | Open settings | 46 secciones | methodology.py | Ctrl+8, botones en App accuracy | Rara | Media | Bajo | App accuracy › Learn |

### 1.3 Pestañas internas (3.er nivel) y qué se ve en cada subpágina

| Página | Pestañas (orden real) | Visibles en | Fuente |
|---|---|---|---|
| myauctions | Listed now · Ended lately · My results (30 days) · Selling results | Sell › My auctions | page_myauctions.py:107-139 |
| portfolio | Holdings · Profit by item · Profit by day · Paper trades · Buy list · Purchases | Sell › In your bags (Holdings); Buy › Buy list (Buy list, Purchases); Results › Profit (Profit by item, Profit by day, Paper trades) | page_portfolio.py:254-257; main_window.py:48,52,57 |
| opportunities | Flips (+ Budget picker) · Vendor · Between auction houses · My flips | Buy › Flips (3 primeras); Results › My flips (la última) | page_lists.py:189-196; main_window.py:51,59 |
| crafting | Selected recipe · Craft list | Buy › Crafting | page_crafting.py:304-306 |
| market | Items · Overview | Explore › Market | page_market.py:95-97 |
| gold | Overview · By source · Characters · Top items · Zones · By day · Ledger | Results › Gold | page_gold.py:240-243 |
| checks | Market data · Forecasts · Strategy · Economic performance · Model Lab · Learn | Results › App accuracy | accuracy.py:65-71; page_checks.py:258-261 |
| item (ficha) | Sell · Price chart · Order book · Analysis · Compare auction houses · All statistics | Ficha | page_item.py:84, 206-215 |
| settings | Vista Simple (Your game, Selling, Buying (flipping), Window) / Advanced (13 pestañas) | Settings | page_settings.py:83-103; tuning.py:56-85; settings_simple.py:44-48 |

**Lo que NO cambia al repartir una página** [Verificado en código]: `_show_inner_tabs` (`main_window.py:290-302`) solo cambia el título y oculta pestañas. El **subtítulo**, la **barra de filtros**, las **tarjetas** y los botones de cabecera son de la página y aparecen en todos los destinos. Consecuencias:
- Sell › In your bags, Buy › Buy list y Buy › Purchases muestran "Period: Last 30 days" y las tarjetas *Holdings worth, Not yet made, Profit made, Cash flow, Paper trades* (`page_portfolio.py:91-117`). Su subtítulo es "What you hold and what you made…" (`:86`).
- Results › My flips muestra "Confidence: A B C", "Show near misses" y el interruptor Pro (`page_lists.py:39-58`). El subtítulo habla de Flips, Vendor, Between auction houses y del Budget picker (`:28-35`).

### 1.4 Ficha de ítem (page_item.py)

| Elemento | Acción | Notas |
|---|---|---|
| ← Back | `window.back()` | Solo existe aquí. Alt+Left global (main_window.py:363) |
| Modifier | cambia sufijo | Oculto si no hay sufijos |
| Add to sell queue (Primary) | toda la existencia al precio de PB | Botón primario de la ficha, **también cuando llegas desde Flips** |
| ☆ Follow | watchlist | "Follow" |
| Alert… | AlertDialog | |
| Buy / track ▾ | Add to the buy list… / Follow on paper… / Record a purchase… | "Follow on paper" ≠ Follow |
| Open on Wowhead | navegador | |
| Tarjetas (8) | – | Solo en vista Pro (`page_item.py:198-201`) |
| Pestañas | Sell (posting assistant) · Price chart · Order book · Analysis · Compare auction houses · All statistics | Si `tab=None` se queda en la **última pestaña usada** (page_item.py:360-365) |

### 1.5 Diálogos y ventanas

| Ventana | Archivo | Cómo se abre | Propósito | Riesgo |
|---|---|---|---|---|
| First-time setup (4 pasos: Your WoW folder, Install the addons, Battle.net API keys, Scan once) | setup_wizard.py:24, 258 | Primer arranque (`first_run_check`), Settings › First-time setup… | Onboarding | Medio |
| Reconfigure (no modal) | reconfigure_window.py | Botón de tarjeta naranja o roja en App accuracy | Explicar y proponer cambios de Settings | Medio: escribe en el formulario de Settings |
| TradeDialog | page_portfolio.py:26, 59 | Menús "Add to the buy list…", "Follow on paper…", "Record a purchase…" (Flips, Market, ficha) | Registrar intención o compra | Medio |
| AlertDialog | page_item.py:58 | Watchlist › Alert…, ficha › Alert… | Umbral de alerta | Bajo |
| Export | widgets.py:633 | Ctrl+E, menú de cabecera o fila "Export to Excel / CSV..." | Exportar tabla | Bajo |
| Keyboard shortcuts | main_window.py:543 | F1 | Lista de atajos | – |
| Confirmaciones | page_portfolio.py:362; page_tools.py:131-137, 312-319; app.py:215-227, 472-520; page_settings.py:925-939 | Clear buy list, Clear database, Delete downloads, Unify, Move data, Import settings | Proteger | (Clear the queue **no** confirma: page_sellqueue.py:70-72) |
| Prepare test session / Build evidence package / Record review / Record acceptance | page_validation.py:40-57 | Validation Center | Gobierno de pruebas | Alto para el jugador (no es su tarea) |

### 1.6 Menús contextuales (clic derecho)

| Dónde | Opciones | Fuente |
|---|---|---|
| Todas las DataTable, cabecera | columnas, Default columns, Default column order, Pro columns (every table), Export to Excel / CSV... | widgets.py:457-487 |
| Todas las DataTable, fila | [opciones propias] + Pro columns + Export | widgets.py:615-629 |
| Today | Add to sell queue (Price Broker), Open the item sheet, Sell (posting assistant) | page_home.py:120-125 |
| My auctions (4 tablas) | Add to sell queue (Price Broker), Open item sheet, Sell (posting assistant) | page_myauctions.py:407-412 |
| In your bags | Add to sell queue (Price Broker), Sell (posting assistant) | page_portfolio.py:130-134 |
| Sell queue | Remove from the queue, Open the item sheet | page_sellqueue.py:34-36 |
| Flips / Vendor / Between / Budget picks | Open item sheet, Order book, Add to the buy list…, Follow on paper…, Record a purchase…, Follow (watchlist) | page_lists.py:342-351 |
| My flips | Open item sheet | page_lists.py:160-161 |
| Buy list | Remove from the buy list | page_portfolio.py:169 |
| Purchases, Paper trades | Delete | page_portfolio.py:156, 177 |
| Watchlist | Open item sheet, Alert…, Stop following | page_lists.py:475-477 |
| Crafting | Add to craft list, Open item sheet, Order book, Recipe item: order book | page_crafting.py:551-560 |
| Shuffle | Open item sheet, Order book, Open on the Crafting page | page_shuffle.py:304-307 |
| Market | Open item sheet, Sell (posting assistant), Add to the buy list…, Record a purchase…, Follow (watchlist) | page_market.py:101-109 |
| Auction browser | Item sheet, Book at that time, Follow (watchlist) | page_auctions.py:614-618 |
| In-game scans | Open item sheet, Order book (with sellers), API auction details, Follow (watchlist) | page_ingame.py:189-197 |
| Tiles de la barra lateral | ver 1.7 | main_window.py:219-232 |
| Bandeja | Open window, Download now, Check in-game scans now, Open data folder, Quit | app.py:645-651 |

### 1.7 Acciones globales: búsqueda, barra de estado, tiles, bandeja, atajos

| Elemento | Comportamiento | Fuente |
|---|---|---|
| Búsqueda global | Solo ítems (nombre o ID, ≥2 caracteres), 20 resultados, Enter = primer resultado → ficha | main_window.py:315-325, 395-423 |
| Tile Download API | Clic: descargar (si está en curso → Downloads). Menú: Download now, Open Downloads (Data & health) | main_window.py:224-227, 843-850 |
| Tile Import in-game | Clic: comprobar archivos (sin configurar → Settings; ocupado → In-game scans). Menú: Check the addon files now, Open In-game scans, Open the addon files folder, Choose the folders in Settings | main_window.py:228-233, 852-860 |
| Tiles Scanner / Price Broker | Muestran la versión; clic = instalar la actualización o ir a Settings. Menú: Check for new versions now, Open Settings (WoW addon) | main_window.py:218-223, 805-841 |
| Pie de barra lateral | "Showing: <casa>"; tooltip "Change it in Settings > Window" | main_window.py:207-211, 892 |
| Badges | Sell/My auctions (attention), Buy/Flips (flip_count), Buy/Watchlist (alertas), Data/In-game scans ("N new") | main_window.py:862-891 |
| Barra de estado | progreso (clic → Log), mensaje, Wowhead names, "Data: hh:mm" / "⚠ Old data", "API: N requests in the last hour" | main_window.py:330-353, 639-667 |
| Luz de datos por página | rojo/naranja/verde con tooltip | page.py:40-46; freshness.py |
| Atajos | Ctrl+F, F5, Ctrl+D, Ctrl+E, Alt+Left, Ctrl+L, F1 (atajos), Ctrl+Q, Ctrl+1…8 | main_window.py:355-368; page_settings.py:30-40 |
| Bandeja: notificaciones | "flips" y "price alert"; **clic → Watchlist en ambos casos** | app.py:624-639, 656 |
| Cerrar ventana | Se oculta en la bandeja si `hide_on_close` | main_window.py:895-902 |

### 1.8 Settings (detalle)

- Cabecera: **7 botones** (Simple, Advanced, First-time setup…, Undo changes, Open config.json, Reload config.json, Save settings) (`page_settings.py:51-76`). [Verificado en código]
- Simple: Your game (casa + Change…, personajes, AddOns folder, Install / update both addons), Selling, Buying (flipping) (Budget, Risk preset…), Window (`settings_simple.py:44-48`).
- Advanced: búsqueda + General (Battle.net API, Downloads, What to download, **Your auction houses**, Wowhead), Files and addons (Files, Scanner, Price Broker: Send prices now…), Window (Theme, Item names, **My auction house**, **Auction house shown now**, Tables/Pro, Reset column order, Shortcuts) + 10 grupos de parámetros (`tuning.py:56-85`).
- La casa de subastas aparece en **tres sitios** y el interruptor Pro en **cuatro** (barra de Flips, cabecera de My auctions, Settings › Window › Tables y el menú contextual de cualquier tabla).

### 1.9 Data & health y mantenimiento: qué hay en cada sitio

| Subpágina | Contenido real | Naturaleza |
|---|---|---|
| Downloads | Estado de la descarga en curso o la última, casa por casa, peticiones a la API | Operación (rara) |
| In-game scans | Importación y emparejado de los escaneos del Scanner | Operación / diagnóstico |
| Sync & health | Archivos, evidencias, recibos y escaneos entre juego y app; tarjeta "ops week" | Diagnóstico |
| Validation Center | Test Center, evidence packages, revisión independiente, aceptación de PO, readiness | **Gobierno de desarrollo** |
| Log | Registro y profiling | Soporte |
| Database (título "Maintenance") | Wowhead names, Unify auction houses, **Events on the item charts**, archivos, gestión de descargas, Clear database | Administración, más **una función de análisis mal ubicada** (los eventos del gráfico) |

---

## 2. Auditoría crítica de la arquitectura de información

| Criterio | Diagnóstico | Evidencia |
|---|---|---|
| Número de entradas de primer nivel | 8 + encabezado "APP". Es razonable (entre 7±2). Bien. | main_window.py:44-75 |
| Profundidad | 3 niveles fijos (destino › subpágina › pestaña). Llega a 5 en App accuracy (› tarjeta › Reconfigure › Settings). La ficha de ítem queda fuera de la jerarquía. Buy tiene 5 subpáginas y Flips 3 pestañas, así que dentro de un destino hay hasta **9 vistas**. | main_window.py:50-55 |
| Coherencia de agrupación | Mixta. Sell y Buy se agrupan por **verbo** (bien), Results por **resultado** (bien), pero dentro de Results conviven el rendimiento comercial y la **meta-evaluación del modelo** (App accuracy). Crafting está dentro de Buy aunque es producción. La Database guarda los eventos del gráfico. | §1.2, §1.9 |
| Orden | Today › Sell › Buy sigue la prioridad diaria (primero arreglar subastas). Bien. Dentro de Buy, Watchlist va al final aunque genera alertas en Today. | main_window.py:45-55 |
| Visibilidad de lo importante | Los badges y Today funcionan. Pero el **push app → juego** (el paso que convierte el análisis en oro) no tiene tile, y la casa de subastas activa solo se ve en el pie gris. | A-05, A-09 |
| Diario frente a administración | Separados por "APP" (bien). Pero en la zona diaria se cuelan App accuracy (Model Lab), y en la zona admin el badge "N new" de escaneos reclama atención por un evento rutinario. | A-04, A-10 |
| Análisis frente a ejecución | Today, Sell queue y Buy list son ejecución. Flips mezcla análisis (columnas Pro) y ejecución (Budget picker → Add all) en la misma vista, y eso está bien. La ficha de ítem tiene el botón primario "Add to sell queue" aunque llegues para comprar. | page_item.py:161-169 |
| Terminología | Inconsistente: Follow / Follow on paper / ☆ Follow; Database ≠ Maintenance; Downloads ≠ Download status; "Sell" (pestaña) = posting assistant; "Results" frente a "My results (30 days)" frente a "Selling results"; referencias a "Opportunities", "Advice", "Checks of the method", "Portfolio", "Item analysis" que no existen como nombres visibles. | A-07 |
| Duplicados | Compute readiness (App accuracy + Validation Center); Send prices (Sell queue, Settings, Crafting); Pro (4 sitios); casa (3 sitios); Budget (Simple + Flips); Gold by source / Selling results (App accuracy › Economic + Gold + My auctions). | A-03, A-12 |
| Funciones fragmentadas | Portfolio (3 destinos), Opportunities (2), "resultados" (5 sitios), lista de compra (3 sitios), sincronización (tiles + 3 páginas + Today). | A-01, A-03, A-06, A-09 |
| Opciones ocultas | Menús de los tiles solo con clic derecho; Budget picker bajo la lista; tarjetas de la ficha solo en Pro; casa en Advanced › Window; glosario en App accuracy › Learn. | A-05, A-11 |
| Capacidad de crecimiento | Buy está saturado (5 subpáginas). Results va a crecer (journal, A/B). Help ya no escala (46 secciones lineales). Data & health tiene 6 subpáginas. El patrón "página repartida" no escala. Retail (plan de memoria) añadiría un "perfil de juego" que hoy no tiene sitio. | memoria `retail-plan` |
| Modelo mental del jugador | El jugador piensa en **ciclo**: buscar ganga → lista → comprar en el juego → revender → ver resultado; y **producir**: materiales → craft → vender. Hoy el ciclo de flip cruza Buy › Flips → Buy › Buy list → (juego) → Buy › Buy list › Purchases → Sell (posición abierta sin vista propia) → Results › My flips. Son 4 sitios y la posición abierta no tiene hogar. | A-18 |

---

## 3. Respuestas explícitas a las preguntas del encargo

**P1. My flips en Results frente a Flips en Buy.** Ahora mismo My flips es la cuarta pestaña de la página Opportunities, visible en Results. Arrastra los filtros de confianza y el subtítulo de Flips (A-01). Conceptualmente, **un flip cerrado es un resultado**, así que Results es correcto. Lo que falla es que **un flip abierto (unidades "Left") es inventario que hay que vender**, y hoy no aparece en Sell. Recomiendo: (a) sacar My flips a una página propia sin los filtros de Flips; (b) en Results › Trades mostrar los flips cerrados junto con Selling results y Paper trades; (c) que las posiciones abiertas aparezcan en Sell (In your bags con la marca "flip" y el coste) y en una vista "Open positions". Desde Buy › Flips, un enlace "See how your flips ended →" basta para el bucle de aprendizaje.

**P2. ¿Purchases y Buy list juntas?** Buy list es **intención** (lo que AF-Buy comprará) y Purchases es **registro** (lo que ya compraste). Tenerlas juntas ayuda a cuadrar lo planeado con lo hecho, pero Purchases alimenta coste FIFO, Profit y My flips, así que su sitio natural es el libro de resultados. Recomiendo: Buy › Shopping list (con secciones Flips / Buy list / Crafting, ver P4 y A-06) y **Purchases en Results › Ledger** (junto a ventas), con "Record a purchase…" disponible también desde la lista de la compra.

**P3. Watchlist: ubicación e identidad.** Hoy es "Items you follow… alert when the price falls", en Buy. Su función real es **seguimiento de precios**, útil para comprar y para vender. Sus alertas ya llegan a Today y a la notificación. Recomiendo moverla a **Market › Watchlist** (explorar y seguir el mercado), renombrar la acción de forma única como "Watch" o "Add to watchlist" (no "Follow", ver A-07) y dejar que las alertas sigan apareciendo en Today. Si el PO prefiere mantener Buy por la frecuencia, aceptable como mínimo: renombrar a "Price alerts".

**P4. ¿Separar Crafting y Crafting Shuffle?** No como destinos hermanos. Shuffle comparte el coste de Crafting ("The craft cost is the same as on the Crafting page", `page_shuffle.py:24`) y su menú lleva a "Open on the Crafting page". Es **una lente** sobre las recetas (mejor uso = disenchant). Recomiendo: Crafting con pestañas **Recipes · Shuffle · Craft list** (y que "Best use" filtre).

**P5. ¿Crafting merece espacio propio?** Sí, por tres razones. (1) Es otro flujo (producción, con personajes y profesiones). (2) Su lista alimenta el AF-Buy por personaje, que es un concepto distinto del Buy list por mercado. (3) Liberaría Buy, que hoy tiene 5 subpáginas. Destino **Craft** (Ctrl+4), con badge opcional "recipes that pay at 80 %". Para jugadores sin profesiones se podría ocultar desde Settings, pero no lo recomiendo por defecto.

**P6. Market frente a Auction browser.** Market = **estado agregado actual** por ítem (estadísticas). Auction browser = **subastas individuales de una descarga concreta** (forense: New / Disappeared, "Book at that time"). Los nombres no transmiten esa diferencia. Recomiendo: Market (Items, Overview, Watchlist) y Auction browser renombrado a **"Download history"** o "Snapshots", como pestaña avanzada de Market o en Data. El propio subtítulo de Downloads ya remite a él ("To see the stored downloads… open Auction browser", `page_downloads.py:27-28`), así que conceptualmente es de datos.

**P7. ¿Se entiende Profit frente a Gold?** No sin leer los tooltips. Profit = resultado **comercial** (ventas tras el corte − coste FIFO; cash flow). Gold = **libro de todo el oro** (loot, quests, reparaciones, vuelos, subasta…). Recomiendo renombrar: **"Trading profit"** y **"Gold ledger"**, con una frase fija bajo cada título ("Only auction trading" / "Every gold in and out, all sources") y una tarjeta de reconciliación en Gold: "of which auction trading: X (see Trading profit)". Ver A-03.

**P8. ¿Dónde debe vivir el inventario del jugador?** Hoy está en Sell › In your bags. Para el **trabajo** (vender) es correcto. Para el **patrimonio** (valor, coste, no realizado) aparece en las tarjetas de Profit. Recomiendo: mantener **Sell › Inventory** (renombrar "In your bags" porque incluye banco y correo: `page_portfolio.py:121-123`), quitar de ahí las tarjetas de periodo y añadir la columna "Flip / cost" para las posiciones abiertas. El valor total va a Results › Overview.

**P9. ¿Dónde gestionar el capital invertido?** Hoy no existe como concepto. Está repartido: tarjetas "Holdings worth / Not yet made" (Profit), "Left / Stock value" (My flips), compromisos del Buy list (Most to pay × Units), Budget (Simple y Budget picker) y Gold now (Gold). Recomiendo una tarjeta o vista **"Capital"** en Results › Overview: Gold now + Stock at cost + Stock at value + Committed in shopping list, con el **Budget** editable allí (y la referencia en Flips). Así se contesta "¿cuánto tengo metido y cuánto puedo gastar?".

**P10. ¿Oportunidades de compra e inversiones activas en un solo flujo?** Recomiendo **un flujo enlazado, no una pantalla única**. Las oportunidades son de exploración rápida (cientos de filas) y las posiciones activas son pocas y de seguimiento. Propuesta: un "pipeline" visible con contadores en Today y en la cabecera de Buy: *Deals (N) → Shopping list (N) → Bought, not posted (N) → Posted (N) → Closed (Results)*, donde cada eslabón es un enlace a su vista. Esto da la continuidad del modelo mental sin construir una mega-pantalla.

**P11. App accuracy: ¿resultados, análisis o diagnóstico?** Es **diagnóstico y meta-análisis** ("How right the app's numbers are", `page_checks.py:186`). Las pestañas Model Lab y Learn y los términos (champion, challengers, Tracks A-E, preregistration, readiness gate) son de laboratorio. Recomiendo dividirla: (a) para el jugador, un **resumen de fiabilidad** de 3-4 indicadores ("Are the sell chances right?", "Promised vs achieved", "Did the advice make gold?") como pestaña **Results › Reliability** o tarjeta en Overview; (b) el resto (Market data, Strategy, Model Lab) en una zona **Lab** visible solo con "Developer tools" activado, junto con Validation Center. Learn se va a Help (glosario).

**P12. Validation Center, Sync & health, Downloads, In-game scans.** Cuatro páginas para tres preguntas: "¿llegan los datos?" (Downloads, In-game scans), "¿está sincronizado el juego?" (Sync & health, In-game scans) y "¿está validado el producto?" (Validation Center). Recomiendo: **Data › Status** (una sola página con tres bloques: Blizzard API → app, Game → app, App → game; cada uno con último momento, estado y acción), con pestañas de detalle Downloads, In-game scans, Addon sync y Log. **Validation Center pasa a Lab** (modo desarrollador).

**P13. ¿Demasiadas funciones técnicas visibles?** Sí. Validation Center (aceptación de PO), Model Lab, Compute readiness ×2, "API: N requests in the last hour" fijo en la barra de estado, "Activate profiling", Unify auction houses, la mitad de Help como registro de PR, tarjetas con "[?] Arrives in G5". Para el jugador principal es ruido que **erosiona la confianza** ("¿esto está a medias?"). Recomiendo un interruptor **Settings › Advanced › General › "Show developer tools"** (desactivado por defecto; activado en la instalación del PO). Ver A-04.

**P14. Organización de Settings.** Lo bueno: Simple/Advanced, la búsqueda y la ventana Reconfigure enlazando a la pestaña exacta. Lo malo: 13 pestañas que mezclan configuración de la app (cuenta, carpetas, ventana) con 10 grupos de **parámetros del modelo**; la casa en 3 sitios; 7 botones en la cabecera; y los atajos dentro de Settings › Window. Recomiendo: Settings = **Simple | Account & files | Window | Model parameters ▸ (10 grupos como lista lateral)**. "Open/Reload config.json" pasa a un menú "⋯". La casa sale de Settings (P17).

**P15. ¿Basta con la Ayuda?** No. Un solo documento de 46 secciones donde las 25-46 son registro de cambios técnicos ("Phase 0, PR 10F", "10G.2-C") (`methodology.py`). No hay "Getting started", ni glosario en Help (está en App accuracy › Learn), ni ayuda contextual por página (salvo "More ▸" y algún botón), y F1 abre atajos en vez de ayuda. Recomiendo: Help con **Getting started · How the loop works (game ↔ app) · Glossary · Formulas & methodology · Shortcuts · Release notes (antes Phase 0/PR)**. Un "?" en cada página que lleve a su sección.

**P16. ¿Es intuitiva una página repartida entre destinos?** No tal como está implementada (A-01). El patrón de "una página interna con varias vistas" es válido para el código, pero el usuario ve cabeceras ajenas, tarjetas de periodo donde no aplican y un subtítulo de otra cosa. Además, como el widget es compartido, cambiar Period en Results › Profit también cambia las tarjetas que ves en Sell › In your bags [Verificado en código: un único `self.period`, `page_portfolio.py:94-99`]. Recomiendo páginas separadas (o una configuración de cabecera por subpágina).

**P17. ¿Selector global de casa de subastas en lugar de esconderlo en Settings?** Datos: el usuario tiene **una casa real** (EU 114, PvE Horde). La memoria del proyecto dice "user's real Horde house is 114" y "sells PvE Horde" (memoria `home-house`, `user-trading-prefs`), y los documentos repiten "only house 114 has data" (docs/audit). La app agrupa por facción y tipo de servidor (`homehouse.py:1-21`). Hay indicios de uso puntual de la casa neutral (docs/audit/18 §194, [Hipótesis] sobre la frecuencia real). Recomendación: **ni selector prominente ni escondido**. Un **chip de contexto en la barra superior**, "PvE Horde · EU ▾", que solo despliega las casas con datos, se muestra como texto si solo hay una y marca con un color distinto cuando la casa mostrada **no es la tuya** (riesgo: decidir precios mirando otra casa). Quitar "Auction house shown now" de Settings › Window y dejar "My auction house" solo en Simple › Your game y Advanced › General.

**P18. ¿Hay una forma fácil de volver al contexto anterior después de ver un ítem?** Parcialmente. Hay historial de 30 entradas, Alt+Left y un botón "← Back" solo en la ficha (`main_window.py:106, 444-448, 486-488`; `page_item.py:137-140`). Las páginas conservan su estado porque los widgets persisten. Pero: (a) la entrada "item" no guarda **qué** ítem, así que ítem A → buscar ítem B → Back te lleva a la página anterior a A, no a A (`here != (sid or "item")` evita apilar ítem → ítem) [Verificado en código]; (b) no hay Back fuera de la ficha ni botón de ratón "atrás" (no aparece `XButton1`); (c) una página marcada como "dirty" se recarga al volver y puede perder la selección [Hipótesis: depende de `set_rows`]. Ver A-08.

---

## 4. Hallazgos (A-xx)

Agrupados por causa raíz. Esfuerzo S/M/L relativo. Riesgo de regresión B/M/A.

### A-01 · P1 · Las páginas repartidas entre destinos arrastran cabecera, filtros, tarjetas y subtítulo ajenos
- **Evidencia [Verificado en código]:** `main_window.py:290-302` solo cambia `title_label` y la visibilidad de las pestañas. Portfolio pone Period y 5 tarjetas en la cabecera (`page_portfolio.py:91-117`), visibles en Sell › In your bags, Buy › Buy list y Results › Profit. Opportunities pone Confidence A/B/C, near misses y Pro (`page_lists.py:39-58`), visibles en Results › My flips. El subtítulo no cambia (`page.py:58-63`) y describe la página completa (`page_lists.py:28-35`, `page_portfolio.py:86-88`). Un único `self.period` controla las tres vistas.
- **Impacto:** en el "vistazo de segundos", el jugador ve "Profit made" o "Cash flow" en la página de bolsas y filtros de confianza que no hacen nada en My flips. Duda de qué filtra qué. Daña la credibilidad del resto de la UI.
- **Propuesta:** separar en páginas propias (Inventory, ShoppingList, Purchases, TradingProfit, MyFlips), reutilizando los widgets de tabla. Como alternativa mínima: una tabla por subpágina con `header_widgets`, `cards` y `subtitle` en `SUBS`.
- **Esfuerzo:** M. **Riesgo de regresión:** M (tests de navegación, prefs de columnas con la misma clave).

### A-02 · P1 · Las señales de flips no son coherentes entre superficies, y la notificación lleva al sitio equivocado (ver ALERTA-1)
- **Evidencia [Verificado en código]:** notificación y badge sin filtro de grade (`market.py:371-383`); Flips oculta C por defecto (`page_lists.py:41-46`); Today cuenta los flips entre los **10 primeros** (`page_home.py:217` `limit=10`, `:236-241`), así que la tarjeta "Flips to buy" satura en 10 mientras el badge dice N; clic en cualquier notificación → Watchlist (`app.py:656`).
- **Impacto:** tres números distintos para "flips buenos ahora" (tarjeta ≤10, badge N incluida C, lista "(k pass every check)"). La notificación empuja a comprar flips C sin contexto y su clic no lleva a ellos.
- **Propuesta:** una sola consulta "flips accionables" (mismos grades que la configuración por defecto de Flips) para tarjeta, badge y notificación; incluir la confianza en el texto de la notificación ("B"); clic en la notificación de flips → `buy/flips`, y en la de alertas → `buy/watchlist`; la tarjeta de Today con el recuento total.
- **Esfuerzo:** S. **Riesgo:** B.

### A-03 · P1 · "Resultados" está fragmentado y no hay una cifra canónica de ganancia
- **Evidencia [Verificado en código]:** Today "Made in 7 days" = cash flow (`page_home.py:91-92`); My auctions "Gold made, 7 days / 30 days", "My results (30 days)", "Selling results" con "Net earned" (`page_myauctions.py:46-48, 138-160`); Profit "Profit made" (FIFO) y "Cash flow" (`page_portfolio.py:110-114`); Gold "Net" (todas las fuentes) y "Net per hour played" (`page_gold.py:124-131`); My flips "Money won / lost" (`page_lists.py:172-175`); App accuracy › Economic performance "Gold by source", "Selling results", "INGPAH" (`accuracy.py:140-149`).
- **Impacto:** el jugador no puede responder "¿cuánto gané esta semana?" con un número. Dos cifras distintas para la misma semana generan desconfianza.
- **Propuesta:** Results › **Overview** con una sola cifra titular ("Trading profit, 7 days") y su desglose (Sales after cut − Cost − Lost deposits), enlazando a Trading profit, Gold ledger, Trades (My flips + Selling results + Paper trades) y Reliability. En Today, la tarjeta usa la misma definición y la misma etiqueta. En My auctions se quitan "Gold made 7/30" (se enlaza a Results).
- **Esfuerzo:** M. **Riesgo:** M.

### A-04 · P1 · Funciones de laboratorio y gobierno del producto expuestas al jugador, y App accuracy dentro de Results
- **Evidencia [Verificado en código]:** Validation Center: "Record acceptance — Your decision as Product Owner", "Record independent review", "Build evidence package" (`page_validation.py:48-57`); App accuracy › Model Lab: champion, Tracks A-E, readiness gate, "Challengers… [?] Arrives in G5" (`accuracy.py:153-162`); Compute readiness en dos páginas (`page_checks.py:225-232`, `page_validation.py:36-39`); "API: N requests in the last hour" siempre visible (`main_window.py:656`).
- **Impacto:** carga cognitiva y sensación de producto inacabado. El jugador puede "registrar una aceptación" sin entender qué es. App accuracy compite con Profit y Gold en la zona diaria.
- **Propuesta:** "Show developer tools" (desactivado por defecto) que muestra un destino **Lab** (App accuracy completo, Validation Center, profiling). Para el jugador queda Results › Reliability (resumen). La métrica de la API pasa al tooltip de "Data: hh:mm".
- **Esfuerzo:** M. **Riesgo:** B-M (el PO debe activar el modo en su instalación; los tests de checks referencian la ruta).

### A-05 · P2 · El contexto de casa de subastas está escondido y disperso, y un tooltip señala una ruta errónea
- **Evidencia [Verificado en código]:** el combo `self.market` no se añade a la barra (`main_window.py:311-326`) y se reubica en Settings › Advanced › Window "Auction house shown now" (`page_settings.py:297-302`); "My auction house" en la misma pestaña (`:288-293`); "Your auction houses" por facción en Advanced › General (`:250-262`); Simple "Your auction house — Change…" lleva a la búsqueda de Advanced (`settings_simple.py:66-69`); el pie dice "Change it in Settings > Window", pero hay que pasar primero por Advanced.
- **Impacto:** bajo en el día a día (una casa), pero cuando alguien cambia la casa mostrada (p. ej. la neutral) **no hay una señal fuerte** de que todas las páginas, la Sell queue y la Buy list filtran por esa casa (`page_sellqueue.py:61`, `page_home.py:154`). Riesgo de decidir con otra casa ([Hipótesis] de frecuencia).
- **Propuesta:** chip de contexto en la barra superior (P17), con aviso de color si no es tu casa; un único sitio de configuración de "mi casa".
- **Esfuerzo:** S. **Riesgo:** B.

### A-06 · P2 · La lista de la compra (AF-Buy) se alimenta desde tres sitios con dos conceptos de "buy list"
- **Evidencia [Verificado en código]:** Buy › Buy list (por mercado, `page_portfolio.py:159-170`); Budget picker "Add all to the buy list" (`page_lists.py:271-275`); Crafting › Craft list con "Buy list for:" por personaje (`page_crafting.py:270-277`). La columna "Bought from" de My flips distingue las secciones "Flips or Buy list; purchases for Crafting…" (`page_lists.py:153-156`).
- **Impacto:** el jugador no ve en un solo sitio "qué va a comprar mi AF-Buy". Los reactivos de crafting no aparecen en Buy list.
- **Propuesta:** **Shopping list** única con secciones Flips / Manual / Crafting (por personaje), que refleje exactamente lo que verá AF-Buy, con un botón "Send to game". Crafting › Craft list sigue siendo el planificador, pero enlaza a su sección.
- **Esfuerzo:** M. **Riesgo:** M (export a Price Broker).

### A-07 · P2 · Terminología inconsistente y nombres que no existen
- **Evidencia [Verificado en código]:**
  - "Follow (watchlist)", "Follow on paper…", "☆ Follow" (`page_lists.py:348-351`, `page_item.py:144, 156-158`): el mismo verbo para dos cosas distintas en el mismo menú.
  - Sidebar "Database" → título "Maintenance" (`main_window.py:72`, `page_tools.py:33`); "Downloads" → "Download status" (`page_downloads.py:26`).
  - Pestaña de la ficha "Sell" = "posting assistant" en los menús (`page_item.py:207, 216`).
  - "(Settings, Advice)" en la barra de estado (`main_window.py:655`), cuando la pestaña es "My auctions and alerts" (`tuning.py:71`).
  - "budget picker of the Opportunities page" (`settings_simple.py:128`).
  - "Item analysis" (`page_tools.py:63`); secciones de Help "Checks of the method", "Portfolio and profit" (`methodology.py:471, 912`).
  - "Results" (destino) frente a "My results (30 days)" (pestaña de Sell) frente a "Result" (columnas).
- **Impacto:** fricción y búsquedas fallidas, sobre todo al seguir instrucciones de tooltips.
- **Propuesta:** glosario de nombres canónicos: *Watch* (watchlist), *Paper trade*, *Posting assistant* (pestaña "Post"), *Maintenance*, *Downloads*. Pasar un test que verifique que cada referencia "Settings, X" o "Dest, Sub" existe en `SUBS` o `tuning.GROUPS`.
- **Esfuerzo:** S. **Riesgo:** B.

### A-08 · P2 · El historial y la vuelta atrás son incompletos, y la pestaña de la ficha no depende del contexto
- **Evidencia [Verificado en código]:** `history` guarda `"item"` sin id ni pestaña y no apila ítem → ítem (`main_window.py:444-448`); Back solo en la ficha (`page_item.py:137-140`); sin botón de ratón atrás; `show_item(tab=None)` conserva la última pestaña usada (`page_item.py:360-365`), así que desde Flips puede abrirse en "Sell".
- **Impacto:** al analizar 10-20 ítems seguidos (comparar sustitutos, reactivos) se pierde el hilo. Abrir un flip y encontrarte el posting assistant con "Add to sell queue" como botón primario confunde la intención (comprar o vender).
- **Propuesta:** entradas de historial `("item", id, suffix, tab)`; Back y Forward globales en la barra superior y XButton1/XButton2; pestaña por defecto según el origen (Buy → Order book/Analysis; Sell → Sell); botón primario de la ficha según el origen ("Add to the buy list" desde Buy).
- **Esfuerzo:** S-M. **Riesgo:** B.

### A-09 · P2 · La sincronización está incompleta en la barra lateral: falta app → juego
- **Evidencia [Verificado en código]:** hay tiles de Download API y de Import in-game (`main_window.py:224-233`), pero el envío de precios y colas a Price Broker solo aparece como línea en Today (`page_home.py:73-81`), botón en Sell queue (`page_sellqueue.py:48`), Settings › Files and addons "Send prices now" (`page_settings.py:465`) y Crafting (`page_crafting.py:687`). Los menús de los tiles solo se abren con clic derecho (`syncbuttons.py:101-108`). Los dos tiles de versión de addon ocupan espacio fijo aunque no haya nada que hacer.
- **Impacto:** el jugador no ve de un vistazo si el juego tiene los precios nuevos ("/reload pending"). Es justo el paso que convierte el análisis en oro.
- **Propuesta:** tres tiles con flujo explícito: **Blizzard → app**, **Game → app**, **App → game** ("Sent hh:mm · /reload"). Los tiles de versión se reducen a un indicador que solo aparece si hay actualización. Añadir "⋯" visible para el menú.
- **Esfuerzo:** S-M. **Riesgo:** B.

### A-10 · P2 · Data & health: 6 subpáginas solapadas, una función de análisis mal ubicada y un badge rutinario en la zona admin
- **Evidencia [Verificado en código]:** §1.9; "Events on the item charts" en Maintenance (`page_tools.py:60-78`); badge "(N new)" de escaneos en el destino admin (`main_window.py:878-879`).
- **Impacto:** para responder "¿está todo bien?" hay que abrir 3-4 páginas. Los eventos del gráfico (anotar "Phase 2 opens") no se encuentran donde se usan.
- **Propuesta:** Data › Status (resumen único) + detalle; los eventos pasan a la ficha › Price chart ("Add event…") o a Market; quitar el badge "new" (el tile ya informa) y dejar badge solo para **errores**.
- **Esfuerzo:** M. **Riesgo:** B.

### A-11 · P2 · Help insuficiente y mezclada con el registro de cambios
- **Evidencia [Verificado en código]:** un único destino › una página (`main_window.py:74`); 46 secciones, 22 con códigos de PR o fase (`methodology.py`, secciones 25-46); glosario y "six ideas" en App accuracy › Learn (`page_checks.py:258-275`); F1 = atajos (`main_window.py:365, 543`).
- **Impacto:** el instalador novato y el jugador no encuentran "cómo funciona el ciclo juego ↔ app". El analista sí encuentra fórmulas.
- **Propuesta:** ver P15. Mover las secciones de PR a "Release notes / Technical notes" (dentro de Lab si está activado).
- **Esfuerzo:** M (contenido). **Riesgo:** B.

### A-12 · P2 · Settings: la configuración de la app y los parámetros del modelo están mezclados, con controles duplicados
- **Evidencia [Verificado en código]:** 13 pestañas en Advanced (`page_settings.py:85-103`); casa ×3 (A-05); Pro ×4 (`page_lists.py:55`, `page_myauctions.py:38`, `page_settings.py:303`, `widgets.py:481, 623`); Budget ×2 (`settings_simple.py:127-131`, `page_lists.py:211-221`, el mismo pref `flip_budget`); cabecera de 7 botones; atajos en Window (`page_settings.py:311-312`).
- **Impacto:** encontrar un ajuste depende de la búsqueda; los duplicados son aceptables (escriben el mismo pref), pero no se ve cuál manda.
- **Propuesta:** P14. Pro solo en un sitio global (Settings › Window, y quizá un interruptor en la barra superior); los demás son accesos directos que **muestran el estado global**, no interruptores locales aparentes.
- **Esfuerzo:** M. **Riesgo:** M.

### A-13 · P2 · Buy está saturado y Crafting está mal ubicado
- **Evidencia [Verificado en código]:** Buy = 5 subpáginas + 3 pestañas en Flips + 2 en Buy list + 2 en Crafting (`main_window.py:50-55`). Shuffle depende de Crafting (`page_shuffle.py:24, 304-307`).
- **Impacto:** Buy es el destino con más vistas (11). El flipper ve recetas y el crafter ve flips.
- **Propuesta:** destino **Craft** (Recipes · Shuffle · Craft list) (P4, P5).
- **Esfuerzo:** S (navegación). **Riesgo:** B.

### A-14 · P2 · Inventario y capital no existen como conceptos de primera clase; la posición abierta no tiene hogar
- **Evidencia [Verificado en código]:** P8, P9; las unidades "Left" y "Stock value" de My flips (`page_lists.py:140-146`) no aparecen en Sell; In your bags no marca qué es de un flip ni su coste por fila (tiene columna Cost, `page_portfolio.py:127`, pero no el origen).
- **Impacto:** el jugador no sabe cuánto capital tiene inmovilizado en flips sin vender ni cuál vender primero.
- **Propuesta:** columna "From flip" y orden por antigüedad en Inventory; tarjeta Capital en Results › Overview; pipeline (P10).
- **Esfuerzo:** M. **Riesgo:** B-M.

### A-15 · P3 · Market y Auction browser se distinguen mal; Explore se queda corto
- **Evidencia [Verificado en código]:** P6; Overview de Market con "Every auction house" (`page_market.py:87-92`).
- **Propuesta:** Market (Items · Overview · Watchlist); Auction browser → "Download history" en Data (o pestaña avanzada).
- **Esfuerzo:** S. **Riesgo:** B.

### A-16 · P3 · Las acciones destructivas no siguen el mismo patrón
- **Evidencia [Verificado en código]:** "Clear the queue" sin confirmación (`page_sellqueue.py:45-47, 70-72`) frente a "Clear buy list…" que pregunta (`page_portfolio.py:201-202, 362`); Purchases › Delete y Paper trades › Delete borran sin confirmar (`page_portfolio.py:328-330`).
- **Propuesta:** el patrón "…" + confirmación, o "Undo" en la barra de estado, para todo lo que borra listas del usuario.
- **Esfuerzo:** S. **Riesgo:** B.

### A-17 · P3 · Búsqueda global solo de ítems; F1 no es ayuda
- **Evidencia [Verificado en código]:** `_search_typed` solo `search_items` (`main_window.py:395-407`); F1 → atajos (`:365`).
- **Propuesta:** la búsqueda también encuentra páginas y ajustes ("flip", "budget" → Settings › Flipping), lo que se conoce como command palette; F1 abre la sección de Help de la página actual; Ctrl+/ o "?" para atajos.
- **Esfuerzo:** M. **Riesgo:** B.

---

## 5. Lo que funciona y hay que conservar

- **5 destinos de trabajo + zona APP separada**, con orden por prioridad diaria (`main_window.py:39-75`). [Verificado en código]
- **Today como bandeja de acciones** priorizada por urgencia y luego por oro (`page_home.py:19-60`), con doble clic que lleva a la acción correcta (`:142-148`). Es el corazón del uso de "segundos".
- **Memoria de la última subpágina** por destino y Ctrl+N a ella (`main_window.py:368, 431`); **reanudar en la última página** (`:160`).
- **Badges de trabajo pendiente** (My auctions attention, Flips, alertas).
- **Tiles de sincronización** con estado, hora y menú: un buen patrón, solo le falta el tercer tile.
- **Luz de frescura por página** y el aviso "Old data" (`freshness.py`, `main_window.py:648-655`).
- **Simple/Advanced con búsqueda** en Settings, y **Reconfigure → la pestaña exacta**.
- **Menús contextuales consistentes** con "Open item sheet" casi en todas partes, y exportación universal (Ctrl+E).
- "More ▸" en los subtítulos: la explicación larga existe pero no estorba (`page.py:58-78`).

---

## 6. Posible problema económico (fuera de alcance, solo se registra)

- **Posible problema económico:** la notificación y el badge de flips no filtran por confianza (`market.py:371-383`), mientras la lista sí (`page_lists.py:41-46`). Si los flips C tienen peor resultado real, la notificación los promociona. Lo detallo como problema de IA en A-02. Que haya o no pérdida depende del rendimiento real por grade (verificable en My flips por grade, una columna que hoy está oculta por defecto). [Hipótesis sobre el impacto]

---

## 7. Propuesta independiente de IA objetivo

### 7.1 Principios
1. Un destino = una pregunta del jugador. Una subpágina = una página. Se acaban las páginas repartidas.
2. Ciclo visible: **Deals → Shopping list → Bought → Posted → Closed**, y **Recipes → Craft list → Crafted → Posted**.
3. Una cifra canónica por concepto (Trading profit, Gold, Capital) y un solo sitio donde vive.
4. Laboratorio y gobierno detrás de "Developer tools".
5. El contexto (casa, frescura, sincronización) está siempre visible y casi nunca hace falta tocarlo.

### 7.2 Árbol objetivo

```
Barra superior: [◀ ▶] [Search items, pages, settings (Ctrl+K/Ctrl+F)] [PvE Horde · EU ▾ (chip)] [Data 14:05 ●]
Barra lateral:
├─ Today                     Ctrl+1   bandeja de acciones + pipeline (Deals n · To buy n · Bought n · Posted n) + Reliability mini
├─ Sell                      Ctrl+2
│   ├─ My auctions           Listed now · Ended lately
│   ├─ Inventory             (antes In your bags; + From flip, Cost, Age)
│   └─ Post queue            (antes Sell queue; + Send to game)
├─ Buy                       Ctrl+3
│   ├─ Deals                 Flips (+ Budget picker) · Vendor · Between auction houses
│   └─ Shopping list         Flips · Manual · Crafting (por personaje) → igual que AF-Buy
├─ Craft                     Ctrl+4
│   ├─ Recipes
│   ├─ Shuffle
│   └─ Craft list
├─ Results                   Ctrl+5
│   ├─ Overview              Trading profit (canónico) · Capital · Gold now · Reliability (3-4 indicadores)
│   ├─ Trades                My flips · Selling results · Paper trades · My results (30 days)
│   ├─ Trading profit        By item · By day
│   ├─ Gold ledger           (pestañas actuales de Gold)
│   └─ Purchases             (registro; Record a purchase…)
├─ Market                    Ctrl+6
│   ├─ Items                 (+ Overview como pestaña)
│   └─ Watchlist             (alertas → Today)
├─ APP
├─ Data                      Ctrl+7   badge solo en error
│   ├─ Status                Blizzard → app · Game → app · App → game (un resumen)
│   ├─ Downloads             (+ Download history = antiguo Auction browser)
│   ├─ In-game scans
│   ├─ Addon sync            (antiguo Sync & health)
│   ├─ Log
│   └─ Maintenance
├─ Settings                  Ctrl+8   Simple · Account & files · Window · Model parameters ▸ (10 grupos)
├─ Help                      F1       Getting started · Game ↔ app loop · Glossary · Formulas · Shortcuts · Release notes
└─ [Lab]  (solo con Show developer tools)  App accuracy (completo) · Validation Center · Technical notes · Profiling
Tiles: [Blizzard → app] [Game → app] [App → game] (+ "Update available" solo si aplica)
Ficha de ítem: pestaña y botón primario según el origen; historial con id; Add event… en Price chart
```

Son 8 destinos visibles (igual que hoy) + Lab opcional. Buy pasa de 5 subpáginas a 2 y la profundidad máxima del jugador queda en 3.

### 7.3 Trazabilidad (función actual → destino propuesto)

| Actual | Propuesto | Nota |
|---|---|---|
| Today (todo) | Today | + pipeline, + mini Reliability; tarjeta "Made in 7 days" = Trading profit canónico |
| Sell › My auctions › Listed now / Ended lately | Sell › My auctions | igual |
| Sell › My auctions › My results (30 days) / Selling results | Results › Trades | resultados juntos |
| Sell › My auctions, tarjetas Gold made 7/30 | Results › Overview | quitar de Sell |
| Sell › In your bags | Sell › Inventory | sin Period ni tarjetas de cartera |
| Sell › Sell queue | Sell › Post queue | + estado App → game |
| Buy › Flips (Flips, Vendor, Between, Budget picker) | Buy › Deals | sin cambios funcionales |
| Buy › Buy list | Buy › Shopping list (Manual + Flips) | unificado |
| Buy › Buy list › Purchases | Results › Purchases | registro contable |
| Buy › Crafting (Selected recipe) | Craft › Recipes | |
| Buy › Crafting (Craft list) | Craft › Craft list (+ sección Crafting de Shopping list) | |
| Buy › Crafting Shuffle | Craft › Shuffle | |
| Buy › Watchlist | Market › Watchlist | alertas a Today |
| Results › Profit (by item/day) | Results › Trading profit | |
| Results › Profit › Paper trades | Results › Trades | |
| Results › Profit tarjetas (Holdings worth, Not yet made) | Results › Overview › Capital | |
| Results › Gold | Results › Gold ledger | renombrado |
| Results › My flips | Results › Trades (cerrados) + Sell › Inventory (abiertos) | |
| Results › App accuracy (Forecasts "promised", Economic) | Results › Overview › Reliability | resumen |
| Results › App accuracy (Market data, Strategy, Model Lab) | Lab › App accuracy | modo desarrollador |
| Results › App accuracy › Learn | Help › Glossary | |
| Explore › Market (Items, Overview) | Market › Items | |
| Explore › Auction browser | Data › Downloads › Download history | |
| Data & health › Downloads | Data › Downloads | |
| Data & health › In-game scans | Data › In-game scans | sin badge "new" |
| Data & health › Sync & health | Data › Addon sync + Data › Status | |
| Data & health › Validation Center | Lab › Validation Center | |
| Data & health › Log | Data › Log | |
| Data & health › Database (Maintenance) | Data › Maintenance | "Events on the item charts" → ficha › Price chart |
| Settings (Simple/Advanced, 13 pestañas) | Settings (Simple · Account & files · Window · Model parameters) | casa → chip; atajos → Help |
| Settings › Window › Auction house shown now | Chip de contexto en la barra superior | |
| Help › Formulas & methodology (1-24) | Help › Formulas | |
| Help › Formulas & methodology (25-46, PR/fase) | Lab › Technical notes (o Help › Release notes) | |
| Tiles Download API / Import in-game | Tiles Blizzard → app / Game → app | + tile App → game |
| Tiles Scanner / Price Broker | Indicador "Update available" (solo si aplica) | |
| Barra de estado "API: N requests" | Tooltip del indicador Data | |
| Ficha de ítem | Ficha (pestaña y primario según contexto; historial con id) | |
| Bandeja | Bandeja; clic en la notificación → destino correcto | A-02 |

### 7.4 Orden recomendado (impacto/esfuerzo)
1. A-02 (S): coherencia de flips y clic en la notificación.
2. A-07 (S) y A-05 (S): nombres y chip de casa.
3. A-01 (M): separar páginas repartidas (desbloquea 3, 6, 14).
4. A-04 (M): modo desarrollador / Lab.
5. A-03 + A-14 (M): Results › Overview canónico + Capital.
6. A-13, A-06 (S-M): destino Craft + Shopping list.
7. A-08, A-09, A-10, A-11, A-12 (S-M): historial, tiles, Data › Status, Help, Settings.

---

## 8. Notas de memoria usadas (procedencia)

Datos tomados de la memoria del proyecto (`/channel_private/MEMORY.md`), no del código:
- Casa real del usuario: EU 114 Horde (`home-house`); vende en PvE Horde (`user-trading-prefs`).
- Preferencia del usuario (2026-12-01): análisis y UI unificados por facción + tipo de servidor; detalle por casa solo para administración.
- Regla del PO: todo umbral configurable en Settings y "Formulas & methodology" siempre actualizado. Mi propuesta **no la contradice**: mueve las notas técnicas a otra sección, sin eliminarlas.
- El rediseño 2.0 en 5 destinos fue aprobado por el PO (`ux-redesign`). Lo conservo como base y discuto su implementación (páginas repartidas), no su intención.
