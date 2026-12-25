# 12. Tres alternativas de navegación y experiencia

**Estado:** propuesta del 20-12-2026. No hay implementación. Las maquetas de cada alternativa están en el [prototipo navegable](maquetas/prototipo.html) (ver [13](13_MAQUETAS_Y_PROTOTIPO.md)).

Las tres alternativas comparten un **suelo común** que no depende de la arquitectura y que se recomienda hacer en cualquier caso. Es la fase 0 del roadmap ([17](17_HOJA_DE_RUTA.md)):

- Seguridad económica: los PR borrador #150–#155 del [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §16.3 (E0, A1, B1, A0, A2a, C1), que cubren la mayor parte de UX-001, UX-002, UX-003 y UX-006. La UX los verifica; no los rediseña. UX-004 y UX-005 (parte de presentación) quedan como trabajo UX.
- Recuentos coherentes: UX-012.
- Confirmaciones: UX-018.
- Textos legibles: UX-025, UX-026.
- Contraste del tema claro: UX-030.

Las alternativas se diferencian en **cómo se organiza y se presenta** la aplicación.

---

## Alternativa A: evolución conservadora

### Principios
1. Mantener los 5 destinos diarios y la zona APP que el jugador ya conoce. Se mantienen los atajos Ctrl+1..8.
2. Arreglar lo que está roto o confunde sin mover funciones de destino. Solo se cambian de sitio las que hoy están claramente mal colocadas.
3. Cada subpágina pasa a ser una página propia (se acaban las cabeceras ajenas).
4. El contexto (casa, frescura, sincronización) se ve siempre, en una barra superior.

### Árbol de navegación
```
Top bar: [◀] [Search (Ctrl+F)] [PvE Horde · EU ▾ chip] [Data 12 min (scan 14:02) ● ] [Written to Data.lua 14:07 — type /reload]
Today                          Ctrl+1
Sell                           Ctrl+2   My auctions · In your bags · Sell queue
Buy                            Ctrl+3   Flips (Flips · Vendor · Between AH; filtro Held back) · Buy list (= vista B1 "Prepared for addon") · Purchases · Crafting · Crafting Shuffle · Watchlist
Results                        Ctrl+4   Profit · Gold · My flips · App accuracy (solo pestañas para el jugador)
Explore                        Ctrl+5   Market · Auction browser
APP
Data & health                  Ctrl+6   Status (nuevo, resumen) · Downloads · In-game scans · Sync & health · Log · Database
Settings                       Ctrl+7   Simple · Advanced
Help                           Ctrl+8   Formulas & methodology (+ Glossary al principio)
[Developer tools ON] → Validation Center y Model Lab visibles en su sitio actual
```

### Cambios respecto a la versión actual
- **Combinadas:** ninguna.
- **Trasladadas:**
  - Purchases pasa a ser una subpágina propia dentro de Buy.
  - La casa sale de Settings y va a un chip en la barra superior.
- **Ocultas bajo demanda:** Validation Center, Model Lab y las secciones de PRs de Help, detrás de "Show developer tools".
- **Nuevas:**
  - Data & health › Status.
  - Tile "App → game".
  - Barra superior de contexto.
  - Diálogo "Review sell list…".

### Esquema visual
La misma ventana de hoy con una barra superior de contexto, la subnavegación igual que ahora y la franja de KPIs sustituyendo a las tarjetas grandes. Today mantiene la tabla única "What to do now", pero con columnas homogéneas (Gain) y bloques separados por tipo. Maquetas: `A · Main window`, `A · Today`, `A · Buy`, `A · Sell`.

### Recorridos clave
- **J02:** Ctrl+1 y leer la barra de confianza y el bloque "Fix now". Pasa de 1–3 pantallas a 1.
- **J12:** Today › "Review sell list…" › marcar › "Queue 7 items". Hoy es 1 clic sin control; pasa a 3 clics con control.
- **J26:** pulsar el chip de casa. Pasa de 4–5 clics a 2.

### Valoración
- **Ventajas:** curva de aprendizaje casi nula, bajo riesgo de regresión, se puede hacer en PRs pequeños y no invalida las preferencias guardadas.
- **Inconvenientes:**
  - Buy sigue saturado (6 subpáginas).
  - El ciclo de flip sigue repartido entre 4 sitios.
  - El capital invertido y las posiciones siguen sin un sitio propio.
  - Results sigue mezclando rendimiento con fiabilidad del modelo.
