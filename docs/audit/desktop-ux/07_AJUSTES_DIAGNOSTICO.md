# 07. Ajustes, diagnóstico y mantenimiento

**Estado:** propuesta del 20-12-2026. Auditoría sobre `main` `e010d83` (app 2.0.572). Sin cambios de código.
**Fuentes:** [especialistas/E_DESKTOP.md](especialistas/E_DESKTOP.md) §2 y §5 (E-05, E-15…E-20), [especialistas/A_IA.md](especialistas/A_IA.md) §1.8–1.9 y P12–P14, [12_ALTERNATIVAS.md](12_ALTERNATIVAS.md) (alternativa B) y [14_BACKLOG_UX.md](14_BACKLOG_UX.md).
**Etiquetas:** [Código] (`fichero:línea`, rutas relativas a `downloader/auction_forever/`), [Captura] (base de datos ficticia), [Especialista X], [Hipótesis].

---

## 1. Resumen

1. Hay **≈351 ajustes visibles en 13 pestañas** más una vista Simple, todos al mismo nivel: los 6–8 que mueven el oro del jugador conviven con parámetros de calibración, A/B tests y umbrales de diagnóstico. [Especialista E §2.1]
2. **Save settings no muestra qué cambia**, y uno de los ajustes (`only_my_house`, activo por defecto) borra datos de otras casas en el siguiente arranque. [Código `page_settings.py:257-259`, `config.py:82`]
3. **Los cambios sin guardar se pierden en silencio** cuando llega una descarga, termina una copia de seguridad o se pulsa F5. [Código `page_settings.py:955-1003`, `app.py:426-427`]
4. Data & health tiene **6 subpáginas para 3 preguntas**, y dos de ellas (Validation Center y parte de Sync & health) son herramientas internas de QA y del Product Owner. [Captura [data_validation](capturas/actual/1920-oscuro/data_validation.webp)]
5. La protección de acciones es **desigual**: se confirma dos veces Clear database pero no "Clear the queue", "Delete" de una compra ni la instalación de addons desde un *tile*. [Especialista E §2.4]

---

## 2. Inventario actual

### 2.1 Recuento por pestaña [Especialista E §2.1; recuento ejecutando `tuning` en el contenedor]

| Vista / pestaña | Ajustes | Para quién | Observación |
|---|---|---|---|
| **Simple** | 9 editables + 2 de solo lectura | Jugador | Duplican ajustes de Advanced; mezcla guardado inmediato (Budget, Theme, Names) y con Save |
| General | 25 + 1 acción | Configuración única | API (4), descargas (8), qué descargar (8), casas (4), Wowhead (1) |
| Files and addons | 11 + 9 acciones | Configuración única / mantenimiento | Move data, Back up now, Export/Import settings, Install ×2, Send prices now |
| Window | 5 + 1 acción | Preferencias | Incluye **"Auction house shown now"** (el selector de casa) y la lista de atajos |
| Price algorithm | 69 | Analista | Mezcla estrategia, A/B tests, "Measured chances", Wall rule, Gear |
| Duration and timing | 21 | Analista | |
| Market statistics | 9 | Analista | |
| Calibration and my results | 55 | Desarrollador / validación | Hazard, backtest, holdout, grades, journals |
| Flipping | 50 | Analista / jugador avanzado | 4–6 son estrategia diaria (min profit, capital, Kelly, Recent support) |
| My auctions and alerts | 9 | Jugador | "Data is old after", "Notify good flips" |
| Patterns and events | 5 | Analista | |
| Crafting | 41 | Analista | |
| Gold | 13 | Jugador / analista | Casi todo presentación de la página Gold |
| Background work | 29 | Diagnóstico / desarrollador | Umbrales de Sync & health, profiling, colores de *tiles* |
| **Total** | **≈351** (9 + 41 + 301) | | 13 pestañas en una sola `QTabWidget` |

[Captura [settings_advanced](capturas/actual/1920-oscuro/settings_advanced.webp)]: la cabecera muestra **7 botones** (Simple, Advanced, First-time setup…, Undo changes, Open config.json, Reload config.json, Save settings) y las 13 pestañas en una fila. [Captura [settings_settings a 1366](capturas/actual/1366/settings_settings.webp)]: pedida a 1366×768, la ventana sale de **1484×925**; la vista Simple tiene 4 grupos (Your game, Selling, Buying (flipping), Window).

### 2.2 Lo que funciona y se conserva

- Búsqueda en Advanced y el punto `●` en lo que difiere del valor recomendado (`settings_analysis.py:13,94-123`). [Código]
- Ayuda por parámetro con rango y valor recomendado (`settings_pricing.py:36-58`). [Código]
- "Compare prices" antes de guardar en Price algorithm (`settings_pricing.py:229-285`). [Especialista E §0]
- Reset por pestaña, reversible con Undo hasta guardar.
- La ventana Reconfigure de App accuracy que enlaza a la pestaña exacta. [Especialista A P14]

