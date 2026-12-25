# Prototipo UX v2.3.1: cambios sobre v2.3

Base: v2.3 (PR 149, commit b6a42fc). La v2.2 y la v2.3 se conservan sin cambios en `maquetas/v2_2/` y `maquetas/v2_3/`.

Alcance: solo UX y documentación. **Todos los datos son ficticios.** No cambia la aplicación, los addons, las bases de datos, la configuración ni los algoritmos económicos. Los flips automáticos siguen mostrándose **LOCKED** en todas las vistas.

Origen: petición del PO del 21-12 (11:41), con los cinco problemas que encontró el segundo asesor en la v2.3.

## 1. Today y el desplazamiento

- Se mantienen la cabecera (Sync · Top risk · Next safe action), los 3 KPI y Breakdown.
- **Ventanas de menos de 1440 px lógicos.** Sell opportunities va justo después de Breakdown y antes de acciones, riesgos y compras. Se ordena en el DOM, no solo con CSS, para que el orden visual, el de teclado (Tab) y el de lectura sean el mismo.
- **Ventanas de 1440 px o más.** Se mantiene el diseño ancho de la v2.3.
- **Excepción: error de sincronización.** Cuando no se pudo escribir Data.lua, la tarjeta de acciones («Recover») va primero y Sell opportunities justo detrás. La tarjeta de ventas avisa de que «Queue» solo guarda en la app.
- La numeración de las tarjetas sigue el orden de lectura (2, 3, 4…).
- No se reduce la tipografía ni se oculta información.
- Desplazamiento hasta el primer «Queue», escenario Recent:

  | Tamaño | v2.3 | v2.3.1 |
  |---|---|---|
  | 1280×720 al 150 % | 692 px | 100 px |
  | 1366×768 al 150 % | 660 px | 68 px |
  | 1366×768 al 100 % | 227 px | 0 px |

  En la v2.3.1, 7 de los 9 tamaños no necesitan desplazamiento.

## 2. Límite de gasto (Change limit) y formularios

- **Lo que se escribe ya no se pierde.** Los renderizados asíncronos (temporizador de sincronización, avisos) conservan el borrador, el foco y la selección de texto de cualquier diálogo abierto, gracias a la captura y restauración genéricas en `app.js`.
- **El valor inicial es el límite real.** El formulario empieza en el límite actual: «0» si es 0, no «20».
- **Antes / después.** «Before» muestra el límite actual y «After» el valor tecleado, convertido a oro y actualizado al escribir.
- **Validación.** El vacío, los negativos y el texto no numérico se rechazan con un mensaje, y «Confirm» queda desactivado.
  - Se aceptan hasta 4 decimales (1c = 0.0001g). Con más precisión el valor se **rechaza**; nunca se redondea.
  - La coma decimal es válida (2,5).
  - «1,000» y «1.000» se rechazan como ambiguos, porque en español pueden significar mil.
  - Hay un máximo de 9.999.999g.
- **Auditoría.** Solo se registra un cambio real, con el valor exacto antes → después.
- **Otros formularios.**
  - El selector de instalación conserva la opción elegida.
  - El motivo de «Exclude» se conserva.
  - La búsqueda Ctrl+K conserva el cursor y la selección (hallazgo P1-1 de la revisión).

## 3. Coherencia de la sincronización

- **Recomendaciones aplazadas.** Mientras la sincronización está guardada sin escribir, escribiéndose, pendiente de /reload o con error, Today no recomienda publicar ni republicar. Esas acciones pasan a un bloque «Postponed», con acceso informativo a la Sell queue.
- **Seis etapas distintas:**
  1. guardado en la app;
  2. escribiendo Data.lua;
  3. escrito y pendiente de /reload;
  4. error;
  5. carga desconocida;
  6. cargado, confirmado por recibo.
- **Contador real.** El número de cambios pendientes ya no es un 3 fijo: cuenta las entradas de verdad, sin duplicados. Data › Addon sync las enumera.
- **Recarga del navegador durante la escritura.** La escritura se reanuda («resumed») y termina en pendiente de /reload. No se queda en «Writing» ni duplica operaciones.
- **Next safe action** distingue «Wait: Data.lua is written next» (guardado) de «Wait: writing Data.lua…» (escribiendo).

## 4. Detalle de compra visible

- Enter (o clic) sobre una fila de la Shopping list abre el detalle dentro del área de trabajo. Solo se desplaza si no estaba ya visible.
- El foco pasa al encabezado del detalle y se mantiene ahí aunque haya renderizados asíncronos (hallazgo P1-2 de la revisión).
- Esc, o volver a pulsar la fila, cierra el detalle y devuelve la fila, el foco y el desplazamiento anterior.
- Las pruebas comprueban la visibilidad efectiva (elementFromPoint dentro del área visible), no solo que el elemento exista en el DOM.

## 5. Prioridad de los riesgos

- La tarjeta pasa a llamarse «Risks you can act on». Los riesgos se ordenan por prioridad:
  1. error de sincronización;
  2. datos desconocidos o caducados;
  3. precio manual de más de 14 días;
  4. ventas atascadas;
  5. precio manual de más de 72 h;
  6. flip aceptado sin exportar.
- En el escenario Manual, el riesgo principal es Earthroot (precio manual de hace 16 días), con un botón que abre su entrada en la Sell queue.
- Los depósitos perdidos salen de los riesgos. Se mantienen en Breakdown («HISTORY») y en Results.
- WAIT y todas las protecciones económicas se mantienen sin cambios.

## Revisión independiente

- Resultado: «APRUEBA CON OBSERVACIONES» (0 P0, 2 P1, 7 P2).
- Los dos P1 (Ctrl+K y el foco del detalle) y los P2 1, 2, 3, 4, 5 y 7 están corregidos, con pruebas R1 a R3.
- El P2-6 queda como decisión del PO (ver los riesgos residuales en `RESULTADOS_PRUEBAS_V2_3_1.md`).
