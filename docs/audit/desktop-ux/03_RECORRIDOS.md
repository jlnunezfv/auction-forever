# 03. Recorridos de usuario J01–J28

**Estado:** auditoría del 20-12-2026 sobre `main` `e010d83`. Base: [especialistas/B_UX.md](especialistas/B_UX.md) §2, con la estructura objetivo de la alternativa B de [12_ALTERNATIVAS.md](12_ALTERNATIVAS.md). Ids de solución: [14_BACKLOG_UX.md](14_BACKLOG_UX.md).

## Cómo leer este documento

- **No hubo pruebas con usuarios.** Los clics y las pantallas son **estimaciones** del camino feliz, reconstruidas a partir del código y comprobadas contra las capturas donde las hay. No son mediciones ni tiempos de tarea.
  - *Clics* = clics o teclas suponiendo que el jugador sabe adónde ir.
  - *Pantallas* = cambios de página, pestaña o diálogo.
  - *App↔juego* = cambios de ventana entre la app y WoW.
- **Riesgo** = consecuencia de un error en ese recorrido: **Alto** (puede costar oro), **Medio** (decisión peor o trabajo perdido), **Bajo** (solo tiempo).
- **Recorrido objetivo** = cómo quedaría en la alternativa B. Las cifras objetivo también son estimaciones de diseño.
- **Maqueta** = imagen estática de [maquetas/png/](maquetas/png/); el [prototipo navegable](maquetas/prototipo.html) se abre con `#clave`. Las maquetas usan datos ficticios.
- Etiquetas: [Código] (rutas relativas a `downloader/auction_forever/`), [Captura], [Especialista X], [Hipótesis].

## Resumen

| J | Recorrido | Clics act. (est.) | Pantallas act. | Riesgo | Clics B (est.) | UX principal |
|---|---|---|---|---|---|---|
| J01 | Primera instalación | 18–25 + 2 webs | 4 pasos + 2 webs + juego | Medio | ~12–16 + 1 web | UX-034 |
| J02 | Qué hacer hoy | 0–1 | 1 (pero incompleta) | Alto | 0–1 | UX-007, UX-011 |
| J03 | ¿Datos frescos? | 0 + 2–3 tooltips | 5 indicadores | Medio | 0 | UX-009 |
| J04 | Actualizar API | 1 | 0 | Bajo | 1 | — (preservar) |
| J05 | Importar del addon | 1 + `/reload` | 0 | Bajo | 1 + `/reload` | UX-008 |
| J06 | Encontrar un flip | 2–4 | 1–2 | Alto | 1–2 | UX-012, UX-038 |
| J07 | Riesgo de un flip | 3–6 | 2–3 | Alto | 1–2 | UX-004, UX-020 |
| J08 | Compra → addon | 4–6 por ítem | 2–3 + juego | Alto | 2–3 | UX-002, UX-003 |
| J09 | Registrar compra | 3–5 (con botón muerto) | 2–3 | Medio | 2–3 | UX-010, UX-022 |
| J10 | Inventario para vender | 2 | 1 | Medio | 2 | UX-010, UX-023 |
| J11 | Precio, duración, stack | 4–6 | 2 | Alto | 2–3 | UX-021 |
| J12 | Cola de venta → juego | 2–3 por ítem + 1 | 2 + juego | Alto | 3 en bloque | UX-001, UX-006 |
| J13 | Subastas a corregir | 2–3 | 1–2 | Medio | 1 | UX-007, UX-015 |
| J14 | Mantener/cancelar/repostear | n/a (manual en juego) | 1 + juego | Medio | 2 + juego | UX-019 |
| J15 | Historial de un ítem | 3–5 | 2–3 | Bajo | 3 | UX-027 |
| J16 | Buscar un ítem | 2 + texto | 1 | Bajo | 2 + texto | — (preservar) |
| J17 | Alerta de precio | 4–5 | 2–3 | Bajo | 3 | UX-033 |
| J18 | Oportunidad de crafteo | 6–10 | 2–3 + juego | Medio | 5–8 | UX-024, UX-037 |
| J19 | Crafting shuffle | 6–9 | 3 | Bajo | 4–5 | UX-037 |
| J20 | Oro ganado | 2–4 (sin respuesta única) | 3–4 | Medio | 1 | UX-011 |
| J21 | Qué gana más | 3–5 | 2–3 | Bajo | 2 | UX-011, UX-019 |
| J22 | Resultado de un flip | 2–3 | 1 | Bajo | 2 | UX-019 |
| J23 | Mercancía estancada | no existe | 3 páginas cruzadas | Alto | 2 | UX-019, UX-005 |
| J24 | ¿Son fiables? | 2–6 | 2–5 | Medio | 1–2 | UX-013 |
| J25 | Arreglar sync | 2–4 | 2–4 | Medio | 1–2 | UX-008, UX-032 |
| J26 | Cambiar casa | 4–5 | 3 | Medio | 2 | UX-014 |
| J27 | Datos viejos | 1–2 | 1 | Alto | 1 | UX-009 |
| J28 | Métrica desconocida | 3–6 + scroll | 2 | Bajo | 1–2 | UX-028 |

