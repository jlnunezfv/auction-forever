# B2a: contadores por intención, exclusiones y gasto acumulado. Diseño (revisión 2: decisiones del PO aplicadas, implementación autorizada 20-12 17:18)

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

---

# Revisión 2 (20-12-2026, tras las decisiones del PO de las 17:18): diseño aprobado para implementación

La fase 1 está en main (`beec461`, app 2.0.619, PB 2.13.0). B2a se crea **desde main** (§8, segundo caso) en la rama `claude/integrity-b2a-intent-counters`, PR en Draft. El bloqueo de #159 se mantiene durante todo B2a; fusionar B2a **no** lo levanta (solo B2a + B2b terminados, revisados y tu autorización expresa).

## 10. Decisiones Q1-Q7 aplicadas al diseño

| Q | Decisión del PO | Cómo queda en el diseño |
|---|---|---|
| Q1 | Quitar y volver a añadir = intención nueva; editar (precio, cantidad, reexportar) conserva identidad y compras; al volver a añadir se muestran las compras anteriores; una intención nueva **nunca** reinicia el gasto del periodo | `buy_intents` (§3.1). `add_shopping` reutiliza la intención abierta de la IK; solo `remove_shopping` la cierra. El diálogo de añadir muestra "Bought N under the previous entry (fecha)". El gasto del periodo se calcula por compra (§4.2), nunca por intención: abrir intención no lo toca |
| Q2 | 7 días desde la **última aparición válida**; dentro de 7 días conserva identidad y consumo; después puede ser nueva, pero **la caducidad sola no reautoriza una compra completa** si hay compras relevantes o exposición; datos ausentes o errores de sincronización no cuentan como desaparición; exclusiones vigentes | `last_valid_at` se actualiza solo con cargas de un Data.lua de como mucho 24 h (el código **no** comprueba que esa exportación calculara flips; revisión 5, P2-G: por eso una caducidad nunca amplía la autorización). Una exportación fallida, un mercado viejo o un periodo sin exportar **no avanzan** el reloj de ausencia (se mide en "exportaciones válidas sin el flip" y en días, ambas condiciones). Tras 7 días, la intención nueva **hereda como base todo lo comprado en ese objeto** (por intenciones automáticas y por entradas tuyas; un total que cerrar una intención nunca reduce), **sin límite de tiempo** (decisión 3 del PO, 20-12 20:16; `CARRY_DAYS` eliminado), y **nunca autoriza más** que la intención a la que sustituye (revisión 4, P1-1 y P2-8). Solo B2b, con la exposición abierta real, podrá liberar unidades. Exclusiones intactas (B1) |
| Q3 | Crafting como hoy; riesgos y propuesta aparte | Sin cambios en crafting. Documento separado `B2A_CRAFTING_RIESGOS.md` |
| Q4 | Ventana móvil 24 h (7 días configurable), presupuesto inicial 0g, por cuenta + región (todos los personajes y mercados), nada lo reinicia, pendientes y desconocidas reservan, nunca negativo ni ampliable por reexportación; tres conceptos separados | Ajustes `flip_auto_spend_cap` (0g) y `flip_auto_spend_window` (24 h \| 7 d). §4.2 con la corrección de §11. Cambio de ventana: §13. Los tres conceptos se muestran con nombres distintos: "Export limit" (B1, por exportación), "Spent in the last 24 h" (B2a, acumulado), "Open exposure" (B2b) |
| Q5 | Bloqueo preventivo ante bajada de oro sin explicar hasta reconciliar o fin de ventana; motivo, importe, fecha y condición; sin falsos positivos por gastos conocidos; un nuevo inicio de sesión no prolonga; manual y crafting siguen | §14 |
| Q6 | Las manuales no consumen el presupuesto automático; se muestran aparte; entran en la exposición de B2b; una compra manual que satisface una intención evita la recompra automática | Gasto automático = solo compras con `auto = true`. Consumo de la intención `resale` = compras manuales **y** automáticas de esa IK (§3.2), así que una compra manual descuenta las unidades de la intención automática. Las compras hechas fuera de Price Broker (interfaz de Blizzard) no se conocen: limitación documentada |
| Q7 | Auditoría obligatoria; sin doble confirmación sistemática; confirmación específica (antes → después) solo si la corrección **aumenta** la capacidad de compra; nunca borrar historial ni reducir el gasto del periodo | Tabla `buy_intent_audit(region, intent_id, action, before, after, at, note)`. "Set already bought" y "Include them" solo cambian `base` de la intención. El gasto del periodo se calcula de compras, no de `base`, así que ninguna corrección lo reduce |

