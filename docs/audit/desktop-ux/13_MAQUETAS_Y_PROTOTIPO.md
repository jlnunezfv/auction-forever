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
| Buy › Flips | [A_buy](maquetas/png/A_buy.webp) | Mismas subpáginas. Las filas bloqueadas no muestran beneficio. Aviso "Automatic flips are off (default)… 2 are prepared for the addon" con "See what is prepared" (B1) |
| Sell › My auctions | [A_sell](maquetas/png/A_sell.webp) | Una columna de decisión; "Repost" explica la causa |

### Alternativa B (recomendada)

| Pantalla | Imagen | Qué muestra | UX |
|---|---|---|---|
| Ventana principal + Today | [B_main](maquetas/png/B_main.webp) | 8 destinos; barra de contexto con "Written to Data.lua 14:07 — type /reload" y edad desde el escaneo; siguiente mejor acción; "Fix now"; franja de negocio; Sell now con "Add to queue (live price)" solo en filas SELL y "Open in My auctions" en REPOST (decisión 11); Flips solo como resumen con enlace (decisión 2) | UX-001, 007, 008, 011 |
| Buy › Flips con detalle L2 | [B_buy](maquetas/png/B_buy.webp) | Flips como bandeja única; filtro Offered 3 / Held back 3 (recuentos iguales al aviso); panel: Why · Need · Gain after cut · Worst case · Recent sales · Changes if · Data age | UX-004, 012, 040 |
| Detalle de flip retenido (Earthroot) | [B_blocked](maquetas/png/B_blocked.webp) | Filtro Held back de Flips: ninguna fila con beneficio (tampoco Silk Cloth, WAIT/C), motivo legible, números que lo explican, enlace a la exposición y "Add anyway…" como excepción manual etiquetada (decisión 7) | UX-003, 004, 005, 025 |
| Sell › My auctions | [B_sell](maquetas/png/B_sell.webp) | Fila Earthroot: "Target 1s 46c has no recent sales · market 41c" | UX-005 |
| Sell › Sell queue | [B_queue](maquetas/png/B_queue.webp) | Columna Market (decisión 14); modos Live (defecto) / Minimum / Manual; con WAIT la caja queda vacía y una tarjeta muestra motivo, precio manual, edad (15 d → reconfirmar), diferencia y riesgo con "Use my price (logged in the Journal)"; "Use minimum price"; aviso a 72 h; banner "written to Data.lua 14:07 — type /reload" sin afirmar que el juego lo cargó | UX-001, 006, 008; decisiones 3, 4, 6 |
| Sell › Inventory | [B_inventory](maquetas/png/B_inventory.webp) | Origen, coste y edad de lo que tienes; "Paper value" en gris, no en verde | UX-023 |
| Sell › Positions (inversiones activas) | [B_positions](maquetas/png/B_positions.webp) | Bought → Posted → Sold por posición; capital, depósitos perdidos y "Target status"; ejemplo de pérdida y de mercancía atascada | UX-019, 005 |
| Buy › Shopping list + compras | [B_shopping](maquetas/png/B_shopping.webp) | Vista B1 "Prepared for addon": Added by you (sin caducidad, con edad; una entrada "Added anyway" con su motivo), Flips you accepted (revalidados en cada exportación, aviso a 12 h), For crafting (contador propio), Automatic flips Off por defecto con las 7 condiciones; columnas Market y contadores Recommended / Authorised / Bought / Remaining (decisión 10) | UX-002, 003, 006 |
| Ficha de ítem (Earthroot) | [B_item](maquetas/png/B_item.webp) | Una línea de decisión que manda sobre las pestañas; franja de términos; gráfico con la banda "usual" y el objetivo sin ventas | UX-021 |
| Craft › Recipes | [B_craft](maquetas/png/B_craft.webp) | Vista Simple de 8 columnas; aviso de precio de material viejo | UX-037 |
| Market › Watchlist | [B_watch](maquetas/png/B_watch.webp) | Alertas como estado (waiting / triggered) | UX-033 |
| Results › Overview | [B_results](maquetas/png/B_results.webp) | Realised profit · Cash flow · Capital at work; operaciones cerradas con pérdidas; paper trade marcado "not real"; fiabilidad resumida | UX-011 |
| Market › Items (Explore) | [B_market](maquetas/png/B_market.webp) | Filtros guardados; filas con datos viejos marcadas | UX-042, 009 |
| Data › Status | [B_data](maquetas/png/B_data.webp) | Blizzard → app (edad desde el escaneo usado) · Game → app · App → game ("Written to Data.lua"; "Loaded in game" = unknown hasta el PR D) | UX-008, 009, 032 |
| Settings › Essentials | [B_settings](maquetas/png/B_settings.webp) | Ajustes en lenguaje llano; "Automatic flips to the shopping list: Off (default) / On, only when all 7 checks pass" con las 7 condiciones; Manual nunca es modo por defecto de la cola; sin preset Risk (decisión ECO del PO) | UX-017, 002 |
| Lab › App accuracy | [B_accuracy](maquetas/png/B_accuracy.webp) | Solo con Developer tools; sin "Arrives in G3" | UX-013 |
| Estado: error de sincronización | [B_syncerr](maquetas/png/B_syncerr.webp) | "Saved in the app, but Data.lua could not be written", diferencia app / Data.lua, "Retry now" | UX-006, 008 |
| Estado: datos viejos o insuficientes | [B_stale](maquetas/png/B_stale.webp) | Banner con antigüedad; valores atenuados con "(old data)"; "Add" deshabilitado con motivo; fila "Not enough data" | UX-009 |

