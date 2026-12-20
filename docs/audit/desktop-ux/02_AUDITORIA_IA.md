# 02. Auditoría crítica de la arquitectura de información

**Estado:** auditoría del 20-12-2026 sobre `main` `e010d83` (app 2.0.572). Base: [especialistas/A_IA.md](especialistas/A_IA.md) §2-§5, con aportes de B, C y E. Los ids de solución son los de [14_BACKLOG_UX.md](14_BACKLOG_UX.md); el destino de cada función está en [16_TRAZABILIDAD.md](16_TRAZABILIDAD.md) y el inventario de partida en [01_INVENTARIO.md](01_INVENTARIO.md).

**Etiquetas:** [Código] verificado en código (rutas relativas a `downloader/auction_forever/`); [Captura] visto en [capturas/actual/](capturas/actual/) (base de datos ficticia); [Especialista X] dato de un informe sin reverificar aquí; [Hipótesis] inferencia no observada. El especialista A trabajó sin capturas; cuando una afirmación suya se ha confirmado después en captura, se indica.

---

## 1. Diagnóstico en una página

1. **El esqueleto 2.0 es sensato y se conserva.** Cinco destinos de trabajo ordenados por prioridad diaria (Today › Sell › Buy › Results › Explore) y una zona "APP" separada para administrar. Recuerda la última subpágina y reabre donde se dejó [Código] `gui/main_window.py:44-75, 160, 368`.
2. **Su defecto principal es de implementación: dos páginas internas se reparten entre destinos.** Portfolio aparece en Sell, Buy y Results, y Opportunities en Buy y Results, arrastrando cabecera, filtros y tarjetas ajenas (A-01 → **UX-010**). [Captura] [In your bags](capturas/actual/1920-oscuro/sell_bags.webp) muestra "Period", "Profit made" y "Cash flow" dentro de Sell.
3. **No hay una cifra canónica de "lo que gané"**: entre 7 y 8 cifras con nombres y fórmulas distintas en 5 sitios (A-03 → **UX-011**).
4. **Herramientas de laboratorio y del Product Owner a la vista del jugador**: Validation Center con "Record acceptance", Model Lab con "[?] Arrives in G3", la mitad de Help como registro de PR (A-04, A-11 → **UX-013**, **UX-028**). [Captura] [Validation Center](capturas/actual/1920-oscuro/data_validation.webp), [App accuracy](capturas/actual/1920-oscuro/results_accuracy.webp).
5. **El ciclo app ↔ juego no se ve completo**: hay tiles para Blizzard → app y juego → app, pero no para app → juego (A-09 → **UX-008**). [Captura] [Today](capturas/actual/1920-oscuro/today_today.webp): "Prices sent to the addon: never yet".
6. **El ciclo de un flip cruza 4 sitios y la posición abierta no tiene hogar**: Buy › Flips → Buy › Buy list → (juego) → Buy list › Purchases → (Sell, sin vista de posición) → Results › My flips (A-14 → **UX-019**).

---

## 2. Auditoría por criterio

