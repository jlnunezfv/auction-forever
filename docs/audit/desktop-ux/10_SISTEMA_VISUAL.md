# 10. Sistema de diseño visual (app de escritorio)

**Estado:** propuesta del 20-12-2026. Auditoría sobre `main` `e010d83`. Sin cambios de código.
**Fuente principal:** [especialistas/C_VISUAL.md](especialistas/C_VISUAL.md) §4 (auditoría) y §5 (sistema propuesto). Coherencia con los addons: `docs/audit/31_10G2_UX_DESIGN_SYSTEM.md` (citado por C §4.7).
**Implementación de referencia:** el prototipo [maquetas/prototipo.html](maquetas/prototipo.html) implementa los tokens de color de §2 (salvo `--chart-4…6` y `--diverge-*`) en `:root[data-theme="dark"|"light"]` (botón "Light / Dark" del navegador del prototipo) y sus componentes (botones, *banners*, franja de KPIs, chips de confianza, tablas, panel L2).
**Etiquetas:** [Código] (`fichero:línea`, rutas relativas a `downloader/auction_forever/gui/`), [Captura], [Calculado] (contraste WCAG calculado sobre los hex, no medido en pantalla), [Especialista C], [Hipótesis].

Principios: **denso, sobrio, numérico, la decisión primero.** El color tiene un solo significado y siempre va acompañado de signo, icono o palabra. Nada de tarjetas grandes salvo en Today.

---

## 1. Diagnóstico del sistema actual

| Área | Hoy | Problema | Hallazgo |
|---|---|---|---|
| Contraste, tema claro | Texto blanco sobre dorado `#c8922a` en la fila seleccionada y el botón primario: **2,76:1**; dorado como texto: 2,53–2,76:1; `muted` sobre `window`: 4,43:1; bordes de campos: 1,37:1 [Calculado, C §4.1] | Falla WCAG AA (1.4.3) y 1.4.11 justo donde está la atención | C-08 · UX-030 |
| Contraste, tema oscuro | Todos los pares de texto ≥ 4,98:1 salvo el *heatmap* y colores fijos [Calculado] | Sólido; **conservar** | — |
| Colores fuera del tema | `#2e9d4f`, `#d9822b`, `#d64545` (`page_myauctions.py:287-288`, `page_home.py:185`), `color:gray` (`page_checks.py:36`) [Código] | No siguen el tema; contrastes 2,93–4,38 | C-10 · UX-043 |
| Semántica de color | El naranja significa riesgo, lento, expirado, *repost*, fallo de envío y "tu subasta"; el verde también "nueva" y "alerta" [Código, C-09] | Lo aprendido en una página se aplica mal en otra | C-09 · UX-031 |
| Tipografía | **10 tamaños** (8–18 pt) + `15px` en `item_analysis.py:40`; 12 ficheros con `setStyleSheet` inline [Código, C §4.2] | Sin escala | C-10 |
| Densidad | Tarjetas de 70–80 px, márgenes 20/16, filas de 26 px; a 768 px de alto, ≈14 filas (9–10 en Flips) [Estimación, C §4.3] | Poco contenido por pantalla | C-12 · UX-016 |
| Marcas de estado | **Seis vocabularios** (sidebar `⌂ $ + ◎ ▦ ≡ ⚙ ?`, Decision `+ – $ ✓ ! ↓ ‖ ? ↻ ★`, `● ▲ ■ ○`, `✓ ≈ – …`, `[OK] [!] [X]`, `⚠ ★ ●`) [Código, C §4.4] | "!" = consejo "Repost lower", contra la regla del addon | C-13 · UX-031 |
| Botones | "Analyse again" (refresco) como primario; 2 primarios en Settings; estilo *danger* solo en `page_tools.py` [Código] | El dorado deja de significar "la siguiente acción" | C-19 |
| Tono de fila | `set_style` tiñe la fila entera (`widgets.py:158-163`) | Se pierde jerarquía; tres capas de ruido con zebra y rejilla | C-18 |

