# E — Usabilidad de escritorio, accesibilidad y viabilidad PySide6

**Especialista E** · Auction Forever 2.0 (main `e010d83`) · auditoría del 2026-12-20
Alcance: comportamiento de escritorio, teclado, accesibilidad, respuesta durante tareas largas, Settings / diagnóstico / mantenimiento, recorrido app ↔ addons de punta a punta, y viabilidad en PySide6 de las ideas de rediseño.

Método: lectura del código (`downloader/auction_forever/gui/*.py`, módulos de dominio citados, y `addon/PriceBrokerForever/*.lua` cuando hacía falta para el recorrido de punta a punta). **No hubo capturas** (`/home/user/uxaudit/shots/` estaba vacío durante todo el trabajo) y **no pude lanzar la app fuera de pantalla** (en este contenedor falta `libEGL.so.1`). Por eso todas las medidas de píxeles son **estimaciones** hechas a partir de las fuentes, los márgenes y los tamaños fijos del código, y van marcadas como tales.

Etiquetas: **[Verificado en código]**, **[Hipótesis]**. No uso **[Verificado en captura]** en ningún sitio.

---

## ALERTA — riesgos de que el jugador pierda oro ahora mismo

> Los tres puntos comparten una misma causa: **la cola de venta (Sell queue) es un plan con precio congelado que el addon aplica a ciegas**, y la app no protege ni la frescura de ese plan, ni a qué casa va, ni si el juego tiene la versión actual.

**ALERTA-1 (P0). Un precio de la cola, fijado en la app, se impone en el juego a la sugerencia en vivo, y no caduca.**
- En el addon, `UI:ApplySuggestion` calcula primero la sugerencia en vivo (subasta actual leída en la AH, suelo de crafteo, Wait…) y luego la **sobrescribe** con el precio de la cola: `if q and q.price and q.price > 0 then price, reason = ns.RoundPrice(q.price), "the price you set in the app's sell queue"` (`addon/PriceBrokerForever/UI.lua:1809-1811`). **[Verificado en código]**
- En Today, tanto el botón principal "Add the Sell rows to the sell queue" (`page_home.py:158-168`) como el menú contextual "Add to sell queue" (`page_home.py:121-123`) pasan `price = r.get("price")`, es decir, el precio sugerido **en el momento de añadir**. En cambio, la hoja del ítem añade *sin* precio ("at Price Broker's suggested price", `page_item.py:160-164`). Según desde dónde se añada, el resultado es distinto. **[Verificado en código]**
- `sellqueue.py` no tiene caducidad ni marca de antigüedad: las entradas solo salen cuando se publican (`prune_posted`). La página Sell queue muestra la hora "Added", pero no avisa de que ese precio está viejo (`page_sellqueue.py:25-33`). **[Verificado en código]**
- Impacto: un ítem que se encola por la mañana y se publica por la noche sale al precio de la mañana, aunque el mercado haya subido (se regala margen) o se haya hundido (no se vende y se pierde el depósito). El addon además ignora el suelo de crafteo y el "Wait" en vivo. **[Hipótesis sobre la magnitud; el mecanismo está verificado]**
- Arreglo en la app, sin tocar addons: (a) encolar **sin precio** por defecto desde Today, igual que hace la hoja del ítem, y fijar precio solo con una acción explícita ("Queue at this price…"); (b) en Sell queue, columna "Price age" con aviso y acción "Clear fixed prices"; (c) al exportar (`sellqueue.export_entries`), poner a `None` los precios con más de N horas (un ajuste nuevo de la app, no del addon). Esfuerzo S–M.

**ALERTA-2 (P1, que sube a P0 combinado con ALERTA-1). Quitar o vaciar una lista en la app no se lo dice al juego.**
- `SellQueuePage._remove` y `_clear` solo escriben en la base de datos (`page_sellqueue.py:69-77`), y lo mismo pasa al quitar entradas de la Buy list (`page_portfolio.py:365-371`) y de la lista de crafteo (`page_crafting.py:661-670`). Ninguno vuelve a escribir `Data.lua`. Solo **añadir** a la cola dispara el envío (`core.py:253-258`). **[Verificado en código]**
- Impacto: el jugador quita un ítem porque el precio estaba mal y hace /reload, y el juego sigue teniendo la cola anterior hasta la siguiente exportación posterior a una descarga y sus estadísticas (unos 15 min o más), y después hace falta **otro** /reload. **[Verificado en código / el tiempo es una estimación]**
- Arreglo: tras cualquier cambio en una lista que viaja al addon, reenviar con *debounce* (`send_broker_prices`) y mostrar "Changed — /reload in game to apply". Esfuerzo S.

**ALERTA-3 (P1). La cola se guarda para la casa de subastas *mostrada*, no para la tuya, y el addon filtra por la casa en la que estás.**
- `Shared.queue_to_sell` guarda con `self.ctx.market` (`core.py:243-244`). El addon solo enseña las entradas con `e.market == CurrentMarket` (`Queue.lua:26-28`). El selector de casa ya no está en la barra superior: ahora se cambia en Settings › Window (`main_window.py:308-311`, `page_settings.py:299-302`) y el único indicador es un texto de 9 pt al pie de la barra lateral (`main_window.py:207-210`, `theme.py:94`). **[Verificado en código]**
- Impacto: si estás viendo Alliance y juegas Horde, lo que encolas no aparece en el juego, y el mensaje de estado "Added to the sell queue…" no dice a qué casa fue. **[Hipótesis de frecuencia]**
- Arreglo: encolar siempre en "My auction house" salvo que se elija otra explícitamente; nombrar la casa en el mensaje ("Added to the sell queue of PvE Horde"); poner el selector de casa visible en la barra superior (ver §4.1). Esfuerzo S.

**ALERTA-4 (P1, posible problema económico). "Add the Sell rows to the sell queue" mete también las filas de subastas que siguen publicadas.**
- `_queue_all` incluye las decisiones "Repost lower", "Priced low" y "Let it expire, then repost" con `units=None` (es decir, "all you hold") (`page_home.py:159-165`). La cola solo **publica**: no cancela la subasta que está activa. "Let it expire, then repost" dice literalmente que *no* hay que actuar ahora. No hay confirmación y el botón es Primary, en la cabecera de Today (`page_home.py:132-137`). **[Verificado en código]**
- Impacto posible: subastas duplicadas que se hacen *undercut* a sí mismas, y depósitos dobles. **[Hipótesis]**
- Arreglo: limitar el botón a las filas "Sell"; las filas Repost deben llevar a My auctions (cancelar y volver a publicar); poner un diálogo con la lista y un botón con nombre de acción ("Queue 7 items"). Esfuerzo S.

---

## 0. Resumen ejecutivo

**Lo que hay que conservar:**
- Lecturas de página en hilos con *token* por canal: `Page.load_async`, `page.py:91-123`.
- Procesos separados para la descarga, las estadísticas y la importación del addon: `app.py:64-72`.
- Barra de tareas con progreso y tiempo transcurrido: `main_window.py:575-601`.
- La luz de estado de datos por página.
- Anchos, orden y columnas visibles guardados por tabla, y la vista Simple/Pro.
- La columna Decision con icono **y** verbo, para no depender del color: `widgets.py:40-54`.
- La pestaña Price algorithm con "Compare prices" antes de guardar: `settings_pricing.py:229-285`.
- Copias de seguridad antes de las operaciones destructivas de la base de datos.
- Doble confirmación en Clear database y Delete downloads.
- Fuentes en **pt** casi en todas partes: `theme.py:83`.

**Problemas de fondo, agrupados por causa:**
1. **Sincronización con el addon que no se cierra** (ALERTA 1-3, E-10…E-14): la app sabe lo que *envió*, pero no le dice al jugador lo que el juego *cargó*, aunque ya tiene ese dato (*ack-loads* del Decision Journal).
2. **El refresco automático destruye estado del usuario** (E-05, E-06): el formulario de Settings sin guardar se pierde con cada `data_changed`, y las tablas pierden la selección.
3. **Configuración de herramienta interna expuesta como producto** (E-15…E-19): 301 parámetros de análisis en 10 pestañas, más 25 + 11 + 5 ajustes de app; Validation Center y Sync & health hablan de Product Owner, *receipts* y *evidence packages*.
4. **Escritorio pequeño y teclado** (E-01…E-04, E-07…E-09): sin layout adaptable para 1366×768 con escalado, navegación sin foco de teclado, ninguna confirmación al salir con tareas en marcha, el tray lleva siempre a Watchlist.
5. **Protección desigual de acciones sensibles** (E-20): listas que viajan al juego se vacían sin confirmar, mientras que acciones inocuas sí piden confirmación; todo usa Yes/No, cuando el propio sistema de diseño 34 §11.2 pide botones con nombre de acción.

