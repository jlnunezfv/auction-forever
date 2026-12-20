# B2a: contadores por intención, exclusiones y gasto acumulado. Diseño (no autorizado para implementación)

Fecha: 20-12-2026. Sustituye a las secciones 1.1, 2.1 y 2.2 de `FASE2_DISENO.md` en lo que toca a B2a. Base de código leída: la cima de la pila de la fase 1, `claude/integrity-r2-buy-expiry` (`e64b9a1`, worktree `/home/user/wt/r2`), que contiene `origin/main` (`e010d83`). Simulación de presupuesto: `sim_b2a_budget.py` (salida en `sim_b2a_budget.out`).

## 0. Orden nuevo del PO y alcance de B2a

| Orden | PR | Contenido | Depende de |
|---|---|---|---|
| 1 | **ECO-01** | Contabilidad (libro de lotes, coste conocido o desconocido) | main |
| 2 | **B2a** | Contadores por intención, exclusiones visibles, gasto acumulado de flips automáticos, identidad de compras y reconciliación | Fase 1 fusionada (o la cima de la pila, §8) |
| 3 | **A3** | Identidad estable de la Sell queue y atribución de publicaciones | A1 |
| 4 | **B2b** | Capital comprometido (posiciones abiertas, compras pendientes, coste desconocido) | **ECO-01** y B2a |
| 5 | **A2b** | Modos Live, Minimum y Manual de la cola, "Use my price" y Journal ampliado | A3 |
| 6 | **A4** | Taxonomía de antigüedades | A0 |
| 7 | **D** | Procedencia y estados de sincronización | C1 |
| 8 | **E1** | Aceptación de punta a punta | todo lo anterior |
| 9 | **Positions** | Investment Monitoring | ECO-01, B2b |

**Los flips automáticos siguen bloqueados hasta que B2a y B2b estén fusionados y aceptados en el juego** (R-03). B2a no cambia el valor por defecto de B1 (desactivado) ni ningún algoritmo de precio o estadística.

**B2a contiene:** (1) la identidad de cada compra (`buyId`) y su confirmación por la app (acuse de recibo); (2) contadores por intención que no se reinician al editar, al cambiar el origen ni cuando un flip sale de la lista y vuelve; (3) la migración de los contadores actuales; (4) la pantalla "Exclusions" (sin cambios respecto a `FASE2_DISENO.md` §2.2); (5) el límite "Automatic flips: spend per period" aplicado en el juego, que deja de depender de la hora de exportación. **El capital comprometido queda en B2b.**

## 1. Estado actual verificado (cima de la pila)