- **Riesgos:** que el usuario perciba "pocos cambios" mientras los problemas estructurales (UX-011, UX-019) siguen ahí.
- **Esfuerzo relativo:** 1×, unos 10–14 PRs S/M.
- **Compatibilidad:** total con `main_window.DESTINATIONS`, `prefs.page` y los atajos.
- **Mantenimiento:** mejora (se elimina el patrón de página repartida).

---

## Alternativa B: rediseño orientado a tareas

### Principios
1. **Un destino responde a una pregunta del jugador.** Una subpágina es una sola página.
2. **El ciclo es visible:** Flips → Shopping list → Bought → Posted → Sold/Closed (flip), y Recipes → Craft list → Crafted → Posted (crafting).
3. **Una cifra canónica por concepto:** Realised profit, Cash flow, Paper value, Capital at work.
4. **Divulgación progresiva:**
   - L1 en la fila;
   - L2 en un panel de detalle a la derecha;
   - L3 en la ficha o en Methodology.
5. **Laboratorio y gobierno del producto** se agrupan en "Lab", que solo aparece con Developer tools.
6. **Contexto siempre visible** y casi nunca necesario.

### Árbol de navegación
```
Top bar: [◀ ▶] [Search items, pages, settings (Ctrl+F / Ctrl+K)] [PvE Horde · EU ▾] [● Data 12 min (scan 14:02) · In-game 13:40 · Written to Data.lua 14:07 — type /reload]
Today                 Ctrl+1   Next best action · Fix now · Sell now · Flips (solo resumen y enlace) · Watch · business strip
Sell                  Ctrl+2
  ├ My auctions                Listed now · Ended lately
  ├ Inventory                  (antes In your bags; + From flip, Cost, Age, Target selling?)
  ├ Positions                  NUEVO: open investments (bought → posted → sold), capital, age, exit
  └ Sell queue                 (+ estado App → game)
Buy                   Ctrl+3
  ├ Flips                      bandeja única (decisión 2): Resale (+ Budget) · Vendor · Between auction houses; filtro Held back
  └ Shopping list              Added by you · Flips you accepted · For crafting · Automatic flips (Off por defecto)   (= AF-Buy, vista B1 "Prepared for addon") + Purchases tab
Craft                 Ctrl+4
  ├ Recipes                    (Simple 8 col / Analyst)
  ├ Shuffle
  └ Craft list
Results               Ctrl+5
  ├ Overview                   Realised profit · Cash flow · Capital at work · Gold now · Reliability (3 indicadores)
  ├ Trades                     My flips (cerrados) · Selling results · Paper trades · My results (30 d)
  ├ Profit                     By item · By day
  └ Gold ledger                (pestañas actuales de Gold)
Market                Ctrl+6
  ├ Items                      (+ Overview)
  └ Watchlist                  (alertas vigentes → Today)
APP
Data                  Ctrl+7   Status (Blizzard → app · Game → app · App → game) · Downloads (+ Download history) · In-game scans · Addon sync · Log · Maintenance
Settings              Ctrl+8   Essentials · Preferences · Strategy (grupos; un preset Risk sería decisión ECO del PO) · Advanced (búsqueda, todo) · Files & addons
Help                  F1       Getting started · Game ↔ app loop · Glossary · Formulas & methodology · Shortcuts · Release notes
[Lab] (Developer tools)        App accuracy (completo) · Validation Center · Technical notes · Profiling
```

### Cambios respecto a la versión actual
- **Combinadas:**
  - Buy list y la vista B1 "Prepared for addon" pasan a ser Shopping list (secciones de la maqueta [B_shopping](maquetas/png/B_shopping.webp)).
  - Downloads y Auction browser se juntan (Download history).
  - Sync & health se divide entre Data › Status y Addon sync.
- **Trasladadas:**
  - Crafting y Shuffle van a Craft.
  - Watchlist va a Market.
  - Purchases va a Shopping list › Purchases.
  - My flips abiertos van a Positions y My flips cerrados a Trades.
  - App accuracy (resumen) va a Results › Overview, y el detalle a Lab.
  - El glosario va a Help.
- **Ocultas bajo demanda:** Lab y las columnas Analyst por tabla.
- **Nuevas:**
  - Positions.
  - Results › Overview.
  - Data › Status.
  - Panel de detalle L2.
  - Next best action.
  - Diálogo "Review sell list…".
  - Chip de casa.