## 11. Doble cuenta de la compra pendiente en Confirm (análisis pedido)

**Riesgo confirmado en la redacción anterior:** §4.2 metía la compra abierta en `U` y además sumaba `p.total`. Si la comprobación de Confirm se hace **después** de `Buy.Open(p)` (que es donde nace el id), `p` estaría dos veces: 10 (previo) + 10 (p en U) + 10 (p.total) = 30 > 20 → se rechazaría una compra legítima. Si se hace antes, no hay doble cuenta, pero el diseño no lo fijaba.

**Regla definitiva (una sola función):**
```
AutoSpent(now, exclude) = Σ total de U con at ≥ now − window, sin el id `exclude`
Ask price:  AutoSpent(now, nil)      + q.total ≤ cap     (q = cotización, aún sin id)
Confirm:    AutoSpent(now, p.id)     + p.total ≤ cap     (p.id ya asignado o por asignar; se excluye siempre)
Restante:   max(0, cap − AutoSpent(now, nil))
```
- Una compra cuenta como mucho una vez: `U` es una unión **por id** (app ∪ buyLog local ∪ compra abierta) y la candidata se excluye por su propio id antes de sumar su total.
- Solo puede haber una compra abierta (`buyOpen`): un segundo Confirm mientras `p` está abierta se rechaza ("A purchase is already waiting for the game's answer"), y tras la respuesta `p` ya está en `U`.
- Si la cotización cambia entre Ask y Confirm (`COMMODITY_PRICE_UPDATED`), se comprueba otra vez con el total nuevo.

**Prueba obligatoria:** presupuesto 20g, gasto previo 10g, compra pendiente de 10g → Confirm pasa **una vez**; el restante queda en **0g**; un segundo Confirm (doble clic o nueva cotización) se rechaza; tras `/reload` con la compra UNKNOWN y luego registrada en `buyLog` con el mismo id, el restante sigue en 0g (no -10g, no 10g).

## 12. Presupuesto compartido entre instalaciones (análisis pedido)

**Qué permite la arquitectura actual:** cada instalación (un `PriceBrokerForeverDB` por cuenta de WoW y PC, id `db.dj.install`) solo conoce las compras de las otras cuando la app las ha importado, ha exportado un Data.lua nuevo y esa instalación ha hecho `/reload`. No hay canal en tiempo real.

**Escenario:** dos instalaciones reciben un Data.lua con 20g disponibles y compran antes de intercambiar registros → cada una ve 20g y puede gastar 20g: **40g contra un límite de 20g. Un límite global estricto no se puede garantizar** con esta arquitectura, y no se declarará garantizado.