Evidencia visual: [Today claro](capturas/actual/1920-claro/today_today.webp) frente a [Today oscuro](capturas/actual/1920-oscuro/today_today.webp); [Flips claro](capturas/actual/1920-claro/buy_flips.webp).

---

## 2. Tokens de color

Todos los pares texto/fondo están **calculados ≥ 4,5:1** salvo donde se indica. [Calculado, C §5.1]

### 2.1 Superficies, texto y acento

| Token | Claro | Contraste (claro) | Oscuro | Contraste (oscuro) | Uso |
|---|---|---|---|---|---|
| `--bg-window` | `#f4f5f7` | — | `#17191e` | — | Fondo de página |
| `--bg-surface` | `#ffffff` | — | `#1f2228` | — | Tablas, campos, paneles |
| `--bg-surface-alt` | `#f7f8fa` | — | `#24282f` | — | Zebra, cabeceras |
| `--bg-sidebar` | `#20242c` | — | `#111317` | — | El sidebar es oscuro en ambos temas |
| `--bg-sidebar-sel` | `#343a46` | — | `#2a2f39` | — | Destino activo |
| `--border` | `#d9dce1` | 1,37 (decorativo) | `#363b45` | decorativo | Divisores, rejilla |
| `--border-strong` | `#8c929c` | **3,13** sobre surface (1.4.11) | `#767d8a` | 3,85 | Contorno de campos y bordes enfocables |
| `--text` | `#1d2129` | 16,1 | `#e6e8eb` | 12,98 | Texto |
| `--text-muted` | `#5f6673` | 5,78 / 5,30 window | `#9aa1ac` | 6,12 / 5,68 alt | Metadatos, valores teóricos |
| `--text-disabled` | `#8c929c` | — | `#6b7280` | 3,30 | **Nunca** la única señal |
| `--text-on-sidebar` | `#d6d9df` | 11,0 | `#c9cdd4` | — | |
| `--accent` | `#c8922a` | — | `#e0a93b` | — | Dorado de marca: **solo rellenos** (primario, subrayado, anillo de foco) |
| `--accent-fg` | `#1d2129` | **5,84** (antes blanco: 2,76) | `#17191e` | 8,30 | Texto sobre el acento |
| `--accent-text` | `#8a5a00` | 5,93 / 5,43 window | `#e0a93b` | 7,52 | Dorado **como texto** (pestaña activa, enlaces) |
| `--selection-bg` / `--selection-fg` | `#fbe7b5` / `#1d2129` | 13,2 | `#3a3020` / `#e6e8eb` | 10,54 | Fila seleccionada (fondo pálido; el tono de celda sigue visible) |
| `--pick-bg` | `#ffe680` | 12,97 | `#5c4a0a` | 7,01 | Filas elegidas por el Budget picker |

### 2.2 Semánticos y gráficos

| Token | Claro | Contraste | Oscuro | Contraste | Significado único |
|---|---|---|---|---|---|
| `--positive` / `-bg` | `#1f7a3a` / `#e3f4e7` | 5,38 / 4,70 | `#5cc77a` / `#1d3a26` | 7,52 / 5,88 | Ganas o va bien (beneficio realizado, se vende, BUY/SELL) |
| `--warning` / `-bg` | `#a14a00` / `#fdebd3` | 6,01 / 5,15 | `#f0a03c` / `#3f2c12` | 7,44 / 6,20 | Requiere atención (dato viejo, near miss, WAIT, riesgo) |
| `--negative` / `-bg` | `#b42318` / `#fde2e0` | 6,57 / 5,36 | `#f27066` / `#43201e` | 5,53 / 4,98 | Pierdes o error (pérdida, fallo, bloqueado) |
| `--info` / `-bg` | `#1d5fd1` / `#e6eefc` | 5,82 | `#7aa7ff` / `#1e2a44` | 6,68 | Información o pendiente (esperando /reload) |
| `--chart-1…6` | `#2563eb #c2410c #0f766e #7c3aed #9a6700 #be185d` | 4,87–6,04 | `#338ced #e76624 #00a888 #9887ef #d28e05 #e24d8b` | 4,3–5,8 | Series categóricas (≥ 3:1 como objeto gráfico) |
| `--chart-volume` | `#8c929c` | 3,13 (antes 1,76) | `#5a6170` | — | Barras de volumen |
| `--diverge-neg` / `-pos` | `#2563eb` / `#c2410c` | — | `#7aa7ff` / `#f0a03c` | — | *Heatmap*: más barato (azul) / más caro (naranja); **no rojo/verde** |