### Esquema visual
Barra lateral de 8 destinos más Lab opcional; barra superior de contexto; contenido en dos paneles (tabla + panel de detalle plegable de 360 px) en Buy, Sell y Market. Maquetas: `B · Main window`, `B · Today`, `B · Buy (Flips)`, `B · Sell`, y el conjunto completo de la alternativa recomendada (ver doc 15).

### Recorridos clave
- **J06 + J07:** Buy › Flips, seleccionar una fila y leer el panel L2 (why, need, back in, worst case, changes if). Pasa de 3–4 pantallas (Flips, Pro, ficha › Analysis) a 1 (estimación de recorrido, no medición).
- **J22 + J23:** Sell › Positions, filtrar por "Stuck" o "Target not selling". Hoy no existe (carencia funcional).
- **J20:** Results › Overview, que tiene una sola cifra por concepto. Hoy hay 3–4 páginas y 7 cifras.

### Valoración
- **Ventajas:**
  - Encaja con el modelo mental del ciclo.
  - Buy pasa de 6 vistas a 2.
  - Las cifras son únicas.
  - Las posiciones abiertas tienen un sitio propio.
  - El jugador deja de ver el laboratorio.
  - El panel L2 reduce las idas a la ficha.
- **Inconvenientes:**
  - Cambian 5 de los 8 atajos (Ctrl+4 a Ctrl+8) y Help pasa a F1.
  - Hay que reaprender dónde están Crafting, Watchlist y App accuracy.
  - Positions es una funcionalidad nueva que necesita datos (FIFO y estados) que hoy están repartidos, y depende de corregir ECO-04 (FIFO con sufijos desalineados) y de UX-045, que el PO no ha autorizado. Sin Positions, buena parte de la ventaja de B sobre A desaparece.
- **Riesgos:**
  - Que Positions muestre valores teóricos con demasiada autoridad (mitigación: etiquetas "Paper value" y avisos de soporte).
  - Regresiones en la navegación (`prefs.page`, `last_sub`).
- **Curva de aprendizaje:** media (1–2 sesiones), con un aviso de "What moved" en la primera apertura.
- **Esfuerzo relativo:** unas 2,5× las de A (unos 22–28 PRs S/M/L).
- **Compatibilidad:** alta. Las páginas existentes se reutilizan casi completas; `DESTINATIONS` se reescribe; hace falta una tabla de migración de `prefs.page`.
- **Mantenimiento:** mejor que hoy (una subpágina = una clase; crecimiento previsto para Retail y journal).

---

## Alternativa C: rediseño ambicioso (desde cero)

### Principios
1. **La app es un "cockpit" centrado en el ítem y en la acción**, no un conjunto de páginas.
2. **Tres modos de trabajo** en lugar de destinos:
   - **Now:** bandeja de acciones;
   - **Workbench:** una tabla maestra de todos los ítems con lentes;
   - **Book:** posiciones, P&L y capital.
3. **El panel del ítem** está siempre acoplado a la derecha (L1/L2/L3 en el mismo sitio), así que nunca se cambia de pantalla para ver un ítem.
4. **Una paleta de comandos** (Ctrl+K) para todo: ítems, acciones, ajustes y páginas.
5. **Una ventana compañera compacta** ("mini") para usar mientras se juega, siempre encima y opcional.
6. **El sistema** (datos, ajustes, laboratorio) queda fuera del recorrido diario, en un menú de engranaje.

### Árbol de navegación
```
Top bar: [Now | Workbench | Book | Insights]  [⌘K command palette]  [PvE Horde ▾]  [● Data 12 min · Data.lua 14:07]  [⚙ System ▾]
Now          Inbox de acciones (Fix · Sell · Buy · Watch · Setup), cada una con L1 y botón; filtro por personaje
Workbench    Tabla maestra de ítems + lentes guardadas:
             [Flips] [Sell] [Held back] [Craft] [Shuffle] [Watchlist] [Vendor] [Cross-AH] [All items]
             + panel de ítem acoplado (Decision · Why · Risk · Chart · Book · Analysis)
Book         Positions (abiertas) · Trades (cerradas) · Shopping list (= AF-Buy) · Sell queue · Purchases · Capital
Insights     Profit · Gold ledger · Reliability
⚙ System     Data status · Downloads · In-game scans · Addon sync · Log · Maintenance · Settings · Help · Lab
Mini window  (Ctrl+Shift+M) 380×520 always-on-top: data age, next 5 actions, sell-queue progress, /reload hint
```

