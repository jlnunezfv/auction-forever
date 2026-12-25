# Verificación de los P1 de las revisiones independientes (fase 1 de integridad)

Fecha: 2026-12-20. Revisión de solo lectura en worktrees propios (`/home/user/wt/ver-c1`, `ver-x`, `ver-layer`), ya eliminados. Sin commits, sin push y sin comentarios.

Cabezas verificadas (pila: cada una sobre la anterior):
E0 #150 `8a27d0e5` → A1 #154 `923133fd` → B1 #152 `fdcecca7` → A0 #151 `a43a79b6` → A2a #153 `4786271c` → C1 #155 `8afbe4d7`.

## Resumen

| P1 | Capa | Veredicto |
|---|---|---|
| E0 P1-1 (D no discriminaba la decisión 10) | E0 | **CORREGIDO** |
| E0 P1-2 (B-filter con flip sin soporte ni datos frescos; faltaban casos negativos) | E0 | **CORREGIDO** |
| E0 P1-3 (faltaba F9 «procedencia desconocida» en la app) | E0 | **CORREGIDO** |
| E0 P1-4 (F2 sin test) | E0 | **CORREGIDO** (con una observación sobre la defensa en profundidad) |
| A1 P1-1 (doble resta de unidades publicadas) | A1 | **CORREGIDO** |
| B1 P1-1 (la exclusión caducaba sola a los 7 días) | B1 | **CORREGIDO** |
| A0 P1-1 (lista automática medía la antigüedad buscando escaneos en la BD) | A0 | **CORREGIDO** |
| C1 P1-1 (sello «stats» con reloj de pared; un reloj atrasado bloqueaba los envíos) | C1 | **CORREGIDO** |
| C1 P1-2 (`settings_rev=None` = «la más nueva») | C1 | **CORREGIDO** (deja una regresión menor P2, ver abajo) |

No he encontrado ningún P0 ni P1 nuevo. Hay un P2 nuevo, introducido por la corrección de C1 P1-2 (ver al final).

## Suites completas en la cabeza C1 (`8afbe4d7`)

- App: `cd downloader && QT_QPA_PLATFORM=offscreen python -m pytest -q tests` → **1558 passed**, 0 xfailed, 0 fallos (152 s).
- Addon: `python -m unittest discover -s addon/tests` → **710 tests OK (expected failures=5)**. Las 5 son de fase 2: `E0:A-addon` y `E0:A-journal` (A2b), y `E0:D-source`, `E0:D-resave` y `E0:D-flipback` (B2).
- En la app ya no queda ningún xfail estricto de E0. Todas las marcas `@e0(...)` se han retirado a lo largo de la pila y ninguna aserción de `test_integrity_app.py` ha cambiado entre E0 y C1 (`git diff 8a27d0e 8afbe4d`: solo se quitan decoradores y se añade `yes_dialogs`).

## Método

1. Leí el diff de la corrección en la capa que la tiene (`git show <sha>`).
2. En la cabeza E0 ejecuté los tests nuevos con `--runxfail`, para ver que fallan sin las PR que los corrigen (ver tabla de abajo).
3. Revertí temporalmente cada corrección **sobre el código de la cabeza C1** con un script de mutación (cada sustitución debía aparecer exactamente una vez, lo que confirma también que el código corregido sigue intacto en C1) y ejecuté el test correspondiente, que debía fallar por el motivo correcto. Después restauré el worktree (`git checkout -- .`, `git status` limpio).
4. Comprobé que las correcciones sobreviven a las fusiones: `git diff 923133f 8afbe4d -- sellqueue.py` y `git diff a43a79b 8afbe4d -- buylist.py` no tienen ningún cambio; en `page_home.py` y `tuning.py` solo hay cambios ajenos (mensaje `saved_text` de C1, parámetros de C1).

### Tests nuevos de E0 en la cabeza E0, con `--runxfail`

| Test | Falla en E0 por |
|---|---|
| `test_F2_today_alert_or_buy_row_is_not_queued_at_its_price` | se encola la fila (`queue_rows != []`) |
| `test_B_..._confidence_A` (B-filter) | exporta 2449 y 3818 además de 2447 |
| `B-guarantees[data older than 6 h]` y `[no recent support]` | se exporta `(HOME, 2447, 10, 50, 'flip')` |
| `B-guarantees[over budget]` | `ImportError: buylist` (antes de B1 no hay presupuesto; aceptable) |
| `test_D_...` | el flip 2449 59c×4302 reaparece tras borrar la entrada manual |
| `test_F9_unknown_...` | `marketSnapshotAt` no existe antes de A0 (falla ya en la aserción del otro mercado) |

## Detalle por P1

