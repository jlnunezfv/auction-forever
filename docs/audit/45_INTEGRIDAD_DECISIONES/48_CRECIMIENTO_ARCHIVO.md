# 48 — Crecimiento del archivo de descargas en bruto y pantalla «Archive»

**Para:** Product Owner (PO) · **Fecha:** 20-12-2026 · **Tipo:** nota de diseño (sin cambios de código, sin commits)
**Base:** rama `claude/archive-instead-of-prune` (`/home/user/wt/prune`: `archive.py`, `storage.py`, `downloader.py`, `config.py`), `main` (`/home/user/auction-forever`, docs/audit), notas de proyecto de sesiones anteriores.
**No se ha leído ningún dato real del usuario.** Todas las cifras salen del código, de los informes de auditoría ya escritos y de una medida **sintética** (sección 1.3). Las líneas de `archive.py` son aproximadas: el fichero se estaba editando mientras se escribía esta nota; por eso se citan también los nombres de función.

> Nota de idioma: esta nota va en español a petición del PO. Los textos de interfaz del boceto (sección 4) están en inglés, como exige la regla del proyecto para la UI.

---

## 0. Resumen en 6 líneas

1. Regla práctica: **cada casa de subastas descargada cada hora añade ≈ 1 GB al mes, ≈ 10 GB al año** (banda 6–16 GB/año) al archivo.
2. Con «Download only my house» y solo Horda (caso actual: solo hay datos de la casa 114) → **≈ 10,5 GB/año**. Horda + Alianza → **≈ 25 GB/año**. Las 5 casas de Horda → **≈ 55 GB/año**. Toda la región EU → **≈ 175 GB/año**.
3. El archivo **no comprime más**: copia byte a byte los `.json.gz` (ya en gzip) y comprueba su sha256. El manifiesto añade ≈ 0,7 KB por fichero (×2 con su copia `.bak`): < 0,2 % del total.
4. Recomendación: **carpeta de archivo en otro disco si la previsión supera 20 GB/año** (más de 2 casas) o si la carpeta de datos está en una carpeta sincronizada (OneDrive); y nunca con menos de 2 años de crecimiento libres.
5. Pantalla «Archive» propuesta (sección 4): tamaño, ficheros, antigüedad, mercados, espacio libre, crecimiento de los últimos 7 días, última verificación, última ejecución y pendientes/errores. Requiere 3 funciones nuevas y una caché incremental del manifiesto.
6. **No se propone ninguna política de borrado definitivo automático.** El histórico se conserva para backtesting (sección 5).

---

## 1. Hechos comprobados y supuestos

### 1.1 Qué se guarda y cuándo (comprobado en código)