### 2.3 Problemas

| # | Problema | Evidencia | Backlog |
|---|---|---|---|
| S1 | Ajustes de app y parámetros del modelo mezclados en la misma fila de pestañas | [Captura] settings_advanced; A-12 | UX-017 |
| S2 | La casa de subastas aparece en 3 sitios de Settings y el selector "shown now" vive en Window | `page_settings.py:250-302` [Código]; A §1.8 | UX-014 |
| S3 | Interruptor Pro en 4 sitios | A §1.8 | UX-020 |
| S4 | Persistencia mezclada: unos se guardan al momento, otros con Save | `settings_simple.py:1-8,39-43` [Código]; texto visible "budget, theme and item names are kept at once" [Captura 1366/settings_settings] | UX-017 |
| S5 | Cambios sin guardar sobrescritos por refrescos | E-05 | UX-015 |
| S6 | Save sin diff; `only_my_house` borra datos | E-16 | UX-017, ECO-06 |
| S7 | Risk preset cambia varios ajustes de Flipping sin mostrarlos (existe `riskpreset.table()`) | E §2.1 | UX-017 |
| S8 | "Sell within" de la app (`timing_horizon`) ≠ `sellWithin` del addon | E-12 | UX-041 |
| S9 | Vocabulario estadístico sin efecto en oro ("Pull toward the region (K)", "Kelly fraction") | E §2.1 | UX-017 |
| S10 | Instalar addons exige un token de GitHub, explicado solo en Advanced | E-22 | UX-034 |

---

## 3. Niveles propuestos

La alternativa B (recomendada) fija cinco pestañas en Settings: **Essentials · Preferences · Strategy · Advanced · Files & addons**. Los niveles que E propone como *Diagnostics*, *Maintenance* y *Experimental* salen de Settings: los dos primeros van a **Data**, el tercero a **Lab** (visible solo con "Show developer tools"). Maqueta: [B · Settings › Essentials](maquetas/png/B_settings.webp) (`prototipo.html#B_settings`).

| Nivel | Pregunta del jugador | Contenido | Guardado |
|---|---|---|---|
| **Essentials** | "¿Está todo listo y cómo quiero jugar?" | Your auction house (por facción), WoW folder ✓/✗, addons instalados ✓/✗, **Automatic flips to the shopping list** (Off por defecto, también en instalaciones existentes; On solo si se cumplen las 7 condiciones de la decisión 2 del informe 45 §16, nombradas en pantalla), Flip budget, **Sell queue price by default** (Live / Minimum; Manual se elige por entrada y nunca es un modo por defecto, decisión 3), Chance to sell aimed at, Never sell crafts below cost | Con Save y diff |
| **Preferences** | "¿Cómo se ve y se comporta la ventana?" | Theme (Dark / Light / System), Item names, Text size, Analyst columns, Closing the window (Keep running in tray / Quit), notificaciones (good flips, price alerts, "New prices ready — /reload"), Show developer tools | **Al momento**, con la nota "Applies at once" |
| **Strategy** | "¿Cómo decide la app?" | Recommended price aims for (`objective`), Sell within (renombrado), Risk preset **con la tabla de lo que cambia**, Flip min profit / return, Recent support required, Data is old after, umbrales de alertas | Con Save, "Compare prices" y diff |
| **Advanced** | "Quiero tocar el modelo" | Los ≈250 parámetros de análisis restantes, con búsqueda, "Show only changed" y la línea "Effect on your gold" en cada uno | Con Save y diff |
| **Files & addons** | "¿Dónde están mis ficheros?" | Data folder, backups, rutas de AddOns y SavedVariables, token de GitHub (con "why"), Export / Import settings, Check versions, Install / update | Acciones con confirmación |
| → **Data › Maintenance** | | Move data, Delete old copy, retenciones `keep_*`, Clear database, Delete downloads, Unify auction houses | Acciones con confirmación |
| → **Data › Diagnostics** (Developer tools) | | Background work (29), umbrales de Sync & health, profiling | Oculto por defecto |

Nota (revisión [19](19_REVISION_INDEPENDIENTE.md) §4.3): el preset Risk (Careful / Normal / Bold) de Strategy cambia parámetros económicos; no forma parte de la propuesta UX y se lleva al PO como decisión ECO. La confirmación de `only_my_house` (borra datos de otras casas) es P0 y va antes de la fase 1 ([14](14_BACKLOG_UX.md) UX-017, ECO-06).
| → **Lab** (Developer tools) | | A/B tests, Measured chances, Hazard, Backtest, journals, Calibration | Solo lectura salvo modo desarrollador |