Reglas fijas:
- **Tu subasta** no lleva color: icono "◆ You" + `--accent-text`.
- **Cancelada o expirada**: `--text-muted` + palabra, no naranja.
- **Nueva** en el navegador de subastas: chip neutro "NEW", no verde.
- **Valor teórico** ("Paper value"): siempre `--text-muted`, nunca verde (ver [06](06_DECISION_ECONOMICA.md) §3).
- Prohibido `#[0-9a-f]{6}` fuera de `theme.py`, con un test (C-10).

---

## 3. Tipografía

| Token | Tamaño | Uso |
|---|---|---|
| `--fs-xs` | 8 pt | Etiquetas de grupo del sidebar, *badges* |
| `--fs-sm` | 9 pt | Metadatos *muted*, líneas de fuente, chips |
| `--fs-base` | 10 pt | Cuerpo, celdas, campos, botones |
| `--fs-md` | 11 pt | Títulos de sección dentro de la página, ítems del sidebar |
| `--fs-lg` | 13 pt | Título de página (antes 16 pt), línea de decisión de la ficha |
| `--fs-xl` | 15 pt | Valor de KPI en la franja (único sitio) |

- Familia: `"Segoe UI", system-ui, sans-serif`; números con `tabular-nums` (los dígitos de Segoe UI ya son tabulares).
- Pesos: 400 y 600. Interlineado 1,2 (compacto) y 1,35 (base).
- De **10 tamaños a 6**. Sin `px` ni tamaños inline: todo por `objectName` en `STYLE`.
- El tamaño base debe partir de `QApplication.font()` y escalar con Preferences › "Text size" (90–150 %) ([08](08_ESCRITORIO_ACCESIBILIDAD.md) §4).

## 4. Espaciado y tamaños

| Token | Valor | Antes | Nota |
|---|---|---|---|
| `--sp-1…6` | 2 · 4 · 8 · 12 · 16 · 24 px | — | Igual que la escala xs…xl de los addons |
| `--page-pad` | 12 16 8 16 px | 16 20 12 20 | |
| `--gap-block` | 8 px | 10 | |
| `--row-h` | 24 px (22 en "Compact") | 26 | Debe escalar con `fontMetrics` |
| `--header-h`, `--control-h` | 26 px | — | Campos, botones, combos |
| `--radius-sm` / `--radius-md` | 3 / 4 px | 6–8 | Más plano, más denso |
| `--sidebar-w` | 200 px, plegable a carril de iconos por debajo de 1440 px | 210 fijo | |
| `--min-window` | 1280×720 | ≈1413×891 efectivo [Captura] | Ventana inicial: 90 % del área disponible |

---

## 5. Componentes

