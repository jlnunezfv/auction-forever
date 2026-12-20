# 08. Escritorio y accesibilidad

**Estado:** propuesta del 20-12-2026. Auditoría sobre `main` `e010d83` (app 2.0.572). Sin cambios de código.
**Fuentes:** [especialistas/E_DESKTOP.md](especialistas/E_DESKTOP.md) §1 y §4 (E-01…E-09, E-23, E-24), [especialistas/C_VISUAL.md](especialistas/C_VISUAL.md) §4 (contraste, tipografía, densidad), las capturas de [capturas/actual/](capturas/actual/) y el backlog [14_BACKLOG_UX.md](14_BACKLOG_UX.md).
**Etiquetas:** [Código] (`fichero:línea`, rutas relativas a `downloader/auction_forever/gui/`), [Captura], [Especialista X], [Hipótesis]. Los anchos y altos que no salen de una captura son **estimaciones** hechas desde el código.

---

## 0. Qué se ha capturado y qué no

Esta sección condiciona todo el documento.

| Condición | ¿Capturada? | Cómo |
|---|---|---|
| 1920×1080, tema oscuro y claro | **Sí** | Capturas reales de `main` `e010d83`, base de datos **ficticia**, Linux *offscreen* con **fuentes de Linux** ([1920-oscuro](capturas/actual/1920-oscuro/), [1920-claro](capturas/actual/1920-claro/)) |
| 1366×768 al 100 % | **Pedida, pero no obtenida**: la ventana salió más grande | [1366/](capturas/actual/1366/): 1413×891 (Today), 1413×925 (Flips, My auctions, Profit), 1484×925 (Settings, ficha de ítem) |
| 1366×768 al 125 % (1093×614 lógicos) | **Pedida, no obtenida**: misma ventana de ≈1413×891 | Hecho de captura 1 del brief común |
| Vista Pro | Sí, 4 pantallas | [pro/](capturas/actual/pro/) |
| **2560×1440 y 4K (3840×2160)** | **No** | Solo inferido desde el código |
| **Windows real** (escalado 100–200 %, ClearType, Segoe UI, barra de tareas, Focus Assist, pantalla completa de WoW) | **No** | Solo inferido; las métricas de fuente de Windows pueden mover los tamaños unos píxeles |
| Lector de pantalla (NVDA, Narrator) | **No** | Inferido de `setAccessibleName` en el código |
| Contraste | **Calculado** desde los colores de `theme.py`, no medido en pantalla | C §4.1 |

**Consecuencia:** todo lo que se dice sobre 2560, 4K, Windows y lectores de pantalla es [Hipótesis] basada en el código, y queda como **pendiente de una campaña de capturas en Windows** (§9).

---

## 1. Resumen

1. **La ventana no cabe en 1366×768**: su tamaño mínimo efectivo es ≈1413×891 y algunas páginas fuerzan 1484×925. [Captura]
2. La **subnavegación se recorta incluso a 1920** ("Watch◂▸", "Datab◂▸") y "Sync & health" se dibuja "Sync _health". [Captura]
3. **Sin ratón no se llega** a la barra lateral ni a las subpáginas (`NoFocus`); no hay Esc, Ctrl+Tab ni botones laterales del ratón. [Código]
4. El **refresco automático** borra la selección de las tablas y los cambios sin guardar de Settings. [Código]
5. Un **modo compacto "while playing" no está justificado**; se cubre mejor con título de ventana, bandeja y una notificación de "/reload". [Especialista E §1.8]

---

## 2. Resoluciones y escalado

### 2.1 Lo observado