---

## Detalle por recorrido

### J01 · Primera instalación y configuración
- **Actual:** el wizard de 4 pasos se abre si faltan las claves: AddOns folder → **token de GitHub** + "Install both addons" → Client ID/secret en develop.battle.net → entrar al juego y escanear [Código] `gui/setup_wizard.py:33-246`; [Captura] [wizard](capturas/actual/1920-oscuro/dialog_setup_wizard.webp).
- **Estimación:** 18–25 clics + crear cliente Battle.net y token GitHub fuera de la app; 1–2 cambios app↔juego.
- **Fricción:** el token GitHub es un concepto de desarrollador; el paso 2 no valida; cerrar el wizard marca `setup_done` [Código] `setup_wizard.py:268-276`.
- **Riesgo:** Medio. Sin addons, Today queda vacío de bolsas y subastas sin explicar por qué.
- **Objetivo B:** wizard con verificación verde por paso, addons sin token, "Close" ≠ "Done" y checklist de setup persistente en Today hasta completarlo.
- **Maqueta:** sin maqueta del wizard; estado final en [B · Settings › Essentials](maquetas/png/B_settings.webp). UX-034.

### J02 · Abrir la app y saber qué hacer hoy
- **Actual:** la app abre en la última página visitada, no necesariamente Today [Código] `gui/main_window.py:160`. Today muestra la línea de push, 5 tarjetas y la tabla "What to do now" [Captura] [Today](capturas/actual/1920-oscuro/today_today.webp).
- **Estimación:** 0–1 clic (Ctrl+1), 1 pantalla; pero la información está incompleta.
- **Fricción:** sin visitar My auctions no hay filas de reposteo ("To fix –, open My auctions"); "Expected gold" mezcla el valor de un stack con el beneficio de un flip y ordena por esa cifra [Captura] `today_today`; [Código] `page_home.py:22-59`.
- **Riesgo:** Alto: ignorar subastas socavadas o elegir mal entre vender y comprar.
- **Objetivo B:** Today con "Next best action", bloques **Fix now / Sell now / Buy / Watch** y franja de negocio con cifras canónicas; columna homogénea "Gain after cut".
- **Maqueta:** [B · Today](maquetas/png/B_main.webp). UX-007, UX-011.

### J03 · Comprobar que los datos son frescos y fiables
- **Actual:** cinco señales con umbrales distintos: luz de página (estado de proceso, no edad), "Data: hh:mm" en la barra de estado, tiles, línea "Prices sent" y tarjeta "In game" [Especialista B] J03. [Captura] `today_today`: tile "Download API never" junto a "Data: 2026-12-20 06:46".
- **Estimación:** 0 clics + 2–3 tooltips; 5 sitios que leer.
- **Riesgo:** Medio: confiar en datos viejos con luz verde.
- **Objetivo B:** un único indicador en la barra superior: "● Data 12 min (scan 14:02) · In-game 13:40 · Written to Data.lua 14:07 — type /reload" ("Loaded in game" solo con el futuro PR D).
- **Maqueta:** barra superior de [B · Today](maquetas/png/B_main.webp); estado degradado en [B · datos viejos](maquetas/png/B_stale.webp). UX-009.

