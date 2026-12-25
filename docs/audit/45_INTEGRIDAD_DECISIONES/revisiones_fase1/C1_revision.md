# Revisión independiente — PR #155 (C1: sincronización fiable de listas)

- **SHA revisado:** `d17f86a42f0503559e5628438f203a00d2435f3e` (rama `claude/integrity-c1-list-sync`)
- **Base del diff:** `origin/claude/integrity-a2a-flip-resale` (`b00d517`); sólo el commit C1.
- **Referencia:** informe 45 §8, §11 C1, §15 (revisión 2.4) y §16 (prevalece; §16.3 C1, decisiones 1 y 14).
- **Veredicto: REQUEST CHANGES** (sin P0; dos P1 con arreglo pequeño, que contradicen el requisito del PO: «una exportación obsoleta nunca puede quedar como la última efectiva» y «recuperación»).

## Resumen

El diseño es bueno y en gran parte correcto: triggers SQLite en las seis tablas de listas (incluidas
`buy_exclusions` de B1 y el `armed_at` de A1, que es columna de `my_sell_queue` y por tanto está
cubierto), sello leído al principio de una única transacción de lectura, ficheros escritos aparte y
`commit_guard` con `BEGIN IMMEDIATE` sobre addon.db alrededor del `os.replace`, sello registrado en la
misma transacción. `LateWrites.pending()` = `unfinished_tasks`, `done(ok)`, orden preservado, `set_craft_buyers`
atómico, presupuesto en el envío manual, flush al salir. Las 8 xfail estrictas de C1 de E0 pasan a tests
normales sin cambiar su aserción (sólo la firma `market=` de A1).

Pero el sello tiene dos huecos: la parte *stats* no es monótona (reloj de pared) y la parte *settings*
de un exportador que «no conoce la suya» se declara la más nueva. El primero bloquea en silencio todo
envío de listas; el segundo permite que un proceso con ajustes viejos escriba el último Data.lua y la
ventana no lo detecta.

## P0

Ninguno. No he encontrado un camino por el que C1 haga publicar/comprar a un precio o cantidad
incorrectos por sí mismo (no toca precios ni Lua del addon).

## P1

### P1-1 — La parte «stats» del sello usa el reloj de pared: un ajuste del reloj hacia atrás bloquea todos los envíos, en silencio y en bucle
- `listsync.py:137-143` (`_stats_at` lee `meta.kpis_v2_computed_at`), `listsync.py:107-111` (`older_parts` exige `>=`),
  `statsjob.py:164` y `history.py:890` (`str(int(datetime.now().timestamp()))`).
- Si una ejecución publica con el reloj adelantado (T+1 h) y la siguiente ya con el reloj corregido (T),
  `stats_at` actual < `written_stats_at`. Desde ese momento **toda** exportación (ventana incluida) se
  rechaza con `StaleExport(["statistics"])`. En la ventana: `STALE` → `check()` (`listsync.py:388-391`)
  → `read_pending` ve `lists` pendiente → `request()` → exporta → `STALE`… cada `DELAY_SECONDS`, sin
  decir nada al usuario (la rama STALE es muda). El usuario ve «Saved; sending it…» y la lista nunca llega
  al addon hasta que el reloj supere la hora anterior. `flush()` (`listsync.py:432`) trata `STALE` como
  éxito: al salir tampoco avisa.
- **Reproducido** (script de prueba propio, no comiteado): `stats(T0+3600)`; envío; `stats(T0)`;
  `sh.queue_to_sell(2449, …)` → con el planificador inmediato del arnés la ventana entra en recursión
  infinita (`maximum recursion depth exceeded` repetido) y `itemID = 2449` nunca está en `sellQueue`;
  `list_sync` queda `lists_rev=1, written_lists_rev=0`.
- **Arreglo:** que la parte stats sea monótona: guardar `max(now, anterior+1)` en `kpis_v2_computed_at`
  (statsjob `finish` y `history.py:890`), o mejor un contador `stats_rev` en `list_sync` incrementado
  en `finish()`. Además: si `STALE` se repite con `read_pending` no vacío (p. ej. 3 veces), decirlo en la
  barra de estado y aplicar `RETRY_SECONDS` en vez de `DELAY_SECONDS`; en `flush`, tratar `STALE` con
  `read_pending` no vacío como problema. Test: reloj hacia atrás → la lista sigue llegando.

