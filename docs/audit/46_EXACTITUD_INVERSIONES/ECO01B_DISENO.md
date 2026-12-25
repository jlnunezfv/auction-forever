# ECO-01b — Diseño del motor único de lotes, FIFO y atribución

Estado: **borrador de diseño** (solo documento). Rama `claude/eco-01a-accounting-tests`, junto con
las pruebas de ECO-01a. Este documento no cambia código de producción. Tampoco cambia los
algoritmos de recomendación de compra, venta ni precio.

Origen:

- Informe 46, "Exactitud de inversiones / FIFO". Veredicto: no fiable.
- Casos de prueba T01–T29 (`46_casos_prueba.md`).
- Autorización del PO para ECO-01: borrador, sin merge y nunca con datos reales.

Pruebas ejecutables de ECO-01a:

- `downloader/tests/test_eco46_investment_cases.py`.
- Utilidades en `downloader/tests/eco46_book.py`: bases de datos ficticias con el esquema real y el
  oráculo de las fórmulas canónicas.

---

## 0. Resumen

1. **Un solo motor.** Un nuevo módulo `auction_forever/lots.py` construye un libro de lotes y
   asignaciones. Lo leen Portfolio, My flips, Today (Home), Results y la futura Positions. Ninguna
   página vuelve a tener su propio FIFO. `portfolio.fifo_costs` y `flipresults.follow` se retiran
   (ECO-01c).
2. **Se parte de `accounting.cost_basis` y se extiende; no se reescribe.** Es el único de los tres
   motores que ya respeta las reglas esenciales (§1). Su bucle de asignación pasa a `lots.py`, y
   `cost_basis` se queda como un agregador fino sobre el nuevo motor. Así sus pruebas actuales
   (`tests/test_accounting.py`) actúan como regresión.
3. **Lo desconocido nunca vale cero.** Un coste, un neto o un depósito desconocidos son `None` y se
   propagan. Cada agregado da la parte conocida y, aparte, las unidades y el importe desconocidos.
   Un coste solo vale 0 si hay evidencia de que es 0.
4. **El beneficio realizado solo cuenta con:**
   - venta confirmada por correo,
   - neto conocido,
   - coste conocido,
   - atribución `exact` o `consistent`.

   Todo lo demás es estimación (se etiqueta) o queda sin atribuir (se muestra aparte).
5. **Vocabulario canónico fijo** (§6) y **break-even canónico** (§7). Comprobación con Earthroot: 42c.
6. **Migración solo aditiva y reversible** (§9). La primera versión del motor se calcula al leer, a
   partir de las tablas que ya existen. No hace falta migración para arreglar los P0.
7. **División en PR:** ECO-01b (motor) → ECO-01c (pantallas, una a una) → ECO-01d (conciliación,
   comprobaciones y documentación). B2b ("committed capital") depende de ECO-01 (§11).

---

## 1. Punto de partida: `accounting.cost_basis`

### 1.1 Qué hace bien (se reutiliza)

| Propiedad | Dónde (`accounting.py`) | Caso |
|---|---|---|
| Un único libro de lotes sobre **todo** el histórico (las compras anteriores al periodo cuentan). Un lote se usa una sola vez entre periodos | `cost_basis`, bucle de eventos; prueba `test_lots_are_used_once_across_periods_and_prior_sales` | T09, T21 |
| Ventas tomadas de **una** conciliación publicación ↔ correo a un corte común (`Book`, `outcomes.reconcile`) | `Book.__init__` | T17, T18 |
| Clave de lote `(item_id, suffix)` y venta con el sufijo de la **publicación** conciliada (no `''`) | `lots[(item, sfx)]` | T01 (pasa en el libro) |
| Mismo personaje (nombre + reino, `_ident`/`_same`); un lote sin personaje nunca se da | `fits()` | T03, T13 (pasan en el libro) |
| Un lote comprado después de la publicación nunca paga esas unidades | `lot["at"] <= post_at` | T23 (pasa en el libro) |
| Coste desconocido ≠ 0, con motivo: `no_purchase`, `lot_of_another_character`, `lot_bought_after_the_post`, `craft_lots_only`, `lots_already_used`… | `unknown[why]` | T04, T14b, T16 |
| Ingresos desconocidos: sin beneficio y con su coste aparte | `units_proceeds_unknown` | T17 |
| Las compras para fabricar no son lotes vendibles | `buy_for == 'craft'` | T16 |
| Una venta a vendedor del diario retiene lotes sin consumirlos limpiamente | `vendor_held` | — |
| Etiqueta "estimated" y `actual_linked = 0` (ningún id de lote viaja con los objetos) | `fifo_estimated.label` | T26 |
| Depósitos de la **publicación** × unidades fallidas / unidades, con los contradictorios y los desconocidos aparte | `realized()` | T18, T20 (pasan en el libro) |