### J04 · Actualizar los datos de la API
- **Actual:** tile "Download API", Ctrl+D o Data & health › Downloads › "Download now" [Código] `main_window.py:843-850`.
- **Estimación:** 1 clic. **Fricción:** ninguna grave. **Riesgo:** Bajo.
- **Objetivo B:** igual, desde el bloque "Blizzard → app" de Data › Status o el indicador superior; añadir ETA.
- **Maqueta:** [B · Data › Status](maquetas/png/B_data.webp). Preservar.

### J05 · Importar la información del addon
- **Actual:** `/reload` o logout en el juego; la app mira cada 5 min o con el tile "Import in-game" [Código] `main_window.py:852-860`.
- **Estimación:** 1 clic + `/reload`; 2 cambios app↔juego.
- **Fricción:** no se confirma qué se importó (ventas, compras, bolsas).
- **Riesgo:** Bajo.
- **Objetivo B:** aviso "Imported: 12 sales, 3 purchases, bags of 2 characters" y bloque "Game → app" en Data › Status.
- **Maqueta:** [B · Data › Status](maquetas/png/B_data.webp). UX-008.

### J06 · Encontrar un flip rentable
- **Actual:** Buy (badge con todos los grados) → Flips (A/B por defecto) → ordenar → doble clic a la ficha [Captura] [Flips](capturas/actual/1920-oscuro/buy_flips.webp).
- **Estimación:** 2–4 clics, 1–2 pantallas.
- **Fricción:** tres recuentos distintos (badge, tarjeta de Today limitada a 10, página); sin búsqueda ni filtros de beneficio o coste; el orden por defecto no se puede recuperar [Especialista B] J06; [Especialista C] C-14.
- **Riesgo:** Alto: creer que hay N flips cuando el juego recibirá otros.
- **Objetivo B:** Buy › Flips con barra de filtros común, "Sort: best first ▾" y badge igual al recuento de la página.
- **Maqueta:** [B · Buy › Flips](maquetas/png/B_buy.webp). UX-012, UX-038.

### J07 · Evaluar el riesgo y la liquidez de una oportunidad
- **Actual:** en vista Simple no se ven Confidence, Return, Bad case ni Exit; hay que activar Pro o ir a la ficha › Analysis [Código] `gui/page_lists.py:84-98`; [Captura] `buy_flips` frente a [Pro](capturas/actual/pro/pro_buy_flips.webp). "Sells in time 100%" transmite una certeza falsa [Captura] `buy_flips`.
- **Estimación:** 3–6 clics, 2–3 pantallas.
- **Riesgo:** Alto: comprar sin ver el riesgo; las filas bloqueadas muestran beneficio como si fuera válido.
- **Objetivo B:** panel de detalle L2 a la derecha (why, need, worst case, qué tendría que cambiar), Confidence y Worst case siempre visibles, filas bloqueadas con "—".
- **Maqueta:** [B · Buy (flip detail)](maquetas/png/B_buy.webp) y [B · flip bloqueado](maquetas/png/B_blocked.webp). UX-004, UX-020, UX-040.