| Criterio | Diagnóstico | Evidencia |
|---|---|---|
| Entradas de primer nivel | 8 + encabezado "APP": razonable. | [Código] `main_window.py:44-75` |
| Profundidad | 3 niveles fijos; hasta 5 en App accuracy (tarjeta › Reconfigure › Settings). Buy suma hasta 11 vistas (5 subpáginas + pestañas). La ficha queda fuera de la jerarquía. | [Especialista A] §2, A-13 |
| Agrupación | Sell y Buy por verbo y Results por resultado (bien). Pero Results mezcla rendimiento comercial con meta-evaluación del modelo; Crafting (producción) está en Buy; los eventos del gráfico están en Database. | [Especialista A] §1.9, §2 |
| Orden | Today › Sell › Buy sigue la prioridad diaria (bien). Watchlist es la última de Buy aunque genera alertas en Today. | [Código] `main_window.py:45-55` |
| Visibilidad de lo importante | Badges y Today funcionan. Falta el envío app → juego; la casa mostrada solo aparece en el pie gris. | [Captura] `today_today` (pie "Showing: PvE Horde auction house") |
| Diario frente a administración | Separados por "APP", pero App accuracy (con Model Lab) vive en la zona diaria y el badge rutinario "N new" de escaneos vive en la zona admin. | [Código] `main_window.py:878-879` |
| Análisis frente a ejecución | Flips mezcla ambos y está bien. La ficha tiene "Add to sell queue" como primario aunque se llegue desde Buy. | [Código] `gui/page_item.py:160-169` |
| Terminología | Follow / Follow on paper / ☆ Follow; Database ≠ "Maintenance"; "Sell" (pestaña) = posting assistant; referencias a nombres que no existen ("Opportunities", "Advice", "Portfolio"). | [Código] `main_window.py:655` ("Settings, Advice"); [Especialista A] A-07 |
| Duplicados | Compute readiness ×2; Send prices ×3; Pro ×4; casa ×3; Budget ×2. | [Especialista A] §2, A-12 |
| Funciones fragmentadas | Portfolio (3 destinos), Opportunities (2), resultados (5 sitios), lista de compra (3 sitios), sincronización (tiles + 3 páginas + Today). | [Especialista A] A-01, A-03, A-06, A-09 |
| Opciones ocultas | Menús de tiles solo con clic derecho; tarjetas de la ficha solo en Pro; casa en Advanced › Window; glosario en App accuracy › Learn. | [Especialista A] §2 |
| Crecimiento | Buy saturado; Help no escala (46 secciones lineales); el patrón "página repartida" no escala. | [Especialista A] §2 |
| Legibilidad de la propia navegación | Subnav recortada incluso a 1920 ("Watch◂▸", "Datab◂▸"); "Sync & health" se pinta "Sync _health". | [Captura] `buy_crafting`, `data_validation` |

---

## 3. Problemas de IA (A-01..A-17) y su id de backlog

Prioridad = la del backlog consolidado. "Sin id propio" significa que el problema no tiene fila UX y solo lo resuelve la reorganización de la alternativa B ([12_ALTERNATIVAS.md](12_ALTERNATIVAS.md)).

| A | Problema (resumen) | Evidencia principal | UX | Prio. |
|---|---|---|---|---|
| ALERTA-1 / A-02 | Badge, notificación y tarjeta de Today cuentan flips distinto; la notificación incluye confianza C y su clic abre Watchlist. | [Código] `market.py:371-383`, `gui/app.py:656`, `gui/page_home.py:217` | UX-012 (y UX-002 para la lista automática) | P1 |
| A-01 | Páginas repartidas: cabecera, Period, tarjetas y filtros ajenos; un único `self.period` para tres destinos. | [Código] `main_window.py:290-302`, `gui/page_portfolio.py:94-99`; [Captura] `sell_bags` | UX-010 | P1 |
| A-03 | 7–8 cifras de "lo ganado" sin definición canónica. | [Código] `page_home.py:91-92`, `page_portfolio.py:110-114`; [Captura] `today_today` "Made in 7 days 118g 54s 94c" | UX-011 | P1 |
| A-04 | Laboratorio y gobierno de producto visibles; App accuracy en Results. | [Código] `gui/page_validation.py:48-57`; [Captura] `data_validation`, `results_accuracy` | UX-013 | P1 |
| A-05 | Casa escondida en Settings › Advanced › Window, en 3 sitios, con tooltip de ruta errónea. | [Código] `main_window.py:207-211, 311-326` | UX-014 | P1 |
| A-06 | La lista de AF-Buy se alimenta desde 3 sitios con dos conceptos de "buy list"; la parte automática no se ve. | [Código] `broker_export.py:253-272`, `gui/page_portfolio.py:388-389` | UX-002 | P0 |
| A-07 | Terminología inconsistente y nombres inexistentes. | [Código] `page_lists.py:348-351`, `page_tools.py:33` | UX-041 | P3 |
| A-08 | Historial sin id de ítem; Back solo en la ficha; la ficha abre en la última pestaña usada. | [Código] `main_window.py:444-448`, `page_item.py:360-365` | UX-027 | P2 |
| A-09 | Falta el tile app → juego; menús de tiles solo con clic derecho. | [Código] `main_window.py:184-262`; [Captura] `today_today` | UX-008 | P1 |
| A-10 | Data & health: 6 subpáginas solapadas, eventos del gráfico en Maintenance, badge rutinario. | [Código] `gui/page_tools.py:60-78`; [Captura] `data_validation` ("Sync _health") | UX-032 | P2 |
| A-11 | Help de 46 secciones con registro de PR; glosario fuera de Help; F1 = atajos. | [Código] `methodology.py`, `main_window.py:365` | UX-028 | P2 |
| A-12 | Settings mezcla app y modelo; 7 botones de cabecera; controles duplicados. | [Código] `page_settings.py:51-103`; [Captura] `settings_advanced` | UX-017 (y UX-020 para Pro) | P1 |
| A-13 | Buy saturado (11 vistas) y Crafting mal ubicado. | [Código] `main_window.py:50-55` | Sin id propio: destino **Craft** de la alternativa B | — |
| A-14 | Inventario y capital no son conceptos; la posición abierta no tiene hogar. | [Código] `page_lists.py:140-146` | UX-019 (y UX-005, UX-023 para valoraciones) | P1 |
| A-15 | Market y Auction browser se distinguen mal. | [Código] `gui/page_downloads.py:27-28` | UX-042 | P3 |
| A-16 | Acciones destructivas sin patrón común. | [Código] `gui/page_sellqueue.py:70-72` | UX-018 | P1 |
| A-17 | Búsqueda solo de ítems; F1 no es ayuda. | [Código] `main_window.py:395-407` | UX-044 (búsqueda), UX-028 (F1) | P3 |

