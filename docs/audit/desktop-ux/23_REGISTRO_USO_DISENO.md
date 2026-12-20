# 23. Registro local de uso (diseño; no implementar todavía)

**Fecha:** 20-12-2026. **Alcance:** solo diseño. **No se implementa** hasta nueva decisión del PO.
**Decisión que aplica:** UX-PO-07 (registro local y opcional para evaluar la usabilidad). Condiciones y finalidades del PO, citadas en §8.
**Contexto de código** (`origin/main` `e010d83`): la navegación pasa por un único punto, `MainWindow.go(key)` (`gui/main_window.py:433-463`), con identificadores estables de subpágina `"dest/sub"` (`SUBS`, `main_window.py:79-80`) y `"item"` para la ficha; los atajos se registran en `main_window.py:355-368`; las acciones globales pasan por `Shared.action(name)` (`gui/core.py:225`); las preferencias viven en `prefs.json` (`prefs.py`) junto a `config.json` en `config.app_dir()` (`config.py:17-26`).

---

## 1. Principios

1. **Desactivado por defecto.** Sin aviso insistente; una sola línea en Settings › Preferences › Privacy.
2. **Solo identificadores cerrados.** Cada valor registrado sale de una lista fija definida en el código (pantallas, acciones, tareas, errores). Nunca texto libre, nombres de ítems, personajes, reinos, cifras de oro ni rutas.
3. **Exclusivamente local.** El módulo no importa nada de red; un test lo comprueba (§9).
4. **Fácil de ver y de borrar**, con retención corta.
5. **Si una métrica no se puede medir de forma fiable, no se calcula** (abandono: §6.3).

---

## 2. Esquema de eventos

Un evento = una línea JSON. Campos **permitidos** (lista cerrada; cualquier otro campo se descarta al escribir):

| Campo | Tipo | Ejemplo | Notas |
|---|---|---|---|
| `v` | int | `1` | Versión del esquema |
| `t` | int | `1766236812345` | Marca de tiempo en ms, reloj local (UTC epoch). Sin zona horaria ni nombre de equipo |
| `s` | str | `"a1f3"` | Id de **sesión de la app** (aleatorio por arranque, 4 bytes hex). No identifica a la persona; solo agrupa eventos de un mismo arranque |
| `e` | enum | `"screen"` | Tipo de evento (tabla siguiente) |
| `screen` | enum | `"sell/queue"` | Id de pantalla de la lista cerrada `SCREEN_IDS` = claves de `SUBS` + `"item"` + ids de diálogo (`"dlg/preset"`, `"dlg/maintenance_preview"`, `"dlg/what_moved"`, …) |
| `from` | enum | `"today/today"` | Pantalla anterior (solo en `screen`) |
| `via` | enum | `"sidebar"` | Cómo se llegó: `sidebar`, `subnav`, `shortcut`, `back`, `forward`, `link`, `search`, `palette`, `startup`, `toast` |
| `action` | enum | `"queue_add"` | Id de acción de la lista cerrada `ACTION_IDS` (§2.2) |
| `task` | enum | `"T_SELL_INVENTORY"` | Id de tarea de la lista cerrada `TASK_IDS` (§6) |
| `ms` | int | `8421` | Duración en ms (en `screen_leave`, `task_end`) |
| `result` | enum | `"done"` | `done`, `cancelled`, `abandoned`, `error` |
| `err` | enum | `"nav_dead_end"` | Id de error de navegación de la lista cerrada `NAV_ERRORS` (§2.3) |
| `n` | int | `3` | Recuento pequeño **sin significado económico** (p. ej. filas seleccionadas en una acción masiva, redondeado a 1, 2–5, 6–20, >20 → 1/5/20/21). Opcional |
| `key` | enum | `"Ctrl+5"` | Solo en `e = "shortcut"`: secuencia de la lista cerrada de atajos registrados; `scheme` = `classic`/`new` |

