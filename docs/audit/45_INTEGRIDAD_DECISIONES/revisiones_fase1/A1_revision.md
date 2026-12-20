# Revisión independiente — PR #154 (A1: seguridad de la Sell queue)

- **SHA revisado:** `ede4cc52fc6331b70f0e1b0993e3fd3f4df20266` (rama `claude/integrity-a1-sell-queue`)
- **Base:** `claude/integrity-e0-harness` (PR #150). Diff revisado solo contra esa base (21 ficheros, +660/−129, solo `downloader`).
- **Decisiones del PO:** 9, 11 y 14 (informe 45 §16.1) + alcance A1 de §16.3.
- **Veredicto: APPROVE WITH REMARKS** (un P1 que conviene corregir antes del merge; no hay P0).

## 1. ¿Implementa lo que dice?

| Punto | Estado | Evidencia |
|---|---|---|
| D9: no exportar precios de cola | ✔ | `sellqueue.py:156-158` `price: None`. Única ruta de exportación: `broker_export.collect → sell_queue() (broker_export.py:400-411) → export_entries`. El statsjob (`statsjob.py:172`, `export_after_download`) usa la misma `collect`, así que tampoco exporta precios. Ningún otro módulo lee `my_sell_queue.price` (solo `kpisnapshot.py:67` lee `item_id`). |
| D9: conservar en BD, sin borrar ni convertir | ✔ | `ADD_SQL` no toca `price` en conflicto; migración 32 no toca filas; test `test_A_queue_price_is_kept_but_not_exported`, `test_rearm_keeps_a_stored_price…`. |
| D9: informar de que se usa Live | ✔ | `page_sellqueue.py:56-60, 76` (línea visible solo si hay precios guardados); columna renombrada "Stored price". |
| D11: botón masivo solo filas Sell | ✔ | `page_home.py:200-223`: todo lo que no sea `decision == "Sell"` va a `skipped` con su motivo. Las filas listadas (`myauctions.py:45-46`) nunca tienen advice "Sell", así que no se cuelan. |
| D11: resumen previo (nuevas, conservadas, omitidas, en conflicto) + Cancel | ✔ | `queue_summary` (`page_home.py:76-105`), `QMessageBox.question` con Cancel por defecto. Si no hay nada nuevo, no pregunta y lo dice. |
| D11: subastas publicadas → My auctions | ✔ (texto) | El resumen lo indica. Ver P2-1 para el menú contextual. |
| Doble alta de la primera fila | ✔ | `apply_queue` escribe cada fila una vez y envía una vez (`core.py:271-280`); `plan` deduplica ("twice in the list"). |
| D14: mercado de la fila | ✔ con matiz | My auctions → `market_key`; Today/In your bags → `sell_market` (solo si todos los personajes están en un único mercado conocido, `portfolio.py:176-182`); mercado desconocido → no se añade y se explica (`core.py:251-254`). Ficha: `ctx.market` (ver P2-2). |
| Sin sobrescritura silenciosa (E) | ✔ | `ADD_SQL` `ON CONFLICT … DO UPDATE … WHERE <hecho>`; mensaje "Already in the sell queue of …: kept as it is". |
| Re-armado (E2) | ✔ | `armed_at = excluded.added_at`, unidades nuevas, al final; `added` exportado = `armed_at` → addons viejos y nuevos cuentan desde el re-armado. |
| Atribución de posts | ✔ (app) | `POSTED_SQL` exige `p.market = q.market` (antes contaba posts sin mercado para cualquier entrada). Las limitaciones del addon están documentadas en el PR y en la metodología. |
| Confirmación de Clear (F7) | ✔ | `page_sellqueue.py:84-99`: cuenta, nombra el mercado, Cancel por defecto, borra solo el mercado mostrado (coherente con lo que lista la página). |
| Migración 32 | ✔ | `migrations.py:495-510`: aditiva (columna nullable), idempotente (comprueba la columna), comprueba recuento de filas; numeración 32 coherente con A0=33. `schema.py` crea `armed_at` en instalaciones nuevas. |
| Metodología | ✔ | `methodology.py` y `docs/methodology.md` actualizados; test `test_methodology_describes_the_queue_behaviour`. |
| Textos UI en inglés | ✔ | |
| Fuera de alcance respetado | ✔ | Sin cambios de addon; sin editor (A2b); C1/A0/A2a no tocados. |

Afirmaciones del cuerpo del PR verificadas: 10 xfail A1 de E0 convertidos en tests normales (A, A-b-rows, A-b-price, A-b-overwrite, A-b-confirm, A-b-double, E, E2, F7, market); no queda ningún `@e0(..., "A1")`. Recuentos de tests idénticos a los declarados.

## 2. Hallazgos

### P0
Ninguno. No he encontrado ninguna ruta por la que A1 haga publicar a un precio guardado ni en un mercado distinto del de la fila.

### P1-1 — Doble resta de unidades ya publicadas (cantidad equivocada; ahora alcanzable por A1)
- **Dónde:** `downloader/auction_forever/sellqueue.py:153-158` (`units = max(1, units - r["posted"])` junto con `added = armed_at`) frente a `addon/PriceBrokerForever/Queue.lua:35-58` (`Posted` cuenta los posts desde `e.added` y `UnitsLeft`/`IsDone` los restan otra vez).
- **Qué pasa:** la app exporta las unidades **restantes**, pero con el `added` original, y el addon vuelve a restar los mismos posts. Reproducido con el código real (export de la app + `Queue.lua` en lupa): entrada de 10 uds, 4 publicadas e importadas → export `units = 6`, `added = T0` → en el addon `UnitsLeft = 2` y `IsDone` es verdadero tras publicar solo 2 más (6 de 10). Además, la app sigue viendo la entrada pendiente (6 < 10) y en la siguiente exportación manda `units = 4`, que el addon ya da por hecha: la entrada queda pendiente para siempre en la app y oculta en el juego. La cantidad recomendada del Journal (`UI.lua:1684-1689, 1825-1829`) también sale mal.
- **Por qué es de A1:** el código es anterior, pero antes ningún punto de entrada fijaba `units` (informe 45 §4: siempre `None`), así que era código muerto. A1 pasa ahora las unidades de la fila (Today, My auctions, In your bags) y lo activa. Por el lado económico, el error es publicar **menos**, no a un precio equivocado. Aun así, rompe la sincronización de la cola y el "units" que el PR introduce.
- **Arreglo:** exportar `units = r["units"]` sin restar (el addon ya resta los posts desde `added`), o restar y mandar como `added` el momento de la exportación (peor: pierde los posts aún no importados). Añadir un test app+Lua: 10 uds, 4 importadas → el addon muestra 6 restantes y no da la entrada por hecha hasta 10.

### P2
1. **El menú contextual de Today sigue encolando filas de subastas publicadas** (`page_home.py:64-72`): "Repost lower", "Priced low" y sobre todo "Let it expire, then repost" ofrecen "Add to sell queue", que encola ya con las unidades de la subasta (el informe 45 E, pregunta 5 (2), señala que el addon ofrece publicar mientras la subasta original sigue viva). La decisión 11 habla del botón masivo, pero también dice que "lo relativo a subastas publicadas lleva a My auctions con su contexto". **Arreglo:** en Today, para filas con `go == "auctions"`, cambiar la acción por "Open in My auctions", u ocultar el encolado para ENDING (también en `page_myauctions.py:407-415`).
2. **Ficha del objeto: mercado = `ctx.market`** (`page_item.py:166-167`), aunque el selector de mercado de la pestaña Analysis (`page_item.py:543-546`, `item_analysis.py:265`) puede mostrar otro. Además no comprueba que haya unidades en ese mercado. El mensaje nombra el mercado, así que el riesgo es bajo. **Arreglo:** nombrar el mercado en el botón o en el tooltip ("Add to sell queue (PvE Horde)"), o deshabilitarlo cuando la pestaña muestre otro mercado.
3. **El mensaje del encolado individual queda tapado**: `queue_to_sell` emite "Added to the sell queue of <market>…" (`core.py:263`) y justo después el callback asíncrono de `send_queue` emite "Sell queue sent…" (`core.py:294-297`), así que se pierde el nombre del mercado. **Arreglo:** incluir el texto de `queue_to_sell` en el mensaje del callback.
4. **Plan frente a escrituras diferidas:** si hay escrituras pendientes en `store.late` (`market.py:703-713`), `plan` lee el estado confirmado y puede decir "Added" o "New" de algo que `ADD_SQL` acabará conservando. Los datos quedan seguros (el SQL decide); solo el mensaje o el resumen pueden mentir. Esto encaja en C1; basta con documentarlo.
5. **`sellqueue.add(price=…)`** (`sellqueue.py:72-83`): el docstring dice "only for a new entry", pero `total_changes > before` también es verdadero en un re-armado, así que pondría un precio en una entrada re-armada que no lo tenía. Solo lo usan tests y datos heredados, y no se exporta. **Arreglo:** comprobar `armed_at IS NULL` o sacar el parámetro del API de producción.
6. **Rollback:** el PR dice que `armed_at` queda "harmlessly", pero el código antiguo cuenta los posts desde `added_at`, así que una entrada **re-armada** se daría por hecha y se podaría en la primera exportación tras el revert. **Arreglo:** mencionarlo en el plan de reversión (o hacer `added_at = armed_at` en el revert).
7. **La columna "Added" de la página** muestra el `added_at` original de una entrada re-armada, mientras que "Posted" cuenta desde el re-armado. **Arreglo:** mostrar `armed_at` (o una columna "Queued again").
8. `_clear` cuenta también las entradas ya hechas y aún sin podar. Es coherente con lo que lista la página, pero el número puede incluir entradas que ya no van al addon. Menor.

## 3. Compatibilidad
- App nueva + addon viejo o nuevo: `price = nil` sigue el camino Live (`Data.Suggest`); `added = armed_at` encaja con `Queue.Posted`. Verificado con la lectura de `Queue.lua`. Nota F10 (modo "flip" del addon con entrada sin precio) correctamente delegada a A2a.
- BD: la migración 32 es aditiva e idempotente; una app vieja sobre una BD migrada funciona (columna nullable), salvo la poda de entradas re-armadas (P2-6).

## 4. Tests
- App (`cd downloader && QT_QPA_PLATFORM=offscreen python -m pytest -q tests`): **1453 passed, 16 xfailed** (148 s). `ruff check auction_forever tests run.py`: limpio.
- Addon (`python -m unittest discover -s addon/tests`): **668 tests OK (expected failures=14)**.
- Calidad: los tests nuevos (`tests/test_sellqueue_safety.py`, 18) ejercitan SQL real, el handler real `_queue_all`, `row_menu`, `_clear` y la migración sobre una BD real (DROP COLUMN + versión 31). No son tautológicos. Los ajustes del arnés E0 (stub con `MarketData` real, `sell_market` en filas held, E2 con `added_at` retrasado en lugar de `sleep`) son legítimos y no debilitan las aserciones originales. Falta un test de la cantidad restante app↔addon (P1-1).

Worktree de revisión temporal eliminado al terminar. No he hecho commits, push ni comentarios.