### J08 · Preparar una compra y pasarla al addon
- **Actual:** Flips → clic derecho → "Add to the buy list…" → diálogo → OK, o Budget picker → "Add all to the buy list"; envío "with the next export"; en el juego `/reload` → pestaña Buy.
- **Estimación:** 4–6 clics por ítem, 3 en bloque; 2 cambios app↔juego.
- **Fricción:** acción solo en el menú contextual; la lista automática de flips llega al juego pero no se ve en la app [Código] `broker_export.py:253-272`, `gui/page_portfolio.py:388-389`.
- **Riesgo:** **Alto**. Es el camino del caso Earthroot [Especialista B] ALERTA 1.
- **Objetivo B:** Buy › **Shopping list** = lo que verá AF-Buy, con secciones Automatic / Added by you / For crafting, interruptor visible de la lista automática, edad y "Still a flip?".
- **Maqueta:** [B · Shopping list](maquetas/png/B_shopping.webp). UX-002, UX-003, UX-006.

### J09 · Registrar o verificar una compra
- **Actual:** automático desde Price Broker; a mano, desde Flips › "Record a purchase…" (precio prellenado con *Pay at most*) o desde Buy › Purchases, donde el botón exige una fila de una pestaña oculta y por eso falla [Código] `gui/page_portfolio.py:66-68, 392-397`.
- **Estimación:** 3–5 clics, 2–3 pantallas.
- **Riesgo:** Medio: coste base erróneo → beneficio erróneo.
- **Objetivo B:** pestaña Purchases dentro de Shopping list, diálogo con buscador de ítem y "Price you paid" vacío.
- **Maqueta:** [B · Shopping list + purchases](maquetas/png/B_shopping.webp). UX-010, UX-022, UX-018.

### J10 · Ver el inventario disponible para vender
- **Actual:** Sell › In your bags, con filtro de personaje [Captura] [In your bags](capturas/actual/1920-oscuro/sell_bags.webp).
- **Estimación:** 2 clics, 1 pantalla.
- **Fricción:** tarjetas y Period de Portfolio sin relación; "Not yet made 14g 49s" en verde; falta consejo, "en cola", "publicado" y antigüedad [Captura] `sell_bags`.
- **Riesgo:** Medio: leer valor teórico como oro seguro.
- **Objetivo B:** Sell › **Inventory** sin tarjetas de periodo, con origen ("From flip"), coste, edad y "Paper value" neutro.
- **Maqueta:** [B · Inventory](maquetas/png/B_inventory.webp). UX-010, UX-023.

### J11 · Decidir precio, duración y tamaño de stack
- **Actual:** ficha → pestaña Sell → cantidad (empieza en 1 y se hereda del ítem anterior) → tabla 2/8/24 h → "Try a price" [Código] `gui/page_item.py:274-278, 342-367`.
- **Estimación:** 4–6 clics, 2 pantallas.
- **Fricción:** la ficha de Earthroot se contradice: cabecera "Sell at 37c each · 63% chance within 8 h" y tabla "wait: needs 37c, under the min price"; "Try a price" arranca en 1s47 con 0 %; "1 units" [Captura] [Earthroot · Sell](capturas/actual/1920-oscuro/item_earthroot_0_sell.webp).
- **Riesgo:** Alto: aplicar a 400 unidades un precio pensado para 1.
- **Objetivo B:** una línea de decisión que manda sobre las tablas, cantidad = lo que tienes, "Try a price" desde el recomendado y "Queue N at X for Yh".
- **Maqueta:** [B · Item sheet](maquetas/png/B_item.webp). UX-021.

### J12 · Preparar la cola de venta y usarla en el juego
- **Actual:** añadir desde Today (botón en bloque), My auctions, In your bags o la ficha → Sell queue → "Send to Price Broker now" → `/reload` [Captura] [Sell queue](capturas/actual/1920-oscuro/sell_queue.webp).
- **Estimación:** 2–3 clics por ítem + 1 envío; el botón de Today es 1 clic sin control.
- **Fricción:** el botón de Today mete todo con un precio que sustituye al del addon, sin vista previa; la cola no es editable; "Clear the queue" no confirma; quitar no reenvía [Código] `gui/page_home.py:158-170`, `gui/page_sellqueue.py:68-76`.
- **Riesgo:** **Alto**: publicar a un precio viejo o inflado.
- **Objetivo B:** Today › "Review sell list…" → marcar → "Queue 7 items" (≈3 clics con control); cola sin precio fijo por defecto, con estado App → game.
- **Maqueta:** [B · Sell queue](maquetas/png/B_queue.webp). UX-001, UX-006, UX-018. Integridad: [45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md).

