# 01. Inventario de la aplicación actual

**Estado:** auditoría del 20-12-2026 sobre `main` `e010d83` (app 2.0.572). Documento descriptivo: inventaría lo que existe hoy, sin valorarlo. La valoración está en [02](02_AUDITORIA_IA.md), [04](04_PANTALLAS.md) y [05](05_TABLAS_Y_VISUALIZACION.md). El destino de cada elemento en la alternativa recomendada está en [16](16_TRAZABILIDAD.md).

**Fuentes y etiquetas.** La base es [especialistas/A_IA.md](especialistas/A_IA.md) §1 y [especialistas/E_DESKTOP.md](especialistas/E_DESKTOP.md) §2.1, contrastada con `downloader/auction_forever/gui/main_window.py`. Las rutas de código son relativas a `downloader/auction_forever/`.
- [Código]: verificado leyendo el código.
- [Captura]: visto en una captura real de `main` con base de datos **ficticia** (Linux offscreen, fuentes Linux), en [capturas/actual/](capturas/actual/).
- [Especialista X]: dato tomado de un informe de especialista sin volver a verificarlo aquí.
- [Hipótesis]: inferencia no observada.

Las capturas de referencia son las de 1920 en tema oscuro; existen también en tema claro (`1920-claro/`), a 1366 (`1366/`) y con columnas Pro (`pro/`).

---

## 1. Estructura general

| Dato | Valor | Evidencia |
|---|---|---|
| Destinos de la barra lateral | **8**: 5 de trabajo (Today, Sell, Buy, Results, Explore) + 3 bajo el encabezado no clicable "APP" (Data & health, Settings, Help) | [Código] `gui/main_window.py:44-75` (`DESTINATIONS`, `FOOTER`) |
| Subpáginas | **23** (1+3+5+4+2 en trabajo; 6+1+1 en APP) | [Código] `main_window.py:44-75` |
| Páginas internas (clases) | 20 + la ficha de ítem | [Especialista A] §1.1 |
| Pestañas internas de 3.er nivel | 30 sin contar Settings; Settings: vista Simple + 13 pestañas Advanced | [Especialista A] §1.1; [Código] `gui/page_settings.py:83-103`, `tuning.py:56-85` |
| Páginas repartidas entre destinos | `portfolio` (Sell, Buy, Results) y `opportunities` (Buy, Results) | [Código] `main_window.py:48,52,57,59` |
| Profundidad máxima | 5 saltos: destino › subpágina › pestaña › tarjeta › Reconfigure › Settings | [Especialista A] §1.1 |
| Tamaño inicial de ventana | `resize(1400, 860)` | [Especialista E] §1.1 (`main_window.py:103`) |
| Tamaño mínimo efectivo | ≈1413×891 px; Settings, Data & health y la ficha fuerzan ≈1484×925. Las capturas pedidas a 1366×768 y 1093×614 (125 %) salieron más grandes | [Captura] `capturas/actual/1366/*` |
| Barra lateral | 210 px fijos, sin foco de teclado (`NoFocus`) | [Código] `main_window.py:186, 203` |

Ventana principal de referencia: [Today actual](capturas/actual/1920-oscuro/today_today.webp).

---

## 2. Árbol de navegación

Clave entre corchetes = página interna; "pestañas" = pestañas internas visibles en esa subpágina.

