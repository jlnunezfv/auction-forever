# 04. Auditoría pantalla por pantalla

**Estado:** auditoría del 20-12-2026 sobre `main` `e010d83`. Base: [especialistas/B_UX.md](especialistas/B_UX.md) §1 (rúbrica) y §3 (pantallas y matriz), con observaciones de captura añadidas. Ids de solución: [14_BACKLOG_UX.md](14_BACKLOG_UX.md). Inventario de cada pantalla: [01_INVENTARIO.md](01_INVENTARIO.md).

## Cómo leer las puntuaciones

- **Son juicio experto, no mediciones.** El especialista B puntuó cada pantalla leyendo el código, sin capturas y sin usuarios. Aquí se **mantienen sus puntuaciones sin cambios**; las capturas, tomadas después, se usan para confirmar o matizar los problemas, no para repuntuar.
- Escala 0–10 sobre 9 criterios. Donde B escribió "n.a.(x)" (el criterio no aplica), se conserva su valor sustituto *x* y se marca con †.
- La **media** es la media simple de los 9 valores, calculada para este documento. Sirve para ordenar, no para comparar con precisión decimal.
- Etiquetas: [Código] (rutas relativas a `downloader/auction_forever/`), [Captura] (base de datos ficticia), [Especialista X], [Hipótesis].

## 1. Rúbrica (de [Especialista B] §1)

| Criterio | 0 | 5 | 10 |
|---|---|---|---|
| **Cla** · Claridad | No se entiende qué es | Propósito claro, términos opacos | Todo autoexplicativo |
| **Fac** · Facilidad de uso | No se puede completar la tarea | Se completa con fricción notable | Sin fricción ni aprendizaje |
| **Efi** · Eficiencia | Imposible o >3× los pasos | Pasos aceptables con rodeos | Mínimo de pasos, lote, atajos |
| **Jer** · Jerarquía visual | Todo pesa igual | Hay foco pero compite con ruido | Lectura evidente, 1 acción primaria |
| **Con** · Consistencia | Patrones contradictorios | Consistente con excepciones visibles | Mismo patrón y vocabulario en toda la app |
| **Dec** · Soporte a la decisión | Datos sin interpretar | Recomendación sin razón ni confianza | Recomendación, razón, confianza, alternativa, consecuencia |
| **Pre** · Prevención de errores | Acciones caras sin aviso | Avisos en lo grave, valores por defecto dudosos | Errores imposibles por diseño + deshacer |
| **Acc** · Accesibilidad | Solo ratón, solo color | Usable con limitaciones | WCAG AA de facto |
| **Des** · Descubrimiento | Funciones ocultas sin pista | Visible pero ambiguo | Se descubre en el flujo natural |

Los niveles intermedios 3 y 7 están en [Especialista B] §1.

## 2. Matriz resumen