| Estructura | Dónde | Contenido real |
|---|---|---|
| `PriceBrokerForeverDB` | `.toc`: `## SavedVariables` | **Por cuenta de WoW y máquina**, compartido por todos los personajes. WoW lo escribe solo en `/reload`, al cerrar sesión o al salir. Si el juego se cuelga, no se escribe |
| `db.buyLog[]` | `Buy.lua:793-809` (`Buy.Log`) | `{ at, itemID, suffix, name, quantity, unitPrice, resell, source, market, realm, character }`. **Sin id.** Máximo `Buy.MAX_LOG = 500` (`Buy.lua:28`). Al pasar de 500 se borra la fila más antigua (`Buy.lua:804`), **se haya importado o no** |
| `at` de una compra | `Buy.lua:798` | `time()` al registrar la fila. Si el jugador resuelve a mano una compra UNKNOWN (`Buy.Resolve`, `Buy.lua:709-710`), `at` es la hora de la respuesta, no la de la compra |
| `db.buyCount[key]` | `Buy.lua:910-928` (`Buy.Counter`) | `{ since, n, seeded, at }`. `key = "market:itemID:suffix:source"` (`FirstSeenKey`, `Buy.lua:816-818`) |
| `since` | `Buy.lua:854-870` (`Buy.Since`) | `e.since` (crafting) o `e.added` (tu lista) o `db.buyFirstSeen[key]` (flips). **Si cambia `since`, el contador se crea de nuevo** (`Buy.lua:922-925`), sembrado desde `buyLog` con las compras posteriores a `since` (`Buy.Logged`, `Buy.lua:896-906`) |
| `n` | `Buy.lua:616`, `1222`, `1319`, `712-715` | Se suma en **Confirm** (incluye compras en curso y UNKNOWN). Se resta solo si el juego dice que falló, o con `/pbf buy failed` (y solo si `c.since == o.since`) |
| `db.buyFirstSeen[key]` | `Buy.lua:822-850` (`Buy.PruneFirstSeen`) | Se borra una vez por sesión si la entrada no está en la lista de la app. Por eso **un flip que sale y vuelve empieza de 0** (E0:D-flipback) |
| Borrado de contadores | `Buy.lua:839-843` | 30 días (`COUNT_KEEP_DAYS`) después de salir de la lista |
| Migración 2.4.1 | `Buy.lua:1338-1361` (`Buy.Migrate`) | Una vez: si no existía `buyCount`, fija el `firstSeen` de los flips en su compra más antigua del log |
| `db.buyOpen`, `db.buyOpenSeq` | `Buy.lua:646-652` (`Buy.Open`) | La compra abierta, con `seq` incremental. El comentario de `Buy.lua:676-679` dice "por personaje", pero el contador vive en la BD de la cuenta: es **por cuenta y máquina** |
| `db.dj.install` | `Journal.lua:359-365` | Id aleatorio de la instalación, ya persistido. El Journal identifica registros como `<install>:<session>:<seq>` |
| Acuse del Journal | `Journal.lua:399-419`, `broker_export.py:409, 645` | La app exporta `journalAck[install][session] = "1-57,59"` **después de un commit durable**. Una BD restaurada solo acusa de menos. **Las compras no pasan por el Journal** |
| Importación de compras | `ownresults.py:479-503` | `INSERT OR IGNORE INTO my_buys` con la clave natural única `(region, character, bought_at, item_id, quantity, unit_price, source)` (`schema.py:1261-1262`). Detecta huecos del log lleno (`log_gaps`, `ownresults.py:421-445`), pero no los guarda |
| Edición de una entrada manual | `market.py:786-789` | `INSERT OR REPLACE ... added_at = time.time()`: **editar crea un `added` nuevo** y el addon reinicia el contador (E0:D-resave) |
| Presupuesto en el juego | `Buy.lua:991-1016`, `BuyUI.lua:276-278` | Solo informativo ("Not checked, for information"): compras de `buyLog` desde la medianoche local, de cualquier origen |
| Presupuesto en la app | `buylist.py:189-205` | `AUTO_BUDGET`: coste máximo de los flips automáticos presentes **a la vez** en una exportación |

## 2. Identidad de las compras y acuse de recibo (base de A y B)