```
Auction Forever
├─ Barra superior: "Search an item by name or ID (Ctrl+F)"  → autocompletar → Ficha de ítem
│    (el combo de casa se crea pero no se añade a la barra: vive en Settings › Advanced › Window)
├─ ⌂ Today            Ctrl+1   [home]
├─ $ Sell             Ctrl+2
│   ├─ My auctions             [myauctions]  pestañas: Listed now · Ended lately · My results (30 days) · Selling results
│   ├─ In your bags            [portfolio]   pestaña visible: Holdings
│   └─ Sell queue              [sellqueue]
├─ + Buy              Ctrl+3   (badge "(N)" = recuento de flips)
│   ├─ Flips                   [opportunities] pestañas: Flips (+ panel Budget picker) · Vendor · Between auction houses
│   ├─ Buy list                [portfolio]   pestañas: Buy list · Purchases
│   ├─ Crafting                [crafting]    pestañas: Selected recipe · Craft list
│   ├─ Crafting Shuffle        [shuffle]
│   └─ Watchlist               [watchlist]
├─ ◎ Results          Ctrl+4
│   ├─ Profit                  [portfolio]   pestañas: Profit by item · Profit by day · Paper trades
│   ├─ Gold                    [gold]        pestañas: Overview · By source · Characters · Top items · Zones · By day · Ledger
│   ├─ My flips                [opportunities] pestaña visible: My flips
│   └─ App accuracy            [checks]      pestañas: Market data · Forecasts · Strategy · Economic performance · Model Lab · Learn
├─ ▦ Explore          Ctrl+5
│   ├─ Market                  [market]      pestañas: Items · Overview
│   └─ Auction browser         [auctions]
├─ APP (encabezado)
├─ ≡ Data & health    Ctrl+6
│   ├─ Downloads               [downloads]   título interno "Download status"
│   ├─ Validation Center       [validation]
│   ├─ Sync & health           [synchealth]
│   ├─ In-game scans           [ingame]
│   ├─ Log                     [log]
│   └─ Database                [tools]       título interno "Maintenance"
├─ ⚙ Settings         Ctrl+7   Simple (4 grupos) | Advanced (búsqueda + 13 pestañas)
├─ ? Help             Ctrl+8   Formulas & methodology (46 secciones)
├─ Pie: "Showing: <casa>"  (tooltip "Change it in Settings > Window")
└─ Tiles: Scanner · Price Broker · Download API · Import in-game
Fuera de la barra lateral: Ficha de ítem (sin subnav), barra de estado, bandeja del sistema.
```

[Código] `main_window.py:44-75` (árbol y etiquetas), `gui/page_myauctions.py:107-139`, `gui/page_lists.py:189-196`, `gui/page_crafting.py:305-306`, `gui/page_market.py:96-97`, `gui/page_gold.py:240-243`, `accuracy.py:65-71` + `gui/page_checks.py:258-261` (pestaña Learn), `gui/page_portfolio.py:254-257`.

**Pestañas de páginas repartidas** [Código] `main_window.py:290-302` (`_show_inner_tabs`): solo cambian el título y la visibilidad de pestañas. El subtítulo, los filtros, las tarjetas y los botones de cabecera son de la página completa y aparecen en todos sus destinos: Period y las 5 tarjetas de Portfolio en In your bags, Buy list y Profit; Confidence A/B/C, near misses y Pro en My flips. [Captura] [In your bags](capturas/actual/1920-oscuro/sell_bags.webp) muestra Period y "Profit made / Cash flow".

---

## 3. Destinos y subpáginas con su captura