| Hecho | Evidencia |
|---|---|
| Un fichero por casa y por descarga con datos nuevos: `snapshots/<region>/<YYYY-MM-DD>/<HHMM>_house_<id>.json.gz` | `storage.py:33-35` (`save_snapshot`) |
| Contenido: `downloaded_at`, `region`, `house` (id, nombre, facción, rulesets), lista completa `auctions` y `commodities`, JSON compacto en gzip | `storage.py:36-49` |
| Intervalo de descarga por defecto: **15 min** (96 intentos/día) | `config.py:57`; texto de ayuda: «Blizzard publishes new data about once an hour» (`config.py:186`) |
| Datos sin cambios **no se guardan**: 304 Not Modified (cabecera Last-Modified recordada por casa) | `downloader.py:169`, `downloader.py:588-590` |
| Mismo conjunto de subastas que la descarga anterior (huella id+cantidad) → no se guarda el fichero | `history.py:177-188` (`fingerprint`), `downloader.py:616-621`, `downloader.py:456` («unchanged data: not kept») |
| Casa sin subastas: no se guarda nada | `downloader.py:603` |
| Frecuencia real observada para la casa 114: **308 descargas en 309,9 h, mediana 60,6 min** (99,1 % de cobertura horaria) | `docs/audit/02_DATA_QUALITY_REPORT.md:23-24` |
| Cada ruleset lista las mismas casas; se deduplican por id (no se multiplica por ruleset) | `downloader.py:212-229` (`houses` por id); nota de proyecto *home-house* |
| «Download only my house» (`only_my_house`, por defecto **activado**) solo omite las otras casas **de una facción cuya casa propia se conoce** | `config.py:83`, `homehouse.py:189-194` (`is_skipped`), `downloader.py:231-236` |
| Facciones descargadas por defecto: Alianza, Horda y Neutral | `config.py:70-72` |
| Tras cada descarga, los ficheros más antiguos que `keep_snapshots_days` (**3** días) se mueven al archivo, como mucho 500 ficheros o 60 s por ejecución | `config.py:96`, `archive.py` `RETENTION_MAX_FILES` (≈ l. 1337), `archive_old_downloads` |
| El archivo copia el fichero tal cual, relee la copia y compara sha256; **no recomprime** | `archive.py` docstring pasos 1-8 (l. 43-57), `_copy_verified` (≈ l. 664) |
| Reserva mínima de espacio libre que el archivo deja en el disco destino: **64 MB** | `archive.py:98` (`RESERVE_BYTES`) |

**Consecuencia:** el número de ficheros efectivos por casa y día lo marca Blizzard (≈ 24/día, una publicación por hora), no el intervalo de 15 min.

### 1.2 Tamaño de mercado (evidencia en docs y notas)

| Dato | Valor | Fuente |
|---|---|---|
| Subastas por descarga en la casa del usuario (114, Horda PvE EU) | **≈ 60.000** | `docs/audit/21_PR10B_REAPPEARANCE.md:113` |
| Casa grande | hasta **≈ 300.000** subastas | comentario en `storage.py:45-47` |
| Toda la región (12 casas con datos, 29-11-2026) | ≈ 945.000 «vendidas» en 4,6 h, «aprox. una quinta parte de los listados por hora» → **≈ 1,0 M listados** a la vez | `docs/price-analysis.md:126-128` |
| Subastas nuevas al día (región) | **≈ 3 M** | `schema.py:67`; nota de proyecto *db-redesign* |
| Casas por facción en EU | **5** (Horda 113, 114, 115, 120, 124; la 115 vacía) | nota de proyecto *home-house* (hipótesis de una sesión anterior, coherente con `homehouse.py`) |
| Casas en EU | **15** (ids 110-125), ≈ 12 con datos | nota *db-redesign*; nota *price-analysis* («12 EU houses») |
| Casa real del usuario | **Horda 114** (EU, Forever); en los informes solo la 114 tiene datos | `docs/audit/02_DATA_QUALITY_REPORT.md:12`, `16_PR7_POINT_IN_TIME_BACKTEST.md:256`, `21_PR10B_REAPPEARANCE.md:146` |
| history.db antes del rediseño | 13,6 GB (≈ 3,5 GB previstos con 30 días) | `compact.py:7`; nota *db-redesign* (esta cifra es de la **base de datos**, no de los `.json.gz`; no sirve para medir el archivo) |

**No hay ninguna medida real del tamaño de un `.json.gz` en el repositorio ni en los informes.** La app sí puede mostrarlo: `history.list_downloads` calcula `size_raw` por descarga (`history.py:1310-1342`, columna en Maintenance > Database management). Es la primera comprobación que recomiendo (sección 3.3).

### 1.3 Supuesto de tamaño comprimido (hipótesis explícita)

Medida sintética (no son datos reales): 60.000 subastas con la forma de la API (`id`, `item{id, bonus_lists, modifiers}`, `bid`, `buyout`, `quantity`, `time_left`), escritas como `save_snapshot` (JSON compacto, gzip nivel 9): **93–129 B por subasta sin comprimir, 13–15 B comprimidos** (0,80–0,91 MB por fichero). Los datos reales tienen más entropía en precios e ids, así que se usa una banda más ancha:

| Banda | Bytes comprimidos por subasta | Fichero de la casa 114 (60 k) | Casa media (85 k) | Región entera (≈ 1 M) por hora |
|---|---:|---:|---:|---:|
| Baja | 12 B | 0,7 MB | 1,0 MB | 11,9 MB |
| **Central** | **20 B** | **1,2 MB** | **1,7 MB** | **19,9 MB** |
| Alta | 30 B | 1,8 MB | 2,6 MB | 29,9 MB |

Supuestos de escenario (subastas por ciclo horario):

| Escenario | Casas | Subastas por ciclo | Ficheros/día (24) |
|---|---:|---:|---:|
| A1 · Solo mi casa, Horda | 1 (114) | 60 k | 24 |
| A2 · Solo mi casa, Horda + Alianza | 2 | 60 k + 85 k = 145 k (Alianza supuesta de tamaño medio) | 48 |
| B · Todas las casas de la facción (Horda) | 4 con datos de 5 | 60 k + 3 × 85 k = 315 k | 96 |
| C · Toda la región EU | ≈ 12 con datos de 15 | ≈ 1,0 M (995 k) | 288 |

**Aviso de configuración (comprobado en código):** con `only_my_house` activado pero solo la casa de Horda conocida, las facciones Alianza y Neutral siguen activas por defecto y **se descargan sus 5 casas cada una** (`is_skipped` solo filtra una facción con casa conocida). Una instalación con valores por defecto puede estar, sin saberlo, cerca del escenario C menos 3 casas de Horda (≈ 145 GB/año). La pantalla de la sección 4 lo hace visible («Markets stored»).

---

## 2. Previsión de crecimiento

### 2.1 Estimación central, 24 descargas efectivas/día (publicación horaria, solo datos nuevos)

| Periodo | A1 Solo mi casa (Horda) | A2 Solo mi casa (Horda + Alianza) | B Facción completa (Horda) | C Región EU |
|---|---:|---:|---:|---:|
| 1 día | 29 MB | 70 MB | 151 MB | 478 MB |
| 1 semana | 202 MB | 487 MB | 1,1 GB | 3,3 GB |
| 1 mes (30 d) | 864 MB | 2,1 GB | 4,5 GB | 14,3 GB |
| 6 meses | 5,3 GB | 12,7 GB | 27,6 GB | 87,2 GB |
| **1 año** | **10,5 GB** | **25,4 GB** | **55,2 GB** | **174,3 GB** |
| Ficheros/año | 8.760 | 17.520 | 35.040 | 105.120 |
| Manifiesto + .bak/año (≈ 1,4 KB/fichero) | 12 MB | 25 MB | 49 MB | 147 MB |

Cálculo: subastas por ciclo × 20 B × 24 ciclos × días. Ejemplo A1: 60.000 × 20 B = 1,2 MB; × 24 = 28,8 MB/día; × 365 = 10,5 GB.

### 2.2 Banda (baja / central / alta) por año y según descargas efectivas

| Descargas efectivas/día | Cuándo ocurre | A1 | A2 | B | C |
|---|---|---:|---:|---:|---:|
| **24** | Normal: Blizzard publica cada hora; 304 y huella descartan el resto | 6,3 / **10,5** / 15,8 GB | 15,2 / **25,4** / 38,1 GB | 33 / **55** / 83 GB | 105 / **174** / 262 GB |
| 48 | Hipótesis: Blizzard publicase cada 30 min (no observado) | 12,6 / **21** / 31,5 GB | 30 / **51** / 76 GB | 66 / **110** / 166 GB | 209 / **349** / 523 GB |
| 96 | Peor caso: cada descarga de 15 min guardada (API sin Last-Modified/304 **y** history.db desactivada, sin huella) | 25 / **42** / 63 GB | 61 / **102** / 152 GB | 133 / **221** / 331 GB | 418 / **697** / 1.046 GB |