| Pantalla | Cla | Fac | Efi | Jer | Con | Dec | Pre | Acc | Des | Media |
|---|---|---|---|---|---|---|---|---|---|---|
| Validation Center | 3 | 3 | 5 | 4 | 5 | 2 | 6 | 4 | 3 | **3,9** |
| Buy list / Purchases | 5 | 4 | 5 | 4 | 4 | 3 | 3 | 5 | 4 | **4,1** |
| Today | 6 | 6 | 5 | 5 | 4 | 4 | 2 | 5 | 5 | **4,7** |
| In your bags | 6 | 5 | 4 | 4 | 5 | 3 | 6 | 5 | 4 | **4,7** |
| Profit | 5 | 6 | 6 | 5 | 3 | 4 | 5 | 5 | 4 | 4,8 |
| Methodology | 6 | 4 | 3 | 5 | 6 | 5 | 7† | 5 | 3 | 4,9 |
| Settings | 6 | 5 | 5 | 5 | 4 | 6 | 4 | 5 | 5 | 5,0 |
| Shuffle | 6 | 5 | 4 | 6 | 4 | 6 | 6 | 4 | 5 | 5,1 |
| Sync & health | 6 | 5 | 5 | 5 | 6 | 5 | 6 | 5 | 4 | 5,2 |
| Sell queue | 7 | 6 | 5 | 7 | 5 | 3 | 3 | 6 | 6 | 5,3 |
| Flips / Vendor / Between | 6 | 6 | 6 | 5 | 5 | 7 | 4 | 5 | 4 | 5,3 |
| Auction browser | 6 | 5 | 6 | 5 | 6 | 3 | 7 | 5 | 5 | 5,3 |
| Database | 6 | 6 | 6 | 5 | 5 | 3† | 7 | 5 | 5 | 5,3 |
| App accuracy | 5 | 4 | 5 | 6 | 6 | 6 | 8 | 5 | 4 | 5,4 |
| Diálogos Trade / Alert | 6 | 7 | 7 | 6 | 4 | 4 | 3 | 6 | 6 | 5,4 |
| My auctions | 6 | 5 | 5 | 6 | 6 | 7 | 5 | 5 | 5 | 5,6 |
| Watchlist | 7 | 7 | 6 | 6 | 5 | 5 | 4 | 4 | 6 | 5,6 |
| Crafting | 6 | 6 | 6 | 6 | 5 | 7 | 5 | 4 | 6 | 5,7 |
| Setup wizard | 7 | 5 | 6 | 7 | 6 | 5† | 4 | 5 | 6 | 5,7 |
| Ficha de ítem | 7 | 6 | 5 | 7 | 5 | 7 | 4 | 5 | 6 | 5,8 |
| Gold | 7 | 6 | 6 | 6 | 5 | 5 | 7 | 5 | 6 | 5,9 |
| Market | 7 | 7 | 6 | 6 | 5 | 5 | 6 | 5 | 6 | 5,9 |
| Log | 7 | 7 | 7 | 6 | 6 | 3† | 6 | 5 | 6 | 5,9 |
| Reconfigure | 7 | 6 | 7 | 6 | 6 | 7 | 8 | 5 | 5 | 6,3 |
| My flips | 7 | 7 | 7 | 7 | 6 | 6 | 6 | 6 | 6 | 6,4 |
| In-game scans | 7 | 7 | 7 | 7 | 7 | 5† | 7 | 6 | 6 | 6,6 |
| Downloads | 8 | 8 | 8 | 7 | 7 | 5† | 7 | 6 | 7 | **7,0** |

**Lectura.** Las peores notas se concentran en **Prevención** (Today 2, Sell queue 3, Buy list 3, diálogos 3) y en **Soporte a la decisión** de las pantallas de listas (In your bags, Sell queue, Buy list: 3). Las pantallas de operación (Downloads, In-game scans) son las mejor resueltas. La accesibilidad no supera 6 en ninguna pantalla: la barra lateral y la subnav no reciben foco de teclado [Código] `gui/main_window.py:203, 260` (UX-029).

**Problemas transversales confirmados en captura** que afectan a todas las pantallas:
- La ventana no baja de ≈1413×891 (≈1484×925 en Settings, Data & health y la ficha); no cabe en 1366×768 ni al 125 % [Captura] `capturas/actual/1366/*` (UX-016).
- La subnav se recorta incluso a 1920 ("Watch◂▸", "Datab◂▸") [Captura] `buy_crafting`, `data_validation` (UX-016).
- La barra de estado puede mostrar una excepción Python cruda [Captura] (UX-026).
- Al refrescar datos se pierden la selección y el scroll en casi todas las tablas [Código] `widgets.py:243-248` (UX-015).

---

## 3. Fichas por pantalla

### 3.1 Today · media 4,7
[Captura](capturas/actual/1920-oscuro/today_today.webp) · [1366](capturas/actual/1366/today_today.webp) · objetivo: [B · Today](maquetas/png/B_main.webp)
- El primario dorado "Add the Sell rows to the sell queue" mete todo en la cola con precio fijo y sin vista previa: la acción más visible es la más arriesgada (UX-001).
- "To fix –, open My auctions": sin visitar My auctions no aparecen las subastas a corregir (UX-007).
- "Expected gold" mezcla el valor de un stack con el beneficio de un flip y ordena por esa cifra; "Made in 7 days" es flujo de caja (UX-011).
- "Prices sent to the addon: never yet" y el tile "Download API never" junto a "Data: 06:46": señales de estado contradictorias (UX-008, UX-009).
- Con datos viejos las acciones siguen activas (UX-009).