### 3.1 Reparto de las pestañas actuales

| Pestaña actual | Destino |
|---|---|
| Simple | Essentials (sin duplicados) |
| General | API keys y región → Essentials (setup); descargas → Advanced; retenciones → Data › Maintenance |
| Files and addons | Files & addons; Move/Delete old copy → Data › Maintenance |
| Window | Preferences; el selector de casa sale a la barra superior (chip "PvE Horde · EU ▾") |
| Price algorithm | Strategy (objective, sell target) + Advanced (resto) + Lab (A/B, Measured chances) |
| Duration and timing, Market statistics, Patterns and events, Crafting | Advanced |
| Calibration and my results | Lab |
| Flipping | Strategy (4–6 ajustes) + Advanced (resto) |
| My auctions and alerts | Strategy / Preferences (notificaciones) |
| Gold | Preferences (presentación) + Advanced |
| Background work | Data › Diagnostics |

Implementación: un atributo `level=` en cada `Param` de `tuning.PARAMS` permite generar las pestañas sin mover parámetros entre ficheros. [Especialista E E-15]

### 3.2 Microcopy de Settings

| Lugar | Texto propuesto |
|---|---|
| Cabecera | Botón primario único **"Save 4 changes"** (deshabilitado si no hay cambios). "Open config.json", "Reload config.json" y "First-time setup…" pasan a un menú `⋯` |
| Banner de cambios pendientes | `[!] You have 4 unsaved changes. [Review and save] [Discard]` |
| Al salir de Settings con cambios | `Leave Settings? 4 changes are not saved.` → **[Save 4 changes]** **[Discard changes]** **[Stay]** |
| Diálogo de guardado | `Save 4 changes?` + lista antes → después, con marcas: `Moves prices`, `Deletes data at next start`, `Needs /reload in game` |
| `only_my_house` | Nombre: "Keep only my auction house's data". Ayuda: "At the next start, data of the other auction houses of your faction is deleted (after a backup)." |
| Risk preset | "Normal changes 8 flip settings. [Show them]" |
| Sell within (app) | "Sell-now-or-wait advice compares the price for: 2 h / 8 h / 24 h". Ayuda: "Price Broker has its own Sell within per character; change it in the game." |
| Token de GitHub | "Addon updates need a GitHub token while the addons are private. [Why?] [How to get one]" |

---

## 4. Diagnóstico y mantenimiento: solapes

### 4.1 Qué hay hoy [Especialista A §1.9, E §2.3]

| Subpágina (Data & health) | Qué es realmente | Problema |
|---|---|---|
| Downloads (título "Download status") | Progreso de la descarga en curso | Las descargas guardadas están también en Database y en Explore › Auction browser: 3 sitios |
| Validation Center | Test Center, *evidence packages*, revisiones, **aceptación del Product Owner** | Proceso interno en la app del jugador: "Record acceptance", "sv_copy_checked_by_claude" visibles [Captura [data_validation](capturas/actual/1920-oscuro/data_validation.webp)] |
| Sync & health | 7 etapas (receipts, runs, journal) | Responde "¿está la evidencia completa?", no "¿tiene el juego mis precios?"; la pestaña se dibuja **"Sync _health"** (& como mnemónico) [Captura [data_synchealth](capturas/actual/1920-oscuro/data_synchealth.webp)] |
| In-game scans | Importación de escaneos | Correcta; el badge "N new" es rutinario |
| Log | Registro + profiling | Profiling es de desarrollador |
| Database (título "Maintenance") | Wowhead, Unify, **Events on the item charts**, ficheros, descargas, Clear | Nombre ≠ título; mezcla mantenimiento con una función de análisis |
| Results › App accuracy | Precisión del modelo, Model Lab | "[?] Arrives in G3" visible [Captura [results_accuracy](capturas/actual/1920-oscuro/results_accuracy.webp)]; "Compute readiness" duplicado con Validation Center |

### 4.2 Estructura propuesta (alternativa B)

```
Data                         Ctrl+7
 ├ Status            Blizzard → app · Game → app · App → game (one state each)
 ├ Downloads         current download + Download history (was Auction browser)
 ├ In-game scans
 ├ Addon sync        per-list state: saved / written to Data.lua / loaded (loaded only with future PR D)
 ├ Log               (profiling only with Developer tools)
 └ Maintenance       data folder, backups, retention, Unify, Clear database, Delete downloads
[Lab]  (Developer tools)   App accuracy (full) · Validation Center · Technical notes · Profiling
```
"Events on the item charts" pasa a la ficha (pestaña Chart › "Edit events…"). Data › Status se describe en [09_APP_ADDONS.md](09_APP_ADDONS.md) §5 ([B · Data › Status](maquetas/png/B_data.webp)).