### 2.1 Tipos de evento (`e`)

| `e` | Cuándo | Campos |
|---|---|---|
| `log_on` / `log_off` | Al activar / desactivar | `t` |
| `app_start` / `app_quit` | Arranque / salida normal | `t`, `s` |
| `screen` | `MainWindow.go` muestra otra pantalla, o se abre un diálogo de la lista | `screen`, `from`, `via` |
| `screen_leave` | Al salir de una pantalla | `screen`, `ms` (tiempo visible con la ventana activa) |
| `action` | Una acción de `ACTION_IDS` termina (no al pulsar: al completarse o cancelarse) | `action`, `screen`, `result`, `n?` |
| `shortcut` | Se usa un atajo registrado | `key`, `scheme` |
| `help` | Se abre la ayuda (F1, "?", tooltip "More ▸") | `screen` (la pantalla desde la que se pidió) |
| `task_start` / `task_end` | §6 | `task`, `ms`, `result` |
| `nav_error` | §2.3 | `err`, `screen` |
| `idle` / `focus` | Ventana inactiva > 2 min / vuelve | — (para descontar tiempos) |

### 2.2 `ACTION_IDS` (lista inicial; cada id se añade en el código, nunca se genera)

`search_open`, `search_pick`, `palette_pick`, `download_now`, `refresh`, `export_table`, `theme_toggle`, `queue_add`, `queue_add_bulk`, `queue_remove`, `queue_clear`, `queue_send`, `shopping_add`, `shopping_remove`, `flip_accept`, `flip_exclude`, `flip_reenable`, `use_my_price`, `add_anyway`, `preset_open`, `preset_apply`, `preset_cancel`, `maint_preview`, `maint_delete`, `maint_cancel`, `sync_retry`, `alert_create`, `item_open`, `detail_open`, `filter_change`, `column_change`, `shortcut_scheme_change`, `what_moved_close`, `quit_confirmed`, `quit_cancelled`.

Se registra el **id** de la acción, nunca sus argumentos: `queue_add` sí; qué ítem, a qué precio, cuántas unidades o en qué mercado, no.

### 2.3 Errores de navegación (`NAV_ERRORS`)

| `err` | Definición observable |
|---|---|
| `back_immediate` | Se vuelve con Atrás/Esc/sidebar a la pantalla anterior en < 3 s tras llegar (llegada equivocada) |
| `bounce` | A → B → A → B en < 20 s |
| `shortcut_moved` | Atajo cuyo destino cambió (doc 21) seguido en < 5 s de ir al destino antiguo |
| `dead_end` | Pantalla vacía o deshabilitada abierta y abandonada sin acción en < 5 s (lista de estados vacíos conocidos) |
| `search_no_pick` | Búsqueda abierta y cerrada sin elegir resultado |
| `help_after_fail` | Ayuda abierta en < 10 s tras un `nav_error` |

### 2.4 Lista de exclusión (deny-list) — nunca se registra

| Categoría | Ejemplos | Cómo se garantiza |
|---|---|---|
| Credenciales | Client ID/secret de Battle.net, tokens, claves de API | El módulo no lee `config.json`; los campos no están en el esquema |
| Nombres de personajes, cuentas, reinos, hermandades | `Charname-Realm`, carpeta `WTF\Account\<ACCOUNT>` | No están en el esquema; test de patrón sobre el fichero (§9) |
| Datos personales | Nombre del usuario de Windows, nombre del equipo, rutas (`C:\Users\…`), IP, zona horaria | Sin campos de ruta ni de sistema; `t` en epoch |
| Pulsaciones y texto escrito | Texto de la búsqueda, de un precio, de una nota, de un filtro; teclas que no sean atajos registrados | No se instala ningún `eventFilter` de teclado; solo se registra `key` de un `QShortcut` ya existente |
| Datos de operaciones | Ítems, cantidades, precios, oro, beneficios, mercados, casas de subastas, presupuestos, valores de ajustes | Solo ids de acción; `n` en cubos |
| Contenido de pantallas | Filas visibles, columnas mostradas, valores de tablas | No se lee ningún modelo de tabla |
| Datos del juego y del addon | SavedVariables, Data.lua, correo | El módulo no lee esos ficheros |
| Errores técnicos con mensaje | Tracebacks, mensajes de excepción (pueden llevar rutas o nombres) | Solo `err` de la lista cerrada; los errores técnicos siguen en el Log normal |
| Identificador persistente de persona o equipo | UUID de instalación | No existe; `s` cambia en cada arranque |