Resultado de ECO-01a: los casos del libro que ya pasan (T01, T03, T04, T09, T13, T14b, T16, T17,
T18, T20 y T23) son pruebas normales. Las mismas entradas fallan en Portfolio y en My flips, y allí
son `xfail(strict=True)`.

### 1.2 Qué le falta (se extiende)

| Falta | Consecuencia hoy | Extensión |
|---|---|---|
| Solo devuelve **agregados** (`fifo_estimated`, `unknown_cost`), no el estado por lote ni las asignaciones | Las pantallas no pueden leerlo; cada una tiene su propio FIFO | `lots.allocate` devuelve `Lot`, `Allocation` y `LotState` (§3) |
| Sin `market` en la clave | Depende del personaje para separar facciones; un lote sin personaje o importado a mano no tiene mercado | Clave completa (§2) |
| Sin existencias de apertura ni procedencia | T07: asigna FIFO aunque hubiera 100 uds previas de coste desconocido | `opening_balance` y clases de procedencia (§4) |
| Sin niveles de confianza | Todo lo asignado es "estimated" por igual | `exact` / `consistent` / `mixed` / `unattributed` (§5) |
| Sin lotes de correos ganados ni del libro de oro | T05: 300 uds compradas fuera de Broker Buy tienen coste desconocido | `bought_won_mail` y `bought_ledger` con deduplicación (§8) |
| No compara el sufijo del correo con el de la subasta API enlazada | T02: un conflicto se atribuye | Motivo `suffix_conflict` → `unattributed` |
| Sin unidades publicadas ni conservación por lote | T22: el capital publicado desaparece en Portfolio | `LotState` con held · listed · in transit · unaccounted |
| Sin agrupación por intención (posición) | T08: My flips agrupa por 60 min | `intent_id` (§3.3) |
| Ventas a vendedor: solo retiene | — | Sin cambios hasta validarlas en juego (se mantiene la regla) |

**Decisión: extender `cost_basis`, no sustituirlo.**

- Se extrae su bucle a `lots.allocate(conn, region, book, policy)` sin cambiar el orden ni las reglas
  actuales. Las pruebas de `test_accounting.py` deben seguir en verde sin tocarlas.
- Después se añaden, de una en una y con su prueba T, las extensiones de §1.2.
- `cost_basis` pasa a ser `summarize(allocate(...))` y mantiene su salida (la usa
  `validationbaseline.py:912`).
- Reescribir desde cero perdería las correcciones de revisión ya incorporadas (P0-44b: personaje
  desconocido, reino distinto y venta a vendedor), que hoy están cubiertas por pruebas.

---

## 2. Identidad

```
lot_key = (region, market, character, item_id, suffix, variant)
```

- `region`, `market`: la clave del mercado (`pve_horde`, `pve_alliance`, `neutral`…).
  - Compras: `my_buys.market`.
  - Publicaciones: `my_posts.market`.
  - Correos: la casa del correo (`house_id`/`house_label`).
  - Un lote solo se consume con ventas de su mercado.
  - Si falta el mercado se usa el del personaje. Si no se conoce, el lote es `market = NULL` y solo
    puede dar atribuciones `mixed`.