| Destino › Subpágina | Fichero | Propósito (resumen) | Acción principal visible | Captura |
|---|---|---|---|---|
| Today | `gui/page_home.py:63` | Qué hacer ahora | "Add the Sell rows to the sell queue" (primario) | [today](capturas/actual/1920-oscuro/today_today.webp) |
| Sell › My auctions | `gui/page_myauctions.py:25` | Estado de mis subastas | "Analyse again"; resto en menú | [auctions](capturas/actual/1920-oscuro/sell_auctions.webp) |
| Sell › In your bags | `gui/page_portfolio.py` (Holdings) | Qué tengo para vender | Solo menú contextual | [bags](capturas/actual/1920-oscuro/sell_bags.webp) |
| Sell › Sell queue | `gui/page_sellqueue.py:14` | Cola para Price Broker | "Send to Price Broker now" | [queue](capturas/actual/1920-oscuro/sell_queue.webp) |
| Buy › Flips | `gui/page_lists.py:26` | Qué comprar para revender | Menú "Add to the buy list…"; Budget picker | [flips](capturas/actual/1920-oscuro/buy_flips.webp), [Between auction houses](capturas/actual/1920-oscuro/buy_between_ah.webp), [Pro](capturas/actual/pro/pro_buy_flips.webp) |
| Buy › Buy list | `gui/page_portfolio.py` | Lista de AF-Buy y compras | Remove selected / Clear buy list… | [buy list](capturas/actual/1920-oscuro/buy_list.webp) |
| Buy › Crafting | `gui/page_crafting.py:43` | Recetas rentables | "Add to craft list" | [crafting](capturas/actual/1920-oscuro/buy_crafting.webp) |
| Buy › Crafting Shuffle | `gui/page_shuffle.py:20` | Craft → disenchant → vender | Menú "Open on the Crafting page" | [shuffle](capturas/actual/1920-oscuro/buy_shuffle.webp) |
| Buy › Watchlist | `gui/page_lists.py:443` | Seguir ítems y alertas | "Alert…" | [watchlist](capturas/actual/1920-oscuro/buy_watchlist.webp) |
| Results › Profit | `gui/page_portfolio.py` | Beneficio comercial | (consulta) | [profit](capturas/actual/1920-oscuro/results_profit.webp) |
| Results › Gold | `gui/page_gold.py:33` | Libro de oro | (consulta) | [gold](capturas/actual/1920-oscuro/results_gold.webp) |
| Results › My flips | `gui/page_lists.py` (My flips) | Cómo acabaron mis flips | Menú "Open item sheet" | [my flips](capturas/actual/1920-oscuro/results_myflips.webp), [Pro](capturas/actual/pro/pro_results_myflips.webp) |
| Results › App accuracy | `gui/page_checks.py:184` | Fiabilidad del modelo | "Reconfigure" por tarjeta | [accuracy](capturas/actual/1920-oscuro/results_accuracy.webp) |
| Explore › Market | `gui/page_market.py:44` | Todo lo listado | Doble clic → ficha | [market](capturas/actual/1920-oscuro/explore_market.webp) |
| Explore › Auction browser | `gui/page_auctions.py:430` | Subastas de una descarga | Seleccionar descarga | [browser](capturas/actual/1920-oscuro/explore_browser.webp) |
| Data & health › Downloads | `gui/page_downloads.py:25` | Estado de la descarga | "Download now" | [downloads](capturas/actual/1920-oscuro/data_downloads.webp) |
| › Validation Center | `gui/page_validation.py:21` | Pruebas y aceptación del PO | "Prepare test session" | [validation](capturas/actual/1920-oscuro/data_validation.webp) |
| › Sync & health | `gui/page_synchealth.py:17` | Sincronización juego ↔ app | "Refresh" | [sync](capturas/actual/1920-oscuro/data_synchealth.webp) |
| › In-game scans | `gui/page_ingame.py:62` | Escaneos importados | "Check now" | [in-game](capturas/actual/1920-oscuro/data_ingame.webp) |
| › Log | `gui/page_log.py:28` | Registro | "Clear", "Open log file", "Activate profiling" | [log](capturas/actual/1920-oscuro/data_log.webp) |
| › Database | `gui/page_tools.py:32` | Mantenimiento | "Clear database…", "Delete selected…" | [database](capturas/actual/1920-oscuro/data_database.webp) |
| Settings | `gui/page_settings.py:43` | Configuración | "Save settings" | [simple](capturas/actual/1920-oscuro/settings_settings.webp), [advanced](capturas/actual/1920-oscuro/settings_advanced.webp) |
| Help › Formulas & methodology | `gui/page_methodology.py:12` | Fórmulas | "Save as HTML…" | [methodology](capturas/actual/1920-oscuro/help_methodology.webp) |