| Observación | Evidencia |
|---|---|
| Pedidas 1366×768 y 1093×614, las capturas salen de 1413–1484 × 891–925: el contenido impone un tamaño mínimo mayor que la pantalla | [Captura] [1366/today_today](capturas/actual/1366/today_today.webp) (1413×891), [1366/settings_settings](capturas/actual/1366/settings_settings.webp) (1484×925), [1366/item_earthroot_0_sell](capturas/actual/1366/item_earthroot_0_sell.webp) (1484×925) |
| En Flips a ≈1413 px la tabla ya necesita *scroll* horizontal y la cabecera "Bought at resale" queda cortada ("Bought at re") | [Captura] [1366/buy_flips](capturas/actual/1366/buy_flips.webp) |
| Settings fuerza el ancho por su cabecera de 7 botones | [Captura] [1366/settings_settings](capturas/actual/1366/settings_settings.webp); [Código] `page_settings.py:71-75` |
| Subnavegación recortada a 1920 | [Captura] [1920-claro/buy_crafting](capturas/actual/1920-claro/buy_crafting.webp), [1920-claro/data_validation](capturas/actual/1920-claro/data_validation.webp) |
| La ventana inicial es `resize(1400, 860)`, mayor que 1366×768 | [Código] `main_window.py:103` |

Los valores son con fuentes de Linux; en Windows pueden variar unos píxeles, pero no lo bastante para caber en 1093×614. [Hipótesis]

### 2.2 Matriz de escalado (área lógica; inferido)

| Pantalla y escala | Área lógica | Alto útil (≈40 px de barra de tareas) | ¿Cabe el mínimo actual (≈1413×891)? | Riesgo principal |
|---|---|---|---|---|
| 1366×768 · 100 % | 1366×768 | ≈728 | **No** (ni ancho ni alto) | Ventana fuera de pantalla |
| 1366×768 · 125 % | 1093×614 | ≈574 | **No** | Barra lateral oculta destinos APP tras un *scroll* de 8 px (E §1.1) |
| 1366×768 · 150 % | 911×512 | ≈472 | **No** | Inutilizable |
| 1920×1080 · 100 % | 1920×1080 | ≈1040 | Sí | Tablas anchas (C-04) |
| 1920×1080 · 125 % | 1536×864 | ≈824 | **Ancho sí, alto no** | Recorte vertical [Hipótesis] |
| 1920×1080 · 150 % | 1280×720 | ≈680 | **No** | Escenario habitual de portátil [Hipótesis] |
| 1920×1080 · 200 % | 960×540 | ≈500 | **No** | |
| 2560×1440 · 100 % | 2560×1440 | ≈1400 | Sí | Texto de 10 pt pequeño a distancia; tablas estiradas con columna Why muy ancha [Hipótesis] |
| 2560×1440 · 150 % | 1707×960 | ≈920 | Sí (justo) | |
| 3840×2160 · 150 % | 2560×1440 | ≈1400 | Sí | Iconos-glifo del sidebar a escala fraccionaria [Hipótesis] |
| 3840×2160 · 200 % | 1920×1080 | ≈1040 | Sí | Igual que 1920 al 100 % |

Notas de código: no hay política de redondeo High-DPI ni variables `QT_*` (Qt 6 usa *PassThrough*), así que a 125 % y 150 % pueden aparecer líneas de 1 px borrosas [Hipótesis, E §1.1]; casi todo está en pt (`theme.py:83`), lo que escala bien con el DPI, salvo `15px` en `item_analysis.py:40` y el color fijo `#d9822b` en `page_home.py:185`. [Código]

### 2.3 Propuesta (UX-016)

| Medida | Efecto | Origen |
|---|---|---|
| **Mínimo 1280×720** como requisito de aceptación; ventana inicial al 90 % del área disponible | Cabe en 1366×768 al 100 % y en 1920×1080 al 150 % | C §5.3, UX-016 |
| Tarjetas grandes → **franja de KPIs** de una línea (28–32 px) | Libera ≈50 px por página | C §5.4, C-12 |
| Barra lateral **plegable a un carril de iconos** (≈48–56 px) por debajo de 1440 px; *tiles* de sincronización plegados en la barra superior | Libera ≈150 px de ancho y ≈220 px de alto | E-01, UX-016 |
| Acciones secundarias de cabecera en un menú `⋯` (Settings, ficha) | Quita el mínimo de ≈900 px de la cabecera de Settings | E-01 |
| Subnavegación sin expansión fija y con texto completo; "&&" en los rótulos | Arregla "Watch◂▸" y "Sync _health" | UX-016, UX-032 |
| Filas de 24 px y densidad "Compact" opcional (22 px) | +2–3 filas visibles | C §5.3 |
| Primera columna fija (Decision + Item) en tablas anchas | No se pierde el ítem al desplazarse | C-04, UX-024 |
| Guardar el tamaño de los *splitters* (la clave `prefs["splitters"]` existe sin uso) | El reparto Flips / Picks sobrevive | E §1.1 |

