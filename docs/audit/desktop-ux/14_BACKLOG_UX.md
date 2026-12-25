# 14. Backlog UX consolidado y priorizado

**Estado:** propuesta, 20-12-2026. Auditoría sobre `main` `e010d83` (app 2.0.572, Price Broker 2.12.0, Scanner 1.10.0). No hay ningún cambio de código asociado.

## Cómo leer este backlog

- Cada hallazgo **UX-NNN** agrupa los hallazgos de los especialistas que comparten una misma causa raíz. Las fuentes están en la columna "Origen", por ejemplo `B-03` (ver [especialistas/](especialistas/)). La evidencia detallada, con todas las referencias `archivo:línea`, está en el informe de origen. Aquí va solo la referencia principal.
- **Evidencia:** `[Código]` significa verificado leyendo el código. `[Captura]` significa visto en una captura real de la app de `main`, ejecutada con datos ficticios (ver [capturas/actual/](capturas/actual/)). `[Hipótesis]` es una inferencia que no se ha observado.
- **Prioridad:**
  - **P0:** puede provocar pérdidas de oro o acciones equivocadas.
  - **P1:** dificulta mucho una tarea frecuente o importante.
  - **P2:** genera fricción o confusión.
  - **P3:** consistencia o pulido.
- **Decisiones del PO:** el [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §16 prevalece. Cuando un hallazgo ya lo cubre un PR borrador de la fase 1 (#150–#155), se indica **"Cubierto por #…; la UX verifica"** y la solución UX se limita a lo que el PR no cubre.
- **Frecuencia:** es una estimación de diseño (diaria, semanal u ocasional), no una medición.
- **Esfuerzo:** S son menos de 1 día; M, de 1 a 3 días; L, más de 3 días. Todo para una persona y estimado.
- **Tipo:**
  - **NAV:** arquitectura de información o navegación.
  - **COMP:** comportamiento.
  - **VIS:** diseño visual.
  - **CF:** carencia funcional.
  - **ECO:** posible problema del modelo económico. Se registra, pero no se arregla aquí.
  - **PERF:** rendimiento percibido.
  - **DT:** deuda técnica que afecta a la UX.

## Resumen

| Prioridad | Nº | Hallazgos |
|---|---|---|
| P0 | 6 + 1 | UX-001 a UX-006 (en gran parte cubiertos por #150–#155) y UX-017 en su parte `only_my_house` (subida a P0 por la revisión 19) |
| P1 | 17 | UX-007 a UX-023 (UX-015, P1 alto) |
| P2 | 17 | UX-024 a UX-040 |
| P3 | 5 | UX-041 a UX-044, UX-047 |
| **Total** | **44** | agrupan ~110 hallazgos de los especialistas A–E |
| Iniciativas del PO | 2 | UX-045 Investment monitoring, UX-046 Gestión del almacenamiento (solo backlog) |

---

## P0: pueden hacer perder oro o llevar a una acción equivocada

### UX-001 · P0 · COMP · El precio de la Sell queue se impone a la sugerencia en vivo del addon, no caduca, y Today lo mete en bloque sin vista previa
- **Estado:** **Cubierto en su mayor parte por [A1 #154](https://github.com/jlnunezfv/auction-forever/pull/154) y [A2a #153](https://github.com/jlnunezfv/auction-forever/pull/153); la UX verifica.** Pendiente para UX: el editor de modos y el flujo de la decisión 4 (PR A2b, fase 2, no autorizado) y su presentación.
- **Afecta a:** Today, Sell queue y Price Broker › AF-Sell (J11, J12).
- **Descripción (estado de `main` e010d83):**
  - En el juego, el precio guardado en la cola sustituye la sugerencia de Price Broker, que sí tiene en cuenta las subastas actuales, el suelo de crafteo y el Wait.
  - Ese precio no tiene fecha ni caducidad.
  - El botón primario de Today, "Add the Sell rows to the sell queue", añade todas las filas Sell, Repost lower, Priced low y "Let it expire, then repost" con el precio `price_24h_80`, sin confirmación ni vista previa.
  - La ficha de ítem, en cambio, mete en la cola **sin** precio, así que el resultado depende de por dónde se añada.
- **Evidencia:**
  - [Código] `addon/PriceBrokerForever/UI.lua:1809-1811`, `gui/page_home.py:158-170`, `gui/page_item.py:160-164` y `sellqueue.py` (no tiene caducidad).
  - [Captura] `today_today`: el botón primario dorado es la acción más visible de la pantalla.
  - Caso Earthroot: el especialista D reconstruye un precio de cola de 1s45 cuando la mediana de 24 h era unos 44c (`docs/audit/evidence/44_flipsupport/recon-2449.json`, `pit0728.json`).
- **Impacto:** publicar a un precio viejo o inflado, gastar depósitos, inmovilizar mercancía y repostear sin cancelar.
- **Frecuencia:** diaria. **Riesgo económico:** alto.
- **Origen:** B-03, E-10, E-21, D-14, D-01.
- **Solución (alineada con las decisiones 3, 4, 6, 9, 11, 12 y 14):**
  1. Modos **Live** (predeterminado), **Minimum** y **Manual**; Manual se elige por entrada y nunca es un modo por defecto. "Suggested" es solo referencia (decisión 3).
  2. Los precios de cola antiguos se conservan en la BD y dejan de exportarse; no pasan a Manual activo sin evidencia de elección expresa (decisión 9, A1).
  3. Con Wait, suelo vulnerado o incompatibilidad, la caja de precio queda **vacía** y se muestran recomendación, motivo, precio manual, su edad, diferencia con el mercado y riesgo; "Use my price" es una intervención **registrada**. Si el recomendado queda bajo el mínimo: Wait + diferencia + "Use minimum price" (decisión 4; maqueta [B_queue](maquetas/png/B_queue.webp)).
  4. Precio manual: se conserva, aviso a las 72 h, reconfirmación explícita pasados 14 días; nunca pasa a Live ni se rebaja en silencio (decisiones 5 y 6).
  5. El botón de Today excluye Buy, Alert, Repost lower, Priced low, "Let it expire, then repost" y todo lo que no sea inventario vendible, con resumen previo (nuevas, conservadas, omitidas, en conflicto). Lo relativo a subastas publicadas lleva a **My auctions** con su contexto (decisión 11, A1).
  6. **El addon sí cambia:** una entrada sin precio con el modo "flip" del addon seguía publicando al objetivo de reventa (F10). Lo resuelve A2a, no basta con no exportar `price` (decisión 12).
  7. Cada entrada pertenece al mercado de su fila (decisión 14; ver UX-006).
- **Esfuerzo:** M (lo restante de UX, sobre A1 y A2a). **Riesgo de regresión:** medio; app y addon deben publicarse juntos.
- **Dependencias:** A1 #154, A2a #153; el registro de "Use my price" en el Journal depende de A2b (no autorizado).
- **Criterio de aceptación:** los tests de E0 #150 para A y F10 en verde; una entrada en Wait se ve con la caja vacía y el motivo; el botón de Today nunca escribe en la cola sin resumen y confirmación, ni incluye filas REPOST.

### UX-002 · P0 · COMP/NAV · La lista de compra automática del juego no se ve en la app e ignora los filtros de confianza
- **Estado:** **Cubierto por [B1 #152](https://github.com/jlnunezfv/auction-forever/pull/152); la UX verifica.** Pendiente para UX: integrar la vista B1 "Prepared for addon" en la Shopping list de B (fase 3) y los contadores por intención cuando exista B2.
- **Afecta a:** Buy › Buy list, Buy › Flips y Price Broker › AF-Buy (J08).
- **Descripción (estado de `main` e010d83):**
  - Con `AUTO_BUY_LIST=True` (valor por defecto), Data.lua envía a AF-Buy **todos** los flips con `flip_ok=1` de **todos** los mercados.
  - La consulta no filtra por confianza, así que también entran los de grado C, que la página Flips oculta por defecto.
  - Buy › Buy list declara que esas entradas "no forman parte de esta lista", y el jugador no puede ver en la app lo que el juego le propondrá comprar.
- **Evidencia:**
  - [Código] `broker_export.py:253-272` y `flipping.py:50`; página Flips con confianza C desmarcada por defecto (`gui/page_lists.py:41-46`); `gui/page_portfolio.py:388-389`.
  - El doc 44 §1-2 sitúa el origen de la compra de Earthroot en esta lista.
- **Impacto:** compras que el jugador no ha revisado en la app y diferencias entre lo que ve en la app y lo que ve en el juego.
- **Frecuencia:** diaria. **Riesgo económico:** alto.
- **Origen:** B-01, D-12, A-06.
- **Solución (decisiones 2, 7, 10 y 13):**
  1. Lista automática **desactivada por defecto, también en instalaciones existentes**, con aviso único al actualizar (B1). No hay interruptor "Send passing flips automatically" en la cabecera: la opción vive en Settings, y si se reactiva solo entra lo que cumple a la vez las **7 condiciones** (mercado propio, confianza A, `flip_ok`, soporte reciente PR #148 válido, datos vigentes, límites de cantidad y presupuesto, ninguna exclusión vigente del usuario). Si faltan garantías, la opción queda deshabilitada con explicación.
  2. **Flips es la única bandeja de oportunidades** (decisión 2). La Shopping list no tiene una sección que proponga compras: muestra lo **preparado para el addon** (vista B1) en secciones Added by you · Flips you accepted · For crafting · Automatic flips (Off) y la pestaña Purchases ([B_shopping](maquetas/png/B_shopping.webp)).
  3. Cada fila con origen, mercado, precio máximo y contadores por intención (recomendada, autorizada, comprada, restante; decisión 10, completo con B2).
  4. Un flip automático nunca amplía un límite manual; lo borrado no vuelve hasta que el usuario lo añada otra vez (B1).
- **Esfuerzo:** M. **Riesgo de regresión:** bajo.
- **Criterio de aceptación:** lo que muestra la app como "Prepared for addon" = lo que contiene `shopping()` en el último Data.lua (test de B1); el valor por defecto es Off en una instalación existente.

### UX-003 · P0 · COMP · Las entradas manuales de la Buy list nadie las vuelve a comprobar, y desde una fila bloqueada se puede añadir sin aviso
- **Estado:** **Cubierto en parte por [B1 #152](https://github.com/jlnunezfv/auction-forever/pull/152)** (exclusiones, ningún límite manual ampliado por un flip, "Prepared for addon"). Pendiente para UX: "Add anyway…" diferenciado si B1 no lo cubre entero, columna de edad y "Still a flip?" (UX-Q1, fase 0); revalidación completa con B2 (no autorizado).
- **Afecta a:** Buy › Flips (near misses), Budget picker y Buy list (J08).
- **Descripción (estado de `main` e010d83):**
  - `my_shopping` nadie lo revalida. El Budget picker escribe en la misma tabla.
  - Desde una fila "Skip" el menú "Add to the buy list..." sigue disponible y aparece prerrellenado.
  - El addon muestra luego "BUY … Resale 1s45c (app estimate)" como si la tesis siguiera viva.
- **Evidencia:** [Código] `gui/page_lists.py:342-351`, `gui/page_portfolio.py:58-80`, `broker_export.py:272-277` y `addon/PriceBrokerForever/BuyUI.lua:233-238`.
- **Origen:** D-02.
- **Solución (decisiones 5, 7 y 10):**
  - Columnas **Added** (edad) y **Still a flip?** (✓ / ✕ con el motivo actual) en la Shopping list.
  - Desde una fila bloqueada, "Add to shopping list" queda deshabilitado y existe **"Add anyway…"** como decisión manual diferenciada: confirma con el motivo ("Recent buyers did not pay 1s45. Add anyway?") y la entrada conserva el motivo del bloqueo en la app y en AF-Buy. Lo bloqueado por PR #148 nunca reaparece como recomendación positiva sin nueva evaluación válida (decisión 7; maqueta [B_blocked](maquetas/png/B_blocked.webp)).
  - Límites y cantidades manuales **se conservan, sin caducidad ni aviso por tiempo**; solo muestran su edad. Un flip aceptado se revalida en cada exportación y avisa a las 12 h (decisión 5). (La versión anterior proponía un aviso a 7 días que ninguna decisión recoge: se retira.)
  - "Remove" significa "ya no quiero esta operación": la entrada queda excluida y no vuelve sola hasta que el usuario la añada otra vez (decisión 10, B1).
- **Esfuerzo:** M. **Riesgo:** bajo.
- **Criterio de aceptación:** una entrada cuya fila de flip actual tiene `flip_ok=0` muestra ✕ y el motivo; "Add anyway" exige confirmar y deja la marca de excepción visible en la app y en el addon.

### UX-004 · P0 · VIS/COMP · Las filas bloqueadas ("Skip", near misses) muestran beneficio y probabilidad como si fueran válidos
- **Afecta a:** Buy › Flips con "Show near misses" y la ficha de ítem.
- **Descripción:**
  - Una fila Skip de Earthroot muestra "Net profit 40g 36s 74c" y "Sells in time 90%".
  - En Pro, el "Bad case" (CVaR) aparece **positivo**.
  - El riesgo a la baja no está en la vista Simple.
- **Evidencia:**
  - [Código] `gui/page_lists.py:60-100`; `recon-2449.json` (flip_profit 403674, flip_cvar 277574).
  - [Captura] `buy_flips`: "Sells in time 100%" en las dos filas Buy (datos ficticios), una precisión que transmite certeza.
- **Origen:** D-03, D-04, C-01, C-06.
- **Solución:**
  - En filas Skip, profit y chance aparecen como "—" con el tooltip "Not valid: <reason>".
  - Columna **Worst case** visible en Simple.
  - Las probabilidades se limitan a "≥99 %" y "≤1 %".
  - Que el CVaR salga positivo queda registrado como **ECO-01**.
- **Esfuerzo:** S. **Riesgo:** bajo.

### UX-005 · P0 · ECO+UX · Las posiciones abiertas siguen con un objetivo de reventa sin soporte reciente (lado venta de Earthroot)
- **Afecta a:** Today (Sell), In your bags, My flips, My auctions y el addon "Flip: resell at".
- **Descripción:**
  - PR #148 solo controla la *entrada* (comprar).
  - Si ya compraste, Today, Holdings ("Not yet made") y el addon siguen valorando y sugiriendo el objetivo de 1s45.
  - My auctions decide "Keep" solo con la probabilidad del modelo.
- **Evidencia:** [Código] `myauctions.py:357-362`, `addon/PriceBrokerForever/Data.lua:336-360` y `Core.lua:67`. [Hipótesis] que My auctions diga "Keep" para Earthroot (curva plana, doc 44).
- **Origen:** D-01, D-07.
- **Solución UX, sin tocar el algoritmo:**
  - Cuando el ítem tiene `flip_support` ∈ {low_volume, low_activity, stale}, toda fila de posición o venta muestra el chip **"Target not selling"** con la frase de PR #148 ("0 sold at ≥1s45 in 24 h, median 44c").
  - Las valoraciones "Not yet made" pasan a "Paper value (at target)" con un aviso.
  - **Que el lado de venta aplique realmente un control de soporte es una decisión del modelo (ECO-02), fuera de alcance.**
- **Esfuerzo:** M. **Riesgo:** bajo.

### UX-006 · P0 · COMP · Quitar o vaciar listas no reenvía al juego, y la cola se guarda para el mercado *mostrado*
- **Estado:** **Cubierto por [C1 #155](https://github.com/jlnunezfv/auction-forever/pull/155) (exportación de toda mutación) y [A1 #154](https://github.com/jlnunezfv/auction-forever/pull/154) (mercado de la fila); la UX verifica.** Pendiente para UX: columna **Market** en la Sell queue y en la Shopping list, y textos con el vocabulario de [11](11_TERMINOLOGIA.md).
- **Afecta a:** Sell queue, Buy list, Craft list y el addon (J12, J08).
- **Descripción (estado de `main` e010d83):**
  - Solo *añadir* reenvía Data.lua. Quitar o vaciar no lo hace, así que el juego conserva la lista vieja hasta el siguiente envío.
  - La cola se guarda bajo la casa que se está *mostrando* (`ctx.market`), pero el addon la filtra por la casa en la que estás. Si el jugador está mirando otra casa, la cola no aparece en el juego.
- **Evidencia:**
  - [Código] `gui/page_sellqueue.py:68-76` y `gui/core.py:240-258` (solo `queue_to_sell` envía).
  - `gui/page_portfolio.py:365-371`, `gui/page_crafting.py:661-670` y `addon/PriceBrokerForever/Queue.lua:26-28`.
- **Origen:** E-13, E-14.
- **Solución (decisiones 1 y 14):**
  - Toda escritura en las listas programa una exportación, con orden conservado (C1).
  - Cada operación pertenece al **mercado de su fila**; el mercado mostrado no la sustituye. Si no se puede determinar, se pide elegirlo o se impide el alta explicando el motivo (decisión 14). (La versión anterior proponía guardar siempre para la casa propia: se retira.)
  - Columna **Market** visible en la Sell queue y en la Shopping list ([B_queue](maquetas/png/B_queue.webp), [B_shopping](maquetas/png/B_shopping.webp)).
  - Mensajes con evidencia: "Saved", "Written to Data.lua HH:MM — type /reload" o "Saved, but Data.lua could not be written"; nunca "Sent" ni "Loaded" sin evidencia (C1).
- **Esfuerzo:** S (lo restante de UX). **Riesgo:** bajo.
- **Criterio de aceptación:** tests de C en E0 #150 en verde; después de Remove o Clear, Data.lua se reescribe; una entrada añadida mirando otra casa queda con el mercado de la fila.

---

## P1: dificultan mucho una tarea frecuente o importante

| ID | Tipo | Título | Evidencia principal | Origen | Solución propuesta | Esf. | Riesgo |
|---|---|---|---|---|---|---|---|
| UX-007 | COMP | **Today no ve las subastas que hay que arreglar si no has abierto My auctions.** La tarjeta *To fix*, las filas Repost y el badge de Sell salen de `shared.my_summary`, que solo se calcula al abrir My auctions. | [Código] `page_myauctions.py:204-215, 323-331`. [Captura] `today_today`: "To fix –, open My auctions". | B-02 | Calcular el análisis de mis subastas en segundo plano tras cada importación o descarga, y mostrar "checked HH:MM" en la tarjeta | M | Medio |
| UX-008 | NAV | **El ciclo app ↔ juego no se cierra.** No hay indicador "App → game" (enviado, cargado). Today solo dice "Prices sent". Sync & health lo muestra con jerga de evidencia. | [Código] `synchealth.py:533-548`, `page_home.py`. [Captura] `today_today` "Prices sent to the addon: never yet." | E-11, A-09, B-18 | Tercer tile **App → game** con lo que se puede demostrar: "Written to Data.lua 14:07 — type /reload" o "Saved, but Data.lua could not be written". "Loaded in game" solo con el PR D (no autorizado); hasta entonces, "unknown". Un único verbo "Write to Data.lua now" en toda la app | M | Bajo |
| UX-009 | VIS/COMP | **Señales de frescura contradictorias.** La luz de la página indica *procesando* y no edad. Usa rojo para "recalculando". La edad solo aparece pasados 90 min. Las tablas de decisión no se atenúan con datos viejos. | [Captura] `today_today`: el tile dice "Download API **never** · no download yet" mientras la barra de estado dice "Data: 06:46" (en el entorno de prueba no corre el descargador: el "never" es en parte [Artefacto del entorno]; la contradicción entre señales sí es de diseño). [Código] `freshness.py`, `alerts.py` | B-09, C-17, B-28 | Un único indicador de confianza en la barra superior: "Data 12 min old ●". Banda en las tablas con datos viejos y las acciones de compra con confirmación | M | Bajo |
| UX-010 | NAV | **Páginas repartidas entre destinos.** Portfolio y Opportunities muestran cabecera, Period, tarjetas y filtros ajenos. Cambiar Period en Results › Profit también cambia Sell › In your bags. "Record a purchase…" no funciona en Buy list. | [Captura] `sell_bags`: Period y tarjetas "Profit made / Cash flow / Paper trades" dentro de Sell. [Código] `page_portfolio.py:94-99, 392-397`, `main_window.py:_show_inner_tabs` | A-01, B-12 | Una subpágina = una página, con su propia cabecera. Separación mecánica de las clases | M | Medio |
| UX-011 | NAV/VIS | **No hay una cifra canónica de "lo que gané".** Hay 7–8 cifras distintas. "Made in 7 days" es flujo de caja. "Expected gold" de Today mezcla el valor del stack con el beneficio neto y ordena por esa cifra. | [Captura] `today_today` "Made in 7 days 118g 54s"; `sell_bags`: "Profit made 9g 80s" frente a "Cash flow 131g 95s". [Código] `page_home.py:22-59` | A-03, B-08, B-06, C-02, D-08, D-09 | Glosario cerrado (doc 11): **Realised profit** (FIFO), **Cash flow**, **Paper value**. Today ordena por "Gain vs doing nothing" en la misma unidad | M | Medio |
| UX-012 | COMP | **Los recuentos de flips no coinciden** entre el badge, la notificación, la tarjeta de Today (cuenta solo hasta 10), la página Flips y la lista automática. Pulsar cualquier notificación abre Watchlist. | [Código] `gui/app.py:626-656`, `market.py:371-383`, `page_home.py:217,236` | A-02, B-07, D-16, E-09 | Una sola función de conteo con los mismos filtros. La notificación abre su destino | S | Bajo |
| UX-013 | NAV | **Herramientas de laboratorio y de Product Owner a la vista del jugador.** Validation Center ("Record acceptance"), Model Lab, Compute readiness ×2, mitad de Help como registro de PRs, tarjetas "[?] Arrives in G3". | [Captura] `data_validation`, `results_accuracy` | A-04, B-20, E-18 | Interruptor "Show developer tools" (desactivado por defecto en instalaciones nuevas; activado en la del PO) → destino **Lab** | M | Bajo |
| UX-014 | NAV | **Contexto de casa escondido.** La casa mostrada se cambia en Settings › Advanced › Window. Aparece en 3 sitios de Settings y el tooltip señala una ruta incorrecta. | [Captura] pie "Showing: PvE Horde auction house" en gris. [Código] `main_window.py:304-312` | A-05, B-11 | Chip de contexto en la barra superior (texto si solo hay una casa; marca de color si no es la tuya) | S | Bajo |
| UX-015 | COMP | **(P1 alto) El refresco automático destruye el estado del usuario.** Se pierden la selección y el scroll en cada descarga (solo 6 tablas pasan `keep`). Las ediciones de Settings sin guardar se sobrescriben en silencio. | [Código] `widgets.py:243-248`, `page_settings.py:955-1003`, `app.py:426-427` | B-10, E-05, E-06 | `keep` por clave de fila en todas las tablas, sin refrescar mientras haya cambios sin guardar ("Unsaved changes" + banner) | M | Medio |
| UX-016 | VIS/DT | **La ventana no cabe en 1366×768 ni en 125 %.** El tamaño mínimo efectivo es de unos **1413×891** px lógicos, y unos 1484×925 en Settings, Data & health y la ficha. La subnavegación se recorta incluso a 1920 ("Watch◂▸", "Datab◂▸"). | [Captura] capturas pedidas a 1366×768 y 1093×614 salieron de 1413–1484 × 891–925; `buy_crafting`, `data_validation` (1920). Valores con fuentes Linux, sin comprobar en Windows: medir en Windows (1366/125 %, 1920/150 %) antes de dimensionar | E-01, C-12, C-04 | Mínimo 1280×720: tarjetas → franja de KPIs, sidebar plegable a 48 px, cabeceras con menú "⋯", subnav sin expansión fija | M | Medio |
| UX-017 | COMP/NAV | **351 ajustes a un solo nivel.** Save no muestra qué cambia. `only_my_house` borra datos de otras casas y está activo por defecto: **esa parte sube a P0** (borrado sin aviso si la casa se detecta mal; ECO-06), con un PR S de confirmación antes de la fase 1 (UX-Q2 en [17](17_HOJA_DE_RUTA.md)). Unos ajustes se guardan al momento y otros con Save. | [Código] `tuning.PARAMS` (301) + 41 + 9; `config.py:82`. [Captura] `settings_advanced`: 7 botones de cabecera y 13 pestañas | E-15, E-16, E-17, A-12 | Niveles (doc 07), diff antes de guardar, confirmación con consecuencia para los ajustes que borran | M–L | Medio |
| UX-018 | COMP | **Protección desigual de las acciones destructivas.** "Clear the queue", Delete de una compra y Remove no piden confirmación, y Ctrl+Q sale aunque haya tareas en marcha. Donde sí se confirma, siempre es Yes/No genérico. | [Código] `page_sellqueue.py:73-75`, `main_window.py` (Ctrl+Q) | B-13, C-16, E-20, E-08, A-16 | Patrón único (doc 10 §7): diálogo que nombra la acción, o Undo toast para lo reversible | S–M | Bajo |
| UX-019 | CF | **Carencias funcionales del ciclo de trading:** no hay flujo cancelar/repostear, ni vista de mercancía estancada, ni de posición con coste base, ni de capital comprometido. | [Código] My auctions aconseja "Repost lower" pero no ayuda a cancelar. No existe ninguna vista "Stuck" | B-15, B-16, D-06, A-14 | Vista **Positions** (comprado → publicado → vendido, coste, edad, objetivo vigente) + "Cancel list" que se exporta al addon (requiere cambio en el addon, fase posterior). **Requisito previo: ECO-04** (el coste base sale del FIFO) y autorización de UX-045 | L | Medio |
| UX-020 | VIS | **"Pro columns" no cumple lo que promete.** Solo afecta a 3 tablas, oculta las 8 tarjetas de la ficha, y la vista Simple oculta Confidence y Worst case aunque los filtros actúan sobre ellas. | [Captura] `buy_flips` y `pro_buy_flips`. [Código] `widgets.py:57-84`, `page_lists.py:84-98` | C-01, C-03, B-23 | Renombrar a "Analyst columns", interruptor por tabla en el menú de cabecera; Confidence y Worst case siempre visibles | S | Bajo |
| UX-021 | VIS/COMP | **La ficha de ítem se contradice.** En Earthroot, la cabecera verde dice "Sell at 37c each · 63 % chance within 8 h", pero la tabla Sell dice "wait: needs 37c, under the min price" en 2/8/24 h. "Try a price" arranca en 1s47 con 0 %. La cantidad empieza en 1 y se hereda del ítem anterior. Hay 4 "precios de venta" distintos según la pantalla. | [Captura] `item_earthroot_0_sell`. [Código] `page_item.py:274, 342-367` | B-04, B-05, D-18 | Una sola línea de decisión que manda sobre las tablas; "Try a price" arranca en el recomendado; cantidad = lo que tienes | M | Medio |
| UX-022 | COMP | **El diálogo de compra prellena "Pay at most" como precio pagado**, así que el coste FIFO queda mal si no se corrige. | [Código] `page_portfolio.py` TradeDialog | B-14 | Campo vacío o con el último precio real de buyLog; etiqueta "Price you paid" | S | Bajo |
| UX-023 | VIS | **Valoraciones teóricas sin calificativo:** "Worth", "Not yet made" (en verde) e "Holdings worth" se leen como oro seguro. | [Captura] `sell_bags`: "Not yet made 14g 49s" en verde | D-07 | "Paper value", en color neutro, con el tooltip "if it all sells at today's 24 h price" | S | Bajo |

## P2: fricción, confusión o trabajo innecesario

| ID | Tipo | Título | Evidencia | Origen | Solución | Esf. |
|---|---|---|---|---|---|---|
| UX-024 | VIS | Tablas demasiado anchas: Crafting tiene 25 columnas (unos 2985 px estimados) y Shuffle y My flips desbordan a 1920. El ancho se calcula a partir del título, así que se truncan fechas y cabeceras ("ance of pro", "Bought at resale"). | [Captura] `buy_crafting`, `buy_flips` | C-04, C-11 | Política de tablas (doc 05): ≤10 columnas esenciales, ancho por tipo de dato, primera columna fija | M |
| UX-025 | NAV/VIS | "Recent support" muestra códigos internos (`low_volume`). Los near misses están ocultos por defecto. El mensaje de lista vacía invita a "lower the thresholds". | [Código] `page_lists.py:123-124`; [Captura] `buy_flips` "supported" | C-15, D-05, D-10 | Franja "3 flips held back: resale price not selling recently [Show]"; textos legibles; quitar la sugerencia de bajar umbrales | S |
| UX-026 | VIS | Los errores se muestran como texto de excepción de Python, sin instrucción. | [Captura] barra de estado: "Analysing my auctions failed: unsupported operand type(s) for /: 'NoneType' and 'int'" (con datos ficticios incompletos; la causa exacta no se diagnosticó). [Posible artefacto del entorno]: si se reproduce con datos reales es un bug que corregir; si no, el hallazgo se reduce al formato del error | — | Mensaje para el jugador + "Open log", y la excepción solo en el Log | S |
| UX-027 | NAV | Historial incompleto: "item" no guarda el id, así que no se puede volver de ítem a ítem. Solo hay Back en la ficha, sin botón de ratón atrás, y la ficha se abre en la última pestaña usada. | [Código] `main_window.py:444-448`, `page_item.py:360-365` | A-08 | Historial con id y pestaña, botón ◀ en la barra superior, XButton1, pestaña según el origen | S |
| UX-028 | NAV | Help insuficiente: 46 secciones lineales, de las que la mitad son registro de PRs. No hay glosario en Help, y F1 abre la lista de atajos. | [Código] `methodology.py` | A-11, B-21, A-17 | Help: Getting started · Game↔app loop · Glossary · Formulas · Shortcuts · Release notes; "?" por página | M |
| UX-029 | VIS | Accesibilidad de teclado: barra lateral y subnav con `NoFocus`, sin Ctrl+Tab ni Esc. Fuente fija en pt (no sigue el tamaño de texto de Windows). Señales solo de color. Información solo en tooltip. | [Código] `main_window.py:203,260`, `theme.py` | E-02, E-03, E-04, B-25 | Foco navegable, Ctrl+Tab y Ctrl+[ ], zoom Ctrl+= y Ctrl+−, icono + texto en cada estado | M |
| UX-030 | VIS | El tema claro no cumple WCAG: el texto blanco sobre el dorado da 2,76:1 (selección y botón primario) y el dorado como texto da 2,53:1. | [Captura] `1920-claro/*`; contraste calculado (C §4.1) | C-08 | Tokens de doc 10 | S |
| UX-031 | VIS | Semántica de color cruzada (el naranja tiene unos 6 significados) y seis vocabularios de iconos, incoherentes con los addons. | [Código] `theme.py`, `widgets.py:40-54` | C-09, C-13, C-18 | Paleta semántica única y marcas del sistema de diseño de los addons (doc 31) | M |
| UX-032 | NAV | Data & health tiene 6 subpáginas que se solapan para 3 preguntas. "Events on the item charts" está en Maintenance. El badge "N new" es rutinario. El signo "&" se pinta como mnemónico ("Sync _health"). | [Captura] `data_validation`: pestaña "Sync _health" | A-10, E-19 | Data › Status (3 flujos) + detalle; el "&" se escribe como "&&" | S–M |
| UX-033 | COMP | Las alertas son un historial de sesión, no un estado. En Watchlist, "Max/Min price" es ambiguo. | [Código] `core.py:322` | B-17, D-15 | Alertas vigentes revalidadas en cada descarga; etiquetas "Alert when below" | S |
| UX-034 | COMP | El asistente de primera configuración exige un token de GitHub para instalar los addons, y cerrarlo marca `setup_done`. | [Código] `setup_wizard.py`, `addon_install.py`. [Captura] `dialog_setup_wizard` | B-22, E-22 | Descarga pública de los addons, o paso opcional; "Close" ≠ "Done" | M |
| UX-035 | COMP | Bandeja: cerrar la ventana la esconde sin avisar, el título de la ventana no muestra estado y el icono no tiene estado. | [Código] `main_window.py:closeEvent`, `gui/app.py` | E-07 | Aviso la primera vez + ajuste; título "AF · 2 to fix · data 12 min" | S |
| UX-036 | ECO/VIS | El Budget picker no muestra diversificación ni riesgo agregado (ITEM_SHARE = 1.0). | [Código] `flipbudget.py` | D-13 | Mostrar "% of budget in one item" y "worst case of the basket"; el límite es decisión del PO | S |
| UX-037 | VIS | Crafting (25 columnas) no tiene vista Simple, y Shuffle no muestra Confidence. | [Captura] `buy_crafting` | D-17, C-04 | Vista Simple de 8 columnas | S |
| UX-038 | COMP | Flips no tiene filtros de trabajo (buscar, beneficio mínimo, coste máximo) y el orden por defecto es invisible e irrecuperable. | [Código] `page_lists.py` | B-29, C-14 | Barra de filtros común (doc 05) + "Sort: best first ▾" | S–M |
| UX-039 | VIS | Formato que exagera la certeza (100 % y 0 %) y unidades incoherentes ("Exit (h)" junto a "2.3 days"; "Sales / hour 0.0"). | [Captura] `buy_flips` "100%"; `item_earthroot_0_sell` filas "0%" | C-06, C-07, C-22 | Reglas de formato (doc 05 §4) | S |
| UX-040 | CF | Falta mostrar "qué tendría que cambiar para que cambie la recomendación" y la evidencia positiva en las filas Buy. | [Código] `page_lists.py` (solo "Why not") | D-11 | Panel L2 (doc 06) | M |

## P3: consistencia, presentación y comodidad

| ID | Título | Origen | Solución | Esf. |
|---|---|---|---|---|
| UX-041 | Terminología inconsistente y nombres que no existen ("Opportunities", "Portfolio", "Checks of the method" en textos; Database ≠ Maintenance; Follow ≠ Watch) | A-07, C-05, B-19, E-12, B-24 | Vocabulario común (doc 11) | S |
| UX-042 | Market y Auction browser se distinguen mal; Explore se queda corto | A-15 | Market › Items/Overview/Watchlist; Auction browser → Data › Download history | S |
| UX-043 | Pulido visual: colores y tamaños fuera del tema, feedback escrito en el contador, falta la banda "usual" en los gráficos, tarjeta *In game* con solo HH:MM, micro-tirones por lecturas en el hilo de UI | C-10, C-19, C-20, C-21, E-23, E-24, B-26 | Sistema de diseño (doc 10) | M |
| UX-044 | La búsqueda global solo encuentra ítems: no encuentra páginas, ajustes ni acciones | A-17 | Paleta de comandos Ctrl+K (fase posterior) | M |
| UX-047 | La navegación usa caracteres de texto ambiguos como iconos (☰, ⋯, flechas, símbolos) | PO 24-12 | Revisión de la iconografía: una familia visual coherente de iconos fácilmente identificables, sin depender de caracteres de texto; con nombre accesible | M |

---

## Iniciativa de producto añadida por el PO (2026-12-20)

### UX-045 · Investment monitoring & exit strategy (solo backlog; implementación NO autorizada)

**Objetivo:** que la app revise una inversión después de comprarla y diga si la hipótesis inicial
sigue siendo válida. Caso práctico: Earthroot (4.302 a 37c, objetivo original 1s 46c, sin ventas
a ese precio, 86s 04c de depósitos perdidos y unos 15g 92s inmovilizados a 20-12).

A estudiar:
- precio de compra, objetivo original y precio de salida recomendado ahora (distintos y
  etiquetados);
- coste acumulado de depósitos y precio de equilibrio actualizado;
- unidades pendientes, liquidez real y evolución del mercado;
- capital inmovilizado, coste de oportunidad y riesgo de seguir republicando;
- recomendación: mantener, vender, reducir exposición o liquidar;
- diferencia entre pérdida realizada y pérdida potencial.

Encaja con Sell › Positions de la alternativa B ([maqueta](maquetas/png/B_positions.webp)) y con
UX-005/UX-019. No modifica algoritmos económicos sin una decisión aparte. Depende de ECO-04 (FIFO).

### UX-046 · Gestión del almacenamiento (solo backlog; implementación NO autorizada)

Pedido por el PO el 20-12-2026 tras la fase 1 (las descargas en bruto ya no se borran: se archivan).
Ningún cambio de código, ajustes ni datos hasta una decisión aparte.

**Pantalla propuesta:** Data › Storage (en la IA objetivo de UX-PO-01), con un resumen en Today
solo cuando haya una alerta.

| Bloque | Qué muestra | Fuente |
|---|---|---|
| Base de datos | Tamaño de `history.db`, `addon.db`, `stats.db` (+ `-wal`), por tabla las 10 mayores | `dbstat`/tamaño de fichero, solo lectura |
| Descargas recientes | Ficheros y GB en `snapshots` (los últimos `keep_snapshots_days` días) | listado de la carpeta |
| Archivo histórico | Ficheros, GB, primera/última fecha, unidad y carpeta; estado del último archivado | `manifest.jsonl`, `archive-status.json` |
| Copias de seguridad | Nº, GB, la más antigua conservada, cuál es anterior a la última migración | `backups/status.json` |
| Crecimiento | GB/mes de cada bloque (media de los últimos 30 días) y estimación a 12 meses | serie diaria guardada por la app |
| Espacio libre | Libre en la unidad de datos, de copias y de archivo | `shutil.disk_usage` |
| Alertas | Aviso preventivo cuando, al ritmo actual, una unidad se llene en < 90 días o quede < 10 % libre; aviso fuerte a < 30 días o < 5 GB | cálculo anterior |
| Traslado | "Move archive to another drive…": copia + SHA-256 + manifiesto nuevo, el original solo se quita tras verificar; reanudable | `archive.py` (mismo patrón que el archivado) |
| Integridad | "Verify archive" programable (p. ej. semanal) y `integrity_check` de la última copia; informe con fecha | `archive.verify`, `backup` |
| Recuperación | Guía y botón "Restore from archive" por rango de fechas; prueba de restauración en una carpeta temporal | `archive.restore` |

**Datos reales de referencia (20-12-2026, solo lectura):** D: 296 GB libres de 932 GB;
`history.db` 4,6 GB, `addon.db` 2,5 GB, `stats.db` 0,75 GB; `snapshots` 1,4 GB (20 días de la casa
114, ~65 MB/día ≈ 24 GB/año de archivo); `backups` 34 GB; `work` 9,9 GB (pruebas antiguas).

**A decidir:** umbrales de alerta; si las copias de seguridad entran en el cálculo de alertas;
limpieza guiada de carpetas de trabajo; qué hacer con los restos `.tmp` antiguos (hoy solo se
informan); si `latest/` debe dejar de conservar casas que ya no se descargan (hoy guarda para
siempre las de antes del 02-12; la app no lo lee).

**Aceptación:** los totales coinciden con el explorador de Windows (± 1 %); una alerta aparece
con una unidad simulada casi llena; un traslado interrumpido se reanuda sin perder ni duplicar
ficheros; "Verify" detecta un fichero alterado.

## Clasificación transversal

- **Quick wins** (S, alto valor): UX-004, confirmación de `only_my_house` (UX-017 parte), UX-012, UX-014, UX-018, UX-020, UX-022, UX-023, UX-025, UX-026, UX-030, UX-032 (el "&"), UX-039, (UX-001, UX-002 y UX-006 los cubren ya #150–#155).
- **Problemas estructurales:** UX-010, UX-011, UX-013, UX-017, UX-019, UX-024.
- **Diseño visual:** UX-016, UX-020, UX-023, UX-024, UX-030, UX-031, UX-039, UX-043.
- **Arquitectura de información:** UX-002 (parte), UX-008, UX-010, UX-011, UX-013, UX-014, UX-027, UX-028, UX-032, UX-042.
- **Comportamiento:** UX-001, UX-003, UX-006, UX-007, UX-012, UX-015, UX-018, UX-021, UX-022, UX-033, UX-035.
- **Rendimiento percibido:** UX-007 (análisis bajo demanda), UX-043 (lecturas en el hilo de UI). No se midió ningún bloqueo real (pendiente).
- **Carencias funcionales:** UX-019, UX-040, UX-044.
- **Posibles errores económicos** (registro aparte, **no** se arreglan aquí):

| ID | Descripción | Evidencia | Origen |
|---|---|---|---|
| ECO-01 | El "Bad case" (CVaR) de un flip bloqueado puede ser positivo | `recon-2449.json` | D-04 |
| ECO-02 | El lado de venta y las posiciones no tienen control de soporte reciente | doc 44, `myauctions.py:357-362` | D-01 |
| ECO-03 | La lista automática exporta todos los grados de confianza | `broker_export.py:262` | B-01 |
| ECO-04 | FIFO con sufijos desalineados: las compras se agrupan por `(item, suffix)` y las ventas por `(item, "")`. **Requisito previo de UX-011, UX-019 y UX-045** (Realised profit, Capital at work y Positions salen de este FIFO; una cifra canónica equivocada es peor que varias dudosas) | `portfolio.py:108-117` | B (econ.) |
| ECO-05 | El Budget picker no diversifica (ITEM_SHARE 1.0) | `flipbudget.py` | D-13 |
| ECO-06 | `only_my_house` borra datos de otras casas si la casa se detecta mal. **La confirmación UX es P0** (UX-017, UX-Q2); el criterio de detección sigue siendo ECO | `config.py:82`, `homehouse.py` | E §6 |
| ECO-07..12 | Ver D §7 (sigma del fair value, Hampel en los últimos días, regime test, demanda previa a la caída en el modelo de supervivencia, etc.) | doc 44, D §7 | D |

- **Deuda técnica que afecta a la UX:** el patrón de "página repartida" (`_show_inner_tabs`), `set_rows` con reset de modelo, Settings que se refresca con `data_changed`, el estilo fijado en pt dentro de `theme.py` y la ausencia de una capa de "view model" por subpágina.