---

## 1. Comportamiento de escritorio

### 1.1 Tamaños, layout y pantallas pequeñas

Datos del código:

| Elemento | Valor | Referencia |
|---|---|---|
| Ventana inicial | `resize(1400, 860)` | `main_window.py:103` |
| Barra lateral | `setFixedWidth(210)` | `main_window.py:186` |
| Buscador | `setMinimumWidth(320)` | `main_window.py:317` |
| Combo de mercado | `setMinimumWidth(190)` (ya no está en la barra superior) | `main_window.py:313` |
| Barra de progreso de tareas | `setFixedWidth(160)` | `main_window.py:333` |
| Panel del Budget picker (Flips) | `left.setFixedWidth(270)` | `page_lists.py:207` |
| Gráfico de ítem | `setMinimumHeight(260)` / 240 | `widgets.py:728`, `item_analysis.py:128` |
| Tabla del asistente de venta | alto fijo 60+26×4 | `page_item.py:294-295` |
| Altura de fila de tabla | 26 px lógicos | `widgets.py:312` |
| Fuente base | `QWidget { font-size: 10pt; }` | `theme.py:83` |
| Alta densidad de píxeles (High-DPI) | **ninguna configuración explícita** (ni política de redondeo ni variables `QT_*`) | grep sin resultados en `gui/app.py` y `app.py` |

Área lógica disponible (estimación; barra de tareas de Windows de unos 40 px lógicos):

| Pantalla | Área lógica | Útil en alto |
|---|---|---|
| 1366×768 al 100 % | 1366×768 | ≈728 |
| 1366×768 al 125 % | 1093×614 | ≈574 |
| 1366×768 al 150 % | 911×512 | ≈472 |
| 1920×1080 al 150 % | 1280×720 | ≈680 |
| 1920×1080 al 200 % | 960×540 | ≈500 |

**Alto de la barra lateral (estimación)**:
- título ≈50
- 9 filas de navegación ≈ 8×40 + cabecera "APP" ≈34 → ≈354
- pie "Showing:" ≈45
- 4 *tiles* de sincronización (Scanner, Price Broker, Download API, Import in-game) ≈ 4×50 + 3×6 ≈ 218
- margen 8

Total ≈ **675 px**. Con 574 px útiles, la lista de navegación (la única parte que puede encogerse) se queda en unos 250 px: caben unas 6 filas y **los destinos APP (Data & health, Settings, Help) quedan fuera de vista, tras una barra de desplazamiento de 8 px** (`theme.py:95`). **[Hipótesis; cálculo hecho a partir del código]**

**Ancho mínimo (estimación)**: la cabecera de Settings lleva 7 botones (Simple, Advanced, First-time setup…, Undo changes, Open config.json, Reload config.json, Save settings; `page_settings.py:71-75`) más el título y la luz, unos 900 px. Con la barra lateral de 210 + márgenes de 40, sale un mínimo de ventana de ≈1150 px, **por encima de los 1093 px lógicos de 1366 al 125 %**. Qt no deja encoger la ventana por debajo de `minimumSizeHint` del layout, así que la ventana se sale de la pantalla o se recortan botones. La cabecera de la hoja de ítem tiene el mismo riesgo: ← Back, título, combo Modifier y 5 botones (`page_item.py:137-166`). **[Hipótesis]**

**Alto en Buy › Flips al 125 %**: barra de contexto ≈48, subnavegación ≈32, cabecera y subtítulo ≈70, pestañas internas ≈30, barra de estado ≈24. Quedan ≈370 px para un `QSplitter` 3:2 (`page_lists.py:183-188`): **≈7 filas de Flips y ≈4 de Picks**. El tamaño del *splitter* no se guarda; la clave `prefs["splitters"]` existe (`prefs.py:46`) pero ningún código la usa. **[Verificado en código / filas: estimación]**

**Fuente fija en pt**: `QWidget { font-size: 10pt; }` pisa la fuente del sistema. En Windows, "Make text bigger" (Accesibilidad), que es distinto del escalado de pantalla, probablemente **no tiene efecto**, y tampoco hay un zoom propio de la app. **[Verificado en código / efecto: Hipótesis]**

Detalles menores:
- `item_analysis.py:40` usa `15px` y no pt, una incoherencia leve.
- `page_home.py:185` tiene un color fijo `#d9822b`, fuera del tema (pierde contraste en el modo oscuro).
- Con escalados fraccionarios (125 %) y sin política de redondeo explícita, pueden verse líneas de 1 px borrosas en bordes y rejillas (Qt 6 usa PassThrough por defecto). Es un detalle cosmético. **[Hipótesis]**

### 1.2 Geometría y multimonitor
- Se guarda con `saveGeometry` en `closeEvent` y en `quit_app` (`main_window.py:895-896`, `app.py:556`) y se restaura al arrancar (`main_window.py:157-159`). En Qt 6, `restoreGeometry` recoloca la ventana si el monitor ya no existe. **Bien.** **[Verificado en código]**
- Solo se guarda al cerrar o salir. Si Windows apaga la máquina o la app se cuelga, se pierde la geometría. Menor. **[Verificado en código]**
- No se guardan los *splitters*, la pestaña interna ni el orden de una tabla entre sesiones: `TableModel.sort_column` vive solo en memoria (`widgets.py:140`). El ancho, el orden y la visibilidad de columnas sí se guardan. **[Verificado en código]**
- La ventana no lleva el estado en el título (siempre `"Auction Forever {version}"`, `main_window.py:102`). En Alt+Tab desde WoW no se ve "3 to fix" ni "Old data". **[Verificado en código]**

### 1.3 Bandeja (tray) y Alt+Tab con WoW
- Cerrar la ventana la oculta en la bandeja si esta existe (`main_window.py:897-900`, `app.py:604`). **No hay ningún aviso la primera vez** ("Auction Forever keeps running in the tray"): `showMessage` solo se usa para escaneos, flips y alertas (`app.py:394,632,638`). Hay usuarios que creen haber cerrado la app mientras sigue descargando y escribiendo `Data.lua`, y otros que la abren dos veces. **[Verificado en código]**
- **`tray.messageClicked` siempre lleva a Watchlist** (`app.py:656`), aunque la notificación fuera de **flips** (debería abrir Buy › Flips) o de un **escaneo en el juego** (Data & health › In-game scans). **[Verificado en código]**
- El icono de la bandeja es fijo (`make_icon`, `app.py:32-50`): no indica datos viejos, descarga en marcha, ni "/reload pending". El *tooltip* solo se actualiza tras una descarga (`app.py:615-616`). **[Verificado en código]**
- El menú de la bandeja no tiene "Send prices to Price Broker now" ni "Open Today". **[Verificado en código]**
- Las notificaciones de flips duran 15 s y enumeran hasta 5 líneas. Con Focus Assist o el juego a pantalla completa, Windows puede suprimirlas, y no queda bandeja de entrada ni historial en la app. **[Hipótesis sobre Windows]**

### 1.4 Teclado

**Atajos globales** (todos `QShortcut` de ventana, `main_window.py:355-368`; lista de ayuda en `page_settings.py:30-40`):

| Atajo | Acción | Observación |
|---|---|---|
| Ctrl+F | Foco en el buscador | OK |
| Ctrl+1…Ctrl+8 | Destinos (vuelven a la última subpágina) | OK; no hay forma de llegar a una subpágina concreta |
| Alt+Left | Atrás | Solo con historial de subpáginas; no recuerda qué ítem (ver §4.4). Dentro de `QTextBrowser` (Sync & health, Formulas) Alt+Left también es "backward" del navegador: posible choque. **[Hipótesis]** |
| F5 | `data_changed` (relee todo) | Borra la edición sin guardar de Settings (E-05) |
| Ctrl+D | Descargar ya | OK |
| Ctrl+E | Exportar la tabla principal | Solo `main_table()`; no exporta la tabla con foco |
| Ctrl+L | Cambiar tema | Poco útil como atajo global; el tema no es una acción frecuente |
| F1 | `QMessageBox` con la lista | OK |
| **Ctrl+Q** | **Salir sin confirmar** | Mata descarga, estadísticas, importación, *Move data*, *Unify* o *Clear* en curso (`app.py:551-559`). Q está justo debajo de 1 y 2. |