### J13 · Revisar subastas activas y detectar las que hay que corregir
- **Actual:** Sell › My auctions lanza el análisis → Listed now → leer el "why" de la fila [Captura] [My auctions](capturas/actual/1920-oscuro/sell_auctions.webp). La barra de estado puede mostrar "Analysing my auctions failed: unsupported operand type(s)…" [Captura].
- **Estimación:** 2–3 clics, 1–2 pantallas.
- **Fricción:** el análisis solo corre al abrir la página; cada refresco pierde la selección.
- **Riesgo:** Medio.
- **Objetivo B:** análisis en segundo plano, filtro "Needs attention" y bloque "Fix now" en Today.
- **Maqueta:** [B · My auctions](maquetas/png/B_sell.webp). UX-007, UX-015, UX-026.

### J14 · Decidir mantener, cancelar, repostear o dejar expirar
- **Actual:** My auctions dice "Repost lower", pero cancelar se hace a mano en el juego y no hay lista de cancelación [Especialista B] J14.
- **Estimación:** no se puede contar en la app; ≥2 cambios app↔juego y memoria del jugador.
- **Riesgo:** Medio (carencia funcional).
- **Objetivo B:** acción "Cancel then repost" que genera una lista de cancelación para el addon (requiere cambio en el addon, fase posterior).
- **Maqueta:** [B · My auctions](maquetas/png/B_sell.webp). UX-019.

### J15 · Ver precio e historial de ventas de un artículo
- **Actual:** Ctrl+F → nombre → Enter → ficha → Price chart o Analysis; el historial propio está repartido entre Analysis, My auctions › My results y Gold › Top items.
- **Estimación:** 3–5 clics, 2–3 pantallas.
- **Riesgo:** Bajo.
- **Objetivo B:** ficha con historial completo (ítem → ítem con ◀ ▶) y pestaña según el origen.
- **Maqueta:** [B · Item sheet](maquetas/png/B_item.webp). UX-027.

### J16 · Buscar un artículo desde cualquier pantalla
- **Actual:** Ctrl+F → 2+ letras → autocompletar → Enter [Código] `main_window.py:395-423`. Funciona bien.
- **Estimación:** 2 clics + texto. **Riesgo:** Bajo.
- **Objetivo B:** igual; más adelante, también páginas, ajustes y acciones (Ctrl+K).
- **Maqueta:** barra superior de [B · Today](maquetas/png/B_main.webp). UX-044 (fase tardía).

### J17 · Crear y gestionar una alerta de precio
- **Actual:** ficha → "☆ Follow" → "Alert…" → diálogo; gestión en Buy › Watchlist [Captura] [Watchlist](capturas/actual/1920-oscuro/buy_watchlist.webp). El clic en una notificación de flips también abre Watchlist [Código] `gui/app.py:656`.
- **Estimación:** 4–5 clics, 2–3 pantallas.
- **Fricción:** "Max/Min price" ambiguo; alertas como historial de sesión.
- **Riesgo:** Bajo.
- **Objetivo B:** Market › Watchlist con alertas vigentes, "Alert when below" y verbo único "Watch".
- **Maqueta:** [B · Watchlist](maquetas/png/B_watch.webp). UX-033, UX-012.

### J18 · Encontrar una oportunidad de crafteo
- **Actual:** Buy › Crafting → filtros → recetas → nº de crafts → "Add to craft list" → "Send to addon" → juego [Captura] [Crafting](capturas/actual/1920-oscuro/buy_crafting.webp).
- **Estimación:** 6–10 clics, 2–3 pantallas.
- **Fricción:** 25 columnas visibles (≈2985 px estimados), scroll horizontal incluso a 1920; color como único portador de significado.
- **Riesgo:** Medio.
- **Objetivo B:** destino **Craft › Recipes** con vista Simple de 8–10 columnas.
- **Maqueta:** [B · Craft › Recipes](maquetas/png/B_craft.webp). UX-024, UX-037.

