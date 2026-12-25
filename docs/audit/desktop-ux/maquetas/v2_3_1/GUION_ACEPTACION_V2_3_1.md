# Guion de aceptación v2.3.1 (unos 10 minutos)

Abre `ABRIR_PROTOTIPO.html` (funciona sin red). Todos los datos son ficticios.

- Elige el escenario en la barra inferior o con el selector de la portada.
- El tamaño de ventana y la escala se eligen en el panel lateral (por ejemplo, 1366×768 al 150 %).
- Para empezar de cero cada paso, cambia de escenario.

| # | Pasos | Resultado esperado | OK |
|---|---|---|---|
| 1 | Recent, 1366×768 al 150 %, Today | Debajo de Breakdown aparece primero **Sell opportunities**, con el primer «Queue» visible o a menos de 100 px. Tab desde Breakdown llega a las filas de venta antes que a las acciones. | ☐ |
| 2 | Recent, 1920×1080 al 100 %, Today | Diseño ancho de siempre: acciones, riesgos y compras arriba. Ventas visibles sin desplazarse. | ☐ |
| 3 | Recent: Flips › Arthas' Tears › Accept › Shopping list › «Change limit…» | El campo empieza en **0**. «Before 0c». | ☐ |
| 4 | Escribe 5 y espera 3 s | Sigue en **5**, con el cursor en el campo. «After 5g 00s 00c». Confirm deja **5g** y el registro dice «0c → 5g». | ☐ |
| 5 | Change limit: prueba vacío, -3, 2,5, 1.000 y 0.00001 | Vacío, -3, 1.000 y 0.00001 se rechazan con un mensaje y Confirm desactivado. 2,5 da 2g 50s. Nunca se redondea. | ☐ |
| 6 | «Choose installation…», elige una y espera 3 s | La elección se mantiene. Confirmar no cambia el límite. | ☐ |
| 7 | Sync error, Today | La acción siguiente es «Recover: write Data.lua again». No hay «Post…» entre las acciones: está en **Postponed**, con «Open Sell queue (information)». La tarjeta de ventas avisa de que Queue no llega al juego. | ☐ |
| 8 | Recent: acepta dos flips y pulsa «Queue» en una venta. Data › Addon sync | «Changes not yet in the game (3)», con las tres entradas listadas. | ☐ |
| 9 | Recent: pulsa «Queue» y recarga el navegador (F5) mientras pone «Writing» | Tras la recarga reanuda y acaba en «Written · /reload». La entrada aparece una sola vez. | ☐ |
| 10 | Partial buys, 1366×768 al 150 %, Shopping list. Tab hasta Wild Steelbloom y Enter | El detalle aparece dentro del área visible, con el foco en su título. Esc lo cierra y vuelves a la fila, con el mismo desplazamiento. | ☐ |
| 11 | Manual, Today | Top risk: **Earthroot, manual price … 16 d ago**, con «Open in Sell queue». Los depósitos perdidos no están entre los riesgos; aparecen en Breakdown y en Results. Earthroot sigue en **WAIT** en la cola. | ☐ |
| 12 | Cualquier escenario, Shopping list y Settings | «Automatic flips: LOCKED» visible. | ☐ |

**Criterio de aceptación:** 12 de 12 OK.

Anota cualquier desviación con el escenario, el tamaño y la escala.
