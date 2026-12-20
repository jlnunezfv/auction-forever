# Revisión independiente — PR #159 «Bloqueo de flips automáticos» (report 45 §18)

- Rama: `claude/integrity-autoflip-lock`, commit `1f3029b`
- Base: `claude/integrity-r2-buy-expiry` (`e64b9a1`), diff `e64b9a1..1f3029b` (17 ficheros, +551/−29)
- Tipo: revisión de solo lectura (sin push, commits ni comentarios en GitHub)
- Fecha: 20-12-2026

## Veredicto: **APPROVE WITH REMARKS**

No he encontrado ningún camino que se salte el bloqueo, ni en la app ni en el addon. La protección
está centralizada (`autoflip_lock.LOCKED` en la app y `Buy.AUTO_FLIPS_LOCKED` en el addon). Es
una constante del código, no un ajuste, y tiene doble guarda en cada lado. Las observaciones son
de calidad de tests y de UX/documentación. Hay un P1: cuatro tests de B1 se han quedado vacíos
(pasan por el bloqueo, no por la regla que dicen comprobar). Conviene corregirlo antes del merge,
porque el PO pidió expresamente conservar los tests de la lógica futura de flips automáticos.

## Verificación ejecutada

| Comando | Resultado |
|---|---|
| `cd downloader && python -m pytest -q -p no:cacheprovider tests` | **1573 passed** (160 s) |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` | Success: no issues found in 59 source files |
| `cd addon/tests && python -m unittest discover -s .` | **746 tests OK** (5 expected failures, ya existentes) |
| Parseo Lua (lupa) de `autoFlip = { maxAgeH = 6, locked = true, }` | OK (`maxAgeH=6`, `locked=true`); la forma sin bloqueo `{ maxAgeH = 6, }` también parsea |

Mutaciones de control (en copias en `/tmp`, el worktree no se ha tocado):

- Addon: quitar el bloqueo de `Buy:Confirm` (volver a solo `AutoExpired`) → `test_autoflip_lock` **falla** (1 fallo). Quitarlo de `Buy:Start` → **falla** (1 fallo). Los tests del addon detectan de verdad la regresión.
- App: anular `auto_checks`, presupuesto y «entrada manual gana» en `buylist.plan` con `LOCKED=True` → `test_B_automatic_buy_list_holds_back_a_flip_missing_one_guarantee[*]` y `test_guard_manual_entry_wins_over_the_flip_of_the_same_key` **siguen pasando (4/4)**. Con `LOCKED=False`, los mismos 4 **fallan**. Ver P1-1.

## Búsqueda de caminos que se salten el bloqueo

**App (`downloader/auction_forever`)**

- Solo hay un productor de entradas `source="flip"`: `buylist.plan` (buylist.py:216). Todo `Data.lua` sale de `broker_export.export → collect → shopping → buylist.plan`. Los llamadores son `statsjob.export_after_download` (descarga, background y headless), `page_settings` (Send to addon) y `listsync` (cada cambio de lista o ajuste). No hay otro escritor de `shopping`.
- Guarda 1: en `plan`, el motivo es `LOCKED_REASON` antes de cualquier otra comprobación (buylist.py:195-197).
- Guarda 2: filtro final de `rows` (buylist.py:245-246).
- Guarda 3: `to_lua` descarta `source=="flip"` (broker_export.py:600-602).
- `my_shopping` no tiene columna `source`: todo lo que entra por `add_shopping` (Flips → «Add to the buy list», aceptación manual) sale como `"list"`. `listsync` solo sincroniza tablas de listas. Una restauración de backup o una importación de configuración no pueden inyectar entradas `flip`.
- Ajustes: `flip_auto_buy_list` solo apunta a `flipping.AUTO_BUY_LIST`, nunca a `LOCKED` (lo comprueba `test_the_lock_is_on_and_is_not_a_setting`). Presets, Reconfigure, config.json editado a mano, ajuste antiguo y migración B1 solo pueden cambiar el valor del ajuste, que ya no tiene efecto.
- Settings Simple no tiene opción de flips automáticos; solo tiene el selector de presupuesto manual, que no se ve afectado.
- `outcomes.plan`, `sellplan`, `sellqueue` y `reconfigure.plan` no tocan la lista de compra.

**Addon (`addon/PriceBrokerForever`)**

- Las únicas llamadas de compra (`StartCommoditiesPurchase`, `ConfirmCommoditiesPurchase` y `PlaceBid`) están en `Buy:Start` (Buy.lua:565) y `Buy:Confirm` (Buy.lua:657-659). Diag.lua solo las nombra para engancharse a ellas.
- `Buy:Start` llama a `AutoBlocked` **antes** de separar commodity e item. Así que el bloqueo también cubre las subastas de item (no commodity) (Buy.lua:531-535).
- `Buy:Confirm` vuelve a comprobarlo para los dos tipos (`kind=="item"` y commodity) (Buy.lua:630-632).
- «Ask price again» pasa por `Buy:Start`. `/pbf buy bought|failed` y los botones It arrived / It did not arrive solo resuelven una compra ya abierta; no compran.
- No hay keybinds, quick buy ni otro punto de entrada. TestCenter y UI.lua solo leen el estado.
- `pending` no se persiste entre `/reload`, así que no puede quedar una cotización de antes de actualizar el addon.
- Ningún `Data.lua` puede levantar el bloqueo: `AutoLocked` no lee `app.autoFlip.locked` (test `test_a_data_lua_cannot_lift_it`).
- Las entradas automáticas siguen siendo `"flip"` en la lista y en la sección «Flips found by the app»; no se convierten en manuales (test `test_the_automatic_entry_stays_automatic` y su equivalente Python).

## Hallazgos

### P1

**P1-1 — Cuatro tests de reglas de B1 se han quedado vacíos: pasan por el bloqueo, no por la regla.**
`downloader/tests/test_integrity_app.py:486` (`test_B_automatic_buy_list_holds_back_a_flip_missing_one_guarantee`, 3 parametrizaciones) y `downloader/tests/test_integrity_app.py:517` (`test_guard_manual_entry_wins_over_the_flip_of_the_same_key`) usan `auto_on` pero no `unlocked`. Con `LOCKED=True`, `plan` no emite ningún flip, así que `exported(..., "flip") == []` y «solo la fila list» se cumplen siempre. Lo he demostrado: con la edad, el soporte, el presupuesto y la regla de «entrada manual gana» anulados, los 4 pasan; con `LOCKED=False`, fallan. El PO pidió conservar los tests de la lógica futura de flips automáticos, y estos ya no protegen nada.
*Arreglo:* añadir `unlocked` a las dos firmas. Mejor aún, hacer que `auto_on` (test_integrity_app.py:457) dependa de `unlocked` o lo aplique, como ya hace `test_buylist_b1.py` con un fixture `autouse`. Opcionalmente, añadir a cada test un control positivo (que el mismo flip con la guarantee satisfecha sí sale) para que no pueda volver a quedarse vacío.

### P2

**P2-1 — Los ajustes de presupuesto y de edad de los flips automáticos siguen editables y no explican el bloqueo.**
`downloader/auction_forever/gui/settings_analysis.py:79` (`LOCKED_KEYS = ("flip_auto_buy_list",)`). `flip_auto_budget` y `flip_auto_max_age` (tuning.py:615 y 621) siguen activos y sin aviso, y el test lo fija como intencionado (`test_autoflip_lock.py`, `assert tab.editors["flip_auto_budget"].isEnabled()`). La docstring de `autoflip_lock.py` dice que «no tienen efecto mientras LOCKED», pero el usuario no lo ve. `flip_auto_max_age` sí tiene efecto en el addon (R-02) cuando se levante el bloqueo, así que editarlo tiene sentido. El presupuesto, en cambio, es inerte.
*Arreglo:* añadir `flip_auto_budget` a `LOCKED_KEYS` (deshabilitado, conservando su valor). Si se decide dejarlo editable, al menos añadir una línea en su `help`: «Sin efecto mientras los flips automáticos estén bloqueados».

**P2-2 — Una nota existente contradice el bloqueo.**
`downloader/auction_forever/gui/settings_analysis.py:82-88` (`LIMITED_BY["flip_auto_buy_list"]`). Con «Resale price must have sold recently» apagado, bajo la opción bloqueada aparece «Turn that check on to use it.», que es falso mientras dure el bloqueo.
*Arreglo:* en `_limits()`, no mostrar la nota de `LIMITED_BY` para claves de `LOCKED_KEYS` mientras `autoflip_lock.LOCKED` esté activo, o cambiar el texto por «…once automatic flips are unlocked».

**P2-3 — El README del addon no documenta el bloqueo.**
`addon/PriceBrokerForever/README.md:7-9` y `:251` siguen describiendo «Flips found by the app» como comprables. La documentación central (`autoflip_lock.py`, `methodology.md`, comentario en `Buy.lua`) está bien, pero el usuario del addon lee el README.
*Arreglo:* añadir un párrafo como este: «Automatic flips are locked (report 45 §18): entries in "Flips found by the app" from an older Data.lua show LOCKED; Ask price and Confirm refuse them. Add the item to your buy list in the app if you want it.»

**P2-4 — En el Buy tab, el aviso de bloqueo puede quedar tapado por otros avisos.**
`addon/PriceBrokerForever/BuyUI.lua:978`: `QtyProblem(...) or Buy.AutoBlocked(...)`. Con la cantidad vacía o inválida, la pista dice «Type how many to buy.» en lugar del bloqueo. Además, si `base` es falso (sin listados bajo el límite), `problem` es nil y la pista habla del precio. La tarjeta `Decision` sí muestra LOCKED, y Ask price está deshabilitado de todos modos, así que no hay riesgo de compra; solo es claridad.
*Arreglo:* evaluar primero `Buy.AutoBlocked(s.entry, now)` y calcularlo aunque `base` sea falso (`problem = s.state=="done" and Buy.AutoBlocked(s.entry, now) or (base and BuyUI.QtyProblem(...)) or nil`).

**P2-5 — Faltan tests para varios caminos que deben seguir funcionando o bloqueados.**
- Addon: no hay test del bloqueo en una **subasta de item** (`isCommodity == false`, camino `PlaceBid`). El código está bien porque el bloqueo va antes de la bifurcación, pero falta la regresión. Añadir a `addon/tests/test_autoflip_lock.py` un caso item: Start refusado; y con unlock → Start → relock, Confirm refusado sin `PlaceBid`.
- Addon: `NotAffectedTest` (test_autoflip_lock.py:96) solo prueba `Start` de una entrada `list`. Faltan **Confirm** de `list` y de `craft` con el bloqueo real (la compra completa debe llegar a `confirm`).
- App: no hay test con el bloqueo activo para el camino real `crafting.shopping_entries` dentro de `plan`, para el campo `budget` del selector manual en `Data.lua`, ni para la etiqueta «locked» de `page_portfolio.py:398`. `test_buylist_b1.py` aplica `unlocked` con `autouse`, así que su test de Portfolio y el de craft corren siempre desbloqueados. Añadir a `downloader/tests/test_autoflip_lock.py`: (a) un reagente de craft que sale con `source="craft"` y el bloqueo activo; (b) `export(..., budget=X)` → `budget = X` en el Lua; (c) que el texto «Automatic flips: locked» aparece en Prepared for addon.

**P2-6 — Que `BrokerTestCase` levante el bloqueo por defecto es aceptable, pero conviene hacerlo explícito.**
`addon/tests/test_price_broker.py:53` (`lift_auto_flip_lock = True`). No oculta una regresión real hoy: `TheLockTest` comprueba con una regex que el fuente diga `Buy.AUTO_FLIPS_LOCKED = true`, y las mutaciones de Start y Confirm se detectan. Pero cualquier test nuevo que herede de `BrokerTestCase` correrá desbloqueado sin saberlo.
*Arreglo (opcional):* invertir el valor por defecto (`False`) y activarlo solo en las clases de R-02 y en las de la mecánica de compra con entradas `flip`. Como mínimo, poner un comentario en `BrokerTestCase` que remita a `test_autoflip_lock.py`.

**P2-7 — Riesgo residual: el addon trata una entrada sin `source` como manual.**
`Buy.AutoLocked` solo bloquea `e.source == "flip"`; una entrada sin `source` se muestra y compra como `"list"`. En el historial disponible (que es superficial: grafted en `8af9d6b`), `to_lua` siempre ha escrito `source` y los flips automáticos (B1, `da180d4`) siempre llevaron `"flip"`, así que no he encontrado un `Data.lua` real que lo explote. No es accionable salvo que el PO quiera cubrir formatos anteriores a #90. En ese caso: tratar como bloqueadas las entradas sin `source` cuyo `formatVersion` sea anterior al que introdujo `source`.

## Comprobación del requisito del PO

| Requisito | Estado |
|---|---|
| Bloqueo total, no solo «off por defecto» | ✔ constante de código, 3 guardas en la app y 2 en el addon |
| Settings Advanced: visible, deshabilitado, explicación | ✔ (`flip_auto_buy_list`); ver P2-1 y P2-2 |
| Settings Simple | ✔ no hay opción automática; el selector manual no se ve afectado |
| Config importada, antigua, config.json editado a mano | ✔ tests parametrizados con control |
| Background, headless y export automático | ✔ `export_after_download` con control |
| Generación de la lista y export manual | ✔ `prepared`, `export` y `to_lua` con control |
| Addon con entradas antiguas: Ask price y Confirm | ✔ ambos, commodity e item (falta test de item: P2-5) |
| No se convierte en manual en silencio | ✔ tests en app y addon |
| Flips, compras manuales, aceptación manual, craft, selector de presupuesto y watchlist siguen funcionando | ✔ en código; cobertura parcial con el bloqueo activo (P2-5) |
| Conservar los tests de R-02 y de la lógica futura | ⚠ 4 tests vacíos (P1-1) |
| Reactivación solo por decisión explícita del PO | ✔ cambiar dos constantes con revisión; B2 no lo levanta |
| Documentación centralizada | ✔ `autoflip_lock.py`, `methodology.md`, `Buy.lua`; falta el README del addon (P2-3) |