Lo observado (02_DATA_QUALITY_REPORT:23-24) corresponde a la fila de 24. Las filas 48 y 96 son cotas, no previsiones.

### 2.3 Lo que no cambia el total

* **Sin compresión adicional:** los ficheros ya son gzip y el archivo los copia byte a byte (comprobación sha256). Recomprimir (xz/zstd) podría ahorrar quizá un 20-40 %, pero rompería la igualdad de sha256 con el original y complicaría Restore; **no se propone**.
* **Manifiesto:** un registro JSON por fichero (`_record`: `v, file, sha256, bytes, region, market, natural_market, faction, house_id, date, time, source, restore_to, archived_at, archive_root, reason[, note]`). Con rutas de Windows ocupa ≈ 0,6–0,75 KB; el `.bak` diario (`_backup_due`, `backup_manifest`) lo duplica → ≈ 1,4 KB por fichero, **< 0,2 %** del archivo.
* **Carpeta de datos:** conserva además los últimos `keep_snapshots_days` (3) días + hoy: A1 ≈ 115 MB, C ≈ 1,9 GB, constante (no crece).
* **history.db** es otro presupuesto (≈ 3,5 GB con 30 días según la nota *db-redesign*); el archivo no lo toca.

---

## 3. Recomendaciones

### 3.1 Regla práctica para el PO

> **≈ 1 GB al mes por casa descargada (≈ 10 GB al año).** Multiplique por el número de casas con datos que descarga. Deje libre en el disco del archivo al menos **2 años** de ese crecimiento.

### 3.2 Dónde poner el archivo

| Previsión anual | Recomendación |
|---|---|
| ≤ 20 GB/año (1-2 casas: A1, A2) | Puede quedarse en la carpeta por defecto `<data>/archive/market-data` si el disco tiene ≥ 50 GB libres |
| **> 20 GB/año** (B, C, o facciones por defecto sin casa conocida) | **Archivo en otro disco** (Settings > Archive folder, `archive_dir`); disco externo o secundario de ≥ 500 GB para C |
| Carpeta de datos dentro de OneDrive u otra carpeta sincronizada | Archivo **fuera** de la carpeta sincronizada en cualquier caso (cada fichero se subiría a la nube). Las notas de proyecto citan dos ubicaciones de datos del usuario, una dentro de OneDrive; no se ha comprobado cuál es la actual |

El aviso de espacio del código solo protege 64 MB (`RESERVE_BYTES`): cuando el disco se llena, el archivo se para y los ficheros se quedan en la carpeta de datos (no se pierde nada, pero crece la carpeta de datos). La pantalla de la sección 4 debe avisar mucho antes (ámbar < 6 meses de crecimiento libre, rojo < 1 mes).

### 3.3 Antes de fijar cifras definitivas

1. Leer en Maintenance > Database management la columna **Raw size** (`size_raw`) de las descargas de los últimos 3 días y sustituir el «20 B por subasta» por la media real (tamaño / `auctions`).
2. Comprobar en Settings qué facciones están activas y si hay casa propia para cada una (aviso de la sección 1.3).

---

## 4. Pantalla «Archive» (Maintenance) — diseño

### 4.1 Boceto

Cifras ilustrativas del escenario A1 (19 días de la casa 114 + 80 ficheros antiguos de otras casas de Horda), no datos reales.

