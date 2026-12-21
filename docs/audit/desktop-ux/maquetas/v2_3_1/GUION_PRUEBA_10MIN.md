# Guion de prueba de 10 minutos para el PO (prototipo v2.3)

Abre `ABRIR_PROTOTIPO.html`. Todos los datos son ficticios. Las acciones simuladas solo cambian el prototipo en esta pestaña. Al cambiar de escenario se reinician.
Anota en cada paso: **sí / no / dudas**.

| # | Min | Qué hacer | Qué deberías ver |
|---|---|---|---|
| 1 | 1 | Panel izquierdo: Resolution 1366×768, scale 150 %. Pantalla Today. | Sin desplazar: Sync, Top risk y Next safe action. Tres cifras: REALISED, CASH FLOW y AT COST. Debajo, «Breakdown» cerrado. |
| 2 | 1 | Escenario «Sync error» y luego «Old data». | Con Sync error, la siguiente acción es «Recover: write Data.lua again» y Retry escribe. Con Old data, la siguiente acción es «Update market data». |
| 3 | 1,5 | Escenario «Recent data». Barra superior: Flips. Fila Arthas' Tears. Pulsa «Accept → Shopping list» dos veces. Ve a Today y vuelve a Shopping list. | Una sola fila Arthas' Tears, marcada NEW. «To buy» sube en 1 y «Max cost of this list» cambia. Etapas: Saved → Written → /reload. |
| 4 | 1 | En Today, pulsa «Simulate: addon receipt arrives». | Solo entonces pone «Loaded in game (receipt)». |
| 5 | 1 | En Shopping list, pulsa «Rehearse: next write fails». En Flips, acepta Stranglekelp. Vuelve a Today. Pulsa Retry. | Aparece la recuperación y, tras Retry, pasa a escrito pendiente de /reload. |
| 6 | 0,5 | En Today, pulsa «Queue» en Khadgar's Whisker y abre Sell queue. | Una entrada NEW. Khadgar ya no aparece en «Sell opportunities». |
| 7 | 1 | Escenario «Partial buys», Shopping list. Prueba también 1280×720 y 1366×768. | «140 of 220 bought · 80 left». Wild Steelbloom dice «60 bought before…» en su fila. Enter sobre la fila abre el detalle y Esc lo cierra. |
| 8 | 1 | En Shopping list, tarjeta «Automatic purchases». Pulsa «Choose installation…» y Confirm. Pulsa «Change limit…» y prueba Cancel, ✕ y Esc. Después Confirm con 20. | La instalación no sube el límite (sigue en 0). Cancel, ✕ y Esc no guardan. Confirm deja 20g y una línea SIMULATED. LOCKED no cambia. |
| 9 | 1 | Ctrl+K, escribe «earthroot» y pulsa Enter. Barra: Sell queue. Escenario «Invalidated resale targets». | WAIT en la ficha y en la cola. Con Invalidated: «WAIT · checking live market…», sin precio. |
| 10 | 1 | Flips: lente «All», elige una fila y baja la lista. Ve a Shopping list y pulsa Esc. | Vuelves a Flips con la misma lente, la misma fila y la misma posición. |
| 11 | 0,5 | Tab hasta el menú lateral, flechas, Enter. Data › Maintenance: retención 0 / 3. Sell › Positions. | Foco visible y navegación por teclado. Cuatro operaciones separadas. Aviso «Demonstration» en Positions. |

Tras la prueba, dime para cada paso **sí / no / dudas** y cualquier texto que no se entienda. Las pruebas automáticas están en `RESULTADOS_PRUEBAS_V2_3.md` y no sustituyen esta prueba.