**No existen**: Esc (volver desde la hoja de ítem o cerrar), Ctrl+Tab / Ctrl+PgDn entre subpestañas, Ctrl+K, ningún atajo para "Import in-game" ni para "Send prices", y los **botones laterales del ratón** (XButton1/2) no se manejan en ningún sitio. Para jugadores con ratón de muchos botones, esto último es lo más natural. **[Verificado en código: no hay eventFilter ni mousePressEvent para Qt.BackButton]**

**Foco y orden de tabulación:**
- La navegación lateral está en `setFocusPolicy(Qt.NoFocus)` a propósito (`main_window.py:200-203`, para evitar un salto a Home), igual que la subnavegación (`main_window.py:260`). Resultado: **sin ratón no se puede llegar a Sell › Sell queue ni a Buy › Watchlist**, salvo que fueran la última subpágina usada. **[Verificado en código]**
- `SyncButton` (los 4 *tiles*) es un `QFrame` sin foco; su menú solo sale con clic derecho (`syncbuttons.py:96-108`). Las tarjetas de Today usan `mousePressEvent` sobre un `QFrame` (`page_home.py:101-102`): no reciben foco y responden a **cualquier** botón al pulsar, incluido el derecho. **[Verificado en código]**
- `setTabOrder` no se usa en ningún sitio. El orden depende del orden de creación, que en las cabeceras (`head_right`) suele estar bien. **[Verificado en código]**
- `DataTable`: Enter activa la fila (`widgets.py:609-613`). Bien.

### 1.5 Accesibilidad
- `setAccessibleName` solo aparece 2 veces en todo `gui/` (`settings_pricing.py:58,87`). Ni la luz de datos, ni los *tiles*, ni las tarjetas, ni el botón "More ▸" tienen nombre accesible. **[Verificado en código]**
- **Señales que dependen solo del color**:
  - la luz de datos (QLabel de 14×14 coloreado, cuyo texto está solo en el *tooltip*; `page.py:44-47, 131-142`);
  - el punto de los *tiles* (aunque la línea secundaria lo explica en parte);
  - la columna "Known" de Crafting y Shuffle (`●` verde o rojo; `widgets.py:112-113,183-185`; `page_crafting.py:137`);
  - el fondo `pick_bg` de las filas elegidas por el Budget picker (`page_lists.py:329-335`);
  - las filas de Flips que no pasan, en gris (aunque Decision lo dice: bien).

  Las filas rojo/ámbar/verde de My auctions van acompañadas de la columna Advice (bien). **[Verificado en código]**
- **Información que solo está en *tooltips***: ayuda de columnas, estado de la luz, explicación de los *tiles* (incluido el "/reload" del *tile* Import in-game, `syncstate.py:155-157`), tarjetas y ajustes. Con teclado no hay forma de mostrar un *tooltip*. El patrón "More ▸" de `Page` es la buena alternativa (`page.py:60-86`) y debería extenderse. **[Verificado en código]**
- **Áreas de clic**: InfoButton de 20×20 (`theme.py:129-131`), luz de 14×14, punto de 9×9. Las filas de 26 px van justas pero son aceptables. **[Verificado en código]**
- El contraste no se verificó con medidas. La paleta clara usa `muted #6b7280` sobre `#f4f5f7`, por debajo de AA para texto pequeño de 8-9 pt (`#SyncSub`, `#CardTitle`). **[Hipótesis: no medido con herramienta]**

### 1.6 Respuesta durante tareas largas
- **Bien:** las páginas leen en el *pool* (`core.py:129-135`); los trabajos pesados van en procesos (`app.py:64-72`); `run_task` y `start_task` muestran progreso y un *heartbeat* en el Log (`core.py:144-220`); la luz espera 0,7 s antes de cambiar de color (`main_window.py:548`). **[Verificado en código]**
- **Lecturas en el hilo de la ventana**:
  - `refresh_status` cada 30 s y tras cada `data_changed` hace 5 consultas (`latest_totals`, `api_usage`, `ingame_status`, `ingame_new_scans`, `flip_count`; `main_window.py:639-667`);
  - `SellQueuePage.refresh` lee la cola sin hilo (`page_sellqueue.py:61-67`);
  - el buscador consulta en cada pulsación (`main_window.py:395-407`);
  - el *pie* de Today lee un JSON cada 15 s (`page_home.py:79-82`).

  Cada una es pequeña, pero con una base de datos grande y un trabajo escribiendo pueden dar micro-tirones. Las escrituras de listas desde la ventana esperan hasta `WINDOW_WRITE_SECONDS` (`market.py:705`). **[Hipótesis sobre los tirones]**
- No hay ninguna superposición de carga que bloquee la ventana: solo el texto "Loading…" junto al título (`page.py:103-104`). Es el enfoque correcto. **[Verificado en código]**

### 1.7 Refrescos automáticos y pérdida de estado
Cosas que disparan `data_changed → refresh_current` (relee la página visible y marca las demás como sucias):
- descarga con datos nuevos (por defecto cada 15 min, `config.py:57`; `app.py:618-619`);
- fin de las estadísticas (`app.py:280`);
- escaneos nuevos del juego (comprobación cada 5 min, `background.py:44`; `app.py:387-388`);
- parar o terminar el *crawler* de Wowhead (`page_tools.py:118,126`);
- cambio de tema (`app.py:446`) o de nombres (`core.py:268`);
- F5.

Además, `alerts_changed` y `my_auctions_changed` rellenan Today (`page_home.py:103,148`).

Qué conserva y qué pierde una tabla al refrescarse:
- `TableModel.set_rows` mantiene el **orden** elegido (re-ordena con `sort_column`, `widgets.py:243-248`). Bien. **[Verificado en código]**
- La **selección** se pierde (`beginResetModel`) salvo que la página pase `keep=`. Solo lo hacen 6 tablas: Crafting (×2), Downloads, In-game scans, Market y Shuffle (`grep keep=`). **No lo hacen**: Today, Flips (y Picks), My auctions (Listed, Ended, History, Selling), Portfolio (Holdings, Buy list, Purchases…), Sell queue, Watchlist ni Gold. **[Verificado en código]**
- La posición de *scroll* tras el reset no está garantizada. **[Hipótesis]**

### 1.8 ¿Hace falta un modo compacto "while playing"? (evaluación)
**Lo que el jugador necesita en el bucle "jugar → Alt+Tab → mirar → volver"**:
1. ¿Hay precios nuevos que no he cargado? ("Prices of 14:05 ready — /reload")
2. ¿La app ya importó mi último /reload o logout?
3. ¿Cuántas cosas hay que arreglar o comprar?
4. ¿Tengo los datos viejos?

**Lo que ya existe**: Price Broker y Scanner son la superficie de trabajo dentro del juego (precios, cola, Buy list), y la app tiene los *tiles* y Today.

**Coste de una mini-ventana siempre visible**:
- con WoW en pantalla completa exclusiva no se ve (solo funciona en ventana o sin bordes);
- puede robar el foco salvo `Qt.WindowDoesNotAcceptFocus`;
- hay que llevar DPI y multimonitor;
- duplica información que el addon ya muestra.

**Veredicto**: **no merece un "modo compacto" completo** (esfuerzo M, valor marginal). Se cubre mejor y por menos con:
- (a) título de ventana dinámico ("AF · 3 to fix · prices 14:05 not loaded");
- (b) icono y *tooltip* de la bandeja con estado;
- (c) una única notificación "New prices ready — type /reload" cuando se escribe un `Data.lua` y el juego cargó uno anterior (hay datos para eso, ver E-11).

Revisarlo solo si en pruebas los jugadores confirman que juegan en ventana sin bordes con un segundo monitor. **[Hipótesis sobre el comportamiento de los jugadores]**

---

## 2. Settings, diagnóstico y mantenimiento

### 2.1 Inventario y recuento por pestaña

**Settings › Simple** (`settings_simple.py`): 9 controles editables y 2 de solo lectura.

