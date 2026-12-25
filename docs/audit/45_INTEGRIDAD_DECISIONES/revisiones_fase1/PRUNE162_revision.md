# Revisión independiente: PR #162 "Archivar en vez de borrar" (retención y Delete selected)

Fecha: 2026-12-20 · Revisor: Claude (subagente, solo lectura: sin commits, sin pushes, sin comentarios en GitHub)

| PR | Rama / commit | Diff revisado | Veredicto |
|---|---|---|---|
| #162 (draft) | `claude/archive-instead-of-prune` @ `99f1561` | `e52c440..99f1561` (base `claude/archive-market-data`) | **APPROVE WITH REMARKS** |

No he encontrado ningún camino en el que se borren filas de SQLite de una descarga cuyo fichero existente en la carpeta de datos no esté archivado y verificado (sha256 + registro en el manifest). Tampoco he encontrado ningún camino en el que un original se borre sin una copia verificada. Por eso no hay P0. Hay un P1 de robustez en la detección de "unidad no montada" y varios P2. Los P2 son de concurrencia entre procesos, de precisión de la vista previa, de rendimiento a largo plazo y de un hueco en los tests.

## Verificaciones ejecutadas

| Comprobación | Resultado |
|---|---|
| `cd downloader && python -m pytest -q -p no:cacheprovider tests` | **1504 passed** (139,8 s), EXIT 0 |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` | Success: no issues found in 58 source files |
| `git status` del worktree `/home/user/wt/prune` | limpio (todas las pruebas de sondeo se hicieron en una copia en `/tmp/mut`) |

### Mutaciones (copia en /tmp, suites `test_safe_delete.py`, `test_retention.py`, `test_archive.py`)

| # | Mutación | ¿La detectan los tests? |
|---|---|---|
| M1 | Borrar las filas de toda la selección antes de asegurar los ficheros (`delete_rows(preview.ids)` al principio) | Sí, 13 fallos |
| M2 | Quitar la verificación sha256 de la copia (`if copied != sha` → `if False`) | Sí, 2 fallos |
| M3 | En `_secure_scan`, aceptar la copia archivada sin recalcular su sha256 (`if True`) | **No, 79 passed** (ver P2-6) |
| M4 | `expect_states` sin el estado `changed` | Sí, 1 fallo |
| M5 | Retención sin el periodo de gracia de los restaurados | Sí, 2 fallos |
| M6 | `_secure_scan` acepta un `FileOutcome` no `secured` | Sí, 6 fallos |
| M7 | `archive_file` sin la comprobación de "el original cambió durante la copia" | Sí, 1 fallo |
| M8 | `archive_unavailable` sin la memoria de archivos usados | Sí, 1 fallo |
| M9 | Sin la cola de reintentos de 24 h | Sí, 2 fallos |
| M10 | Tratar como `missing` todo lo que no está disponible | Sí, 1 fallo |
| M11 | No escribir `delete-downloads-pending.json` | Sí, 4 fallos |

Los tests son significativos. El único hueco real es M3: la reverificación sha256 de un fichero "ya archivado" con el mismo tamaño pero contenido corrupto. Comprobé a mano que el código real lo trata bien (sondeo A: las filas se conservan, `kept` = "archived copy is missing or damaged (sha256)"), pero ningún test fija ese comportamiento.

### Sondeos ejecutados (copia en /tmp)

| Sondeo | Resultado |
|---|---|
| A. Copia archivada con *bit rot* del mismo tamaño y sin original. La vista previa dice "archived" | Correcto: las filas **no** se borran |
| B. Una restauración de otro proceso termina entre `read_restored` y `retention_candidates` de la retención | **Reproducido**: el fichero recién restaurado vuelve al archivo en esa misma ejecución (P2-1) |
| C. "Finish interrupted deletion" con el archivo ocupado por otro proceso | **Reproducido**: se rechaza (bien) pero se vacía `delete-downloads-pending.json` (P2-2) |
| D. Una lectura fallida transitoria de `archive-status.json` seguida de cualquier escritura de estado, y después la unidad se desmonta (el punto de montaje queda vacío) | **Reproducido**: `archives` se pierde, `archive_unavailable` devuelve `""` y se escribiría en el punto de montaje vacío (P1-1) |
| F. Fichero raw que es un enlace simbólico | Estado `missing`: se borran las filas y el destino del enlace no se archiva (P2-4) |

---

## Qué cumple (frente a los requisitos del PO)

- **Retención** (`archive_old_downloads`, `archive.py:1673-1733`):
  - Fichero a fichero con `archive_file`: copia en `.part`, fsync, sha256, `os.link` sin sobrescribir y registro en el manifest antes del `unlink`.
  - Cubre todas las casas, incluido el mercado propio. Nunca toca la carpeta de hoy ni `.tmp`, `.part`, enlaces o *junctions*.
  - Solo hace `os.rmdir` de carpetas de día vacías (`_remove_empty`, `:1651`). `0` la desactiva (también en `downloader.py:466`).
  - No toca la base de datos (lo comprueba `test_retention_never_changes_the_database`).
  - Si falla, el original se queda. `storage.prune_snapshots` captura cualquier excepción.
- **Delete selected**:
  - La vista previa real (`preview_delete_downloads`, `:1864`) distingue disponible, archivado, missing y dañado, por región y mercado.
  - Hay dos confirmaciones.
  - Al ejecutar, la vista previa se recalcula bajo `scheduler.locked`. `expect_states` (`:1913`) nunca borra más de lo mostrado: un fichero que desaparece pasa a `changed` y se conserva.
  - Cada descarga se asegura con `_secure_scan` (`:1983`): archivado y verificado, o copia ya archivada **reverificada con sha256**, o ausencia confirmada. Solo después se ejecuta `delete_rows(ok)` (`:2091`), por bloques de 100.
  - Un fallo de una descarga conserva sus filas y su fichero, y `ArchiveStop` detiene el resto como "not tried".
- **Reanudación**:
  - Un corte entre la copia y el manifest se resuelve como `duplicate` y se añade el registro que faltaba.
  - Un corte entre el manifest y el `unlink` se resuelve como `duplicate` sin registro nuevo.
  - Un corte entre el archivado y las filas: la vista previa lo ve como `archived` y la ejecución lo reverifica y borra. No hay duplicados ni sobrescrituras.
- **Orden de cerrojos**: no hay *deadlock*.
  - En la GUI el orden es WorkGate exclusivo → conexión a la BD → `archive_lock` (espera 30 s).
  - La retención, en el proceso de descarga, usa `wait=0` y nunca espera el cerrojo. Además no abre ninguna transacción de escritura antes de pedirlo (`house_markets` solo hace `SELECT`).
  - `restore` y `archive_market_data` no tocan la BD.
  - `flock` y `msvcrt.locking` entran en conflicto también entre hilos del mismo proceso (descriptores distintos).
- **Windows**:
  - `os.link` con *fallback* a `rename` tras comprobar `exists()` bajo el cerrojo (FAT, exFAT y recursos compartidos sin enlaces duros).
  - Un `.part` bloqueado por el antivirus no convierte una copia correcta en "copy failed".
  - El `unlink` de un original de solo lectura o bloqueado da `kept` + `secured`, se reintenta cada 24 h y no bloquea la cola.
  - Si una ruta larga hace fallar la copia, el original se queda (falla de forma segura).
- **Tope de 500 ficheros / 60 s y cola de reintentos**: los ficheros que fallan se apartan 24 h (`failed_at`) y no bloquean a los demás. Siempre avanza al menos un fichero por ejecución.
- **Sin otros borrados automáticos de raw**: `history.delete_raw_files` desaparece. Lo que queda (`downloader.py:456`, el `.tmp` de una descarga sin cambios, y `datamove.delete_folder`, manual) ya existía antes y no borra originales automáticamente.

---

## Hallazgos

### P1-1. La protección "unidad no montada" depende de una lista frágil en `archive-status.json` y se pierde en silencio (falso negativo)

`archive_unavailable` (`archive.py:184-206`) solo rechaza un punto de montaje vacío si `str(root)` aparece en `read_status(data_dir)["archives"]`. Esa lista vive en el mismo documento que se reescribe entero (leer, modificar, escribir) en cada `write_status` y `_remember_archive` (`:209`, `:2164`). Hay tres formas de perderla:

1. **Lectura fallida.** `read_status` (`:2172`) devuelve `{}` ante cualquier `OSError` o `ValueError`, por ejemplo un *sharing violation* en Windows mientras otro proceso hace `os.replace` del mismo fichero, o el antivirus. La siguiente `write_status` escribe entonces un documento **sin `archives`**. Lo reproduce el sondeo D: después de un fallo de lectura, `archive_unavailable` devuelve `""` con el punto de montaje vacío.
2. **Actualización perdida entre procesos.** La `write_status` final de `delete_downloads` (`:2107`, y también la de `:2060`) se hace **fuera** de `archive_lock`. Puede pisar el primer `_remember_archive` que la retención del proceso de descarga acaba de escribir bajo el cerrojo.
3. **Ni fsync ni comparación robusta.** `_write_json` (`:2150`) no hace fsync antes del `os.replace`, así que un corte de luz puede dejar un fichero vacío y la memoria se pierde. Además la comparación es de cadena exacta: `D:\AF` frente a `d:\af` en Windows no coinciden.

**Consecuencia**: no se pierde ningún dato, pero el sistema falla "abierto".

- En Linux/macOS con un punto de montaje persistente (`/mnt/usb`), o en Windows con una carpeta montada, la retención crea un archivo nuevo en el disco del sistema, bajo el punto de montaje. Esos ficheros quedan ocultos cuando la unidad se vuelva a montar y el archivo queda partido en dos sin aviso.
- La vista previa de Delete selected muestra como `missing` ("no raw data can be kept") descargas que sí están archivadas en la unidad desmontada.

Son justamente los casos "destino no disponible" y "misma u otra unidad" de los requisitos.

**Corrección propuesta:**
- (a) Guardar los archivos conocidos en un fichero propio que solo crezca, por ejemplo `<data>/archive-known.json`, escrito con fsync y unión de conjuntos. Que nunca se reescriba a partir de una lectura fallida: si la lectura falla por algo distinto de `FileNotFoundError`, que `archive_unavailable` devuelva un problema (fallar cerrado).
- (b) Escribir además un marcador de identidad en el propio archivo (`<archive>/.archive-id` con un UUID) y recordarlo junto a la ruta normalizada (`os.path.normcase(os.path.abspath(...))`).
- (c) En `write_status` y `_write_status_doc`, mezclar siempre `archives` como unión con lo que haya en disco. Hacer la escritura final de `delete_downloads` dentro del `with archive_lock`.
- (d) Hacer fsync del `.part` en `_write_json`.
- Test: el sondeo D (un `read_text` que falla una vez seguido de un `write_status`, y después un punto de montaje vacío) debe terminar en "not available".

### P2-1. Carrera entre restaurar y la retención: un fichero recién restaurado puede volver al archivo en la misma ejecución

`archive_old_downloads` lee `read_restored` (`:1701`) y recorre la carpeta (`:1702`) **antes** de tomar `archive_lock` (en `move_to_archive`). Si una restauración de otro proceso (segunda instancia o CLI) termina justo entre esa lectura y el recorrido, o entre el recorrido y el `archive_lock`, sus ficheros entran en `todo` sin estar en `restored` y se archivan de nuevo al momento como `duplicate`. Lo reproduce el sondeo B. No se pierde nada, pero incumple "los ficheros restaurados no deben desaparecer inesperadamente". Dentro de una misma instancia no ocurre, porque el WorkGate separa la descarga de la restauración.

**Corrección**: volver a leer `read_restored` (y `failed_at`) **después** de adquirir `archive_lock` y filtrar `items` otra vez. Lo más sencillo es pasar a `move_to_archive` un predicado `skip(item)` que se evalúe dentro del cerrojo.

### P2-2. `delete-downloads-pending.json`: se borra cuando la ejecución no hizo nada, y la lectura-modificación-escritura no se coordina entre procesos

- `_pending(add=…)` (`:2062`) se escribe antes de tomar el cerrojo y `_pending(remove=preview.ids)` (`:2105`) se ejecuta **también** cuando el resultado es `refused` (por `ArchiveBusy` o `OSError`). Al reanudar ("Finish interrupted deletion…") con el archivo ocupado, el rechazo vacía la lista de pendientes. Lo reproduce el sondeo C: el botón desaparece aunque no se hizo nada.
- Con dos instancias, la B ve la lista de la A (su `_RUNNING` está vacío) y ofrece reanudar mientras la A trabaja. Si la B es rechazada, borra la lista de la A. Si después la A se cae, ya no queda indicación de que hubo un borrado interrumpido.

No se pierden datos: el estado en disco sigue siendo coherente (fichero archivado y filas presentes, y volver a seleccionar esas descargas lo termina). Se pierde la guía para reanudar, que es lo que pide el requisito de "reanudable".

**Corrección**:
- Quitar de la lista solo los ids que terminaron: `deleted` más los que ya no existen en la BD. Nunca quitar los de una ejecución `refused`.
- Escribir `_pending` dentro de `archive_lock`. Usar un fichero de pendientes por proceso (con `pid` y `since`) o, mejor, guardar las pendientes dentro del propio cerrojo.
- Mostrar "Finish interrupted deletion" solo si `archive_lock` está libre (con un intento no bloqueante).

### P2-3. `_remove_empty` se ejecuta sin cerrojo cuando el archivo está ocupado o no disponible

En las ramas `ArchiveBusy`, `OSError` y `problem` de `move_to_archive` (`:1590`, `:1641`, `:1646`), `finish()` se ejecuta **sin** `archive_lock` e incluye `_remove_empty(days)`. Mientras tanto, otro proceso que sí tiene el cerrojo (una restauración) puede haber hecho `target.parent.mkdir()` sobre esa carpeta de día y aún no haber abierto el `.part`. El `rmdir` la elimina y esa restauración falla. Es benigno, porque el archivo conserva el fichero y se informa del error, pero es evitable.

**Corrección**: en esas ramas, no ejecutar `_remove_empty`. Basta con un parámetro `finish(locked: bool)`.

### P2-4. La vista previa marca como `missing` descargas cuyo raw sí existe en otra forma

`preview_delete_downloads` (`:1891-1906`) y `_secure_scan` (`:1983`) solo miran `<rel>` (sin enlaces) y el manifest. Se clasifican como `missing`, y sus filas se borran con el texto "no raw data can be kept", en tres casos:

- **Un `<rel>.tmp` huérfano.** `history.record` confirma las filas (`downloader.py:611`) antes de `tmp.replace(final)` (`downloader.py:452`), así que una caída entre ambos deja filas cuyo raw solo existe como `.tmp`.
- **Un enlace simbólico o *junction*** (sondeo F).
- **Un raw archivado antes en otro `archive_dir`.**

El raw no se pierde en ningún caso, porque no se toca, pero el usuario consiente con información inexacta y ese raw no se archiva.

**Corrección**: añadir el estado `unfinished` (existe `<rel>.tmp`) y el estado `link`, y en ambos conservar las filas por defecto o archivar el `.tmp` como contenido. Para el caso de otro archivo, mencionar en el texto de `missing` que solo se busca en el archivo configurado.

### P2-5. Rendimiento: manifest completo en memoria, `refresh_latest_totals` por bloque y sha antes de comprobar el espacio

- `backup_manifest` (una vez al día dentro de la retención, `:1633`, **dentro** del cerrojo y fuera del tope de 60 s) y `_LazyManifest` (`:1551`, se carga entero en cuanto aparece un `duplicate`, por ejemplo cada fichero restaurado que vuelve tras 7 días) parsean el manifest completo a `dict`.
  - Medido con 200 000 registros (116 MB): lectura en 4,2 s con un pico de 425 MB; `backup_manifest` con un pico de **~850 MB** (manifest + `.bak`).
  - Con `only_my_house = False` y todas las casas (miles de ficheros al día), en un año eso son varios GB de pico en el proceso de descarga. Un `MemoryError` lo captura `prune_snapshots` sin pérdida de datos, pero degrada la descarga.
  - **Corrección**: copia de seguridad en *streaming*, comprobando que el `.bak` es prefijo del manifest (tamaño + hash del prefijo) sin parsear. Para el duplicado, buscar `(rel, sha)` recorriendo el fichero en *streaming* o mantener un índice ligero `set[(rel, sha)]`.
- `delete_downloads` llama a `delete_scans` en bloques de 100 (`:2091`), y cada llamada ejecuta `unify_factions` y `refresh_latest_totals()` (`history.py:1051-1053`). Con miles de descargas seleccionadas eso son decenas de recomputaciones completas de los totales.
  - **Corrección**: separar el `DELETE` (por bloques, tras asegurar cada uno) de las recomputaciones (una sola vez al final), o pasar una bandera `recompute=False` en los bloques intermedios.
- En `archive_file`, el sha256 del original (`:725`) se calcula **antes** de la comprobación de espacio libre (`:751`). Con el disco del archivo lleno, cada descarga relee entero el primer fichero de la cola para acabar en `ArchiveStop`.
  - **Corrección**: comprobar `free_bytes(root) < item.bytes + reserve` antes de leer, con `item.bytes` conocido.

### P2-6. Hueco de test: no se fija la reverificación sha256 de un "ya archivado"

La mutación M3 (aceptar la copia archivada sin sha256 en `_secure_scan`, `:2016-2019`) pasa todas las suites. `test_damaged_archived_copy_without_original_keeps_the_rows` solo cubre el caso de tamaño distinto, que la vista previa ya marca `damaged`.

**Corrección**: añadir el test del sondeo A. Archivar un fichero, quitar el original, voltear un byte de la copia (mismo tamaño), comprobar que la vista previa dice `archived` y que la ejecución conserva las filas, con `kept` que mencione sha256.

### P2-7. Una memoria de archivo obsoleta bloquea para siempre sin forma de resolverlo desde la app

Si el usuario borra o mueve a propósito un archivo externo y quiere empezar uno nuevo en la misma ruta, `archive_unavailable` rechaza siempre ("was used before but its manifest.jsonl is not there now… is the drive connected?"). La retención no archiva nunca y Delete selected queda bloqueado, sin ninguna acción en la GUI salvo editar `archive-status.json` a mano.

**Corrección**: en Maintenance, ofrecer "Use this folder as a new archive…" con una confirmación explícita, que quite esa ruta (o su `archive-id`, ver P1-1) de la memoria.

### P2-8. Exactitud de los textos y la trazabilidad de Delete selected

- `_secure_scan` (`:2005-2010`) cuenta como `archived` (y suma `bytes`) un resultado `kept` + `secured`, es decir, "archived and checked, but the original could not be removed". El texto dice "moved to the archive" aunque el original sigue en la carpeta de datos (la retención lo moverá más tarde como `duplicate`). Conviene contarlo aparte ("archived, original still in the data folder").
- En las descargas `already` (archivadas antes, por ejemplo por la retención) y `missing` no queda ningún registro de que se borraron sus filas. El manifest solo lleva `reason = download deleted` para las que se copian en esa ejecución. Para distinguir más tarde "restaurar ficheros" de "reconstruir registros", conviene un registro de eventos de solo añadido, por ejemplo `<data>/deleted-downloads.jsonl` con `scan_id`, región, casa, `taken_at`, `rel`, sha256 (si existe) y fecha. Puede ir también como un registro de tipo `event` en el manifest, si sus lectores lo ignoran.

---

## Respuestas puntuales a las preguntas del encargo

- **¿Hay filas borradas sin un fichero archivado de forma segura?** No, cuando el raw existe como `<rel>` normal: solo se borran tras `secured` (copia verificada + manifest) o tras reverificar con sha256 la copia archivada. La excepción es la clasificación `missing` de P2-4 (`.tmp`, enlace, otro archivo), donde los datos tampoco se pierden.
- **¿Hay desajuste entre la vista previa y la ejecución?** Está cubierto por `expect_states`, y la ejecución vuelve a comprobarlo todo bajo el cerrojo.
- **Fichero de pendientes**: si está corrupto se trata como vacío (falla abierto, solo se pierde la guía). Si está obsoleto se limpia con `forget_pending`. Con ejecuciones concurrentes o dos instancias, ver P2-2.
- **Orden de cerrojos**: no hay *deadlock* (ver "Qué cumple").
- **Retención contra una restauración o un borrado de la GUI**: el cerrojo los separa. Queda la ventana de P2-1 y la de `_remove_empty` de P2-3.
- **Detección de unidad no montada**:
  - Falsos negativos: P1-1, y el primer uso con un punto de montaje vacío, que es inherente.
  - Falsos positivos: P2-7. En Windows, una letra de unidad inexistente o un recurso compartido inaccesible se detectan bien porque falla `root.parent.is_dir()`.
- **Windows**: correcto en lo esencial (ver "Qué cumple"). `_write_json` y `os.replace` pueden fallar con el fichero abierto por otro proceso; se registra y no se propaga, pero contribuye a P1-1.
- **Tope y cola**: no hay inanición. Con el disco lleno cada ejecución relee el primer fichero (P2-5).
- **Fichero de gracia de restaurados**: si está corrupto se trata como vacío y los restaurados vuelven al archivo como `duplicate` en la siguiente descarga. No se pierden datos.
- **¿JSON de estado atómico?** Sí (tmp + `os.replace`), pero sin fsync (P1-1 d).
- **Rendimiento con manifests enormes**: el camino normal de la retención no carga el manifest. La copia de seguridad diaria y el primer `duplicate` sí lo cargan (P2-5).

## Veredicto

**APPROVE WITH REMARKS.** Cumple los requisitos de seguridad de datos del PO: no hay ningún camino de pérdida de ficheros raw ni de filas sin una copia verificada, y los tests son sólidos (10 de 11 mutaciones detectadas). Antes de sacar el PR de borrador recomiendo corregir P1-1, que hace que la protección "destino no disponible" falle cerrada y sea persistente. También recomiendo P2-2 y P2-1, que son cambios pequeños, y añadir el test de P2-6. El resto de P2 puede ir en un seguimiento.