### P1-2 — `settings_rev=None` = «la más nueva registrada»: un proceso con ajustes viejos escribe con el sello más nuevo y la ventana no lo corrige
- `listsync.py:152` (`read_stamp`: `None` → `values["settings_rev"]`), `statsjob.py:76-79` (lo lee al
  **empezar la ejecución**, no al leer `cfg`), `app.py:100` (modo consola: `statsjob.run(..., cfg, ...)`
  sin `settings_rev`, con el `cfg` cargado **una vez al arrancar el proceso**).
- Escenario de «dos procesos» (no hay bloqueo de instancia única): consola en marcha desde ayer con
  `flip_auto_buy_list` ON; en la ventana se apaga la lista automática (rev R registrada y escrita). La
  siguiente ejecución de la consola lee `settings_rev = R`, aplica su `cfg` viejo (ON) y escribe Data.lua
  con sello `(L, R, S_nuevo)`: pasa el guard (R ≥ R). Después `read_pending` de la ventana compara R con R
  y stats iguales → **nada pendiente**: el Data.lua con la lista automática encendida (decisión 2 del PO)
  queda como el último efectivo hasta el siguiente cambio en la ventana.
- **Reproducido** (script propio): con `settings_rev` registrado 2000, `export_after_download(...,
  settings_rev=None)` escribe y devuelve `stamp.settings == 2000`.
- Mismo defecto, menor: una segunda copia de la ventana toma `max(settings_rev, written_settings_rev)` en
  `gui/core.py:102`, leído **después** de cargar su `config.json`; un cambio de otra copia entre ambos
  momentos queda «adoptado» con ajustes viejos (ventana de segundos).
- **Arreglo:** el proceso que carga ajustes lee la revisión **antes** de leerlos y la conserva: en
  `app.py` (consola) leer `listsync.read_state(db).get("settings_rev")` antes de `load_valid_config` y
  pasarlo a cada `statsjob.run`; en `run_gui`, leerlo antes de cargar `cfg`. `None` en `read_stamp`
  debería significar «desconocida» → 0 (la más vieja), nunca la más nueva. Test: proceso con cfg viejo y
  revisión registrada más nueva → `StaleExport(settings)`.

## P2