| Control | Qué controla | Persistencia | Riesgo | Observación |
|---|---|---|---|---|
| Your auction house (solo lectura + Change…) | casa propia por facción | — | — | "Change…" lleva a Advanced y busca "auction house" (`:68-70`) |
| Characters found (solo lectura) | — | — | — | |
| WoW AddOns folder (+Find/Browse) | ruta | Save | medio | es el mismo campo que en Advanced |
| Install / update both addons | acción | inmediata | **medio-alto** | sin confirmación; necesita un token de GitHub en Advanced (`:94-99`) |
| Sell within (2/8/24) | `timing_horizon` | Save | medio | **mismo nombre que el ajuste por personaje del addon `sellWithin`, pero otro significado** (E-12) |
| Chance to sell aimed at | `sell_target` | Save | **alto** (mueve todos los precios) | |
| Never sell what I craft below its cost | `craft_floor` | Save | medio | |
| Budget | `prefs.flip_budget` | **inmediata** | medio | persistencia mezclada (E-17) |
| Risk (Careful/Normal/Bold/Custom) | varios ajustes de Flipping a la vez | Save | **alto** | no enseña qué valores cambia antes de guardar |
| Theme / Item names | preferencias | inmediata | bajo | |

**Settings › Advanced — pestañas de la app** (`page_settings.py`):

| Pestaña | N.º | Ajustes |
|---|---|---|
| General | **25** + 1 acción | Battle.net API: client_id, client_secret, region, locale (4) + "Download recipes". Downloads: interval_minutes, parallel_downloads, keep_snapshots_days, history_enabled, keep_auction_days, keep_ingame_days, keep_scan_days, keep_hourly_days (8). What to download: 5 rulesets + 3 factions (8). Your auction houses: only_my_house + 3 house ids (4). Wowhead seconds (1). |
| Files and addons | **11** + 9 acciones | data_dir (solo lectura), backup_dir, addon_export_path, wow_addons_path, wow_savedvariables_path, GitHub token, scanner_free_imported, broker_enabled, broker_tsm_bridge, broker_data_path, tsm_path. Acciones: Move data…, Delete old copy…, Back up now, Export/Import settings…, Check version ×2, Install ×2, Send prices now. |
| Window | **5** + 1 acción | Theme, Item names, My auction house, **Auction house shown now** (el combo de mercado, movido aquí), Pro columns. Acción: Reset column order. Más la lista de atajos. |

**Settings › Advanced — pestañas de análisis** (`tuning.PARAMS`, **301 parámetros**; recuento hecho ejecutando `tuning` en el contenedor):

| Pestaña | N.º | ¿Para quién? | Comentario |
|---|---|---|---|
| Price algorithm (`sell`) | 69 | analista | incluye A/B tests, "Measured chances", Wall rule y Gear: mezcla estrategia, experimentos y modelado |
| Duration and timing | 21 | analista | |
| Market statistics | 9 | analista | |
| Calibration and my results | 55 | **desarrollador / validación** | hazard model, backtest, holdout, grades A/B, journals… |
| Flipping | 50 | analista o jugador avanzado | 4-6 de estos son estrategia diaria (min profit, capital, Kelly, Recent support) |
| My auctions and alerts | 9 | jugador | "Data is old after", "Notify good flips": preferencias reales |
| Patterns and events | 5 | analista | |
| Crafting | 41 | analista | |
| Gold | 13 | jugador o analista | casi todo es presentación de la página Gold |
| Background work | 29 | **diagnóstico / desarrollador** | umbrales de Sync & health, *profiling*, colores de los *tiles*, esperas de escritura |

**Total: ≈ 351 ajustes visibles** (9 Simple, que son duplicados, + 41 de app + 301 de análisis), en **13 pestañas** en una sola `QTabWidget`. Hay un buscador y un punto `●` para lo que difiere del valor recomendado (`settings_analysis.py:13,94-123`). **Bien** hecho para un analista, **inmanejable** para el jugador. **[Verificado en código]**

Calidad de la ayuda: cada `Param` tiene `help`, que se muestra como *tooltip* o con la "ⓘ" (`settings_pricing.py:36-58`), junto al rango y el valor recomendado. Es buena, pero el vocabulario es estadístico ("Pull toward the region (K)", "Kelly fraction", "Hazard model: shrinkage of the slopes") y no dice el **efecto en oro**. **[Verificado en código]**

Frecuencia de cambio (estimación de experto, **[Hipótesis]**): Theme, Budget, AH shown y Risk se tocan semanalmente o más; sell_target, Sell within, min profit y craft floor, de forma ocasional; AddOns path, API keys y retenciones, una sola vez; el resto (≈280), nunca o solo en pruebas.

### 2.2 Niveles propuestos

| Nivel | Contenido | Ubicación propuesta |
|---|---|---|
| **Essential (setup)** | API keys, region/locale, AddOns folder, My auction house, Price Broker enabled | First-time setup + "Setup" en Settings; con estado ✓/✗ |
| **Preferences** | theme, names, Pro columns, AH shown (en la barra superior), notificaciones (flips, alertas, "/reload ready"), cerrar a la bandeja | Settings › Preferences |
| **Economic strategy** | Chance to sell, Recommended price aims for (`objective`), Sell within, Risk preset **con tabla de qué cambia**, Budget, Flip min profit / return, craft floor, Data is old after | Settings › Strategy, con "Compare prices" y diff antes de guardar |
| **Advanced (analista)** | los ≈250 de análisis restantes, con búsqueda y "Show only changed" | Settings › Advanced (sin cambios de fondo) |
| **Diagnostics** | Background work (29), umbrales de Sync & health, *profiling*, Log | Data & health › Diagnostics, oculto tras "Show developer tools" |
| **Maintenance** | data folder / move / delete old, backups, retenciones keep_*, export/import settings, Database (Clear, Delete downloads, Unify), events | Data & health › Maintenance (reúne Settings › Files y la página Database) |
| **Experimental** | A/B tests, Measured chances, Hazard, Backtest, journals | "Experiments", solo lectura salvo con modo desarrollador |

### 2.3 Relaciones y solapes entre pantallas de diagnóstico

| Pantalla | Qué es realmente | Solapes / problema |
|---|---|---|
| Data & health › Downloads (título real "Download status") | progreso de la descarga en curso | La lista de descargas guardadas está también en **Database** (para borrar) y en **Explore › Auction browser** (para mirar): 3 sitios para "downloads" |
| Data & health › Validation Center | Test Center, *evidence packages*, revisiones independientes, **aceptación del Product Owner** ("Claude never records a review of its own work", `page_validation.py:249-255`) | **Proceso interno de desarrollo dentro de la app del jugador.** "Compute readiness" está duplicado en App accuracy (`page_checks.py:227`, `page_validation.py:36`) |
| Data & health › Sync & health | estados UX-21 1-7 del Test Center, *receipts*, *buffer*, Decision Journal; también Scanner y *won mails* | Habla de *runs*, *receipts* y *evidence*, no de "¿tiene el juego mis precios y mi cola?" (E-11) |
| Data & health › In-game scans | escaneos del Scanner y su emparejamiento | correcto; el subtítulo explica /reload |
| Data & health › Log | log y *profiling* | el *profiling* es diagnóstico de desarrollador |
| Data & health › Database (título real "Maintenance") | Wowhead *crawler*, Unify, events, ficheros, descargas guardadas, Clear | el nombre del menú y el título no coinciden; mezcla mantenimiento con contenido (events de gráficos) |
| Results › App accuracy | precisión del modelo y Reconfigure | correcto en Results; Reconfigure escribe en el formulario de Settings (`reconfigure_window.py:110-115`) |
| Help › Formulas & methodology | HTML de método | bien, aunque los *tooltips* remiten a "section 13" y similares |
| Settings | 13 pestañas + Simple | Background work son ajustes de diagnóstico |

Recomendación: **Data & health** se queda en 3 entradas para el jugador (**Sync** = estado de jugador, ver E-11; **Downloads & scans**; **Maintenance**). Validation Center, el Sync de evidencia, el Log y el *profiling* pasan a **Developer tools**, ocultas por defecto con un interruptor en Preferences.

### 2.4 Protección de acciones destructivas o económicamente sensibles