### E0 P1-1: CORREGIDO
- Corrección (`8a27d0e`, `downloader/tests/test_integrity_app.py`, `flips(earthroot_grade="A")` y `test_D_...`): el flip de Earthroot tiene grado A, datos frescos y soporte. Además se añade la precondición `assert (HOME, 2449, 59, 4302, "flip") in exported(...)` antes del alta manual.
- Mutación en C1 (`buylist.plan`: `excluded = {}`, sin política de exclusión) → `test_D_...` **falla**: `assert not [('pve_horde', 2449, 59, 4302, 'flip')]`. Ahora es la exclusión, y solo ella, lo que pone el test en verde.

### E0 P1-2: CORREGIDO
- Corrección: el fixture `fresh_markets` y `flips()` llevan soporte `supported`, `computed_at = NOW - H/2` y `be.shopping(conn, REGION, HOME, NOW)`. Hay un nuevo test parametrizado `test_B_automatic_buy_list_holds_back_a_flip_missing_one_guarantee` con tres casos: datos de más de 6 h, sin soporte reciente y fuera de presupuesto. A0 añadió después `snapshot_at` al fixture.
- Mutaciones en C1, cada una hace **fallar** su caso, que exporta `(HOME, 2447, 10, 50, 'flip')`:
  - sin la comprobación de soporte (`auto_checks`);
  - sin el límite de antigüedad (`age > AUTO_MAX_AGE_H`);
  - sin el control de presupuesto (`cost > left`).

### E0 P1-3: CORREGIDO
- Corrección: `test_F9_unknown_provenance_is_not_shown_as_recent`. Un mercado tiene filas sin `snapshot_at` y un escaneo descargado después de la ejecución; el resultado esperado es `marketSnapshotAt` `None`. Para el otro mercado, que sí conoce su escaneo, se conserva el valor.
- Mutación en C1 (`broker_export.collect`: un `snapshot_at` desconocido se sustituye por `MAX(taken_at)` de la BD, es decir, «inventar» la antigüedad) → **falla**: `assert 1797699400 is None`.

### E0 P1-4: CORREGIDO
- Corrección: `test_F2_today_alert_or_buy_row_is_not_queued_at_its_price` obtiene el `row_menu` real que construye `HomePage` y ejecuta «Add to sell queue» en las filas Alert y Buy.
- Observación sobre la mutación: si solo se quita la exclusión de Alert/Buy en `page_home.row_menu`, F2 **sigue verde**. El menú vuelve a ofrecer la acción, pero A1 tiene una segunda defensa: `queue_to_sell` rechaza una fila sin mercado («the auction house of this row is not known»). Con la doble mutación (menú y mercado por defecto `pve_horde`), F2 **falla** (`queue_rows == [('pve_horde', …)]`). La corrección del menú en sí la detecta `test_sellqueue_safety.py::test_today_menu_offers_the_queue_only_on_rows_you_can_sell`, que **falla** con la mutación simple (`{'Alert': True, …} != {'Alert': False, …}`). La cobertura es correcta, aunque repartida entre dos tests. No hace falta cambiar nada.

### A1 P1-1: CORREGIDO
- Corrección (`923133f`, `sellqueue.export_entries`): exporta `units = r["units"]` (el total) con `added = armed_at`, y es `Queue.lua` quien resta lo publicado.
- El test `test_posted_units_are_counted_once_by_app_and_addon` usa el `Queue.lua` real (lupa 2.8 instalado; no se salta). El caso es: 10 unidades, 4 publicadas → el addon muestra `UnitsLeft = 6` y la entrada no está terminada. Con 6 unidades más publicadas queda en 0 y terminada. La app coincide (`is_done` solo con 10).
- Mutación en C1 (volver a restar `units - posted`) → **falla**: `assert (6, T0) == (10, T0)`.
- Sin cambios en `sellqueue.py` entre A1 y C1.

### B1 P1-1: CORREGIDO
- Corrección (`fdcecca`): `buylist.EXCLUDE_DAYS = 0` y `tuning` `flip_exclude_days` con valor por defecto 0 (0 = «solo al volver a añadirlo»). Se actualizan la ayuda, la metodología y `ADDED_KEYS` de `test_reconfigure.py`.
- Test `test_by_default_an_exclusion_never_ends_by_itself`: 400 días después, el flip sigue retenido con «You removed it».
- Mutaciones en C1:
  1. valor por defecto 7 en `buylist` y `tuning` → **falla** (`assert 7 == 0`);
  2. mutación de comportamiento, con el valor por defecto en 0 pero haciendo que `exclusions()` trate 0 como 7 días → **falla**: se exporta `('pve_horde', 10, 'flip')`. El test comprueba el comportamiento, no solo la constante.