1. **`buyId = "<install>:<bseq>"`.** `install` es `db.dj.install` (o el mismo generador si el Journal nunca se inició). `bseq` es el `db.buyOpenSeq` que `Buy.Open` ya incrementa en Confirm. El id existe **antes** de que el juego conteste, así que una compra en curso, UNKNOWN o resuelta a mano conserva el mismo id.
2. **Fila de `buyLog` nueva:** `{ id, at = hora de Confirm (sentAt), resolvedAt?, intentId, ik, quantity, unitPrice, total, source, auto = true|nil, market, character, ... }`. `Buy.Resolve("bought")` registra la compra con el `id` y el `at` de `buyOpen`, no con `time()`.
3. **App:** `my_buys` gana `buy_uid TEXT`, `intent_id TEXT`, `sent_at INTEGER` y `auto INTEGER`. Índice único `(region, buy_uid)` cuando `buy_uid` no es NULL. La clave natural actual pasa a ser un índice único **parcial** `WHERE buy_uid IS NULL`, solo para las filas antiguas: dos compras nuevas idénticas en el mismo segundo ya no se confunden.
4. **Acuse `buyAck = { [install] = "1-57,59" }`** en Data.lua, con el mismo formato y las mismas reglas que `journalAck`: solo ids guardados tras un commit durable y nunca un id con contenido en conflicto. Una BD restaurada acusa de menos, nunca de más.
5. **Recorte de `buyLog`:** una fila con `id` **no se borra mientras no esté acusada** (la misma regla que el Journal: "never an unimported record removed"). Se borran primero las filas acusadas más antiguas que la ventana más larga en uso (gasto e intención automática). Si hay más de `BUY_LOG_HARD = 2000` filas sin acusar, el addon sigue registrando, pero marca `db.buyLogPressure` y **bloquea las compras automáticas** hasta que la app las importe. Las compras manuales no se bloquean.
6. **Retroceso del acuse:** el addon guarda el máximo acusado visto por install (`db.buyAckSeen`). Si un Data.lua nuevo acusa menos (por ejemplo, la app restauró una copia de su BD) y faltan filas locales que ya se habían recortado, el estado no es fiable: se bloquean las compras automáticas y la app pide reimportar.

## 3. Corrección A: contadores por intención y migración

### 3.1 Intención y clave
- **Clave de intención `IK = market:itemID:suffix:intent`**, con `intent ∈ { resale, craft }`. `list` y `flip` → `resale`; `craft` → `craft`.
- **Época de la intención `intentId`:** la asigna la app (UUID) en una tabla nueva `buy_intents(region, market, item_id, suffix, intent, intent_id, opened_at, closed_at, authorised_units, base_units, base_status, origin)` y la exporta en cada entrada de `shopping`.
- **No cambian `intentId`:** editar el precio o las unidades, volver a guardar, cambiar el origen (manual ↔ flip), que el flip salga de la lista y vuelva, recalcular, exportar, `/reload` ni cambiar de personaje.
- **Cierran la intención:** quitar la entrada de la lista (que además crea la exclusión de B1) o que una intención automática pase `AUTO_INTENT_DAYS` días sin aparecer en ninguna exportación (pregunta abierta Q2).
- **Abre una intención nueva:** volver a añadir el objeto **después** de cerrarlo. Es una acción explícita, y el diálogo muestra "Bought N under the previous target (date)". Ampliar unidades **no** abre una intención nueva.
- **Unidades:** `units` es el **total autorizado de la intención**, no lo que queda. `remaining = max(0, units − consumed)`. Pasar de 100 a 200 con 100 compradas deja **exactamente 100**. Bajar de 200 a 50 con 100 compradas deja 0, nunca un valor negativo.
- **Flips automáticos:** `authorised` se fija al abrir la intención, con las unidades recomendadas en ese momento. Una recomendación posterior mayor **no** amplía la autorización: se muestra como "potential additional" (decisión 10). Lo que queda en automático es `min(authorised − consumed, unidades recomendadas ahora)`.
- **Crafting:** mantiene en B2a su semántica actual (`since` = último cambio de la lista de crafteo, unidades recalculadas por la app). Solo cambia la clave a la de intención `craft`. Pregunta abierta Q3.

### 3.2 Cálculo de lo consumido después de B2a

```
consumed(IK) = base(IK)                                   -- lo migrado, congelado (§3.3)
             + |{ compras con id de intentId acusadas por la app }|   -- app.bought
             + Σ filas locales de buyLog con id de intentId NO acusadas
             + compra abierta (en curso o UNKNOWN) de IK
```

- La app exporta por entrada `bought` (unidades de las compras **con id** de esa intención que figuran en el `buyAck` del mismo fichero) y `base`.
- El addon suma solo las filas locales que **no** están en `buyAck`. Así una compra cuenta una sola vez, esté en la app, en el addon o en los dos.
- La app incluye además las compras de **otras instalaciones** (otro PC u otra cuenta de WoW) que ya importó.