---

## 3. Almacenamiento

- **Formato:** JSON Lines, un fichero por día: `<app_dir>/usage/usage-YYYY-MM-DD.jsonl` (`app_dir` = carpeta de `config.json`, `config.py:17`). Legible con el Bloc de notas; borrar un día es borrar un fichero.
- **Por qué no SQLite:** el volumen es pequeño (estimado < 2.000 eventos/día, < 200 KB), las métricas se calculan leyendo los ficheros en memoria y la retención es borrar ficheros. Una base aparte añadiría migraciones y bloqueo sin beneficio. **No** se usa `history.db`: así el registro no entra en copias de seguridad, "Move data" ni exportaciones.
- **Escritura:** en memoria y volcado cada 30 s y al salir, con `append` y `flush`; un fallo de escritura desactiva el registro durante la sesión y lo dice en el Log ("Usage log could not be written; turned off for this session"). Nunca bloquea la interfaz.
- **Exclusiones:** la carpeta `usage/` queda fuera de `backup.py`, de "Export settings" y de "Move data" (se mueve sin copiarse en backups) — en la implementación se añade a las listas de exclusión de esos módulos.
- **Retención:** por defecto **14 días**; ajustable en Preferences: 7 / 14 / 30 / 60 días (máximo 60). Al arrancar y a medianoche se borran los ficheros más antiguos. Cambiar la retención a un valor menor borra al momento lo que sobra (con confirmación que dice cuántos días se borran).
- **Tamaño máximo:** 20 MB en total; si se supera, se borran los días más antiguos.

---

## 4. Activación y desactivación

Settings › Preferences › **Privacy** (nueva tarjeta):

```
Usage log (for testing the app's usability)          [ Off | On ]
Records only which screens and actions you use and how long tasks take, on this PC.
Never sent anywhere. No item names, prices, gold, characters, credentials or typed text.
Keep for: [14 days ▾]      [View usage log…]   [Delete usage log…]
```

- `prefs.json`: `"usage_log": false`, `"usage_log_days": 14`.
- On → escribe `log_on` y empieza. Off → escribe `log_off`, deja de escribir **y pregunta** "Delete the usage log too? [Keep] [Delete]".
- Indicador: mientras está activo, la barra de estado muestra un punto discreto "Usage log on" que abre la tarjeta. Así nunca queda activo sin saberlo.
- Atajo: ninguno (activar debe ser deliberado).
- Para las pruebas del PO (doc 24) basta encenderlo antes de la sesión y apagarlo después.

---

## 5. Visor y borrado

**View usage log…** abre un diálogo de solo lectura con dos pestañas:

1. **Summary** (§6, periodo seleccionable: Today / Last 7 days / All kept): pantallas más usadas, recorridos más frecuentes, cambios de pantalla por sesión, acciones frecuentes, tiempos por tarea (mediana y percentil 90), errores de navegación, tareas abandonadas cuando son fiables.
2. **Raw events**: tabla `Time · Event · Screen · Action · Task · Duration · Result`, filtrable por día. Botón `Open folder` (abre `usage/` en el Explorador) y `Export summary (CSV)` (solo el resumen agregado, a la carpeta que elija el usuario).

**Delete usage log…**: diálogo con nombre: "Delete 9 days of usage log (312 KB)? This cannot be undone." `[Cancel] [Delete usage log]`. Borra todos los ficheros de `usage/`. Opción secundaria "Delete today only".

