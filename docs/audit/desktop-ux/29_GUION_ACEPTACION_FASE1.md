# Guion de aceptación de la fase 1 (unos 15 minutos)

**Versión 2 (23-12).** Recoge las decisiones del PO del 23-12: indicación de preview en la sincronización, escenarios simulados, D-04 también en la clásica, selector aprobado. Rama de la demo: `claude/ux-phase1-demo`.

Demostración navegable de la nueva estructura (N-10 a N-13, rama de integración `claude/ux-phase1-integration`, PR #178) sobre una **instalación ficticia**. Todos los datos son inventados.

## Preparación (1 min)

1. Requisitos: Python 3.12 o superior y, una sola vez, en la carpeta `downloader`: `pip install -r requirements.txt`.
2. Rama `claude/ux-phase1-demo`. Doble clic en `downloader\tools\demo_new_ui.bat` (o `python tools\demo_new_ui.py` desde `downloader`).
3. La herramienta crea una **carpeta nueva** (temporal) con:
   - la base de datos ficticia de `tools/ui_fake_data.py`;
   - `config.json` con claves ficticias y las **carpetas del juego vacías**;
   - el marcador `AF-PREVIEW-COPY.txt`.
4. Arranca la app real en modo preview (`--preview <carpeta>`) con la interfaz nueva. Anota la ruta de la carpeta que imprime: es la única que puede cambiar.
5. Para comparar con la clásica sobre los mismos datos: `demo_new_ui.bat --classic`.
6. Para ver los estados de sincronización simulados: `demo_new_ui.bat --sync-scenarios` (o, en la app, Settings › Show developer tools).
7. Con un `AuctionForever.exe` de esta rama: `demo_new_ui.bat --prepare-only` imprime la orden `"AuctionForever.exe" --preview "<carpeta>"`. El exe debe estar en otra carpeta.

Capturas comparativas (clásica a la izquierda, nueva a la derecha): `capturas/INDEX.md`.

## Pasos

| # | Min | Qué hacer | Resultado esperado | OK |
|---|---|---|---|---|
| 1 | 0:30 | Mira la ventana nada más abrir. | Banda roja arriba: **«PREVIEW · nothing is written to the game»**. Ventana nueva: barra superior, barra lateral y pestañas de subpágina. | ☐ |
| 2 | 1:00 | Lee la tarjeta **What moved** de Today. | Lista Ctrl+4 → Craft, Ctrl+5 → Results, Ctrl+6 → Market, Ctrl+7 → Data, Ctrl+8 → Settings y F1 → ayuda de la página. Botones «Got it» y «Keep classic shortcuts». | ☐ |
| 3 | 1:30 | Recorre la barra lateral: Today, Sell, Buy, Craft, Results, Market, Data, Settings y Help. Abre todas las pestañas de Sell, Buy, Results y Data. | Cada destino muestra sus subpáginas como pestañas (Sell: My auctions, Inventory, Sell queue; Results: Overview, Trades, Profit, Gold ledger; Data: Status, Downloads, In-game scans, Addon sync, Log, Maintenance). **Lab** no aparece. No hay pantallas vacías ni errores. | ☐ |
| 4 | 1:00 | Pulsa **Ctrl+5**. Después pulsa **Got it** en la tarjeta What moved. | Ctrl+5 abre Results y aparece un aviso breve: «Ctrl+5 now opens Results. … is Ctrl+6». La tarjeta se cierra y no vuelve tras reiniciar. | ☐ |
| 5 | 1:30 | Ve a Sell › Sell queue y pulsa **F1**. Después pulsa **Ctrl+/**; en teclado español, **Ctrl+Shift+7**. | F1 abre la ayuda de la página mostrada. Ctrl+/ abre **Help › Shortcuts** con la tabla de atajos. | ☐ |
| 6 | 0:30 | Escribe «Earth» en la búsqueda de la barra superior (Ctrl+K) y pulsa **Esc**. | Esc solo saca el foco del campo: el texto sigue y la página no cambia. | ☐ |
| 7 | 1:30 | Abre **Data › Status** y mira el chip de sincronización de la barra superior. | El chip y la página muestran, en gris y sin alarma, **«Preview · Game sync disabled»**: en preview no se escribe Data.lua. No hay botón «Retry» ni «Data.lua not written». **Nunca** aparece «Loaded ✓» en verde. «Open Sell queue» sigue visible y lleva a la cola. | ☐ |
| 8 | 2:00 | Arranca con `--sync-scenarios` (o activa Settings › Show developer tools). En Data › Status pulsa **Simulate ▾** y prueba Error, Pending /reload, Loaded: unknown y Loaded (valid receipt). Termina con «Stop simulation». | Cada texto empieza por **«Simulated»** y una nota dice que no se lee ni escribe nada. Solo «Loaded (valid receipt)» está en verde. «Loaded: unknown» dice «load not confirmed» y propone comprobar en AF-Sell. En Error, «Retry» aparece **desactivado**. Al parar, vuelve «Preview · Game sync disabled» (**D-06**). Compara también las capturas `07_status_loaded`, `08_status_unknown` y `09_status_error`, hechas fuera de preview. | ☐ |
| 9 | 1:30 | **D-04, ventana nueva.** Mira las tarjetas de Today y de Results › Overview. Pasa el ratón por «Cash flow, 7 d». Abre también Results › Profit, Results › Trades y Sell › Inventory. | No aparecen «Profit made», «Not yet made», «Money won / lost» ni «Profitability». Sí aparece **«Cash flow, 7 d»**, con la explicación: oro que entró menos oro que salió, sin valorar el stock. En las pantallas con costes hay un aviso: **«Costs and profit may be wrong until an accounting fix is finished. Gold in and out (cash flow) is correct.»**, con una línea sobre lo provisional en esa pantalla. | ☐ |
| 10 | 2:00 | **Cambio a la clásica.** Ve a Settings › Essentials, cambia un valor y **no** guardes. Pulsa «Back to the classic layout», luego **Cancel**. Guarda o deshaz el cambio, repite y acepta. | Primero avisa de que los cambios de Settings sin guardar se perderán. Cancel no cambia nada. Al aceptar, la app se reinicia sola en unos segundos con la ventana **clásica**, la banda PREVIEW y los mismos datos. La Sell queue tiene Silk Cloth y Earthroot y la lista de compra, Goldthorn. | ☐ |
| 11b | 1:30 | **D-04, ventana clásica.** Ya en la clásica (paso 10), antes del paso 11, mira la portada, las ganancias (Profit), lo que tienes en las bolsas y My flips. | Las mismas tarjetas ocultas y el mismo aviso que en la nueva, en las pantallas equivalentes. «Made in 7 days» se llama ahora **«Cash flow, 7 d»**. Las columnas de las tablas siguen visibles bajo el aviso. | ☐ |
| 11 | 1:30 | En la clásica, ve a Settings › Window, fila **«Interface»**, y pulsa «Try the new layout». La misma entrada está en el menú del icono de la bandeja. | Vuelve la ventana nueva en la última página vista. Nada perdido. En **Data › Status**: misma etapa, sin escritura nueva de Data.lua y sin revisión nueva (**no se exporta**). | ☐ |
| 12 | 1:30 | **Tamaños.** Estrecha la ventana por debajo de unos 1440 px de ancho y después de 960 px. Llévala a unos 853×432. Abre «Back to the classic layout» y pulsa No. | Por debajo de 1440 px, la barra lateral pasa a iconos. Por debajo de 960 px se abre con ☰ como capa encima. Las pestañas y los botones que no caben van a «⋯». Ningún destino desaparece. El diálogo cabe y sus botones se ven. Compara con las capturas `*_853x432.png`: la clásica no baja de su tamaño mínimo. | ☐ |
| 13 | 1:00 | **Aislamiento.** Pasa el ratón por «Download now» o pulsa Ctrl+D. Revisa también la instalación del addon en Settings › Files & addons. Al cerrar, mira la carpeta de la demo. | Los botones están desactivados y dicen **«Disabled in preview»**. Los campos de carpetas son de solo lectura. Solo cambió la carpeta de la demo (`prefs.json`, log y `preview-tmp`). El juego, la instalación real y sus SavedVariables quedan intactos. | ☐ |

**Criterio de aceptación:** 14 de 14 OK (pasos 1 a 13 y 11b). Anota cualquier desviación con el paso, el tamaño de ventana y la escala de Windows.

## Límites conocidos

- Las páginas siguen siendo las de hoy, alojadas en el árbol nuevo. Las páginas propias (Today v2, Sell queue v2, Flips…) llegan en la fase 2.
- Las tablas de Today y Flips todavía se desplazan en horizontal en tamaños pequeños. Por decisión del PO, se corrige en N-20/N-23 con un criterio de aceptación obligatorio (ver doc 30).
- En la ventana nueva, las filas de filtros anchas ahora pasan a varias líneas en lugar de desbordar la página: cambia su alineación. Conviene mirarlo.
- La clásica no baja de su tamaño mínimo (unos 1413×891 con estos datos), así que no cabe en 1366×720 ni en 853×432. Las capturas lo indican.
- La ejecución en Windows real se hace a 100 % del sistema y emula 125 % y 150 % con `QT_SCALE_FACTOR`. La escala real de Windows, varios monitores, la barra de tareas en otra posición, el teclado y el lector de pantalla requieren una prueba manual (el índice HTML lo indica fila por fila).

## Decisiones del PO aplicadas (23-12)

1. Tablas de Today y Flips: aplazado a N-20/N-23, criterio obligatorio.
2. Fila «Interface» y entrada de la bandeja en la clásica: aprobadas. La clásica sigue siendo la predeterminada.
3. generatedAt no es un recibo: D-06 se mantiene; prueba de dos exportaciones en el mismo segundo.
4. «Add selected» / «Add all» tras cambiar de mercado: PR económico aparte (#180).
5. `ui-captures` se conservan 14 días.
6. El job de capturas cubre `classic`, `new` y `both`.
7. D-04 en las dos ventanas (pasos 9 y 11b).