**Criterio de aceptación:** capturas en Windows a 1366×768 (100 % y 125 %), 1920×1080 (100 % y 150 %) y 2560×1440 (100 %) sin *scroll* horizontal en Today ni en la vista Simple de Flips, con los 8 destinos visibles.

---

## 3. Teclado y foco

| Hoy | Problema | Propuesta | Backlog |
|---|---|---|---|
| Ctrl+1…8, Ctrl+F, F5, Ctrl+D, Ctrl+E, Alt+Left, Ctrl+L, F1, Ctrl+Q (`main_window.py:355-368`) [Código] | F1 abre atajos, no ayuda; Ctrl+L (tema) es poco útil como atajo global | F1 = ayuda de la página; atajos en Help › Shortcuts | UX-028 |
| Barra lateral y subnav en `Qt.NoFocus` (`main_window.py:200-203, 260`) [Código] | Sin ratón no se llega a Sell › Sell queue ni a Buy › Watchlist | Foco navegable, con la protección contra el salto a Home que motivó el `NoFocus` | UX-029 |
| No hay Ctrl+Tab, Esc ni XButton1/2 [Código: sin `eventFilter`] | Los jugadores con ratón de muchos botones no tienen "atrás" | Ctrl+Tab / Ctrl+Shift+Tab entre subpestañas; Esc vuelve de la ficha; XButton1/2 = atrás/adelante | UX-027, UX-029 |
| *Tiles* y tarjetas como `QFrame` con `mousePressEvent` (`syncbuttons.py:96-108`, `page_home.py:101-102`) | Sin foco; responden a cualquier botón, incluido el derecho | `QToolButton` con foco, Enter/Espacio y Shift+F10 para el menú | UX-029 |
| **Ctrl+Q sale sin confirmar** (`app.py:551-559`) | Mata descargas, Move data, Clear o Unify en curso | Confirmar si hay tareas (doc 07 §5.2) | UX-018 |
| Ctrl+E exporta `main_table()` | No la tabla con foco | Exportar la tabla con foco | UX-043 |
| `setTabOrder` no se usa | El orden depende del orden de creación | Revisar en las cabeceras con más botones | UX-029 |
| Enter en una fila abre la ficha (`widgets.py:609-613`) | — | **Conservar** | — |

Foco visible: los botones no definen `:focus` hoy; la propuesta es un anillo de 2 px `--accent` en todo control enfocable (C §5.4, [10_SISTEMA_VISUAL.md](10_SISTEMA_VISUAL.md)).

---

## 4. Lectores de pantalla y señales no visuales

No se ha probado ningún lector de pantalla. Lo que sigue es lo que el código permite prever. [Hipótesis sobre el efecto; Código sobre la causa]