| Componente | Especificación | Hoy |
|---|---|---|
| **Botón primario** | Fondo `--accent`, texto `--accent-fg`, peso 600. **Uno por vista**, con un verbo que nombra la siguiente acción; nunca un refresco | "Analyse again" primario; 2 primarios en Settings |
| Secundario | Fondo `--bg-surface`, borde `--border-strong`, texto `--text` | |
| **Destructivo** | Texto `--negative`, borde `--border-strong`. **Nunca primario**; siempre confirma | Solo en `page_tools.py` |
| *Ghost* | Sin borde, texto `--accent-text`: "More ▸", iconos | |
| Estados de botón | `:hover` borde `--accent`; **`:focus` anillo 2 px `--accent`** (hoy no existe); `:pressed` `--bg-surface-alt`; `:disabled` `--text-disabled` + motivo en *tooltip*; `:checked` `--selection-bg` (hoy usa el color del sidebar) | |
| Fila seleccionada | `--selection-bg` + borde izquierdo 2 px `--accent`; el tono de celda sigue visible | Blanco sobre dorado, 2,76:1 |
| **Franja de KPIs** | Una línea de 28–32 px: `Label  Value · Label  Value`; etiqueta `--fs-sm` *muted*, valor `--fs-base` 600; clicable con subrayado | Tarjetas de 70–80 px |
| *Banner* | Una línea: icono + texto + **una** acción a la derecha; fondos `-bg` semánticos | Texto suelto en naranja fijo |
| Chip | 18 px, `--fs-sm`, borde `--border-strong`: filtros activos, Confidence A/B/C, NEW, You | |
| Chip de decisión | Verbo en mayúsculas dentro de un recuadro con color semántico: `BUY` `SELL` `WAIT` `REPOST` `KEEP` `SKIP` | Icono + verbo (`widgets.py:40-54`) — conservar el principio |
| Panel de detalle L2 | 360 px a la derecha, plegable, recuerda su estado (`prefs["splitters"]`) | No existe (ver [06](06_DECISION_ECONOMICA.md) §4) |
| Tabla | Color en la **celda** que lo motiva, no en la fila; sin rejilla vertical; primera columna fija; orden por defecto visible ("Recommended order") | Fila teñida; rejilla + zebra |

## 6. Estados

| Estado | Patrón |
|---|---|
| Cargando (primera vez) | Esqueleto de 6 filas en `--bg-surface-alt` y "Loading flips…" en la cabecera de la tabla |
| Actualizando | Se conservan las filas; "Updating…" *muted* en la cabecera |
| Vacío | **Qué** + **por qué** + **acción** (ya existe en casi todas las tablas; conservar) |
| Aviso | *Banner* `[!]` con la acción |
| Error | *Banner* `[X]` en `--negative` con el motivo y "Retry" / "Open log"; nunca una excepción cruda (UX-026) |
| Éxito | *Toast* no modal abajo a la derecha, 4 s: `[OK] Added 3 items to the buy list  [Undo]`. Sustituye a escribir en el contador (C-20) |
| Dato no disponible | "—" en `--text-muted` con *tooltip* "Not estimated: <reason>". Nunca "" ni 0 |
| **Dato viejo** | Banda `[!] Data 3 h 12 min old` + valores derivados en *muted* + sufijo "(old data)" en Decision + acciones de compra deshabilitadas con motivo ([B_stale](maquetas/png/B_stale.webp)) |
| Estimado frente a observado | "~" delante del valor en la ficha; en tablas lo dice la cabecera ("Expected", "(est.)") |
| Bloqueado | Chip `SKIP` + "— not shown" en las columnas de beneficio ([B_blocked](maquetas/png/B_blocked.webp)) |

## 7. Marcas de estado unificadas con los addons

| Estado | Glifo en la app | ASCII (addon / export) | Color |
|---|---|---|---|
| OK / Ready | ✓ | `[OK]` | positive |
| Info | i | `[i]` | info |
| Pending | … | `[...]` | info |
| Attention | ! | `[!]` | warning |
| Blocked / Failed | ✕ | `[X]` | negative |
| Unknown | ? | `[?]` | muted |
| Off | – | `[-]` | muted |

- Los **consejos** (Decision) no reutilizan estas marcas: van como chip de verbo. "Repost lower" deja de usar "!" (regla del addon §4.2: WAIT naranja sin `[!]`).
- Los iconos del sidebar pasan a un juego SVG monocromo de 16 px con licencia compatible [Hipótesis: hoy no hay SVG en el repo].
- Nombres de token alineados con `Style.lua` del addon (ok / warning / error / info), cuyos valores oscuros ya son muy próximos (C §4.7).