Detalle por subpágina (usuarios, frecuencia estimada, dependencias, solapes): [Especialista A] §1.2. Observaciones de captura relevantes para el inventario:
- Las pestañas de subnavegación se recortan incluso a 1920 ("Watch◂▸", "Datab◂▸") [Captura] `buy_crafting`, `data_validation`.
- La pestaña "Sync & health" se dibuja "Sync _health": el "&" se interpreta como mnemónico [Captura] `data_validation`.

---

## 4. Ficha de ítem

Se abre desde la búsqueda, doble clic en casi cualquier tabla o el menú "Open item sheet". No tiene subnavegación.

| Elemento | Comportamiento | Evidencia |
|---|---|---|
| ← Back | `window.back()`; es el único botón Back de la app | [Código] `gui/page_item.py:137-140` |
| Modifier | Cambia el sufijo; oculto si no hay | [Especialista A] §1.4 |
| Add to sell queue (primario) | Añade toda la existencia, **sin precio** | [Código] `gui/page_item.py:160-164` |
| ☆ Follow · Alert… | Watchlist · AlertDialog | [Código] `gui/page_item.py:144-158` |
| Buy / track ▾ | Add to the buy list… · Follow on paper… · Record a purchase… | [Especialista A] §1.4 |
| Open on Wowhead | Navegador externo | [Especialista A] §1.4 |
| Línea de decisión | Frase de decisión grande | [Captura] `item_earthroot_0_sell` |
| 8 tarjetas | Solo en vista Pro (`pro_only`) | [Código] `gui/page_item.py:198-201`; [Captura] [Pro](capturas/actual/pro/pro_item_earthroot_0_sell.webp) |
| Pestañas (orden) | **Sell** (posting assistant) · **Price chart** · **Order book** · **Analysis** · **Compare auction houses** · **All statistics**; con `tab=None` conserva la última pestaña usada | [Código] `gui/page_item.py:84, 206-216, 360-365` |

Capturas por pestaña (Earthroot): [Sell](capturas/actual/1920-oscuro/item_earthroot_0_sell.webp) · [Price chart](capturas/actual/1920-oscuro/item_earthroot_1_price.webp) · [Order book](capturas/actual/1920-oscuro/item_earthroot_2_order.webp) · [Analysis](capturas/actual/1920-oscuro/item_earthroot_3_analysis.webp) · [Compare](capturas/actual/1920-oscuro/item_earthroot_4_compare.webp) · [All statistics](capturas/actual/1920-oscuro/item_earthroot_5_all.webp). Hay la misma serie para Arthas' Tears (`item_arthas_*`).

---

## 5. Diálogos y ventanas

| Ventana | Cómo se abre | Evidencia |
|---|---|---|
| First-time setup (4 pasos: Your WoW folder, Install the addons, Battle.net API keys, Scan once) | Primer arranque; Settings › "First-time setup…" | [Código] `gui/setup_wizard.py:24, 258`; [Captura] [wizard](capturas/actual/1920-oscuro/dialog_setup_wizard.webp) |
| Reconfigure (no modal) | Botón de tarjeta naranja/roja en App accuracy | [Especialista A] §1.5 (`reconfigure_window.py`) |
| TradeDialog (buy list / paper / purchase) | "Add to the buy list…", "Follow on paper…", "Record a purchase…" | [Especialista A] §1.5 (`page_portfolio.py:26, 59`) |
| AlertDialog | Watchlist › Alert…, ficha › Alert… | [Especialista A] §1.5 (`page_item.py:58`) |
| Export (guardar CSV/XLSX) | Ctrl+E, menú de cabecera o de fila | [Especialista A] §1.5 (`widgets.py:633`) |
| Keyboard shortcuts | F1 (`QMessageBox` con la lista) | [Código] `main_window.py:543-545` |
| Book at that time | Auction browser › menú | [Especialista C] §1.2 (tabla `book_at`) |
| Confirmaciones Yes/No | Clear buy list, Clear database, Delete downloads, Unify, Move data, Delete old copy, Import settings | [Especialista E] §2.4 |
| Prepare test session · Build evidence package · Record review · Record acceptance | Validation Center | [Especialista A] §1.5 (`page_validation.py:40-57`) |