```
Maintenance > Archive                                                    [Refresh]
┌──────────────────────────────────────────────────────────────────────────────────┐
│ Archive folder  D:\AF-archive\market-data          drive D: (not the data drive) │
│ Status          ● OK — last check 12-12-2026 (8 days ago), 536 files, all OK     │
├───────────────────────────────┬──────────────────────────────────────────────────┤
│ Size            0.6 GB        │ Free space        412 GB  (≈ 39 years at the     │
│ Files           536           │                   current growth)                │
│ Oldest          29-11-2026    │ Growth (last 7 d) 29 MB/day · 0.9 GB/month ·     │
│ Newest          17-12-2026    │                   10.6 GB/year                   │
│ Manifest        0.4 MB (+ .bak 0.4 MB)                                           │
├───────────────────────────────┴──────────────────────────────────────────────────┤
│ Markets stored                                                                    │
│  Market           Houses   Files    Size     From         To                      │
│  PvE Horde        114      456      0.5 GB   29-11-2026   17-12-2026              │
│  Other Horde      113,120  80       0.1 GB   29-11-2026   30-11-2026              │
│  unknown          —        0        —                                             │
├──────────────────────────────────────────────────────────────────────────────────┤
│ Last archiving                                                                    │
│  Automatic (after 3 days)  20-12-2026 10:04 UTC  24 moved (29 MB), 0 left         │
│  Archive historical data   —                                                     │
│  Delete selected...        14-12-2026 18:30 UTC  12 moved                         │
│ Waiting / problems                                                                │
│  In data folder, due:      0 files     Not yet due (last 3 days): 96 files, 115 MB│
│  Left in data folder:      0           Last check problems: none                  │
├──────────────────────────────────────────────────────────────────────────────────┤
│ [Verify archive]  [Restore from archive...]  [Open folder]  [Change folder...]    │
│ Nothing in the archive is ever deleted by the app.                                │
└──────────────────────────────────────────────────────────────────────────────────┘
```

Estados de la línea «Status»: verde (última verificación limpia hace ≤ 31 días y sin ficheros dejados en la carpeta de datos), ámbar (nunca verificado, verificación > 31 días, ficheros pendientes por el tope de 500, espacio libre < 6 meses de crecimiento), rojo (verificación con `missing`/`mismatched`/`invalid`, problema de carpeta, archivo parado por falta de espacio, espacio < 1 mes).

### 4.2 Campos, fuente y coste

| Campo | Fuente hoy | Qué falta | Coste de lectura |
|---|---|---|---|
| Carpeta del archivo | `archive.archive_folder(data_dir, cfg.archive_dir)` | — | despreciable |
| ¿Mismo disco que los datos? | `archive._device` (privada) | exponerla o `same_drive(data_dir, root)` | 2 `stat` |
| Problema de carpeta | `archive.archive_root_problem(data_dir, root)` | — | pocos `stat` |
| Tamaño, nº de ficheros, más antiguo / más reciente, tamaño del manifiesto | manifiesto (`read_manifest`: campos `bytes`, `date`, `time`) | **`archive_summary(root)`** con caché incremental (4.3) | incremental: solo líneas nuevas (ms); completo: ver 4.3 |
| Mercados guardados (mercado, casas, ficheros, tamaño, desde/hasta) | campos `market`, `natural_market`, `region`, `house_id`, `bytes`, `date` del manifiesto | agregación en `archive_summary` | incluido en lo anterior |
| Espacio libre | `archive.free_bytes(root)` | — | 1 llamada al sistema |
| Crecimiento estimado | manifiesto: `bytes` sumados por `date` de los **7 días de descarga completos más recientes** del archivo | en `archive_summary`: `growth_bytes_per_day` | incluido |
| Años de espacio libre | espacio libre / crecimiento anual | cálculo en la UI | — |
| Última verificación | **no se guarda**: `verify()` devuelve `VerifyResult` y solo se muestra en un diálogo (`gui/app.py` `verify_archive`) | **`write_verify_status(data_dir, result, seconds)`**: clave `verify` en `archive-status.json` (fecha, registros, ok, recuentos de missing/mismatched/invalid/unrecorded/leftovers, damaged_lines, from_backup, clean, duración, hasta 20 nombres) | lectura de un JSON < 10 KB |
| Última ejecución automática | `archive-status.json` clave `retention` (`MoveResult.to_dict`: at, keep_days, eligible, archived, duplicates, bytes, kept, kept_files, remaining, removed_dirs, stopped, problem, text); `status_text` | — | < 10 KB |
| Última «Delete selected...» | `archive-status.json` clave `delete_downloads` (`history.delete_raw_files`) | — | < 10 KB |
| Última «Archive historical market data» (manual) | **no se guarda**: `archive_market_data` devuelve `ArchiveResult` y no llama a `write_status` | guardar clave `market_data` (mismo formato) | < 10 KB |
| Pendientes en la carpeta de datos (ya vencidos) | `archive.retention_candidates(data_dir, keep_days, now)` → ficheros y bytes; `retention.remaining` | — | lista solo los días anteriores al corte (pocas carpetas) |
| Aún no vencidos (últimos N días) | recorrido de `snapshots/<region>/<día>` recientes | **`pending_in_data(data_dir, keep_days, now)`** (ficheros/bytes no vencidos) | 4 carpetas × ≤ 300 ficheros: ms |
| Ficheros dejados con error | `retention.kept_files` / `delete_downloads.kept_files` (hasta 20, con mensaje) | — | incluido en el JSON |
| Problemas de la última verificación | clave `verify` nueva | (ver arriba) | incluido |

