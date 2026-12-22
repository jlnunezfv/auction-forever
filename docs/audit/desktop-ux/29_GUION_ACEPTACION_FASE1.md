# Guion de aceptación de la fase 1 (unos 15 minutos)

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
6. Con un `AuctionForever.exe` de esta rama: `demo_new_ui.bat --prepare-only` imprime la orden `"AuctionForever.exe" --preview "<carpeta>"`. El exe debe estar en otra carpeta.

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
| 7 | 1:30 | Abre **Data › Status** y mira el chip de sincronización de la barra superior. | El chip y la página muestran el mismo texto, en preview **«Data.lua not written — Retry»**, porque aquí no se escribe nada. **Nunca** aparece «Loaded ✓» en verde. «Open Sell queue» sigue visible y lleva a la cola. | ☐ |
| 8 | 1:00 | Compara las capturas `06_status_loaded`, `07_status_unknown` y `08_status_error`. | Solo la 06, con el recibo del addon para la revisión exportada, está en verde. La 07 («I typed /reload», sin recibo) dice «load not confirmed» y propone comprobar en AF-Sell. La 08 muestra el error y «Retry» (**D-06**). | ☐ |
| 9 | 1:30 | **D-04.** Mira las tarjetas de Today y de Results › Overview. Pasa el ratón por «Cash flow». Abre también Results › Profit, Results › Trades y Sell › Inventory. | No aparecen «Profit made» (beneficio neto realizado) ni «Not yet made» (capital a coste). Sí aparece **«Cash flow, 7 d»**, con la explicación: oro que entró menos oro que salió, sin valorar el stock. En las pantallas FIFO hay una banda amarilla «Not canonical yet · costs wait for the accounting fix (ECO-01)». | ☐ |
| 10 | 2:00 | **Cambio a la clásica.** Ve a Settings › Essentials, cambia un valor y **no** guardes. Pulsa «Back to the classic layout», luego **Cancel**. Guarda o deshaz el cambio, repite y acepta. | Primero avisa de que los cambios de Settings sin guardar se perderán. Cancel no cambia nada. Al aceptar, la app se reinicia sola en unos segundos con la ventana **clásica**, la banda PREVIEW y los mismos datos. La Sell queue tiene Silk Cloth y Earthroot y la lista de compra, Goldthorn. | ☐ |
| 11 | 1:30 | En la clásica, ve a Settings › Window, fila **«Interface»**, y pulsa «Try the new layout». La misma entrada está en el menú del icono de la bandeja. | Vuelve la ventana nueva en la última página vista. Nada perdido. En **Data › Status**: misma etapa, sin escritura nueva de Data.lua y sin revisión nueva (**no se exporta**). | ☐ |
| 12 | 1:30 | **Tamaños.** Estrecha la ventana por debajo de unos 1440 px de ancho y después de 960 px. Llévala a unos 853×432. Abre «Back to the classic layout» y pulsa No. | Por debajo de 1440 px, la barra lateral pasa a iconos. Por debajo de 960 px se abre con ☰ como capa encima. Las pestañas y los botones que no caben van a «⋯». Ningún destino desaparece. El diálogo cabe y sus botones se ven. Compara con las capturas `*_853x432.png`: la clásica no baja de su tamaño mínimo. | ☐ |
| 13 | 1:00 | **Aislamiento.** Pasa el ratón por «Download now» o pulsa Ctrl+D. Revisa también la instalación del addon en Settings › Files & addons. Al cerrar, mira la carpeta de la demo. | Los botones están desactivados y dicen **«Disabled in preview»**. Los campos de carpetas son de solo lectura. Solo cambió la carpeta de la demo (`prefs.json`, log y `preview-tmp`). El juego, la instalación real y sus SavedVariables quedan intactos. | ☐ |

**Criterio de aceptación:** 13 de 13 OK. Anota cualquier desviación con el paso, el tamaño de ventana y la escala de Windows.

## Límites conocidos

- Las páginas siguen siendo las de hoy, alojadas en el árbol nuevo. Las páginas propias (Today v2, Sell queue v2, Flips…) llegan en la fase 2.
- En preview la etapa de sincronización es siempre «Data.lua not written» porque no se escribe nada. Las etapas «Loaded ✓» y «loaded: unknown» solo se ven en las capturas.
- La ventana clásica **no cambia** en la fase 1: no tiene la banda ECO-01 y sigue mostrando «Profit made» y «Not yet made». El plan, §12 N-04, pedía la banda también en la clásica desde N-10. **Hay que confirmarlo.**
- La clásica no baja de su tamaño mínimo (unos 1413×891 con estos datos), así que no cabe en 1366×720 ni en 853×432. Las capturas lo indican.
- Las capturas se hicieron fuera de pantalla, en Linux, a escala 1. Las de Windows real a 125 % y 150 % se hacen con el job `ui-captures` (ver más abajo).

## Decisiones abiertas para el PO

1. **Tablas de Flips y Today en tamaños pequeños.** Todavía se desplazan en horizontal. ¿Se pospone a N-20/N-23 o se exige ya?
2. **Settings › Window en la clásica.** Gana la fila «Interface» y una entrada en el menú de la bandeja para probar la nueva. ¿Se acepta este cambio visible en la clásica?
3. **«generatedAt» del ack-load.** ¿Se acepta como recibo real de carga? Hoy **no** se usa: solo cuenta el recibo del addon para la revisión exportada.
4. **Fallo previo de «Add selected» al cambiar de mercado.** Es económico y va en un PR aparte, fuera de la fase 1. ¿Se prioriza?
5. **Regla de conservación de `clean-artifacts` para `ui-captures`.** Hoy se borra en menos de 24 h. ¿Se conserva más tiempo?
6. **Capturas de CI.** Solo cubren la ventana clásica. Añadir una entrada `shell` al job `ui-captures` cambiaría el workflow. ¿Se autoriza?
7. **Banda ECO-01 y tarjetas D-04 en la ventana clásica.** Ver los límites conocidos.
