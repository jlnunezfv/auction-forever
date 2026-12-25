# Revisión independiente: PR #156 (only-my-house safety) y PR #160 (archivo de datos de mercado)

Fecha: 2026-12-20 · Revisor: Claude (subagente, solo lectura: sin commits, sin pushes, sin comentarios en GitHub)

| PR | Rama / commit | Diff revisado | Veredicto |
|---|---|---|---|
| #156 | `claude/only-my-house-safety` @ `d230df8` | `origin/main...d230df8` | **APPROVE WITH REMARKS** |
| #160 | `claude/archive-market-data` @ `a28cb4a` | `d230df8..a28cb4a` | **REQUEST CHANGES** (P0 de pérdida de datos reproducido) |

## Verificaciones ejecutadas

| Worktree | pytest (`tests`) | ruff (`auction_forever tests run.py`) | mypy |
|---|---|---|---|
| /home/user/wt/omh (d230df8) | 1423 passed (139 s), EXIT 0 | All checks passed | Success, 57 archivos |
| /home/user/wt/archive (a28cb4a) | 1444 passed (140 s), EXIT 0 | All checks passed | Success, 58 archivos |

Además se ejecutaron dos pruebas de sondeo temporales (añadidas y borradas después; los worktrees quedan limpios, `git status` vacío) que **reproducen la pérdida de originales** en #160 (ver P0-1).

---

## PR #156: "Download only my house" ya no borra nada automáticamente

### Qué cumple

- Se elimina por completo el borrado al arrancar (`keep_only_yours` y `_delete_files` desaparecen; `grep` confirma que no queda ninguna llamada a `delete_houses` fuera de `homehouse.delete_other_houses`). `statsjob`/`homehouse.update` solo actualizan `server_type`; nada más borra datos de otras casas por la detección.
- `only_my_house` queda solo como filtro de descarga (`downloader.py:231-236`, `is_skipped`).
- El borrado manual de filas usa solo `chosen_home` (casas elegidas a mano en Settings y validadas contra la facción en `houses`); la detección automática se muestra como "Not included". Correcto respecto a "nunca por una detección errónea".
- Orden correcto: vista previa (fuera del bloqueo) → una confirmación normal (sin DELETE tecleado) → dentro de `scheduler.locked` se recalcula la vista previa y se exige `same_scope` (casas, filas por tabla, ficheros) → copia de seguridad con `check=True` → solo si `result.path` y check `ok` se borran filas. Si algo cambió entre vista previa y ejecución, no se borra nada.
- Los `.json.gz` no se tocan; solo se borra la caché `.pickle` (con un guardarraíl explícito contra `.json.gz`).

### Hallazgos