---

## 6. Cómo se calcula cada métrica

| Finalidad (UX-PO-07) | Cálculo |
|---|---|
| Pantallas más utilizadas | Por `screen`: número de eventos `screen` y suma de `ms` de `screen_leave`, descontando `idle` |
| Recorridos | Secuencias de `screen` dentro de una sesión, cortadas por `idle` > 2 min o por `task_end`; se cuentan las n-gramas (2 y 3 pantallas) más frecuentes y el camino completo de cada tarea |
| Cambios de pantalla | Eventos `screen` por sesión y por tarea; proporción por `via` |
| Acciones frecuentes | Recuento de `action` con `result = done`, por `action` y por `screen` |
| Tiempo hasta completar una tarea | `task_end.t − task_start.t − tiempo en idle`, solo con `result = done` |
| Errores de navegación | Recuento de `nav_error` por `err` y por pantalla; por tarea si ocurre entre su inicio y fin |
| Abandono de tareas | Solo con las reglas de §6.3; si no se cumplen, la tarea queda `unknown` y **no** cuenta como abandono |

### 6.1 Tareas instrumentadas (`TASK_IDS`)

Cada tarea tiene un **inicio** y un **fin** observables en la propia app. Sin ellos no hay tarea.

| `task` | Inicio | Fin `done` | Fin `cancelled` (explícito) |
|---|---|---|---|
| `T_SELL_INVENTORY` | `screen` = `sell/bags` (Inventory) **o** botón "Review sell list…" de Today | `queue_send` con éxito | `Cancel` en el diálogo de revisión |
| `T_QUEUE_MANAGE` | `screen` = `sell/queue` con una acción de edición | `queue_send` con éxito | — |
| `T_BUY_FLIP` | `detail_open` en Buy › Flips | `flip_accept` o `shopping_add` y después envío a Data.lua con éxito | `Cancel` en el diálogo de aceptación |
| `T_REACT_WAIT` | `item_open` o `detail_open` sobre una fila WAIT | `alert_create`, `use_my_price` confirmado o salida a otra tarea tras abrir "Open position" | — |
| `T_PRESET` | `preset_open` | `preset_apply` | `preset_cancel` |
| `T_MAINT_DELETE` | `maint_preview` | `maint_delete` | `maint_cancel` |
| `T_SYNC_FIX` | clic en una señal de sincronización con error/pending | `sync_retry` con éxito o señal en verde | — |
| `T_SEARCH_ITEM` | `search_open` | `search_pick` → `item_open` | Esc en la búsqueda |
| `T_CHECK_RESULTS` | `screen` = `results/*` desde otra destinación | — (tarea de lectura: se mide solo tiempo en pantalla y cambios, nunca abandono) | — |

### 6.2 Inicio y fin, reglas generales
- Una tarea abierta se cierra si empieza **otra del mismo tipo** (la anterior queda `unknown`).
- Duración máxima: 15 min; más allá, `unknown`.
- Tiempo descontado: periodos `idle` y ventana sin foco (la persona está en el juego: el ciclo app ↔ juego es normal y no es lentitud).

### 6.3 Abandono: solo cuando es fiable
Una tarea se marca `abandoned` **solo** si se cumplen las tres condiciones:
1. Tiene inicio explícito (fila de la tabla anterior) y un fin `done` explícito definido.
2. Tras el inicio, la persona hizo al menos una acción propia de la tarea (p. ej. `queue_add` en `T_SELL_INVENTORY`).
3. Se sale de la app (`app_quit`) o pasan 10 min con la ventana activa en otra destinación **sin** completar, sin `idle` largo y sin haber cambiado al juego (sin pérdida de foco).

Si la ventana perdió el foco (posible paso por el juego), la tarea queda `unknown`, no `abandoned`. `T_CHECK_RESULTS` y `T_REACT_WAIT` nunca se marcan como abandonadas (leer sin actuar es un resultado válido).