### 3.3 Migración de los contadores existentes (sin reconstruir la historia desde `buyLog`)
`buyLog` solo guarda 500 filas: no sirve para reconstruir la historia completa. La migración **conserva y traslada** los contadores actuales.

1. **Instantánea:** al primer arranque de B2a, si no existe `db.intentCount`, se copia `db.buyCount` a `db.buyCountV1` (solo lectura). `buyCount` **no se borra**: una versión anterior del addon sigue funcionando si se hace un downgrade.
2. **Marca de agua:** `db.buyMigratedSeq = db.buyOpenSeq`. Las filas de `buyLog` sin `id` son **legado** y el contador nuevo no las vuelve a contar nunca.
3. **Base por intención, solo con los contadores legados:** `legacy(IK) = Σ c.n` de los contadores `market:item:suffix:list` y `market:item:suffix:flip` (para `resale`). **No se suma `buyLog`**: `c.n` ya incluye las filas que se sembraron desde `buyLog` y todas las confirmaciones posteriores. Los contadores de `list` y de `flip` son disjuntos, porque cada compra se cuenta en la entrada desde la que se hizo. Por eso sumarlos no cuenta nada dos veces.
4. **Contraste con la historia de la app (sin sumarla):** el addon escribe `legacy(IK)` y el `since` más antiguo (`T0`) en las SavedVariables. La app calcula `hist(IK, T0)`, las unidades de `my_buys` (legado incluido) con ese mercado, objeto, sufijo y `buy_for ∈ {list, flip}` desde `T0`. Entonces `base = max(legacy, hist)`. **Es un máximo, no una suma**, así que no hay doble cuenta entre `buyLog` y `buyCount`. El máximo es el lado seguro: cubre lo que `c.n` perdió (compras recortadas del log antes de sembrar, otras instalaciones) y lo que la app no vio (compras en curso o UNKNOWN que `c.n` ya contaba).
5. **Estado `base_status`:**
   - **`exact`:** `legacy == hist + abierta`.
   - **`estimated_high`:** los valores difieren y se usa el mayor. Se permite comprar, con el detalle visible en la app.
   - **`unknown`:** no hay contador legado y la app no puede garantizar su historia desde `T0`. Eso ocurre si no hay importaciones que cubran `T0` o si `log_gaps` detectó un hueco que se solapa con `[T0, ahora]`; desde B2a los huecos se guardan en `buy_log_gaps`.
6. **Qué se bloquea con `unknown` (solo la parte automática afectada):**
   - El **flip automático de esa IK** no se envía (app) y no se compra (addon). Motivo visible: "Bought count unknown since <T0>: automatic purchase off for this item".
   - La **entrada manual** de esa IK sigue disponible con el aviso "Count may be incomplete (purchases before <fecha> not recorded)", porque es una decisión tuya delante de la pantalla.
   - Se desbloquea con una acción explícita en la app, "Set already bought: N" (queda registrada en `buy_intents.base_status = 'user'`), o cuando se cierra la intención.
   - **Por qué solo la parte automática:** sin saber cuánto se consumió, una compra automática podría superar la autorización sin que nadie la vea. Una compra manual la ves y la confirmas tú.
7. **Límite conocido de la migración:** antes de B2a, editar una entrada reiniciaba `since` (E0:D-resave), así que las compras anteriores a la última edición no están en `c.n`. Tampoco se puede distinguir, en datos antiguos, una edición de "quitar y volver a añadir". La migración **no amplía la ventana hacia atrás** más allá de `T0`. La app muestra "Counted since <T0>" y, si `my_buys` tiene compras de esa IK anteriores a `T0`, enseña el total como información con el botón "Include them". Ese botón es una decisión explícita y cambia `base`.
8. **Compra abierta durante la migración:** `buyOpen.key` (clave antigua) se traduce a `ik` e `intentId`. `Buy.Resolve("failed")` resta de la intención nueva, y deja de comprobar `c.since == o.since`.

## 4. Corrección B: presupuesto a través de exportación e importación