Hallazgos de otros especialistas con efecto directo en la IA: UX-007 (Today depende de visitar My auctions; [Captura] "To fix –, open My auctions"), UX-009 (frescura contradictoria; [Captura] tile "Download API never" junto a "Data: 06:46"), UX-016 (la ventana no cabe en 1366×768 ni al 125 %), UX-021 (la ficha se contradice) y UX-026 (excepción Python en la barra de estado).

---

## 3 bis. Detalle de los problemas estructurales

### El ciclo de un flip, hoy y en la alternativa B

| Etapa | Hoy | Alternativa B | Evidencia / UX |
|---|---|---|---|
| Encontrar | Buy › Flips (badge con otro recuento) | Buy › Flips (mismo recuento en badge, Today y página) | [Captura] [Flips](capturas/actual/1920-oscuro/buy_flips.webp); UX-012 |
| Decidir | Flips Simple sin riesgo visible → activar Pro o abrir ficha › Analysis | Panel de detalle L2 junto a la tabla | [Código] `gui/page_lists.py:84-98`; UX-020, UX-040 |
| Planear | Buy › Buy list (solo la parte manual; la automática no se ve) | Buy › Shopping list = lo que verá AF-Buy | [Código] `broker_export.py:253-272`; UX-002 |
| Comprar | En el juego | En el juego | — |
| Registrar | Buy › Buy list › Purchases (botón "Record a purchase…" muerto en ese destino) | Shopping list › Purchases | [Código] `gui/page_portfolio.py:392-397`; UX-010, UX-022 |
| Vender lo comprado | Sell › In your bags, sin marca de flip ni objetivo vigente | Sell › Positions (etapa, coste, objetivo, Target status) | UX-019, UX-005 |
| Ver el resultado | Results › My flips (con filtros de Flips que no hacen nada) | Results › Trades | UX-010 |

Hoy son 4 destinos y la etapa "comprado, aún sin vender" no tiene hogar. En B son 3 destinos (Buy, Sell, Results), cada etapa tiene una vista y Today muestra el resumen del ciclo [Especialista A] §2 y P10; maqueta [B · Positions](maquetas/png/B_positions.webp).

### Páginas repartidas (A-01 → UX-010)

- **Causa** [Código]: `_show_inner_tabs` (`gui/main_window.py:290-302`) solo cambia el título y oculta pestañas; subtítulo, filtros, tarjetas y botones son de la página completa.
- **Efectos visibles**: "Period" y "Profit made / Cash flow / Paper trades" en Sell › In your bags y en Buy › Buy list, que además lleva el subtítulo de Portfolio "What you hold and what you made." [Captura] `sell_bags`, [Buy list](capturas/actual/1920-oscuro/buy_list.webp); Confidence A/B/C y near misses en Results › My flips [Código] `gui/page_lists.py:39-58`.
- **Efecto oculto**: un único `self.period` hace que cambiar el periodo en Results › Profit cambie también las tarjetas de Sell [Código] `gui/page_portfolio.py:94-99`.
- **Solución**: una subpágina = una página con cabecera propia; separación mecánica de las clases, reutilizando las tablas. Es requisito previo de Inventory, Shopping list, Trades y Positions.

### Cifras de "lo ganado" (A-03 → UX-011)