Sin confirmación hoy: Clear the queue, Remove selected (Buy list), Delete de compra y de paper trade, Remove/Clear craft list, Stop following, Install/update addon desde el tile, Save settings, Ctrl+Q con tareas en curso [Especialista E] §2.4.

---

## 6. Menús contextuales

| Dónde | Opciones | Evidencia |
|---|---|---|
| Cabecera de toda DataTable | Columnas, Default columns, Default column order, Pro columns (every table), Export to Excel / CSV... | [Especialista A] §1.6 (`widgets.py:457-487`) |
| Fila de toda DataTable | Opciones propias + Pro columns + Export | `widgets.py:615-629` |
| Today | Add to sell queue (Price Broker), Open the item sheet, Sell (posting assistant) | `page_home.py:120-125` |
| My auctions (4 tablas) | Add to sell queue (Price Broker), Open item sheet, Sell (posting assistant) | `page_myauctions.py:407-412` |
| In your bags | Add to sell queue (Price Broker), Sell (posting assistant) | `page_portfolio.py:130-134` |
| Sell queue | Remove from the queue, Open the item sheet | `page_sellqueue.py:34-36` |
| Flips / Vendor / Between / Budget picks | Open item sheet, Order book, Add to the buy list…, Follow on paper…, Record a purchase…, Follow (watchlist) | `page_lists.py:342-351` |
| My flips | Open item sheet | `page_lists.py:160-161` |
| Buy list · Purchases/Paper trades | Remove from the buy list · Delete | `page_portfolio.py:156, 169, 177` |
| Watchlist | Open item sheet, Alert…, Stop following | `page_lists.py:475-477` |
| Crafting | Add to craft list, Open item sheet, Order book, Recipe item: order book | `page_crafting.py:551-560` |
| Shuffle | Open item sheet, Order book, Open on the Crafting page | `page_shuffle.py:304-307` |
| Market | Open item sheet, Sell (posting assistant), Add to the buy list…, Record a purchase…, Follow (watchlist) | `page_market.py:101-109` |
| Auction browser | Item sheet, Book at that time, Follow (watchlist) | `page_auctions.py:614-618` |
| In-game scans | Open item sheet, Order book (with sellers), API auction details, Follow (watchlist) | `page_ingame.py:189-197` |

Rutas de esta tabla: [Especialista A] §1.6, salvo la fila de cabecera.

---

## 7. Acciones globales y atajos

| Atajo | Acción | Evidencia |
|---|---|---|
| Ctrl+F | Foco en la búsqueda de ítems (≥2 caracteres, 20 resultados, Enter = primero) | [Código] `main_window.py:359`; búsqueda `:395-423` |
| F5 | Refrescar todo | [Código] `main_window.py:360` |
| Ctrl+D | Descargar ahora | [Código] `main_window.py:361` |
| Ctrl+E | Exportar la tabla actual | [Código] `main_window.py:362` |
| Alt+Left | Atrás (historial de 30 entradas; "item" sin id) | [Código] `main_window.py:363`, `:444-448` |
| Ctrl+L | Cambiar tema claro/oscuro | [Código] `main_window.py:364` |
| F1 | Lista de atajos (no ayuda) | [Código] `main_window.py:365` |
| Ctrl+Q | Salir (sin confirmar tareas en curso) | [Código] `main_window.py:366` |
| Ctrl+1…8 | Destinos, a la última subpágina usada | [Código] `main_window.py:367-368` |

No hay Ctrl+Tab, Esc, Forward, botón de ratón "atrás" ni zoom [Especialista E] §1.4.

---