### 4.1 Veredicto del caso 20g / 15g con la propuesta actual (`spentAtExport` + compras de `buyLog` con `at > exportAt`)

| t | Hecho | Estado |
|---|---|---|
| t0 | La app exporta E1: `cap = 20g`, `spentAtExport = 0`, `exportAt = t0`. `/reload` | El addon carga E1 |
| t1 | El jugador compra 15g de flips automáticos | `buyLog` **en memoria**: fila con `at = t1`. Nada en disco: WoW no escribe hasta el `/reload` |
| t2 | La app exporta E2. No puede importar la compra porque no está en disco | E2: `spentAtExport = 0`, `exportAt = t2 > t1` |
| t3 | `/reload` | WoW escribe la compra en disco **y** el addon carga E2 |
| t3+ | El addon calcula `0 + Σ{at > t2}` | La compra tiene `at = t1 < t2`: **no cuenta. Restante = 20g** |

**Veredicto: sí, los 15g desaparecen.** No están en `spentAtExport`, porque la app no los había importado, y quedan antes de `exportAt`. Se podrían gastar 35g con un límite de 20g. Pasa lo mismo con varias exportaciones seguidas sin importar (caso 4a de la simulación: restante 20g, cuando deberían quedar 10g). Esa ventana dura hasta que la app importe después del `/reload` y vuelva a exportar, cosa que puede no ocurrir si el jugador sigue comprando.

La causa es que `exportAt` es la hora de la **app** y la compra es un hecho del **juego** que la app aún no conoce. Ninguna hora separa "lo que la app sabe" de "lo que no sabe". Solo lo separa la **identidad de cada compra**.

### 4.2 Diseño: unión por id sobre el último estado confirmado

- **Exportación** (`autoSpend`):
  ```
  autoSpend = { cap, windowH, buys = { { id, at, total }, ... }, ackAt }
  ```
  `buys` contiene las compras automáticas guardadas por la app (de **todas** las instalaciones) con `at ≥ ahora − windowH − margen`. `buyAck` es el acuse del §2.
- **Addon, en Ask price y en Confirm de una entrada automática:**
  ```
  U = app.autoSpend.buys  ∪por id  { filas locales de buyLog con auto = true }  ∪  compra abierta (si es automática)
  spent(now) = Σ total de U con at ≥ now − windowH
  si spent(now) + p.total > cap  → rechazar ("Automatic flips: Xg of Yg spent in the last 24 h")
  ```
  La unión por id hace que una compra que está en la app y en el addon cuente una vez. Una compra que solo está en el addon cuenta igual, con independencia de la hora de exportación. La ventana se desliza con el reloj del juego, porque cada compra lleva su `at`.
- **Confirmación:** la app solo da por confirmadas las compras guardadas con commit. El addon da por confirmadas las suyas, las acusadas o no. Una compra UNKNOWN cuenta como gastada por el total de la cotización hasta que se resuelve: si falla, sale de `U`; si se compró, entra en `buyLog` con el mismo id y no se cuenta dos veces.
- **La app al exportar:** los flips automáticos que envía caben en `min(límite por exportación, cap − gasto conocido por la app)`. Es solo una cota superior: **quien aplica el límite es el addon**. La app muestra "known to the app: Xg; the game may have spent more since the last /reload".
- **Restante 0 (no se compra nada automático)** si: falta `autoSpend` (app antigua); `db.buyLogPressure`; hay retroceso del acuse (§2.6); el reloj del juego va por detrás de la compra más reciente en más de 5 min; o falta `install`.
- **Simulación** (`sim_b2a_budget.py`), restante de 20g:

  | Caso | `exportAt` | B2a | Correcto |
  |---|---|---|---|
  | 1. 20g/15g, exporta sin importar, `/reload` | **20g** | 5g | 5g |
  | 2. Compra importada antes de exportar | 5g | 5g | 5g |
  | 3. Compra después de exportar, sin `/reload` | 5g | 5g | 5g |
  | 4a. Varias exportaciones sin importar | **20g** | 10g | 10g |
  | 4b. Lo mismo tras la importación tardía | 10g | 10g | 10g |
  | 5. Compra UNKNOWN | 5g | 5g | 5g |
  | 6. UNKNOWN resuelta como fallida | 20g | 20g | 20g |
  | 7. Importada dos veces y exportada dos veces | 5g | 5g | 5g |