- `character`: `(nombre, reino)` como en `accounting._ident`. Es la **procedencia por personaje**:
  - Un lote pertenece al personaje que lo compró, fabricó u obtuvo.
  - Solo pasa a otro con un evento de transferencia con evidencia (`mail_out` + `mail_in`, fase
    addon).
  - Mientras ese evento no exista, la venta de otro personaje es `unattributed` con el motivo
    `lot_of_another_character` (T13).
  - Las compras manuales sin personaje (`character ''`) son lotes con `character = NULL`: nunca
    pagan una venta limpia (regla actual).
- `item_id`, `suffix`:
  - El sufijo de la venta se toma del **correo**.
  - Si la subasta API enlazada (`my_auction_results.auction_id` → `auctions.suffix`) da otro sufijo,
    la venta es `unattributed` con el motivo `suffix_conflict` (T02).
  - No hay sufijo comodín: `''` es "sin sufijo", no "cualquiera" (ECO-04).
- `variant`: nivel de objeto o bonus IDs cuando el addon los dé. `NULL` = desconocido. Si `variant`
  es desconocido en algún lado, la coincidencia baja como mucho a `consistent`.

---

## 3. Modelo del motor

### 3.1 Objetos (Python, inmutables y serializables)

```python
@dataclass(frozen=True)
class Lot:
    lot_id: str               # estable: "<provenance>:<evidence_ref>"
    key: LotKey               # §2
    provenance: str           # §4
    acquired_at: int
    qty: int
    unit_cost: float | None   # None = unknown (never 0 by default)
    total_cost: int | None    # copper, when the source gives the total
    cost_status: str          # known / derived / declared / unknown
    evidence_ref: str         # my_buys:<id> / won:<char>:<mail_key> / ledger:<...> / snapshot:<...>
    intent_id: str | None     # §3.3
    parent_lot_id: str | None # transfer_in / crafted

@dataclass(frozen=True)
class Allocation:
    event_ref: str            # mail key (sale), post key (deposit), decision id (vendor)
    kind: str                 # sale / deposit_lost / vendor / craft_consume / transfer
    lot_id: str | None        # None = not attributed
    qty: int
    confidence: str           # exact / consistent / mixed / unattributed
    reason: str | None        # suffix_conflict, lot_bought_after_the_post, capture_gap, ...
    net: int | None           # sale: net of these units (None = proceeds unknown)
    deposit: int | None       # deposit_lost: the lost amount charged

@dataclass(frozen=True)
class LotState:               # per lot, at the cutoff
    lot_id: str
    sold: int; listed: int; held: int; in_transit: int; consumed: int; unaccounted: int
    # qty == sold + listed + held + in_transit + consumed + unaccounted  (conservation)
```

`Ledger = allocate(conn, region, cutoff, policy)` devuelve `lots`, `allocations`, `states`, `issues`
(conciliación) y `coverage` (§10), más `policy_version` y `engine`, como `outcomes.POLICY_VERSION`.

### 3.2 Orden y reglas de asignación (FIFO coherente)

1. Los eventos se ordenan por la hora de su evidencia propia:
   - venta: hora del correo, con la publicación como límite (`lot.acquired_at <= post.posted_at`);
   - depósito: hora de la publicación;
   - consumo de fabricación: hora del evento.

   Desempate determinista: `(hora, tipo, clave)`. Es el orden que ya usa `cost_basis`.
2. Los candidatos de una venta son los lotes abiertos con la **misma** `lot_key` y adquiridos antes
   de la publicación, en orden de adquisición (FIFO).
3. La asignación entre candidatos es una **convención** (las materias primas son fungibles). Su
   confianza se calcula en §5, no se supone.
4. Las ventas parciales consumen solo las unidades vendidas. Las compras parciales (varias compras
   para una entrada) son lotes distintos con el mismo `intent_id`.