| Acción | Dónde | Confirmación actual | Riesgo | Valoración |
|---|---|---|---|---|
| Clear database | Database (`page_tools.py:131-140`) | 2× `QMessageBox.warning` Yes/No, por defecto No | **muy alto** (todo el histórico) | Bien. Falta ofrecer "Back up now" en el propio diálogo |
| Delete downloads | Database (`page_tools.py:301-323`) | 2× warning, con recuento, rango y tamaño | alto | Bien |
| Unify auction houses | Database → `app.py:211-245` | 1× question, por defecto No; explica duración y duplicados | medio | Bien |
| Move data… | Settings › Files (`app.py:464-508`) | comprobación de destino + question, por defecto No; **reinicia la app sola** al acabar | medio | Correcto; avisar antes de que se reiniciará |
| Delete old copy… | Settings › Files (`app.py:510-531`) | 2× warning | alto | Bien |
| Import settings… | Settings › Files (`page_settings.py:927-941`) | 1× question **sin botón por defecto explícito** | alto (cambia todos los ajustes) | Poner No por defecto y mostrar un diff |
| **Save settings** | Settings | **ninguna**, sin diff | **alto** (precios; `only_my_house` borra datos de otras casas en el siguiente arranque, `page_settings.py:257-259`, **activo por defecto**, `config.py:82`) | E-16 |
| Undo changes / Reload config.json / First-time setup | Settings | ninguna; **descartan cambios sin guardar** (`page_settings.py:1142-1145`, `:60-62`, `setup_wizard.py:262`) | medio | E-05 |
| Reset to recommended (por pestaña) | Settings | ninguna (reversible con Undo hasta guardar) | bajo | OK |
| Risk preset | Simple | ninguna; no muestra qué cambia (existe `riskpreset.table()`) | medio-alto | mostrar la tabla |
| **Install / update addon(s)** | Settings, Simple ("both"), **clic en el tile lateral** (`main_window.py:805-841`) | **ninguna**; copia de seguridad en `addon-backup` (bien) | medio | Un clic accidental en la barra lateral instala. Confirmar con versión de→a y "WoW must /reload"; avisar si WoW está abierto |
| Send prices now | Settings, Sell queue, Crafting | ninguna | bajo | OK |
| **Add the Sell rows to the sell queue** | Today | **ninguna**, en bloque, envía al momento | **alto** | ALERTA-4 |
| **Remove / Clear sell queue** | Sell queue | **ninguna**; no reenvía | medio | ALERTA-2, E-20 |
| Remove selected (Buy list) | Portfolio | ninguna | medio | "Remove not for sale" y "Clear" sí confirman: incoherente |
| Delete purchase | Portfolio, menú de fila (`page_portfolio.py:156,177,328`) | **ninguna** | medio (cambia el beneficio FIFO y My flips) | confirmar o permitir deshacer |
| Remove / Clear craft list | Crafting (`page_crafting.py:661-670`) | **ninguna** | medio | |
| Remove from watchlist | Watchlist (`page_lists.py:516`) | ninguna (pierde la alerta configurada) | bajo-medio | deshacer en un *toast* |
| Remove event | Database | ninguna | bajo | OK |
| Clear (Log) | Log | ninguna | bajo | OK |
| Record acceptance / review | Validation | diálogo con formulario | — (interno) | ocultar |
| **Ctrl+Q / Quit en la bandeja** | global | **ninguna**, aunque haya tareas | medio | E-08 |

Además, todos los diálogos usan Yes/No. El propio diseño aprobado por el PO (doc 34 §11.2: "the confirm button names the action (never OK)") se aplicó al addon pero no a la app. **[Verificado en código y docs]**

---

## 3. App ↔ addons, de punta a punta

### 3.1 El ciclo tal como existe (verificado en código)
1. **App → juego (precios y listas)**: tras cada ejecución de estadísticas (`statsjob.py:167-176`) o con "Send prices now", la app escribe `AddOns\PriceBrokerForever_Data\Data.lua` (`broker_export.py:1-21`). El juego **solo lo lee al hacer login o /reload**. Today muestra "Prices sent to the addon: <fecha> (x min ago), N item(s)" (`broker_export.py:755-767`, `page_home.py:180-185`).
2. **Juego → app**: el juego escribe sus SavedVariables **solo al hacer /reload o logout**. La app mira cada 5 min y tras cada descarga (`app.py:302-317,623`), copia, importa, borra lo importado de SavedVariables (subtítulo de In-game scans) y opcionalmente escribe `AuctionForeverScanner_Imported`, que **necesita otro /reload** para liberar espacio (`page_settings.py:408-414`).
3. **Estados**: los *tiles* Download API e Import in-game (color, hora, "next check ~HH:MM"); la luz de cada página; Sync & health (7 etapas UX-21, sobre todo de evidencia).

### 3.2 Lo que el jugador tiene que recordar, repetir o adivinar

| Momento | Qué debe saber | Dónde se lo dice la app | Problema |
|---|---|---|---|
| Tras escanear la AH en el juego | "haz /reload o logout para que la app lo vea" | *tooltip* del tile Import in-game (`syncstate.py:155-157`), subtítulo de In-game scans | solo en *tooltip* o subtítulo largo; ningún aviso activo |
| Tras /reload | "la app lo verá en ≤5 min, o pulsa Import in-game" | *tile* "next check ~HH:MM" | el jugador debe adivinar si ya entró; no hay "Imported 14:07 ✓" visible salvo la hora del *tile* |
| Tras importar | "las recomendaciones se recalculan y se envían en la próxima ejecución de estadísticas" | nada explícito | no sabe cuándo hay precios nuevos |
| Precios nuevos escritos | "haz /reload para cargarlos" | línea de Today (con "In the game type /reload" en el *tooltip*) y mensajes de estado de Sell queue y Crafting | **la app no dice si el juego ya cargó la última versión**, aunque puede saberlo (E-11) |
| Cambios en las listas | "reenviar y /reload" | solo al añadir | quitar no reenvía (ALERTA-2) |
| Escaneo incompleto | "escanea otra vez" | Sync & health, como *issue* `scan_incomplete` | escondido en Data & health |
| Cola para otra casa | — | nada | ALERTA-3 |

**Distinción preparado / enviado / recibido / ejecutado:**
- *Preparado* (en la base de datos de la app): sí, en Sell queue, Buy list y la lista de crafteo.
- *Enviado* (`Data.lua` escrito): sí, la hora en Today y Settings.
- *Recibido* (cargado por el juego): **no se muestra al jugador**. Solo existe para *receipts* del Test Center y *ack-loads* del Journal en Sync & health, y en jerga.
- *Ejecutado* (publicado o comprado): sí. La columna "Posted" de la cola (`sellqueue.py` `posted`) se alimenta del `postLog` importado (que llega con retraso, tras el siguiente /reload), y para compras está My flips / Purchases.

En resumen, la cadena está modelada, pero el eslabón "recibido" solo es visible para el desarrollador. **[Verificado en código]**

### 3.3 Coherencia de nombres app ↔ addon

| Concepto | App | Addon / otros sitios | Problema |
|---|---|---|---|
| Botón de importar | "Import in-game" (*tile*) | página "In-game scans"; addon "Auction Forever Scanner"; *tile* de versión "Scanner" | 3-4 nombres; el *tile* también importa el fichero de Price Broker (bolsas, subastas, oro), no solo escaneos |
| Sell within | Simple: "Sell within" = `timing_horizon` (para qué precio se calcula el consejo de esperar o vender) | Price Broker: `sellWithin` por personaje (qué precio usa; `Core.lua:52,116`) | **mismo nombre, otro ajuste y otro alcance** (E-12) |
| Precio recomendado | "Recommended price aims for" (`objective`, por defecto 2 = balanced) | addon `priceMode` (app/smart/undercut/flip) | dos ejes del "qué precio" sin una explicación que los una |
| Casa de subastas | "My auction house" (prefs), "Auction house shown now" (prefs), "Your auction houses" (ids de casa del reino en la configuración), "Showing: … auction house" (pie lateral) | addon `market` por personaje, Scanner `houseOverride` | 4 ajustes de "auction house" en Settings |
| Página de base de datos | menú "Database" | título "Maintenance" | incoherente |
| Downloads | menú "Downloads" | título "Download status" (`page_downloads.py:26`), aunque `_show_inner_tabs` pone la etiqueta del menú | OK en pantalla; en el código, confuso |