### Cambios respecto a la versión actual
- **Combinadas:** Flips, Vendor, Between AH, Crafting, Shuffle, Watchlist, Market e In your bags pasan a ser **lentes** de una misma tabla maestra con columnas por lente.
- **Trasladadas:** todo; la navegación lateral desaparece.
- **Ocultas bajo demanda:** sistema, laboratorio y columnas Analyst.
- **Nuevas:**
  - tabla maestra con lentes guardadas;
  - panel de ítem acoplado;
  - paleta de comandos;
  - ventana mini;
  - Book con Positions y Capital.

### Valoración
- **Ventajas:**
  - El máximo de eficiencia para el experto: menos cambios de pantalla y el ítem siempre a mano.
  - Crece bien (nuevas lentes en vez de nuevas páginas).
  - Una sola tabla con una sola política de columnas.
- **Inconvenientes:**
  - Rompe todos los hábitos.
  - La tabla maestra con lentes de columnas muy distintas (crafting frente a flip) es difícil de hacer clara.
  - Para el usuario nuevo un modo "Workbench" es más abstracto que "Buy" o "Sell".
  - La ventana mini aporta poco, porque WoW suele ir a pantalla completa y el addon ya es la superficie dentro del juego (ver E §1.8).
- **Riesgos:**
  - Reescritura de la capa GUI (≈14k líneas) con regresiones en tablas, preferencias y atajos.
  - Durante meses habría dos interfaces que mantener.
  - El riesgo de introducir errores económicos al recomponer las columnas de decisión es alto.
- **Curva de aprendizaje:** alta.
- **Esfuerzo relativo:** unas 5–6× las de A (L en casi todo; meses).
- **Compatibilidad:** baja. Reutiliza los modelos de datos, pero no las páginas.
- **Mantenimiento:** bueno a largo plazo, muy caro en la transición.
- **Viabilidad en PySide6:**
  - Todo es posible: `QDockWidget` o `QSplitter`, `QSortFilterProxyModel` por lente, una paleta con `QCompleter` o un modelo propio, y la ventana mini con `Qt.WindowStaysOnTopHint`.
  - Lo caro no es Qt, sino el rediseño de las columnas por lente y las pruebas.

---

## Comparación con los mismos criterios

Las puntuaciones van de 1 a 5 (5 es mejor) y son juicio razonado del equipo de auditoría, no mediciones; las ha puesto el mismo equipo que diseñó B. Las estimaciones de clics y pantallas están en [03_RECORRIDOS.md](03_RECORRIDOS.md) y también son estimaciones.

**Corrección (revisión [19](19_REVISION_INDEPENDIENTE.md) §2.1).** La versión anterior publicaba 52 / 67 / 80 / 58. Era un error de suma: con los mismos pesos y notas, el total es **Actual 55, A 66, B 76, C 60** sobre 95 [Cálculo rehecho]. La tabla siguiente parte de esas notas y aplica dos cambios pedidos por la revisión:

1. El criterio de riesgo económico se puntúa **después** del suelo común (#150–#155 ya cubren lo idéntico para todas): mide solo el riesgo que añade o quita la propia interfaz. Antes era 1 / 4 / 5 / 4 sin justificar.
2. Se añade el criterio **"Encaje con las decisiones del PO (informe 45 §16)"**.

| Criterio | Peso | Actual | A | B | C |
|---|---|---|---|---|---|
| Responde rápido a "¿qué hago ahora?" (J02) | 3 | 2 | 3 | 4 | 5 |
| Riesgo de error económico que añade o quita la interfaz, **después** del suelo común | 3 | 2 | 3 | 4 | 3 |
| Encaje con las decisiones del PO (informe 45 §16) | 2 | 3 | 4 | 4 | 2 |
| Encaje con el modelo mental del ciclo de trading | 2 | 2 | 2 | 5 | 4 |
| Usuario nuevo (descubrimiento, curva) | 2 | 2 | 3 | 4 | 2 |
| Usuario experto (densidad, eficiencia) | 2 | 3 | 3 | 4 | 5 |
| Coste de cambio de hábitos (5 = bajo) | 1 | 5 | 5 | 3 | 1 |
| Esfuerzo (5 = bajo) | 2 | 5 | 4 | 3 | 1 |
| Riesgo de regresión (5 = bajo) | 2 | 5 | 4 | 3 | 1 |
| Viabilidad incremental en PySide6 | 1 | 5 | 5 | 4 | 2 |
| Mantenimiento y crecimiento futuro | 1 | 2 | 3 | 4 | 4 |
| **Total ponderado (máx. 105)** | | **64** | **71** | **81** | **61** |

(El total es la suma de peso × puntuación).

**Justificación de las dos filas nuevas o rehechas** [Juicio del equipo]:
- *Riesgo económico de la interfaz.* Actual 2: la ficha de Earthroot se contradice y hay 7–8 cifras de "lo ganado" ([Captura] `item_earthroot_0_sell`, `sell_bags`; UX-011, UX-021). A 3: columna Gain homogénea y Paper value, pero las cifras siguen repartidas. B 4: una cifra por concepto y panel L2 con Worst case; no llega a 5 porque Realised profit y Capital at work dependen de un FIFO con un error conocido (ECO-04). C 3: recomponer las columnas de decisión por lente es el riesgo que el propio documento señala.
- *Encaje con el PO.* Actual 3: Flips ya es la bandeja principal; con #150–#155 cumple las decisiones de fondo, pero no tiene sitio para "Add anyway", contadores por intención ni modos de cola. A 4: conserva Flips y Buy list. B 4: tras esta revisión conserva Flips como bandeja única y Today solo resume; pierde un punto porque Shopping list, contadores por intención (B2) y Positions (UX-045) dependen de trabajo de fase 2 no autorizado. C 2: "Now" y la lente Flips son dos bandejas de acciones, contra la decisión 2.

**Sensibilidad** [Cálculo]:

| Variante | Máx. | Actual | A | B | C | Ventaja de B sobre el segundo |
|---|---|---|---|---|---|---|
| Tabla original corregida | 95 | 55 | 66 | 76 | 60 | +10 sobre A |
| Tabla revisada (arriba) | 105 | 64 | 71 | 81 | 61 | +10 sobre A |
| Revisada sin el criterio de riesgo económico | 90 | 58 | 62 | 69 | 52 | +7 sobre A |
| Revisada con los 4 criterios de coste fusionados en uno (peso 2, media de las 4 notas) | 85 | 44 | 54 | 68,5 | 56,5 | +12 sobre C |
| Las dos cosas a la vez | 70 | 38 | 45 | 56,5 | 47,5 | +9 sobre C |
| Revisada con los ajustes del revisor (A "Modelo mental" 2→3; B "Usuario nuevo" 4→3) | 105 | 64 | 73 | 79 | 61 | +6 sobre A |

B queda primera en todas las variantes, pero con un margen de 6 a 12 puntos, no de 13. Fusionar los criterios de coste (que miden casi lo mismo) pone a C por delante de A. La rúbrica **no** basta por sí sola para descartar C ni A: el descarte de C se apoya en el riesgo de reescritura y en la decisión 2, y el de A en que no da sitio a posiciones ni a resultados únicos (que a su vez dependen de ECO-04 y UX-045).

## Recomendación

**Se recomienda la dirección de la alternativa B, implantada por fases y empezando por el suelo común (#150–#155) y los cambios de A que ya son parte de B.** La ventaja de B es real pero moderada (§ sensibilidad): las fases 3–4 deben esperar a datos de uso reales y a ECO-04, y se puede parar en A si Positions no se autoriza. Es decir, un híbrido A→B, al que se añaden de C solo dos piezas cuando B esté estable:

1. **El panel de detalle L2 acoplado** en Buy, Sell y Market. Es la idea de C con mejor relación valor/coste, y B ya la incluye.
2. **La paleta de comandos (Ctrl+K)**, como mejora de la búsqueda (UX-044), en una fase tardía.

**C no se recomienda como destino:**
- Su ganancia sobre B es sobre todo para el experto.
- Exige una reescritura con un riesgo económico real.
- Su bandeja "Now" y la lente Flips serían dos bandejas de acciones, contra la decisión 2 del PO.
- La ventana mini no se justifica (WoW a pantalla completa; el addon ya es la superficie dentro del juego).

**A sola no basta:**
- No resuelve la falta de posiciones ni de capital (UX-019).
- No resuelve la fragmentación de resultados (UX-011).
- No resuelve la saturación de Buy.

Justificación detallada y experiencia objetivo: [15_EXPERIENCIA_RECOMENDADA.md](15_EXPERIENCIA_RECOMENDADA.md). Objeciones del revisor independiente: [19](19_REVISION_INDEPENDIENTE.md).