5. Las compras anteriores al periodo forman parte del libro: el motor recorre **todo** el histórico,
   y el periodo solo filtra qué asignaciones se **informan** (igual que `report` en `cost_basis`).
6. Es determinista e idempotente: la misma evidencia da el mismo libro, byte a byte (§8.3).

### 3.3 Posición = agrupación por intención

- `intent_id` es el `decision_id`/`opportunity_id` que el addon escribe en el diario o la clave de la
  entrada de la lista de compra.
- Hoy `my_buys` no lo guarda: se añade como tabla lateral (§9). Mientras falte, la posición es
  `(market, character, item_id, suffix, buy_for)`, **nunca** una ventana de 60 minutos (T08).
- Una posición guarda `planned_units`, `planned_max_price` y `planned_target` cuando la entrada los
  tenga, `bought_units` (suma de lotes) y `fill_ratio` (T10).
- Una posición es una **vista** sobre `Ledger`, no una tabla: no guarda cifras derivadas que puedan
  desincronizarse.

---

## 4. Procedencia y coste desconocido

| provenance | Coste | cost_status | Evidencia |
|---|---|---|---|
| `bought_broker` | Precio del buyLog (total si existe) | `known` | `my_buys` "buy tab" |
| `bought_won_mail` | Bruto de la factura "Auction won" | `known` | `my_won_mails` sin compra enlazada |
| `bought_ledger` | `ah_buy` del libro de oro con `item_id` | `derived` | `gold_ledger` |
| `bought_manual` | Lo que escribió el usuario | `declared` | `my_buys` "manual" |
| `crafted` | Suma de los lotes de reactivos consumidos; `unknown` si alguno es desconocido | `known`/`unknown` | Evento de fabricación (fase addon) |
| `loot` | 0 de caja **solo con evidencia** (registro de botín) | `known` (0) | Addon, fase posterior |
| `farmed_declared` | 0 de caja declarado por el usuario | `declared` | Ajuste "I farm this item" |
| `transfer_in` | El del lote padre | El del padre | `mail_out` + `mail_in` |
| `received_other` | Desconocido | `unknown` | Correo o comercio de terceros |
| `opening_balance` | Desconocido | `unknown` | Primera foto de inventario antes del primer evento |
| `unexplained` | Desconocido | `unknown` | Sobrante en la conciliación con la foto |
| `other` | Desconocido | `unknown` | Cualquier otra entrada sin evidencia de coste |

Reglas:

- **Cero solo con evidencia de cero** (`loot` registrado, `farmed_declared`). Sin evidencia, el
  coste es `unknown`, nunca 0 (T04 y T14).
- Los lotes recolectados o declarados como farmeados no entran en el "Realised trading profit" de
  inversiones. Sus ventas aparecen como **Net sales** con la nota "no cash cost (declared)" (T14a).
- **Nunca se usa un coste estimado para el beneficio realizado.**
  - El coste de reposición del addon (`CraftCost.lua`, `craftfloor.py`) y los precios de mercado
    nunca son el `unit_cost` de un lote.
  - Un rango de coste reconstruido (apertura, transferencia inferida) se muestra como rango
    **estimado**, nunca como un hecho.
- Fabricación: un evento consume lotes de reactivos del mismo personaje (FIFO) y crea el lote
  `crafted`. Los reactivos `buy_for='craft'` quedan como `consumed`, no abiertos (T16, F8). Hasta
  que exista el evento, se mantiene la regla actual de `cost_basis`: no son lotes vendibles.

---

## 5. Confianza de la atribución

| Nivel | Condición | ¿Realizado? |
|---|---|---|
| `exact` | Correo conciliado `unique`/`exact` con su publicación, y un solo lote abierto con unidades en la clave, sin `opening_balance`/`unexplained` y con conservación cuadrada | Sí |
| `consistent` | Conciliación `unique`/`exact`; todos los candidatos tienen coste conocido; FIFO entre ellos | Sí (detalle "FIFO") |
| `mixed` | Entre los candidatos hay coste desconocido (apertura, sin explicar), un `capture_gap` que se solapa con la ventana, una transferencia inferida o `variant` desconocido con más de una variante | **No**: "Cannot attribute this sale with certainty", rango [mín, máx] como **estimación** |
| `unattributed` | Correo `ambiguous`/`unknown`, `suffix_conflict`, venta de otro personaje sin transferencia o ingresos desconocidos | **No**: solo Net sales "not attributed" |