### 3.2 Sell › My auctions · media 5,6
[Captura](capturas/actual/1920-oscuro/sell_auctions.webp) · [Pro](capturas/actual/pro/pro_sell_auctions.webp) · objetivo: [B · My auctions](maquetas/png/B_sell.webp)
- El análisis solo se calcula al abrir la página; el refresco borra la selección y el "why" (UX-007, UX-015).
- "Repost lower" no tiene acción completa de cancelar y repostear (UX-019).
- Las pestañas "My results (30 days)" y "Selling results" duplican Results (UX-011).
- Error "Analysing my auctions failed: …" en la barra de estado [Captura] (UX-026).

### 3.3 Sell › In your bags · media 4,7
[Captura](capturas/actual/1920-oscuro/sell_bags.webp) · objetivo: [B · Inventory](maquetas/png/B_inventory.webp)
- Period y las tarjetas de Portfolio ("Profit made" junto a "Cash flow") no pertenecen a esta tarea (UX-010).
- "Not yet made 14g 49s" en verde se lee como oro seguro (UX-023, UX-005).
- Faltan consejo, "en cola", "publicado" y antigüedad por fila; las acciones solo están en el menú contextual (UX-019).

### 3.4 Sell › Sell queue · media 5,3
[Captura](capturas/actual/1920-oscuro/sell_queue.webp) · objetivo: [B · Sell queue](maquetas/png/B_queue.webp)
- El primario "Send to Price Broker now" es correcto.
- "Clear the queue" no confirma, quitar no reenvía al juego y la cola se guarda para la casa mostrada (UX-018, UX-006).
- No es editable (ni unidades, ni precio, ni orden pese a la columna "#") y no muestra si el precio es fijo ni su edad (UX-001).

### 3.5 Buy › Flips / Vendor / Between auction houses · media 5,3
[Captura](capturas/actual/1920-oscuro/buy_flips.webp) · [Between auction houses](capturas/actual/1920-oscuro/buy_between_ah.webp) · [Pro](capturas/actual/pro/pro_buy_flips.webp) · objetivo: [B · Deals](maquetas/png/B_buy.webp), [B · bloqueado](maquetas/png/B_blocked.webp)
- En vista Simple no se ven Confidence, Return, Bad case ni Exit, aunque los filtros actúan sobre ellas (UX-020).
- "Sells in time 100%" exagera la certeza; "Recent support" muestra el código crudo "supported"; la cabecera "Bought at resale" sale truncada [Captura] `buy_flips` (UX-039, UX-025, UX-024).
- Las filas bloqueadas muestran beneficio y probabilidad como válidos (UX-004).
- El badge, la tarjeta de Today y la página cuentan distinto (UX-012). Sin búsqueda ni filtros numéricos (UX-038).

### 3.6 Buy › Buy list / Purchases · media 4,1
[Captura](capturas/actual/1920-oscuro/buy_list.webp) · objetivo: [B · Shopping list](maquetas/png/B_shopping.webp)
- No muestra lo que de verdad llegará a AF-Buy: falta la lista automática de flips (UX-002).
- Las entradas manuales no caducan ni se revalidan (UX-003).
- "Record a purchase…" falla en este destino; el diálogo prellena "Pay at most" como precio pagado (UX-010, UX-022).
- Confirmaciones incoherentes: "Remove selected" no pregunta; "Clear buy list…" sí (UX-018).

### 3.7 Buy › Crafting · media 5,7
[Captura](capturas/actual/1920-oscuro/buy_crafting.webp) · objetivo: [B · Craft › Recipes](maquetas/png/B_craft.webp)
- 25 columnas visibles, ≈2985 px estimados: scroll horizontal incluso a 1920 (UX-024, UX-037).
- Filas verde/naranja como único portador de significado (UX-031).
- Subnav recortada en la propia captura ("Watch◂▸") (UX-016).
- Filtros completos y en vivo: se conservan.

### 3.8 Buy › Crafting Shuffle · media 5,1
[Captura](capturas/actual/1920-oscuro/buy_shuffle.webp) · objetivo: [B · Craft](maquetas/png/B_craft.webp)
- No se puede añadir a la craft list desde aquí; "Open on the Crafting page" solo rellena la búsqueda (UX-037).
- "Margin at 80 %" frente a "Profit at 80 %" en Crafting (UX-041).

