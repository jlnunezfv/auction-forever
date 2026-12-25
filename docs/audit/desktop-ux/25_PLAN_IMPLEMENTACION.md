# 25. Plan de implementación de la nueva UX en la app PySide6

**Estado:** plan del 21-12-2026, versión 3 (22-12: decisiones D-01…D-13 del PO y condiciones de su asesor incorporadas, ver §12). Revisiones en [27_REVISION_PLAN.md](27_REVISION_PLAN.md). **Nada implementado.**

**Identificadores:** los PR de este plan se llaman **N-xx**, para no confundirlos con los ítems del backlog UX-0xx de [14](14_BACKLOG_UX.md). Este plan **sustituye** a las fases 1–4 de [17_HOJA_DE_RUTA.md](17_HOJA_DE_RUTA.md); la fase 0 del 17 ya está en `main` (fase 1 de integridad, #164).

**Lo que no autoriza este plan:**
- implementar en producción;
- hacer merge;
- publicar;
- tocar datos o configuración reales.

Cada PR de este plan necesita la autorización del PO para **implementarse**, y otra, sobre el SHA exacto, para **fusionarse**.

**Referencia de diseño:**
- El prototipo **v2.3.1**, aprobado por el PO el 21-12 ([maquetas/v2_3_1](maquetas/v2_3_1/ABRIR_PROTOTIPO.html)).
- Mapa de funciones: [26_MAPA_FUNCIONES.md](26_MAPA_FUNCIONES.md).
- Decisiones: [20_DECISIONES_PO.md](20_DECISIONES_PO.md), que incluye las del 21-12.

**Base de código:** `main` **beec461** (app 2.0.619).
- La GUI está en `downloader/auction_forever/gui/`: 34 módulos, unas 14.600 líneas.
- La navegación es la tabla `DESTINATIONS`/`FOOTER` de `main_window.py`.
- Las páginas heredan de `Page` (`page.py`).
- Las tablas usan `DataTable`/`TableModel` (`widgets.py`).
- El tema son los diccionarios `LIGHT`/`DARK` de `theme.py`.
- Las pruebas de GUI corren en `offscreen`, en Linux y en Windows (CI `build-downloader.yml`: Windows solo en `main`).

## Resumen ejecutivo

**Recomendación.** Implantar la nueva UX **por fases**, con la interfaz clásica a un clic hasta que aceptes la primera versión utilizable (MVP). No hay migraciones de datos ni cambios económicos.

**Orden de ejecución:**
1. **Cimientos** (7 PR, ≈9–13 días).
   - Referencia de capturas en Windows.
   - Tabla de rutas con prueba de inventario automática.
   - Tokens de diseño y componentes.
   - Refresco que no pierde lo que escribes.
   - Modo de prueba seguro `--preview`.
   - Extracción de la exportación de Data.lua fuera de la GUI (cambio sensible, con *golden* byte a byte).
2. **Vista previa** (4 PR, ≈10–14 días): la interfaz nueva aloja las páginas actuales en el árbol aprobado; atajos nuevos, Data › Status y tamaños de Windows.
3. **MVP** (5 PR, ≈12–18 días): Today nuevo, Sell queue v2, Flips como bandeja única y Shopping list. Es tu día normal en la interfaz nueva.
4. **Estructura completa** (10 PR): Craft, Results, Market, Settings en 5 niveles, Help, Ctrl+K, Lab, tablas, ficha y pulido.
5. **Fase dependiente** (6 PR), cada uno tras su PR económico:
   - B2a → Automatic purchases;
   - B2b → contadores;
   - A3/A2b → modos de la cola;
   - D → «Loaded in game»;
   - ECO-01 → beneficio canónico y Positions.
6. **Retirada de la clásica**, cuando tú lo decidas.

**Totales:** 33 PR, ≈60–89 días de desarrollo con revisión. Hasta el MVP: 16 PR, ≈31–45 días, más tus sesiones de prueba.

**Qué puede empezar ya:** las fases 0–3 casi enteras. Esperan:
- la Shopping list a B2a (D-05);
- las cifras de coste a ECO-01 (D-04, D-12);
- Positions a ECO-01 y a tu autorización.

**Protecciones:**
- los flips automáticos siguen bloqueados y ningún control nuevo puede desbloquearlos;
- el Data.lua es idéntico con las dos interfaces;
- nada se muestra como «Loaded» sin recibo ni como «realizado» si es una estimación;
- tus pruebas se hacen en una **copia** con `--preview`, que se niega a arrancar si alguna ruta apunta a tu instalación real.

**Decisiones que necesito de ti** (§11): D-01 a D-13. Las más urgentes:
- **D-08** autorizar la implementación en PR borrador de las fases 0 y 1, sin merge;
- **D-10** el job de capturas en Windows (cambio de workflow);
- **D-11** extraer la exportación;
- **D-04** ocultar el beneficio realizado hasta ECO-01;
- **D-06** «loaded: unknown» → «Check in AF-Sell, then post», sin bloqueo.

---

## 0. Principios (no negociables)

1. **La UX no cambia la economía.** Ningún PR de este plan toca:
   - los motores de cálculo (pricing, flips, accounting, Data.lua);
   - el esquema de la base de datos;
   - los addons.

   **Atención:** hoy parte de la lógica sensible vive **dentro de `gui/`**:
   - la única exportación de Data.lua es `SettingsPage.send_broker_prices`/`_export_job` (`gui/page_settings.py:592-675`), y se alcanza vía `shared.window.pages["settings"]` (`gui/core.py:77-85`, `page_sellqueue.py:115`);
   - el Budget picker escribe `flip_budget`, que va a Data.lua (`page_lists.py:276-281`).

   Por eso la prueba de **alcance** tiene dos partes:
   1. Lista de rutas permitidas: `gui/`, `prefs.py`, `tests/`, `docs/`, `downloader/tools/ui_*`. Además, con permiso explícito por PR:
   - en N-05 y N-10, el arranque (`app.py`: opciones `--classic`/`--preview`);
   - en N-06, el nuevo `listexport.py`;
   - `.github/`, solo con D-10.
   2. Lista de **símbolos protegidos**: exportación, `Shared.sync`/`queue_*`, escrituras de `flip_budget`, `home_market` y listas, `AUTO_FLIPS_LOCKED` y el aviso único de B1 (`auto_buy_list_notice`, hoy dentro de `MainWindow.__init__`, `main_window.py:183`). Un PR que cambie uno de ellos se marca «económicamente sensible», necesita revisión económica y se presenta así al PO. Ya se sabe que lo serán **N-05** (exportación y `quit_check` en preview), **N-06** (exportación), **N-10** (el chip de mercado escribe `home_market`; `WindowHost` debe conservar el aviso de B1), **N-23** (el Budget picker escribe `flip_budget`) y **N-33** (Settings). Están marcados con ⚠ en las tablas de §4.

   Si un PR necesita algo fuera de esto, se separa y se lleva al PO como cambio económico.
2. **El bloqueo de flips automáticos (#159) y todas las protecciones siguen vigentes.** No hay control nuevo que pueda desbloquearlos. Una prueba recorre los dos *shells* y verifica que `AUTO_FLIPS_LOCKED` no cambia y que la exportación no lleva flips automáticos.
3. **Mismo resultado económico con las dos interfaces.** Con la misma base de datos, el `Data.lua` que escribe la interfaz clásica y el que escribe la nueva son **idénticos byte a byte**. Como las dos llamarán a la misma función de exportación, la prueba *golden* no se limita a exportar: reproduce **escenarios de usuario** en cada interfaz (cambiar el presupuesto con decimales, encolar, aceptar un flip, quitar de la lista, cambiar de mercado con el chip) y compara el Data.lua resultante.
4. **Estados honestos.** Nada dice «Loaded», «Bought» ni «Realised» sin evidencia. Lo que depende de un PR económico pendiente se muestra como «not available yet», nunca con cifras inventadas.
5. **Sin pérdida de funciones.** Cada acción de la app clásica tiene destino en la nueva. Lo comprueba una prueba de inventario ([26](26_MAPA_FUNCIONES.md) §7).
6. **Reversión en un clic** mientras convivan las dos interfaces (§5).

---

## 1. Arquitectura de navegación definitiva

### 1.1 Árbol y atajos

El árbol es el de [26](26_MAPA_FUNCIONES.md) §1, el mismo del prototipo v2.3.1: 9 destinos, más Lab, que solo aparece con *Show developer tools*.

| Destino | Subpáginas | Atajo nuevo | Atajo clásico (temporal) |
|---|---|---|---|
| Today | — | Ctrl+1 | Ctrl+1 |
| Sell | My auctions · Inventory · Positions* · Sell queue | Ctrl+2 | Ctrl+2 |
| Buy | Flips · Shopping list | Ctrl+3 | Ctrl+3 |
| Craft | Recipes · Shuffle · Craft list | Ctrl+4 | — |
| Results | Overview · Trades · Profit · Gold ledger | Ctrl+5 | Ctrl+4 |
| Market | Items · Watchlist | Ctrl+6 | Ctrl+5 |
| Data | Status · Downloads · In-game scans · Addon sync · Log · Maintenance | Ctrl+7 | Ctrl+6 |
| Settings | Essentials · Preferences · Strategy · Advanced · Files & addons | Ctrl+8 | Ctrl+7 |
| Help | Getting started · Game and app workflow · Glossary · Formulas · Shortcuts · Release notes | F1 (ayuda de la página) | F1 |
| Lab | App accuracy · Validation Center · Profiling | — | — |

\* Positions espera a ECO-01 y a la autorización del PO (§6).

**Esquemas y *shells*.** El esquema de atajos (New / Classic) existe **solo en la interfaz nueva**. La interfaz clásica conserva exactamente sus atajos de hoy (Ctrl+1…8, F1 = lista de atajos). «What moved» y los 14 días de avisos cuentan desde el **primer uso de la interfaz nueva**.

**Atajos comunes a los dos esquemas de la interfaz nueva:**
- búsqueda: Ctrl+F, y Ctrl+K para la paleta;
- lista de atajos: Ctrl+/;
- navegación: Alt+← / Alt+→ y los botones del ratón;
- Ctrl+Tab / Ctrl+Shift+Tab (subpágina siguiente / anterior);
- Esc (cierra el detalle o diálogo y vuelve al origen);
- tamaño de texto: Ctrl+= / Ctrl+− / Ctrl+0;
- los que ya existen: F5, Ctrl+D, Ctrl+E, Ctrl+L y Ctrl+Q.

La transición sigue [21](21_ATAJOS_TRANSICION.md) §5:
- el esquema New es el predeterminado;
- Classic difiere solo en Ctrl+4…8 y dura 2 versiones o 60 días;
- hay una tarjeta «What moved» y avisos tras la pulsación durante 14 días.

### 1.2 Estructura de cada pantalla (el *shell*)

```
┌ barra de título (Windows) ─────────────────────────────────────────────────────────┐
│ ◀ ▶  [Search items and pages… Ctrl+K]  [PvE Horde · EU ▾]   ● Data · In-game · Sync │  barra superior: 1 línea
├──────┬──────────────────────────────────────────────────────────────────────────────┤
│ nav  │ Subnav (pestañas de subpágina, sin truncar)                     More ☰        │
│ 9+1  │ Título · subtítulo de una línea · acciones de página (primaria a la derecha) │
│ des- │ [banda de estado: datos viejos / sync / LOCKED cuando aplica]                │
│ tinos│ contenido: tarjetas o tabla + panel de detalle (lado a lado, nunca apilados)│
│ (carril de iconos < 1440 px lógicos)                                                │
├──────┴──────────────────────────────────────────────────────────────────────────────┤
│ barra de estado: tarea en curso → Log · mensaje · versiones                         │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

- **Barra lateral.** Por debajo de 1440 px lógicos se pliega a un carril de iconos con tooltip. Por debajo de 960 px se abre como capa con el botón ☰.
- **Barra de navegación compacta.** Hereda de v2.3 la línea de accesos rápidos: Today · Sell queue · Flips · Shopping list · Results · More.
- **Señales de la barra superior.**
  - Datos: edad del `marketSnapshotAt` de A0.
  - In-game: hora del último escaneo.
  - Sincronización: las 6 etapas del modelo de §3.4.
  - Un clic lleva a Data › Status.
- **Panel de detalle.** Va al lado de la lista cuando cabe; si no, sustituye a la lista. Esc vuelve a la fila, con el foco y el desplazamiento de antes (corrección 4 de la v2.3.1).
- **Una subpágina = una página.** Las páginas que hoy se comparten entre destinos (`portfolio`, `opportunities`) se dividen (UX-010) para que cada subpágina tenga su cabecera, sus filtros y sus tarjetas.

### 1.3 Implementación técnica

- **`gui/nav.py` (nuevo).** Tabla única de rutas: destino › subpágina › clave de página.
  - `ROUTE_ALIASES` traduce las rutas antiguas (`buy/watchlist` → `market/watchlist`, `explore/browser` → `data/downloads#history`…).
  - Migra `prefs.page` y `last_sub` al abrir.
  - La clásica y la nueva leen de aquí; `main_window.DESTINATIONS` pasa a derivarse de esta tabla.
- **`gui/shell.py` (nuevo).** El `ShellWindow` de la nueva interfaz: barra superior, barra lateral, subnav y barra de estado.
- **Protocolo de ventana común (`WindowHost`).** Hoy las páginas usan la API interna de `MainWindow` a través de `shared.window`: `pages[...]`, `my_attention`, `_update_badges`, `back`, `dirty` (`page_myauctions.py:332-334`, `page_ingame.py:203`, `page_item.py:139`). Además, `MainWindow` crea los temporizadores y las conexiones (`main_window.py:130-190`), y la bandeja captura la ventana en *closures* (`app.py`: `show_window`, `messageClicked`, `quit_app`). N-10 define un protocolo explícito con esos métodos, que implementan las dos ventanas. Los temporizadores que no son de una ventana (comprobación de addons en GitHub, luces, tareas) pasan al controlador de la app.
- **Las páginas no se comparten entre ventanas.** Un `QWidget` solo tiene un padre. Cada ventana crea sus propias instancias de las **mismas clases** de página; nunca hay dos ventanas vivas a la vez.
- **Cambiar de interfaz = reiniciar la app** (el proceso entero), por el camino que ya existe: `quit_check` y `restart()` (`gui/app.py:762-768`), que tarda unos segundos. Es más simple y seguro que reparentar en caliente. Al reiniciar se quita `--classic` de los argumentos, para que no anule la elección. En modo normal, `quit_check` exporta Data.lua como en cualquier cierre; en preview, no. Una prueba comprueba que, tras cambiar, no quedan temporizadores ni conexiones de la bandeja duplicados.
- **Exportación fuera de la GUI (N-06).** Antes de construir pantallas nuevas, la exportación de Data.lua se extrae de `page_settings.py` a un servicio sin UI (`listexport.py`) con exactamente el mismo comportamiento. Es un PR **económicamente sensible**: prueba *golden* byte a byte antes y después, revisión económica y presentación al PO como tal. Así ninguna página nueva depende de `pages["settings"]`, y el Settings nuevo (N-33) no puede romper la exportación.
- **Páginas nuevas** en archivos nuevos (`page_today.py`, `page_flips.py`, `page_shopping.py`…). Las páginas clásicas no se tocan, salvo correcciones, y se borran solo al retirar la clásica (§5).
- **`gui/shortcuts.py`.** Tabla única de atajos por esquema ([21](21_ATAJOS_TRANSICION.md) §5.1).
- **Paleta Ctrl+K.** Busca ítems, páginas, ajustes y acciones. Las acciones con efecto económico abren su pantalla; nunca se ejecutan desde la paleta.

---

## 2. Correspondencia de funciones

Está completa en [26_MAPA_FUNCIONES.md](26_MAPA_FUNCIONES.md): destinos, 23 subpáginas, acciones de la fase 1, ≈351 ajustes, ficha, diálogos, globales y menús.

### 2.1 Rutas provisionales mientras se construye

Hasta que existan las páginas nuevas, cada subpágina del árbol nuevo **aloja una página actual** (con las pestañas internas indicadas). Así la prueba de inventario sale al 100 % desde N-10.

| Subpágina nueva | Desde N-10 (vista previa y MVP) | Página definitiva |
|---|---|---|
| Today | `home` (actual); desde N-20, `page_today` | N-20 |
| Sell › My auctions | `myauctions` con sus 4 pestañas (My results y Selling results siguen aquí) | N-31 las lleva a Trades |
| Sell › Inventory | `portfolio` › Holdings | N-22 |
| Sell › Sell queue | `sellqueue`; desde N-21, v2 | N-21 |
| Buy › Flips | `opportunities` › Flips · Vendor · Between auction houses | N-23 |
| Buy › Shopping list | `portfolio` › Your buy list · Prepared for addon · Purchases | N-24 |
| Craft › Recipes · Craft list | `crafting` › Selected recipe · Craft list | N-30 |
| Craft › Shuffle | `shuffle` | N-30 |
| Results › Overview | `portfolio` con Period y tarjetas, como hoy, más la banda «not canonical yet · costs wait for the accounting fix (ECO-01)» (añadida en N-10) | N-31 |
| Results › Profit | `portfolio` › Profit by item · Profit by day, con la misma banda | N-31 / N-44 |
| Results › Trades | `opportunities` › My flips + `portfolio` › Paper trades | N-31 |
| Results › Gold ledger | `gold` | Igual |
| Market › Items | `market` | N-32 |
| Market › Watchlist | `watchlist` | N-32 |
| Data › Status | Nueva (N-12) | N-12 |
| Data › Downloads | `downloads` (+ `auctions` como pestaña Download history) | N-32 |
| Data › In-game scans · Log · Maintenance | `ingame` · `log` · `tools` | Igual |
| Data › Addon sync | `synchealth` | N-12 |
| Settings (todas) | `settings` actual completo | N-33 |
| Help › Formulas | `methodology` | N-34 |
| Help › Shortcuts | Página sencilla con la tabla de `shortcuts.py` (Ctrl+/ abre aquí desde N-11) | N-34 |
| Help › Getting started · Workflow · Glossary · Release notes | Getting started: enlace a First-time setup; Glossary: la pestaña Learn de `checks`; Workflow y Release notes: secciones de `methodology`. F1 abre Formulas en el ancla de la página hasta N-34 | N-34 |
| Lab › Profiling | `log` (activar profiling y abrir la carpeta) | N-36 |
| Lab › App accuracy · Validation Center | `checks` · `validation` | N-36 |

**Resumen:**
- **Ninguna función del jugador desaparece.** Solo se eliminan duplicados y elementos de presentación (26 §6).
- **Se fusionan 4 grupos:** Shopping list, Data › Status/Addon sync, Results › Trades y «Simple | Analyst».
- **10 comportamientos cambian** (26 §6). Los nuevos respecto a lo ya decidido son: la recomendación con «loaded: unknown» (D-06, §3.4), la entrada de la bandeja «Open classic interface» y las notificaciones que abren la página de su tipo.
- **4 funciones esperan a PR económicos:** Automatic purchases (B2a), contadores de intención (B2a/B2b), modos de la Sell queue (A3/A2b) y Positions/beneficio canónico (ECO-01). Mientras tanto se ven con su estado actual y honesto.

---

## 3. Sistema de diseño y componentes reutilizables

### 3.1 Tokens

Los diccionarios de `theme.py` pasan a ser los tokens de [10](10_SISTEMA_VISUAL.md) §2, con alias temporales para no romper `colors()`. `STYLE` se genera a partir de ellos.

**Una prueba prohíbe:**
- colores hex fuera de `theme.py`;
- `px` en tamaños de letra;
- `setStyleSheet` con literales en las páginas nuevas.

**Semántica (igual que en el prototipo y los addons, doc 31):**
- verde = vende / correcto;
- naranja = aviso;
- rojo = problema;
- azul = información o etapa de sincronización;
- dorado = acento y acción primaria.

Ningún color va solo: siempre lleva icono o texto (✓ ! ✕ i).

### 3.2 Tipografía, densidad y tamaños

| Uso | Tamaño | Nota |
|---|---|---|
| Texto base y tablas | 10 pt (≈13 px a 100 %) | En pt, para que Windows escale con el DPI. No se reduce para que quepa más; mínimo efectivo de 10 px lógicos (mismo criterio que el `layout_check` del prototipo) |
| Títulos de página | 15 pt | |
| KPI | 14 pt, número tabular | |
| Filas de tabla | 24 px (Comfortable) / 22 px (Compact, opcional) | |
| Tamaño de texto de la app | 100 / 110 / 125 / 150 % (Ctrl+= / −) | Se multiplica con el escalado de Windows |

**Alta resolución (DPI):**
- `QGuiApplication.setHighDpiScaleFactorRoundingPolicy(PassThrough)`, explícito.
- Iconos SVG, no glifos de fuente, en la barra lateral.
- Líneas de 1 px alineadas a píxel físico en las tarjetas.

**Ventana: tamaños (corregido el 22-12, condición 1 del asesor).**

La versión anterior pedía un mínimo de 1280×720 lógicos. Eso **contradecía** el prototipo aprobado, que funciona en áreas mucho menores. Ahora se distinguen cinco medidas:

| Medida | Qué es | Ejemplo: 1366×768 al 150 % |
|---|---|---|
| Resolución física | Píxeles del monitor | 1366×768 |
| Escalado de Windows | Factor de pantalla (100/125/150 %) | 150 % |
| Píxeles lógicos | Física ÷ escalado; es lo que ve Qt | 911×512 |
| Espacio disponible | Lógicos menos la barra de tareas (≈48 px lógicos) | 911×464 |
| Área interior de la app | Disponible menos el marco y el título de Windows (≈31 px lógicos de título + 1–8 de borde) | ≈ 895×425 |

**Matriz de referencia** (la misma del prototipo v2.3.1, espacio disponible):

| Pantalla | 100 % | 125 % | 150 % |
|---|---|---|---|
| 1280×720 | 1280×672 | 1024×528 | **853×432** |
| 1366×768 | 1366×720 | 1093×566 | 911×464 |
| 1920×1080 | 1920×1032 | 1536×816 | 1280×672 |

**Reglas:**
- El tamaño mínimo de la ventana **no** se fija en 1280×720. Debe caber el menor espacio aprobado, **853×432**. El mínimo técnico (`setMinimumSize`) es como mucho 840×400 lógicos.
- Por debajo de 1440 px de ancho, la barra lateral se pliega a carril de iconos; por debajo de 960, a capa (☰).
- Se admite desplazamiento **vertical** dentro de la página. El desplazamiento **horizontal** no se admite en Today, Flips, Sell queue ni en los diálogos, salvo en las tablas que el usuario amplía a propósito (todas las columnas).
- Los diálogos nunca superan el área interior: si no caben, su contenido se desplaza y los botones (Cancel / Confirm) quedan siempre visibles.
- La ventana inicial ocupa el 90 % del espacio disponible, nunca más; si la geometría guardada no cabe (otro monitor u otro escalado), se recoloca dentro.
- Se guardan el tamaño y los *splitters*.

**Las pruebas (N-00, N-13) detectan:** ventana que no cabe en el espacio disponible, controles inaccesibles (fuera de vista o tapados), diálogos fuera del área visible, textos cortados y desplazamiento horizontal innecesario. Se comparan con los resultados del prototipo v2.3.1 en los mismos 9 tamaños.

### 3.3 Componentes (`gui/ui/`)

| Componente | Qué hace | Del prototipo |
|---|---|---|
| `StatusChip` / `SyncChip` | Etiqueta de estado con icono. `SyncChip` habla el modelo de 6 etapas (§3.4) | `UI.syncModel` |
| `KpiStrip` | Franja de 1–3 KPI con etiqueta de naturaleza (REALISED, CASH FLOW, AT COST, ESTIMATE) | eco strip |
| `Notice` / `LockedNotice` | Banda de aviso; `LockedNotice` es el único texto LOCKED (un solo origen) | `UI.locked` |
| `ActionList` | Lista priorizada con verbo, motivo, cifra y botón; bloque «Postponed» | Today acts |
| `RiskList` | Riesgos ordenados por prioridad accionable (§3.5) | Today risks |
| `DataTable` v2 | `DataTable` actual + primera columna fija, «Simple \| Analyst», menú de fila común, filtros comunes, acciones en lote y orden de teclado | — |
| `DetailPanel` | Panel lateral o sustituto. Esc devuelve fila, foco y desplazamiento; el foco sobrevive a los refrescos | shop detail |
| `MoneyField` | Entrada de oro: acepta 2.5 y 2,5; rechaza vacío, negativos, más de 4 decimales, «1,000»/«1.000» ambiguos y más de 9.999.999g. **Nunca redondea.** Muestra el antes → después real | `UI.parseGold` |
| `DraftGuard` | Conserva valor, foco y selección de los formularios abiertos durante los refrescos asíncronos | `captureForm` |
| `ConfirmDialog` | Nombra la acción y la consecuencia. Tecleo obligatorio solo en acciones irreversibles | — |
| `Toast` | Aviso no modal, 6 s, con acción opcional | — |
| `EmptyState` | Qué falta y qué hacer | — |

**Teclado:**
- el orden de tabulación es el visual: los diálogos y paneles se construyen en orden de lectura, y una prueba lo comprueba;
- Enter abre el detalle y Esc lo cierra;
- foco visible de 2 px en el color de acento;
- en las tablas: flechas, Inicio/Fin y Ctrl+C para copiar el nombre.

### 3.4 Sincronización: 6 etapas y la observación del asesor sobre «loaded: unknown»

**Etapas:**

| Etapa | Cuándo | Next safe action / Today |
|---|---|---|
| Saved | Cambio guardado en la app, Data.lua aún sin escribir | «Wait: Data.lua is written next». Las publicaciones se posponen |
| Writing | Escribiendo Data.lua | «Wait: writing Data.lua…». Las publicaciones se posponen |
| Written · /reload pending | Escrito; el juego aún tiene el archivo anterior | «Type /reload in the game». Las publicaciones se posponen |
| Error | No se pudo escribir | «Recover: write Data.lua again». Recover va antes que las ventas en ventanas de menos de 1440 px (aprobado el 21-12) |
| **Loaded: unknown** | Escrito y probablemente recargado, pero **sin recibo** del addon | **D-06, propuesta, abajo** |
| Loaded (receipt) | El addon confirma con recibo la revisión cargada (PR D) | Acción directa: «Post 200 Mageweave Cloth» |

**Paso de «/reload pending» a «loaded: unknown» (sin bloqueo indefinido).** Hoy la app no sabe cuándo se hace /reload: `listsync` no tiene evidencia del juego. Para que «pending» no posponga las publicaciones para siempre, pasa a «loaded: unknown» con la **primera** de estas señales:
1. una importación in-game con un registro de carga del addon (ack-load, PR 146) posterior a la escritura de Data.lua;
2. el botón «I typed /reload» (no es evidencia de carga);
3. 30 minutos después de la escritura (configurable en Advanced; tampoco es evidencia de carga).

«Pending» nunca pospone las publicaciones más allá de eso. Ninguna de las tres señales demuestra **qué** revisión se cargó, así que el chip nunca pasa a verde sin recibo.

**Propuesta para «loaded: unknown» (observación del asesor del PO, decisión D-06):**
1. **Distinción visual clara.**
   - Chip gris-azulado «Written HH:MM · load not confirmed» con icono «?», distinto del verde «Loaded ✓ (receipt HH:MM)».
   - Nunca se usa el verde sin recibo.
   - El tooltip explica: «The addon has not confirmed which file it loaded. Check in AF-Sell that the queue shows what you expect.»
2. **La recomendación cambia de verbo, no se bloquea.**
   - En lugar de «Post 200 Mageweave Cloth from the Sell queue», Today dice: «**Check in AF-Sell, then post**: 200 Mageweave Cloth · expected 2g 36s each».
   - El botón «Open Sell queue» se mantiene, junto a la cifra esperada para comparar en el juego.
   - Sigue en la lista de acciones con su prioridad; no pasa a «Postponed».
3. **Sin bloqueo permanente.**
   - Nunca se impide publicar ni se oculta la cola por falta de recibo, porque hoy el recibo por lista no existe (PR D sin autorizar). Bloquear sería permanente.
   - La comprobación es una indicación, no un requisito.
4. **Cuándo vuelve el verbo directo:** solo cuando llega un recibo válido **de la revisión exportada** (PR D). La opción «Checked in game» **no se implementa** (D-06).
5. **Reglas de evidencia (D-06, 22-12):**
   - Cada exportación tiene un número de revisión. Una exportación nueva **invalida** cualquier confirmación anterior.
   - Un recibo retrasado de una revisión anterior **nunca** confirma la revisión actual.
   - El paso del tiempo (30 min) y el botón «I typed /reload» solo hacen pasar de «pending» a «loaded: unknown»; **no son evidencia de carga**.
   - Los estados (revisión, etapa, hora de escritura) **persisten** al cerrar y abrir la app; una prueba lo comprueba.
6. **Coherencia.** El mismo texto aparece en la barra superior, en Today (cabecera y acciones), en Sell queue y en Data › Status. Una prueba compara los cuatro.

Esto se implementa en N-20 y N-12 **sin otra iteración del prototipo**: es un cambio de texto y de chip, con su prueba.

### 3.5 Prioridad de riesgos (corrección 5 de v2.3.1)

Los riesgos se ordenan así:
1. error de sincronización;
2. datos desconocidos o caducados;
3. precio manual de más de 14 días;
4. ventas atascadas;
5. precio manual de más de 72 h;
6. flip aceptado sin exportar.

Lo histórico (depósitos perdidos) va a Breakdown y Results. La lista se calcula en la GUI a partir de datos que ya existen, sin lógica económica nueva.

---

## 4. Plan incremental de PR

Los tamaños son de implementación más revisión, sin contar la prueba del PO:
- **S** ≈ 0,5–1 día;
- **M** ≈ 1–3 días;
- **L** ≈ 3–5 días.

**Reglas para todos los PR:**
- un PR = un objetivo;
- borrador hasta revisión independiente + CI verde + prueba de alcance;
- CI: Linux en cada PR (como hoy). Windows, con `workflow_dispatch` sobre la rama del PR, como ya se hizo en la fase 1. Ese job compila un exe de rama, que **no se publica**: el actualizador solo ofrece compilaciones de `main`. Las capturas en Windows usan el job de D-10;
- merge solo con la autorización del PO al SHA.

### Fase 0: cimientos (sin cambio visible para el jugador). **Puede empezar ya**

| PR | Contenido | Depende de | Tamaño | Riesgo | Aceptación |
|---|---|---|---|---|---|
| **N-00** | **Base de referencia en Windows.** Capturas de la app actual con `QWidget.grab()` y tamaño de ventana fijo (el runner tiene una pantalla de 1024×768), QPA `windows` real. Matriz: 1280×720, 1366×768 y 1920×1080 lógicos × `QT_SCALE_FACTOR` 1 / 1,25 / 1,5. Tiempos de arranque y de cambio de página. Script `downloader/tools/ui_matrix.py` | **D-10** (job bajo demanda) | S | Bajo | 9 tamaños × 23 subpáginas capturados; tiempos guardados como referencia |
| **N-01** | `gui/nav.py`: tabla de rutas, alias, rutas provisionales (§2.1) y migración de `prefs.page`. **Prueba de inventario automática**: recorre los widgets (botones, acciones, pestañas, `QShortcut`) y los menús de fila (`row_menu`) de cada página clásica, y exige una ruta nueva para cada uno. No hay un registro de acciones escrito a mano. `main_window` deriva su árbol de aquí (sin cambio visible) | — | M | Bajo | Navegación clásica idéntica (prueba de equivalencia del árbol). Inventario 100 % |
| **N-02** | Tokens de diseño en `theme.py`, `STYLE` generado y prueba de estilo. Contraste del tema claro (UX-030) | — | M | Medio (aspecto de todas las páginas) | Capturas de N-00 sin diferencias salvo contraste; prueba de estilo verde |
| **N-03** | Biblioteca `gui/ui/` (§3.3) con pruebas unitarias, incluidos los 17 casos de `MoneyField` del prototipo | N-02 | M | Bajo (aún no se usa) | Pruebas unitarias; página de muestra solo en Lab |
| **N-04** | **Refresco seguro en la app clásica** (UX-015): los refrescos conservan selección, desplazamiento y borradores (`DraftGuard`) | N-03 | M | Medio | Pruebas que reproducen la pérdida de valor (corrección 2) en Settings y en los diálogos reales |
| **N-05** ⚠ | **Modo de prueba seguro `--preview`** (§7.4), con su banda roja «PREVIEW · nothing is written to the game» | — | **M** | Medio | Prueba que inventaría **todas** las vías de escritura (lista en §7.4) y comprueba que ninguna sale de la carpeta de la copia |
| **N-06** ⚠ | **Extraer la exportación de Data.lua** de `page_settings.py` a un servicio sin UI (`listexport.py`), con el mismo comportamiento. **Económicamente sensible** | — | M | **Alto** (toca la exportación) | *Golden* byte a byte antes = después en 6 escenarios de usuario; revisión económica; presentado al PO como cambio sensible |

### Fase 1: interfaz nueva en vista previa (la clásica sigue por defecto)

| PR | Contenido | Depende de | Tamaño | Riesgo | Aceptación |
|---|---|---|---|---|---|
| **N-10** ⚠ | `ShellWindow` + protocolo `WindowHost` (§1.3): barra superior, barra lateral plegable, subnav, Lab oculto, barra de estado y bandeja reenganchada. Aloja las **páginas actuales** según §2.1. Preferencia `ui_shell` = classic \| new, interruptor (reinicio rápido) y reversión (§5) | N-01, N-03, N-06 | L | Medio | Todas las subpáginas abren en los dos *shells*. *Golden* de escenarios idéntico. Sin temporizadores duplicados tras cambiar. Reversión probada |
| **N-11** | `gui/shortcuts.py` (solo en la interfaz nueva): esquemas New/Classic, «What moved», avisos tras la pulsación, F1, Ctrl+/ y Ctrl+Tab. La interfaz clásica no cambia sus atajos | N-10 | M | Bajo | Las 8 pruebas de [21](21_ATAJOS_TRANSICION.md) §7 + la clásica intacta |
| **N-12** | Data › Status: los tres flujos (Blizzard → app, Game → app, App → game) con las etapas de §3.4 a partir de C1/A0. Señales de la barra superior | N-10 | M | Medio (vocabulario) | Ninguna etiqueta «Loaded» sin recibo. Los textos coinciden en todos los sitios |
| **N-13** | Tamaño mínimo y reglas de ancho (UX-016): franja de KPI, menús «⋯», subnav sin truncar, carril de iconos | N-10 | M | Medio | 9 tamaños sin desplazamiento horizontal en Today ni en Flips. Destinos visibles |

### Fase 2: primera versión utilizable a diario (MVP, §8)

| PR | Contenido | Depende de | Tamaño | Riesgo | Aceptación |
|---|---|---|---|---|---|
| **N-20** | **Today nuevo**: cabecera, 3 KPI (ver D-04), Breakdown, tarjetas con la regla de orden (ventas primero por debajo de 1440 px; Recover primero con error), Postponed, riesgos accionables, «Review sell list…» y «loaded: unknown» (D-06) | N-12, N-13 | L | **Alto** (centro operativo) | Las 17 pruebas del prototipo portadas a Qt (§7). 0 recomendaciones de publicar con sincronización pendiente. *Golden* de recomendaciones = motor actual |
| **N-21** | Sell queue v2: Market, edad del precio manual, estado App → game y verbo «Write to Data.lua now» | N-12 | M | Medio | Cola y exportación idénticas a la clásica. WAIT visible |
| **N-22** | Separar las páginas compartidas (UX-010): `portfolio` en Inventory, Shopping, Purchases, Profit y Trades; `opportunities` en Flips y Trades | N-10 | L | Medio (mucho código) | Mismas cifras que la clásica en cada tabla (comparación fila a fila) |
| **N-23** ⚠ | Buy › Flips como bandeja única: lentes Resale / Vendor / Between houses / Held back, panel de detalle y Budget picker | N-22 | L | Medio | Recuento de Flips = badge = resumen de Today. Held back sin beneficio. «Add anyway…» registrado |
| **N-24** | Buy › Shopping list: Added by you / Flips you accepted / For crafting / Prepared for addon / Purchases + LockedNotice | N-22, **D-05** (orden con B2a) | M | Medio | «Prepared for addon» = lo que escribe la exportación (*golden*). LOCKED visible |

### Fase 3: estructura completa

| PR | Contenido | Depende de | Tamaño | Riesgo |
|---|---|---|---|---|
| **N-30** | Craft (Recipes, Shuffle, Craft list) | N-22 | M | Bajo |
| **N-31** | Results › Overview + Trades (las cifras FIFO, según D-04) y App accuracy sencilla | N-22 | M | Medio |
| **N-32** | Market (Items, Watchlist) y Download history en Data › Downloads | N-10 | M | Bajo |
| **N-33** ⚠ | Settings en 5 niveles, «Show only changed», «Unsaved changes», diff al guardar y diff del preset (UX-PO-06) | N-03, N-06, N-10 | L | **Alto** (≈351 ajustes) |
| **N-34** | Help: Getting started, workflow, glossary, shortcuts, release notes; F1 por página | N-11 | M | Bajo |
| **N-35** | Paleta Ctrl+K | N-10 | M | Bajo |
| **N-36** | Lab (App accuracy, Validation Center, Profiling) tras *Developer tools* | N-10 | S | Bajo |
| **N-37** | Tablas v2: menú común, «Simple \| Analyst», primera columna fija y densidad | N-03 | M | Medio |
| **N-38** | Ficha de ítem: navegación global, primario según el origen, «Watch», «Paper trade…», una sola línea de decisión (UX-021, UX-027, UX-041) | N-10 | M | Medio |
| **N-39** | Pulido del backlog sin efecto económico: confirmaciones (UX-018), «Not yet made» sin verde (UX-023), alertas como estado (UX-033), setup (UX-034), bandeja y título (UX-035), filtros y orden (UX-038), formatos (UX-039) | N-03, N-10 | M | Bajo |

Todos tienen el mismo criterio de aceptación: rutas, inventario y capturas en Windows en verde, y la prueba del PO de esa fase.

**Backlog UX ([14](14_BACKLOG_UX.md)) → PR**

| Ítems | PR |
|---|---|
| UX-001, 006, 008 | N-20, N-21, N-12 |
| UX-002, 003, 004, 025 | N-23, N-24 |
| UX-007, 009, 011 | N-20, N-12, N-31 |
| UX-010 | N-22 |
| UX-012, 040 | N-23 |
| UX-013 | N-36 |
| UX-014 | N-10 (chip de mercado) |
| UX-015 | N-04 |
| UX-016, 029 | N-13, N-03 |
| UX-017 | N-33 |
| UX-018, 023, 033, 034, 035, 038, 039 | N-39 |
| UX-019, 005, 045 | N-45 (espera ECO-01 y autorización) |
| UX-020, 024 | N-37 |
| UX-021, 027, 041, 043 | N-38 |
| UX-026, 030, 031 | N-12, N-02 |
| UX-028 | N-34 |
| UX-032, 042 | N-12, N-32 |
| UX-044 | N-35 |
| UX-046 (almacenamiento) | Fuera de este plan (Data › Maintenance ya cubre archivar) |
| **UX-022** («Pay at most» como precio pagado: cambia el **coste registrado**) | **Económico**: fuera del plan UX; decisión aparte |
| **UX-036** (diversificación del presupuesto) | **Económico**: fuera del plan UX; decisión aparte |
| UX-037 | N-30 |

**Textos del addon (AF-Sell):** si los textos nuevos de §3.4 necesitan alinear AF-Sell, se hace en un PR del addon aparte, fuera de este plan.

### Fase 4: depende de PR económicos (§6)

| PR | Contenido | Espera a |
|---|---|---|
| **N-40** | Shopping list › Automatic purchases (instalación, límite de 24 h, auditoría) con `MoneyField`/`DraftGuard` | Merge de **B2a #165** |
| **N-41** | Contadores Recommended / Authorised / Bought / Remaining y exposición | B2a + **B2b** |
| **N-42** | Modos Live / Minimum / Manual de la cola, «Use my price» registrado | **A3** → **A2b** |
| **N-43** | «Loaded in game» por lista con recibo | **PR D** |
| **N-44** | Beneficio canónico en Overview, Profit y Trades | **ECO-01 a–d** (FIFO / ECO-04) |
| **N-45** | Sell › Positions e Investment monitoring | ECO-01 + I-05 + **autorización del PO** (UX-PO-02) |
| — | Desbloqueo de flips automáticos | **Nunca por UX.** Solo por decisión del PO tras B2a + B2b |

### Fase 5: retirada de la interfaz clásica

**N-50.** Se borran `MainWindow` y las páginas clásicas sustituidas; los alias de ruta se mantienen.

**Requisitos:**
- MVP aceptado por el PO;
- 2 versiones publicadas o 60 días con la nueva por defecto;
- 0 errores críticos abiertos;
- decisión D-09.

**Tamaño:** M.

### Paralelismo

```
D-10 ─► N-00 (referencia Windows)
N-01 ─────────────┐
N-06 (exportación)┼─► N-10 ─┬─► N-11 ─► N-34
N-02 ─► N-03 ─────┘         ├─► N-12, N-13 ─┬─► N-20 ──────────┐
         └─► N-04           ├─► N-21 ───────┘                  ├─► MVP (§8) ─► N-30…39 ─► N-50
N-05 (preview) ─────────────┤   N-22 ─► N-23 / N-24 (D-05) ────┘
Economía (otros hilos): B2a ─► N-40 · B2b ─► N-41 · A3/A2b ─► N-42 · D ─► N-43 · ECO-01 ─► N-44/45
```

Se pueden llevar **dos PR UX a la vez** sin conflictos de archivos, porque las páginas nuevas van en archivos nuevos. N-22 es el único que toca páginas grandes existentes y conviene que vaya solo.

---

## 5. Convivencia y reversión

| Mecanismo | Cómo |
|---|---|
| Una app, dos *shells* | La preferencia `ui_shell` elige `MainWindow` (clásica) o `ShellWindow` (nueva). Mismos datos, mismas tareas, mismo `Shared` |
| Por defecto | **Clásica** hasta que el PO acepte el MVP (D-02). Después, **nueva**, con la clásica disponible |
| Cambiar | Settings › Preferences › «Interface: Classic / New». Menú ☰ «Switch to classic interface». Bandeja: «Open classic interface» (nueva entrada; es un cambio de comportamiento de la bandeja, anotado en [26](26_MAPA_FUNCIONES.md) §6). Cambiar reinicia la app en unos segundos, sin perder datos |
| Reversión de emergencia | Si el *shell* nuevo lanza una excepción al arrancar, la app abre la clásica, lo anota en el Log y avisa una vez. `AuctionForever.exe --classic` fuerza la clásica |
| Datos | **Ningún PR UX cambia el esquema ni migra datos.** Las preferencias nuevas son claves adicionales que la clásica ignora. Volver atrás nunca exige migrar |
| Versión anterior | Como siempre: exe anterior (artefacto de la versión previa) y app + addons sin cambios (la UX no toca los addons) |
| Retirada | Fase 5, con decisión del PO |

**Coste de la convivencia:**
- durante las fases 1–4 existen dos Today, dos Flips y dos Shopping list;
- una corrección económica de presentación hay que hacerla en las dos;
- se limita reutilizando las páginas que no cambian y retirando la clásica en cuanto el MVP se acepte.

---

## 6. Dependencias económicas: qué puede empezar ya y qué espera

| Parte de la nueva UX | Depende de | ¿Puede empezar ya? |
|---|---|---|
| Fases 0 y 1 completas (N-00…06, 10…13) | N-00 espera D-10; N-06 espera D-11 | **Sí** (con esas dos decisiones) |
| Today nuevo (N-20) | — (motores actuales; KPI según D-04) | **Sí** |
| Sell queue v2 (N-21) | — (A1, A0 y C1 ya en `main`) | **Sí** |
| Separar páginas, Flips, Shopping list (N-22…24) | Shopping list: orden con B2a (D-05) | **Sí** (N-24 tras decidir D-05) |
| Craft, Market, Settings, Help, Ctrl+K, Lab, tablas, ficha, pulido (N-30, 32…39) | — | **Sí** |
| Results Overview / Profit / Trades con cifras de coste (N-31, N-44) | **ECO-01** (lotes y FIFO con sufijos, informe 46; tests T01–T29 en #161) | Estructura sí; cifras canónicas, **no** |
| Automatic purchases (N-40) | **B2a #165** (merge pendiente de autorización) | No |
| Contadores por intención (N-41) | B2a + **B2b** | No |
| Modos de cola y «Use my price» (N-42) | **A3** → **A2b** | No |
| «Loaded in game» (N-43) | **PR D** | No; hasta entonces, «loaded: unknown» (§3.4) |
| Positions (N-45) | ECO-01 + I-05 + autorización | No |
| Desbloqueo de flips automáticos | B2a + B2b + decisión del PO | Nunca por UX |

**Orden económico ya decidido** (20-12, sin cambios): ECO-01 (a → b → c → d) → B2a → A3 → B2b → A2b → A4 → D → E1 → Positions.

**Recomendación de orden:** la UX (fases 0–2) avanza en paralelo con ECO-01 y B2a.

Comparten archivos en dos puntos:
- **Shopping list con B2a** (D-05).
- **Pantallas de ECO-01c.** `ECO01B_DISENO.md` §11 prevé PR de pantalla en las páginas clásicas: c1 Portfolio y la tarjeta de Today, c2 My flips, c3 Results. Esas páginas son las que N-20, N-22 y N-31 rehacen. Decisión **D-12**: recomiendo que ECO-01c se haga **directamente en las páginas nuevas** (N-31/N-44), con solo la etiqueta «not canonical yet» en la clásica, para no hacer el trabajo dos veces. La alternativa es ECO-01c primero en la clásica y portarlo después (+3–5 días).

---

## 7. Estrategia de pruebas

### 7.1 Automáticas en cada PR (Linux en cada PR; Windows bajo demanda, §4)

| Tipo | Qué | Dónde |
|---|---|---|
| Unitarias | Componentes, `MoneyField` (casos del prototipo), rutas, atajos, modelo de sincronización, orden de riesgos | `tests/test_ui_*.py` |
| Funcionales de GUI | Todas las rutas abren en los dos *shells*. Las 17 pruebas de regresión del prototipo (`pruebas_v231.js`) **portadas a Qt** sobre la BD ficticia de `test_market.make_db`: orden de tarjetas, borrador de límite, etapas, recarga a mitad de escritura (aquí: cierre y reapertura de la app), detalle visible y riesgos | `tests/test_ux_regression.py` |
| Recorrido E2E | El recorrido del prototipo sin reinicios artificiales: aceptar, límite, encolar, fallo, Retry, cerrar y reabrir, recibo simulado, Ctrl+K, Esc, detalle, cola, LOCKED | `tests/test_ux_e2e.py` |
| Equivalencia económica | *Golden* Data.lua clásica = nueva. Mismas filas en las tablas comparables. `AUTO_FLIPS_LOCKED` intacto. Exportación sin flips automáticos | `tests/test_ux_equivalence.py` |
| Alcance | Rutas permitidas y símbolos protegidos (§0, principio 1) | Prueba de CI con `git diff --name-only` y búsqueda de símbolos en el diff |
| Maquetación en Qt | Equivalente del `layout_check` del prototipo, recorriendo los widgets: controles interactivos que se solapan, texto recortado (`QFontMetrics`), letra < 10 px lógicos, desplazamiento horizontal en Today/Flips | `tests/test_ui_layout.py`, en las 9 combinaciones con `QT_SCALE_FACTOR` |
| Teclado | Tab sigue el orden visual (coordenadas crecientes por filas). Todas las acciones alcanzables. Esc cierra y devuelve el foco | `tests/test_ui_keyboard.py` |
| Regresión general | Las suites existentes (app ≈1.700, addon ≈830) siguen en verde | CI actual |

### 7.2 Visuales en Windows real

- Un **job nuevo, solo bajo demanda** (`workflow_dispatch` en ramas que no son `main`), con la QPA `windows` real.
  - Captura las 9 combinaciones × todas las subpáginas, en los dos *shells* y temas.
  - Compara contra la base de N-00 (diferencia perceptual con umbral) y publica un ZIP de capturas y un informe.
- Es un **cambio de workflow**: se explica y se pide aprobación antes (D-10). No toca `main`, ni el actualizador, ni la publicación.

### 7.3 Rendimiento

**Presupuestos, medidos en el runner de Windows y en la prueba del PO:**
- arranque hasta Today usable ≤ el actual + 10 %;
- cambio de página ≤ 150 ms (cacheada) / ≤ 1 s (con carga en segundo plano y aviso);
- Today con un inventario grande (fixture `largeInv`) ≤ 300 ms;
- memoria ≤ la actual + 15 %.

En los runners compartidos de CI una diferencia de más del 20 % **avisa**, pero no hace fallar el CI, porque la medida es inestable. La medida que cuenta es la de la sesión del PO con su Windows (§7.4).

### 7.4 Prueba del PO en Windows real (sin tocar datos reales)

- **Copia de prueba.** El PO **copia** la carpeta de la app a `D:\AF-prueba-ux` (copia, nunca mover). La app de prueba usa la carpeta de datos de la copia.
- **Modo `--preview` (N-05).** Una copia de la carpeta **no basta**, porque la app escribe fuera de ella por varias vías. Hoy esas vías son:
  - rutas configurables que pueden ser absolutas y apuntar a la instalación real: `data_dir` (tras «Move data…»), `backup_dir`, `archive_dir`, `wow_addons_path`, `wow_savedvariables_path`, `broker_data_path`, `addon_export_path` (`config.py:85-132`, `data_path()` 169-173);
  - la importación in-game automática (a los 3 s y cada 5 min), que **borra los SavedVariables originales** del WTF tras copiarlos (`ingame.py:899-903`);
  - la exportación de Data.lua al arrancar (re-sincronización de C1) y al salir (`quit_check` → exportar);
  - la copia de seguridad por temporizador, las descargas del planificador, el archivado, la instalación y actualización de addons, y la comprobación de versiones;
  - `prefs.json` › `old_data_dir`: ruta absoluta que «Delete old copy…» borra con `rmtree` (`gui/app.py:730-760`, `datamove.delete_folder`). Si el PO movió alguna vez los datos, apunta a una carpeta real;
  - cambios de ruta **en caliente**, después del arranque: Settings, el asistente (`find_addons_dirs` autodetecta el WoW real) y «Move data…»;
  - el aviso del escáner (`scanner_note.write`, vía `addonjob`), que escribe el addon `AuctionForeverScanner_Imported` en AddOns y hace que el juego borre datos de los SavedVariables;
  - exportaciones con diálogo que propone por defecto la carpeta del usuario: Ctrl+E (`widgets.py:635`), Export settings y el paquete de evidencias.

  **`--preview` hace esto:**
  1. **Se niega a arrancar** si alguna ruta resuelta, de `config.json` **o de `prefs.json`**, queda fuera de la carpeta de la copia, y dice cuál.
  2. Anula las rutas de AddOns, WTF y exportación.
  3. Desactiva la importación in-game, el borrado de origen, la exportación (al arrancar, al salir y manual), el planificador de descargas, la copia de seguridad, el archivado, el borrado, la instalación de addons, el aviso del escáner, «Move data…», «Delete old copy…», el asistente y la edición de rutas. Los diálogos de exportación de tablas proponen la carpeta de la copia.
  4. Los botones que harían esas cosas siguen visibles, pero muestran «Disabled in preview».

  La base de datos **de la copia** sí puede cambiar (análisis, migración de esquema al abrirla): es una copia.

  **Prueba de N-05:** una lista de **todas** las vías anteriores, cada una ejercitada en preview, comprobando que no hay ninguna escritura fuera de la carpeta de la copia. La lista se mantiene: cualquier vía de escritura nueva debe añadirse.
  - El juego y la instalación real quedan intactos.
  - La copia puede incluir `config.json`, que tiene credenciales; Claude no lo lee ni lo imprime.
- **Una sesión guiada por fase**, con su guion (como [GUION_ACEPTACION_V2_3_1](maquetas/v2_3_1/GUION_ACEPTACION_V2_3_1.md)), en las resoluciones reales del PO. Criterio prioritario: cero errores críticos (UX-PO-08).
- **Nada de esto se ejecuta sin la autorización expresa del PO** (D-07). Es independiente de la sesión guiada de actualización, que sigue en la etapa 1.

---

## 8. Primera versión utilizable (MVP)

**Objetivo:** que el PO pueda hacer su **día normal** en la interfaz nueva:
- mirar qué hacer;
- encolar ventas;
- revisar flips;
- mantener la lista de compra;
- comprobar la sincronización.

Todo con la clásica a un clic.

| Incluye | Origen |
|---|---|
| Cimientos: referencia Windows, rutas, tokens, componentes, refresco seguro | N-00…N-04 |
| Exportación extraída, *shell* nuevo, atajos (F1 y Ctrl+/ con las páginas provisionales de §2.1) y modo de prueba seguro | N-06, N-10, 11, 05 |
| Data › Status y las señales | N-12 |
| Tamaños y escalados Windows (9 tamaños, de 853×432 a 1920×1032 de espacio disponible) | N-13 |
| **Today nuevo** completo | N-20 |
| **Sell queue v2** | N-21 |
| **Flips** (bandeja única) y **Shopping list** | N-22, 23, 24 |
| Resto de destinos con las **páginas actuales** alojadas en el árbol nuevo (Craft, Results, Market, Data, Settings, Help) | N-10 |

**No incluye:**
- Settings en 5 niveles (se usa el Settings actual, accesible desde Settings);
- Help nuevo;
- Ctrl+K;
- Positions;
- Automatic purchases (B2a);
- contadores (B2b).

**Criterio de aceptación del MVP**, en dos pasos, porque el modo preview no escribe Data.lua y no permite publicar de verdad:
- **Paso A, en la copia con `--preview`.** Sesiones guiadas: recorrer el día completo sin efecto en el juego.
- **Paso B, real.** Solo si el PO autoriza el merge y la publicación de esa versión: uso diario con la interfaz nueva activada a mano, la clásica a un clic.

Criterios:
1. Una semana de uso diario (paso B) con 0 errores críticos.
2. Las tareas T1–T7 del prototipo en ≤ pasos que en la clásica.
3. *Golden* económico idéntico.
4. Reversión probada.
5. Aceptación expresa del PO.

---

## 9. Esfuerzo por fase

Son estimaciones en días de trabajo de desarrollo (implementación + revisión independiente + correcciones). La incertidumbre es de ±40 %. No incluyen el tiempo de prueba del PO.

| Fase | PR | Días | Complejidad | Sesiones del PO |
|---|---|---|---|---|
| 0 Cimientos | N-00…06 (7) | 9–13 | Media (N-05, N-06) | 0 (capturas automáticas) |
| 1 Vista previa | N-10…13 (4) | 10–14 | Media (protocolo de ventana) | 1 (navegar y volver a la clásica) |
| 2 MVP | N-20…24 (5) | 12–18 | **Alta** (Today, separar páginas) | 2 (uso diario una semana) |
| 3 Estructura completa | N-30…39 (10) | 19–27 | Media–alta (Settings) | 2 |
| 4 Dependientes | N-40…45 (6) | 8–14, tras cada PR económico | Media | 1 por PR económico |
| 5 Retirada | N-50 (1) | 2–3 | Baja | 1 |
| **Total** | **33 PR** | **≈60–89 días** | | ≈7–8 |

**Hasta el MVP (fases 0–2): 16 PR, ≈31–45 días**, más el tiempo de las autorizaciones y sesiones del PO.

El desglose por fase está en la tabla anterior. La 1.ª revisión señaló que la versión anterior subestimaba el esfuerzo (faltaban N-06, la ficha y el backlog); estos números ya los incluyen.

---

## 10. Riesgos principales y mitigación

| Riesgo | Mitigación |
|---|---|
| La nueva Today recomienda algo distinto a la clásica | La GUI solo reordena y etiqueta; *golden* de recomendaciones y de Data.lua |
| Desbloqueo accidental de flips automáticos | `LockedNotice` único. Prueba de bloqueo en los dos *shells*. Importar ajustes no desbloquea (#159) |
| Divergencia entre las dos interfaces durante la convivencia | Páginas reutilizadas donde no cambian, pruebas de equivalencia y retirada pronto (fase 5) |
| Pérdida de una función al separar páginas (N-22) | Prueba de inventario. Comparación fila a fila. Revisión independiente centrada en pérdidas |
| Cifras de coste incorrectas presentadas como realizadas (ECO-04) | D-04; N-44 espera a ECO-01 |
| Conflictos con B2a en la Shopping list | D-05 |
| Escalado de Windows distinto del medido en el prototipo (fuentes Linux, navegador) | N-00 y el job de Windows antes de dar por cerrado cada PR visual |
| Estados de sincronización optimistas | Modelo de 6 etapas y «loaded: unknown» (§3.4); nada verde sin recibo |
| Pruebas del PO sobre la instalación real | Copia + `--preview`, que se niega a arrancar si alguna ruta sale de la copia (§7.4), solo con autorización |
| Romper la exportación al rehacer Settings | N-06 la saca de la GUI antes; *golden* de escenarios |
| Temporizadores o bandeja duplicados al cambiar de interfaz | Protocolo `WindowHost`, cambio con reinicio de ventana y prueba específica |

---

## 11. Decisiones que necesita el PO

| Id | Decisión | Recomendación | Estado (22-12) |
|---|---|---|---|
| D-01 | Aprobar el plan y el orden de fases | Sí | **Aprobada** |
| D-02 | Convivencia: clásica por defecto hasta aceptar el MVP, después nueva con la clásica a un clic | Sí | **Aprobada** |
| D-03 | Alcance del MVP (§8) | Sí | **Aprobada** |
| D-04 | KPI de Today y Results antes de ECO-01: «Net realised profit» y «Capital at cost» usan el coste FIFO con defectos P0 conocidos (informe 46: coste 0 en ventas con sufijo; My flips atribuye cualquier venta) | **Ocultarlos** hasta que ECO-01 se fusione, con «Available after the accounting fix (ECO-01)». Mostrar solo «Cash flow 7 d» (libro de oro, exacto). Results › Profit y Trades siguen como hoy, con la etiqueta «not canonical yet» | **Aprobada** |
| D-05 | Orden con B2a en la Shopping list | Fusionar B2a (tras tu autorización) **antes** de N-24. Si B2a se retrasa, N-24 se construye sin la sección Automatic purchases y N-40 la añade | **Aprobada** |
| D-06 | «Loaded: unknown» (observación del asesor) | Aceptar §3.4: chip distinto, verbo «Check in AF-Sell, then post», sin bloqueo | **Aprobada** |
| D-07 | Pruebas en tu Windows con una copia de la carpeta de la app y `--preview` | Sí, una sesión por fase, solo cuando lo indiques | **Aprobada** |
| D-08 | Autorizar la **implementación** en PR borrador de las fases 0 y 1 (sin merge; cada merge con tu autorización al SHA) | Sí | **Aprobada** |
| D-09 | Criterio de retirada de la clásica | MVP aceptado + 2 versiones o 60 días + 0 críticos + tu decisión | **Aprobada** |
| D-10 | Job nuevo de capturas en Windows (solo bajo demanda, en ramas que no son `main`; gasta minutos de Actions). N-00 depende de esta decisión | Sí; el detalle irá en el PR antes de activarlo | **Aprobada** |
| D-11 | N-06: extraer la exportación de Data.lua de la GUI a un servicio, sin cambiar su comportamiento. Es un PR económicamente sensible | Sí, con *golden* byte a byte y revisión económica | **Aprobada** |
| D-12 | Orden de ECO-01c (pantallas del motor de lotes) respecto a la nueva UX | ECO-01c directamente en las páginas nuevas; en la clásica, solo la etiqueta «not canonical yet» | **Aprobada** |
| D-13 | UX-022 (prellenar «Pay at most» como precio pagado cambia el coste registrado) y UX-036 (diversificación del presupuesto) son **económicos** | Sacarlos del plan UX y decidirlos como cambios económicos, aparte | **Aprobada** |

---

## 12. Decisiones del 22-12 y condiciones reforzadas

Las decisiones están en [20](20_DECISIONES_PO.md) §22-12. Aquí se recoge cómo cambian el plan.

**Alcance autorizado (D-08).** Se pueden implementar en PR **borrador** solo estos PR: N-00, N-01, N-02, N-03, N-04, N-05, N-06, N-10, N-11, N-12 y N-13.

Lo que **no** autoriza:
- merge, publicación o instalación;
- datos o configuración reales;
- las fases 2–5;
- mezclar cambios económicos en PR de UX.

**Hitos de entrega:**
- **Al terminar la fase 0:** informe con PR y SHA, pruebas, revisiones independientes, riesgos residuales, capturas de referencia, esfuerzo real y estimación revisada. Después se puede continuar con la fase 1, salvo que aparezca un problema crítico que cuestione el diseño.
- **Al terminar la fase 1:** demostración navegable en PySide6 con datos ficticios, capturas comparativas y un guion de aceptación de unos 15 minutos. El PO la revisa antes de autorizar la fase 2.

**N-04 (D-04).** «Net realised profit» y «Capital at cost» se ocultan en los indicadores principales de Today y Results hasta que ECO-01 esté fusionado y verificado.
- «Cash flow 7 d» se mantiene, con su explicación: oro que entró menos oro que salió en 7 días, sin valorar el stock.
- Las pantallas históricas con cálculos FIFO llevan una advertencia visible. Esto se hace en las páginas nuevas (fase 2) y, en la clásica, con la banda de §2.1 desde N-10 (no se hizo en N-10; corregido el 23-12, ver §13).

**N-06 (D-11, condición 2 del asesor):**
1. **Inventario previo de todas las vías de exportación** y de quién las llama. Incluye `broker_export.export_after_download()`, señalado por el asesor, además de `SettingsPage.send_broker_prices`/`_export_job` y `listsync`.
2. **Referencia de comportamiento anterior a la extracción.** Se graba **antes** de tocar el código y es independiente de la función nueva:
   - datos ficticios, reloj controlado y entradas deterministas;
   - archivo Data.lua byte a byte;
   - estados de sincronización y revisiones;
   - mensajes de error;
   - efectos secundarios (archivos, metadatos, preferencias).
3. **Casos:**
   - exportación manual;
   - exportación automática tras la descarga y el recálculo;
   - añadir, editar, quitar y vaciar listas;
   - exportación al arrancar y al cerrar;
   - cambio de mercado y de presupuesto;
   - exportaciones simultáneas;
   - exportación durante un cambio de configuración;
   - una exportación antigua que termina después de una más reciente;
   - fallo de escritura y recuperación;
   - configuración incompleta o inválida;
   - base de datos ocupada;
   - bloqueo de flips automáticos.
4. Tras extraer, los mismos casos deben dar **exactamente** la misma referencia.
5. **Revisión económica independiente específica** de N-06, aparte de la revisión de código.

**N-05 (condición 3 del asesor).** Preview impide **activamente** cualquier escritura fuera de la carpeta de prueba, incluidas las rutas elegidas en diálogos. Se prueban:
- rutas absolutas y relativas;
- enlaces simbólicos y *junctions* de Windows;
- cambios de ruta después del arranque y reinicios;
- procesos secundarios (los *JobProcess*), tareas en segundo plano y operaciones al cerrar;
- el cambio entre la interfaz clásica y la nueva, que conserva el aislamiento.

Ante cualquier duda, **falla de forma segura**: no arranca, o desactiva la acción. Todas las pruebas usan instalaciones y datos ficticios.

**N-10 (condición 4 del asesor).** Cambiar entre interfaces:
- no duplica temporizadores, descargas ni importaciones;
- no pierde cambios pendientes;
- no altera decisiones económicas ni presupuestos;
- no hace exportaciones innecesarias;
- conserva las preferencias compatibles;
- si la nueva falla al arrancar, abre la clásica.

Cada punto tiene una prueba.

**N-00 (D-10).**
- Se reutiliza el workflow existente con `workflow_dispatch`, con una entrada opcional `ui_captures` (desactivada por defecto) y la condición de que la rama **no** sea `main`.
- Las compilaciones de producción, el actualizador y la publicación de artefactos **no cambian**.
- Solo datos ficticios.
- El PR incluye la estimación de minutos y de almacenamiento de artefactos.

**Ramas.** Cada PR tiene su rama (base `main`, o el PR del que depende) y una rama de integración `claude/ux-phase0-integration` en borrador. La integración solo sirve para comprobar el conjunto, igual que se hizo en la fase 1 de integridad.

## 13. Decisiones del 23-12 (revisión de la fase 1)

Detalle en [20](20_DECISIONES_PO.md) §23-12. Efecto en el plan:

1. **Desplazamiento horizontal de Today y Flips.** La reorganización definitiva de estas tablas se aplaza a **N-20 y N-23**, con un **criterio de aceptación obligatorio**: las columnas necesarias para decidir y ejecutar la acción principal se ven **sin desplazamiento horizontal** en los 9 tamaños aprobados (1280×720, 1366×768 y 1920×1080 a 100, 125 y 150 %).
   - No se reduce el tamaño de letra.
   - Se estudian prioridades de columna, ocultación progresiva, paneles de detalle y vistas compactas (propuesta en [30](30_DISENO_FASE2.md)).
   - Se miden por separado el desbordamiento de la ventana, de la página y de la tabla interior. El trabajo de capturas ya informa de los tres.
2. **Selector de interfaz.** Se aprueban la fila «Interface» en Settings de la clásica y la entrada de la bandeja. La clásica sigue siendo la predeterminada hasta que el PO acepte expresamente el MVP.
3. **generatedAt no es un recibo.** Tiene precisión de segundos y dos exportaciones pueden compartirlo. Se mantiene D-06: un ack-load solo lleva a «carga sin confirmar»; «Loaded» en verde exige un recibo inequívoco de la revisión exportada. Hay una prueba con dos exportaciones en el mismo segundo (N-12).
4. **Fallo de «Add selected» / «Add all» tras un cambio de mercado.** Se corrige en un **PR económico independiente** en borrador (#180), con su revisión económica específica y una auditoría del mismo patrón en otras pantallas (documentada, sin ampliar el alcance).
5. **Conservación de capturas.** Los artefactos `ui-captures` se guardan 14 días. Ejecutables y demás paquetes mantienen la política anterior.
6. **Trabajo de capturas.** Opciones `classic`, `new` y `both`; nunca se ejecuta automáticamente en `main`; plataforma Qt `windows` real; informe automático; ZIP con índice HTML navegable; cada comprobación indica si procede de Qt offscreen, de Windows real o si requiere prueba manual.
7. **D-04 en las dos interfaces.** Se corrige el olvido de §12 (la banda en la clásica no estaba hecha). En ambas: se ocultan los indicadores principales de beneficio realizado y capital al coste; «Cash flow, 7 d» se mantiene con explicación; las pantallas históricas afectadas llevan un aviso en lenguaje claro («Costs and profit may be wrong until an accounting fix is finished. Gold in and out (cash flow) is correct.»). Pruebas de equivalencia en las dos interfaces (`tests/test_d04.py`).

**Demo.** En preview, la sincronización aparece como «Preview · Game sync disabled», sin alarma ni botón de reintento. Los estados de sincronización se pueden ver como escenarios simulados (Data › Status › Simulate).

**Fase 2.** Solo diseño detallado ([30](30_DISENO_FASE2.md)); su implementación no está autorizada.

## 14. Decisiones del 24-12 (segunda revisión del cierre de la fase 1)

Detalle en [20](20_DECISIONES_PO.md) §24-12 y [30](30_DISENO_FASE2.md) §14.

- **Fase 1:** corregir la causa del desbordamiento de 1 px de la ayuda (sin tolerancia, sin quitar la comprobación, sin ocultar la barra), coherencia de Preview entre configuración guardada y comportamiento efectivo, tarjeta What moved compacta y desplegable. Hecho (integración 96c4dfe).
- **PR económicos autorizados (borrador, revisión económica independiente):** #180 Add selected/Add all, #181 diario de recomendaciones, #182 F8, #183 F1, #184 F6, #185 F2/F3, #186 F4/F5/F9. F7, F10 y F11 aceptados sin cambios.
- **Fase 2:** autorizados N-25 (primero), N-20, N-21, N-22, N-23 y N-24 en borrador.

**Dependencias entre PR:**

| PR | Base | Depende de / se integra con |
|---|---|---|
| #187 N-25 ColumnFit | integración fase 1 (#178) | — (lo usan N-20, N-21, N-23) |
| N-20 Today | #187 | debe incorporar #186 (región) antes de su aceptación (D-F2-06) |
| N-21 Sell queue v2 | #187 | #186 |
| N-22 páginas compartidas | #178 | #182 (F8), #186 |
| N-23 Flips | #187 + #180 | #180, #183 |
| N-24 Shopping list | #178 | #186, B2a (#165) según D-05 |
| #183 F1 | #180 | — |
| #182 F8 | main | antes o junto con #183 y #184 |
| #186 región | main | conflicto trivial con #180 (`core.region_view`) y #182 (`PortfolioPage.refresh`) |
| #181 diario | main | se fusiona sin conflicto con la integración |