**P1-1 (#156) Rotación de la copia "before-deleting-other-houses" puede perder la única copia de filas ya borradas.**
`homehouse.py:468` llama a `backup.make_backup(db_path, folder, progress, check=True)` sin `keep`, así que usa `BACKUP_KEEP = 3` (`backup.py:63`) y `to_delete` rota esa carpeta. Cada copia se hace *después* del borrado anterior, por lo que la copia N+1 ya no contiene las filas borradas en N. A la 4.ª ejecución se elimina la única copia de las filas de la 1.ª. Esas filas (sobre todo `addon_sellers`, ver P2-2) no se reconstruyen de los `.json.gz`, y además los `.json.gz` se borran solos a los 3 días (P0-T). El texto de la vista previa (`homehouse.py:341`) lo menciona de pasada, pero no cumple "nunca perder información".
*Arreglo:* en esa carpeta no rotar nunca (`keep=10**9` o un parámetro `rotate=False`), o rotar solo copias cuya fecha sea posterior a la última ejecución de borrado; como mínimo, si rotar fuera a eliminar una copia previa, decirlo en la vista previa con el nombre del fichero y pedir la confirmación con ese dato.

**P1-2 (#156) La vista previa promete "KEPT … available for back-tests and audits" para los `.json.gz`, pero la app los borra sola a los 3 días.**
`homehouse.py:330-332` dice que los ficheros brutos se conservan; en realidad `downloader.py:466` → `storage.prune_snapshots(..., keep_snapshots_days=3 por defecto)` hace `rmtree` de todos los días de más de 3 días tras cada descarga, de todas las casas (incluida la tuya). El mensaje es inexacto y la recuperación "las filas desde la copia; los .json.gz no necesitan recuperarse" no es cierta con la configuración por defecto.
*Arreglo:* que el texto diga "esta acción no los borra" y añada, si `keep_snapshots_days > 0`, "pero 'Delete raw downloads after N days' borrará los de más de N días: archívelos antes (Maintenance > Archive)". Ver P0-T para la corrección de fondo.

**P2-1** `gui/app.py:202`: el docstring dice "two confirmations"; la implementación (correcta según PO) hace una. Corregir el texto.

**P2-2** `addon_sellers` (BD addon, datos capturados en el juego, `ingame.py:289`) **sí** se borra (`_house_tables` lo incluye; `KEEP_TABLES = ("houses", "addon_scans")` en `homehouse.py:185`), mientras el texto dice "Also kept: … the in-game scans (addon_scans and their auctions)". La tabla aparece en el recuento por tabla, así que la vista previa es exacta, pero el resumen induce a error y esos datos no se pueden reconstruir desde los `.json.gz`. *Arreglo:* añadir `addon_sellers` a `KEEP_TABLES` (preferible) o nombrarlo explícitamente como borrado y solo recuperable desde la copia.

**P2-3** `homehouse.py:469`: `result.check not in ("", "ok")` acepta `""` (sin comprobación). Con `check=True` es inalcanzable, pero endurecer a `result.check != "ok"` y exigir además que el registro `check-<stamp>.json` exista (si `record_check` falla la copia queda UNKNOWN y aun así se borra).

**P2-4** `delete_houses` hace una transacción que abarca `main`, `stats` y `addon` adjuntas; en modo WAL SQLite no garantiza atomicidad global entre ficheros adjuntos ante un corte. Con la copia previa no hay pérdida, pero conviene documentarlo en la recuperación ("si se interrumpe, restaurar las tres BD de la misma hora").

**P2-5** "Space freed … given back at the next start": confirmar que `compact.vacuum_pending` detecta este borrado (antes se llamaba explícitamente a `give_space_back`); si no, el texto promete algo que no ocurre.

**Veredicto #156: APPROVE WITH REMARKS.** Reduce estrictamente el riesgo respecto a `main` (elimina el borrado automático al arrancar). P1-1 y P1-2 deben resolverse antes de dar por cumplido el requisito del PO, pero no empeoran `main`.

---

## PR #160: archivo de datos históricos de mercado

### Qué cumple

- Vista previa exacta (ficheros, casas, mercado, periodo, carpeta, espacio libre/necesario) y una confirmación normal; la ejecución recalcula la vista previa con el mismo `now`/corte y exige `same_scope`; todo dentro de `scheduler.locked`.
- Por fichero: sha256 → copia a `.part` + fsync → relectura sha256 → `os.link` (no sobrescribe) o `rename` si no hay enlaces duros → fsync del directorio → registro en `manifest.jsonl` con fsync → comprobación de tamaño+mtime → solo entonces `unlink` del original. Los cortes entre pasos se recuperan bien al reejecutar (se reconoce como duplicado, se escribe el registro que faltaba, se borra el original). Falta de espacio → `ArchiveStop`; error de permisos/copia → "kept" con el original intacto.
- El manifiesto cubre región, mercado (actual y natural), facción, casa, fecha/hora, origen, `restore_to`, fecha de archivo, tamaño, sha256; README con recuperación manual y con `certutil`.
- Cálculo de espacio misma unidad/otra unidad razonable, y además comprobación por fichero.

### Hallazgos

**P0-1 (#160) Si la carpeta de archivo es la carpeta de datos (o un enlace/unión que apunta a ella), se borran los originales sin copia. REPRODUCIDO.**
`archive.py:584-587` solo rechaza un archivo *dentro* de `<data>/snapshots`. Con `archive_dir == data_dir` (basta con elegir la carpeta de datos con "Browse..." en Settings > Archive folder), `root / item.rel` es **el propio original**: `archive_file` (`archive.py:480-490`) lo ve existir con el mismo sha256 → estado `duplicate` → escribe el registro → `source.unlink()` (`archive.py:520`). Resultado de la prueba de sondeo:

```
Archived 0 raw download(s) (0.0 MB). 2 were already in the archive with the same content
(not copied again; their originals were removed).
LEFT ['0542_house_110.json.gz', '0542_house_114.json.gz']   # 113 y 120 perdidos, sin copia
```

Lo mismo con `<archive>/snapshots` como enlace simbólico (en Windows: unión/junction) a `<data>/snapshots`, y con una carpeta de día que sea un enlace hacia el archivo (`preview_archive` filtra `path.is_symlink()` del fichero pero no del directorio del día, `archive.py:263-269`). En Windows, además, una diferencia de mayúsculas o una ruta UNC/unidad mapeada al mismo sitio pasaría la comparación textual.
*Arreglo (los tres):*
1. En `archive_file`, antes de tratar un candidato como duplicado y antes de cualquier `unlink`: `if os.path.samefile(source, candidate): return FileOutcome(..., "kept", message="the archive and the data folder are the same file")`. Es la defensa que cubre enlaces, junctions, mayúsculas y rutas de red.
2. En `archive_market_data` rechazar `root` si `root.resolve()` es la carpeta de datos, está dentro de ella fuera de `archive/`, o la contiene (`_inside` en ambos sentidos con `datamove._inside`), y si `os.path.samefile(root / "snapshots", data_dir / "snapshots")` cuando ambos existen. Validarlo también al guardar Settings.
3. En `preview_archive` saltar directorios de día que sean enlaces (`day_dir.is_symlink()` y, en Windows, reparse points: `os.stat(..., follow_symlinks=False).st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT`).
Añadir los dos tests de sondeo (root = data_dir; snapshots enlazado) como regresión.

**P0-T (transversal, preexistente; bloquea dar por cumplido el requisito del PO) La app borra automáticamente todos los `.json.gz` de más de 3 días.**
`config.py` `keep_snapshots_days: int = 3` y `downloader.py:466` → `storage.prune_snapshots` (`storage.py:259-271`) hacen `shutil.rmtree(day_dir, ignore_errors=True)` tras **cada** descarga, para todas las casas, sin archivar. Con la configuración por defecto el archivo de #160 solo llega a ver ficheros de los últimos 3 días; todo lo anterior ya se ha perdido, y lo que se restaure con `archive.restore` se vuelve a borrar en la siguiente descarga (el README lo advierte, `archive.py:363-365`). Esto contradice "conservar las descargas originales .json.gz mediante un ARCHIVO seguro" y es la respuesta a "¿algo más puede borrar automáticamente datos de otras casas?": **sí**.
*Arreglo:* que la poda deje de borrar y pase por el archivo (`archive_file` por fichero, sin confirmación porque es reversible, con el mismo manifiesto), o como mínimo cambiar el valor por defecto a 0 (conservar todo) y migrar configuraciones existentes con un aviso; nunca `rmtree(..., ignore_errors=True)` sobre datos originales. También la acción manual "Delete selected downloads" (`history.delete_raw_files`, `history.py:1346-1356`) borra `.json.gz` sin archivo: debería archivar.

**P1-3 (#160) `datamove.delete_folder` puede borrar el archivo si `archive_dir` apunta dentro de la carpeta de datos antigua.**
Con `archive_dir` vacío el archivo vive en `<data>/archive/market-data` y "Move data" lo copia (solo verificado por tamaño, `datamove.py:184-191`); bien. Pero si `archive_dir` está configurado con una ruta absoluta dentro de la carpeta de datos (p. ej. `D:\AF\data\archive`, perfectamente posible con Browse), tras mover los datos el ajuste sigue apuntando a la carpeta vieja; si el usuario archiva entre el movimiento y "Delete old copy", esos originales viven solo en la carpeta vieja y `delete_folder` (`datamove.py:227-245`, llamado desde `gui/app.py:614` con `keep=data_dir` únicamente) los borra. Lo mismo ocurre con `backup_dir` (preexistente).
*Arreglo:* `delete_folder(folder, keep, also_keep=[archive_folder(...), backup_folder(...)])` que rechace si alguna de esas rutas resueltas está dentro de `folder`; además, en `move_data`, si `archive_dir` está dentro de la carpeta de datos, reescribirlo a la nueva ruta o vaciarlo; verificar los ficheros del archivo por sha256 contra el manifiesto al mover (no solo tamaño), y mostrar en la confirmación de "Delete old copy" si contiene un `manifest.jsonl`.

**P1-4 (#160) `archive_dir` relativo se resuelve contra el directorio de trabajo del proceso.**
`archive.archive_folder` (`archive.py:73-75`) usa `Path(configured)` tal cual; `data_dir` relativo se resuelve contra la carpeta de la app (`cfg.data_path(base)`). En Windows (acceso directo, autoarranque) el cwd puede ser `C:\Windows\System32` o cambiar entre ejecuciones: el archivo queda partido en sitios distintos y el manifiesto de uno no conoce el otro. *Arreglo:* resolver relativo contra `base` igual que `data_dir` y guardar en el manifiesto/README la ruta absoluta; o rechazar rutas relativas en Settings.

**P1-5 (#160) La recuperación depende solo del manifiesto; no hay acción de restauración en la interfaz.**
`restore()` existe pero solo como función Python (README, `archive.py:353-355`); para el usuario final la recuperación es manual. Si una línea del manifiesto se daña, `read_manifest` (`archive.py:295-313`) la salta con un warning y `restore()` ignora ese fichero aunque esté en el archivo. *Arreglo:* (a) botón "Restore from archive..." con vista previa (filtro casa/fechas) y una confirmación; (b) `restore()` y una acción "Verify archive" que recorran también los `.json.gz` del archivo sin registro (deducen región/casa/fecha del nombre) y avisen de líneas dañadas; (c) copia del manifiesto (`manifest.jsonl.bak` rotada tras cada ejecución, o un sha256 por línea).

**P2-6** `_copy_verified` (`archive.py:451-461`): tras un `os.link` correcto, si el `tmp.unlink()` del `finally` falla (antivirus en Windows bloquea `.part`), la excepción sustituye al retorno normal: `archive_file` informa "copy failed" aunque el destino exista sin registro. No pierde datos (el original queda y la siguiente ejecución lo reconoce como duplicado), pero el mensaje es falso y queda un `.part` hard-linkeado. *Arreglo:* `try: tmp.unlink() except OSError: log.warning(...)` dentro del `finally`, y limpiar `.part` huérfanos al empezar.

**P2-7** Fallback `os.rename` sin enlaces duros (`archive.py:455-458`, también `_write_readme` 379-381): en POSIX `rename` sobrescribe, así que hay una carrera TOCTOU entre `target.exists()` y `rename`. Bajo `scheduler.locked` es improbable. En Windows `os.rename` falla si existe (seguro). *Arreglo:* en POSIX usar `os.open(target, O_CREAT|O_EXCL)` + `os.replace` sobre ese marcador, o `renameat2(RENAME_NOREPLACE)` si está disponible.

**P2-8** Durabilidad del manifiesto: la primera creación de `manifest.jsonl` hace `fsync` del fichero pero no del directorio (`archive.py:316-328`); en POSIX un corte podría perder la entrada de directorio del manifiesto con originales ya borrados. *Arreglo:* `_fsync_dir(root)` tras crear el manifiesto (y tras `_write_readme`).

**P2-9** La relectura sha256 de la copia (`archive.py:447`) se sirve casi siempre de la caché del SO, no del disco; verifica el contenido escrito, no el medio. Aceptable, pero documentarlo; para unidades de red/USB considerar abrir con `O_DIRECT`/`FILE_FLAG_NO_BUFFERING` o reverificar en una pasada posterior ("Verify archive").

**P2-10** Espacio "misma unidad" (`archive.py:286-290`) se decide por `st_dev`; en Windows con dos recursos de red distintos puede coincidir y subestimar `needed`. No hay pérdida (la comprobación por fichero `archive.py:494` para antes), pero la vista previa podría prometer un espacio suficiente que luego no lo es. Usar el total cuando el destino o el origen sea UNC/unidad de red.

**P2-11** `restore()` valida `..` y rutas absolutas en `restore_to`, pero no `is_absolute()` en `file` (`archive.py:667-668`): un manifiesto manipulado podría leer fuera del archivo. Solo lectura, sin pérdida; añadir la comprobación.

**P2-12** Rutas largas de Windows (>260): `.<nombre>.part` dentro de `snapshots/<región>/<día>/` en un `archive_dir` profundo falla con `OSError` → "kept" (seguro), pero sin explicación útil. Detectar la longitud en la vista previa o usar el prefijo `\\?\`.

**P2-13** `history.py:446-455` (rellenar `server_type` NULL leyendo el último `.json.gz`) usa `DEFAULT_TYPE` si el fichero falta: tras archivar, una casa sin tipo quedaría mal clasificada sin aviso. Caso raro (solo casas con `server_type` NULL); buscar también en el archivo o dejar NULL.

**Veredicto #160: REQUEST CHANGES.** El diseño por fichero es sólido frente a cortes, falta de espacio y errores de copia, pero P0-1 borra originales sin copia con una configuración que la propia interfaz permite elegir. P1-3/P1-4/P1-5 deben ir en la misma ronda. P0-T es preexistente pero hace que el objetivo del PO (no perder nunca `.json.gz`) no se cumpla con la configuración por defecto: corregirlo aquí o en un PR inmediato antes de cerrar la fase.

---

## Resumen de hallazgos

| ID | Sev. | PR | Ubicación | Resumen |
|---|---|---|---|---|
| P0-1 | P0 | #160 | archive.py:480-490, 520, 584-587 | archivo = carpeta de datos / enlace → originales borrados sin copia (reproducido) |
| P0-T | P0 (preexistente) | ambos | downloader.py:466, storage.py:259-271, config `keep_snapshots_days=3` | poda automática de todos los `.json.gz` >3 días sin archivar |
| P1-1 | P1 | #156 | homehouse.py:468 | rotación (3) de la copia previa al borrado elimina la única copia de filas antiguas |
| P1-2 | P1 | #156 | homehouse.py:330-332, 339-343 | el texto promete que los `.json.gz` se conservan; la poda los borra |
| P1-3 | P1 | #160 | datamove.py:227-245, gui/app.py:614 | "Delete old copy" puede borrar un `archive_dir` absoluto dentro de la carpeta vieja |
| P1-4 | P1 | #160 | archive.py:73-75 | `archive_dir` relativo resuelto contra el cwd |
| P1-5 | P1 | #160 | archive.py:295-313, 650-697 | sin restauración en la interfaz; líneas dañadas del manifiesto dejan ficheros sin recuperar |
| P2-1..5 | P2 | #156 | ver arriba | docstring, `addon_sellers`, check `""`, atomicidad multi-BD, VACUUM |
| P2-6..13 | P2 | #160 | ver arriba | `.part` con antivirus, TOCTOU rename POSIX, fsync dir manifiesto, verificación en caché, `st_dev` en red, `file` absoluto, rutas largas, `server_type` |

---

## Segunda revisión (e52c440)

Fecha: 2026-12-20 · Revisor: Claude (subagente independiente, solo lectura) · PR #160 `claude/archive-market-data` @ `e52c440` (anterior revisado `a28cb4a`; base `claude/only-my-house-safety` @ `9b06858` fusionada en `223c053`). Diff revisado: `a28cb4a..e52c440` (archive.py, datamove.py, gui/app.py, gui/page_tools.py, tests).

**Veredicto #160: APPROVE WITH REMARKS.** P0-1 está corregido y no he conseguido reproducir ninguna pérdida con las variantes nuevas; restore nunca sobrescribe, verify es de solo lectura y la lógica de `.bak` no pierde registros. Quedan observaciones P2 (ninguna pierde datos). P0-T sigue abierto (preexistente, fuera de este PR por decisión explícita en el commit: `storage.prune_snapshots / keep_snapshots_days / delete_raw_files unchanged`).

### Verificaciones ejecutadas (/home/user/wt/archive @ e52c440)

| pytest (`tests`) | ruff (`auction_forever tests run.py`) | mypy |
|---|---|---|
| 1459 passed (135 s), EXIT 0 | All checks passed | Success, 58 archivos |

Sondeos temporales en `/tmp/probe` (fuera del repositorio, ya borrados; `git status` limpio): 9 pruebas, todas sin pérdida.

| Variante | Resultado |
|---|---|
| archivo = carpeta padre de los datos (los datos dentro del archivo) | rechazado: "contains the data folder"; originales intactos |
| `<data>/archive/../archive2` (`..` y prefijo parecido a `archive`) | rechazado: "cannot be inside the data folder" (comparación por componentes, `archive2` ≠ `archive`) |
| `<data>/archive/..` | rechazado: "is the data folder itself" |
| `<data>/archive/../snapshots` | rechazado |
| `<data>/archive` enlace simbólico → `<data>` | rechazado (resolve) |
| `<data>/archive` enlace → `<data>/snapshots/eu` | rechazado |
| `<data>/snapshots/eu` enlace → `<archivo>/snapshots/eu` (datos dentro del archivo vía enlace) | rechazado: "a link or junction" |
| `<archivo>/snapshots/eu/<día>` enlace → día de los datos (no lo ve `archive_root_problem`) | defensa por fichero (`samefile`): ambos "kept", nada borrado |
| ficheros del archivo como enlaces simbólicos a los originales | "kept", nada borrado |
| enlace duro del original en el archivo | cubierto por test del PR (`test_a_hard_link_of_the_original_in_the_archive_is_not_a_copy`) |
| restaurar con `data_dir` = el propio archivo | 0 restaurados, 2 "already in place"; ningún byte del archivo cambia |
| restaurar sobre un fichero distinto con el mismo nombre | "conflict", el fichero existente queda intacto; la copia restaurada es un inodo nuevo (no comparte enlace duro con el archivo) |
| verify con línea dañada en el manifiesto | informa 1 línea dañada; mtime y contenido de todos los ficheros del archivo idénticos antes/después |
| manifiesto borrado y nueva ejecución | 3 registros recuperados (2 del `.bak` + 1 nuevo); verify los encuentra todos |

Mayúsculas/minúsculas: no reproducible en Linux. En Windows `Path.resolve()` (realpath con `GetFinalPathNameByHandle`) devuelve el caso real y `PureWindowsPath.relative_to` no distingue mayúsculas; además `_same_file(root, data_dir)` y la defensa por fichero cubren el caso. En macOS `realpath` no normaliza el caso, pero la comprobación por fichero sigue impidiendo borrar (ver P2-R5).

### Estado de los hallazgos anteriores

| ID | Estado | Comprobación |
|---|---|---|
| P0-1 | **Corregido** | `archive_root_problem` (`archive.py:127-155`) en vista previa, ejecución (`archive.py:760-763`) y Settings (`gui/app.py:149-154`); `samefile` antes de contar duplicado (`archive.py:652-656`) y antes del `unlink` (`archive.py:693-695`); días y ficheros enlazados (symlink y reparse point) excluidos (`archive.py:348, 352`). Tests de regresión con los dos sondeos originales. |
| P1-3 | **Corregido** | `datamove.delete_problem` (`datamove.py:227-243`) rechaza si el archivo o las copias de seguridad están dentro de la carpeta vieja o la contienen; se comprueba antes de preguntar (`gui/app.py:675-682`) y otra vez en `delete_folder`. Residual en P2-R3. |
| P1-4 | **Corregido** | `archive_folder(..., base)` resuelve rutas relativas contra la carpeta de la app (`archive.py:82-96`); todas las llamadas de la GUI pasan `base`. |
| P1-5 | **Corregido** | "Restore from archive..." con filtros, vista previa, una confirmación, bajo `scheduler.locked`, rechazo si el alcance cambió (`expected`); "Verify archive" de solo lectura; `manifest.jsonl.bak`; restore/verify encuentran ficheros sin registro por su nombre. |
| P2-6 | Corregido | `finally` tolera el fallo al borrar `.part`; `.part` huérfano se desenlaza antes de escribir (no se trunca un enlace duro). |
| P2-7 | Sin cambio | TOCTOU de `os.rename` en POSIX sin enlaces duros; bajo `scheduler.locked`, aceptable. |
| P2-8 | Corregido | `_fsync_dir` tras crear el manifiesto y el README. |
| P2-11 | Corregido | `_bad_record` rechaza `file`/`restore_to` absolutos, con unidad o con `..`. |
| P2-9, P2-10, P2-12, P2-13 | Sin cambio | Sin pérdida de datos; siguen como observaciones. |
| P0-T | **Abierto (preexistente)** | `storage.py:259-271` sigue haciendo `rmtree(..., ignore_errors=True)` de los días > `keep_snapshots_days` (3 por defecto). El PR solo añade el aviso en la restauración. Sigue bloqueando dar por cumplido el requisito del PO de no perder nunca `.json.gz`; necesita su propio PR. |

### Revisión del código nuevo: restore / verify / `.bak`

- **Restore nunca sobrescribe.** `preview_restore` (`archive.py:964-1006`) marca como `present`/`conflict` todo destino existente (también dos registros con el mismo `restore_to`). `_copy_verified` usa `os.link(tmp, target)` (falla si existe) y, sin enlaces duros, comprueba `target.exists()` antes de `os.rename` (TOCTOU solo en POSIX, bajo bloqueo). El único `unlink` que hace es del propio `.part` temporal. El archivo nunca se modifica. Correcto.
- **Verify es de solo lectura** (`archive.py:1094-1132`): solo `_read_lines`, `sha256_of`, `stat` y `rglob`; no llama a `backup_manifest` y corre bajo `scheduler.locked`. Confirmado con sondeo (mtimes y contenidos iguales).
- **`.bak` nunca pierde registros** (`archive.py:428-458`): no se reescribe si el manifiesto tiene líneas dañadas o si le falta algún registro (clave `file`+`sha256`) del `.bak`; escritura con temporal + fsync + `os.replace` + fsync del directorio. `read_manifest` une ambos. Correcto, pero ver P2-R1.

### Hallazgos nuevos

No hay P0 ni P1.

**P2-R1 La copia `manifest.jsonl.bak` se congela para siempre tras un solo corte de luz o la pérdida del manifiesto.** `_append_manifest` (`archive.py:464-479`) añade un salto de línea tras una línea cortada pero la deja en el fichero, así que `_read_lines` la cuenta como dañada en todas las ejecuciones siguientes y `backup_manifest` (`archive.py:438-440`) no vuelve a actualizar el `.bak`. Igual si `manifest.jsonl` se borra: el nuevo tiene menos claves que el `.bak` (`archive.py:442-444`). Reproducido: tras un corte, `main` = 3 registros + 1 línea dañada, `.bak` = 2 registros. No se pierde nada en ese momento (los registros existentes están en uno u otro fichero), pero desde entonces los registros nuevos solo tienen una copia, en silencio, y no hay forma en la interfaz de volver a un estado "clean" (verify avisa en cada ejecución). *Arreglo:* que `backup_manifest` escriba la **unión** de los registros válidos de ambos ficheros (en un temporal, fsync, `os.replace`) en lugar de copiar el manifiesto byte a byte, siempre que la unión contenga todas las claves del `.bak`; o un "Repair manifest" que reescriba `manifest.jsonl` con la unión y guarde el original como `manifest.jsonl.damaged-<fecha>`.

**P2-R2 `verify.from_backup` cuenta mal si el manifiesto tiene claves repetidas.** `archive.py:1102` resta el número de claves únicas del manifiesto al total de `read_manifest`, que incluye las repetidas. Con el código actual no se escriben repetidos, pero un manifiesto unido a mano o una futura reescritura daría "N record(s) are only in manifest.jsonl.bak" falso y `clean = False`. *Arreglo:* `len({_key(r) for r in records}) - len({_key(r) for r in main})`.

**P2-R3 (residual de P1-3) "Delete old copy" borra la copia vieja del archivo por defecto (`<data>/archive/market-data`) habiendo verificado la nueva solo por tamaño.** `datamove.py:184-188`. Es la única copia de originales ya borrados de `snapshots`. *Arreglo:* antes de borrar la carpeta vieja, si contiene `archive/market-data/manifest.jsonl`, ejecutar `archive.verify` sobre la copia nueva y exigir `clean` (o al menos que no haya `missing`/`mismatched`); mostrarlo en la confirmación.

**P2-R4 Settings solo comprueba el archivo cuando cambia `archive_dir`** (`gui/app.py:149`). Si cambia la carpeta de datos (Move data) con un `archive_dir` absoluto ya configurado, la combinación no se valida al guardar. No hay pérdida: `archive_market_data` la vuelve a comprobar y la vista previa muestra "REFUSED". *Arreglo:* comprobar también cuando cambie `data_dir`, o siempre.

**P2-R5 `archive_root_problem` no detecta un día del archivo enlazado al día de los datos, ni (en macOS) una ruta con distinto caso dentro de la carpeta de datos.** La vista previa no muestra problema y la ejecución acaba con todos los ficheros "kept: the archive and the data folder are the same file" (sin pérdida gracias a la defensa por fichero). Solo es un mensaje poco claro; opcionalmente comprobar también los días con `samefile`.

**P2-R6 Restore no comprueba `archive_root_problem`** (`gui/app.py:297-339`). Con archivo = datos el resultado es inocuo (todo "already in place", sondeado), pero `preview_restore` trata todos los `.json.gz` de `<data>/snapshots` como "archived without a record" y calcula su sha256: lento y confuso. *Arreglo:* rechazar restore/verify con el mismo mensaje cuando `archive_root_problem` no está vacío.

### Resumen segunda revisión

| ID | Sev. | Ubicación | Resumen |
|---|---|---|---|
| P0-1 | corregido | archive.py:127-155, 652-656, 693-695 | sin pérdida en 13 variantes sondeadas |
| P1-3/P1-4/P1-5 | corregidos | datamove.py:227-243; archive.py:82-96; archive.py:428-458, 964-1132 | — |
| P0-T | abierto, preexistente | storage.py:259-271 | la poda automática sigue borrando `.json.gz` > 3 días; PR aparte |
| P2-R1 | P2 | archive.py:438-444, 464-479 | el `.bak` deja de actualizarse para siempre tras una línea cortada o la pérdida del manifiesto |
| P2-R2 | P2 | archive.py:1102 | `from_backup` mal contado con claves repetidas |
| P2-R3 | P2 | datamove.py:184-188 | la copia del archivo se verifica solo por tamaño antes de "Delete old copy" |
| P2-R4 | P2 | gui/app.py:149 | Settings no revalida el archivo si cambia la carpeta de datos |
| P2-R5 | P2 | archive.py:127-155 | día enlazado / caso en macOS: sin aviso en la vista previa (protegido por fichero) |
| P2-R6 | P2 | gui/app.py:297-339 | restore/verify no rechazan un archivo inválido |