1. **El guard compara sólo con lo escrito, no con los ajustes registrados** (`listsync.py:200-205`).
   Una ejecución de estadísticas con ajustes anteriores a un cambio pasa el guard si el export de la
   ventana con los ajustes nuevos aún no se escribió (debounce de 2 s, fallo por bloqueo del fichero con
   reintento a 30 s). Es transitorio (la ventana reescribe después, y el «sent» sólo se dice tras su
   export), pero en ese intervalo un `/reload` carga ajustes viejos y el escenario manual 3 del cuerpo del
   PR («the run's export is refused») no siempre se cumple. **Arreglo:** dentro del `BEGIN IMMEDIATE`,
   rechazar también si `stamp.settings < values["settings_rev"]` (la ventana nunca tiene una revisión
   menor que la registrada, así que sólo afecta a exportadores con ajustes viejos).
2. **Ventana de caída entre `os.replace` y `COMMIT`** (`broker_export.py:691-693`, `listsync.py:206-214`).
   Si el proceso muere (kill, corte) tras sustituir Data.lua y antes del COMMIT, la BD conserva el sello
   anterior y un exportador más viejo que espera el lock puede sustituir el fichero más nuevo (se
   corrige en el siguiente arranque de la ventana vía `check()`). El PR sólo documenta el fallo del
   COMMIT. **Arreglo:** bajo el lock, leer también la línea `exportRev` del Data.lua actual y comparar con
   `max(BD, fichero)`.
3. **`late_done` puede dejar `dirty` sin temporizador** (`listsync.py:293-302`, `325`): si `_fire` salió
   porque había escrituras diferidas y luego `read_pending` falla (`sqlite3.Error`, 5 s de timeout), sólo
   se registra en el log y no se vuelve a programar nada. **Arreglo:** en `late_done`, `if self.dirty:
   self.request()` además de `check()`.
4. **`STALE` sin pendientes no confirma nada al usuario** (`listsync.py:388-391`): si el fichero más nuevo
   (p. ej. de la ejecución de estadísticas) ya contiene el cambio, el usuario se queda con «Saved;
   sending…» sin el «Your lists are sent… /reload». **Arreglo:** si `check()` no encuentra pendientes tras
   un STALE, decir «Your lists are sent (Data.lua written at HH:MM:SS)» con `written_at`.
5. **Fallos definitivos sólo en la barra de estado** (`listsync.py:293-300`): §8.4 pide estado «Failed»
   visible en la lista, no sólo un mensaje efímero. Aceptable para C1 si se anota explícitamente como
   pendiente de PR D (el PR no lo dice).
6. **Quit bloquea el hilo de la ventana** hasta `QUIT_WAIT_SECONDS` + `connect_ro(timeout=30)` +
   `GUARD_SECONDS` (30) (`page_settings.py:593-602`, `listsync.py:412-436`) sin indicación. Mostrar un
   «Sending your lists before quitting…» o bajar el timeout del guard en `export_now`.
7. **Plan de reversión incorrecto:** `DROP TRIGGER addon.list_rev_*` no existe en SQLite (no hay
   comodines); listar los 18 nombres `list_rev_<tabla>_<insert|update|delete>` y advertir que se borren
   **antes** que `list_sync` (si se borra la tabla primero, toda escritura de listas falla con «no such
   table: list_sync»).
8. Dependencias del contenido de Data.lua que no están en el sello (`my_posts`, `my_inventory`,
   `my_gold`, `recipe_known`, `tc_*`…): con `lists_rev` igual, una exportación con una instantánea más
   vieja de esos datos importados puede sustituir a otra. Bajo impacto (el addon cuenta lo publicado
   desde `added`), pero conviene documentarlo como límite del sello.

## Comprobaciones pedidas

- **Comparación de sellos:** lists por triggers (sólido: misma transacción, mismo fichero que las listas;
  `INSERT OR REPLACE` dispara el INSERT; `INSERT OR IGNORE` sin efecto no cuenta, correcto). Settings
  basada en tiempo pero monótona (`max(prev+1, now_ms)` y `MAX(value, ?)`): correcta dentro de una copia;
  ver P1-2. Stats por hora de publicación: no monótona → P1-1.
- **Orden fichero vs sello:** check → replace (.toc y luego Data.lua) → registro → COMMIT, todo bajo
  `BEGIN IMMEDIATE`: correcto frente a otros procesos vivos; hueco sólo ante caída (P2-2). Un `os.replace`
  fallido hace ROLLBACK y borra temporales (testeado).
- **Interbloqueos:** el guard abre su propia conexión; `export()` confirma su transacción de lectura antes
  del guard. Lo comprobé instrumentando `commit_guard` en 150 tests (statsjob, background, list_sync,
  integrity, synchealth): 50 entradas al guard, **0** con la conexión del exportador en transacción
  (una transacción abierta con `isolation_level="IMMEDIATE"` habría bloqueado addon.db 30 s). Contención
  real sólo con importaciones largas: falla tras 30 s y se reintenta con mensaje honesto.
- **Triggers en todas las tablas:** `my_sell_queue`, `my_shopping`, `buy_exclusions` (B1), `craft_queue`,
  `craft_buyers`, `tc_plan`; testeados por tabla y evento. Las mutaciones de la ventana pasan todas por
  `WatchlistStore._list_write` (las escrituras directas de `crafting.set_queue/set_buyers` y
  `sellqueue.update` no tienen llamadas desde la GUI).
- **Migración 34:** aditiva e idempotente (`INSERT OR IGNORE`, `CREATE TRIGGER IF NOT EXISTS`, salta tablas
  en otro fichero), numerada tras A0=33; `ensure_schema` en cada arranque no toma el lock de escritura si
  nada falta. Test de migración presente.
- **Compatibilidad:** `exportRev` es una clave opcional; addon intacto (704 OK). App antigua sobre BD
  migrada: los triggers sólo actualizan `list_sync`, inocuo.
- **UI en inglés, metodología actualizada** (§48 + test). Ajustes nuevos en Settings → Background work.

## Resultados de tests (worktree propio en el SHA revisado)

- App: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` → **1535 passed** (0 xfailed), 141 s. Coincide con el PR.
- Addon: `python -m unittest discover -s addon/tests` → **704 OK (expected failures=5)**. Coincide.
- `ruff check auction_forever tests run.py` → limpio. `mypy` → sin errores (58 ficheros).
- Pruebas propias de reproducción (fuera del repo): P1-1 reproducido (bucle STALE, lista nunca enviada);
  P1-2 reproducido (`settings_rev=None` adopta la revisión más nueva y escribe).
