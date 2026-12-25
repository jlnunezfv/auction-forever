# 26. Mapa completo de funciones: app actual → nueva UX (v2.3.1)

**Estado:** plan del 21-12-2026, versión 2 (tras la 1.ª revisión independiente). Nada implementado. Acompaña al [25_PLAN_IMPLEMENTACION.md](25_PLAN_IMPLEMENTACION.md).

**Base:**
- La app real en `main` **beec461** (app 2.0.619, fase 1 incluida). El árbol de navegación es el mismo que el auditado en e010d83: `gui/main_window.py` `DESTINATIONS`/`FOOTER`.
- Los añadidos de la fase 1 se han comprobado en el código.
- El destino es el prototipo **v2.3.1**, aprobado por el PO el 21-12 como referencia de diseño.

**Relación con [16](16_TRAZABILIDAD.md):**
- Este documento actualiza el 16 a la arquitectura aprobada y a `main` beec461.
- Donde coinciden, el 16 conserva el detalle fila a fila de tarjetas, menús y tooltips; aquí se resume por grupo.
- Donde difieren, **manda este documento**.

**Estados:**
- **Igual**: mismo sitio.
- **Movida**.
- **Fusionada**.
- **Lab**: visible solo con *Show developer tools*.
- **Nueva**.
- **Cambia**: cambia su comportamiento; se explica en la nota.
- **Eliminada**: solo duplicados o presentación.
- **Espera**: depende de un PR económico; hasta entonces se muestra el estado honesto, «not available yet».

## 1. Árbol de destino (aprobado)

```
Today (Ctrl+1)
Sell (Ctrl+2)      My auctions · Inventory · Positions* · Sell queue
Buy (Ctrl+3)       Flips · Shopping list
Craft (Ctrl+4)     Recipes · Shuffle · Craft list
Results (Ctrl+5)   Overview · Trades · Profit · Gold ledger
Market (Ctrl+6)    Items · Watchlist
── APP
Data (Ctrl+7)      Status · Downloads · In-game scans · Addon sync · Log · Maintenance
Settings (Ctrl+8)  Essentials · Preferences · Strategy · Advanced · Files & addons
Help (F1)          Getting started · Game and app workflow · Glossary · Formulas & methodology · Shortcuts · Release notes
Lab (dev tools)    App accuracy · Validation Center · Profiling
Global: ◀ ▶ · search Ctrl+F / palette Ctrl+K · market chip · signals Data / In-game / App → game · status bar · tray
```

\* **Positions** aparece solo cuando se cumplen sus requisitos: ECO-01 a–d y la autorización del PO (UX-PO-02). Hasta entonces no se muestra la subpágina, ni siquiera desactivada, para no prometer cifras.

## 2. Destinos y subpáginas actuales (8 destinos, 23 subpáginas)