### Alternativa C (cockpit, no recomendada como destino)

| Pantalla | Imagen | Qué muestra |
|---|---|---|
| Ventana principal + paleta | [C_main](maquetas/png/C_main.webp) | Sin barra lateral; modos Now / Workbench / Book / Insights; paleta ⌘K |
| Now | [C_today](maquetas/png/C_today.webp) | Bandeja de acciones con panel de ítem acoplado |
| Workbench (lente Flips) | [C_buy](maquetas/png/C_buy.webp) | Tabla maestra con lentes |
| Book | [C_sell](maquetas/png/C_sell.webp) | Positions, Trades, Shopping list, Sell queue y Capital en un libro |

## Cobertura de los ejemplos pedidos

| Ejemplo pedido | Dónde aparece |
|---|---|
| Oportunidad excelente | Arthas' Tears, confianza A ([B_buy](maquetas/png/B_buy.webp)) |
| Oportunidad marginal | Stranglekelp, "Marginal: gain after cut 6 %" ([B_buy](maquetas/png/B_buy.webp)) |
| Oportunidad bloqueada | Earthroot y Wild Steelbloom ([B_blocked](maquetas/png/B_blocked.webp)) |
| Pérdidas | Wild Steelbloom −1g 22s ([B_results](maquetas/png/B_results.webp)); Earthroot −1g 08s si se vende ahora y depósitos perdidos ([B_positions](maquetas/png/B_positions.webp)) |
| Confianza baja | Silk Cloth, confianza C, retenida sin beneficio ([B_blocked](maquetas/png/B_blocked.webp)); "3 days of data" ([B_stale](maquetas/png/B_stale.webp)) |
| Datos viejos | [B_stale](maquetas/png/B_stale.webp) |
| Sincronización pendiente | "Written to Data.lua 14:07 — type /reload" ([B_queue](maquetas/png/B_queue.webp), [B_data](maquetas/png/B_data.webp)) |
| Excepción manual a un bloqueo | "Add anyway…" ([B_blocked](maquetas/png/B_blocked.webp)); Wild Steelbloom "Added anyway" ([B_shopping](maquetas/png/B_shopping.webp)) |
| Precio manual en WAIT (decisión 4) | Earthroot en [B_queue](maquetas/png/B_queue.webp) |
| Error de sincronización | [B_syncerr](maquetas/png/B_syncerr.webp) |
| Operaciones completadas | Trades closed ([B_results](maquetas/png/B_results.webp)); Vision Dust "60 ✓" ([B_shopping](maquetas/png/B_shopping.webp)) |

## Limitaciones

- Las maquetas se revisaron el 20-12-2026 tras la [revisión 19](19_REVISION_INDEPENDIENTE.md) para cumplir las decisiones del PO ([informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §16): Flips como bandeja única, vocabulario de sincronización con evidencia, modos de cola de la decisión 4, sin caducidades en entradas manuales y mercado por fila. Los contadores por intención y el registro de "Use my price" dependen de B2 y A2b (fase 2, no autorizada).

- No hay maqueta interactiva de cada diálogo (Review sell list…, confirmaciones). Se describen en [15](15_EXPERIENCIA_RECOMENDADA.md) y en el backlog.
- No se han hecho pruebas con usuarios sobre el prototipo. El plan está en [18](18_PRUEBAS_Y_ACEPTACION.md).
- Las maquetas se dibujan a 1440×880 lógicos. La comprobación a 1366×768 y 125 % es un criterio de aceptación de la implementación, no algo que la maqueta demuestre.
