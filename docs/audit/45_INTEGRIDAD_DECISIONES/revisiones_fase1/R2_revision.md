# Revisión independiente — PR #158 (R-02: las compras automáticas comprueban de nuevo la edad de los datos en Ask price y en Confirm)

- **SHA revisado:** `85811767afc499ce7ce226164097562c674af9b3` (rama `claude/integrity-r2-buy-expiry`)
- **Base:** `claude/integrity-r1-live-check` (= `de93938`, PR #157); diff solo contra esa base (2 commits: `049a5a3`, `8581176`)
- **Veredicto:** **APPROVE WITH REMARKS**

## Resumen

Diagnóstico del PR confirmado: en la base, `Buy:Start` y `Buy:Confirm` solo comprobaban la cotización (30 s), el límite de precio, las unidades y la compra abierta; la edad (6 h, `buylist.AUTO_MAX_AGE_H`) solo se comprobaba en la exportación del app, así que un Data.lua cargado a las 5 h 59 min permitía comprar horas después.

La corrección:
- App: exporta `autoFlip = { maxAgeH = N }` desde el ajuste `flip_auto_max_age` (broker_export.py:326-332, 392, 576-578; test `test_auto_flip_age_export.py` comprueba que el valor de Settings llega al Data.lua).
- Addon: `Buy.AutoExpired(e, now)` (Buy.lua:567-585) solo para `source == "flip"`; edad = `marketSnapshotAt` del mercado (la misma que usa `buylist.auto_checks` en el app y la que muestra la pestaña Buy); edad desconocida (sin hora de escaneo o fichero antiguo con solo hora de escritura, `kind ~= "scan"`) → rechazo (fail closed).
- Se comprueba en **Ask price** (Buy.lua:520-524, antes de las ramas commodity e item, sin llamar al juego) y **otra vez en Confirm** (Buy.lua:598-599), en una rama distinta y con mensaje distinto del límite de 30 s de la cotización. El botón Ask price se atenúa con el motivo (BuyUI.lua:973) y la decisión muestra "TOO OLD" (BuyUI.lua:216-220); la UI se refresca cada segundo (BuyUI.lua:699), así que el botón se atenúa solo al cruzar el límite.

Distinción pedida por el PO: recomendación automática (`flip`) → bloqueada; compra manual (`list`) y materiales de crafting (`craft`) → solo muestran la edad, sin bloqueo. Correcto y cubierto por tests. Entradas sin `source` se exportan como `list` (broker_export.py:604).

## Vías de compra revisadas
| Vía | Resultado |
|---|---|
| Commodity: Ask price (`StartCommoditiesPurchase`) | bloqueada si > límite o edad desconocida (test) |
| Commodity: Confirm (`ConfirmCommoditiesPurchase`) | recomprobado; rechazo aunque la cotización tenga < 30 s (test) |
| **Gear / no commodity (`PlaceBid`)**: Ask price | bloqueada (verificado con sondeo propio, **sin test en el PR**, P2-1) |
| **Gear: Confirm** (sin límite de 30 s) | recomprobado; ej. pedido con datos de 1 h y confirmado 6 h después → rechazado (sondeo) |
| Botón "Buy max"/cantidad (BuyUI.lua:567) | pasa por `Buy:Start` → cubierto |
| Otras llamadas a `PlaceBid`/`Confirm…Purchase` en el addon | ninguna fuera de `Buy:Confirm` (Ledger/Diag solo enganchan/trazan) |
| Compras desde la UI de Blizzard u otro addon | fuera del alcance del addon (no se pueden bloquear) |

## Hallazgos

### P0
Ninguno.

### P1
Ninguno.

### P2

**P2-1 — Falta un test de la vía gear (`PlaceBid`).** Los 9 tests nuevos solo usan commodities (2589). La vía item es la más expuesta porque **no tiene límite de 30 s** entre Ask y Confirm: solo la recomprobación de R-02 la protege. Mi sondeo (entrada Pathfinder Hat del fixture con `source = "flip"`) confirma que funciona: datos a 7 h → Start rechazado; 6 h − 1 s y Confirm 2 s después → rechazado, 0 compras; 1 h y Confirm 6 h después → rechazado. *Fix:* añadir esos casos a `addon/tests/test_buy_expiry_r02.py` reutilizando `BuyAndInventoryTest.hat/item_results` (test_price_broker.py:1419-1430) y comprobando `len(self.mock.purchases) == 0`.

**P2-2 — Mensaje engañoso justo después del límite.** `ns.FormatAge` redondea a 0,1 h (Core.lua:302-303): con 6 h + 1 s el texto dice "its market data are 6.0 h old (limit 6 h)" (visto en el sondeo), que parece contradictorio. *Fix:* en Buy.lua:581-582 decir "older than the limit (6.0 h old, limit 6 h)" o formatear con minutos cuando la diferencia sea < 0,1 h.

**P2-3 — Traza de rechazo en Confirm sin el código `autoAge`.** En Start la traza es `why = "autoAge"` (Buy.lua:522), pero en Confirm el rechazo va por la ruta común `Buy.Trace("refused", TraceOf(p, { why = why }))` (Buy.lua:607) con el **texto completo** como `why`. El cuerpo del PR afirma "Refusals go to the buy trace (refused, why autoAge)": solo es cierto para Ask price. *Fix:* en la rama de Buy.lua:598 guardar un código (`code = "autoAge"`) y añadirlo a la traza, o corregir el cuerpo del PR; test que lea `buyTrace`.

**P2-4 — Límite por mercado, no por artículo.** Declarado en el PR (igual que B1). Sin acción en fase 1.

**P2-5 — App nuevo + addon antiguo.** El addon antiguo ignora `autoFlip`; el hueco sigue hasta actualizar el addon. Mitigado porque los flips automáticos están desactivados por defecto (presupuesto 0 desde B1) y declarado en el PR. Recomiendo que la nota de versión diga que activar flips automáticos exige el addon nuevo.

## Calidad de los tests
- 9 tests nuevos en el addon + 1 en el app; cubren Ask a las 7 h tras cargar a las 5 h (sin llamada al juego, botón atenuado, TOO OLD), Ask dentro del límite, Ask a 6 h − 1 s y Confirm 2 s después con cotización válida (rechazo, sin "30 s" en el mensaje, `inflight` nil), Confirm dentro del límite, entradas propias, craft, edad desconocida, fichero antiguo y límite del app.
- No tautológicos: mutación quitando la comprobación de Confirm (`elseif false`) → **falla** `test_confirm_is_refused_when_the_data_age_crosses_the_limit_after_ask`.
- El fixture compartido `SHOPPING` ahora incluye `snapshotTimes`/`marketSnapshotAt` (test_price_broker.py:818-822): necesario porque sin hora de escaneo los flips automáticos se rechazan por diseño; no oculta regresiones (la suite completa sigue verde).
- xfails estrictos: los 5 de fase 2 siguen como expected failures.

## Compatibilidad, migraciones, rollback, metodología
- Sin migración, sin cambio de SavedVariables; campo nuevo aditivo en Data.lua (`autoFlip`), ignorado por addons antiguos; addon nuevo sin el campo → 6 h por defecto.
- App antiguo sin horas de escaneo + addon nuevo → todo flip automático rechazado (fail closed), manual/craft sin cambios. Correcto.
- Metodología (methodology.py:319-323, docs regenerados) y ayuda del ajuste (tuning.py:618-624) actualizadas; distingue explícitamente la edad de la evidencia y los 30 s de la cotización. Textos de UI en inglés.
- Rollback: revertir los dos commits. Correcto.
- Cifras del cuerpo del PR verificadas (736 OK + 5 xfail; 1560 passed; ruff limpio). La única afirmación inexacta es la de la traza (P2-3).

## Resultados de tests (worktree propio en `8581176`)
- Addon: `python -m unittest discover -s addon/tests` → **Ran 736, OK (expected failures=5)**.
- App: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` → **1560 passed**; `ruff check .` → limpio.
- Sondeo gear propio (no comiteado): 3 escenarios, 0 compras en todos.

## Nota sobre el apilamiento
Este PR está apilado sobre #157 (R-01), que tiene un P1 (modo Undercut). Los cambios de #158 no tocan esa zona; el arreglo de #157 no debería requerir reescribir este PR más allá de un rebase.

## Re-revisión (cabeza `e64b9a1`)

- **SHA revisado:** `e64b9a1324a881adf7cfb708fd313923250a2871` (merge `8c9ad4e` de `5ded2ac` + commit `e64b9a1`)
- **Veredicto:** **APPROVE WITH REMARKS** — sin regresiones, sin P0/P1.

- **Merge `8c9ad4e`:** limpio; respecto a `8581176` solo trae los 4 ficheros de `5ded2ac` (Data.lua, test_live_check_r01.py, methodology.py/.md); no toca Buy.
- **P2-3 cerrado:** en `Buy:Confirm` (Buy.lua:593-608) el rechazo por edad guarda `whyCode = "autoAge"` y la traza usa `why = whyCode or why`; el resto de rechazos conserva el texto (sin cambio). Test nuevo lee `buyTrace` y exige `"autoAge"` en el último `refused`.
- **P2-2 cerrado:** mensaje "its market data are older than the limit of %g h (%s old)" (Buy.lua:581-582); ya no parece contradictorio a 6 h + 1 s. Tests ajustados a ese texto.
- La lógica de bloqueo (Start/Confirm, `AutoExpired`, fail closed, solo `source == "flip"`) no cambia.
- Siguen abiertos (P2): P2-1 (sin test de la vía gear/`PlaceBid`), P2-4, P2-5. Nuevo P2 menor: el cuerpo del PR dice "736 OK" (ahora 737) y hereda la base #157.

**Tests (worktree propio en `e64b9a1`):** addon **Ran 737, OK (expected failures=5)**; app **1560 passed**.