### 3.4 Errores y recuperación
- Si falla el `Data.lua`: Today añade "Last try failed: …" en naranja con color fijo (`page_home.py:183-185`), y Sync & health lo lista como *issue* `publication_failed`. **Bien**, pero el *tile* lateral no lo refleja (no hay un *tile* "Price Broker data"). **[Verificado en código]**
- Si falla la importación: aparece en la barra de estado ("In-game scans failed: …", `app.py:360-362`) y el *tile* se vuelve naranja con el problema en el *tooltip*. **Bien.** **[Verificado en código]**
- Actualizar addons **exige un token de GitHub personal** (`main_window.py:778-783`, `settings_simple.py:94-96`), lo que es mucha fricción para quien instala por primera vez, y "Install / update both addons" de Simple falla si el token está en Advanced y no se ha introducido. **[Verificado en código]**

---

## 4. Viabilidad en PySide6 de las ideas de rediseño

| Idea | Esfuerzo | Riesgo | Notas técnicas y trampas |
|---|---|---|---|
| **4.1 Selector de mercado global en la barra superior** | **S** | bajo | El combo ya existe (`self.market`, `main_window.py:311-314`) pero está reparentado dentro del formulario de Settings (`page_settings.py:299-302`). Un `QWidget` solo tiene un padre: devolverlo a `_context_bar` y quitarlo de Settings, o crear un segundo combo sincronizado por `context_changed`. Al cambiar marca todas las páginas como sucias y refresca la actual (`main_window.py:389-392`): unos segundos de "Loading…" en páginas pesadas. **Trampa**: con el selector a la vista aumenta el riesgo de ALERTA-3 si la cola sigue el mercado mostrado; arreglar eso primero. Mostrar "Your AH" frente a "Viewing other AH" con un chip de color **y texto**. |
| **4.2 Paleta de comandos (Ctrl+K)** | **M** | bajo | `QDialog` sin marco con `QLineEdit` + `QListView` + modelo propio. Fuentes: `SUBS` (navegación, `main_window.py:79-80`), `shared.actions` (download, ingame_check, backup_now, theme…), ítems (`data.search_items`, ya usado por el buscador). Ctrl+K está libre. **Trampas**: la búsqueda de ítems es síncrona en el hilo de UI (`main_window.py:396`); pasarla a `background(pool=True)` con *debounce* de 150 ms. Las acciones destructivas no deben ejecutarse desde la paleta sin su diálogo. Esc para cerrar. Accesible: anunciar el resultado seleccionado. |
| **4.3 Panel lateral de detalle del ítem acoplado** (`QSplitter` o `QDockWidget`) | **M–L** | medio | `ItemPage` es una única página de 800 líneas en el `QStackedWidget` con su propio `load_async` por canales. Recomiendo un widget nuevo y ligero `ItemSummary` (decisión, 3 precios, posibilidad, botón "Queue / Buy list / Open sheet") en un `QSplitter` a la derecha del *stack*, alimentado por `DataTable.current_changed` (`widgets.py:330-331`). `QDockWidget` es posible porque es un `QMainWindow`, pero el layout central es propio; un `QSplitter` es más previsible. **Trampas**: en 1366×768 al 125 % no hay sitio (210 + tabla + 320 de panel > 1093), así que el panel debe poder plegarse y recordar su estado (usar la clave `prefs["splitters"]`, que ya existe y no se usa). Los refrescos sin `keep=` vaciarían el panel (E-06). Doble carga si además se abre la hoja. |
| **4.4 Migas de pan / pila de navegación atrás** | **S** | bajo | Ya hay `history` (30 entradas) y Alt+Left (`main_window.py:446-448,486-488`). Falta: botón ← en la barra superior (hoy solo en la hoja de ítem), pila "adelante", XButton1/2 con un `eventFilter` en `QApplication`, y una etiqueta de migas "Sell › My auctions › Item". **Trampa**: el historial guarda "item" sin el id, así que no se puede volver de un ítem B al ítem A (`go("item")` no añade nada cuando ya se está en la hoja). Guardar tuplas `(sid, item_id, suffix, tab)`. |
| **4.5 Vistas de tabla guardadas** | **M** | medio | `DataTable` ya guarda por tabla las columnas ocultas, los anchos y el orden (`widgets.py:378-454`); el orden de filas **no** se guarda. Añadir `prefs["table_views"][key][name] = {hidden, widths, order, sort}` y un menú en la cabecera. **Trampa**: los filtros viven en cada página (combos y casillas propios), no en `DataTable`, así que una vista "completa" con filtros obliga a refactorizar página por página. Empezar solo con columnas y orden. |
| **4.6 Mini-ventana siempre visible** | **M** | medio | `QWidget` con `Qt.Tool | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus`, arrastrable, con la posición guardada por pantalla. **Trampas**: invisible con WoW en pantalla completa exclusiva; puede tapar la UI del juego; DPI distinto por monitor; no debe robar el foco (o se pierde el clic en el juego); hay que cerrarla con la app y la bandeja. Ver §1.8: **no recomendado como primera opción**. |
| **4.7 Notificaciones tipo *toast*** | **S–M** | bajo | Dentro de la ventana: `QFrame` hijo del widget central, colocado en `resizeEvent`, con `QTimer` y `QGraphicsOpacityEffect`, y una cola. Útil para "Removed — Undo", "Prices sent — /reload in game". Fuera de la ventana: ya existe `QSystemTrayIcon.showMessage`. **Trampas**: `messageClicked` no dice qué mensaje se pulsó, así que hay que recordar el último tipo (bug actual, E-09); Focus Assist las oculta. Los *toast* no deben ser el único sitio de un error. |
| **4.8 Detalle expandible por fila** | **M–L** | **alto** | `QTableView` no expande filas. Opciones: `QTreeView` con un modelo jerárquico (reescribir `TableModel`, la ordenación, la exportación y el texto en caché: alta regresión), o `setSpan` con una fila falsa de detalle (rompe la ordenación). **Recomendación**: panel de detalle bajo o junto a la tabla, como ya hace My auctions con "Select an auction to see why" (`page_myauctions.py:104-106`). |
| **4.9 *Sparklines* en celdas** (`QStyledItemDelegate`) | **M** | medio | El *delegate* pinta un `QPainterPath` en `option.rect`; los datos (N puntos por fila) se precalculan en el hilo de carga y se guardan en la fila (`row["spark"]`). **Trampas**: consulta por lotes para cientos o miles de ítems (no una por fila); `cell_text` y la exportación deben ignorar la columna; colores desde `colors()` con `restyle` al cambiar el tema; en Simple, ocultar con `pro=True`; el *tooltip* debe dar los valores (accesibilidad). |
| **4.10 Tarjetas de panel en Today** | **S** | bajo | `Card` y `card_row` existen (`widgets.py:656-688`); hoy son 5 `QFrame` en un `QHBoxLayout`. **Trampas**: con 883 px de ancho útil, unos 160 px por tarjeta: `#CardValue` a 15 pt con "12,345g 67s" puede recortarse (usar `short_money` o reflujo en `QGridLayout` dentro de `resizeEvent`). Convertirlas en `QPushButton` / `QToolButton` con estilo (foco, Enter, nombre accesible) en vez de `mousePressEvent` sobre `QFrame`. |

---

## 5. Hallazgos (E-xx)

> Formato: severidad · evidencia · impacto · arreglo · esfuerzo · riesgo de regresión. Los ALERTA 1-4 de arriba también son hallazgos: **E-10 = ALERTA-1, E-13 = ALERTA-2, E-14 = ALERTA-3 y E-21 = ALERTA-4**.

### Causa A — Sincronización app ↔ juego que no se cierra

**E-10 · P0 · El precio fijo de la cola se impone a la sugerencia en vivo del juego y no caduca** (= ALERTA-1)
- Evidencia: `UI.lua:1809-1811`; `page_home.py:121-123,158-168`; `sellqueue.py` sin caducidad. **[Verificado en código]**
- Impacto: publicar a un precio viejo (margen perdido, depósitos perdidos), saltándose el suelo de crafteo y "Wait".
- Arreglo: encolar sin precio por defecto, avisar de la antigüedad y anular precios viejos al exportar.
- Esfuerzo S–M · Riesgo bajo.