---

## 7. Qué NO se registra (resumen para el PO)

- Ningún texto escrito, ninguna tecla salvo el nombre de un atajo registrado.
- Ningún ítem, cantidad, precio, oro, beneficio, mercado, casa de subastas, valor de ajuste ni resultado económico.
- Ningún personaje, cuenta, reino, ruta, nombre de equipo ni identificador persistente.
- Ninguna credencial; el módulo no lee `config.json`.
- Nada de SavedVariables, Data.lua, correo del juego ni datos de Blizzard.
- Ningún mensaje de error técnico (siguen en el Log normal, que es otra cosa).
- Nada se envía; nada se incluye en copias de seguridad ni exportaciones.

---

## 8. Revisión de privacidad frente a cada condición del PO

| Condición UX-PO-07 | Cómo se cumple | Verificación |
|---|---|---|
| Desactivado por defecto | `prefs.DEFAULTS["usage_log"] = False`; sin migración que lo active | Test 1 |
| Exclusivamente local | Ficheros en `<app_dir>/usage/` | Test 2 |
| Sin envío a servidores externos | El módulo no importa `urllib`, `requests`, `http`, `socket`, `ssl`, ni llama a `api.py`/`addon_install.py`; fuera de backups y exportaciones | Test 3 (análisis de imports) + Test 4 |
| Sin credenciales | Esquema cerrado; el módulo no lee `config.json` | Test 5 |
| Sin nombres de personajes | Esquema cerrado; ningún campo libre | Test 6 (patrones sobre un registro generado) |
| Sin datos personales | Sin rutas, usuario, equipo, IP, zona horaria ni id persistente | Test 6 |
| Sin capturar pulsaciones de texto | Sin `eventFilter` de teclado; solo `QShortcut.activated` | Test 7 |
| Sin registrar información innecesaria de las operaciones | Solo id de acción y resultado; `n` en cubos | Test 5 (lista de campos) |
| Activación y desactivación sencillas | Un interruptor en Preferences; indicador en la barra de estado | Prueba manual |
| Consultar y borrar el registro | `View usage log…`, `Delete usage log…`, `Open folder` | Test 8 |
| Retención limitada y configurable | 14 días por defecto; 7/14/30/60; tope 20 MB | Test 9 |
| Medir pantallas, recorridos, cambios, acciones, tiempos, errores de navegación, abandono fiable | §6 | Test 10 |

---

## 9. Pruebas (para cuando se implemente)

1. Instalación nueva y existente: el registro está desactivado y no se crea `usage/`.
2. Con el registro activo, todos los ficheros creados están bajo `<app_dir>/usage/`.
3. Análisis estático: `usagelog.py` no importa módulos de red ni de la app que hagan red.
4. `backup.py`, "Export settings" y "Move data" no incluyen `usage/`.
5. Cada línea escrita valida contra el esquema cerrado (campos permitidos y enums); un campo desconocido se descarta.
6. Con una base ficticia que contiene un personaje "Testchar-Realm", la ruta `C:\Users\Tester` y un secreto falso, tras recorrer todas las pantallas y acciones el registro no contiene ninguna de esas cadenas, ningún nombre de ítem de la base ni ningún número > 21 salvo `t`, `ms` y `v`.
7. Escribir en la búsqueda y en campos de precio no produce eventos salvo `search_open` / `search_pick`.
8. `Delete usage log…` deja la carpeta vacía; `Off` + `Delete` también.
9. Retención: ficheros con fecha de hace 15 días se borran con 14; bajar a 7 borra tras confirmar; tope de tamaño.
10. Métricas: con un registro sintético con tiempos conocidos, el resumen da los tiempos, recuentos, errores y abandonos esperados; una tarea con pérdida de foco queda `unknown`.
11. Rendimiento: 10.000 eventos no añaden más de 1 ms por navegación (escritura diferida).
