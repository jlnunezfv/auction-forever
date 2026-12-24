# 30. Diseño detallado de la fase 2 de la nueva UX (MVP)

**Estado:** diseño del 23-12-2026. **Solo documentación.** El PO **no** autoriza implementar la fase 2 todavía. Este documento no cambia código, ni datos, ni configuración.

**Qué es la fase 2.** La primera versión de la interfaz nueva que sirve para el día normal del PO (el MVP de [25](25_PLAN_IMPLEMENTACION.md) §8): Today nuevo, Sell queue v2, separar las páginas compartidas, Flips como bandeja única y Shopping list.

**Fuentes:**
- Plan: [25_PLAN_IMPLEMENTACION.md](25_PLAN_IMPLEMENTACION.md) §3, §4 (fase 2), §6, §8, §9 y §12.
- Mapa de funciones: [26_MAPA_FUNCIONES.md](26_MAPA_FUNCIONES.md).
- Revisiones del plan: [27_REVISION_PLAN.md](27_REVISION_PLAN.md).
- Informe de la fase 0: [28_INFORME_FASE0.md](28_INFORME_FASE0.md). Guion de la fase 1: [29_GUION_ACEPTACION_FASE1.md](29_GUION_ACEPTACION_FASE1.md).
- Prototipo aprobado v2.3.1: [maquetas/v2_3_1](maquetas/v2_3_1/ABRIR_PROTOTIPO.html) (`assets/screens-a.js`: Today, Flips, Shopping list; `assets/ui-core.js`: columnas secundarias).
- Código de la fase 1, rama `claude/ux-phase1-integration` @ **75d34b3**, leído sin cambiarlo: `gui/shell.py`, `gui/nav.py`, `gui/ui/*`, `gui/d04.py`, `gui/fit.py`, `gui/page_status.py`, y las páginas que se sustituyen (`page_home.py`, `page_lists.py`, `page_portfolio.py`, `page_sellqueue.py`, `widgets.py`).
- Auditoría de contexto obsoleto: `docs/audit/eco-addpicks/AUDIT_STALE_CONTEXT.md` en la rama `claude/eco-addpicks-context` (hallazgos F1–F11).

**Identificadores.** Los nombres de código (clases, archivos, claves, rutas) van en inglés, igual que en el código. Los textos que ve el jugador también van en inglés, como en la app.

---

## Resumen

- **6 PR** en la fase 2: los 5 del plan (N-20 a N-24) y uno pequeño nuevo, **N-25**, que hace el componente de columnas por prioridad que necesitan Today y Flips.
- **Ningún PR cambia la economía.** Las páginas nuevas leen los mismos datos y llaman a las mismas funciones que la clásica. El Data.lua es idéntico byte a byte con las dos interfaces.
- **La clásica sigue siendo la interfaz por defecto** hasta que el PO acepte el MVP (D-02).
- **Criterio obligatorio (decisión del PO del 23-12):** en Today y en Flips, las columnas necesarias para decidir y para hacer la acción principal se ven **sin desplazamiento horizontal** en los 9 tamaños aprobados, **sin reducir la letra**. §2 explica cómo y propone la tabla de prioridades.
- **Esfuerzo revisado:** ≈ **4,5–8 días-PR** de trabajo de agentes (el plan decía 12–18 días) y ≈ **7,5–10 horas de revisión del PO**, más la semana de uso diario del paso B del MVP. Detalle en §13.

---

## 1. Punto de partida y reglas que siguen vigentes

### 1.1 Lo que ya existe (fase 1, rama de integración, PR #178 en borrador)

| Pieza | Archivo | Qué da a la fase 2 |
|---|---|---|
| Ventana nueva | `gui/shell.py` (`ShellWindow`, sobre `MainWindow`) | Barra superior, barra lateral (carril de iconos por debajo de 1440 px lógicos, capa ☰ por debajo de 960), subnav, señales, `go(route)`, `show_toast`, `escape()` |
| Tabla de rutas | `gui/nav.py` (`NEW`, `Host`, `Sub`, `ROUTE_ALIASES`, `SHELL_PAGES`) | Cada subpágina nueva aloja hoy una página clásica (`Host("home")`, `Host("opportunities", (...))`…). La fase 2 cambia esos `Host` por las páginas nuevas |
| Tamaños | `gui/fit.py` (`PageScroll`, `HeadFold`, `fit_tabs`, `fit_dialog`, `NO_HSCROLL`, `MIN_WINDOW` 800×380) | Las páginas de `NO_HSCROLL` (`home`, `opportunities`, `sellqueue`) nunca se desplazan en horizontal **como página**. Sus **tablas** todavía sí: es lo que resuelve esta fase |
| D-04 | `gui/d04.py` | Tarjetas ocultas, «Cash flow, 7 d», banda «Costs and profit may be wrong…». Se aplica en **las dos** ventanas |
| Sincronización | `gui/ui/sync.py` (`SyncModel`, 6 etapas, `SyncChip`), `gui/page_status.py` (`SyncTracker`, `TopSyncChip`, Data › Status) | El mismo texto de etapa para Today, Sell queue y la barra superior |
| Componentes | `gui/ui/`: `StatusChip`, `KpiStrip`, `Notice`/`LockedNotice`, `ActionList`/`RiskList` (orden de §3.5 en `RISK_ORDER`), `DetailPanel`, `MoneyField`, `DraftGuard`, `ConfirmDialog`, `Toast`, `EmptyState` | Se usan tal cual. Falta un componente: el ajuste de columnas por prioridad (N-25) |
| Capturas | `downloader/tools/ui_matrix.py` (job `ui-captures`) | Mide por separado el desbordamiento de la **ventana**, de la **página** y de la **tabla interior** |

**Medida de partida en Windows real** (primera ejecución con la ventana nueva, 75d34b3; 630 capturas = 35 rutas × 9 tamaños × 2 temas):

| Medida | Resultado |
|---|---|
| Ventana más grande que el espacio disponible | **0** de 630 |
| Página que se desplaza en horizontal | **54** de 630 (páginas alojadas con filas de filtros o botones anchas; no Today, Flips ni Sell queue) |
| Tabla interior que se desplaza en horizontal | **216** de 630 (entre ellas Today y Flips) |

La revisión de N-13 midió, en una ejecución sin Windows, Flips con 675 px de sobra a 853×432 y 314 px a 911×464, y Today con 127 px a 853×432. La propia herramienta avisa de que esas cifras **varían entre ejecuciones**, porque los anchos de columna que deja un tamaño se quedan para el siguiente. Las pruebas de esta fase lo corrigen (§2.6).

### 1.2 Decisiones y reglas que esta fase respeta