**E-11 · P1 · La app no muestra si el juego cargó los últimos precios y listas; solo cuándo los envió**
- Evidencia: Today solo dice "Prices sent…" (`broker_export.py:755-767`). La app sí recibe qué `generatedAt` cargó el juego: `ack_loads` del Decision Journal (`synchealth.py:533-548`, `decisionjournal.py:796`) y *receipts* (`synchealth.py:307,773-776`), pero solo lo muestra en Sync & health y en jerga de evidencia. **[Verificado en código]**
- Impacto: el jugador no sabe si debe hacer /reload, así que lo hace "por si acaso" o se le olvida y trabaja con precios viejos en el juego.
- Arreglo: línea en Today y en un nuevo *tile* "Price Broker data": "Sent 14:05 · Game loaded 13:20 (seen 13:41) → /reload to load the newer prices". Siempre con la advertencia de que "seen" llega después del siguiente guardado.
- Esfuerzo S–M · Riesgo bajo.

**E-12 · P2 · "Sell within" significa cosas distintas en la app y en el addon; además hay 4 ajustes de "auction house"**
- Evidencia: `settings_simple.py:106-114` (`timing_horizon`) frente a `Core.lua:52,116` (`sellWithin` por personaje); `page_settings.py:250-302`. **[Verificado en código / semántica del addon: Hipótesis parcial]**
- Impacto: el jugador cree que ha configurado el precio que usa el juego.
- Arreglo: renombrar el de la app a "Sell-now-or-wait advice compares the price for"; mostrar en Settings el valor que tiene el addon (se importa con el fichero) o explicar dónde se cambia. Unificar los ajustes de AH en "My auction house (per faction)" + selector de la barra superior.
- Esfuerzo S · Riesgo bajo.

**E-13 · P1 · Quitar o vaciar la Sell queue, la Buy list o la lista de crafteo no reenvía al addon** (= ALERTA-2)
- Evidencia: `page_sellqueue.py:69-77`, `page_portfolio.py:365-371`, `page_crafting.py:661-670`. **[Verificado en código]**
- Arreglo: reenvío con *debounce* + aviso "/reload".
- Esfuerzo S · Riesgo bajo.

**E-14 · P1 · La cola se guarda para el mercado mostrado; el addon la filtra por el mercado actual** (= ALERTA-3)
- Evidencia: `core.py:243-246`, `Queue.lua:26-28`, `main_window.py:308-311`. **[Verificado en código]**
- Arreglo: usar el mercado propio por defecto, nombrar la casa en el mensaje y poner el selector a la vista.
- Esfuerzo S · Riesgo bajo.

### Causa B — El refresco automático destruye el estado del usuario

**E-05 · P1 · Los cambios sin guardar en Settings se pierden en silencio**
- Evidencia: `SettingsPage.refresh` vuelve a escribir todos los campos desde `config.json` (`page_settings.py:955-1003`; solo se conserva `pending` de Reconfigure). La llaman:
  - `data_changed`, si Settings está visible (cada descarga con datos o estadísticas, ≈15 min);
  - cualquier vuelta a Settings después de un `data_changed` (página sucia, `main_window.py:465-466`);
  - F5;
  - `backup_done` **aunque la página no esté visible** (`app.py:426-427`);
  - el borrado de la copia vieja (`app.py:528`);
  - First-time setup (`setup_wizard.py:262`);
  - Reload config.json.

  No hay ningún aviso de cambios sin guardar. **[Verificado en código]**
- Impacto: un analista ajusta 10 parámetros, va a mirar un ítem, vuelve, guarda y cree haber guardado algo que se descartó. Puede tomar decisiones con ajustes que no son los que cree.
- Arreglo: no refrescar campos sucios (marcar *dirty* por editor; los `●` ya existen); un banner "You have unsaved changes — Save / Discard" y una pregunta al salir de Settings; quitar el `refresh()` de `backup_done` (refrescar solo la línea de la copia).
- Esfuerzo M · Riesgo medio.

**E-06 · P2 · Las tablas pierden la selección en cada refresco automático (≈15 min, estadísticas, importación)**
- Evidencia: `TableModel.set_rows` usa `beginResetModel` (`widgets.py:243-248`); solo 6 tablas pasan `keep=`. Today, Flips, Picks, My auctions, Portfolio, Sell queue y Watchlist no lo hacen. **[Verificado en código]**
- Impacto: el jugador está eligiendo filas en Picks para "Add selected to the buy list", llega una descarga y la selección desaparece (o "Add all" añade una lista distinta de la que revisó). En My auctions se pierde la fila elegida y el texto "why".
- Arreglo: pasar `keep` (item_id + suffix, o id) en todas las tablas con acciones; en multiselección, conservar el conjunto; avisar con "Updated 14:05 — 3 rows changed" en vez de saltar; opcionalmente "pause auto-refresh while this page is open".
- Esfuerzo S–M · Riesgo bajo.

### Causa C — Escritorio pequeño, teclado y ventana

**E-01 · P1 · Sin diseño para 1366×768 con escalado: la barra lateral oculta destinos y algunas cabeceras superan el ancho**
- Evidencia: §1.1 (barra lateral de ≈675 px de alto frente a ≈574 útiles al 125 %; cabecera de Settings con 7 botones de ≈900 px). **[Hipótesis: estimación desde el código]**
- Impacto: Settings y Data & health quedan fuera de vista; la ventana se sale de la pantalla o se recortan botones.
- Arreglo:
  - plegar los *tiles* en una tira compacta (iconos y hora) cuando la altura sea menor de ~700;
  - permitir contraer la barra lateral a iconos (≈56 px);
  - pasar las acciones secundarias de Settings (Open/Reload config.json, First-time setup) a un menú "⋯";
  - lo mismo en la cabecera de la hoja de ítem (Wowhead, Alert y Follow a "⋯").
  - Validar con capturas al 125 % y al 150 %.
- Esfuerzo M · Riesgo medio.

**E-02 · P2 · El texto no sigue el tamaño de texto de Windows ni hay zoom en la app**
- Evidencia: `theme.py:83` fija 10 pt para todos los widgets. **[Verificado en código / efecto: Hipótesis]**
- Arreglo: tomar el tamaño de `QApplication.font()` del sistema como base y añadir Preferences › "Text size" (90-150 %) que reescriba los pt del STYLE. Las filas (26 px) deben escalar con `fontMetrics`.
- Esfuerzo M · Riesgo medio.

**E-03 · P2 · Navegación inaccesible sin ratón**
- Evidencia: barra lateral y subnavegación en `NoFocus` (`main_window.py:203,260`); *tiles* y tarjetas sin foco (`syncbuttons.py`, `page_home.py:101-102`); sin Esc, Ctrl+Tab ni botones laterales del ratón. **[Verificado en código]**
- Arreglo:
  - Ctrl+Tab / Ctrl+Shift+Tab (y Ctrl+PgDn/PgUp) entre subpestañas;
  - Esc vuelve desde la hoja de ítem;
  - XButton1/2 → atrás/adelante;
  - las tarjetas como `QToolButton`;
  - los *tiles* con `Qt.TabFocus` y Space/Enter (menú con Shift+F10 o la tecla Menú);
  - restaurar el foco en la navegación con `currentRowChanged` protegido contra el salto a Home (la razón original del `NoFocus`).
- Esfuerzo M · Riesgo medio (el salto a Home ya se rompió una vez).

**E-04 · P2 · Accesibilidad: señales de solo color, información de solo *tooltip*, nombres accesibles ausentes, áreas de clic pequeñas**
- Evidencia: §1.5. **[Verificado en código]**
- Arreglo:
  - la luz con texto corto al lado ("Fresh 3 min", "Loading", "Old data") o una forma distinta por estado;
  - "Known" como "✓ Known" / "✗";
  - las filas elegidas con una columna "Picked ✓";
  - `setAccessibleName` / `Description` en la luz, los *tiles*, las tarjetas y "More";
  - InfoButton de 24-28 px;
  - mostrar la ayuda de columna con F1 sobre la cabecera, o en el panel "More".
- Esfuerzo M · Riesgo bajo.

**E-07 · P2 · Cerrar a la bandeja sin avisarlo ni configurarlo; icono de bandeja sin estado; título fijo**
- Evidencia: `main_window.py:895-900`, `app.py:604,615-616`, `main_window.py:102`. **[Verificado en código]**
- Arreglo:
  - aviso la primera vez ("Still running in the tray — downloads continue. Quit from the tray menu");
  - Preferences: "Closing the window: Keep running in tray / Quit";
  - título dinámico con contadores y edad de los datos;
  - icono de bandeja con un punto de estado.
