# Comparativa antes / después (v2.2 → v2.3)

La misma situación, con los mismos datos ficticios y el mismo tamaño de ventana: a la izquierda v2.2 (159b0d6), a la derecha v2.3. Es una simulación en navegador. Para regenerarla: `node herramientas/comparar.js <v2_2> <v2_3> <dir>` y luego `python3 herramientas/componer.py <dir> comparativa`.

| Imagen | Qué compara |
|---|---|
| 01_today_1366x768_150 | Today a 1366×768 al 150 %: franja Sync / Top risk / Next safe action y tres cifras frente a siete indicadores y desplazamiento |
| 02_today_1920x1080_100 | Today a 1920×1080: tarjetas que ya no se recortan |
| 03_today_syncError_1366x768_150 | Fallo de Data.lua: la recuperación es la siguiente acción |
| 04_today_oldData_1366x768_150 | Datos caducados: actualizar es la siguiente acción |
| 05_accept_arthas_then_shopping_1920 | Mismos clics (Flips → Accept → Shopping list): en v2.2 no aparece; en v2.3, una fila NEW y las etapas |
| 06_shopping_partialBuy_1366x768_125 | 140 de 220 · quedan 80 en la fila; cuatro cifras con su etiqueta |
| 07_shopping_wildSteelbloom_1280x720_100 | «60 bought before» visible en la fila a 1280×720 |
| 08_b2a_installation_dialog_1366x768_100 | Diálogo combinado (instalación + 0g→20g) frente a la instalación sola, con el límite sin cambiar |
| 09_ctrlK_arthas_1366x768_100 | Ctrl+K estático («earth») frente a búsqueda real («arthas») |
| 10_queue_invalidated_earthroot_1366x768_125 | CHECKING frente a «WAIT · checking live market…» sin precio |
| 11_item_earthroot_1366x768_150 | Ficha de Earthroot: WAIT y excepción manual separada |
| 12_positions_1920 | Aviso de demostración (FIFO, B2b) |
| 13_maintenance_1920 | Conservar / archivar / restaurar / eliminar y retención |
| 14_settings_essentials_1920 | LOCKED único frente a «Off (default)» |