### 4.3 Límite que ningún diseño cubre: el juego se cuelga antes de escribir
Si WoW se cuelga, `buyLog`, `buyOpen` y el libro de oro no llegan al disco: ni el addon ni la app saben que hubo una compra. Mitigación propuesta para B2a: al entrar al juego, se compara `GetMoney()` con el último oro guardado de ese personaje (`Inventory.money`, `Ledger`). Una bajada sin explicar mayor que `UNTRACKED_TOLERANCE` deja el restante de la ventana en 0 para los flips automáticos hasta que pase la ventana o confirmes en la app "No automatic purchase was lost". Pregunta abierta Q5.

## 5. Exclusiones
Sin cambios respecto a `FASE2_DISENO.md` §2.2: pantalla "Exclusions" con motivo, fecha y "Re-enable", y el flip sigue visible en Flips con "Excluded from automatic buy list". La única novedad es que quitar una entrada **cierra su intención** (§3.1). Reactivar una exclusión no reabre la intención antigua.

## 6. Casos de prueba

Capa: **L** = Lua con el mock de `addon/tests` (lupa); **P** = pytest de la app; **E1** = prueba en el juego.

| # | Caso | Pasos | Esperado | Capa |
|---|---|---|---|---|
| 1 | Compra antes de exportar | Compra 15g → `/reload` → importar → exportar → `/reload` | Restante 5g; consumido +N una sola vez (acusada) | L, P |
| 2 | Compra después de exportar | Exportar → `/reload` → compra 15g | Restante 5g sin `/reload` | L |
| 3 | 20g/15g (importación tardía) | Compra 15g → exportar sin importar → `/reload` | Restante **5g** (hoy 20g) | L, P |
| 4 | Varias exportaciones seguidas | 6g → E2 → E3 → `/reload` → 4g → E4 → `/reload` | Restante 10g en cada punto | L |
| 5 | Compra parcial | Entrada de 100; compras 30 (menos de lo que queda) | Quedan 70; gasto = total real de la cotización de 30 | L |
| 6 | Compra UNKNOWN | Confirm sin respuesta 60 s | Cuenta como consumida y gastada. "bought" → mismo id, sin doble cuenta; "failed" → se devuelve | L |
| 7 | Reinicio del juego (salida normal) | Compra → salir → entrar | La fila persiste con id; consumido igual | L |
| 7b | Cuelgue | Compra → matar el proceso → entrar | Bajada de oro sin explicar → automático bloqueado en la ventana (§4.3) | L, E1 |
| 8 | `/reload` con compra en curso | Confirm → `/reload` | `buyOpen` persiste como UNKNOWN; cuenta; mismo id al resolver | L |
| 9 | Cambio de personaje | Compra con A → entrar con B | Mismo contador y gasto (BD de cuenta); la fila lleva `character = A` | L |
| 10 | Compra en otro mercado | Misma IK en `pve_horde` y `pvp_alliance` | Contadores separados por mercado; el gasto automático (solo en tu casa) cuenta todas | L, P |
| 11 | Compra ya en la app | Fila acusada en `buyAck`, también en local | Cuenta una vez | L |
| 12 | Compra solo en el addon | Fila no acusada | Cuenta (local) | L |
| 13 | Flip desaparece y reaparece | Flip 50, compras 50 → carga sin él → vuelve | Restante 0 (E0:D-flipback pasa) | L |
| 14 | Edición de la entrada | Cambiar el precio máximo y guardar | Mismo `intentId`; contador intacto (E0:D-resave pasa) | L, P |
| 15 | Ampliar cantidad | 100 autorizadas, 100 compradas → 200 | Quedan **exactamente 100** | L, P |
| 15b | Reducir cantidad | 200 → 50 con 100 compradas | Quedan 0, nunca negativo | L |
| 16 | Cambio de origen | Manual 100/100 → llega flip de 4 302 del mismo objeto | Restante 0 (E0:D-source pasa); el flip no amplía tu límite | L, P |
| 17 | Quitar y volver a añadir | Quitar → añadir | `intentId` nuevo, contador 0, aviso con lo comprado antes | P, L |
| 18 | Migración sin doble cuenta | `buyCount.n = 40` (con 40 sembradas del log) y las mismas 40 en `buyLog` | `base = 40`, no 80 | L |
| 19 | Migración: list + flip | `n_list = 30`, `n_flip = 20` | `base = 50` | L |
| 20 | Migración: app ve más | `legacy = 40`, `hist = 55` | `base = 55`, `estimated_high` | P |
| 21 | Migración: desconocido | Sin contador, log lleno con hueco desde `T0` | Flip automático bloqueado; manual con aviso; "Set already bought" lo desbloquea | P, L |
| 22 | Ventana deslizante | Compra de 15g hace 25 h, ventana de 24 h | Restante 20g | L |
| 23 | Retroceso del acuse | Data.lua acusa menos que el visto, con filas ya recortadas | Automático bloqueado | L |
| 24 | Dos instalaciones | Compras en PC1 y PC2, importadas | Ids distintos; la app suma las dos; cada addon ve la otra vía `autoSpend.buys` | P |
| 25 | `buyLog` sin acusar lleno | 2 001 filas sin acusar | Automático bloqueado; manual sí; nada sin acusar se borra | L |
| 26 | Reloj hacia atrás | `time()` < `at` más reciente − 5 min | Automático bloqueado | L |
| 27 | Downgrade del addon | B2a → 2.12 | `buyCount` intacto; la versión anterior funciona como antes | L |
| 28 | Dos compras idénticas en el mismo segundo | Misma cantidad y precio | Dos filas en `my_buys` (`buy_uid` distinto) | P |
| 29 | Resolve "bought" tardío | UNKNOWN a las 10:00, resuelta a las 12:00 | `at = 10:00` (ventana) y `resolvedAt = 12:00` | L |

