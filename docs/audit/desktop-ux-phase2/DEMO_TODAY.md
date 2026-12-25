# Demo navegable de Today (N-20) — guion de validación de 10 minutos

**Qué es.** La rama `claude/ux-n20-demo` = la rama de N-20 (`claude/ux-n20-today`,
PR #188 en borrador) + las herramientas de demo de la fase 1 (`claude/ux-phase1-demo`:
`tools/demo_new_ui.py`, `tools/demo_new_ui.bat`, `tools/demo_captures.py`), solo
fusionadas, sin cambios. Sirve para que el PO valide Today antes de seguir con la
fase 2 (30 §14: «Al terminar N-20 se entrega una demo navegable de Today»).

**Datos.** Todo es **ficticio** (`tools/ui_fake_data.py`). La demo crea una carpeta
nueva con la marca `AF-PREVIEW-COPY.txt` y arranca la app real en modo
**preview** con la interfaz nueva. En preview no se escribe nada fuera de esa
carpeta, no se descarga nada, no se escribe Data.lua y no hay ninguna conexión de
red. Tu instalación real no se toca. Al acabar, borra la carpeta.

## Update after review 1 (N-20 head `20af1a3`, N-25 head `d415d2a`)

This branch now merges N-20 `20af1a3` (which contains N-25 `d415d2a`). What
changes in the script below:

- **Preview (the demo runs in preview):** Today no longer recommends "Download
  now" / "Update market data". With old data the risk says the age and
  "Downloads are off in preview: the pages show the market data already in the
  copy." (no button).