### 4.3 Coste del manifiesto y caché

Tamaño del manifiesto (≈ 0,7 KB por registro, más el `.bak`):

| Escenario | Registros tras 1 año | manifest.jsonl | `read_manifest` completo (estimado) |
|---|---:|---:|---|
| A1 | 8.760 | ≈ 6 MB | < 0,2 s, ≈ 15 MB de RAM |
| C | 105.120 | ≈ 74 MB | ≈ 1–3 s, ≈ 150–250 MB de RAM (lee también el `.bak`) |
| C, 5 años | ≈ 525.000 | ≈ 370 MB | decenas de segundos, > 1 GB de RAM: **inaceptable en una pantalla** |

Propuesta: **`archive_summary(root, data_dir)`** que nunca llama a `read_manifest` desde la UI:

* Guarda en `<data>/archive-summary.json` los agregados (totales, por mercado/casa, bytes por `date`, más antiguo/más reciente) y el **desplazamiento en bytes** hasta el que leyó `manifest.jsonl`, con su tamaño y fecha de modificación.
* El manifiesto solo crece por el final (`_append_manifest`), así que al refrescar se hace `seek` al desplazamiento y se leen solo las líneas nuevas (decenas al día).
* Recalcula todo si el fichero es más corto que el desplazamiento, si cambió la ruta del archivo o el `.bak` tiene registros que el manifiesto no tiene; ese recálculo completo se hace en segundo plano (`shared.run_task`), en streaming línea a línea (memoria constante), nunca en el hilo de la UI.
* Lo escribe la UI, en la carpeta de datos (no necesita el candado del archivo).

### 4.4 Reglas de refresco

| Qué | Cuándo |
|---|---|
| `archive-status.json`, espacio libre, problema de carpeta | Al abrir la pantalla, con [Refresh] y al terminar cada descarga (la señal `data_changed` que ya refresca Maintenance, `page_tools.refresh`) |
| Resumen del manifiesto (incremental) | Igual que lo anterior; en segundo plano si hay > 10.000 líneas nuevas |
| Pendientes en la carpeta de datos | Igual que lo anterior (barato) |
| Recuento físico de ficheros del archivo y comprobación sha256 | **Solo** con [Verify archive] (lee todos los bytes: A1 1 año ≈ 10 GB ≈ 1–2 min; C 1 año ≈ 175 GB ≈ 20–40 min en disco externo). Recordatorio ámbar a los 31 días, nunca automático |
| Crecimiento | Se recalcula con el resumen; si hay menos de 7 días completos archivados se muestra «not enough history yet (N days)» |