| Regla | Origen | Qué significa en la fase 2 |
|---|---|---|
| La clásica es la interfaz por defecto hasta que el PO acepte el MVP | D-02 | Ningún PR de la fase 2 cambia `ui_shell` por defecto. El cambio a «nueva por defecto» es un paso aparte, tras la aceptación |
| Fila de selección en Settings › Window de la clásica + entrada en la bandeja | PO, 23-12 (aprobado) | Se mantienen como están en la fase 1. La fase 2 no las toca |
| `generatedAt` del ack-load **no es un recibo** | D-06, confirmado 23-12 | Solo hace pasar de «/reload pending» a «loaded: unknown». Nunca pone «Loaded ✓». Today, Sell queue y Status solo dicen «Loaded ✓» con el recibo de la revisión exportada (PR D, sin autorizar) |
| D-04 en **las dos** ventanas hasta que ECO-01 esté fusionado y verificado | D-04, ampliada 23-12 | Today nuevo no muestra «Net realised profit» ni «Capital at cost»; las páginas nuevas con columnas de coste llevan la banda de `d04.py` |
| PR #180 («Add selected / Add all» solo con el mercado y la región mostrados) es **económico y va aparte** | PO, 23-12 | La fase 2 no lo incluye. N-23 se construye **encima** de su guarda (§7.3) |
| Hallazgos F1–F11 se corrigen en PR económicos aparte | Auditoría de contexto obsoleto | Las páginas nuevas no los empeoran ni los copian donde se pueda evitar sin tocar economía. §10 dice qué pantalla toca cada uno |
| Bloqueo de flips automáticos (#159) | Principio 2 | `LockedNotice` único en Flips, Shopping list y Today › Buy. Ningún control nuevo lo cambia |
| Símbolos protegidos | Principio 1 | ⚠ N-23 (Budget picker escribe `flip_budget`). N-21, N-23 y N-24 llaman a la exportación y a `queue_*`, pero sin cambiarlas |
| Sin migraciones ni esquema nuevo | §5 | Las preferencias nuevas son claves extra que la clásica ignora |

---

## 2. Columnas sin desplazamiento horizontal (criterio obligatorio del 23-12)

### 2.1 El problema, medido

Las tablas de Today y Flips tienen hoy más ancho del que cabe:

| Tabla (clave en `prefs`) | Columnas visibles por defecto (ancho de código) | Suma aproximada |
|---|---|---|
| Today `today_actions` (`page_home.py:163`) | Decision 130 · Item 220 · Units ≈70 · Why 240 · Price 120 · Expected gold 130 | ≈ 910 px |
| Flips `flips` (`page_lists.py:60`), vista Simple | Decision 130 · Item 210 · Buy units ≈80 · Pay at most 120 · Cost 120 · Resell at 120 · Sells in time ≈95 · Net profit ≈120 · Recent support ≈110 · Why not 260 | ≈ 1.365 px |
| Flips, vista Analyst (`pro=True`) | Lo anterior + Bought at resale 115 · Recent sales at · Return · Bad case 120 · Exit (h) · Signal (z) · Sales / hour · Confidence | ≈ 2.100 px |
| Between auction houses `spreads` (`page_lists.py:110`) | Item 210 · Buy here at 120 · Units · Sell in · 24 h price there 120 · Net there · Return · Profit 120 · Sales / hour there · Confidence there | ≈ 1.130 px |
| Vendor `vendor_flips` (`page_lists.py:102`) | Item 210 · Lowest now 120 · Vendor pays 120 · Units · Profit 120 | ≈ 640 px |

**Ancho útil de la tabla en cada tamaño aprobado** (estimado a partir de las reglas de `shell.py`/`fit.py`: ventana = disponible − 16; barra lateral 0 en capa, 60 en carril, 210 desplegada; márgenes de página 2 × 12; ≈ 20 px de marco y barra vertical). La cifra real la mide el job de capturas:

| Pantalla @ escala | Espacio disponible | Barra lateral | Ancho útil de tabla ≈ |
|---|---|---|---|
| 1280×720 @ 150 % | 853×432 | capa ☰ | **790** |
| 1366×768 @ 150 % | 911×464 | capa ☰ | 850 |
| 1280×720 @ 125 % | 1024×528 | carril | 905 |
| 1366×768 @ 125 % | 1093×566 | carril | 975 |
| 1280×720 @ 100 % | 1280×672 | carril | 1.160 |
| 1920×1080 @ 150 % | 1280×672 | carril | 1.160 |
| 1366×768 @ 100 % | 1366×720 | carril | 1.245 |
| 1920×1080 @ 125 % | 1536×816 | desplegada | 1.265 |
| 1920×1080 @ 100 % | 1920×1032 | desplegada | 1.650 |

Conclusión: con la letra a 10 pt, **ninguna** de las dos tablas cabe entera por debajo de 1.280 de espacio disponible. Hace falta elegir qué columnas se ven y llevar el resto a otro sitio.

### 2.2 Técnicas estudiadas

| Técnica | ¿Se usa? | Por qué |
|---|---|---|
| Reducir la letra | **No** | Prohibido por el PO. Mínimo de 10 px lógicos (§3.2 del plan) |
| Prioridad de columnas + ocultación progresiva | **Sí, la base** | Cada columna tiene una prioridad (P1 a P5). Si no caben, se ocultan de la menos importante a la más importante. **P1 nunca se oculta** |
| Panel de detalle | **Sí** | `DetailPanel` de la fase 1. Enseña **todas** las cifras de la fila, también las ocultas. Al lado de la tabla cuando caben las dos; si no, sustituye a la tabla (Esc vuelve a la fila, con foco y desplazamiento) |
| Vista compacta | **Sí, limitada** | Cabeceras cortas con su tooltip largo; columna Decision con icono + verbo corto (nunca solo color); Item con elipsis y nombre completo en el tooltip. La densidad «Compact» (filas de 22 px) solo cambia la altura |
| Columnas de anchura fija «por si acaso» | No | Se calcula el ancho con `QFontMetrics` de la cabecera y del contenido de ejemplo, en la escala real |
| Abreviar cifras de oro (12.3k, sin cobre) | **No** | «Pay at most» es el precio que usa AF-Buy: se muestra exacto. Redondear para caber cambia lo que el jugador lee |
| Dos líneas por fila (motivo debajo del nombre) | No en el MVP | Necesita un *delegate* propio y complica el teclado y Ctrl+C. Se deja para N-37 si hace falta |
| Desplazamiento horizontal | Solo con «All columns» | Es la excepción de §3.2: el jugador pide a propósito todas las columnas. El botón vuelve a «Essential columns», igual que en el prototipo (`UI.colsBtn`) |

### 2.3 Cómo funciona (componente `ColumnFit`, PR N-25)

1. Cada columna de una tabla nueva declara `priority` (1–5) y `min_width`. P1 = imprescindible para decidir o para hacer la acción principal.
2. Al cambiar el ancho del *viewport* de la tabla (no el de la ventana: si se abre el panel de detalle al lado, la tabla se estrecha y la regla vuelve a correr), se muestran columnas por orden de prioridad mientras quepan. El espacio que sobra va a la columna Item (la que se estira).
3. Las columnas ocultas **por ancho** no se guardan en `prefs["hidden_columns"]`. Solo se guarda lo que el jugador oculta a mano. Así, al volver a una ventana grande, vuelven solas.
4. Las tablas nuevas usan **claves de tabla nuevas** (`today_sell`, `flips_inbox`, `flips_vendor`, `flips_between`, `sellqueue_v2`…). Los anchos y el orden guardados de la clásica (`column_widths`, `column_order`) no se tocan. Es lo que la revisión de N-13 pedía: no cambiar anchos guardados de la clásica.
5. Si el jugador ensancha una columna a mano, se ocultan antes las de menor prioridad. Si aun así P1 no cabe por culpa de ese ancho manual, la tabla puede desplazarse y aparece «Reset widths» en el menú de cabecera. Los criterios de aceptación se miden con los anchos por defecto.
6. Un indicador junto al botón «All columns» dice cuántas columnas hay ocultas: «3 columns hidden · All columns». Las cifras ocultas siempre están en el panel de detalle.
7. Vista Analyst: añade columnas P5. Nunca empujan a P1–P4; si no caben, se quedan en el panel de detalle.

### 2.4 Tabla de prioridades de **Flips**

Lente **Offered** (lo que el motor ofrece comprar), pestaña Resale. Anchos por defecto aproximados a 10 pt y escala 1; la implementación los mide.

| Columna (clave actual) | Para qué sirve | Prioridad | Ancho ≈ | Se ve con ancho de tabla ≥ |
|---|---|---|---|---|
| Decision (`decision`) | Verbo del motor: Buy (y «marginal») | **P1** | 96 | siempre |
| Item (`name`) | Qué comprar; se estira; elipsis + tooltip | **P1** | 150 mín. | siempre |
| Buy units (`flip_units`) | Cuántas comprar (ejecutar) | **P1** | 64 | siempre |
| Pay at most (`flip_max_buy`) | Precio máximo que usará AF-Buy (ejecutar) | **P1** | 104 | siempre |
| Net profit (`flip_profit`) | Lo que se gana (decidir) | **P1** | 104 | siempre |
| Sells in time (`flip_prob`) | Riesgo de no vender (decidir) | **P1** | 88 | siempre |
| Acción («Accept» / «Details ›») | La acción principal | **P1** | 84 | siempre |
| *Suma P1* | | | *≈ 690* | |
| Resell at (`flip_resell`) | Precio de reventa | P2 | 104 | ≈ 795 |
| Status (antes Why not, `flip_why`): «fits budget», «over budget», «✓ accepted» | Estado respecto al presupuesto | P2 | 128 | ≈ 925 |
| Cost (`flip_cost`): oro que se gasta ahora (estimado, **no** es el coste FIFO) | Cuánto oro ocupa | P3 | 104 | ≈ 1.030 |
| Confidence (`grade`) | A / B / C | P3 | 72 | ≈ 1.100 |
| Recent support (`flip_support`) | ¿Se vendió a ese precio hace poco? | P4 | 104 | ≈ 1.205 |
| Exit (h) · Return · Bad case · Recent sales at · Bought at resale · Sales / hour | Análisis | P5 (Analyst) | 72–104 | con Analyst, ≈ 1.275 → 1.730 |
| Signal (z) · Fair value · Half-life (h) · Stake | Análisis (hoy ocultas por defecto) | P5 (Analyst, ocultas) | 72–104 | solo si el jugador las activa |
| Item ID · Modifier | Técnicas | ocultas (como hoy) | — | — |

**Lente Held back** (los *near misses* de hoy): no se muestra beneficio ni probabilidad (prototipo v2.3.1 y 26 §2). Net profit y Sells in time desaparecen de esa lente. «Why held back» (el primer motivo y «+N») pasa a **P1** con 200 px mínimo. La acción es «Details ›»; «Add anyway…» está en el panel, con confirmación y registro. P1 ≈ 700.

**Lente Excluded by you:** Decision, Item, motivo y fecha (P1), «Re-enable» en el panel. P1 ≈ 600.

**Pestaña Vendor:** Decision, Item, Units, Lowest now, Vendor pays, Profit y acción son todas P1 (≈ 705). Cabe en todos los tamaños.

**Pestaña Between auction houses:**

| Columna | Prioridad | Ancho ≈ | Se ve con ≥ |
|---|---|---|---|
| Item · Units · Buy here at · Sell in · Profit · acción | **P1** | 150 · 64 · 104 · 120 · 104 · 84 | siempre (≈ 630) |
| Net there | P2 | 104 | ≈ 735 |
| 24 h price there | P2 | 104 | ≈ 840 |
| Return · Confidence there | P3 | 72 · 80 | ≈ 990 |
| Sales / hour there | P4 | 80 | ≈ 1.070 |

**Lo que se ve en cada tamaño** (Flips, lente Offered, Simple, panel de detalle cerrado):

| Tamaño | Ancho de tabla ≈ | Columnas visibles | En el panel de detalle |
|---|---|---|---|
| 1280×720 @ 150 % | 790 | P1 | Resell at, Status, Cost, Confidence, Recent support |
| 1366×768 @ 150 % | 850 | P1 + Resell at | Status, Cost, Confidence, Recent support |
| 1280×720 @ 125 % | 905 | P1 + Resell at | Status, Cost, Confidence, Recent support |
| 1366×768 @ 125 % | 975 | P1 + Resell at + Status | Cost, Confidence, Recent support |
| 1280×720 @ 100 % y 1920×1080 @ 150 % | 1.160 | P1 + P2 + P3 | Recent support |
| 1366×768 @ 100 % | 1.245 | P1–P4 (todas las de Simple) | — |
| 1920×1080 @ 125 % | 1.265 | P1–P4 | — |
| 1920×1080 @ 100 % | 1.650 | P1–P4; con Analyst, también casi todas las P5 | — |

**Panel de detalle de Flips:** va al lado de la tabla cuando el área de la página tiene ≥ 1.100 px (la tabla conserva al menos P1 + margen). Por debajo, sustituye a la tabla. Con el panel al lado a 1280×720 @ 100 %, la tabla baja a ≈ 830 px y enseña P1 + Resell at: es correcto, la regla corre sobre el ancho real.

### 2.5 Tabla de prioridades de **Today**

La Today nueva no tiene una sola tabla grande. Tiene tarjetas (§4.1). La tabla que cuenta para el criterio es **Sell opportunities**, que recoge las filas «Sell» de hoy. Las filas «Repost lower», «Priced low» y «Alert» van a **Priority actions** (`ActionList`, que ajusta el texto y nunca se desplaza). Las filas «Buy» van solo como resumen en la tarjeta Buy opportunities (como en el prototipo: sin filas ni «Accept» en Today).

Si el PO prefiere conservar la lista única de hoy (D-F2-03), se aplica la misma tabla de prioridades a `today_actions`.

| Columna (clave actual de `actions()`) | Para qué sirve | Prioridad | Ancho ≈ | Se ve con ≥ |
|---|---|---|---|---|
| Decision (`decision`): Sell, Repost lower, Priced low, Alert | Qué hacer | **P1** | 96 | siempre |
| Item (`name`) | Qué ítem; se estira | **P1** | 150 mín. | siempre |
| Units (`units`) | Cuántas | **P1** | 64 | siempre |
| Price (`price`): precio de publicar (Sell, Repost) | Ejecutar en el juego | **P1** | 104 | siempre |
| Expected gold (`gold`): valor tras el corte | Decidir (lo que está en juego) | **P1** | 110 | siempre |
| Acción: «Queue» (Sell) / «Open» (las demás) | Acción principal | **P1** | 84 | siempre |
| *Suma P1* | | | *≈ 610* | |
| Why (`why`): «in your bags, bank or mail», personaje, «N units cheaper» | Motivo | P2 (se estira, 140 mín., elipsis) | 140+ | ≈ 750 |
| Market (`market` → nombre) | Solo cuando las filas son de **más de un** mercado | P3 | 110 | ≈ 860 |
| vs cost (prototipo) | Usa el coste FIFO | **No se muestra** (D-04) | — | tras ECO-01 |
| Gross · AH cut (prototipo, secundarias) | No existen hoy en los datos de Today | **No se añaden** (sería lógica nueva) | — | — |
| Item ID | Técnica | oculta | — | — |

**Resultado:** con P1 + Why ≈ 750 px, Today cabe **entera** en los 9 tamaños (790 px en el más pequeño), sin ocultar nada salvo Market cuando hace falta. «Sells in 24 h» (`sell_prob_24h`) existe en el motor, pero significa «una unidad se vende en 24 h», no la «chance (all)» del prototipo, que es una simulación del prototipo. No se muestra en Simple, para no confundirla (D-F2-04).

### 2.6 Cómo se mide (tres medidas, por separado)

El job `ui-captures` (`tools/ui_matrix.py --shell new`) ya da las tres medidas. La fase 2 añade comprobaciones y quita la variación entre ejecuciones:

| Medida | Qué es | Criterio en la fase 2 |
|---|---|---|
| **Ventana** | La ventana no cabe en el espacio disponible | 0 en todas las rutas (hoy 0/630). Sin regresión |
| **Página** | El `PageScroll` de la página tiene barra horizontal | 0 en Today, Flips y Sell queue (ya es 0). En total, ≤ 54/630; debe bajar cuando N-22 sustituya páginas alojadas |
| **Tabla interior** | La barra horizontal de la `QTableView` tiene `maximum() > 0` | **0** en `today/today` y en `buy/flips` (todas las pestañas y lentes) y en `sell/queue`, en los 9 tamaños × 2 temas, con Simple y con Analyst, con anchos por defecto. En total, ≤ 216/630 y bajando |
| **P1 visibles** (nueva) | Cada columna P1 está visible, su cabecera no está cortada y su ancho ≥ `min_width` | 100 % en esas rutas y tamaños |
| **Letra** (ya existe) | Letra mínima ≥ 10 px lógicos | Sin cambios; prohibido bajarla |

Para quitar la variación entre ejecuciones, cada tamaño se mide con las preferencias de columnas limpias (sin `column_widths` heredados de otro tamaño). La prueba offscreen `tests/test_ui_layout.py` hace lo mismo en las 9 combinaciones con `QT_SCALE_FACTOR` en Linux, en cada PR. La ejecución en Windows real (`workflow_dispatch`) es la que cierra cada PR visual.

---

## 3. Orden de los PR y ramas

```
N-25 (ColumnFit) ─┬─► N-20 (Today) ───────────────┐
                  ├─► N-21 (Sell queue v2) ───────┤
N-22 (separar páginas, solo) ─► N-23 ⚠ (Flips) ───┼─► N-24 (Shopping list; D-05) ─► sesión PO (paso A) ─► MVP
#180 (ECO, aparte) ─────────────┘                  │
B2a #165 (ECO, aparte, D-05) ───────────────────────┘ (si llega antes de N-24)
```

- **Base:** la rama de integración de la fase 1 (o `main`, si el PO fusiona la fase 1 antes). Cada PR en su rama, en borrador, y una integración `claude/ux-phase2-integration` solo para comprobar el conjunto.
- **Paralelo:** N-20 y N-21 van en archivos nuevos y pueden ir a la vez que N-22. N-22 toca páginas clásicas grandes y va solo (plan §4).
- **N-23 después de #180.** Si #180 no está fusionado, N-23 se apila sobre su rama y no se fusiona antes que él.

---

## 4. N-20 · Today nuevo

### 4.1 Objetivo y pantalla

Today pasa a ser el centro de operaciones del prototipo v2.3.1: decir qué hacer, en qué orden y si es seguro publicar.

**Estructura de arriba abajo:**
1. **Cabecera de 1 línea** (`today/today`): `SyncChip` (mismo texto que la barra superior), riesgo principal (el primero de `RiskList`) y «Next safe action».
2. **`KpiStrip` de 3 huecos (D-04):**
   - «Cash flow, 7 d» con su naturaleza CASH FLOW y el tooltip de `d04.CASH_FLOW_7D_TIP`;
   - «Net realised profit» y «Capital at cost»: **sin cifra**, con «Available after the accounting fix (ECO-01)».
3. **Breakdown** plegado: las cifras de hoy que no son KPI (en subasta, en bolsas a valor de mercado como estimación, etc.), todas con su etiqueta de naturaleza. Ninguna cifra de coste FIFO.
4. **Tarjetas** numeradas, en este orden por defecto: Priority actions · Risks you can act on · Sell opportunities · Buy opportunities · Investments · Sync status.
   - **Regla de orden** (aprobada 21-12): por debajo de 1440 px lógicos de ancho de ventana, Sell opportunities va primera; con error de sincronización, «Recover: write Data.lua again» va antes que todo.
   - **Postponed:** mientras la sincronización está en Saved, Writing, /reload pending o Error, las acciones de publicar se muestran en un bloque «Postponed» con el motivo («Wait: Data.lua is written next»…). Nunca hay una recomendación de publicar en esos estados.
   - **«loaded: unknown» (D-06):** el verbo es «Check in AF-Sell, then post: 200 Mageweave Cloth · expected 2g 36s each»; el botón «Open Sell queue» se mantiene; la acción no pasa a Postponed.
5. **Sell opportunities:** tabla de §2.5 con «Queue» por fila y, debajo, **«Review sell list…»**, que abre el mismo resumen de A1 (nuevas, conservadas, omitidas, en conflicto) que hoy hace el botón masivo y pide Confirm. No hay acción masiva sin revisión (26 §6, punto 1).
6. **Buy opportunities:** solo el resumen «N flips offered · M held back» y «Open Flips». El número es el mismo que el badge de Buy y que Flips (N-23 lo prueba).
7. **Investments:** no hay cifras hasta ECO-01 y Positions (N-45). La tarjeta dice «Available after the accounting fix (ECO-01)» y enlaza a Sell › Inventory. Alternativa: ocultarla (D-F2-05).
8. **Sync status:** las 6 etapas, con «I typed /reload» y «Open Data › Status».

**Rutas:** `today/today` pasa de `Host("home")` a `Host("today")`. La página `today` va en `SHELL_PAGES` (solo la ventana nueva la crea). `fit.NO_HSCROLL` gana `"today"`. La clásica sigue con `home` sin cambios.

**Archivos nuevos:** `gui/page_today.py`, `tests/test_page_today.py`, `tests/test_ux_regression.py`.

### 4.2 Componentes reutilizados

`KpiStrip`, `ActionList` (Priority actions y Postponed), `RiskList` (con `RISK_ORDER` de §3.5), `SyncChip` vía `SyncTracker`, `Notice`/`LockedNotice` (en Buy opportunities), `DetailPanel` (fila de Sell opportunities), `ConfirmDialog` (Review sell list), `Toast` («3 added to the sell queue»), `EmptyState`, `ColumnFit` (N-25), `d04` (constantes de texto y lista `HIDDEN_LABELS`).

### 4.3 Datos y funciones (sin cambio económico)

| Dato | De dónde (igual que la clásica) |
|---|---|
| Acciones y su orden | `page_home.actions()` y `ACTION_ORDER`, sin cambios. Today nuevo solo **reparte** sus filas en tarjetas |
| Subastas a corregir | `shared.my_summary`, `my_auctions_changed` |
| Bolsas, banco, correo | `data.portfolio(ctx.market, 7)` |
| Flips | `data.opportunities(ctx, …)` (el mismo recuento que el badge) |
| Alertas | `shared.alerts` |
| Cash flow 7 d | Libro de oro, como la tarjeta actual «Made in 7 days» |
| Riesgos | Datos que ya existen (§3.5): error de sincronización, edad de datos (A0 `marketSnapshotAt`), edad de precio manual, ventas atascadas, flip aceptado sin exportar |
| Encolar | `shared.queue_plan` / `apply_queue` / `queue_to_sell`, con el mercado de la fila (decisión 14) |

**Dependencias económicas:**

| PR económico | Qué espera en N-20 |
|---|---|
| ECO-01 (a–d, verificado) | «Net realised profit», «Capital at cost», «vs cost» y la tarjeta Investments con cifras |
| ECO-04 (beneficio canónico; el plan lo une a ECO-01 para N-44) | Cualquier cifra que diga «realised» |
| B2a #165 / B2b | Nada en Today salvo, más adelante, los contadores de compra en Buy opportunities (N-41) |
| PR D (recibo por lista) | El verbo directo «Post …» con «Loaded ✓». Hasta entonces, «Check in AF-Sell, then post» |

### 4.4 Pruebas y aceptación

- **Las 17 pruebas del prototipo** (`pruebas_v231.js`) portadas a Qt sobre la BD ficticia de `test_market.make_db`: orden de tarjetas por ancho, Recover primero con error, etapas, cierre y reapertura a mitad de escritura, borrador conservado durante el refresco (`DraftGuard`), detalle visible y orden de riesgos.
- **Golden de recomendaciones:** el conjunto de filas que reparte Today nuevo = `actions()` del motor actual, fila a fila (mismo ítem, verbo, unidades, precio, oro).
- **0 recomendaciones de publicar** con la sincronización en Saved, Writing, /reload pending o Error.
- **Coherencia D-06:** el texto de etapa es idéntico en la barra superior, la cabecera de Today, la tarjeta Sync, Sell queue (N-21) y Data › Status.
- **D-04:** ninguno de `d04.HIDDEN_LABELS` aparece en ninguna de las dos ventanas; «Cash flow, 7 d» con su tooltip.
- **Encolar:** «Queue» y «Review sell list…» producen el mismo plan y el mismo Data.lua que el botón clásico (golden de escenarios).
- **Teclado:** Tab en orden visual; Enter abre el detalle; Esc cierra y devuelve la fila.
- **Rendimiento:** Today con el inventario grande ≤ 300 ms (§7.3; en CI solo avisa).

**Tamaños de Windows:** criterio obligatorio de §2.6 en `today/today`: 0 desbordamiento de ventana, página y tabla; P1 visibles en los 9 tamaños; la cabecera de 1 línea y la primera tarjeta caben sin desplazar en 1366×768 @ 100 %; en 853×432 se admite desplazamiento **vertical**.

### 4.5 Reversión, esfuerzo y riesgo

- **Reversión:** volver `today/today` a `Host("home")` en `nav.py` (una línea) o revertir el PR. La clásica no cambia. El interruptor de interfaz sigue a un clic.
- **Riesgo:** alto (centro de operaciones), mitigado con el golden de recomendaciones.
- **Esfuerzo:** 1–1,5 días-PR (≈ 3 rondas de revisión); PO ≈ 1–1,5 h.

---

## 5. N-21 · Sell queue v2

### 5.1 Objetivo y pantalla

La cola que Price Broker ofrece primero en la casa de subastas, con lo que falta hoy: el mercado de cada fila, la edad del precio manual y el estado App → game.

- **Cabecera:** título, una línea, `SyncChip` y el botón primario **«Write to Data.lua now»** (antes «Send to Price Broker now», 26 §6 punto 8).
- **Banda de estado:** la etapa de sincronización con el texto de D-06; en Error, «Retry».
- **Tabla `sellqueue_v2`:**

| Columna | Prioridad |
|---|---|
| # · Item · Units · Market · acción (Remove) | P1 |
| Stored price + su edad («3 d ago»; aviso a las 72 h y a los 14 d, como §3.5) | P2 |
| Posted · Added | P3 |

- **WAIT visible:** si el consejo actual del ítem es «Wait» (lo que ya calcula el motor), la fila lo dice con su icono. No se bloquea nada: el jugador decide.
- **Clear** pide confirmación y nombra el mercado (como hoy).

**Rutas:** `sell/queue` pasa de `Host("sellqueue")` a `Host("sellqueue_v2")`; `NO_HSCROLL` lo incluye. Archivo nuevo `gui/page_sellqueue_v2.py`.

### 5.2 Componentes, datos y funciones

- Componentes: `SyncChip`, `Notice`, `ConfirmDialog`, `Toast`, `ColumnFit`, `EmptyState`.
- Datos: las mismas lecturas de `page_sellqueue.py` (cola, posted, added, stored price); el consejo del ítem, de los KPI existentes.
- Escritura: «Write to Data.lua now» llama al **mismo servicio de exportación** que la clásica (`listexport`, extraído en N-06). Remove y Clear llaman a las mismas funciones que hoy.
- Dependencias económicas: **A3 → A2b** (modos Live / Minimum / Manual y «Use my price»), que son N-42; hasta entonces la cola solo muestra el modo actual (precio en vivo). **PR D** para «Loaded ✓».
- **F4** (Remove lee la región al hacer clic): ver §10 y D-F2-06.

### 5.3 Pruebas y aceptación

- Cola y exportación idénticas a la clásica: golden de Data.lua tras encolar, quitar, vaciar y escribir, en las dos ventanas.
- WAIT visible para el ítem de ejemplo (Earthroot en el prototipo).
- Texto de etapa igual al de los otros cuatro sitios (D-06).
- «Write to Data.lua now» desactivado en `--preview` («Disabled in preview»), como en la fase 1.
- Tamaños: 0 desbordamiento de tabla en los 9 tamaños (§3.2 del plan pide sin desplazamiento horizontal en Sell queue).

### 5.4 Reversión y esfuerzo

- Reversión: `Host("sellqueue")` de nuevo. La clásica intacta.
- Esfuerzo: 0,5–1 día-PR; PO ≈ 0,5–1 h.

---

## 6. N-22 · Separar las páginas compartidas (UX-010)

### 6.1 Objetivo

Hoy `portfolio` y `opportunities` se reparten entre varias subpáginas con pestañas internas ocultas. N-22 hace que cada subpágina tenga **su propia página**: su cabecera, sus filtros y sus tarjetas.

| Página clásica › pestaña | Página nueva (clave) | Ruta |
|---|---|---|
| `portfolio` › Holdings | `inventory` | `sell/inventory` |
| `portfolio` › Buy list (Your buy list, Prepared for addon) + Purchases | `shopping` (contenido base; N-24 lo rehace) | `buy/shopping` |
| `portfolio` › Profit by item · Profit by day | `profit` | `results/profit` |
| `portfolio` › Paper trades + `opportunities` › My flips | `trades` | `results/trades` |
| `opportunities` › Flips · Vendor · Between auction houses | `flips` (contenido base; N-23 lo rehace) | `buy/flips` |
| `portfolio` (tarjetas y Period) | sigue alojada hasta N-31 | `results/overview` |

### 6.2 Cómo, sin duplicar lógica

- Se extraen de `page_portfolio.py` y `page_lists.py` las **secciones** (tabla + carga + menú de fila) a clases reutilizables. La página clásica se **compone** con esas mismas secciones, así que su aspecto y su comportamiento no cambian.
- Las páginas nuevas usan esas secciones con claves de tabla nuevas (anchos de la clásica intactos).
- Las anclas actuales siguen funcionando (`buy/shopping#prepared-for-addon`, `results/trades#my-flips`…): `nav.route_tabs` las resuelve a la página nueva.
- `d04.AFFECTED_TABS` gana las claves nuevas (`inventory`, `profit`, `trades`), de modo que la banda es la misma en la clásica y en la nueva (`tests/test_d04.py`).
- Es el único PR de la fase que toca páginas clásicas grandes: va solo y con revisión centrada en pérdidas de función.

### 6.3 Datos y dependencias

- Mismas funciones de datos (`data.portfolio`, `data.opportunities`, mis flips, papel). Ningún cálculo nuevo.
- **ECO-01 / ECO-04:** las columnas de coste (Cost (FIFO), Profit, Return, Not yet made, Profit / loss, If stock sells…) siguen como hoy, **bajo la banda D-04**. Las cifras canónicas llegan con N-44.
- **D-12:** las pantallas de ECO-01c se harán directamente sobre estas páginas nuevas (N-31/N-44), no sobre las clásicas.
- **F5, F8, F9:** se conservan exactamente como hoy (equivalencia); se corrigen en PR económicos aparte (§10).

### 6.4 Pruebas y aceptación

- **Comparación fila a fila:** cada tabla nueva da las mismas filas y cifras que su pestaña clásica, con la misma BD ficticia, mercado y periodo.
- **Inventario** (N-01): cada botón, pestaña, atajo y menú de fila de la clásica tiene destino. 100 %.
- **Equivalencia económica:** golden de Data.lua tras quitar de la lista, registrar una compra y encolar desde Inventory, en las dos ventanas.
- **La clásica no cambia:** capturas de la clásica antes y después sin diferencias; las pruebas existentes en verde.
- Tamaños: sin regresión en las tres medidas; el recuento de páginas con desplazamiento horizontal debe bajar.

### 6.5 Reversión y esfuerzo

- Reversión: revertir el PR (toca la clásica, así que no basta con `nav.py`). Por eso va solo y con la clásica comparada por capturas.
- Riesgo: medio (mucho código movido).
- Esfuerzo: 1–2 días-PR; PO ≈ 1 h.

---

## 7. N-23 ⚠ · Buy › Flips como bandeja única

### 7.1 Objetivo y pantalla

Un solo sitio para ver, aceptar o descartar oportunidades de compra.

- **Cabecera:** «Flips · The single opportunities inbox. Accept or reject here only.» Lentes: **Offered N · Held back N · Excluded by you N · All N**.
- **Pestañas:** Resale · Vendor · Between auction houses (§2.4).
- **Barra del presupuesto (Budget picker)**, compacta, encima de la tabla: Budget, Flip time y la línea «Preset normal · budget per export 1.200g». Los flips que entran en el presupuesto se marcan en la columna Status («fits budget»). Ya no hay una segunda tabla de *picks*: ahorra espacio y es la misma información.
- **Acciones:**
  - por fila: «Accept» (añade a la Shopping list, como «Add to the buy list» hoy) y «Details ›»;
  - en el panel: «Accept», «Add anyway…» (solo Held back, con confirmación y registro como intervención del usuario), «Exclude…» / «Re-enable», «Watch», «Paper trade…», «Open item sheet»;
  - debajo de la tabla: «Add selected to the shopping list» y «Add all that fit the budget», que son los botones de hoy con la guarda de #180.
- **`LockedNotice` compacto** al pie: los flips automáticos siguen LOCKED.
- **Panel de detalle:** todas las cifras de la fila (también las ocultas por ancho), los motivos completos de Held back y el historial de esa oportunidad.

**Rutas:** `buy/flips` pasa a `Host("flips")` (de N-22) con el contenido nuevo; `NO_HSCROLL` lo incluye. Archivo `gui/page_flips.py`.

### 7.2 Componentes

`ColumnFit` (N-25), `DetailPanel`, `LockedNotice`, `ConfirmDialog` («Add anyway…», «Exclude…»), `Toast` («Accepted: re-checked at every export.»), `EmptyState` («No flips offered right now. 3 are held back — see why in Held back.»), `DraftGuard` (el presupuesto que se escribe no se pierde con un refresco).

### 7.3 Datos y funciones (⚠ económicamente sensible)

- Filas: `data.opportunities` con los mismos filtros de hoy (Confidence A/B/C, near misses → lente Held back). Selección del presupuesto: `flipbudget.select` sin cambios.
- **Budget picker ⚠:** escribe `prefs["flip_budget"]`, `flip_budget_hours` y llama a `shared.settings_changed()` exactamente como `_budget_changed` hoy. **Se mantiene el mismo control numérico** (mismo redondeo, mismo valor guardado). Pasar a `MoneyField` cambiaría cómo se lee lo tecleado: queda para más adelante con su golden (D-F2-07).
- Aceptar / añadir: la misma función de escritura de la lista de compra que usa hoy la página, **con la guarda de #180** (las filas llevan sellado su mercado y región; si no coinciden con los activos, se rechaza antes de escribir y se recarga).
- «Add anyway…» de Held back: hoy existe como añadir un *near miss* a la lista; se registra igual que hoy. Si hoy no se registra, el registro sería una escritura nueva → se presenta al PO como cambio, o se limita a escribir en el Log (D-F2-08).
- Exclusiones («Excluded by you»): **solo si ya existen en el motor**. Si no existen, la lente no se muestra en el MVP (no se inventa una lista nueva que afecte a la exportación).
- **Dependencias:** #180 (guarda de contexto), B2a #165 (la sección Automatic purchases no está aquí, está en Shopping list), B2b (contadores, N-41). ECO-01 no afecta: «Cost» aquí es el oro de la compra prevista, no el coste FIFO.

### 7.4 Pruebas y aceptación

- **Recuento:** Offered de Flips = badge de Buy = resumen de Today (N-20).
- **Held back sin beneficio:** ninguna celda de beneficio ni probabilidad en esa lente.
- **Golden de escenarios** (principio 3): cambiar el presupuesto con decimales, aceptar un flip, añadir seleccionados, añadir todos, quitar de la lista, cambiar de mercado con el chip → mismo Data.lua byte a byte en las dos ventanas.
- **Guarda de #180:** cambio de mercado o de región durante la recarga → la acción se rechaza, no escribe, no exporta (las 12 pruebas de #180 se repiten sobre la página nueva).
- **Bloqueo:** `AUTO_FLIPS_LOCKED` intacto; la exportación no lleva flips automáticos; ningún control de la página lo cambia.
- **Revisión económica independiente**, además de la de código (⚠).
- **Tamaños:** criterio obligatorio de §2.6 en las tres pestañas y en todas las lentes, Simple y Analyst; P1 de §2.4 visibles en los 9 tamaños; el panel al lado solo con ≥ 1.100 px de página.

### 7.5 Reversión y esfuerzo

- Reversión: `buy/flips` vuelve a alojar `opportunities` (una línea en `nav.py`). La clásica no cambia.
- Esfuerzo: 1–1,5 días-PR + revisión económica; PO ≈ 1,5–2 h (se presenta como cambio sensible).

---

## 8. N-24 · Buy › Shopping list

### 8.1 Objetivo y pantalla

Una lista de compra con secciones, y la vista veraz de lo que la siguiente exportación escribe para AF-Buy.

- **Cabecera:** «Shopping list · Prepared for addon: exactly what the next Data.lua contains for AF-Buy.» y `SyncChip`.
- **Secciones** (como el prototipo, sin las cifras que esperan a B2a/B2b):
  - **Added by you:** Item · Market · Pay at most · Units · Cheapest now · Added (edad) · Note;
  - **Flips you accepted:** Item · Confidence · Pay at most · Units · Re-check;
  - **For crafting:** Item · For (receta) · Pay at most · Units (lectura de la lista de crafteo; se edita en Craft);
  - **Prepared for addon:** la tabla B1 de hoy, sin cambios;
  - **Purchases:** la tabla de hoy y «Record a purchase…».
- **Cifras de cabecera:** «Export limit» (ajuste) y «Max cost of this list» (si se compra todo a «Pay at most»). «Automatic spending this period» y «Open exposure» dicen «not available yet» con el PR que esperan.
- **`LockedNotice`** y el aviso único de B1 como nota (26 §3).
- **Panel de detalle** por entrada.

**Rutas:** `buy/shopping` → `Host("shopping")` con el contenido nuevo. Archivo `gui/page_shopping.py`.

### 8.2 Dependencias económicas (D-05)

| Si… | Entonces N-24… |
|---|---|
| B2a #165 está fusionado antes | Igual; la sección **Automatic purchases** sigue siendo N-40 (instalación, límite de 24 h con `MoneyField`/`DraftGuard`, auditoría) |
| B2a se retrasa | Se construye sin Automatic purchases; N-40 la añade después |
| B2b no está | Sin Authorised / Bought / Remaining / Bought before ni «exposure» (N-41) |

### 8.3 Pruebas y aceptación

- **«Prepared for addon» = lo que escribe la exportación** (golden contra el Data.lua real de la BD ficticia).
- Mismas entradas que la clásica en cada sección (comparación fila a fila con «Your buy list» y Purchases).
- Golden de Data.lua tras añadir, editar, quitar y registrar compra en las dos ventanas.
- LOCKED visible; ningún control lo cambia.
- Tamaños: objetivo de 0 desbordamiento de tabla en los 9 tamaños con `ColumnFit` (no es obligatorio por el 23-12, pero se mide y se informa).

### 8.4 Reversión y esfuerzo

- Reversión: `buy/shopping` vuelve a la página de N-22 o a `portfolio`.
- Esfuerzo: 0,5–1 día-PR; PO ≈ 1 h.

---

## 9. N-25 · Columnas por prioridad (`ColumnFit`), nuevo

- **Objetivo:** el componente de §2.3, en `gui/ui/fitcols.py`, con pruebas unitarias. No lo usa ninguna página hasta N-20/N-21/N-23.
- **Interfaz propuesta:** `ColumnFit(table: DataTable, spec: dict[str, ColumnRule])`, con `ColumnRule(priority, min_width, stretch=False, analyst=False)`; señal `hidden_changed(list[str])` para el indicador «N columns hidden»; método `show_all(on)` para «All columns».
- **Pruebas:** con anchos sintéticos (790, 850, 905, 975, 1.160, 1.245, 1.265, 1.650) se ven exactamente las columnas de las tablas de §2.4/§2.5; P1 nunca se oculta; nada se escribe en `hidden_columns` ni en `column_widths` de la clásica; el panel de detalle abierto estrecha la tabla y la regla corre; con `QT_SCALE_FACTOR` 1,25 y 1,5 los anchos medidos con `QFontMetrics` crecen y la regla sigue cumpliéndose.
- **Reversión:** sin efecto visible; se revierte sin más.
- **Esfuerzo:** 0,3–0,5 día-PR; PO ≈ 0,5 h. Alternativa: meterlo en N-20 (D-F2-02).

---

## 10. Hallazgos F1–F11 y PR #180: qué pantallas de la fase 2 tocan

**PR #180** (rama `claude/eco-addpicks-context`, revisión económica APPROVE WITH REMARKS) corrige «Add selected / Add all» del Budget picker y los menús de fila de Opportunities (Flips, Vendor, Between y *picks*: «Add to the buy list…», «Follow on paper…», «Record a purchase…»). Es el fallo que N-04 encontró en la fase 0. **Va aparte, con su autorización económica.** Las páginas nuevas lo reutilizan; no lo reimplementan.

| # | Dónde está hoy | Gravedad | Pantalla de la fase 2 afectada | Qué hace la fase 2 |
|---|---|---|---|---|
| F1 | `trade()` desde el menú de Market › Items (la mitad de Opportunities ya la corrige #180) | Media | N-23 (Flips usa los menús ya guardados por #180); Market es fase 3 (N-32) | N-23 usa `_trade` con la guarda de #180. La corrección de Market › Items: PR ECO aparte |
| F2 | Crafting `_add_to_list` (batch) | Media | N-24 (la sección For crafting **muestra** la lista de crafteo) | Solo lectura en N-24. Corrección en el PR ECO de crafting; Craft es N-30 |
| F3 | Crafting `_set_plan_crafts`, `_remove`, `_clear` (Clear sin confirmar) | Media / baja-media | N-24 (lectura) | Igual que F2. Clear con confirmación y mercado, en el PR ECO de crafting |
| F4 | Sell queue `_remove` lee la región al hacer clic | Baja | **N-21** | Ver D-F2-06: recomiendo que N-21 llame a lo mismo que la clásica y que el PR ECO «sello de región» (F4+F5+F9) se fusione **antes de aceptar el MVP**, corrigiendo las dos ventanas a la vez |
| F5 | `queue_to_sell` / `apply_queue` leen la región al hacer clic (Today, My auctions, Inventory) | Baja | **N-20** (Queue, Review sell list), **N-22** (Inventory) | Igual que F4: mismo PR ECO. El mercado ya es el de la fila (seguro) |
| F6 | Ficha de ítem, «Add to sell queue» durante la recarga | Baja | Ninguna de la fase 2 (la ficha es N-38) | Today y Flips solo **abren** la ficha |
| F7 | Ficha `_trade` | Info | — | Nada |
| F8 | «Record a purchase» desde Holdings / Profit by item usa el mercado de la ventana | Baja-media | **N-22** (Inventory, Profit), **N-24** (Purchases) | Se conserva tal cual (equivalencia). Decisión del revisor económico y PR aparte. Mientras tanto, el diálogo **nombra el mercado** en las páginas nuevas (texto, sin cambiar qué se escribe), si el PO lo acepta |
| F9 | Quitar de la lista de compra lee la región al hacer clic | Baja | **N-24**, N-22 | Igual que F4/F5 |
| F10 | Watchlist (sin mercado ni región) | Info | — | Nada |
| F11 | `flip_budget` desde el control numérico | Info | **N-23** (Budget picker ⚠) | Mismo camino de escritura; golden de escenarios |

**Regla general:** ninguna página nueva **añade** una escritura con contexto leído al hacer clic que no exista ya en la clásica. Si la necesita, sella `(region, market)` al cargar las filas, igual que #180.

---

## 11. Pruebas comunes a toda la fase

| Tipo | Qué | Dónde |
|---|---|---|
| Alcance | Rutas permitidas (`gui/`, `tests/`, `docs/`, `downloader/tools/ui_*`) y símbolos protegidos; ⚠ en N-23 | CI (`git diff --name-only` y búsqueda de símbolos) |
| Inventario | Cada acción clásica con destino en la nueva | `tests/test_nav_inventory.py` (N-01) |
| Equivalencia | Golden de Data.lua por escenario en las dos ventanas; `AUTO_FLIPS_LOCKED` intacto | `tests/test_ux_equivalence.py` |
| Regresión del prototipo | Las 17 pruebas portadas | `tests/test_ux_regression.py` |
| Recorrido E2E | Aceptar, límite, encolar, fallo, Retry, cerrar y reabrir, recibo simulado, Esc, detalle, cola, LOCKED | `tests/test_ux_e2e.py` |
| Maquetación | Tres medidas de §2.6 + P1 visibles + letra ≥ 10 px, en 9 combinaciones, preferencias limpias por tamaño | `tests/test_ui_layout.py` (Linux, cada PR) + job `ui-captures` (Windows real, al cerrar cada PR visual) |
| Teclado | Tab en orden visual, Enter/Esc, foco visible | `tests/test_ui_keyboard.py` |
| D-04 / D-06 | Ninguna etiqueta oculta visible; mismo texto de etapa en los 5 sitios; nada verde sin recibo de la revisión exportada; `generatedAt` no confirma | `tests/test_d04.py`, `tests/test_sync_texts.py` |
| Preview | Las acciones nuevas que escriben están desactivadas en `--preview` («Disabled in preview») y en la lista de vías de N-05 | `tests/test_preview_*.py` |
| Suites existentes | App y addon en verde | CI actual |

---

## 12. MVP: cómo se acepta

1. **Paso A, en la copia con `--preview`** (D-07, solo cuando el PO lo indique): una sesión guiada de ≈ 30–45 min con guion (como el 29), en los tamaños reales del PO. Recorre: mirar Today, encolar desde Today y desde Inventory, revisar Flips (lentes, detalle, presupuesto), aceptar un flip, ver la Shopping list y «Prepared for addon», comprobar Status, volver a la clásica y regresar. En preview no se escribe Data.lua, así que las etapas reales se ven en capturas.
2. **Paso B, real**, solo si el PO autoriza merge y publicación de esa versión: una semana de uso diario con la interfaz nueva activada a mano y la clásica a un clic.
3. **Criterios** (§8 del plan, sin cambios): 0 errores críticos en la semana; tareas T1–T7 del prototipo en ≤ pasos que en la clásica; golden económico idéntico; reversión probada; aceptación expresa del PO. Además, el criterio obligatorio de columnas de §2 en los 9 tamaños.
4. **Después de aceptar:** un paso aparte cambia `ui_shell` por defecto a «new» (D-02). Antes no.

---

## 13. Esfuerzo revisado

**Datos reales usados:**
- Fase 0: 7 PR en ≈ 6,5 h de reloj (plan: 9–13 días).
- Fase 1: 4 PR en ≈ 2 días de trabajo de agentes (plan: 10–14 días), con **≈ 3 rondas de revisión por PR**.
- Lo que limita el ritmo no es escribir código: son las rondas de revisión, las ejecuciones en Windows (≈ 35 min cada una) y las revisiones del PO.

**Supuestos:** un «día-PR» es un día de trabajo de agentes que incluye implementación, ≈ 3 rondas de revisión independiente, correcciones y 1–2 ejecuciones en Windows. La fase 2 es más difícil que la 1 (Today es el centro de operaciones; N-22 mueve mucho código; N-23 es sensible), así que el factor sobre el plan es menor que en las fases 0 y 1.

| PR | Contenido | Tamaño (plan) | Días-PR revisados | Revisiones previstas | Horas de revisión del PO |
|---|---|---|---|---|---|
| N-25 | `ColumnFit` | — (nuevo) | 0,3–0,5 | 2 | 0,5 |
| N-20 | Today nuevo | L | 1–1,5 | 3 | 1–1,5 |
| N-21 | Sell queue v2 | M | 0,5–1 | 2–3 | 0,5–1 |
| N-22 | Separar páginas | L | 1–2 | 3 | 1 |
| N-23 ⚠ | Flips | L | 1–1,5 | 3 + económica | 1,5–2 |
| N-24 | Shopping list | M | 0,5–1 | 2–3 | 1 |
| Integración + guion + capturas | Rama de integración, guion del paso A, capturas Windows | — | 0,3–0,5 | 1 final | 0,5 (leer) |
| Sesión del PO, paso A | En la copia con `--preview` | — | — | — | 1–1,5 |
| Autorizaciones de merge al SHA | 6 PR | — | — | — | 0,5–1 |
| **Total fase 2** | **6 PR** | 12–18 días (plan) | **≈ 4,5–8 días-PR** | ≈ 16–18 rondas | **≈ 7,5–10 h** |

**Fuera de la tabla:**
- la semana de uso diario del paso B (≈ 10–15 min al día de notas del PO);
- los PR económicos de los que depende (#180, el PR ECO «sello de región» F4+F5+F9, B2a #165): tienen su propio esfuerzo y su revisión económica;
- ≈ 8–12 ejecuciones de Windows (≈ 35 min de CI facturable cada una).

**Plazo de calendario:** si los PR van en el orden de §3 con dos a la vez, ≈ 3–5 días de calendario de trabajo, más la espera de las autorizaciones del PO.

---

## 14. Decisiones del PO (24-12)

Todas las decisiones D-F2-01 a D-F2-11 están tomadas (mensaje del PO del 24-12):

| Id | Decisión del PO |
|---|---|
| **D-F2-01** | Autorizada la implementación de la fase 2 en PR **borrador**, **solo** N-25, N-20, N-21, N-22, N-23 y N-24, una vez corregido el fallo de Windows de la fase 1 y verificadas las correcciones de Preview (hecho el 24-12). Cada merge necesita la autorización del SHA exacto. |
| **D-F2-02** | `ColumnFit` es un componente independiente (N-25) y el **primer** PR de la fase. |
| **D-F2-03** | Today usa las tarjetas del prototipo v2.3.1: Priority actions, Sell opportunities y resumen de compras. |
| **D-F2-04** | Aprobadas las prioridades de columnas de Today y Flips (§2.4, §2.5). «Sells in 24 h» puede quedar en Analyst. Las columnas imprescindibles para decidir y ejecutar la acción, sin desplazamiento horizontal en las 9 configuraciones. |
| **D-F2-05** | Antes de ECO-01 se **oculta** la tarjeta Investments de la portada; su futura disponibilidad se puede explicar dentro de Results. |
| **D-F2-06** | Las pantallas nuevas avanzan en paralelo al PR de protección de región (#186), pero deben incorporarlo antes de su aceptación y de cualquier integración destinada a producción. |
| **D-F2-07** | Se mantiene el control numérico actual del Budget picker. `MoneyField` se evaluará más adelante como cambio económico independiente con pruebas de equivalencia. |
| **D-F2-08** | «Add anyway» se registra en el Log durante N-23; el registro persistente queda para una decisión económica posterior. |
| **D-F2-09** | Revisar y preparar #180 antes de N-23; N-23 se puede construir sobre su rama revisada. Esto **no** autoriza el merge de #180. |
| **D-F2-10** | F8: el mercado de adquisición es explícito y editable en «Record a purchase», en su PR económico propio (#182). |
| **D-F2-11** | Ya aplicado: `ui-captures` se conserva **14 días** y el job tiene las opciones `classic`, `new` y `both` (la recomendación anterior, «conservar los 2 últimos», queda sustituida). |

**Criterios añadidos para N-20 (24-12).** A 853×432, incluso con What moved cerrada, la tabla de acciones de Today quedaba casi fuera del área visible. N-20 debe medir y comparar con el prototipo v2.3.1 (explicando cualquier regresión):
- acceso a la primera oportunidad de venta;
- acceso a la primera acción prioritaria;
- visibilidad del riesgo económico principal;
- visibilidad del estado de sincronización;
- desplazamiento necesario para llegar a Queue;
- número de clics desde Today para completar las operaciones diarias;
- coherencia con el comportamiento aprobado en el prototipo.

Al terminar N-20 se entrega una demo navegable de Today para que el PO la valide antes de completar la fase 2.

**Ya decididas y recogidas aquí** (23-12): la clásica es la interfaz por defecto hasta aceptar el MVP; la fila de selección y la entrada de la bandeja están aprobadas; `generatedAt` no es un recibo (D-06); D-04 en las dos ventanas hasta verificar ECO-01; #180 va aparte; el criterio de columnas sin desplazamiento horizontal en Today y Flips es obligatorio en los 9 tamaños.