| Actual (destino › subpágina › pestañas) | Nuevo sitio | Estado | Nota |
|---|---|---|---|
| Today › Today | Today | Cambia | Cabecera Sync / Top risk / Next safe action. Franja de 3 KPI. Breakdown. Tarjetas Sell, Priority actions, Risks you can act on, Buy, Investments y Sync. Ventas primero por debajo de 1440 px lógicos; Recover primero con error de sincronización. |
| Today, botón «Queue the Sell rows (live price)» | Today › Sell opportunities: «Queue» por fila + «Review sell list…» | Cambia | Se conserva el resumen de A1 (nuevas, conservadas, omitidas, en conflicto). Ya no hay acción masiva sin revisión. |
| Sell › My auctions › Listed now · Ended lately | Sell › My auctions | Igual | |
| Sell › My auctions › My results (30 days) · Selling results | Results › Trades | Movida | Mismas columnas. |
| Sell › In your bags (Holdings) | Sell › Inventory | Movida | Sin Period ni tarjetas de Portfolio, que pasan a Results. Se mantiene el filtro Character. |
| Sell › Sell queue | Sell › Sell queue | Cambia | Columna Market, edad del precio manual y estado App → game. «Send to Price Broker now» pasa a llamarse «Write to Data.lua now». |
| Buy › Flips › Flips (+ Budget picker, Confidence, near misses) | Buy › Flips (bandeja única) | Cambia | Los near misses pasan a la lente «Held back» con motivo y sin beneficio. «Add anyway…» queda como excepción manual. Se añade un panel de detalle. |
| Buy › Flips › Vendor · Between auction houses | Buy › Flips (lentes Vendor y Between houses) | Movida | |
| Buy › Buy list › «Your buy list» | Buy › Shopping list › Added by you | Fusionada | Las secciones Flips you accepted y For crafting provienen de las mismas tablas. |
| Buy › Buy list › «Prepared for addon» (B1) | Buy › Shopping list › «Prepared for addon» | Igual | Es la vista veraz de lo que escribe la siguiente exportación. |
| Buy › Buy list › Purchases + «Record a purchase…» | Buy › Shopping list › Purchases | Movida | |
| Buy › Crafting › Selected recipe | Craft › Recipes | Movida | |
| Buy › Crafting › Craft list (+ «Send to addon») | Craft › Craft list + sección For crafting de la Shopping list | Movida | El botón pasa a llamarse «Write to Data.lua now». |
| Buy › Crafting Shuffle | Craft › Shuffle | Movida | Se añade «Add to craft list». |
| Buy › Watchlist | Market › Watchlist | Movida | Las alertas vigentes aparecen también en Today. |
| Results › Profit › Profit by item · Profit by day | Results › Profit | Igual | Las cifras con coste FIFO quedan en **Espera** de ECO-01 para pasar a «canónicas». Hasta entonces se muestran como hoy, con la banda «not canonical yet · costs wait for the accounting fix (ECO-01)» (N-10). |
| Results › Profit › Paper trades | Results › Trades (pestaña Paper) | Movida | |
| Results › Profit, tarjetas y Period | Results › Overview | Movida | |
| Results › Gold (7 pestañas) | Results › Gold ledger (mismas 7 pestañas) | Igual | Cambia el nombre. |
| Results › My flips (cerrados) | Results › Trades | Movida | |
| Results › My flips (abiertos) | Sell › Positions | **Espera** | Hasta ECO-01, se ve en Results › Trades con el filtro «Open», etiquetado como estimación. |
| Results › App accuracy (6 pestañas) | Resumen de 3 indicadores en Results › Overview; completo en Lab › App accuracy | Fusionada / Lab | La pestaña Learn pasa a Help › Glossary. |
| Explore › Market › Items · Overview | Market › Items (pestañas Items y Overview) | Movida | |
| Explore › Auction browser (+ «Book at that time») | Data › Downloads › Download history | Movida | |
| Data & health › Downloads | Data › Downloads | Igual | |
| Data & health › Validation Center | Lab › Validation Center | Lab | |
| Data & health › Sync & health | Data › Status (resumen) + Data › Addon sync (detalle) | Fusionada | El rótulo «Sync _health» se corrige. |
| Data & health › In-game scans | Data › In-game scans | Igual | Se quita el badge «N new»; los badges quedan solo para errores. |
| Data & health › Log (+ «Activate profiling») | Data › Log; profiling en Lab › Profiling | Igual / Lab | |
| Data & health › Database («Maintenance») | Data › Maintenance | Igual | Una sola etiqueta. |
| Settings (Simple + Advanced, 13 pestañas) | Settings › Essentials · Preferences · Strategy · Advanced · Files & addons | Cambia | Ver §4. |
| Help › Formulas & methodology | Help › Formulas & methodology (secciones 1–24) · Release notes (para el jugador) · Lab › Technical notes (25–46) | Movida (en parte) | |
| — | Data › Status · Results › Overview · Help (Getting started, Workflow, Glossary, Shortcuts) · Palette Ctrl+K | Nueva | |

## 3. Acciones de la fase 1 (beec461) y de B2a (#165, sin merge)