- Esfuerzo S · Riesgo bajo.

**E-08 · P2 · Ctrl+Q y "Quit" salen al momento aunque haya tareas en marcha**
- Evidencia: `main_window.py:366`, `app.py:551-559`; `stop_background` mata los procesos y los hilos *daemon* (Move data, Clear, Unify). **[Verificado en código / consecuencias para los datos: Hipótesis; las operaciones usan copias de seguridad o transacciones]**
- Arreglo: si `shared.tasks` no está vacío o hay una descarga en curso, preguntar "Quit and stop: Moving the data (42 %)? — Keep running / Quit anyway".
- Esfuerzo S · Riesgo bajo.

**E-09 · P2 · Al pulsar cualquier notificación de la bandeja se abre Watchlist**
- Evidencia: `app.py:656` frente a los mensajes de flips (`:632`) y escaneos (`:394`). **[Verificado en código]**
- Arreglo: recordar el tipo de la última notificación y llevar a Buy › Flips, Watchlist o In-game scans según corresponda.
- Esfuerzo S · Riesgo bajo.

### Causa D — Configuración y diagnóstico de herramienta interna

**E-15 · P1 · 351 ajustes en 13 pestañas; los de desarrollador, experimento y diagnóstico están al mismo nivel que la estrategia**
- Evidencia: §2.1 (301 `tuning.PARAMS`: own 55, work 29, A/B, Hazard, Backtest…). **[Verificado en código]**
- Impacto: el jugador experimentado no encuentra los 6-8 ajustes que mueven su oro; si cambia un parámetro interno, degrada las recomendaciones sin entender el efecto.
- Arreglo: los niveles de §2.2. "Developer tools" oculto; cada `Param` con un nivel (`level=`) y el texto "Effect on your gold".
- Esfuerzo M · Riesgo bajo (solo presentación).

**E-16 · P1 · Save settings no muestra qué cambia ni sus consecuencias; `only_my_house` borra datos y está activo por defecto**
- Evidencia: `page_settings.py:1087-1109` (sin diff); `page_settings.py:257-259`, `config.py:82`, `app.py:707-717`. **[Verificado en código]**
- Arreglo: diálogo de guardado con la lista de cambios (antes → después), marcando los que "move prices", "delete data at next start" o "need /reload in game"; botón "Save 4 changes". Con Risk preset, mostrar `riskpreset.table()`.
- Esfuerzo M · Riesgo bajo.

**E-17 · P2 · Persistencia mezclada en la misma pantalla: unos ajustes se guardan al momento y otros con Save**
- Evidencia: en Simple, Budget, Theme y Names se guardan al instante y el resto con Save (`settings_simple.py:1-8,39-43`); en Window, el tema y el mercado se aplican al momento (`page_settings.py:282-302`). **[Verificado en código]**
- Arreglo: las preferencias (inmediatas) en su propia sección con la nota "applies at once"; el Budget fuera de Settings (ya está en Flips) o guardado con Save.
- Esfuerzo S · Riesgo bajo.

**E-18 · P2 · Validation Center y Sync & health exponen el proceso interno de QA y del PO en la app del jugador**
- Evidencia: `page_validation.py:22-59,245-256` ("Record acceptance", "Product Owner", "Claude never records a review…"); `synchealth.py:1-30` (etapas UX-21, *receipts*, *evidence*). **[Verificado en código]**
- Impacto: confusión y desconfianza ("¿la app no está terminada?"); ruido en Data & health.
- Arreglo: moverlo a "Developer tools" (oculto) y crear un "Sync" para el jugador (E-11). Cuestiono la decisión previa de ponerlo en la navegación del producto.
- Esfuerzo S · Riesgo bajo.

**E-19 · P3 · Nombres y solapes en Data & health**
- Evidencia: "Database" frente a "Maintenance" (`page_tools.py:33`); downloads en 3 páginas; "Compute readiness" en dos sitios; el *profiling* en Log. **[Verificado en código]**
- Arreglo: §2.3.
- Esfuerzo S · Riesgo bajo.

### Causa E — Protección desigual de acciones

**E-20 · P2 · Confirmaciones incoherentes y genéricas**
- Evidencia: §2.4. Sell queue Clear, craft list Clear, Delete purchase, Buy list "Remove selected", la instalación de addons (incluido el clic en el *tile*) y Today "Add the Sell rows" no confirman; Buy list Clear y "Remove not for sale" sí. Todo usa Yes/No; Import settings no tiene botón por defecto. **[Verificado en código]**
- Arreglo: una política única:
  - acciones que salen al juego o borran registros económicos → diálogo con la lista y un botón con nombre de acción, o un *toast* de deshacer (preferible para quitar elementos);
  - instalar addons → confirmar con versión de→a;
  - Clear database → ofrecer "Back up first".
- Esfuerzo M · Riesgo bajo.

**E-21 · P1 · Today "Add the Sell rows to the sell queue" incluye filas de recolocación con subastas activas, sin confirmar** (= ALERTA-4)
- Esfuerzo S · Riesgo bajo.

### Otros

**E-22 · P2 · Instalar o actualizar addons exige un token de GitHub**
- Evidencia: `main_window.py:776-783`, `settings_simple.py:94-96`. **[Verificado en código]**
- Impacto: un primer instalador no puede actualizar con un clic; el *tile* lateral lleva a Settings sin explicar por qué.
- Arreglo (parte de la app): mensaje explícito "Addon updates need a GitHub token (why, how to get one)" en el *tile* y en Simple; si el repositorio pasa a ser público, quitar el requisito.
- Esfuerzo S · Riesgo bajo.

**E-23 · P3 · Detalles visuales**
- La tarjeta "In game" muestra solo HH:MM (`page_home.py:246`, `[-5:]`), aunque el escaneo sea de ayer.
- Color fijo `#d9822b` (`page_home.py:185`).
- `15px` en `item_analysis.py:40`.
- El historial no recuerda el ítem (§4.4).
- Los *splitters* no se guardan (`prefs["splitters"]` sin usar).

**[Verificado en código]** Esfuerzo S · Riesgo bajo.

**E-24 · P3 · Micro-tirones posibles por lecturas en el hilo de UI**
- Evidencia: §1.6. **[Hipótesis]**
- Arreglo: pasar `refresh_status`, la búsqueda y `SellQueuePage.refresh` a `background(pool=True)`.
- Esfuerzo S · Riesgo bajo.

---

## 6. Posibles problemas económicos (fuera de alcance; se anotan con evidencia)
- **Precio congelado de la cola por encima del suelo de crafteo y del Wait en vivo** (E-10): el mecanismo está en el addon (`UI.lua:1809-1811`) y lo alimenta la app.
- **Recolocar sin cancelar**: Today mete "Repost lower" con `units=None` (todo lo que se tiene) y la cola no cancela la subasta existente (`page_home.py:159-165`, `Queue.lua`).
- **`only_my_house=True` por defecto** borra los datos de las otras casas de la facción en el siguiente arranque (tras una copia de seguridad, `app.py:707-717`). Si la casa propia se detecta mal (automática, por emparejamiento con escaneos), se borra la casa equivocada. No verifiqué la robustez de `homehouse.keep_only_yours`. **[Hipótesis]**

---

## 7. Prioridad sugerida (de la parte E)
1. E-10, E-13, E-14, E-21 (cola y listas: S cada uno, alto valor, bajo riesgo).
2. E-05 (pérdida de cambios en Settings) y E-06 (selección).
3. E-11 ("Game loaded" en Today) y E-16 (diff al guardar).
4. E-01 (layout a 125-150 %, después de tener capturas reales) y E-03 (teclado).
5. E-15, E-18 (niveles y Developer tools), E-07, E-08, E-09, E-20.
6. El resto.

## 8. Limitaciones de esta revisión
- Sin capturas y sin ejecutar la interfaz: los tamaños son estimaciones y el comportamiento al hacer *scroll* tras un reset es hipótesis.
- No medí el contraste ni probé un lector de pantalla.
- No probé WoW en pantalla completa ni el Focus Assist de Windows.
- Leí el addon solo donde hacía falta para el recorrido de punta a punta (`Queue.lua`, `UI.lua:1795-1830`, `Core.lua:52,116`).