- El **depósito perdido sigue la atribución** de las unidades publicadas (T19). Con `consistent`,
  va al lote o lotes FIFO. Con `mixed` o `unattributed`, queda en "Lost deposits — not attributed"
  a nivel de cuenta: cuenta en la cuenta, pero no en ninguna posición.
- `capture_gap`: los huecos de `ownresults.log_gaps` se guardan como intervalos por personaje
  (tabla lateral, §9). Una venta cuya ventana de candidatos se solapa con un hueco es como mucho
  `mixed` (T06).

---

## 6. Vocabulario canónico (UI en inglés, exacto)

Cada cifra lleva `kind`: `realised`, `at_cost`, `estimate` o `unknown`. Ninguna tarjeta suma
cifras de tipos distintos.

| Término (UI) | Definición | kind |
|---|---|---|
| **Gross sales** | Σ `gross` de las ventas confirmadas por correo con bruto conocido. Las de bruto desconocido se cuentan aparte (unidades) | realised |
| **Net sales** | Σ (`gross − cut`) con ambos conocidos (el corte del correo). Nunca `money − deposit` = 0 cuando el oro ya se retiró (T17) | realised |
| **Realised trading profit before lost deposits** | Σ `alloc.qty × (net_per_unit − unit_cost)`, solo para asignaciones `exact`/`consistent` con neto y coste conocidos | realised |
| **Lost deposits** | Σ depósitos perdidos confirmados: publicación con depósito conocido y unidades expiradas o canceladas confirmadas por correo. Un depósito de unidades todavía publicadas, o devuelto con la venta, **no** es pérdida | realised |
| **Net realised profit** | Realised trading profit before lost deposits − Lost deposits del mismo ámbito (en una posición, solo los atribuidos a ella; en la cuenta, también los no atribuidos) | realised |
| **Cash flow** | Entradas − salidas de oro del periodo (libro de oro si existe; si no, Net sales − depósitos pagados − compras). **No es beneficio**: sustituye a "Made in 7 days" | realised (caja) |
| **Capital at cost** | Σ `units_open × unit_cost` de los lotes de coste conocido, desglosado en held · listed · in transit. Las unidades de coste desconocido se muestran aparte ("N units, cost unknown") | at_cost |
| **Estimated exit value** | Valor de liquidación de las unidades abiertas de coste conocido al mercado actual, tras el corte del mercado del lote (`sellmodel.liquidation_value`) | estimate |
| **Estimated total result** | Net realised profit + (Estimated exit value − Capital at cost) | estimate |

Reglas que se derivan:

- **No hay pérdida ficticia de inventario que sigue en posesión.** "Stuck"/"Failed" es un estado
  operativo, no una cifra. Earthroot: Net realised profit = −8.604 (solo depósitos) y Capital at
  cost = 159.174, no "−167.778 lost" (T20).
- **Cobertura incompleta visible:** junto a cualquier cifra realizada se muestran las unidades
  vendidas de coste desconocido, sin atribuir y con ingresos desconocidos (§10).
- Las etiquetas "Profit made", "Made in 7 days", "Money won / lost" y "Not yet made" desaparecen
  (T26).

---

## 7. Break-even canónico

```
break_even_unit = ceil( (acquisition_cost + confirmed_lost_deposits − confirmed_net_sales)
                        / (remaining_units × (1 − cut)) )
```

- `acquisition_cost`: coste de los lotes de la posición (solo `known`/`declared`). Si alguno es
  `unknown`, el resultado es **none** (no se calcula con 0).