### A0 P1-1: CORREGIDO
- Corrección (`a43a79b`): se elimina `buylist.market_data_at`. `_flip_candidates` lee `snapshot_at` y lo pasa por `broker_export._scan_of`, que es el mismo valor que lleva `marketSnapshotAt` en Data.lua. Un valor desconocido hace que el flip se retenga.
- Tests `test_a_late_download_of_an_earlier_scan_does_not_make_it_fresh`, con el escenario exacto de la revisión (escaneo con `taken_at` anterior a la ejecución pero registrado después; edad 21 h, igual que `marketSnapshotAt`), y `test_unknown_data_age_holds_the_flip_back`, ahora con un escaneo en la BD que no es el de la ejecución.
- Mutación en C1 (reintroducir la búsqueda `MAX(taken_at) … <= computed_at`) → **fallan los dos**: se exporta `('pve_horde', 10, 'flip')`.
- Sin cambios en `buylist.py` entre A0 y C1.
- Nota: la tolerancia de reloj (P2-4, `CLOCK_TOLERANCE_H = 0.25`) da por buena como hora de la ejecución una hora de escaneo hasta 15 min posterior a ella. Es razonable porque `snapshot_at` lo escribe la propia ejecución.

### C1 P1-1: CORREGIDO
- Corrección (`8afbe4d`): la parte stats del sello es un contador `list_sync.stats_rev`. Lo incrementa `bump_stats` en `HistoryDB.compute_kpis`, en la misma transacción que `kpis_v2_computed_at`, y en `statsjob` después de `sandbox.publish`, en una transacción corta de addon.db. Además, tras `STALE_WARN_AFTER` (3) rechazos seguidos, la barra de estado lo dice y se reintenta cada `RETRY_SECONDS`. Al salir (Quit), un STALE con cambios pendientes se notifica como «NOT sent».
- Test `test_a_clock_set_back_never_blocks_the_lists`: publicación con el reloj una hora adelantado, después con el reloj atrasado; la cola llega a Data.lua.
- Mutación en C1 (volver a `kpis_v2_computed_at` en `read_stamp` y `pending_parts`) → **falla**. Para descartar que fallara solo por las aserciones sobre el contador, quité esas dos aserciones y repetí: **falla** igualmente por comportamiento (`'itemID = 2449' in ''`, la cola nunca llega). Es el defecto que la revisión había reproducido.

### C1 P1-2: CORREGIDO
- Corrección (`8afbe4d`): `listsync.load_settings` lee la revisión **antes** de cargar los ajustes y la conserva. Se usa en la ventana (`gui/app.py`), en modo consola (`app.py`) y en las ejecuciones de estadísticas que estos lanzan. `read_stamp(None)` vale ahora 0 (la más vieja). `statsjob` ya no lee la revisión al empezar. Además (P2-1), `commit_guard` rechaza ajustes más viejos que la última revisión registrada.
- Tests `test_a_process_with_old_settings_is_refused_and_the_newer_file_stays` (revisión antigua conocida y `None`: Data.lua mantiene `budget = 111`) y `test_the_revision_is_read_before_the_settings` (orden settings → revision → settings).
- Mutaciones en C1:
  - `None` = la más nueva registrada → **falla** (`export_after_download` escribe);
  - leer la revisión después de los ajustes → **falla** (orden incorrecto).

## Hallazgos nuevos

### P0 / P1
Ninguno.

### P2 nuevo (regresión menor introducida por la corrección de C1 P1-2)
- **Dónde:** `downloader/auction_forever/listsync.py:261-266` (`read_settings_rev` devuelve solo `settings_rev`) y `listsync.py:347-357` (`settings_changed`: si `save_settings_rev` falla, la exportación sigue llevando la revisión nueva). Antes de la corrección, `gui/core.py` usaba `max(settings_rev, written_settings_rev)`.
- **Qué pasa:** si el registro de `settings_rev` se pierde (escritura diferida descartada o un `sqlite3.Error` que no sea de bloqueo) pero el Data.lua con esa revisión sí se escribe, queda `written_settings_rev > settings_rev`. Desde ese momento, **cada** ventana nueva lee la revisión registrada (más vieja) y todos sus envíos se rechazan con «the Data.lua written holds newer settings … Restart this window». Reiniciar no lo arregla; solo se resuelve guardando los ajustes otra vez.
- **Reproducido** (script propio, fuera del repo): `list_sync` con `settings_rev = 1` y `written_settings_rev = 1797761176220`. La nueva ventana con `read_settings_rev()` encola 2449 → el mensaje anterior, y 2449 no está en `sellQueue`.
- **Por qué es P2:** requiere que falle el registro de la revisión y que al mismo tiempo la exportación tenga éxito, y el mensaje es visible (aunque induce a error). No hay riesgo económico: se deja de enviar, no se envía mal.
- **Arreglo:** en `read_settings_rev` devolver `max(settings_rev, written_settings_rev)`. Es seguro respecto a P1-2: `written_settings_rev` corresponde a ajustes que ya se guardaron en `config.json` antes de exportarlos, así que el proceso que los lee después los tiene. Otra opción: en `settings_changed`, no pedir la exportación si la revisión no se pudo registrar. Test: `written_settings_rev > settings_rev` y una ventana nueva → la cola llega.

### Observación (no es defecto)
- En modo consola, después de cambiar los ajustes en la ventana, las exportaciones de la consola se rechazan hasta reiniciarla. Es lo que pretende P1-2 y queda registrado en el log. Conviene mencionarlo en las notas de la versión para quien use la consola junto a la ventana.
