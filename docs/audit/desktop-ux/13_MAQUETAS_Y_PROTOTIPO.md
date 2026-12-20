# 13. Maquetas y prototipo navegable

## Cómo abrirlo

- **Prototipo navegable:** abrir [maquetas/prototipo.html](maquetas/prototipo.html) con un navegador, haciendo doble clic. Es un único fichero HTML/CSS/JS sin dependencias ni red.
  - La columna de la izquierda lista todas las pantallas.
  - "Light / Dark" cambia el tema. Usa los tokens del [sistema visual](10_SISTEMA_VISUAL.md).
  - "Compare with current" pone al lado la captura real de la pantalla equivalente de hoy (main `e010d83`).
  - Se puede enlazar una pantalla directamente con `prototipo.html#B_queue`. Con `?bare=1` se oculta la columna de navegación y con `?theme=light` se abre en claro.
- **Imágenes:** [maquetas/png/](maquetas/png/), una `.webp` por pantalla a 2× (2880×1760). Se generan con [herramientas/render_mockups.js](herramientas/render_mockups.js) (Playwright).

**Todos los datos son ficticios** y cada pantalla lleva la marca "FICTITIOUS DATA". Las cifras de Earthroot imitan el caso real (lote de 4.302 a 37c, objetivo 1s 46c, precio que cae), pero el resto es ilustrativo. Una maqueta en HTML no es la app Qt: muestra jerarquía, textos y estados, no el píxel final. Las fuentes y los tamaños se aproximan a Segoe UI 10 pt.

## Pantallas

### Estado actual (capturas reales, no maquetas)

En el prototipo, grupo "Current". Son capturas de la app real con la base de datos ficticia: [Today](capturas/actual/1920-oscuro/today_today.webp), [Flips](capturas/actual/1920-oscuro/buy_flips.webp), [Sell queue](capturas/actual/1920-oscuro/sell_queue.webp), [My auctions](capturas/actual/1920-oscuro/sell_auctions.webp), [ficha de Earthroot](capturas/actual/1920-oscuro/item_earthroot_0_sell.webp), [Sync & health](capturas/actual/1920-oscuro/data_synchealth.webp) y [Settings](capturas/actual/1920-oscuro/settings_settings.webp). Las 38 capturas por tema están en [capturas/actual/](capturas/actual/).

### Alternativa A (conservadora)

| Pantalla | Imagen | Qué muestra |
|---|---|---|
| Ventana principal + Today | [A_main](maquetas/png/A_main.webp) | Barra de contexto con casa y tres señales de sincronización. Bloque "Fix now". Columna "Gain" homogénea. "Review sell list…" sustituye al botón masivo |
| Buy › Flips | [A_buy](maquetas/png/A_buy.webp) | Mismas subpáginas. Las filas bloqueadas no muestran beneficio. Aviso "4 flips are sent to the game automatically" con "See what is sent" |
| Sell › My auctions | [A_sell](maquetas/png/A_sell.webp) | Una columna de decisión; "Repost" explica la causa |

### Alternativa B (recomendada)