| Elemento | Hoy | Efecto probable | Propuesta |
|---|---|---|---|
| Nombres accesibles | `setAccessibleName` aparece 2 veces en todo `gui/` (`settings_pricing.py:58,87`) | La luz de datos, los *tiles*, las tarjetas y "More ▸" se anuncian sin nombre | `setAccessibleName` / `Description` en todos los controles sin texto |
| Luz de frescura | `QLabel` 14×14 de color, texto solo en *tooltip* (`page.py:44-47`) | Información solo por color | Palabra al lado: "Fresh 3 min", "Updating", "Old data" |
| Columna "Known" | `●` verde o rojo (`widgets.py:112-113`) | Solo color | "✓ Known" / "✗" |
| Filas elegidas por el Budget picker | Fondo `pick_bg` | Solo color | Columna "Picked ✓" |
| Ayuda de columnas, estados de *tiles*, "/reload" | Solo en *tooltip* | Inalcanzable con teclado | Panel "More ▸" (ya existe en `page.py:60-86`) y F1 sobre la cabecera |
| Decision | Icono **y** verbo (`widgets.py:40-54`) | Bien | **Conservar**; exportar sin icono |
| Áreas de clic | InfoButton 20×20, luz 14×14, punto 9×9 | Pequeñas | ≥ 24×24 px |
| Tamaño de texto | `QWidget { font-size: 10pt; }` pisa la fuente del sistema | "Make text bigger" de Windows probablemente no surte efecto | Base desde `QApplication.font()` + Preferences › "Text size" (90–150 %) y Ctrl+= / Ctrl+− |
| Contraste (tema claro) | Selección y botón primario 2,76:1; acento como texto 2,53:1; bordes de campos 1,37:1 [calculado, C §4.1] | Falla WCAG AA y 1.4.11 | Tokens de [10_SISTEMA_VISUAL.md](10_SISTEMA_VISUAL.md) (UX-030) |
| Color con varios significados | El naranja tiene ≈6 significados (C-09) | Confusión; deuteranopía | Semántica única + glifo (UX-031) |

---

## 5. Tareas largas

| Aspecto | Hoy | Valoración |
|---|---|---|
| Lecturas de página | En hilos con *token* por canal (`page.py:91-123`) | **Bien; conservar** |
| Descarga, estadísticas, importación | Procesos separados (`app.py:64-72`) | **Bien** |
| Progreso | Barra de 160 px con tiempo transcurrido en la barra de estado (`main_window.py:575-601`) y *heartbeat* en el Log | **Bien** |
| Carga | Texto "Loading…" junto al título, sin capa que bloquee | **Bien** |
| Lecturas en el hilo de UI | `refresh_status` cada 30 s (5 consultas), Sell queue, búsqueda por pulsación, pie de Today cada 15 s | Posibles micro-tirones [Hipótesis; no medidos] (UX-043) |
| Salir durante una tarea | Ctrl+Q sin aviso | Ver §3 |
| Errores de tarea | Texto de excepción Python en la barra de estado: "Analysing my auctions failed: unsupported operand type(s) for /: 'NoneType' and 'int'" | [Captura, p. ej. [settings_advanced](capturas/actual/1920-oscuro/settings_advanced.webp)]. Probablemente por los datos ficticios incompletos; causa no diagnosticada. Propuesta: `Could not analyse your auctions. [Open log]` (UX-026) |

---

## 6. Refresco automático y pérdida de estado

Disparadores de `data_changed`: descarga con datos nuevos (cada 15 min por defecto), fin de estadísticas, escaneos nuevos (comprobación cada 5 min), cambio de tema, F5. [Código `config.py:57`, `app.py:280, 387-388, 618-619`]

| Qué se conserva | Qué se pierde |
|---|---|
| Orden de columnas elegido (`widgets.py:243-248`) | **Selección** en Today, Flips, Picks, My auctions, Portfolio, Sell queue, Watchlist (solo 6 tablas pasan `keep=`) |
| Anchos, columnas ocultas | **Cambios sin guardar de Settings**, también cuando termina una copia de seguridad con Settings oculta (`app.py:426-427`) |
| Geometría de la ventana (al cerrar) | Posición de *scroll* [Hipótesis]; tamaño de *splitters*; pestaña e ítem en el historial |

Riesgo: el jugador revisa las filas de Picks para "Add selected to the buy list", llega una descarga y la selección desaparece, o "Add all" añade una lista distinta de la que revisó. [Especialista E E-06]

Propuesta (UX-015): `keep` por clave de fila en todas las tablas con acciones; aviso discreto `Updated 14:05 — 3 rows changed` en la cabecera de la tabla en lugar de saltar; no refrescar campos de Settings con cambios; opción "Pause auto-refresh while this page is open" en páginas de revisión.