| Cifra | Dónde | Qué mide |
|---|---|---|
| Made in 7 days | Today | Flujo de caja (resta compras) [Código] `page_home.py:91-92` |
| Profit made | Results › Profit, y por arrastre en Sell y Buy | Beneficio FIFO |
| Cash flow | Results › Profit | Ventas − compras |
| Gold made 7 / 30 days | Sell › My auctions | Correo de subastas |
| Net earned | My auctions › Selling results | Ventas netas |
| Money won / lost | Results › My flips | Resultado de flips |
| Net / Net per hour played | Results › Gold | Todo el oro, todas las fuentes |
| Gold by source, INGPAH | App accuracy › Economic performance | Indicadores del modelo |

[Especialista A] A-03. [Captura] `today_today` "Made in 7 days 118g 54s 94c" frente a `sell_bags` "Profit made" y "Cash flow" con valores distintos. Solución: glosario cerrado (Realised profit, Cash flow, Paper value, Capital at work) y una sola cifra titular en Results › Overview que Today reutiliza con la misma etiqueta.

### Laboratorio a la vista (A-04 → UX-013)

[Captura] [Validation Center](capturas/actual/1920-oscuro/data_validation.webp) muestra herramientas del PO ("Record acceptance", "sv_copy_checked_by_claude"); [App accuracy](capturas/actual/1920-oscuro/results_accuracy.webp) muestra "[?] Arrives in G3". [Código] "Compute readiness" está en dos páginas (`gui/page_checks.py:225-232`, `gui/page_validation.py:36-39`). Para el jugador es ruido y transmite un producto a medias; para el PO son herramientas necesarias. Por eso la solución no elimina nada: lo agrupa en **Lab**, visible con "Show developer tools" ([16](16_TRAZABILIDAD.md) §5, §7).

### Contexto de casa (A-05 → UX-014)

[Código] el combo de casa se crea en `main_window.py:311-326` pero no se añade a la barra; vive en Settings › Advanced › Window, y el tooltip del pie ("Change it in Settings > Window", `:209-210`) omite el paso por Advanced. La casa aparece en tres sitios de Settings. La Sell queue y la Buy list se guardan para la casa **mostrada** (UX-006), así que una casa equivocada sin señal visible tiene efecto en el juego. [Captura] el único rastro visible es el pie gris "Showing: PvE Horde auction house" de [Today](capturas/actual/1920-oscuro/today_today.webp).

## 4. Respuestas a las preguntas de IA

Respuesta corta; la argumentación completa está en [Especialista A] §3. Donde la alternativa B de [12_ALTERNATIVAS.md](12_ALTERNATIVAS.md) decidió algo distinto a la propuesta de A, manda B y se indica.