### 3.9 Buy › Watchlist · media 5,6
[Captura](capturas/actual/1920-oscuro/buy_watchlist.webp) · objetivo: [B · Watchlist](maquetas/png/B_watch.webp)
- Alerta alcanzada indicada solo con color verde (UX-031).
- "Max/Min price" ambiguo; alertas como historial de sesión; "Stop following" sin deshacer (UX-033, UX-018).
- Vive en Buy aunque sirve también para vender (UX-042 y alternativa B).

### 3.10 Results › Profit · media 4,8
[Captura](capturas/actual/1920-oscuro/results_profit.webp) · [1366](capturas/actual/1366/results_profit.webp) · objetivo: [B · Overview](maquetas/png/B_results.webp)
- "Profit made", "Cash flow" y "Not yet made" sin explicación en la propia pantalla; Consistencia 3 (UX-011, UX-023).
- Profit by item solo incluye ítems con compras registradas.
- Delete de un paper trade sin confirmación (UX-018).

### 3.11 Results › Gold · media 5,9
[Captura](capturas/actual/1920-oscuro/results_gold.webp)
- La respuesta más completa a "¿cuánto oro?", pero distinta de Profit y sin reconciliación (UX-011).
- 7 pestañas y una fila de filtros muy densa. En el tema claro, 6 de 8 colores de serie quedan por debajo de 3:1 [Especialista C] §2.6 (UX-030).

### 3.12 Results › My flips · media 6,4
[Captura](capturas/actual/1920-oscuro/results_myflips.webp) · [Pro](capturas/actual/pro/pro_results_myflips.webp)
- Buena tabla: separa el resultado realizado de "If stock sells". Se conserva.
- Arrastra los filtros Confidence A/B/C, near misses y Pro de Flips (UX-010).
- 17 columnas: desborda incluso a 1920; "unsold" en rojo igual que una pérdida (UX-024, UX-031).

### 3.13 Results › App accuracy · media 5,4
[Captura](capturas/actual/1920-oscuro/results_accuracy.webp) · objetivo: [B · Lab › App accuracy](maquetas/png/B_accuracy.webp)
- Contenido de analista y laboratorio en la zona diaria: Model Lab, "Compute readiness", tarjetas "[?] Arrives in G3" (UX-013).
- Reconfigure → la pestaña exacta de Settings: buen patrón, se conserva.

### 3.14 Explore › Market · media 5,9
[Captura](capturas/actual/1920-oscuro/explore_market.webp) · objetivo: [B · Market](maquetas/png/B_market.webp)
- 18 columnas sin vista Pro, con duplicados ("Lowest price" y "Lowest now") [Especialista C] §1.3.3 (UX-024).
- El filtro exige Enter, a diferencia de Crafting (UX-038).
- Conserva la selección al refrescar (`keep`): patrón a extender (UX-015).

### 3.15 Explore › Auction browser · media 5,3
[Captura](capturas/actual/1920-oscuro/explore_browser.webp)
- Herramienta forense de una descarga; el nombre no lo transmite (UX-042).
- Verde = "subasta nueva", otra semántica más del verde (UX-031).

### 3.16 Data & health › Downloads · media 7,0
[Captura](capturas/actual/1920-oscuro/data_downloads.webp) · objetivo: [B · Data › Status](maquetas/png/B_data.webp)
- La pantalla mejor valorada: clara, con refresco de 1 s y columna de etapa textual.
- Título interno "Download status" frente a "Downloads" en el menú (UX-041).

### 3.17 Data & health › Validation Center · media 3,9
[Captura](capturas/actual/1920-oscuro/data_validation.webp)
- Herramientas del PO a la vista: "Record acceptance", "sv_copy_checked_by_claude" [Captura] (UX-013).
- En la misma captura: pestaña "Sync _health" y "Datab◂▸" recortada (UX-032, UX-016).

### 3.18 Data & health › Sync & health · media 5,2
[Captura](capturas/actual/1920-oscuro/data_synchealth.webp) · objetivo: [B · Data › Status](maquetas/png/B_data.webp), [B · error de sync](maquetas/png/B_syncerr.webp)
- HTML no accionable con jerga de evidencias (runs, receipts); no responde "¿tiene el juego mis precios?" (UX-008, UX-032).