### J19 · Crafting shuffle
- **Actual:** Buy › Crafting Shuffle → fila → menú "Open on the Crafting page" (solo rellena la búsqueda) → añadir allí [Captura] [Shuffle](capturas/actual/1920-oscuro/buy_shuffle.webp).
- **Estimación:** 6–9 clics, 3 pantallas.
- **Riesgo:** Bajo.
- **Objetivo B:** Craft › Shuffle como pestaña hermana, con "Add to craft list" directo.
- **Maqueta:** [B · Craft](maquetas/png/B_craft.webp). UX-037.

### J20 · Saber cuánto oro gané hoy, esta semana o este mes
- **Actual:** al menos 6 cifras: Today "Made in 7 days" (flujo de caja), Profit "Profit made" y "Cash flow", My auctions "Gold made 7/30 days", Selling results "Net earned", My flips "Money won / lost", Gold "Net" [Especialista B] J20. [Captura] `today_today` "Made in 7 days 118g 54s 94c"; `sell_bags` "Profit made" junto a "Cash flow".
- **Estimación:** 2–4 clics y 3–4 pantallas, sin una respuesta única.
- **Riesgo:** Medio: concluir que se pierde dinero tras invertir.
- **Objetivo B:** Results › **Overview** con Realised profit, Cash flow, Capital at work y Gold now, cada uno con su definición.
- **Maqueta:** [B · Results › Overview](maquetas/png/B_results.webp). UX-011.

### J21 · Qué artículos o estrategias ganan más
- **Actual:** Profit by item (solo ítems con compras registradas), Gold › Top items, Selling results "By price mode" [Captura] [Profit](capturas/actual/1920-oscuro/results_profit.webp).
- **Estimación:** 3–5 clics. **Fricción:** sin desglose por estrategia (flip, craft, farmeo).
- **Riesgo:** Bajo.
- **Objetivo B:** Results › Profit (By item / By day) y Trades, enlazados desde Overview. El desglose por estrategia sigue siendo una carencia.
- **Maqueta:** [B · Results › Overview](maquetas/png/B_results.webp). UX-011, UX-019.

### J22 · Ver el resultado completo de un flip
- **Actual:** Results › My flips → fila (coste, vendido, restante, depósitos, resultado, valor del stock) [Captura] [My flips](capturas/actual/1920-oscuro/results_myflips.webp). Es una buena tabla.
- **Estimación:** 2–3 clics, 1 pantalla. **Riesgo:** Bajo.
- **Objetivo B:** cerrados en Results › Trades; abiertos en Sell › Positions. Se conserva "Result" frente a "If stock sells".
- **Maqueta:** [B · Positions](maquetas/png/B_positions.webp). UX-019.

### J23 · Detectar mercancía estancada o inversiones problemáticas
- **Actual:** **no existe vista**. Pistas sueltas: "Unsold in a row" (Pro) en My auctions, estado "unsold" en My flips, "stuck" en la ficha [Especialista B] J23.
- **Estimación:** cruzar 3 páginas a mano.
- **Riesgo:** **Alto**: capital inmovilizado con un objetivo de reventa sin soporte (lado venta de Earthroot).
- **Objetivo B:** Sell › **Positions** con etapa (Bought → Posted → Sold), coste, objetivo, "Target status", edad y filtro "Stuck only" (≈2 clics).
- **Maqueta:** [B · Positions](maquetas/png/B_positions.webp). UX-019, UX-005.

