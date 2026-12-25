# 22. Preset de riesgo: inventario, coherencia económica y diálogo "preview changes"

**Fecha:** 20-12-2026. **Alcance:** solo diseño. No se ha modificado la app ni ningún valor económico.
**Decisión que aplica:** UX-PO-06: "Mantener el preset de riesgo existente. No modificar los parámetros económicos actuales como parte del rediseño UX. Cuando se seleccione un preset, mostrar qué parámetros cambia, sus valores anteriores y los nuevos, junto con una explicación del impacto. Permitir cancelar antes de guardar. Realiza un inventario de los parámetros afectados y comprueba su coherencia con las decisiones económicas más recientes."
**Fuentes:** `origin/main` en `e010d83` (incluye PR #148); informe 45 §6.2, §6.4, §16 en `origin/claude/project-thread-uqb3ln`; ramas de la fase 1 aún no fusionadas `origin/claude/integrity-{e0-harness,a1-sell-queue,b1-buy-list,a0-freshness,a2a-flip-resale,c1-list-sync,r1-live-check,r2-buy-expiry}`; prototipo v2 (`assets/data.js:193-203, 622-630`, `assets/screens-c.js:10-31, 39-40, 65`).

---

## 1. Dónde vive el preset

| Pieza | file:line (origin/main) | Qué hace |
|---|---|---|
| Definición | `downloader/auction_forever/riskpreset.py:13-21` | Nombres `careful` / `normal` / `bold` / `custom` y sus descripciones |
| Valores | `riskpreset.py:25-36` (`_MOVES`, `KEYS`) | 8 claves; Careful y Bold escritos aquí; **Normal = el `default` de `tuning.py`** (`riskpreset.py:41-42`) |
| Cálculo | `riskpreset.py:39-46` (`values`), `49-57` (`detect`), `60-68` (`table`) | `detect` devuelve `custom` si algún valor no coincide con ningún preset |
| Parámetros | `downloader/auction_forever/tuning.py:552-576, 639-641, 692-716` | `Param` de cada clave: etiqueta, defecto, rango y módulo de destino |
| Selector | `downloader/auction_forever/gui/settings_simple.py:124-141` (`_buy_box`), `132-140` (combo "Risk") | Settings › Simple › "Buying (flipping)" › Risk |
| Aplicación | `gui/settings_simple.py:186-191` (`_risk_picked`) | Escribe los 8 valores **al instante** en los editores de Advanced (`_write`, `settings_simple.py:170-184`), que quedan marcados como no guardados (`tab._mark()`) |
| Guardado | `gui/page_settings.py:51` (botón "Save settings"), `1087` (`save`) | Un único botón guarda **todo** el formulario (también otros cambios pendientes) |
| Detección y texto | `gui/settings_simple.py:222, 233-245` | Muestra el preset detectado o "Custom" y su descripción |
| Ayuda | `methodology.py:1171-1179` | Lista Careful / Normal / Bold por ajuste (usa `riskpreset.table()`) |
| Test | `downloader/tests/test_settings.py:91-103` (`test_risk_presets`) | Normal = defaults; Careful y Bold detectables y dentro de rango; Careful más prudente que Bold en z y Kelly |

**Comportamiento actual relevante para UX-PO-06:** al elegir un preset no se ve qué cambia; los valores se escriben en los editores y solo se guardan con "Save settings". Es decir, hoy ya se puede "cancelar" (no guardando, o con "Reset to recommended" por pestaña), pero sin saberlo y mezclado con cualquier otro cambio pendiente del formulario.

---

## 2. Inventario de parámetros que mueve el preset

Valores leídos de `riskpreset.py:25-35` y `tuning.py`; formato tal como lo muestra la app (`riskpreset.table()`, comprobado ejecutándolo). **Normal es el valor por defecto actual de cada parámetro.**

| # | Clave | Etiqueta en la app (`tuning.py`) | Rango | Defecto actual = Normal | Careful | Bold | Dónde actúa | Qué hace más permisivo |
|---|---|---|---|---|---|---|---|---|
| 1 | `flip_z` | Cheaper than fair value by (z) | 0,5–6 | **3** | 3,5 | 2,5 | `flipping.Z_MIN` (`tuning.py:552`) → `flip_ok` | Bajar: más artículos cuentan como "deal" |
| 2 | `flip_min_roi` | Minimum return | 0–500 % | **10 %** | 20 % | 5 % | `flipping.MIN_ROI` (`tuning.py:555`) → `flip_ok` | Bajar |
| 3 | `flip_fdr` | False flips allowed (share) | 0–50 % | **10 %** | 5 % | 20 % | `flipping.FDR` (`tuning.py:639`) → test Benjamini-Hochberg → `flip_ok` | Subir |
| 4 | `flip_kelly` | Kelly fraction | 5–100 % | **25 %** | 15 % | 40 % | `flipping.KELLY_FRACTION` (`tuning.py:572`) → `flip_units` (solo con capital > 0) | Subir: lotes mayores |
| 5 | `flip_item_share` | At most per item (share of capital) | 1–100 % | **25 %** | 15 % | 40 % | `flipping.MAX_ITEM_SHARE` (`tuning.py:575`) → tope por artículo (solo con capital > 0) | Subir |
| 6 | `flip_demand_share` | Buy at most (share of a day) | 1–300 % | **30 %** | 20 % | 50 % | `flipping.DEMAND_SHARE` (`tuning.py:566`) → `flip_units` | Subir |
| 7 | `budget_min_prob` | Budget picker: chance to sell at least | 0–100 % | **50 %** | 70 % | 35 % | `flipbudget.MIN_PROB` (`tuning.py:692`); solo el selector de presupuesto de Buy › Flips | Bajar |
| 8 | `budget_risk_weight` | Budget picker: weight of the bad case | 0–5 | **0,5** | 1 | 0,25 | `flipbudget.RISK_WEIGHT` (`tuning.py:714`); solo el selector de presupuesto | Bajar |

**Parámetros que el preset NO toca** (comprobado: no están en `_MOVES` en main ni en ninguna rama de la fase 1; ninguna rama modifica `riskpreset.py`):

| Clave | Etiqueta | Valor | Origen |
|---|---|---|---|
| `flip_auto_buy_list` | Send every clear flip to the Buy tab → "Send clear flips to the Buy tab by themselves" (B1) | main: **True**; fase 1 (B1): **False** y migración a False | `tuning.py:590` / rama B1 |
| `flip_auto_budget` | Automatic flips: budget | **0** (= no se envía ningún flip automático) | nuevo en B1 |
| `flip_auto_max_age` | Automatic flips: market data at most | **6 h** | nuevo en B1 |
| `AUTO_GRADES` | (constante, no ajustable) | **("A",)** — confianza A únicamente | `buylist.py:50` en B1 |
| `flip_support` | Resale price must have sold recently (PR #148) | **True** | `tuning.py:643` |
| `flip_support_max_age` | Recent support: data out of date after | **6 h** | `tuning.py:665` |
| `flip_target_max_age` | Original flip target: evidence valid for | **6 h** | nuevo en A2a |
| `flip_exclude_days` | Removed from the buy list: keep its flip away for | **0** (hasta que lo vuelvas a añadir) | nuevo en B1 |
| `flip_budget` (prefs) | Budget (Settings › Simple; exportado como `budget` a Data.lua) | **0** | `prefs.py:30`, `broker_export.py:347-348, 693-699` |
| `flip_capital`, `flip_capital_auto` | Capital for flipping / Capital 0 = my gold and holdings | 0 / True | `tuning.py:569, 600` |

---

## 3. Coherencia con las decisiones económicas recientes (informe 45 §16 y fase 1)

### 3.1 Comprobación punto por punto

| Decisión cerrada | ¿Algún preset la reabre o la afloja directamente? | Resultado |
|---|---|---|
| Flips automáticos desactivados por defecto, también en instalaciones existentes (§16.1 #2, B1) | Ningún preset escribe `flip_auto_buy_list` | **Sin conflicto directo** |
| Presupuesto de flips automáticos 0 (B1 `flip_auto_budget`) y presupuesto del selector 0 (`flip_budget`) | Ningún preset escribe presupuestos ni capital | **Sin conflicto directo** |
| Antigüedad máxima 6 h (§16.1 #5; `flip_auto_max_age`, `flip_support_max_age`, `flip_target_max_age`) | No los toca | **Sin conflicto** |
| Solo confianza A para lo automático (§16.1 #2) | Constante fija en B1; no la toca | **Sin conflicto** |
| Soporte reciente de PR #148 (§16.1 #2, #7) | No toca `flip_support` ni su ventana | **Sin conflicto** |
| Un flip automático nunca amplía un límite manual (§16.1 #10) | Independiente de los valores del preset | **Sin conflicto** |
| Lo bloqueado por PR #148 no reaparece como recomendación positiva (§16.1 #7) | El bloqueo de soporte es independiente de z/ROI/FDR | **Sin conflicto** |

### 3.2 Conflictos indirectos (se señalan explícitamente)

**CONFLICTO 1 — En `origin/main` hoy, Bold amplía lo que se envía solo al addon.** En main `flip_auto_buy_list` sigue en **True** (`tuning.py:590`, `flipping.AUTO_BUY_LIST = True`) y `broker_export.shopping` exporta **todo** flip con `flip_ok = 1` de **todos los mercados**, sin filtro de confianza ni de antigüedad (`broker_export.py:261-270`), con `units = flip_units`. Bold baja `flip_z` (3 → 2,5), `flip_min_roi` (10 → 5 %) y sube `flip_fdr` (10 → 20 %), es decir, **más filas con `flip_ok = 1`**, y sube `flip_demand_share` (30 → 50 %), `flip_kelly` y `flip_item_share`, es decir, **más unidades por fila**. Hasta que B1 se fusione, elegir Bold afloja justamente lo que §16.1 #2 cierra. No es un defecto del preset sino del orden de despliegue. **Condición:** el diálogo de este documento (y cualquier rediseño de Settings que haga el preset más visible) **depende de B1** y no se publica antes que él.

**CONFLICTO 2 — Con B1, si el jugador reactiva los flips automáticos, Bold sigue ampliando el conjunto enviado.** B1 envía solo lo que cumple a la vez confianza A, soporte reciente, datos ≤ 6 h, presupuesto > 0 y sin exclusión, **y `flip_ok = 1`** (`buylist.py:115-160` en la rama B1). `flip_ok` depende de z, ROI y FDR, que Bold relaja; y la cantidad sale de `flip_units`, que Bold agranda (acotada por `flip_auto_budget`). Las garantías de §16.1 #2 siguen intactas, pero el **filtro económico previo** es más laxo. Es coherente con "mantener el preset" y no reabre nada por defecto (OFF y presupuesto 0), pero el PO debe saberlo. **Propuesta UX sin tocar valores:** cuando los flips automáticos estén ON, el diálogo añade una línea de impacto específica (§4.3) y, en la vista B1 "Prepared for addon", el número de flips automáticos que añade el cambio.

**Observación 3 — FDR y flips aceptados (fase 2, B2).** §6.4 propone exportar un flip aceptado con `warn` cuando hoy deja de pasar por FDR. Con Bold (FDR 20 %) habrá menos avisos de ese tipo. No es conflicto con una decisión tomada (B2 no está autorizada), pero se anota para cuando se diseñe B2.

**Observación 4 — el prototipo v2 describe mal dos parámetros.** No afecta a la app, pero debe corregirse antes de usar el prototipo en las pruebas del PO (doc 24):
- `assets/data.js:201` etiqueta `flip_item_share` como "share of **budget**"; en la app es "share of **capital**" (`tuning.py:575`, `flipping.py:343-346`).
- `assets/data.js:202` y `screens-c.js:65` presentan `budget_min_prob` como un control que **retiene** flips ("chance < 50 %"); en la app solo actúa en el **selector de presupuesto** (`flipbudget.py:134`), no en `flip_ok`. La etiqueta debe ser la de la app: "Budget picker: chance to sell at least".
- `assets/data.js:200` "Minimum return after cut": la app dice "Minimum return" (la definición sí es tras la comisión; se puede mantener la aclaración en la ayuda, no en la etiqueta).

### 3.3 Conclusión

Ningún valor de Careful, Normal o Bold reactiva los flips automáticos, sube un presupuesto, alarga la antigüedad de 6 h, admite confianza distinta de A ni desactiva el soporte de PR #148. **Bold sí relaja el filtro `flip_ok` y el tamaño de los lotes**; en main esto afecta a lo que se envía automáticamente (Conflicto 1, se resuelve con B1) y, con B1, solo si el jugador reactiva los flips automáticos con presupuesto > 0 (Conflicto 2). No se propone cambiar ningún valor (UX-PO-06); se propone hacerlo visible.

---

## 4. Diálogo "Change risk preset" (preview changes)

### 4.1 Disparo y flujo

1. Settings › Essentials (hoy Simple) › Risk: elegir Careful, Normal o Bold **no escribe nada**; abre el diálogo.
2. El diálogo compara los **valores guardados** (no los editores sin guardar) con los del preset elegido.
3. `Cancel` (o Esc, o cerrar la ventana): el combo vuelve al valor anterior; nada cambia.
4. `Apply Careful` / `Apply Normal` / `Apply Bold` (primario): escribe **solo las 8 claves** y las **guarda en ese momento** (`config.json`), sin arrastrar otros cambios pendientes del formulario. Marca `opportunities` como sucio para recalcular y, con C1, programa el envío a Data.lua como cualquier otro ajuste.
5. Confirmación no modal: "Risk preset saved: Bold. Flips are recalculated at the next statistics run." (texto según cuándo se recalcula realmente).
6. Si se elige el preset ya activo, no se abre nada.
7. Desde Custom: el diálogo lista también los valores Custom que se perderán ("Your own values on the Flipping tab will be replaced").

Si en el formulario hay otros cambios sin guardar, el diálogo lo dice en una línea ("Other unsaved changes on this page stay unsaved") y no los toca.

### 4.2 Contenido

Título: `Change risk preset: Normal → Bold`

Bloque 1, `8 settings change` (tabla; filas sin cambio atenuadas con "same"):

| Setting | Now (Normal) | | Bold | What it means |
|---|---|---|---|---|
| Cheaper than fair value by (z) | 3 | → | **2.5** | A smaller discount is enough to call it a deal |
| Minimum return | 10 % | → | **5 %** | Flips that earn less after the cut are accepted |
| False flips allowed (share) | 10 % | → | **20 %** | More flips that only look cheap by chance pass the test |
| Kelly fraction | 25 % | → | **40 %** | Bigger stakes when there is an edge (only with a capital) |
| At most per item (share of capital) | 25 % | → | **40 %** | More of your capital in one item |
| Buy at most (share of a day) | 30 % | → | **50 %** | Bigger lots compared with what sells in a day |
| Budget picker: chance to sell at least | 50 % | → | **35 %** | The budget picker takes less likely sales |
| Budget picker: weight of the bad case | 0.5 | → | **0.25** | The budget picker cares less about the worst case |

Etiquetas: las de `tuning.py` (una sola fuente). La columna "What it means" sale de un texto por clave y dirección (más estricto / más permisivo), no escrito a mano por preset.

Bloque 2, `Impact on today's flips (same data, recalculated)` — calculado con el último cálculo de estadísticas y los dos juegos de valores, como hace el prototipo (`data.js:623-630`):
- `Offered flips: 3 → 5 · newly offered: …` / `no longer offered: …`
- `Units to buy: 580 → 940`
- `Cost if all bought: … → …`
- `Expected result (est.): … → …`
- `Flips you already accepted: re-checked at the next export · <names> would be held back` (con Careful).
- Si el recálculo no es posible al momento (datos viejos, cálculo en curso): `Impact on today's flips: not available now (statistics are being prepared / market data is older than 6 h). The settings above still apply at the next run.` **Nunca** una cifra inventada.

Bloque 3, `Not changed by the preset` (siempre visible, una línea por punto):
- `Automatic flips: Off` / `On · budget 2,000g · data at most 6 h · confidence A only · recent support required`
- `Budget (Buy, Flips): 0`
- Si los flips automáticos están **On** y el preset es más permisivo (Conflicto 2): línea de aviso `Automatic flips are on: with Bold, more flips pass the checks and lots are bigger, up to your automatic flips budget (2,000g).` Con Careful: `…fewer flips pass and lots are smaller.`

Bloque 4, descripción del preset (`riskpreset.DESCRIPTIONS`).

Botones: `Cancel` (izquierda, por defecto con Esc) · `Apply Bold` (primario). El botón primario **no** es el botón por defecto de Enter, para que Enter no aplique sin leer (la regla de la app para acciones que cambian decisiones económicas).

### 4.3 Reglas

- El diálogo **nunca** cambia valores distintos de las 8 claves de `riskpreset.KEYS`.
- Los valores mostrados en "Now" son los guardados; si difieren de los editores, gana lo guardado y se avisa.
- El cálculo de impacto se hace en segundo plano; el diálogo se abre al instante con el bloque 1 y el bloque 2 en "Calculating…"; `Apply` está activo desde el principio (el impacto informa, no bloquea).
- Las mismas reglas valen para "Reset to recommended" de la pestaña Flipping de Advanced cuando cambia alguna de las 8 claves (mismo diálogo con destino "Normal").
- Registro: cada `Apply` se apunta en el Log ("Risk preset: Normal → Bold, 8 settings saved"). En el registro de uso (doc 23) solo `preset_apply` / `preset_cancel`, sin valores.

---

## 5. Pruebas

Automáticas (sin tocar valores):
1. `test_risk_presets` (existente) se mantiene sin cambios: Normal = defaults, Careful y Bold sin variación. Añadir una **fotografía** de `_MOVES` y de los defaults de las 8 claves: el test falla si cambian, con el mensaje "economic parameter changed: needs a PO decision (UX-PO-06)".
2. `riskpreset.KEYS` no contiene `flip_auto_buy_list`, `flip_auto_budget`, `flip_auto_max_age`, `flip_support`, `flip_support_max_age`, `flip_target_max_age`, `flip_exclude_days`, `flip_capital`, `flip_capital_auto` ni ninguna clave de presupuesto. Lista negra explícita en el test.
3. Elegir un preset en la GUI no escribe ni guarda nada hasta `Apply`; `Cancel` deja `config.json` byte a byte igual y el combo en el valor anterior.
4. `Apply` guarda solo las 8 claves; otro cambio pendiente del formulario sigue pendiente y sin guardar.
5. El diálogo lista exactamente las claves cuyo valor cambia (y "same" para el resto); con valores Custom, lista las 8.
6. Impacto: con una base ficticia (`make_fake_db.py` de la auditoría) y escenarios fijos, Careful → menos o igual flips ofrecidos que Normal, y Bold → más o igual (propiedad monótona sobre z, ROI y FDR). Si no hay estadísticas o tienen más de 6 h, se muestra "not available now", no cifras.
7. Con B1: flips automáticos OFF → no aparece la línea de aviso; ON + Bold → aparece; el presupuesto automático y la antigüedad se muestran con su valor real.
8. Dependencia de despliegue: un test de integración en la rama del diálogo comprueba que `tuning.BY_KEY["flip_auto_buy_list"].default is False` (es decir, que B1 está debajo).

Manuales: recorrido R7 del doc 24 (cambiar preset, leer el impacto, cancelar; luego aplicar y volver a Normal).