## 8. Tiles, badges y pie de la barra lateral

| Elemento | Clic | Menú (solo clic derecho) | Evidencia |
|---|---|---|---|
| Tile Scanner / Price Broker | Instalar la actualización o ir a Settings | Check for new versions now · Open Settings (WoW addon) | [Código] `main_window.py:218-223` |
| Tile Download API | Descargar (si corre → Downloads) | Download now · Open Downloads (Data & health) | [Código] `main_window.py:224-227` |
| Tile Import in-game | Comprobar archivos (sin configurar → Settings; ocupado → In-game scans) | Check the addon files now · Open In-game scans · Open the addon files folder · Choose the folders in Settings | [Código] `main_window.py:228-233` |
| Pie "Showing: <casa>" | Solo informa; tooltip "Change it in Settings > Window" (ruta incompleta: está en Advanced › Window) | — | [Código] `main_window.py:207-211` |
| Badges | Sell (subastas que requieren atención), Buy/Flips (`flip_count`, sin filtro de confianza), Watchlist (alertas), Data & health ("N new" escaneos) | — | [Especialista A] §1.7 (`main_window.py:862-891`) |

No existe tile "App → game" (envío de precios a Price Broker) [Código] `main_window.py:184-262`. [Captura] `today_today`: tiles "Download API never · no download yet" e "Import in-game set up", con "Data: 2026-12-20 06:46" en la barra de estado.

---

## 9. Barra de estado

| Zona | Contenido | Evidencia |
|---|---|---|
| Progreso de tarea | Barra de 160 px + texto; clic → Log | [Código] `main_window.py:330-341` |
| Mensaje | Resultado de la última acción o error | [Código] `main_window.py:342-343` |
| Permanentes | "Wowhead names: N found" (solo si corre), "Data: hh:mm" o "⚠ Old data · Data: …", "API: N requests in the last hour" | [Código] `main_window.py:348-352, 640-656` |

[Captura] El mensaje puede mostrar una excepción Python cruda: "Analysing my auctions failed: unsupported operand type(s) for /: 'NoneType' and 'int'" (probablemente por los datos ficticios incompletos; causa no diagnosticada). El tooltip de dato viejo cita "(Settings, Advice)", pestaña que no existe con ese nombre [Código] `main_window.py:653-655`.

---

## 10. Bandeja del sistema

Menú: Open window · Download now · Check in-game scans now · Open data folder · Quit [Código] `gui/app.py:645-651`. Notificaciones "flips" y "price alert"; **el clic en cualquiera abre Watchlist** [Código] `gui/app.py:656`. Cerrar la ventana la oculta en la bandeja si `hide_on_close` [Especialista A] §1.7.

---

## 11. Settings: pestañas y recuentos

Cabecera con **7 botones**: Simple · Advanced · First-time setup… · Undo changes · Open config.json · Reload config.json · Save settings [Especialista A] §1.8 (`page_settings.py:51-76`); [Captura] [advanced](capturas/actual/1920-oscuro/settings_advanced.webp).

**Vista Simple** (`gui/settings_simple.py:44-48`, grupos Your game · Selling · Buying (flipping) · Window): 9 controles editables + 2 de solo lectura [Especialista E] §2.1. Captura: [simple](capturas/actual/1920-oscuro/settings_settings.webp).

**Vista Advanced** (13 pestañas) [Código] `page_settings.py:83-103`, `tuning.py:56-85`; recuentos [Especialista E] §2.1:

| # | Pestaña | Nº ajustes | Tipo |
|---|---|---|---|
| 1 | General | 25 + 1 acción | App: API, descargas, qué descargar, casas, Wowhead |
| 2 | Files and addons | 11 + 9 acciones | App: carpetas, token GitHub, Price Broker, "Send prices now…" |
| 3 | Window | 5 + 1 acción + lista de atajos | App: tema, nombres, My auction house, Auction house shown now, Pro columns |
| 4 | Price algorithm | 69 | Modelo |
| 5 | Duration and timing | 21 | Modelo |
| 6 | Market statistics | 9 | Modelo |
| 7 | Calibration and my results | 55 | Modelo / validación |
| 8 | Flipping | 50 | Modelo / estrategia |
| 9 | My auctions and alerts | 9 | Jugador |
| 10 | Patterns and events | 5 | Modelo |
| 11 | Crafting | 41 | Modelo |
| 12 | Gold | 13 | Presentación de Gold |
| 13 | Background work | 29 | Diagnóstico |

Total ≈ **351** ajustes visibles (9 Simple duplicados + 41 de app + 301 de `tuning.PARAMS`). La casa aparece en 3 sitios de Settings y el interruptor Pro en 4 sitios de la app [Especialista A] §1.8.

---

## 12. Data & health: qué hay en cada página

| Subpágina | Contenido | Naturaleza | Captura |
|---|---|---|---|
| Downloads | Descarga en curso o última, casa por casa | Operación | [downloads](capturas/actual/1920-oscuro/data_downloads.webp) |
| Validation Center | Test Center, evidence packages, revisión, aceptación del PO, readiness; herramientas del PO visibles ("Record acceptance", "sv_copy_checked_by_claude") | Gobierno de desarrollo | [validation](capturas/actual/1920-oscuro/data_validation.webp) |
| Sync & health | HTML con archivos, evidencias, recibos y escaneos; tarjeta "ops week" | Diagnóstico | [sync](capturas/actual/1920-oscuro/data_synchealth.webp) |
| In-game scans | Importación y emparejado de escaneos | Operación | [in-game](capturas/actual/1920-oscuro/data_ingame.webp) |
| Log | Registro y profiling | Soporte | [log](capturas/actual/1920-oscuro/data_log.webp) |
| Database ("Maintenance") | Wowhead names, Unify, **Events on the item charts**, archivos, descargas guardadas, Clear database | Administración (+ una función de análisis) | [database](capturas/actual/1920-oscuro/data_database.webp) |

Fuente: [Especialista A] §1.9 y [Especialista E] §2.3; herramientas del PO [Captura] `data_validation`.

---

## 13. Puntos de contacto con los addons

| Dirección | Qué pasa | Dónde lo ve el jugador | Evidencia |
|---|---|---|---|
| App → juego | La app escribe `PriceBrokerForever_Data\Data.lua` tras cada cálculo o con "Send prices now"; el juego lo lee solo al login o `/reload` | Línea de Today "Prices sent to the addon: …" ([Captura] `today_today`: "never yet"), mensajes en Sell queue y Crafting, Settings › Files and addons | [Especialista E] §3.1 |
| Juego → app | El juego escribe SavedVariables solo en `/reload` o logout; la app mira cada 5 min | Tile Import in-game, In-game scans, tarjeta "In game" de Today | [Especialista E] §3.1 |
| Listas que llegan a AF-Buy | Buy list manual, Budget picker, Craft list por personaje y la lista automática de flips (`AUTO_BUY_LIST`, invisible en la app) | Buy › Buy list (solo la parte manual) | [Especialista B] ALERTA 1; [Especialista A] A-06 |
| Cola de venta (AF-Sell) | Sell queue con o sin precio; se guarda para la casa *mostrada* | Sell › Sell queue | [Especialista E] §3.2; UX-001, UX-006 |
| Versiones de addon | Tiles Scanner y Price Broker; instalación con token GitHub | Tiles, Settings, wizard paso 2 | [Especialista E] §3.4 |
| Estado "recibido en el juego" | Modelado (receipts, ack-loads) pero solo visible en Sync & health con jerga | Sync & health | [Especialista E] §3.2 |

Los hallazgos de integridad sobre cola, lista y sincronización están en el informe separado [45_INTEGRIDAD_DECISIONES_ECONOMICAS.md](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md).