- **Analyst view:** "Pro columns" (a table header's right-click menu) shows
  "Sells in 24 h" with values (e.g. 62 %), no longer empty.
- **Detail panel (Enter):** the Queue button is no longer listed as a value
  line; the Queue button of the panel stays.
- **Column widths:** dragging the edge of Item (or Why) on a large window no
  longer makes the table scroll sideways in a smaller one; "Reset widths" in
  the header menu still clears the width.
- **Error stage (min 6–8, Simulate › "Error (write failed)"):** Recover is the
  first card at every width, so the first Queue is lower. Measured (px to
  scroll, What moved closed / open): 1280×720@100 0 / 130, @125 62 / 218,
  @150 173 / 345; 1366×768@100 0 / 82, @125 96 / 252, @150 141 / 297;
  1920×1080@100 0 / 0, @125 0 / 0, @150 0 / 130. The Recover action itself is
  at 0 px (header and first card). Full tables, also for stale data, in
  `N20_TODAY.md`.
- **Header:** the "Next safe action" text wraps: two lines at 8 of the 9 sizes
  (one line only at 1920×1080@100), three at 1366×768@125 with Error. Design
  30 §4.1 asks for one line: please say whether this is acceptable.
- **Clicks (min 3–5, 9–10):** now counted from real mouse clicks in the test:
  2 (Queue + Open Sell queue), 2 (Review + Confirm), 1, 1, 1.
- **Differences from the prototype v2.3.1** are listed in `N20_TODAY.md`
  (card order, Buy summary, queued rows in Sell opportunities, KPI strip,
  header lines).
- Windows results (pytest, exe and captures) for this head: in PR #188.

## Cómo arrancar

En `downloader/`, con Python 3.12 o posterior y `pip install -r requirements.txt`
(o el `venv` aislado de la demo de la fase 1):

```
python tools/demo_new_ui.py --sync-scenarios     # interfaz nueva, con Data › Status › Simulate
python tools/demo_new_ui.py --classic            # la ventana clásica con los mismos datos
python tools/demo_new_ui.py --prepare-only       # solo prepara la carpeta e imprime los comandos
```

En Windows: doble clic en `downloader\tools\demo_new_ui.bat` (para ver los
escenarios de sincronización, antes `set AF_DEMO_SYNC_SCENARIOS=1`).

Para probar los tamaños, pon Windows en la resolución y escala de cada fila
(Configuración › Pantalla) o reduce la ventana a mano: los tamaños de referencia
son los 9 «espacios disponibles» del plan (§3.2), p. ej. 1280×720 al 150 % =
853×432 px lógicos.

## Guion (10 minutos)

| Min | Qué hacer | Qué debe verse | Medida (offscreen, N-20) | Prototipo v2.3.1 |
|---|---|---|---|---|
| 0–1 | Arranca la demo. La ventana nueva abre en **Today**. Deja la tarjeta «What moved» abierta. | Arriba la barra con el chip de sincronización; en Today, la cabecera: chip de sincronización (mismo texto), «Top risk» y «Next safe action». | Chip y riesgo principal: **0 px** de desplazamiento en los 9 tamaños | 0 px |
| 1–2 | Pulsa «Got it» en «What moved». | Today sube; en 1280×720 al 150 % se ven la cabecera y **3 filas** de Sell opportunities con su botón **Queue**, sin desplazar. En ventanas bajas (menos de 500 px de alto: 1280×720 al 125/150 %, 1366×768 al 150 %) los dos KPI van debajo de Sell opportunities; en las demás, debajo de la cabecera. | Primer Queue: **0 px** en los 9 tamaños (con What moved abierta: 40 px a 853×432 y 0 en los demás) | 100 px a 853×432, 68 px a 911×464, 0 en los demás (7/9) |
| 2–3 | Mira la tabla Sell opportunities en el tamaño más pequeño. | Sin barra horizontal. Se ven Decision, Item, Units, Price, Expected gold y Queue completas; la letra no se reduce. «N columns hidden · All columns» solo si falta sitio para Why/Market. | Desbordamiento ventana · página · tabla: **0 · 0 · 0** en los 9 tamaños; P1 visibles: 9/9 | — |
| 3–4 | Pulsa **Queue** en la primera fila. Luego «Open Sell queue» en el aviso. | Aviso «Added to the sell queue…» con «Open Sell queue»; la fila pasa a «In queue». La Sell queue muestra el ítem. | **2 clics** (Queue + Open Sell queue) | 2 pasos (tarea 3) |
| 4–5 | Vuelve a Today (Ctrl+1). Pulsa **Review sell list…**. | El resumen de siempre (nuevas, conservadas, omitidas, en conflicto). Cancel no cambia nada; el botón de acción dice «Queue N items». | **2 clics** (Review + Confirm) | — |
| 5–6 | Primera acción prioritaria: el botón de «Next safe action» en la cabecera. Después baja a **Priority actions**. | La cabecera repite la primera acción prioritaria con su botón (p. ej. «Open Sell queue» o «Open in My auctions»). Por debajo de 1440 px la tarjeta Priority actions va después de Sell opportunities. | Primera acción prioritaria: **0 px** (cabecera); la tarjeta, 17–117 px con What moved cerrada por debajo de 1440 px | Tarjeta después de ventas por debajo de 1440 px (igual) |
| 6–8 | Data › Status › **Simulate**: elige «Error (write failed)», vuelve a Today; luego «Pending /reload» y «Loaded: unknown (no receipt)». «Stop simulation» al acabar. | Error: «Recover: write Data.lua again» primero en cualquier ancho, las publicaciones en «Postponed», aviso en Sell opportunities. Pending: «Type /reload in the game». Loaded: unknown: «Check in AF-Sell, then post: …». En los tres, el chip dice «Simulated · …» igual en la barra, en Today y en Data › Status. | 0 recomendaciones de publicar en Saved, Writing, Pending y Error (probado) | Igual (P3a, P3e) |
| 8–9 | En Sell opportunities, selecciona una fila y pulsa **Enter**. Luego **Esc**. | Panel de detalle con todas las cifras (también las ocultas), Queue e Item sheet. Esc vuelve a la misma fila con el foco. | — | Igual (P4) |
| 9–10 | Mira **Buy opportunities** y pulsa «Open Flips ›». Abre Results › Overview. Vuelve a la clásica («Classic layout»). | Solo el resumen «N flips offered · M held back» y el aviso LOCKED; sin filas ni Accept. No hay tarjeta Investments; Results › Overview dice que llega tras ECO-01. La clásica muestra su Today de siempre. | Open Flips: **1 clic**; Open in My auctions: 1; Open Data › Status: 1 | Igual |

## Qué validar y anotar

1. ¿La tabla de ventas se ve y se puede usar en tu 1280×720 al 150 % sin
   desplazarte (con «What moved» cerrada)? ¿Y con ella abierta?
2. ¿Te basta la cabecera («Top risk» y «Next safe action») para saber qué hacer
   primero?
3. ¿El orden de las tarjetas por debajo de 1440 px (ventas primero) te sirve?
4. ¿Echas de menos algo del Today clásico? (Equivalencias: «Queue the Sell rows»
   → «Review sell list…»; menú de fila «Add to sell queue» → «Queue (Price
   Broker, live price)»; «Open the item sheet» y «Sell (posting assistant)»
   siguen en el menú de fila.)

## Lo que no es garantía

- Las medidas son de la prueba `tests/test_ux_regression.py` en Linux sin
  pantalla, con la hoja de estilo de la app (tema oscuro) y letras de Linux. La ejecución en Windows real (job `ui-captures`)
  es la que cierra el PR; sus resultados están en el PR.
- En preview la sincronización está desactivada: las etapas reales solo se ven
  como escenarios simulados (etiquetados «Simulated»).
- Las subastas «a corregir» salen del análisis de My auctions de los datos
  ficticios; si no hay ninguna, Priority actions solo muestra la cola.
- La protección de región de #186 está incorporada con su mismo patrón; la
  fusión con #186 se ha probado solo en local (ver `N20_TODAY.md`).