| # | Pregunta | Respuesta |
|---|---|---|
| P1 | ¿My flips en Results y Flips en Buy? | Un flip cerrado es un resultado: Results › **Trades**. Un flip abierto es mercancía por vender: Sell › **Positions** (alternativa B) y marca "From flip" en Inventory. My flips deja de compartir página con Flips. |
| P2 | ¿Purchases junto a Buy list? | Buy list es intención y Purchases es registro. A propone Results › Purchases; **B lo deja como pestaña de Buy › Shopping list** para cuadrar lo planeado con lo hecho. Se sigue B. |
| P3 | ¿Dónde va Watchlist? | Es seguimiento de precios, útil para comprar y vender: **Market › Watchlist**, con un solo verbo "Watch". Las alertas siguen llegando a Today. |
| P4 | ¿Separar Crafting y Shuffle? | No como hermanos de Buy: Shuffle es una lente sobre las recetas. **Craft › Recipes · Shuffle · Craft list**. |
| P5 | ¿Crafting merece espacio propio? | Sí: es otro flujo (producción por personaje) y libera Buy. Destino **Craft** (Ctrl+4 en B). |
| P6 | ¿Market frente a Auction browser? | Market = estado agregado; Auction browser = forense de una descarga. Auction browser pasa a **Data › Downloads › Download history**. |
| P7 | ¿Se entiende Profit frente a Gold? | No sin tooltips. Results › **Profit** (solo comercio) y **Gold ledger** (todo el oro), con frase fija bajo el título y una cifra de reconciliación. |
| P8 | ¿Dónde vive el inventario? | Sell › **Inventory** (antes "In your bags", porque incluye banco y correo), sin tarjetas de periodo, con origen, coste y edad. El valor total va a Results › Overview. |
| P9 | ¿Dónde se gestiona el capital? | Hoy no existe. Tarjeta **Capital at work** en Results › Overview (oro, stock a coste y a valor, comprometido en la lista) y vista Positions. |
| P10 | ¿Oportunidades y posiciones en un solo flujo? | Flujo enlazado, no pantalla única: Flips → Shopping list → Bought → Posted → Closed, con contadores y enlaces. |
| P11 | ¿App accuracy es resultado o diagnóstico? | Diagnóstico. Resumen de 3 indicadores en Results › Overview ("Reliability"); el detalle completo, Model Lab incluido, a **Lab**. Learn → Help › Glossary. |
| P12 | ¿Validation, Sync & health, Downloads, In-game scans? | Tres preguntas, cuatro páginas. **Data › Status** con tres flujos (Blizzard → app, Game → app, App → game) + detalle. Validation Center → **Lab**. |
| P13 | ¿Demasiadas funciones técnicas visibles? | Sí. Interruptor "Show developer tools" (apagado por defecto, encendido en la instalación del PO) que muestra **Lab**. "API: N requests" pasa al tooltip del indicador de datos. |
| P14 | ¿Cómo organizar Settings? | Niveles en lugar de 13 pestañas planas. B: **Essentials · Preferences · Strategy · Advanced · Files & addons**; diff antes de guardar (UX-017). |
| P15 | ¿Basta con la Ayuda? | No. Help: **Getting started · Game ↔ app loop · Glossary · Formulas & methodology · Shortcuts · Release notes**, con F1 y "?" por página (UX-028). |
| P16 | ¿Es intuitiva una página repartida? | No: una subpágina = una página (UX-010). |
| P17 | ¿Selector global de casa? | El usuario opera en la práctica en una sola casa ([Especialista A] §3, dato de la memoria del proyecto). Ni selector prominente ni escondido: **chip de contexto** en la barra superior, texto si solo hay una casa y marca de color si la mostrada no es la propia (UX-014). |
| P18 | ¿Se vuelve fácil al contexto anterior? | Solo a medias. Historial con id de ítem y pestaña, ◀ ▶ en la barra superior y botón de ratón atrás (UX-027). |

---

## 5. Lo que hay que conservar

| Elemento | Por qué | Evidencia |
|---|---|---|
| 5 destinos de trabajo + zona APP | Separan el trabajo diario de la administración y siguen la prioridad diaria | [Código] `main_window.py:39-75` |
| Today como bandeja priorizada con doble clic a la acción | Es el corazón del uso de "mirar unos segundos" | [Código] `gui/page_home.py:19-60, 142-148` |
| Memoria de la última subpágina y reapertura donde se dejó | Reduce clics en cada sesión | [Código] `main_window.py:160, 368` |
| Badges de trabajo pendiente | Llaman la atención sin abrir páginas | [Captura] `today_today` ("Buy (2)") |
| Tiles de sincronización con estado, hora y menú | Buen patrón; solo falta el tercer flujo | [Código] `main_window.py:213-239` |
| Búsqueda global Ctrl+F | Rápida y disponible en todas partes | [Código] `main_window.py:395-423` |
| Simple/Advanced con búsqueda y Reconfigure → pestaña exacta | Buen camino del diagnóstico al ajuste | [Especialista A] §5; [Especialista B] §3.27 |
| Menús contextuales con "Open item sheet" y exportación universal | Consistentes | [Especialista A] §1.6 |
| "More ▸" en los subtítulos | Explicación larga disponible sin estorbar | [Captura] `today_today` |
| Línea de decisión grande en la ficha | Mejor patrón de decisión de la app (falta que mande sobre las tablas: UX-021) | [Especialista B] §3.24 |

---

## 6. Posible problema económico (solo se registra)

La notificación y el badge de flips no filtran por confianza, mientras la lista sí [Código] `market.py:371-383` frente a `gui/page_lists.py:41-46`. Si los flips de confianza C rinden peor, la notificación los promociona. El impacto en oro es [Hipótesis]. La parte de IA se corrige con UX-012; la decisión sobre qué grados se exportan a AF-Buy es ECO-03 en [14_BACKLOG_UX.md](14_BACKLOG_UX.md). Los hallazgos de integridad de cola, lista y sincronización están en [45_INTEGRIDAD_DECISIONES_ECONOMICAS.md](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) y no se repiten aquí.