### 3.19 Data & health › In-game scans · media 6,6
[Captura](capturas/actual/1920-oscuro/data_ingame.webp)
- Clara, con símbolos ✓ ≈ – además de color. "Copied files" es ambiguo.
- El badge "N new" de la barra lateral reclama atención por un evento rutinario (UX-032).

### 3.20 Data & health › Log · media 5,9
[Captura](capturas/actual/1920-oscuro/data_log.webp)
- Correcta como soporte; "Activate profiling" es una herramienta de desarrollador visible (UX-013).

### 3.21 Data & health › Database · media 5,3
[Captura](capturas/actual/1920-oscuro/data_database.webp)
- Menú "Database", título "Maintenance" (UX-041).
- Las acciones destructivas sí confirman (bien). "Events on the item charts" es contenido de análisis fuera de sitio (UX-032).

### 3.22 Settings · media 5,0
[Simple](capturas/actual/1920-oscuro/settings_settings.webp) · [Advanced](capturas/actual/1920-oscuro/settings_advanced.webp) · [1366](capturas/actual/1366/settings_settings.webp) · objetivo: [B · Settings › Essentials](maquetas/png/B_settings.webp)
- 7 botones de cabecera y 13 pestañas; ≈351 ajustes a un solo nivel (UX-017).
- Save sin diff; guardado mixto (unos ajustes al momento, otros con Save); el refresco puede pisar cambios sin guardar (UX-017, UX-015).
- Contiene el selector de casa mostrada (UX-014). La vista Simple es un acierto que se conserva.

### 3.23 Help › Formulas & methodology · media 4,9
[Captura](capturas/actual/1920-oscuro/help_methodology.webp)
- 46 secciones sin índice ni búsqueda; la mitad es registro de PR; F1 no abre la ayuda (UX-028).

### 3.24 Ficha de ítem · media 5,8
[Sell](capturas/actual/1920-oscuro/item_earthroot_0_sell.webp) · [Pro](capturas/actual/pro/pro_item_earthroot_0_sell.webp) · [1366](capturas/actual/1366/item_earthroot_0_sell.webp) · objetivo: [B · Item sheet](maquetas/png/B_item.webp)
- Earthroot se contradice: cabecera verde "Sell at 37c each · 63% chance within 8 h · post for 2 h", tabla "wait: needs 37c, under the min price", "Try a price" 1s47 con 0 %, "1 units" [Captura] (UX-021).
- Las 8 tarjetas solo aparecen en Pro y la ficha no tiene interruptor (UX-020).
- Primario "Add to sell queue" aunque se llegue desde Buy; la pestaña elegida persiste entre ítems; historial sin id (UX-027).
- La línea de decisión grande es el mejor patrón de la app: se conserva.

### 3.25 Diálogos TradeDialog / AlertDialog · media 5,4
Sin captura propia.
- TradeDialog prellena "Price paid per unit" con *Pay at most* (UX-022).
- AlertDialog con texto obsoleto ("on Home") (UX-041).
- Todas las confirmaciones de la app son Yes/No genérico (UX-018).

### 3.26 Setup wizard · media 5,7
[Captura](capturas/actual/1920-oscuro/dialog_setup_wizard.webp)
- Pasos numerados "1 of 4" (bien). Exige un token GitHub; cerrar = `setup_done` (UX-034).

### 3.27 Reconfigure · media 6,3
Sin captura propia (se abre desde App accuracy).
- Previsualizar antes de guardar con "Show in Settings" / "Put in Settings": patrón a conservar y a reutilizar en el diff de Settings (UX-017).
- Segundo sitio con "Save settings".

---

## 4. Pantallas nuevas de la alternativa B (sin puntuación)

No existen hoy y no se puntúan: Sell › **Positions** ([maqueta](maquetas/png/B_positions.webp), UX-019), Results › **Overview** ([maqueta](maquetas/png/B_results.webp), UX-011), Data › **Status** ([maqueta](maquetas/png/B_data.webp), UX-008, UX-032), el diálogo "Review sell list…" (UX-001) y el panel de detalle L2 (UX-040). Cuando haya un prototipo funcional deberían puntuarse con la misma rúbrica.