---

## 7. Bandeja, título y Alt+Tab con WoW

| Hoy [Código] | Propuesta | Backlog |
|---|---|---|
| Cerrar la ventana la oculta en la bandeja sin aviso (`main_window.py:897-900`) | Primera vez: `Still running in the tray — downloads continue. Quit from the tray menu.`; Preferences › "Closing the window" | UX-035 |
| Título fijo "Auction Forever {version}" | `AF · 2 to fix · data 12 min · /reload pending` | UX-035 |
| Icono de bandeja fijo | Punto de estado (dato viejo, descarga, /reload pendiente) | UX-035 |
| Cualquier notificación abre Watchlist (`app.py:656`) | Flips → Buy › Flips; alertas → Watchlist; escaneos → In-game scans | UX-012 |
| El menú de bandeja no tiene "Write to Data.lua now" ni "Open Today" | Añadirlos | UX-008 |

---

## 8. ¿Un modo compacto "while playing"?

**Veredicto: no construirlo ahora.** [Especialista E §1.8; 12_ALTERNATIVAS, alternativa C rechazada]

Qué necesita el jugador en el bucle "jugar → Alt+Tab → mirar → volver": (1) ¿hay precios nuevos sin cargar?, (2) ¿se importó mi último /reload?, (3) ¿cuántas cosas hay que arreglar o comprar?, (4) ¿son viejos los datos?

| Argumento | En contra de una mini-ventana |
|---|---|
| Visibilidad | Con WoW en pantalla completa exclusiva no se ve; solo sirve en ventana o sin bordes [Hipótesis sobre el uso real] |
| Foco | Puede robar el clic al juego si no usa `Qt.WindowDoesNotAcceptFocus` |
| Duplicación | Price Broker y Scanner ya son la superficie de trabajo dentro del juego (precios, cola, lista de compra) |
| Coste | Esfuerzo M, DPI por monitor, posición por pantalla, cierre con la bandeja |

Las cuatro preguntas se responden con menos: **título de ventana dinámico** (visible en Alt+Tab), **icono de bandeja con estado**, **una notificación** `New prices ready — type /reload in the game` cuando hay un Data.lua más nuevo que el cargado, y la **barra de contexto de tres señales** de [09_APP_ADDONS.md](09_APP_ADDONS.md) §4. Reconsiderar solo si las pruebas con jugadores muestran que juegan en ventana sin bordes con un segundo monitor.

---

## 9. Pendiente: campaña de verificación en Windows

1. Capturas en Windows 10/11 con Segoe UI: 1366×768 (100/125 %), 1920×1080 (100/125/150/200 %), 2560×1440 (100/150 %), 3840×2160 (150/200 %), temas claro y oscuro.
2. Un monitor de 100 % y otro de 150 %: mover la ventana entre ellos.
3. Recorrido completo solo con teclado (J02, J06, J12) tras UX-029.
4. NVDA y Narrator en Today, Flips y Settings.
5. Contraste medido con herramienta sobre las capturas claras.
6. WoW en pantalla completa y en ventana sin bordes: notificaciones y Focus Assist.
7. Medir los tirones del hilo de UI con una base de datos grande (UX-043).

## 10. Trazabilidad

| Tema | Origen | Backlog |
|---|---|---|
| Tamaño mínimo y 1366 | E-01, C-12, C-04 | UX-016, UX-024 |
| Texto y zoom | E-02 | UX-029 |
| Teclado y foco | E-03, A-08 | UX-029, UX-027 |
| Lector de pantalla, color | E-04, C-09 | UX-029, UX-031 |
| Contraste del tema claro | C-08 | UX-030 |
| Refresco y estado | E-05, E-06, B-10 | UX-015 |
| Bandeja y título | E-07, E-09 | UX-035, UX-012 |
| Salir con tareas | E-08 | UX-018 |
| Errores crudos | B, captura | UX-026 |
| Rendimiento percibido | E-24 | UX-043 |