- `remaining_units = 0` → **N/A**.
- Numerador ≤ 0 → **"recovered"** (nunca un precio negativo).
- `cut`: el del mercado del lote (5 % facción, 15 % neutral).
- Se redondea **hacia arriba** al cobre.
- Con `next_deposit_est` (estimación), el valor sube en `next_deposit_est / remaining_units` y se
  etiqueta como estimación.

Comprobaciones (oráculo `eco46_book.break_even_unit`, pruebas `test_t21_*`, `test_t28_*` y
`test_break_even_edge_cases`):

- **Earthroot:** 4.302 uds × 37c = 159.174, depósitos perdidos 8.604, corte 5 % y sin ventas:
  167.778 / (4.302 × 0,95) = 41,05 → **42c**.
- **T21:** (100.000 + 200 − 57.000) / (50 × 0,95) = 909,5 → **910**.
- **Estimated exit value** de Earthroot a 44c: 179.824. **Estimated total result:**
  179.824 − 159.174 − 8.604 = **12.046** (estimación).

---

## 8. Conciliación, duplicados e idempotencia

### 8.1 Fuentes de compra y deduplicación

- **Prioridad:** `my_buys` (buyLog) > `my_won_mails` sin enlazar > `gold_ledger.ah_buy` con
  `item_id` sin ninguno de los anteriores.
- Un correo ganado enlazado (`wonmails`, `link_state='linked'`, `one_purchase`) **no** crea un
  segundo lote (T05).
- Un `ah_buy` se empareja con un lote existente (mismo personaje, misma hora ±60 s e importe igual a
  qty × precio ±qty c por redondeo, F18). Si se empareja, no crea lote.

### 8.2 Duplicados de eventos

| Riesgo | Regla |
|---|---|
| Correo leído dos veces (antes del addon 1.7.0) | `my_mail_skipped` (ya existe): no es un evento |
| Publicaciones con la misma clave | `ident`/`seq` (ya existe, PR 5) |
| Dos compras idénticas en el mismo segundo sin `seq` | Un lote, con aviso `possible_merged_purchase` si el `ah_buy` del libro de oro suma más (T24). Con `seq` (fase addon), dos lotes |
| Correo ganado y buyLog de la misma compra | Enlace `one_purchase` (ya existe) |
| Reimportación del mismo fichero | Claves únicas de origen (`evidence_ref`) en cada tabla de evidencia; el motor no tiene estado propio |

### 8.3 Reimportaciones idempotentes

- El motor es una **función pura** de las tablas de evidencia. Reimportar el mismo fichero no cambia
  ninguna fila de evidencia (las claves únicas ya existen) y, por tanto, no cambia el libro.
- Prueba en ECO-01b: dos `allocate` sobre la misma base tienen el mismo digest, y otra vez tras
  reimportar.
- Si en el futuro se guarda una caché de asignaciones (stats.db), lleva `policy_version` y el digest
  de la evidencia, y se recalcula cuando cambian. Nunca es la fuente de verdad.

### 8.4 Comprobaciones de conciliación (ECO-01d)

- **Conservación por lote:** `qty = sold + listed + held + in_transit + consumed + unaccounted`.
  `unaccounted ≠ 0` crea un `inv_reconcile_issue` (shortfall/surplus) y un aviso visible (T27).
- **Caja frente al libro:**
  - Σ `ah_buy` frente al coste de los lotes comprados;
  - Σ (`ah_deposit − ah_deposit_back`) frente a Lost deposits + depósitos de lo publicado.

  La diferencia se muestra, no se reparte.
- Las tres comprobaciones entran en `checks.py`/Validation center, con su prueba.

---

## 9. Datos y migración (aditiva y reversible)

**Primera versión sin migración.**

- `lots.allocate` se calcula al leer, a partir de `my_buys`, `my_posts`, `my_auction_results`,
  `my_won_mails`, `my_inventory`, `gold_ledger` y `dj_decision`.