| Pantalla | Imagen | Qué muestra | UX |
|---|---|---|---|
| Ventana principal + Today | [B_main](maquetas/png/B_main.webp) | 8 destinos; barra de contexto; siguiente mejor acción; "Fix now"; franja de negocio con cifras canónicas; bloques Sell y Buy separados; "Add to queue (live price)" | UX-001, 007, 008, 011 |
| Buy › Deals con detalle L2 | [B_buy](maquetas/png/B_buy.webp) | Panel de detalle: Why · Need · Gain after cut · Worst case · Recent sales · Changes if · Data age | UX-004, 040 |
| Detalle de flip bloqueado (Earthroot) | [B_blocked](maquetas/png/B_blocked.webp) | "Held back": sin cifra de beneficio, motivo legible, números que lo explican y enlace a la exposición | UX-004, 005, 025 |
| Sell › My auctions | [B_sell](maquetas/png/B_sell.webp) | Fila Earthroot: "Target 1s 46c has no recent sales · market 41c" | UX-005 |
| Sell › Sell queue | [B_queue](maquetas/png/B_queue.webp) | Modo de precio por entrada (Live / Minimum / Manual), edad del precio manual, consejo actual y estado en el juego por entrada; banner "waiting for /reload" | UX-001, 006, 008; informe 45 |
| Sell › Inventory | [B_inventory](maquetas/png/B_inventory.webp) | Origen, coste y edad de lo que tienes; "Paper value" en gris, no en verde | UX-023 |
| Sell › Positions (inversiones activas) | [B_positions](maquetas/png/B_positions.webp) | Bought → Posted → Sold por posición; capital, depósitos perdidos y "Target status"; ejemplo de pérdida y de mercancía atascada | UX-019, 005 |
| Buy › Shopping list + compras | [B_shopping](maquetas/png/B_shopping.webp) | Exactamente lo que recibe AF-Buy, en tres orígenes; "For crafting · never blocked by flip checks"; comprado / pendiente; pestaña Purchases | UX-002, 003 |
| Ficha de ítem (Earthroot) | [B_item](maquetas/png/B_item.webp) | Una línea de decisión que manda sobre las pestañas; franja de términos; gráfico con la banda "usual" y el objetivo sin ventas | UX-021 |
| Craft › Recipes | [B_craft](maquetas/png/B_craft.webp) | Vista Simple de 8 columnas; aviso de precio de material viejo | UX-037 |
| Market › Watchlist | [B_watch](maquetas/png/B_watch.webp) | Alertas como estado (waiting / triggered) | UX-033 |
| Results › Overview | [B_results](maquetas/png/B_results.webp) | Realised profit · Cash flow · Capital at work; operaciones cerradas con pérdidas; paper trade marcado "not real"; fiabilidad resumida | UX-011 |
| Market › Items (Explore) | [B_market](maquetas/png/B_market.webp) | Filtros guardados; filas con datos viejos marcadas | UX-042, 009 |
| Data › Status | [B_data](maquetas/png/B_data.webp) | Blizzard → app · Game → app · App → game, con revisión por lista | UX-008, 032 |
| Settings › Essentials | [B_settings](maquetas/png/B_settings.webp) | Unos 7 ajustes en lenguaje llano; "Deals sent to the game: Off / Only ones I accept / Confidence A automatically" | UX-017, 002 |
| Lab › App accuracy | [B_accuracy](maquetas/png/B_accuracy.webp) | Solo con Developer tools; sin "Arrives in G3" | UX-013 |
| Estado: error de sincronización | [B_syncerr](maquetas/png/B_syncerr.webp) | "Saved in the app but NOT sent to the game", diferencia app/juego, "Retry now" | UX-006, 008 |
| Estado: datos viejos o insuficientes | [B_stale](maquetas/png/B_stale.webp) | Banner con antigüedad; valores atenuados con "(old data)"; "Add" deshabilitado con motivo; fila "Not enough data" | UX-009 |

### Alternativa C (cockpit, no recomendada como destino)

| Pantalla | Imagen | Qué muestra |
|---|---|---|
| Ventana principal + paleta | [C_main](maquetas/png/C_main.webp) | Sin barra lateral; modos Now / Workbench / Book / Insights; paleta ⌘K |
| Now | [C_today](maquetas/png/C_today.webp) | Bandeja de acciones con panel de ítem acoplado |
| Workbench (lente Deals) | [C_buy](maquetas/png/C_buy.webp) | Tabla maestra con lentes |
| Book | [C_sell](maquetas/png/C_sell.webp) | Positions, Trades, Shopping list, Sell queue y Capital en un libro |

## Cobertura de los ejemplos pedidos

| Ejemplo pedido | Dónde aparece |
|---|---|
| Oportunidad excelente | Arthas' Tears, confianza A ([B_buy](maquetas/png/B_buy.webp)) |
| Oportunidad marginal | Stranglekelp, "Marginal: gain after cut 6 %" ([B_buy](maquetas/png/B_buy.webp)) |
| Oportunidad bloqueada | Earthroot y Wild Steelbloom ([B_blocked](maquetas/png/B_blocked.webp)) |
| Pérdidas | Wild Steelbloom −1g 22s ([B_results](maquetas/png/B_results.webp)); Earthroot −1g 08s si se vende ahora y depósitos perdidos ([B_positions](maquetas/png/B_positions.webp)) |
| Confianza baja | Silk Cloth, confianza C, "3 days of data" ([B_buy](maquetas/png/B_buy.webp), [B_stale](maquetas/png/B_stale.webp)) |
| Datos viejos | [B_stale](maquetas/png/B_stale.webp) |
| Sincronización pendiente | "waiting for /reload" ([B_queue](maquetas/png/B_queue.webp), [B_data](maquetas/png/B_data.webp)) |
| Error de sincronización | [B_syncerr](maquetas/png/B_syncerr.webp) |
| Operaciones completadas | Trades closed ([B_results](maquetas/png/B_results.webp)); Vision Dust "60 ✓" ([B_shopping](maquetas/png/B_shopping.webp)) |

## Limitaciones

- No hay maqueta interactiva de cada diálogo (Review sell list…, confirmaciones). Se describen en [15](15_EXPERIENCIA_RECOMENDADA.md) y en el backlog.
- No se han hecho pruebas con usuarios sobre el prototipo. El plan está en [18](18_PRUEBAS_Y_ACEPTACION.md).
- Las maquetas se dibujan a 1440×880 lógicos. La comprobación a 1366×768 y 125 % es un criterio de aceptación de la implementación, no algo que la maqueta demuestre.