| Acción actual | Nuevo sitio | Estado |
|---|---|---|
| Maintenance: Archive historical market data… · Restore from archive… · Verify archive | Data › Maintenance › Archive | Igual. Archivar, nunca borrar: el diálogo y su manifiesto no cambian. |
| Maintenance: Remove other auction houses from the database… · Unify auction houses… | Data › Maintenance › Markets | Igual. Acción explícita con vista previa; nunca automática (UX-PO-05). |
| Maintenance: Delete selected… · Finish interrupted deletion… · Select older than · Select all shown · Remove selected | Data › Maintenance › Saved downloads | Igual |
| Maintenance: Clear database… | Data › Maintenance › Danger zone | Igual. Confirmación tecleada, según la decisión de #156. |
| Maintenance: Wowhead names · Open data folder · Open log · eventos del gráfico (Add) | Data › Maintenance; los eventos también desde Item › Price chart › «Add event…» | Igual / Movida |
| Settings: Back up now · Move data… · Delete old copy… | Settings › Files & addons › Data folder | Igual |
| Settings: Export settings… · Import settings… | Settings › Files & addons › Settings file | Igual. Importar no puede reactivar los flips automáticos: el bloqueo #159 se aplica igual. |
| Settings: Install / update Price Broker Forever · Install / update addon · Check for a new version | Settings › Files & addons › Addons; también aviso en Data › Status | Igual |
| Settings: Send prices now | Data › Status (App → game) · «Write to Data.lua now» | Movida. El texto se ajusta al vocabulario. |
| Settings: Download recipes from Battle.net | Craft › Recipes (acción de página) + Settings › Files & addons | Movida (duplicada a propósito: una acción, dos puntos de entrada) |
| Settings: First-time setup… | Settings › Essentials + Help › Getting started | Igual |
| Settings: Open config.json · Reload config.json | Settings › Advanced › menú «⋯» | Movida |
| Settings: Reset column order of every table | Settings › Preferences (+ «Reset this table» en cada tabla) | Igual |
| Aviso único de B1 (lista automática apagada) | Igual; reaparece como nota en Shopping list | Igual |
| Bloqueo de flips automáticos (#159, `AUTO_FLIPS_LOCKED`) | Componente único **LOCKED** en Shopping list, Flips, Settings › Strategy y Today › Buy | Igual. Ningún control nuevo puede desbloquearlo. |
| B2a #165 (sin merge): Automatic purchases (installation, limit 24 h, gold checked, conflicts, audit) | Shopping list › Automatic purchases (B2a) | **Espera** del merge de B2a. Diseño ya validado en v2.3.1: borrador conservado, antes/después y validación. |

### 3.1 Otras acciones de página que se conservan tal cual

Estas acciones quedan dentro de páginas que cambian de sitio, con su misma función:

| Acción | Nuevo sitio |
|---|---|
| Compare prices · Reset to recommended (`settings_pricing.py:184, 235`; `settings_analysis.py:110`) | Settings › Advanced (Price algorithm, Market statistics) |
| Change… (casa, `settings_simple.py:65`) | Settings › Essentials + chip de mercado |
| Check now · Copied files (`page_ingame.py:72, 75`) | Data › In-game scans |
| Open profiling folder (`page_log.py:57`) | Lab › Profiling |
| Copy package identity · Open evidence folder (`page_validation.py:278-280`) | Lab › Validation Center |
| Botones de Reconfigure (`reconfigure_window.py:59-116`) | Lab › App accuracy → Reconfigure |
| Open on the Crafting page (`page_shuffle.py:307`) | Craft › Shuffle → Craft › Recipes |
| Sell (asistente de publicación, `page_home.py:82`) | Today › Sell opportunities (menú de fila) y Sell › Inventory |
| Default columns · Default column order (`widgets.py:474-477`) | Menú de cabecera de todas las tablas |
| Filter · Clear · Copy del Auction browser (`page_auctions.py:112-121, 508`) | Data › Downloads › Download history |

## 4. Settings (≈351 ajustes, 13 pestañas Advanced + vista Simple)

**Ningún ajuste se elimina.** Todos siguen en Advanced, con búsqueda y «Show only changed».

| Grupo actual | Nuevo nivel |
|---|---|
| Simple › Your game (casa, personajes, carpeta AddOns, instalar addons) | Essentials; la casa también en el chip de mercado |
| Simple › Selling · Buying (Budget, Risk preset) | Strategy (el preset muestra el antes → después, UX-PO-06) |
| Simple › Window (Theme, Item names) | Preferences |
| Advanced › General: API keys, región, locale, casas propias | Essentials |
| Advanced › General: descargas, Wowhead | Advanced |
| Advanced › Files and addons | Files & addons |
| Advanced › Window: Theme, Item names, Pro columns, atajos | Preferences. Pro pasa a «Simple \| Analyst»; los atajos van a Help › Shortcuts. |
| Advanced › Window: My auction house · Auction house shown now | Essentials · chip de mercado |
| Advanced › Price algorithm, Duration and timing, Market statistics, Calibration, Patterns, Crafting, Gold, Background work | Advanced (los 4–6 de uso diario se reflejan en Strategy, que es solo una vista del mismo ajuste) |
| Advanced › Flipping | Strategy (los de uso diario) + Advanced (el resto) |
| Advanced › My auctions and alerts | Strategy / Preferences |
| Bloque Undo changes · Save settings | Igual, con aviso «Unsaved changes» y diff al guardar |

## 5. Ficha de ítem, diálogos, globales y menús

| Actual | Nuevo | Estado |
|---|---|---|
| Ficha: ← Back, Modifier, «Add to sell queue», ☆ Follow, Alert…, Buy / track ▾, Wowhead, 6 pestañas, 8 tarjetas Pro | Igual. Navegación ◀ ▶ global, primario según el origen, «Watch», «Paper trade…», tarjetas en la vista Analyst | Igual / Cambia (nombres) |
| First-time setup · TradeDialog · AlertDialog · Export (Ctrl+E) · Book at that time · confirmaciones Yes/No | Igual. Book pasa a Download history; las confirmaciones nombran la acción | Igual / Movida |
| Keyboard shortcuts (F1) | Help › Shortcuts (Ctrl+/). F1 abre la ayuda | Movida |
| Reconfigure · Prepare test session · Build evidence package · Record review · Record acceptance | Lab | Lab |
| Búsqueda Ctrl+F · F5 · Ctrl+D · Ctrl+E · Ctrl+L · Alt+Left · Ctrl+Q | Igual. Se añaden Ctrl+K, Alt+Right, Esc y Ctrl+= / − / 0 | Igual / Nueva |
| Tiles Download API · Import in-game (y sus menús) | Señales de la barra superior + Data › Status (acciones visibles) | Movida |
| Tiles Scanner · Price Broker | Versión en el pie; botón solo si hay actualización | Cambia |
| Pie «Showing: <casa>» · luces de datos por página · «Data: hh:mm» · «API: N requests» | Chip de mercado · una señal única de datos · tooltip | Fusionada |
| Badges Sell · Buy · Watchlist | Sell · Buy (mismo recuento que Flips) · Today (acciones) | Igual / Movida |
| Bandeja (Open, Download now, Check in-game scans, Open data folder, Quit) + notificaciones | Igual + «Open classic interface» mientras convivan. La notificación de flips abre Buy › Flips y la de alertas Market › Watchlist (§6, puntos 9 y 10) | Cambia |
| Menús de cabecera y de fila de las tablas · «Pro columns» | Menú común: Open item sheet · Order book · acciones · Watch · Copy name · Export; «Analyst columns» | Igual (unificado) |

## 6. Lo que desaparece, se fusiona o cambia de comportamiento

**Desaparecen** solo duplicados o elementos de presentación:
- el badge «N new» de escaneos;
- Period y tarjetas de Portfolio dentro de Sell y Buy (siguen en Results);
- los filtros heredados de My flips, que no filtraban nada;
- el «Compute readiness» duplicado (queda en Lab);
- las luces de datos por página (sustituidas por una señal);
- el pie «Showing».

**Ninguna función del jugador se pierde.**

**Se fusionan:**
- Your buy list, Flips you accepted y For crafting en la Shopping list;
- Sync & health en Data › Status y Addon sync;
- My results, Selling results, Paper trades y My flips cerrados en Results › Trades;
- Pro columns en «Simple | Analyst».

**Cambian de comportamiento** (todas son decisiones ya aprobadas):
1. Today ya no ofrece una acción masiva sin revisión (A1, decisión 11).
2. Today pospone publicar mientras la sincronización está guardada sin escribir, escribiéndose, pendiente de /reload o con error.
3. Con «loaded: unknown», Today recomienda comprobar la cola en AF-Sell antes de publicar. Es una propuesta del 21-12 pendiente de decisión, D-06 del plan.
4. El riesgo principal es siempre accionable; los depósitos perdidos pasan a Breakdown y Results.
5. Ctrl+4 a Ctrl+8 y F1 cambian, con el esquema Classic temporal ([21](21_ATAJOS_TRANSICION.md)).
6. Los near misses solo se pueden añadir como excepción manual registrada.
7. App accuracy, Validation Center, Reconfigure y profiling solo se ven con *Show developer tools*.
8. «Send…» pasa a llamarse «Write to Data.lua now» en toda la app.
9. La bandeja gana la entrada «Open classic interface» mientras convivan las dos interfaces.
10. Las notificaciones: hoy un clic en cualquier notificación abre Watchlist (una sola señal `messageClicked` para dos tipos de aviso). En la nueva, la de flips abre Buy › Flips y la de alertas abre Market › Watchlist; hace falta distinguir el tipo de aviso.

## 7. Comprobación de cobertura

| Grupo | Elementos | Con destino |
|---|---|---|
| Destinos | 8 | 8 |
| Subpáginas | 23 | 23 |
| Pestañas internas (sin Settings) | 30 + 2 de la fase 1 («Prepared for addon», «Your buy list») | todas |
| Pestañas Advanced / grupos Simple | 13 / 4 | todas |
| Botones de Maintenance y Settings de la fase 1 | 31 | todos (§3) |
| Ficha, diálogos, globales | según [16](16_TRAZABILIDAD.md) §10–13 | todos |

La comprobación automática está en el plan (PR N-01, prueba «inventario»). La prueba recorre los widgets de cada página clásica (botones, acciones, pestañas, atajos) y sus menús de fila, y exige un destino para cada uno. No depende de una tabla escrita a mano. Si aparece una acción sin destino, la prueba falla.