Los tres E0 de B2 (D-source, D-resave y D-flipback) pierden su `expectedFailure` en el mismo commit que los arregla (es estricto).

## 7. Cambios por fichero (orientativo)
- **Addon:**
  - `Buy.lua`: id en `Buy.Open`; `Buy.Log` con id, `intentId` y `auto`; recorte que respeta el acuse; `Buy.Counter` y `Buy.Remaining` por IK; `Buy.Resolve`; migración M0; comprobación de `autoSpend` en `Buy:Start` y `Buy:Confirm` (junto a la de R-02, `Buy.lua:520`, `598`).
  - `Data.lua`: lector de `buyAck` y `autoSpend`.
  - `BuyUI.lua`: textos del gasto y del contador.
- **App:**
  - `schema.py` y `migrations.py`: `buy_intents`, `buy_log_gaps`, columnas e índices de `my_buys`. Hay que añadir `buy_intents` a los disparadores de revisión de listas de C1 (`listsync`).
  - `ownresults.import_broker`: `buy_uid`, `intent_id`, guardado de huecos, cálculo de `hist`.
  - `market.add_shopping`: sin `INSERT OR REPLACE` de `added_at`; abre o reutiliza la intención.
  - `buylist.plan`: autorizado, restante, `unknown` y límite de periodo.
  - `broker_export`: `intentId`, `bought`, `base`, `buyAck`, `autoSpend`.
  - Ajustes: "Automatic flips: spend per period" (cap y ventana).
  - Pantalla "Exclusions".

