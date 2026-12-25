# Revisión independiente — PR #156 «UX-PO-05: downloading only my market never deletes history»

- **SHA revisado:** `321df8e6fc8775d3a4f63e9b90751e59c1e06f4d` (rama `claude/only-my-house-safety`, base `main` = `e010d83`, merge-base idéntico; fusiona limpio con `main` y también con la punta de la pila de integridad `claude/integrity-a2a-flip-resale` — en el árbol fusionado `keep_only_yours` desaparece).
- **Veredicto: APPROVE WITH REMARKS** (sin P0 ni P1; varios P2 de precisión del preview y de cobertura de tests).
- **Tests:** `cd downloader && QT_QPA_PLATFORM=offscreen python -m pytest -q tests` → **1422 passed** (147 s). Sin cambios en addon (no ejecutado: el PR no toca `addon/`).

## 1. Decisiones del PO — cumplimiento

| Decisión PO | Estado | Evidencia |
|---|---|---|
| Separar «descargar solo mi mercado» de «eliminar histórico» | ✅ | `gui/app.py:752-754` (bloque de arranque sustituido por comentario); `homehouse.keep_only_yours` y `_delete_files` eliminados; filtrado intacto: `downloader.py:233-236` (`is_skipped` con `stored_home`). |
| Activar la preferencia no borra nada | ✅ | Ninguna referencia restante a `delete_houses` fuera de `delete_other_houses` (búsqueda en todo el repo). |
| Eliminación = acción explícita en Maintenance | ✅ | `gui/page_tools.py:90-100` → `gui/app.py:200-244`. |
| Preview: mercados, qué se conserva, qué se elimina, nº de registros, periodo, espacio, archivos originales, destino/alcance de la copia, recuperación, confirmación | ✅ con matices (P2-1..P2-4) | `homehouse.py DeletionPreview.text()`; dos `QMessageBox` Sí/No con «No» por defecto. |
| ¿La copia actual recupera los `.json.gz`? | ✅ respondido: **No** | `backup.make_backup` solo copia `history/stats/addon.db` (VACUUM INTO); test `test_the_backup_does_not_hold_the_raw_downloads`. El preview lo dice explícitamente («cannot be recovered»). |
| Una detección automática errónea no puede eliminar | ✅ | `chosen_home()` usa solo `cfg.home_houses` validado contra `houses.faction`; la facción solo detectada se lista como «Not included». La combo de Settings guarda `0` para «Automatic» (`page_settings.py:1021-1022,1073`), así que guardar Settings no convierte la detección en elección manual. |
| Proteger instalaciones existentes con `only_my_house=True` | ✅ | No queda ruta automática; no hay migración de config necesaria (el nombre/valor por defecto se mantienen y ahora solo filtran). |
| Borrar exactamente lo previsualizado | ✅ | Bajo `scheduler.locked` se recalcula el preview y se exige `same_scope` (región, casas elegidas, `house_ids`, filas por tabla, lista de raw y cache); los raw se borran de la lista del preview, no de un nuevo glob. Verificado que `_count` y `delete_houses` recorren el mismo conjunto: `item_snapshots`, `variant_snapshots` + `_house_tables` = `snapshots, auctions, auction_reopenings, sales_hourly, stats.kpi_*(8), addon.addon_sellers`; `addon.my_auction_results` (house_id) queda excluida por el prefijo `my_` (correcto). |

## 2. Caza de rutas automáticas de borrado restantes