- Esto basta para los P0: ECO-04/T01, coste 0/T04, "Not yet made", My flips/T13/T20 y depósitos/T18.

**Lo que sí necesita datos nuevos** va en tablas **laterales nuevas** de addon.db, un paso de
`migrations.py` por tabla (versión ≥ 32):

| Tabla | Para | Caso |
|---|---|---|
| `inv_snapshot (region, character, market, item_id, suffix, location, count, taken_at)` | Historial de fotos de inventario (hoy `my_inventory` guarda solo la última) → `opening_balance`, transferencia inferida | T07, T12 |
| `buy_intent (buy_id, intent_id, intent_kind, planned_units, planned_max_price, planned_target)` | Posición por intención y compras parciales | T08, T10 |
| `capture_gap (region, character, log, from_at, to_at, detected_at)` | Huecos del buyLog/postLog que hoy solo son avisos | T06 |
| `farm_declaration (region, item_id, suffix, declared_at, note)` | `farmed_declared` | T14a |

**Reversibilidad:**

- Solo `CREATE TABLE`/`CREATE INDEX`. Ningún `ALTER` de tablas existentes y ningún dato existente
  reescrito.
- Una versión anterior de la app ignora las tablas nuevas.
- La vuelta atrás es `DROP TABLE` de las tablas laterales; se documenta en el paso, y
  `backup.py` hace la copia antes de migrar.
- Las tablas `inv_lot`/`lot_allocation` del informe 46 §6.1 **no** se crean en ECO-01b. Solo se
  añadirían como caché recalculable en stats.db si el rendimiento lo exige (medirlo primero).

**Fase addon (posterior, fuera de ECO-01):**

- `seq` y total en el buyLog (T24);
- `MAIL_SEND` / toma de adjuntos con remitente (T11);
- evento de fabricación (T15);
- registro de botín (`loot`);
- `variant`.

---

## 10. Cobertura y presentación de lo incompleto

`Ledger.coverage` por ámbito (cuenta, mercado, posición y periodo):

- `% sold units with known cost` (atribución ≥ `consistent`);
- `% realised at ≥ consistent`;
- unidades vendidas `mixed`, `unattributed`, con ingresos desconocidos y con coste desconocido,
  cada una con sus Net sales;
- Lost deposits no atribuidos.

Presentación:

- Con cobertura < 80 %, las cifras realizadas llevan el aviso "Incomplete: N units with unknown
  cost".
- Ninguna cifra se oculta por falta de cobertura. Solo se etiqueta.

---

## 11. Plan de PR y dependencias

```
ECO-01a (esta rama: pruebas T01–T29 + este diseño)
   └─► ECO-01b  motor lots.py (extiende accounting.cost_basis)
          ├─► ECO-01c  pantallas, una por PR:
          │      c1 Portfolio + tarjeta de Today (Home)
          │      c2 My flips
          │      c3 Results (Overview / Profit)
          │      c4 etiquetas y tarjetas (T26), test_portfolio.py:14
          └─► ECO-01d  conciliación, comprobaciones y documentación
                   (conservación por lote, caja frente al libro de oro, cobertura,
                    Formulas & methodology, tablas laterales de §9)
B2b "committed capital"  ◄── depende de ECO-01b (Capital at cost con listed) y de c1
Positions (UX-PO-02) e I-05 por posición ◄── ECO-01b + c1..c4 + d, y T01–T29 en verde
Fase addon (seq, correo entre personajes, fabricación, botín) ◄── independiente; habilita los
   casos "not testable yet"
```

**ECO-01b — motor.**

- `lots.py` con `allocate`, `Lot`, `Allocation`, `LotState`, `coverage` y `break_even_unit`.
- `cost_basis` reimplementado sobre `allocate`, con la misma salida y sus pruebas en verde.
- Pruebas que pasan de `xfail` a normales: T02 (libro), T05, T07 (libro) y las pruebas del motor
  (identidad, confianza, idempotencia, conservación sin fotos).