**Solución adoptada (segura):** **una única instalación autorizada para compras automáticas.**
- Ajuste de la app `flip_auto_install` (id de instalación, elegido de las instalaciones que la app ya ha visto importar). Vacío = **ninguna** autorizada → las compras automáticas no se permiten en ninguna (falla cerrado).
- Data.lua exporta `autoSpend.install`. El addon cuya `db.dj.install` no coincide rechaza Ask/Confirm automáticos con "Automatic purchases are allowed only on installation <id corto>". Las manuales y crafting no cambian.
- **Estado incompatible → bloqueo:** si la app importa compras automáticas de **dos** instalaciones distintas dentro de la ventana, o dos filas con el mismo `buyId` y contenido distinto (SavedVariables copiadas a otro PC: mismo `install` dos veces), exporta `cap` efectivo 0 hasta que lo resuelvas en la app (acción con auditoría).
- **Garantía real que se declara (corregida tras la 3.ª revisión):** el límite es estricto **en la instalación autorizada, con una sola app y una sola base de datos, mientras la app importe cada sesión antes de cualquier restauración de SavedVariables**. **No está garantizado** y se puede superar en hasta un límite por suceso cuando: (1) el juego se cierra sin guardar tras una compra automática y en esa misma sesión entró oro (el oro neto no baja y no se abre incidente); (2) se restauran SavedVariables con compras automáticas que la app no había importado; (3) dos PCs usan cada uno su app y su base de datos (nunca ven las compras del otro); (4) se adelanta el reloj del ordenador (la ventana se desliza). Copiar la carpeta WTF a otro PC conserva el id de instalación: se documenta como límite. Por eso los flips automáticos siguen **bloqueados** (#159) hasta B2b y tu decisión.

## 13. Cambios de ventana, de presupuesto y de reloj
- **Bajar el presupuesto por debajo de lo gastado:** restante 0, nunca negativo.
- **Subir el presupuesto:** cambio explícito en Ajustes, con auditoría; nunca por reexportar.
- **24 h → 7 d:** el gasto se recalcula sobre 7 días (el addon conserva filas automáticas acusadas al menos 7 días; la app exporta 7 días de compras). Solo puede reducir el restante.
- **7 d → 24 h:** un cambio de configuración no puede liberar presupuesto: durante 7 días desde el cambio se aplica la ventana larga (`window_effective = max(nueva, antigua)` hasta `changedAt + antigua`).
- **Reloj del juego hacia atrás** más de 5 min respecto a la compra más reciente: compras automáticas bloqueadas. Reloj hacia delante: la ventana se desliza (no se puede detectar un adelanto deliberado; queda documentado).
- **Datos antiguos:** un Data.lua viejo no amplía nada: las compras locales cuentan siempre; R-02 ya bloquea flips con datos de más de 6 h.

## 14. Bajada de oro sin explicar (Q5)
- Base existente: `Ledger.OnEnterWorld` ya compara el oro al entrar con el de la última salida guardada del personaje y escribe una fila `untracked` con la diferencia.
- **Incidente:** `untracked < −max(1g, 2 % del oro)` en un personaje **y** la sesión anterior de ese personaje no terminó con un `logout` guardado (cuelgue o cierre forzado: el último registro del personaje no es `logout`), o la diferencia es mayor que la mayor compra automática posible (`cap`). Los gastos conocidos quedan fuera porque se registran en el Ledger antes de guardar.
- **Efecto:** `db.autoIncident = { at, char, amount }` (un solo incidente abierto; se guarda la primera hora y **no** se reinicia en cada inicio de sesión: la referencia de oro pasa a ser la actual tras detectarlo). El importe **reserva presupuesto** como compra desconocida y las compras automáticas quedan bloqueadas hasta que pase la ventana desde `at` o lo reconcilies en la app ("No automatic purchase was lost", con auditoría). Texto: "Automatic purchases paused: Xg left <char> without a record on <fecha> (the game may have closed before saving). Resumes on <fecha> or when you confirm in the app."
- Manual y crafting siguen disponibles.

## 15. Migración desde versiones anteriores sin información suficiente
Como §3.3: `base_status = unknown` bloquea solo el flip automático de esa IK; manual con aviso; "Set already bought" lo desbloquea (auditado, confirmación si aumenta capacidad).

## 16. Pruebas de regresión añadidas (además de §6)
| # | Caso | Esperado |
|---|---|---|
| 30 | Reexportación tras compra de 15g con presupuesto 20g (con y sin importar antes) | Restante 5g en ambos casos |
| 31 | Doble cuenta en Confirm: 20g, previo 10g, pendiente 10g | Confirma una vez; restante 0g; segundo Confirm rechazado; tras UNKNOWN→registrada, 0g |
| 32 | Compras parciales y edición | 100 autorizadas, 60 compradas, edición → 40; ampliar a 200 → 140 |
| 33 | Desaparición y reaparición | Dentro de 7 días válidos: mismo id, consumo intacto; ausencia por exportaciones fallidas no cuenta; tras 7 días con compras recientes: base heredada |
| 34 | Compras desconocidas tras cuelgue | Incidente, reserva y bloqueo; un segundo inicio de sesión no lo prolonga; manual permitido |
| 35 | Importación duplicada y fuera de orden | Mismo `buyId` dos veces → una fila; orden inverso → mismo resultado |
| 36 | Cambio de personaje y de mercado | Mismo gasto (cuenta + región); consumo por mercado |
| 37 | Reloj hacia atrás y datos antiguos | Bloqueo con reloj atrás; Data.lua viejo no amplía |
| 38 | Presupuesto por debajo de lo gastado | Restante 0 |
| 39 | Ventana 24 h ↔ 7 d | §13 (7d→24h no libera durante 7 días) |
| 40 | Migración sin información | `unknown`: automático bloqueado, manual con aviso |
| 41 | Dos instalaciones | Solo la autorizada compra; dos instalaciones con compras automáticas → cap 0; mismo id con contenido distinto → cap 0 |

## 17. Alcance de la implementación (PR Draft de B2a)
Por orden: (1) identidad `buyId`, filas nuevas de `buyLog`, acuse `buyAck` y recorte que respeta el acuse; (2) app: migración 35 (`buy_intents`, `buy_intent_audit`, `buy_log_gaps`, columnas de `my_buys`), importación por id; (3) intenciones y contador por IK en app y addon (E0:D-source, D-resave, D-flipback dejan de ser xfail); (4) gasto del periodo con §11-§13 e instalación autorizada §12; (5) incidente de oro §14; (6) migración §3.3/§15; (7) Exclusiones (pantalla) y textos. Todo con los flips automáticos bloqueados (#159), probado levantando el bloqueo solo dentro de los tests, como en la fase 1.

## 18. Implementación (PR #165, borrador) y revisión independiente

Rama `claude/integrity-b2a-intent-counters`, PR #165 en borrador. Los flips automáticos siguen bloqueados (#159). Versión del addon: Price Broker Forever **2.14.0** (subida autorizada por el PO el 20-12 20:16, R-04).

**Revisión independiente (primera vuelta): REQUEST CHANGES.** Encontró dos P0 y seis P1, todos corregidos en esta rama.

- **P0-1. Ids reutilizados tras restaurar SavedVariables.**
  - El addon nunca da un id que la app ya tenga (`Intent.SeqFloor`).
  - El gasto se cuenta por id y hora de Confirm, y se toma el total mayor.
  - En la app, el mismo id con otra hora o con otro contenido es un conflicto. Los conflictos ya no se truncan.
  - Hay un botón para confirmar que se han revisado, con confirmación antes/después y registro en la auditoría.
- **P0-2. Umbral del incidente de oro.**
  - Ahora es de 1g en absoluto, nunca un porcentaje del oro.
  - Solo se aplica en la instalación autorizada y con un límite mayor que 0.
  - Solo cuenta al entrar al juego o al hacer /reload.
  - Una compra abierta solo explica el oro del mismo personaje.
- **P1-1 y P1-2. Unidades arrastradas.** Se conservan tras varias caducidades, y también para los contadores migrados de 2.13 (que ahora tienen `lastBuy`).
- **P1-3. Entradas anteriores a B2a quitadas y vueltas a añadir.** Pasan a ser una intención nueva (se detecta porque su `added` es más reciente). Un id de intención cerrado nunca vuelve a abrirse en 0.
- **P1-4. Pausa por registro lleno.** La pausa se recalcula en cada carga y se levanta sola cuando la app confirma las compras.
- **P1-5. Subir el límite en Ajustes.** Pide una confirmación que muestra el antes y el después. El primer cambio desde los valores por defecto (0 / 24 h) también queda en la auditoría.
- **P1-6. Total de la compra.** Se usa el total real que registra el addon, en la nueva columna `my_buys.total`.
- **P2.**
  - Un precio nuevo después de Confirm reserva el importe más alto.
  - Al confirmar se comprueba el máximo que puede costar la compra.
  - `AUCTION_HOUSE_SHOW_ERROR` devuelve las unidades a la intención correcta.
  - La caducidad cuenta desde la primera carga válida en la que falta el flip.
  - Cada nuevo hueco de oro necesita su propia confirmación.
  - El estado del incidente en la app tiene en cuenta que la ventana ha pasado.
  - La auditoría del cambio de instalación lee el valor anterior en la base de datos.
  - Los textos explican el caso de una carpeta WTF copiada.

**Residuales documentados:**
- ~~**CARRY_DAYS = 30.**~~ **Resuelto por la decisión 3 del PO (20-12 20:16):** eliminado. El paso del tiempo nunca vuelve a autorizar una compra automática completa (ver §18.4).
- **Carpeta WTF copiada a otro ordenador.** Conserva el mismo id de instalación y no se puede distinguir. El límite solo es estricto si compra automáticamente uno de los dos.
- **Varias regiones en una misma cuenta.** Las filas de la otra región no se confirman nunca y pueden llegar a provocar la pausa por registro lleno.
- **Volver a una versión anterior de la app.** Una app anterior volvería a crear el índice completo `ix_my_buys_key` y reimportaría las filas que tienen id como filas sin id.


### 18.3 Tercera revisión independiente (final) y correcciones

Informe: `revisiones/B2A_revision_3_final.md` (veredicto **APROBADO CON OBSERVACIONES**: 0 P0, 3 P1, 9 P2; 801 + 1710 tests verdes en la copia del revisor).

| Hallazgo | Corrección |
|---|---|
| P1-A compra automática perdida por cuelgue con ingresos o por restaurar SavedVariables; una restauración borra el incidente | Mitigado en parte: la app **reenvía el incidente abierto** en cada exportación (`autoSpend.incident`), así que una restauración ya no lo borra. **Sin solución completa** con SavedVariables: queda declarado como no garantizado (§12) y en la guía de reversión ("dejar que la app importe antes de restaurar"). B2b: conciliación de inventario. |
| P1-B la regla 7 d → 24 h se perdía con un Data.lua sin `autoSpend` o con SavedVariables nuevas | Un Data.lua sin límite ya no cuenta como cambio de ventana; la app guarda el cambio (`window_hold`) y envía `holdH`/`holdUntil` hasta que pasa la ventana larga. |
| P1-C garantías redactadas más fuertes que el código | Metodología, ayuda de Settings y §12 dicen ahora qué **no** está garantizado. |
| P2-1 fecha de desbloqueo calculada desde la primera bajada | Se calcula desde la última (`inc.last`), en el juego y en la app. |
| P2-2 "It did not arrive" en una compra automática liberaba presupuesto sin confirmación ni auditoría | `/pbf buy failed` muestra antes/después y pide `/pbf buy failed confirm`; la pestaña Buy y Diagnostics muestran el antes/después en su segundo paso; se registra en `buyAudit` y la app lo importa a `buy_audit` (una vez). |
| P2-4 app antigua + addon nuevo guardaban la compra dos veces | Al importar con id, la app adopta la fila sin id equivalente en vez de insertar otra. |
| P2-5 límite cambiado a mano en la configuración sin auditoría hasta el siguiente guardado | Se audita también al arrancar la app. |
| P2-3, P2-6, P2-7, P2-8, P2-9 | Documentados como riesgos residuales (P2-3 requiere prueba en el juego; P2-6 `GetServerTime()` y P2-7 consumo por intención desde la app, para B2b). |

Orden de actualización cuando se publique B2a: **primero la app** (o ambas con el juego cerrado); antes de restaurar SavedVariables, abrir la app y dejar que importe.


### 18.4 Segundo asesor (R-01..R-07), decisión 3 y cuarta revisión independiente

La conciliación punto por punto (veredicto, evidencia, pruebas y estado) está en `B2A_CONCILIACION_R01_R07.md`. Resumen de lo que cambió en el diseño:

- **Decisión 3 (CARRY_DAYS):** eliminado. Todo lo comprado en un objeto se arrastra a la siguiente intención automática sin límite de tiempo, y la nueva nunca autoriza más que la anterior.
- **R-01:** una compra de 2.13 abierta durante la migración y respondida «failed» devuelve sus unidades a la base migrada (100 / 60 / 20 → 40 si falla, 20 si llega).
- **R-02:** solo cuenta como ausencia el tiempo entre dos cargas válidas seguidas (como mucho 24 h de separación).
- **R-07:** la clave antigua `ix_my_buys_key` se mantiene en todas las filas; dos compras con id iguales al segundo pasan al segundo siguiente libre; `bought_at` = hora de Confirm.
- **Cuarta revisión (APROBADO CON OBSERVACIONES, 0 P0 / 2 P1 / 11 P2), corregida:**
  - P1-1: una entrada tuya borrada ya no autoriza flips; el total comprado por objeto (`intentUsed`) solo baja por una compra fallida.
  - P1-2: un hueco nuevo después de restaurar SavedVariables reserva junto al incidente que la app reenvía (nunca lo oculta); la app guarda cada incidente abierto por su inicio, envía esas partes y el addon cuenta cada inicio una vez (desde b0cb83d).
  - P2-1, P2-2, P2-3, P2-4, P2-6, P2-7, P2-8, P2-10, P2-11 corregidos; P2-5 (este documento) actualizado; P2-9 (bajar de versión con una compra abierta) queda en la guía de reversión.

- **Quinta revisión (sobre 1d947a0: APROBADO CON OBSERVACIONES, 0 P0 / 0 P1 / 7 P2), corregida:**
  - P2-A / P2-B (regresiones de la corrección P1-1): una entrada nueva tras un flip es una intención nueva; la misma entrada que vuelve conserva su propia cuenta. Una entrada que adopta una intención automática viva cuenta solo lo que compró esa intención, nunca lo arrastrado de anteriores.
  - P2-C: la app envía las partes del incidente y el addon suma cada inicio una sola vez.
  - P2-D: un incidente ya confirmado no vuelve a reservar al reimportarlo. P2-E: un valor dañado no detiene la importación. P2-F: `GiveBackLegacy` exige un contador migrado de esa fuente y de ese inicio.
  - P2-G: textos corregidos (metodología, este documento, conciliación) y paso 0 de la reversión en la sesión guiada (P2-9).
- **Sexta revisión (sobre b0cb83d: APROBADO CON OBSERVACIONES, 0 P0 / 0 P1 / 3 P2), corregida:** un hueco posterior de una parte ya no devuelve a la reserva las partes confirmadas; unas partes dañadas en Data.lua nunca bajan el importe enviado por la app; textos ajustados.