### J24 · Saber si las recomendaciones son fiables
- **Actual:** Results › App accuracy (6 pestañas de nivel analista) + Selling results + Validation Center [Captura] [App accuracy](capturas/actual/1920-oscuro/results_accuracy.webp) con "[?] Arrives in G3".
- **Estimación:** 2–6 clics, 2–5 pantallas.
- **Riesgo:** Medio: el jugador no encuentra una señal simple y ve herramientas a medias.
- **Objetivo B:** 3 indicadores de fiabilidad en Results › Overview; el detalle en **Lab** (solo con Developer tools).
- **Maqueta:** [B · Results › Overview](maquetas/png/B_results.webp) y [B · Lab › App accuracy](maquetas/png/B_accuracy.webp). UX-013.

### J25 · Diagnosticar y arreglar un problema de sincronización
- **Actual:** tiles → Data & health › Sync & health (HTML no accionable) / In-game scans / Log / Downloads [Captura] [Sync & health](capturas/actual/1920-oscuro/data_synchealth.webp).
- **Estimación:** 2–4 clics, 2–4 pantallas.
- **Fricción:** 6 subpáginas; jerga de evidencias; el addon cita rutas de Settings que no existen [Especialista B] J25.
- **Riesgo:** Medio.
- **Objetivo B:** Data › **Status** con tres flujos y un "Fix" por problema; estado de error visible en la barra superior.
- **Maqueta:** [B · Data › Status](maquetas/png/B_data.webp) y [B · error de sync](maquetas/png/B_syncerr.webp). UX-008, UX-032.

### J26 · Cambiar de casa, personaje o contexto
- **Actual:** casa: Ctrl+7 → Advanced → pestaña Window → "Auction house shown now"; personaje: filtros por página [Código] `main_window.py:308-326`; [Captura] [Settings › Advanced](capturas/actual/1920-oscuro/settings_advanced.webp).
- **Estimación:** 4–5 clics, 3 pantallas.
- **Riesgo:** Medio: decidir mirando otra casa sin señal fuerte; la cola se guarda para la casa mostrada.
- **Objetivo B:** chip "PvE Horde · EU ▾" en la barra superior (2 clics), con marca de color si no es tu casa.
- **Maqueta:** chip en [B · Today](maquetas/png/B_main.webp). UX-014, UX-006.

### J27 · Recuperarse de datos ausentes o viejos
- **Actual:** aviso en Today si hay más de 90 min; las recomendaciones siguen activas y accionables, también "Add the Sell rows…" [Especialista B] J27.
- **Estimación:** 1–2 clics. **Riesgo:** **Alto**: actuar sobre precios viejos.
- **Objetivo B:** banda "Data 3 h old" sobre las tablas, valores atenuados y acciones de compra o venta con confirmación.
- **Maqueta:** [B · datos viejos](maquetas/png/B_stale.webp). UX-009.

### J28 · Entender una métrica desconocida
- **Actual:** tooltip de cabecera → "Formulas & methodology, section N" → Help (46 secciones sin índice clicable); glosario en App accuracy › Learn [Captura] [Methodology](capturas/actual/1920-oscuro/help_methodology.webp).
- **Estimación:** 3–6 clics + scroll. **Riesgo:** Bajo.
- **Objetivo B:** "?" en la cabecera → definición + "Open in methodology" con ancla; Help › Glossary; F1 abre la ayuda de la página.
- **Maqueta:** sin maqueta específica (Help no está maquetado). UX-028.

---

## Lectura transversal

- **Recorridos de riesgo alto:** J02, J06, J07, J08, J11, J12, J23 y J27. Seis de ellos se resuelven con la fase 0 común a todas las alternativas (UX-001 a UX-006, UX-012); J23 y parte de J02 necesitan la estructura de B (Positions, Overview).
- **Recorridos que hay que preservar:** J04 (descarga) y J16 (búsqueda).
- **Carencias funcionales** (no se arreglan moviendo pantallas): J14 (cancelar y repostear), J21 (por estrategia) y J23 (antes de Positions).
- Las reducciones de clics de este documento son estimaciones de diseño. Deberían validarse con una sesión observada con el jugador cuando exista el prototipo funcional [Hipótesis sobre el beneficio].