El interruptor **Settings › Preferences › "Show developer tools"** está desactivado en instalaciones nuevas y activado en la del PO (UX-013). Cuestionamos, con el especialista E (E-18), la decisión previa de poner Validation Center en la navegación del producto.

---

## 5. Protección de acciones destructivas o económicas

### 5.1 Estado actual [Especialista E §2.4; Código]

| Acción | Confirmación hoy | Riesgo |
|---|---|---|
| Clear database | 2× aviso Yes/No, por defecto No | Muy alto — **bien** |
| Delete downloads, Delete old copy | 2× aviso con recuento | Alto — **bien** |
| Unify auction houses, Move data | 1× pregunta, por defecto No (Move data reinicia la app sin avisar antes) | Medio |
| Import settings… | 1× pregunta **sin botón por defecto** | Alto |
| **Save settings** | Ninguna, sin diff | Alto |
| Undo changes / Reload config.json / First-time setup | Ninguna; descartan cambios | Medio |
| Risk preset | Ninguna; no muestra qué cambia | Medio-alto |
| **Install / update addon(s)** (incluido clic en el *tile*) | Ninguna (hay copia `addon-backup`) | Medio |
| **Add the Sell rows to the sell queue** (Today) | Ninguna, en bloque | Alto (ver informe 45, hallazgo A) |
| **Clear the queue**, Remove (Sell queue) | Ninguna; no reenvía al juego | Medio |
| Remove selected (Buy list) | Ninguna (pero "Clear" y "Remove not for sale" sí confirman) | Medio |
| **Delete** purchase | Ninguna; cambia el FIFO y My flips | Medio |
| Remove / Clear craft list, Stop following | Ninguna | Bajo-medio |
| **Ctrl+Q / Quit** | Ninguna, aunque haya tareas | Medio |

Todos los diálogos usan Yes/No, aunque el sistema de diseño de los addons (doc 31 / 34 §11.2) pide "the confirm button names the action (never OK)".

### 5.2 Política única (UX-018)

| Tipo de acción | Patrón | Ejemplo de texto |
|---|---|---|
| Borra registros económicos | Diálogo con consecuencia y botón con nombre | `Delete this purchase? Profit by item and My flips will be recalculated without it.` → **[Delete purchase]** **[Cancel]** |
| Sale al juego en bloque | Vista previa con casillas | `Queue 7 items at the addon's live price? 2 "Let it expire" rows and 1 Wait are left out.` → **[Queue 7 items]** **[Cancel]** |
| Quitar un elemento reversible | *Toast* con deshacer, sin diálogo | `Removed Silk Cloth from the sell queue. Written to Data.lua — type /reload.  [Undo]` |
| Vaciar una lista que viaja al juego | Diálogo + reenvío | `Clear the sell queue (12 items)? The game keeps the old list until you type /reload.` → **[Clear 12 items]** |
| Cambia muchos ajustes | Diff | `Save 4 changes?` (ver §3.2) |
| Borra datos | Doble confirmación + copia | `Clear the database? A backup is made first (2.1 GB).` → **[Back up and clear]** **[Cancel]** |
| Instala software | Versión de → a | `Update Price Broker 2.11.3 → 2.12.0? WoW must /reload to use it. A backup of the old version is kept.` → **[Update]** |
| Salir con tareas | Nombra la tarea | `Quit and stop "Moving the data (42 %)"?` → **[Keep running]** **[Quit anyway]** |

Los números de los textos (versiones, tamaños, recuentos) son ejemplos.

Reglas: el botón destructivo nunca es primario; por defecto el foco está en la opción segura; el *toast* nunca es el único lugar de un error (C §5.4–5.7).

---

## 6. Prioridad

1. **UX-015** (no perder cambios ni selección) y **UX-018** (confirmaciones): S–M, bajo riesgo.
2. **UX-017** fase 1: diff al guardar, confirmación de `only_my_house`, tabla del Risk preset.
3. **UX-013**: "Show developer tools" y Lab.
4. **UX-032**: Data › Status y el "&&" de "Sync & health" (S).
5. **UX-017** fase 2: niveles completos con `level=`.

## 7. Trazabilidad

| Tema | Origen | Backlog |
|---|---|---|
| 351 ajustes, niveles | E-15, A-12 | UX-017 |
| Diff y `only_my_house` | E-16, E §6 | UX-017, ECO-06 |
| Persistencia mezclada | E-17 | UX-017 |
| Cambios perdidos | E-05, E-06, B-10 | UX-015 |
| Herramientas internas | E-18, A-04, B-20 | UX-013 |
| Solapes de Data & health | E-19, A-10 | UX-032 |
| Confirmaciones | E-20, E-08, C-16, A-16, B-13 | UX-018 |
| Token de GitHub | E-22, B-22 | UX-034 |