## 8. Patrones

| Patrón | Regla |
|---|---|
| Confirmación | Diálogo que dice **qué cambia, cuánto dura y cómo deshacer**, con botón que nombra la acción ("Clear 12 items"); para quitar un elemento, *toast* con Undo. Detalle en [07](07_AJUSTES_DIAGNOSTICO.md) §5.2 |
| Ayuda contextual | *Tooltip* de cabecera de 3 líneas como máximo; "More ▸" en el subtítulo (conservar); enlaces a "Formulas & methodology §N"; F1 abre la ayuda de la página |
| Navegación | Sidebar (destinos) → subnav (subpáginas) → como máximo **un** nivel de pestañas en la página |
| Ficha de ítem | 1) cabecera de una línea con chips; 2) **línea de decisión** que manda sobre las pestañas; 3) franja de términos siempre visible (no Pro); 4) pestañas Sell · Chart · Order book · Analysis · Compare; un solo primario ([B_item](maquetas/png/B_item.webp)) |
| Tabla + filtros | `[Search…] [chips] ··· [N of M items] [Simple | Analyst]` igual en todas; "Only profitable" siempre casilla |
| Formato de números | Dinero completo por unidad; totales ≥ 1.000g abreviados con valor completo en *tooltip*; signo `+` / `−` (U+2212) en cambios; probabilidades "> 99 %" / "< 1 %"; fechas `Dec 20 14:30` (C §2.3) |
| Gráficos | Leyenda fuera; ejes *muted* 9 pt; rejilla `--border`; banda "usual" al 8 %; línea discontinua del precio recomendado u objetivo |
| Barra de contexto | Tres señales con texto + punto ([09](09_APP_ADDONS.md) §4) |

---

## 9. Implementación en PySide6

1. **Un solo origen de verdad:** los diccionarios `LIGHT`/`DARK` de `theme.py` se renombran a los tokens de §2 (manteniendo alias temporales para no romper `colors()`), y `STYLE` se genera a partir de ellos. [Código `theme.py`]
2. **Sin estilos inline:** los 12 ficheros con `setStyleSheet` pasan a `objectName` + regla en `STYLE`.
3. **Test de estilo:** prohibir hex fuera de `theme.py` y `px` en tamaños de fuente.
4. **Tono por celda:** `cell_tone(col, row)` en el modelo en lugar de `set_style` por fila (riesgo medio: toca todas las páginas; C-18).
5. **Orden:** primero el tema claro (UX-030, S, bajo riesgo: solo cambia `LIGHT` y los usos de `accent` como texto), luego marcas y semántica (UX-031), luego densidad y franja de KPIs (UX-016), y por último el tono por celda.
6. **Comprobación:** el prototipo sirve de referencia visual de cada token; las capturas reales del tema claro deben repetirse tras el cambio y medir el contraste en pantalla (no se ha medido; solo calculado).

## 10. Lo que se conserva

- El tema oscuro (texto ≥ 4,98:1). Decision con icono + verbo. Tendencias con ▲▼ además del signo.
- Formato de dinero con plata y cobre de 2 dígitos, alineado a la derecha; exportación numérica.
- Estados vacíos que explican qué hacer. Subtítulo de una línea + "More ▸". Subnav con subrayado de acento.
- Gráficos de oro en azul/naranja para ingresos/gastos (no rojo/verde). [Especialista C §8]

## 11. Trazabilidad

| Tema | Origen | Backlog |
|---|---|---|
| Contraste del tema claro | C-08 | UX-030 |
| Semántica de color y marcas | C-09, C-13, C-18 | UX-031 |
| Densidad y tamaño mínimo | C-12, E-01 | UX-016 |
| Colores fuera del tema, pulido | C-10, C-19, C-20, C-21 | UX-043 |
| Formatos e incertidumbre | C-06, C-07, C-22 | UX-039 |
| Columnas Simple/Analyst | C-01, C-03 | UX-020 |