## 8. Integración con la pila de la fase 1 (sin reescribir historia)
- **Pila actual** (cada rama fusiona la anterior con merge commits): E0 → A1 → B1 → A0 → A2a → C1 → R1 → **R2** (`claude/integrity-r2-buy-expiry`, `e64b9a1`). `claude/eco-01a-accounting-tests` todavía está en `origin/main` (`e010d83`).
- **Inicio de B2a:**
  - Si la fase 1 aún no está en main, se crea la rama `claude/integrity-b2a-intent-counters` **desde la cima R2**, con un PR en Draft cuya base es `claude/integrity-r2-buy-expiry`. Así el diff muestra solo B2a.
  - Si la fase 1 ya está fusionada, se crea desde `main`.
- **Correcciones de revisión en ramas inferiores** mientras B2a está abierto: se integran con `git merge` de la cima R2 en B2a, la misma cascada que ya usa la pila ("Merge A0 (review fixes…) into A2a"). Nada de rebase ni de force-push.
- **Cuando la fase 1 se fusione en main** con merge commits, en el orden de la pila:
  1. `git fetch`, y luego `git merge origin/main` dentro de B2a. Es un merge normal; si la pila entró tal cual, es trivial o sin conflictos.
  2. Se cambia la base del PR de B2a a `main` ("Edit base" en GitHub). El diff sigue mostrando solo B2a, porque main ya contiene la pila.
  3. Ninguna rama se reescribe. Los SHA autorizados de la fase 1 siguen siendo válidos.
- **Si algún PR de la fase 1 se fusiona con squash** (desaconsejado para esta pila): `git merge origin/main` en B2a y conflictos resueltos a favor de main en los ficheros de la fase 1. Sigue sin reescribirse nada, pero el historial del PR mostrará los commits de la pila hasta ese merge. Recomendación al PO: fusionar la fase 1 con "Create a merge commit".
- **ECO-01** va antes en el orden, pero B2a no depende de su código. Si ECO-01 llega a main antes que B2a, entra en B2a con el mismo `git merge origin/main`. Zona de contacto: `my_buys` (ECO-01 la lee para el libro de lotes). `buy_uid` debe acordarse con ECO-01 para que el libro de lotes enlace compras por id.
- **Ficheros con riesgo de conflicto:**
  - `Buy.lua`: guardas de R-02 en Ask price y Confirm.
  - `buylist.py`: B1.
  - `broker_export.py`: A0 `marketSnapshotAt` y C1 `exportRev`.
  - `schema.py`: disparadores de C1.
  - `ownresults.py`.
  - `addon/tests/test_integrity_addon.py`: los E0.

## 9. Preguntas abiertas para el PO
- **Q1:** ¿quitar una entrada y volver a añadirla abre una intención nueva (contador 0, con el aviso de lo comprado antes) o continúa la anterior? Propuesta: intención nueva, porque es la única "nueva intención explícita".
- **Q2:** ¿cuántos días (`AUTO_INTENT_DAYS`) se mantiene abierta la intención de un flip automático que deja de aparecer? Propuesta: 7. Si vuelve después, ¿intención nueva?
- **Q3:** ¿crafting también deja de reiniciar cuando cambia la lista de crafteo? En B2a se mantiene como hoy.
- **Q4:** ¿cuál es la ventana y el valor por defecto de "Automatic flips: spend per period" (24 h o 7 días)? ¿Es por cuenta (todos los personajes) o por personaje? Propuesta: por región y para todos los personajes, porque la BD del addon ya es de cuenta.
- **Q5:** ¿se acepta bloquear los flips automáticos durante la ventana tras una bajada de oro sin explicar (cuelgue del juego, §4.3)?
- **Q6:** ¿las compras manuales de reventa (no automáticas) cuentan contra el límite de gasto de los flips automáticos? Propuesta: no; solo se muestran.
- **Q7:** "Set already bought: N" e "Include them" (§3.3) cambian lo consumido a mano. ¿Requieren confirmación doble o basta un registro de auditoría?