Detalle a corregir al implementar: `verify_archive` hoy corre dentro de `scheduler.locked` (`gui/app.py`, ≈ l. 355), que **detiene las descargas** mientras dura. Con un archivo grande (escenario C) serían 20–40 min sin descargas. Propuesta: verificar bajo `archive_lock` en lugar del bloqueo exclusivo del planificador; las descargas siguen y su archivado automático encuentra el archivo ocupado, no mueve nada y lo intenta en la siguiente descarga (comportamiento ya previsto en `archive_old_downloads`, `wait=0`).

### 4.5 Funciones a añadir (resumen)

1. `archive_summary(root, data_dir) -> ArchiveSummary` con caché incremental (4.3).
2. `write_verify_status(data_dir, result, seconds)` y llamarla desde `verify_archive`; ampliar `status_text` con la última verificación.
3. `write_status` también para `archive_market_data` (clave `market_data`).
4. `pending_in_data(data_dir, keep_days, now)` (ficheros aún no vencidos) y exponer `same_drive(data_dir, root)`.

---

## 5. Política de borrado

**No se propone ninguna política de borrado definitivo automático**, ni por edad, ni por tamaño, ni por espacio libre. Es coherente con la decisión del PO del 20-12-2026 («Archivar en vez de borrar», acción D «Permanently deleting archived files: not offered», docstring de `archive.py` l. 13-26): el histórico en bruto se conserva para backtesting, análisis de mercado, reconstrucción de decisiones y auditorías. Cuando el disco se llena, la app **para de archivar y avisa**; la respuesta prevista es cambiar la carpeta del archivo a un disco mayor (o mover la carpeta a mano y apuntar `archive_dir` a ella), no borrar.

---

## 6. Hipótesis y fuentes

| Hipótesis | Valor usado | Fuente | Cómo confirmarla |
|---|---|---|---|
| Descargas efectivas por casa y día | 24 | `02_DATA_QUALITY_REPORT.md:23-24`; `downloader.py:588-590, 616-621`; `config.py:57, 186` | Ficheros por día en `snapshots/eu/<día>` |
| Subastas por descarga, casa 114 | 60 k | `21_PR10B_REAPPEARANCE.md:113` | Columna Auctions en Database management |
| Subastas, casa media | 85 k | `price-analysis.md:126-128` (≈ 1 M en 12 casas) | Igual |
| Casa grande | 300 k | `storage.py:45-47` | Igual |
| Bytes comprimidos por subasta | 12 / **20** / 30 | medida sintética de esta nota (13-15 B) + margen | `size_raw` / `auctions` (`history.py:1310-1342`) |
| 5 casas por facción, mismas en cada ruleset; 15 en EU | — | notas de proyecto *home-house*, *db-redesign*; deduplicación en `downloader.py:212-229` | «houses listed» en Download status |
| Casa del usuario | Horda 114 | `02_DATA_QUALITY_REPORT.md:12`; nota *home-house* | Settings > Your auction houses |
| Registro de manifiesto | ≈ 0,7 KB (+ `.bak`) | `archive.py` `_record`, `_append_manifest`, `_backup_due` | Tamaño de `manifest.jsonl` / nº de líneas |
| Sin recompresión | — | `archive.py` docstring y `_copy_verified` | — |

## Corrección con datos reales (20-12-2026, lectura solo de consulta)

La carpeta `snapshots` real contiene solo descargas de la casa 114 (Horda PvE), cada 30 min:
461 ficheros en 20 días, 1,4 GB, **~65 MB/día ≈ 2 GB/mes ≈ 24 GB/año**. La estimación anterior
para "solo tu casa" (≈ 10,5 GB/año) se quedaba corta en ~2,3×: cada descarga pesa ~2,7 MB, no
~1,2 MB. Además `keep_snapshots_days` está en 0 en la instalación real (nada se borraba ni se
archiva). Con 3 días, el primer archivado movería 372 ficheros / 1,12 GB (datos del 20-12).