- Sin cambios de pantallas.
- Criterio de merge: suite completa, ruff, mypy (`lots.py` en `files` de mypy) y digest estable.

**ECO-01c — pantallas.**

- Cada PR cambia **una** pantalla para que lea `lots.Ledger`, quita su FIFO propio y pasa sus
  `xfail` a normales:
  - c1: T01, T03, T04, T07, T13, T16, T17, T18, T20 (Portfolio), T22, T23 (Portfolio);
  - c2: T01, T02, T03, T07, T08, T09, T13, T19, T20, T23 (My flips);
  - c3: Results;
  - c4: T26 y T25 (cifra única, cuando las tres pantallas estén migradas).
- Interruptor de vuelta atrás por pantalla durante un periodo, con comparación de lo antiguo frente
  a lo nuevo, como `outcomes.compare_legacy`.

**ECO-01d — conciliación, comprobaciones y documentación.**

- Tablas laterales de §9 (migraciones aditivas con su prueba en `test_migrations.py`).
- `capture_gap` (T06), `inv_snapshot` (T07 con historial, T12) y `buy_intent` (T08, T10).
- Comprobaciones de §8.4 (T27) y cobertura en pantalla.
- Methodology / ayuda.

---

## 12. Estado de los casos tras ECO-01a

| T | Prueba hoy | Qué falla hoy / por qué no se puede probar |
|---|---|---|
| T01 | Libro: pasa · Portfolio, My flips: xfail | ECO-04 (claves de sufijo) |
| T02 | Libro, My flips: xfail | Sin comprobación de `suffix_conflict` |
| T03 | Libro: pasa · Portfolio, My flips: xfail | FIFO sin mercado ni personaje |
| T04 | Libro: pasa · Portfolio: xfail | Coste desconocido = 0 |
| T05 | Libro: xfail | Los correos ganados no crean lotes |
| T06 | Detección: pasa · confianza: no se puede probar | El hueco no se guarda |
| T07 | Libro, Portfolio, My flips: xfail | Sin existencias de apertura |
| T08 | My flips: xfail | Agrupa por 60 min; sin `intent_id` |
| T09 | Libro, Portfolio: pasa · My flips: xfail | "Unsold" = pérdida realizada |
| T10 | No se puede probar | Sin unidades previstas enlazadas a compras |
| T11, T12 | No se puede probar | Sin registro de correo entre personajes ni historial de fotos |
| T13 | Libro: pasa · Portfolio, My flips: xfail | La venta de otro personaje cierra mi lote |
| T14 | b: pasa · a: no se puede probar | Sin declaración de farmeo |
| T15 | No se puede probar | Sin evento de fabricación |
| T16 | Libro: pasa · Portfolio: xfail | Los reactivos de fabricación quedan como lotes abiertos |
| T17 | Libro: pasa · Portfolio: xfail | Neto desconocido = 0 |
| T18 | Libro, My flips: pasa · Portfolio/Home: xfail | Depósito leído del correo |
| T19 | consistent: pasa · mixed: xfail | Depósito al flip más antiguo sin regla |
| T20 | Depósitos y capital: pasa · My flips "lost" y Portfolio depósitos: xfail | Capital vivo como pérdida |
| T21 | Pasa (realizado y capital) + oráculo de break-even | Capital recuperado: sin función todavía |
| T22 | Portfolio: xfail | Las unidades publicadas no son capital |
| T23 | Libro: pasa · Portfolio, My flips: xfail | Orden por correo y no por publicación |
| T24 | Sin `seq`: pasa · con `seq` y libro de oro: no se puede probar | Sin `seq` ni cuadre con el libro de oro |
| T25 | xfail | Tres motores con cifras distintas |
| T26 | xfail (estática) | Etiquetas engañosas |
| T27 | No se puede probar | Sin libro por lote |
| T28 | Pasa (oráculo) | — |
| T29 | Pasa (`flipsupport.evaluate` con las unidades de la posición) | La revalidación por posición llegará con Positions |
