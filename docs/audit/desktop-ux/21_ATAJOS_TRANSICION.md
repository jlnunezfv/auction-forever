# 21. Atajos de teclado: inventario, mapa nuevo y transición

**Fecha:** 20-12-2026. **Alcance:** solo diseño. No se ha modificado la app.
**Decisión que aplica:** UX-PO-03: "Acepto los nuevos atajos propuestos y Help mediante F1. Investiga una transición que minimice la pérdida de hábitos existentes. Valora ofrecer temporalmente Classic shortcuts y New shortcuts. No introduzcas complejidad innecesaria."
**Fuentes:** `origin/main` en `e010d83` (merge de PR #148); auditoría `docs/audit/desktop-ux/` 08 §3, 12, 14 (UX-027/028/029/043/044), 15 (Transición); prototipo v2 (`assets/ui-core.js:46-49`, `assets/screens-c.js:68-79, 32-35, 105-111`, `assets/app.js:107-115`).

---

## 1. Inventario de los atajos actuales

Búsqueda `QShortcut|QKeySequence|setShortcut` en `downloader/auction_forever/gui`: **una sola llamada** registra todos los atajos globales. No hay `setShortcut` en ningún botón ni menú, ni aceleradores `&` en etiquetas.

| Atajo | Acción | Registro (file:line) | Destino o función |
|---|---|---|---|
| Ctrl+F | Foco en la búsqueda y selección del texto | `gui/main_window.py:359` | `self.search` (`main_window.py:316-326`) |
| F5 | Leer los datos de nuevo | `gui/main_window.py:360` | `refresh_all` (`main_window.py:535`) |
| Ctrl+D | Descargar ahora | `gui/main_window.py:361` | `_download_clicked` (`main_window.py:843`) |
| Ctrl+E | Exportar la tabla de la página | `gui/main_window.py:362` | `export_current` (`main_window.py:538`); exporta `main_table()`, no la tabla con foco (08 §3, UX-043) |
| Alt+Left | Atrás | `gui/main_window.py:363` | `back` (`main_window.py:486`); historial de 30 (`main_window.py:446-448`) |
| Ctrl+L | Tema claro / oscuro | `gui/main_window.py:364` | acción `toggle_theme` |
| F1 | Lista de atajos (cuadro de mensaje) | `gui/main_window.py:365` | `show_shortcuts` (`main_window.py:543-545`), `QMessageBox` con `SHORTCUTS` |
| Ctrl+Q | Salir | `gui/main_window.py:366` | acción `quit`; **sale sin confirmar** con tareas en curso (`app.py:551-559`, UX-018) |
| Ctrl+1 … Ctrl+8 | Destinos de la barra lateral, en orden | `gui/main_window.py:367-368` | bucle sobre `ALL_DESTINATIONS` (`main_window.py:76`); abre la última subpágina visitada (`last_sub`) |

Los Ctrl+n **no están escritos a mano**: salen de la posición en `ALL_DESTINATIONS = DESTINATIONS + FOOTER` (`main_window.py:44-76`). Hoy:

| Tecla | Destino actual (`main_window.py:44-75`) |
|---|---|
| Ctrl+1 | Today |
| Ctrl+2 | Sell (My auctions · In your bags · Sell queue) |
| Ctrl+3 | Buy (Flips · Buy list · Crafting · Crafting Shuffle · Watchlist) |
| Ctrl+4 | Results (Profit · Gold · My flips · App accuracy) |
| Ctrl+5 | Explore (Market · Auction browser) |
| Ctrl+6 | Data & health |
| Ctrl+7 | Settings |
| Ctrl+8 | Help (Formulas & methodology) |

**Otros comportamientos de teclado** (no son `QShortcut`):

| Tecla | Dónde | file:line |
|---|---|---|
| Enter / Return en una fila | Abre la ficha del ítem | `gui/widgets.py:609-613` (se conserva, 08 §3) |
| Enter en la búsqueda | Abre el ítem elegido | `gui/main_window.py:325` (`returnPressed`) |

**Texto visible de los atajos:** la tabla `SHORTCUTS` está en `gui/page_settings.py:30-40` y se muestra en Settings (`page_settings.py:311-312`, fila "Shortcuts") y en F1 (`main_window.py:543-545`). Es una **segunda fuente** escrita a mano, distinta del registro de `main_window.py:355-368`: ya hoy dice "Ctrl+1 ... Ctrl+8" fijo, aunque el número de destinos salga de una tupla.

**Lo que falta** (08 §3): Esc, Ctrl+Tab / Ctrl+Shift+Tab, Alt+Right, botones laterales del ratón (XButton1/2), foco en la barra lateral y la subnavegación (`NoFocus` en `main_window.py:200-203, 260`), Ctrl+= / Ctrl+−.

No hay tests de atajos: `downloader/tests/test_gui.py` no menciona `F1`, `Ctrl+` ni `shortcut`.

---

## 2. Mapa nuevo (aceptado en UX-PO-03)

Arquitectura objetivo UX-PO-01: Today · Sell · Buy · Craft · Results · Market · Data · Settings · Help (· Lab solo con Developer tools).

| Acción | Classic (hoy) | New | ¿Cambia? |
|---|---|---|---|
| Today | Ctrl+1 | Ctrl+1 | no |
| Sell | Ctrl+2 | Ctrl+2 | no |
| Buy | Ctrl+3 | Ctrl+3 | no |
| Craft (antes dentro de Buy) | — | **Ctrl+4** | nuevo |
| Results | Ctrl+4 | **Ctrl+5** | sí |
| Market (antes Explore; incluye Watchlist) | Ctrl+5 | **Ctrl+6** | sí |
| Data (antes Data & health) | Ctrl+6 | **Ctrl+7** | sí |
| Settings | Ctrl+7 | **Ctrl+8** | sí |
| Help (ayuda de la página actual) | Ctrl+8 | **F1** | sí |
| Lista de atajos | F1 | **Ctrl+/** y Help › Shortcuts | sí |
| Buscar ítems (y más tarde páginas, ajustes, acciones) | Ctrl+F | Ctrl+F y **Ctrl+K** | se añade |
| Atrás / Adelante | Alt+Left | Alt+Left / **Alt+Right**, XButton1/2 | se añade |
| Volver de la ficha, cerrar diálogo o panel | — | **Esc** | se añade |
| Subpestaña siguiente / anterior | — | **Ctrl+Tab / Ctrl+Shift+Tab** | se añade |
| Tamaño de texto | — | **Ctrl+= / Ctrl+− / Ctrl+0** | se añade |
| F5, Ctrl+D, Ctrl+E, Ctrl+L, Ctrl+Q | iguales | iguales | no (Ctrl+Q confirma si hay tareas, UX-018) |
| Lab (solo Developer tools) | — | sin atajo | — |

**F1 contextual:** abre Help en la sección de la página actual (en el prototipo, `HELP_FOR` de `assets/app.js:107`: Today → Getting started, Sell/Buy/Settings → Formulas, Results → Glossary, Data → Game and app workflow). En la app real conviene que cada página declare su ancla de ayuda (atributo `help_anchor` de `Page`) en lugar de una tabla aparte. Sin ancla → Help › Getting started.

Cambian **5 teclas de destino** (Ctrl+4…Ctrl+8) y **F1**. Las tres primeras (Ctrl+1…3), que son las más usadas en el día a día, no cambian.

---

## 3. Conflictos

| # | Conflicto | Tipo | Resolución |
|---|---|---|---|
| C1 | **Ctrl+4…Ctrl+8 se reutilizan con otro destino.** Ctrl+4 era Results y pasa a Craft; Ctrl+8 era Help y pasa a Settings | Hábito (el más importante) | La misma tecla no puede tener dos significados a la vez: descarta "dual bindings" para estas teclas (§4). Se trata con aviso tras la pulsación y modo Classic temporal |
| C2 | **F1 cambia de significado** (lista de atajos → Help) | Hábito, de bajo coste | La lista de atajos queda a un clic dentro de Help (Help › Shortcuts) y en Ctrl+/. El que pulse F1 por costumbre llega a Help y ve la entrada "Shortcuts" |
| C3 | Ctrl+n se calcula por posición en `ALL_DESTINATIONS` (`main_window.py:367-368`). Con 9 destinos Help recibiría **Ctrl+9**, y Lab, si existe, Ctrl+10 (secuencia inválida) | Técnico | Sustituir el bucle por una tabla explícita `SHORTCUT_MAP` por esquema; Help y Lab sin Ctrl+n |
| C4 | Dos fuentes de verdad: registro (`main_window.py:355-368`) y texto (`page_settings.py:30-40`) | Técnico | Una sola tabla de la que salen el registro, Help › Shortcuts, la fila de Settings y el aviso "What moved". Test de que coinciden (§7) |
| C5 | Ctrl+K: en Qt, `QLineEdit` la interpreta como "borrar hasta fin de línea" en los esquemas X11/macOS, no en Windows | Técnico menor | En Windows no choca. Ctrl+F sigue funcionando. Si alguna vez hay build Linux, Ctrl+K con foco en un campo de texto debe probarse |
| C6 | Ctrl+Tab dentro de un `QTabWidget` con foco ya cambia sus pestañas internas | Técnico menor | Contexto: Ctrl+Tab cambia la subnavegación del destino salvo cuando el foco está dentro de un `QTabWidget` interno, que conserva su comportamiento nativo |
| C7 | Esc: los diálogos ya se cierran con Esc; en la ventana no hace nada | Ninguno | Esc = cerrar panel de detalle → volver de la ficha → nada. Nunca cancela una tarea en curso |
| C8 | Ctrl+Q sale sin confirmar (`app.py:551-559`) | Seguridad | Fuera del cambio de mapa, pero se corrige en el mismo PR (UX-018): confirmar solo si hay tareas |
| C9 | El prototipo v2 propone un *toast* "cuando se usa un atajo clásico que cambió" (`screens-c.js:34, 77`) | Diseño | En modo New no se puede saber que la persona quería el destino clásico: Ctrl+4 es una tecla válida (Craft). El aviso debe redactarse **después** de la navegación y con enlace al destino antiguo (§5) |
| C10 | Prototipo: en modo Classic, F1 sigue abriendo la lista de atajos (`app.js:113`) | Diseño | Recomiendo F1 = Help en los dos modos (§5). Reduce los modos a una sola diferencia |

No se han encontrado choques con atajos estándar de Windows ni de Qt en Ctrl+1…8, F1, Ctrl+/, Alt+Right ni Ctrl+=/−/0.

---

## 4. Opciones de transición

| | A. Selector Classic / New durante N versiones | B. *Dual bindings* (las dos teclas a la vez) | C. Solo aviso único "What moved" (+ aviso tras la pulsación) |
|---|---|---|---|
| Qué es | Preferencia `shortcut_scheme` = `classic` / `new`. Classic conserva los números antiguos en la arquitectura nueva (Craft sin número) | Las teclas antiguas y las nuevas activas a la vez | Solo esquema New; una tarjeta la primera vez y, durante 14 días, un aviso al pulsar una tecla que cambió |
| ¿Viable? | Sí | **Solo para teclas que no se reutilizan**: Ctrl+F/Ctrl+K, F1→Help + Ctrl+/. **No** para Ctrl+4…8 (C1) | Sí |
| Pérdida de hábitos | Mínima: quien no quiere cambiar no cambia | — | Moderada durante 1–2 semanas; el aviso convierte cada error en una corrección de un clic |
| Complejidad | Baja si el esquema es solo una tabla; sube si Classic y New difieren en más cosas (F1, ayuda, textos) o si se mantiene indefinidamente | Nula donde es viable; imposible donde importa | La más baja |
| Riesgo | Dos mapas que documentar y probar; usuarios que se quedan en Classic para siempre | Confusión si se intenta para Ctrl+n | Nada de navegación es destructivo: un destino equivocado no mueve oro |

---

## 5. Recomendación (mínima complejidad)

**C como base + A acotado a las teclas de destino + B solo donde es gratis.**

1. **Esquema New por defecto para todos**, también en instalaciones existentes (el PO aceptó los atajos nuevos).
2. **Una diferencia, no dos:** `classic` y `new` difieren **solo** en Ctrl+4…Ctrl+8. F1 = Help en los dos; Ctrl+/ = lista de atajos en los dos; Ctrl+F y Ctrl+K en los dos; todos los añadidos (Esc, Alt+Right, Ctrl+Tab, Ctrl+=/−/0) en los dos. En Classic, Craft no tiene número (se llega por la barra lateral o Ctrl+K).
3. **Tarjeta "What moved" una sola vez** al abrir la versión con la arquitectura nueva (ya maquetada: `screens-c.js:105-111`). Incluye la fila "F1 = shortcuts → F1 = Help · shortcuts in Help › Shortcuts (Ctrl+/)" y dos botones: `Got it` (primario) y `Keep classic shortcuts`.
4. **Aviso tras la pulsación** en modo New, durante 14 días desde la actualización y como mucho 3 veces por tecla: al pulsar Ctrl+4…Ctrl+8, la app navega al destino nuevo y muestra un *toast* no modal de 6 s:
   `Ctrl+5 now opens Results. Market (was Explore) is Ctrl+6. [Go to Market] [Use classic shortcuts]`
   El enlace lleva al destino que esa tecla abría antes. No se muestra si la persona ya usa Classic ni después del plazo. Se descarta del todo con `Use classic shortcuts` o al cerrar la tarjeta con `Got it` y no volver a fallar.
5. **Classic es temporal:** disponible en Settings › Preferences › Keyboard y en Help › Shortcuts durante **2 versiones publicadas** (o 60 días, lo que llegue después). En la versión que lo retira, si la preferencia sigue en `classic`, se pasa a `new` con un aviso único: "Classic shortcuts are no longer available. Results is Ctrl+5, Settings is Ctrl+8, Help is F1." La release note lo anuncia una versión antes.
6. **Lo que no se hace** (complejidad innecesaria): atajos personalizables por el usuario, más de dos esquemas, *toasts* en modo Classic, un modo Classic que conserve también F1 = atajos o la arquitectura antigua.

Por qué: la pérdida de hábito real está en Ctrl+4…8, y esas teclas no admiten doble significado. Un selector de una sola tabla cubre a quien no quiera cambiar; el aviso tras la pulsación enseña el mapa nuevo a quien sí. El coste es un diccionario más y un `QSettings`/`prefs` de una clave.

### 5.1 Especificación

- `prefs.py` DEFAULTS: `"shortcut_scheme": "new"`, `"shortcut_hint_until": 0` (fecha fin del aviso; se fija al abrir por primera vez la versión nueva), `"shortcut_hint_counts": {}`, `"what_moved_seen": ""` (versión).
- Módulo `gui/shortcuts.py` con una única tabla:
  `SHORTCUT_MAP = {"classic": {"today": "Ctrl+1", "sell": "Ctrl+2", "buy": "Ctrl+3", "results": "Ctrl+4", "market": "Ctrl+5", "data": "Ctrl+6", "settings": "Ctrl+7"}, "new": {"today": "Ctrl+1", "sell": "Ctrl+2", "buy": "Ctrl+3", "craft": "Ctrl+4", "results": "Ctrl+5", "market": "Ctrl+6", "data": "Ctrl+7", "settings": "Ctrl+8"}}` y `COMMON = (("F1", "help_for_page", "Help for this page"), ("Ctrl+/", "shortcuts", "Keyboard shortcuts"), ("Ctrl+F", "search", "Search"), ("Ctrl+K", "search", "Search"), …)`. De ella salen `QShortcut`, Help › Shortcuts, la fila de Preferences y la tarjeta "What moved". `page_settings.SHORTCUTS` desaparece.
- Cambiar de esquema re-registra los `QShortcut` de destino sin reiniciar (se guardan en una lista y se borran con `setParent(None)`).
- Help › Shortcuts: tabla `Action · Classic · New · (changes)` y el selector `Classic shortcuts` / `New shortcuts` (prototipo `screens-c.js:73-79`), con la línea "Classic shortcuts are available until version X".
- Textos: "Keyboard shortcuts", "Classic shortcuts", "New shortcuts", "Keep classic shortcuts", "Got it", "Use classic shortcuts", "Go to <destino>".

---

## 6. Calendario

| Momento | Qué ocurre |
|---|---|
| Versión de la arquitectura nueva (fase B de la hoja de ruta) | New por defecto; tarjeta "What moved"; aviso tras la pulsación 14 días; Classic disponible |
| +1 versión | Release note: "Classic shortcuts will be removed in the next version" |
| +2 versiones (≥ 60 días) | Se retira Classic; migración con aviso único |

Si la arquitectura nueva se publica por fases (17_HOJA_DE_RUTA), **el mapa de teclas cambia una sola vez**, en la fase que introduce Craft y Market como destinos; las fases anteriores no tocan Ctrl+n. F1 = Help puede adelantarse a cualquier fase (es independiente) junto con Ctrl+/.

---

## 7. Pruebas

Automáticas (`downloader/tests/test_gui.py` o `test_shortcuts.py`, con `pytest-qt` como el resto de tests de GUI):

1. Cada entrada de `SHORTCUT_MAP[scheme]` y de `COMMON` tiene exactamente un `QShortcut` registrado; no hay dos `QShortcut` con la misma secuencia en un esquema.
2. Cada destino de la barra lateral, salvo Help y Lab, tiene tecla en `new`; ninguna secuencia es `Ctrl+9` o superior.
3. Help › Shortcuts, Preferences y "What moved" muestran el mismo conjunto que el registro (comparación con la tabla, no con texto fijo).
4. Cambiar a `classic` y pulsar Ctrl+4 abre Results; cambiar a `new` y pulsar Ctrl+4 abre Craft, sin reiniciar.
5. F1 abre Help en el ancla de la página actual en los dos esquemas; Ctrl+/ abre Help › Shortcuts.
6. Aviso tras la pulsación: aparece en `new` dentro del plazo, no aparece en `classic`, no aparece pasado `shortcut_hint_until`, y como mucho 3 veces por tecla.
7. Migración de retirada: `shortcut_scheme = "classic"` en una versión sin Classic → `new` y aviso único.
8. Esc no cancela tareas; Ctrl+Q con tareas en curso pide confirmación.

Manuales (prueba del PO, doc 24, recorrido R10): medir los fallos de tecla durante la primera semana con el registro de uso (doc 23: `action_id = "shortcut"` con `detail = scheme + key`, sin texto).
