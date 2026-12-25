# Revisión independiente — PR #150 (E0, arnés de regresión de integridad)

- **SHA revisado:** `fb15c304b567ace708e399f44360e9b3a699157c` (rama `claude/integrity-e0-harness`), base `main` = `e010d8305a05` (merge-base idéntico).
- **Alcance del diff:** solo dos ficheros nuevos de tests (`downloader/tests/test_integrity_app.py`, 688 líneas; `addon/tests/test_integrity_addon.py`, 332 líneas). Ningún cambio de producción, migración, formato ni texto de UI. Se ha comprobado con `git diff --stat`.
- **Referencia:** informe 45, §14 (hallazgos), §16 (decisiones del PO, prevalecen), §16.2 (F9/F10), §16.3 (alcance E0: «A–E y F1–F11 reproducibles como tests; fallos conocidos como `xfail(strict=True)` con id y PR»).

## Veredicto: **APPROVE WITH REMARKS**

No hay riesgo de producto (solo tests; rollback = revert de dos ficheros). Todos los xfail fallan hoy en `main` por el motivo declarado, no por errores de preparación. Pero el arnés tiene dos tests cuyo verde posterior **no demostraría** la decisión del PO (uno puede ponerse verde por el motivo equivocado y otro contradice la decisión 2/5), un test obligatorio de §16.2 que falta en la app y huecos de cobertura frente a F1–F11. Las PR apiladas (B1 #152, A1 #154, A2a #153) ya tuvieron que reescribir parte del arnés, lo que confirma los P1 de abajo. Recomiendo corregirlos **en E0** antes del merge (son baratos) para que E0 sea por sí mismo el criterio de aceptación.

## Resultados de las pruebas (worktree propio en el SHA revisado)

| Suite | Resultado |
|---|---|
| App completa `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` | **1425 passed, 26 xfailed** (168 s) — coincide con el PR |
| `ruff check auction_forever tests run.py` | All checks passed |
| App, solo integridad, `--runxfail` | **26 failed, 6 passed**: los 26 fallan en un `assert` de comportamiento (detalle abajo), ninguno en preparación |
| Addon `python -m unittest discover -s addon/tests` | **Ran 668, OK (expected failures=14)** — coincide |
| Addon, `E0_RUNXFAIL=1` sobre `test_integrity_addon.py` | **14 failures, 0 errors**: todos `AssertionError` de comportamiento |
| Addon con pytest `cd addon && python -m pytest -q tests` | 654 passed, 14 xfailed, 1 error (`test_test_center.py::tests_lua`, fichero no tocado por el PR → preexistente, como dice el PR) |
| Estabilidad | App integridad ×6: 6 passed / 26 xfailed las 6 veces. Addon integridad ×10: OK las 10 veces |

No he ejecutado `mypy` ni la CI de Windows (el job `windows-exe` solo corre en `main`): los tests con bloqueos SQLite y hilos no se han validado en Windows.

### Motivo real de fallo de cada xfail en `main` (verificado con `--runxfail` / `E0_RUNXFAIL=1`)

App:
- **E0:A** — Data.lua lleva `price = 50` (la BD conserva 50: correcto).
- **A-b-rows** — cola `[765, 2449, 2770, 2771, 2772]` (entran Repost lower, Priced low, Let it expire).
- **A-b-price** — `price = 145` / `price = 45` en Data.lua.
- **A-b-overwrite** — `(None, 45) != (10, 50)`.
- **A-b-confirm** — no se pregunta nada.
- **A-b-double** — `add_to_sell_queue` llamado `[765, 2449, 2449]`.
- **E** — `(4302, 46) != (100, 145)`.
- **E2** — tras re-añadir, `sellQueue` vacío.
- **F7** — `_clear` vacía sin preguntar.
- **market** — `['pve_horde'] != ['pvp_alliance']`.
- **B-default** — `True is False`.
- **B-filter** — se exportan 2449 (C) y 3818 (otro mercado, B).
- **D** — reaparece `('pve_horde', 2449, 59, 4302, 'flip')`.
- **B1-notice** — la metodología no lo dice.
- **C-sq-remove / C-sq-clear / C-bl-remove** — el item sigue en Data.lua.
- **C-bl-add** — `shopping` vacío.
- **F3-budget** — falta `budget = 500000`.
- **F4** — el item no llega tras la escritura diferida.
- **LW-order** — `unfinished_tasks == 1` pero `pending() == 0`.
- **LW-done** — `done()` llamado como `[()]`.
- **F9-×4** — `marketSnapshotAt` ausente (`None`).

Addon:
- **A-addon** — `waitSuggested` falso.
- **A-journal** — registro con `APP_QUEUE_PRICE|POST` y sin `|WAIT|`.
- **D-source** — 4302 ≠ 0.
- **D-resave** — 100 ≠ 0.
- **D-flipback** — 50 ≠ 0.
- **F9-reexport / recompute / other / unknown** — «prices 1 min old».
- **F10-mode / queue** — 1350 en la caja.
- **F10-button** — texto sin «original».
- **F10-text** — «Flip: resell at».
- **F10-list** — `(1200, 'list')`.

Lo que dice el PR («every known failure was checked to fail for the reason named») es **cierto**.

## Correspondencia con las decisiones del PO (§16)

- **Decisión 10 («autorizadas 100, compradas 100, flip de 4.302 → quedan 0»):** `test_D_flip_of_the_same_item_does_not_widen_what_was_bought` (addon:174) lo afirma exactamente (`Remaining == 0`). Correcto.
- **Decisión 8:** cubierta en D-resave y D-flipback. El valor esperado (0) es correcto: ni re-guardar ni un flip que vuelve son «nueva intención explícita».
- **Decisión 9:** E0:A comprueba a la vez que la BD conserva el 50 y que se exporta `price = nil`. Correcto.
- **Decisión 11:** la exclusión de filas está cubierta, y la confirmación solo en su forma «No → nada cambia».
- **Decisión 14:** cubierta con My auctions.
- **Decisión 12:** cubierta con modo flip, botón, línea verde y cola Live + flip.
- **Decisión 4:** cubierta con caja vacía y Journal con WAIT / USER_PRICE.
- **F9:** reexportar, recalcular, descargar sin recalcular y otro mercado se cubren en la app; los cuatro casos, en el addon.

Las desviaciones de asignación que el PR señala para el PO son coherentes con §16.3:
- La precedencia del addon y el Journal quedan fuera de la fase 1.
- Los contadores por intención son fase 2 (B2).

## Hallazgos

### P0
Ninguno.

### P1

**P1-1 — E0:D puede ponerse verde por el motivo equivocado (no discrimina la decisión 10).**
`downloader/tests/test_integrity_app.py:338-346` (`flips()`) crea el flip de Earthroot 2449 con `grade="C"`, y `test_D_...` (`:370-380`) lo reutiliza. Basta con el filtro de B-filter (solo confianza A) para que 2449 desaparezca tras borrar la entrada manual, **sin** ninguna política de exclusión. La decisión 10 («borrar = ya no quiero esta operación») quedaría sin probar. B1 (#152) tuvo que cambiarlo a `earthroot_grade="A"` y añadir la precondición «el flip se exporta antes del alta manual».
*Arreglo:* en E0, usar grado A, datos frescos y soporte para 2449 en el test D. Añadir `assert (HOME, 2449, 59, 4302, "flip") in exported(...)` antes del alta manual, para que solo la exclusión explique el verde.

**P1-2 — E0:B-filter afirma como «deseado» exportar un flip que la decisión 2/5 excluye.**
`:361-366` espera `[(HOME, 2447)]`. Pero 2447 se crea con `computed_at = T0` (3 días antes de `NOW`), sin escaneo y sin evidencia de soporte reciente PR #148. La decisión 2 exige a la vez «soporte reciente PR #148 válido, datos vigentes», y la decisión 5 fija una caducidad de 6 h para el flip automático. Un B1 correcto devolvería `[]` y el test fallaría, empujando a relajar la garantía. B1 (#152) reescribió el fixture (`fresh_markets`, `flip_support="supported"`, `computed_at=NOW-H/2`, `be.shopping(conn, REGION, HOME, NOW)`).
*Arreglo:* llevar ese fixture a E0. Añadir casos negativos explícitos (datos de más de 6 h → excluido; sin soporte → excluido; fuera de presupuesto → excluido), para que B-filter cubra todas las garantías de la decisión 2 y no solo mercado + grado.

**P1-3 — Falta en la app el test obligatorio de «procedencia desconocida» (§16.2 F9).**
§16.2 enumera como obligatorios: reexportar, recalcular, descargar sin recalcular, otro mercado y **procedencia desconocida**. La app (`:644-689`) tiene solo los cuatro primeros; el quinto existe solo en el addon (`addon:245`). La lógica que puede «inventar» la antigüedad (tomar el último escaneo de la BD cuando no hay `kpi_market_runs` ni escaneo enlazado) es de la app.
*Arreglo:* añadir `test_F9_unknown_provenance_is_not_invented`: mercado con `item_kpis` pero sin `kpi_market_runs` ni escaneo anterior a la ejecución, y un escaneo **posterior** en la BD → `marketSnapshotAt` ausente o `None`, nunca el escaneo nuevo. Si hoy pasa, debe ser guarda; si no, xfail A0.

**P1-4 — F2 (fila Alert → cola con el precio de una alerta de compra; P1 confirmado, alcance de A1) no tiene test.**
§16.3 pide «F1–F11 reproducibles»; §11 A1 incluye «filas Alert/Buy/ENDING en la cola». El PR lo declara fuera («Not covered: … F2»), pero sin él A1 no tiene criterio de aceptación para ese punto (`page_home.py:44-46, 121-123`).
*Arreglo:* reproducirlo llamando a la acción de menú de una fila Alert de Today, con xfail `E0:F2 fixed by PR A1`. Si no es reproducible sin ventana, documentar por qué y dejar una guarda a nivel de `page_home.actions`.

### P2

1. **Diálogos modales sin interceptar → posible cuelgue de CI.** Solo A-b-confirm/F7 (`no_dialogs`, `:160`) y C-sq-clear (`question → Yes`, `:471`) parchean diálogos. A-b-rows, A-b-price, A-b-overwrite, A-b-double, E2, market, C-* llaman a los manejadores reales sin parche. En cuanto A1 añada la confirmación, `QMessageBox.question` offscreen bloquea indefinidamente, y no hay `pytest-timeout` en `requirements-dev.txt`. A1 (#154) tuvo que añadir `yes_dialogs`.
   *Arreglo:* fixture autouse que haga fallar (`pytest.fail`) cualquier `QMessageBox`/`QDialog.exec` no parcheado, más un fixture `yes_dialogs` ya en E0.
2. **LW-done es vacuo si C1 deja de llamar a `done()`.** `:603` `all(... for a in calls)` es `True` con `calls == []`. Además, `done=lambda *a` no acepta kwargs: un `done(ok=False)` lanzaría `TypeError` en el hilo, quedaría registrado y `calls` vacío → verde.
   *Arreglo:* exigir una señal de fallo positiva (p. ej. `assert calls and all(...)`) o un callback de fallo explícito, y aceptar `**k`.
3. **F4 tarda unos 35 s** (`:548`; el 91 % del tiempo del fichero). Con el bloqueo de `lock_lists` activo, `queue_to_sell` → `send_broker_prices` (síncrono en el stub) tarda 30 s (medido: `generated_at` → `at` = 30 s en `price-broker-export.json`). Es una espera de busy-timeout dentro de la exportación. La reproducción depende, pues, de un timeout de 30 s.
   *Arreglo:* parchear el timeout o liberar el bloqueo con un temporizador. Aparte, vale la pena que C1 mire por qué la exportación espera 30 s con addon.db bloqueado: en la GUI real va en un hilo, pero retrasa el envío.
4. **E2 usa `time.sleep(1.1)` y reloj real** (`:299`), mezclado con constantes `NOW`/`T0`. Es estable, pero añade 1,1 s y depende del reloj. A1 ya lo sustituyó por `UPDATE … added_at - 3600`: llevarlo a E0.
5. **LW-order depende de internos** (`late._queue.unfinished_tasks`, `:580`). Si C1 reestructura `LateWrites`, hay que reescribirlo. Es aceptable, pero conviene anotarlo en el docstring.
6. **A-b-price es débil** (`:237`): solo comprueba que no aparezca `price = 145`/`price = 45,`. Un A1 que congelara otro precio (p. ej. `rec_price = 60`) pasaría.
   *Arreglo:* `assert "price = nil" in` la entrada de 2449 (decisión 9: Live).
7. **F10-list contradice la guarda vecina en la API.** `addon:276` exige que `Data:FlipPrice` devuelva `(1350, "bought")` para un objetivo no validado de 10 días, mientras `addon:303` exige que `FlipPrice` devuelva `nil` para el objetivo de lista con datos viejos. Es la misma función con dos semánticas. A2a tuvo que cambiar la aserción.
   *Arreglo:* afirmar sobre los consumidores (caja en modo flip, texto) y no sobre el valor de retorno de `FlipPrice`.
8. **Nombre de la PR de fase 2.** `addon:16,18,119,128` dicen «A2 (phase 2)», pero §16.3 la llama **A2b** (editor Manual/Minimum y Journal ampliado).
   *Arreglo:* `E0:A-addon fixed by PR A2b (phase 2)`.
9. **Huecos de cobertura frente a §16 (no bloqueantes, pero el PR debería listarlos):**
   - Decisión 9, «se informa de que se usa Live».
   - Decisión 11: contenido del resumen (nuevas / conservadas / omitidas / en conflicto); «lo de subastas publicadas lleva a My auctions».
   - Decisión 13: el **aviso único** en la app. Solo se prueba el texto de metodología.
   - Decisión 14: mercado indeterminable → pedir o impedir. Fila de Today o Holdings de otro mercado.
   - Decisión 10, resto de cifras: 40 compradas → 60; ampliar a 200 → 100; reventa + crafting por intención (fase 2, pero merecen xfail B2).
   - §10 #4: atribución de publicaciones ajenas a la entrada de cola (A1 «investigar»).
   - F3: solo presupuesto; faltan `rec_journal` y poda.
   - C: entradas de §4 sin test (`page_crafting`, `settings_simple`, «Add to the buy list…» desde filas Skip).
   - B1: vista «Prepared for addon».
   - F6 (P2), F8 (hipótesis), carrera GUI–statsjob y dos procesos. Declarados fuera por el PR; F11 es retrospectiva/script y debería marcarse explícitamente «N/A, no es comportamiento».
   - Compatibilidad A0 «Data.lua de app vieja con `dataAt` y sin `marketSnapshotAt`» en el addon nuevo: sin test.
10. **Código muerto.** `:531` escribe `prefs.json` en `env.root`, pero nada lo lee (las prefs llegan por `settings_stub(prefs=...)`).
    *Arreglo:* eliminarlo o usarlo.

## Otros puntos del brief
- **Formato de los marcadores:** app `pytest.mark.xfail(strict=True, reason="E0:<id> fixed by PR <pr>")`; addon `unittest.expectedFailure` (un éxito inesperado hace fallar unittest y pytest). Es coherente con §16.3 y con la CI del addon (unittest).
- **Metodología / textos de UI / migraciones:** no aplica (solo tests). El matrix vive en los docstrings y en el cuerpo del PR, lo cual es suficiente.
- **Compatibilidad app/addon vieja/nueva:** sin efecto. Los tests A del addon alimentan a propósito un Data.lua con precio de cola (app anterior a A1): es correcto.
- **Afirmaciones del cuerpo del PR:** todas las cifras se reproducen (1425/26, 668/14, 654/14/1 error preexistente).