Revisado (grep de `DELETE FROM`, `unlink`, `rmtree`, `delete_houses`, `homehouse.*`):
- **Arranque (GUI):** solo `compact.upgrade`/`give_space_back`/`split_database`/`backfill_totals`/`unify`; ninguno filtra por casa. ✅
- **Arranque CLI (`auction_forever/app.py:82`):** solo compactación. ✅
- **Estadísticas (`statsjob.py:93-101`):** `homehouse.update` solo cambia `server_type`/meta y `markets_changed`; los recálculos derivados (`kpis.py:543`, `history.py:918`, `history.py:1271`) reescriben agregados, no histórico por casa. ✅
- **Descargas (`downloader.py:231-236`):** solo omite descargar. ✅
- **Retención (`storage.prune_snapshots`, `history.py:1139` poda de `auctions` por `ended_at`, `delete_old_data`):** por antigüedad, igual para todas las casas; no dependen de la casa detectada. ✅
- **Guardar Settings (`gui/app.py:118-133 apply_config`):** solo relanza estadísticas. ✅
- **Migraciones / rediseño BD / caché:** nada por casa. El `.pickle` de `work/house-cache` solo se borra en la acción manual. ✅
- **Pila de integridad (#150/#154/#152/#151/#153):** todavía contienen `keep_only_yours` heredado de `main`; `git merge-tree` con la punta A2a fusiona limpio y el resultado no lo conserva. Riesgo solo si alguien resuelve a mano un conflicto en el bloque de arranque de `gui/app.py` → ver P2-6.

Conclusión: **no queda ninguna ruta automática** de borrado del histórico de otras casas, ni ninguna en la que la detección automática decida un borrado.

## 3. Hallazgos

### P0
Ninguno.

### P1
Ninguno.

### P2
- **P2-1 — Espacio liberado infraestimado (`homehouse.py:_count`, consulta `{schema}.dbstat`).** `stats.dbstat`/`addon.dbstat` en SQLite consultan en realidad el esquema `main` (comprobado: `SELECT SUM(pgsize) FROM s.dbstat WHERE name='t'` → `None`; `FROM dbstat('s')` → 4096). Las tablas de `stats`/`addon` aportan 0 y además se ignoran los índices (`name = tabla`), que en `auctions` pesan mucho. El preview muestra «about X MB» como si fuera el total. **Fix:** `FROM dbstat(?) WHERE name = ? OR tbl_name...` usando `dbstat(schema)` y sumando también los índices de la tabla (`SELECT name FROM {schema}.sqlite_master WHERE tbl_name = ?`), o rotular «al menos X MB (solo history.db, sin índices)».
- **P2-2 — El espacio de stats.db/addon.db no se devuelve (`compact.py:give_space_back` hace solo `VACUUM main`).** El texto dice «given back at the next start of the app» para todas las filas. **Fix:** decir «history.db» o hacer `VACUUM stats`/`VACUUM addon` cuando la bandera venga de este borrado.
- **P2-3 — Periodo afectado solo de `snapshots`.** Si la retención ya borró snapshots antiguos, `auctions`/`sales_hourly`/`kpi_*` de esas casas pueden cubrir un periodo distinto (o mostrar «only derived rows» sin fechas). **Fix:** periodo = min/max de `snapshots.taken_at`, `auctions.first_seen/ended_at`, `sales_hourly.hour`, `kpi_daily.day`.
- **P2-4 — Redacción de «Recovery».** «the deleted rows can be restored from that backup» sugiere recuperación selectiva; en realidad es restaurar a mano los tres ficheros (salir, sustituir `history.db` …, `backup.py:35`), perdiendo todo lo posterior. **Fix:** «Restoring means replacing the whole databases with that copy (manual, see Backups); everything stored after it is lost».
- **P2-5 — `cfg` capturado al pulsar (`gui/app.py:203`).** Si el usuario cambia Settings mientras corre «Listing…», el recálculo bajo bloqueo usa la elección vieja y `same_scope` no lo detecta. **Fix:** en `work` usar `state["cfg"].home_houses` (el recálculo rechazaría el cambio).
- **P2-6 — Sin test de regresión del arranque.** `test_only_my_house_and_a_statistics_run_delete_nothing` solo comprueba `not hasattr(homehouse, "keep_only_yours")`; si alguien reintroduce un borrado en el bloque de arranque de `gui/app.py` (p. ej. al resolver conflicto con la pila), ningún test falla. **Fix:** test que importe `gui/app.py` como texto/AST y asegure que el bloque de arranque no llama a `delete_houses`/`delete_other_houses`, o extraer el paso de arranque a una función testeable.
- **P2-7 — `.json.gz` borrados de forma irreversible (decisión PO).** Correctamente declarado en preview y segunda confirmación, pero lo más seguro sería ofrecer mover los raw a `backups/before-deleting-other-houses/raw-<stamp>/` (o no tocarlos por defecto). Fuera del alcance «rápido y seguro»; dejar como decisión explícita del PO.
- **P2-8 — Sin aviso cuando la casa elegida en Settings ≠ casa detectada.** No es una ruta automática, pero un error de configuración manual borra la casa real. **Fix:** en el preview, si `resolve()` detecta otra casa para la facción, añadir una línea de advertencia destacada.
- **P2-9 — Flujo GUI sin test** (reconocido en el PR). Aceptable; los dos `QMessageBox` tienen «No» por defecto.

## 4. Comprobaciones adicionales
- Copia previa: `make_backup(..., check=True)` en `backups/before-deleting-other-houses/`; la rotación horaria usa `folder.glob("history-*.db")` no recursivo (`backup.py:104-107`), así que no la expulsa; dentro de la subcarpeta se conservan las 3 últimas (dicho en el preview). Si la copia falla o la comprobación no es «ok», no se borra nada. ✅
- La copia cubre exactamente los esquemas que toca `delete_houses` (`main`, `stats`, `addon`). ✅
- `confirmed=False` no hace ni copia (test). ✅
- Compatibilidad: sin cambio de esquema, de clave de config ni del addon. UI en inglés. Metodología actualizada (`methodology.py` + `docs/methodology.md`). Rollback = revertir el commit (reactiva el borrado inseguro, como dice el PR). ✅
- Afirmaciones del cuerpo del PR verificadas como ciertas (líneas de `main`, tablas afectadas, falta de recuperación de raw, rotación de `BACKUP_KEEP=3`).
