# Prototipo UX v2.3: cambios respecto a v2.2

Petición del PO del 21-12 (05:47). La v2.3 se construye sobre la v2.2 del PR #149 (commit 159b0d6), que se conserva sin cambios en `maquetas/v2_2/` para comparar.
**Solo UX y documentación**: no cambian la app, los addons, las bases reales, la configuración ni los algoritmos. Todos los datos son ficticios.

## Navegación (UX-PO-01 se mantiene)
- La navegación sigue siendo por tareas: Flips es la única bandeja de oportunidades, Lab sigue oculto y F1 abre la ayuda.
- En ventanas estrechas (menos de 1440 px lógicos, con la barra lateral reducida a iconos) aparece una **barra compacta con nombres**: Today · Sell queue · Flips · Shopping list · Results, más «More ☰» para el resto.
- **Teclado**:
  - Tab llega a la barra lateral, las pestañas, las lentes, las filas, los botones y los diálogos.
  - El foco siempre es visible (contorno ámbar).
  - Las flechas se mueven dentro de la barra lateral y de las filas (↑ ↓) y de las pestañas (← →); Enter o Espacio activan.
  - El foco se conserva al redibujar, entra en los diálogos y vuelve al control de origen al cerrarlos.
- **Ctrl+K**:
  - Busca de verdad en artículos, páginas y acciones («Accept flip: …»).
  - ↑ ↓ eligen el resultado y Enter lo abre.
  - Esc cierra el buscador y vuelve al control de origen.
- **Esc** vuelve a la pantalla de origen conservando selección, lente, pestaña, artículo y desplazamiento (lista y tabla). Antes, Esc solo cerraba diálogos o el panel de detalle.

## 1. Today
- La primera franja tiene tres celdas: **Sync · app → game**, **Top risk** y **Next safe action**. A 1366×768 al 150 % (ventana de 911×464) se ve sin desplazar.
- La siguiente acción segura se elige por prioridad:
  1. recuperar la escritura de Data.lua (Retry);
  2. actualizar datos caducados o sin fecha;
  3. /reload pendiente;
  4. la acción prioritaria de más valor.
- Hay **tres indicadores**, cada uno con su naturaleza:
  - Net realised profit 7 d, marcado REALISED;
  - Cash flow 7 d, marcado CASH FLOW;
  - Capital at cost, marcado AT COST.
- Gold now, valor de salida estimado, publicado y ventas pendientes pasan a un **desglose cerrado**, con las etiquetas FACT, ESTIMATE, NOT SOLD y NOT REALISED.
- Las tarjetas 2 a 7 siguen debajo. Ya no se recortan a 1920×1080: la página se desplaza.

## 2. Flips → Shopping list → AF-Buy y Today → Queue → Sell queue
- «Accept → Shopping list» **añade la entrada** (marcada NEW):
  - una sola vez, aunque se pulse dos veces o se acepte desde Ctrl+K;
  - persiste al navegar (en la pestaña; se reinicia al cambiar de escenario);
  - actualiza «To buy (n)», «Max cost of this list» y el resumen de Today.
- «Queue» en Today, en Inventory o en la ficha añade la entrada a la Sell queue de la misma forma. El artículo sale de «Sell opportunities».
- **Etapas visibles** en Today, la barra superior, Shopping list, Sell queue, Flips y Addon sync:
  1. Saved in the app;
  2. Writing Data.lua…;
  3. Written to Data.lua (type /reload);
  4. Loaded (receipt).
- «Loaded» **solo aparece con evidencia**: el botón «Simulate: addon receipt arrives» representa el recibo de Price Broker. Sin recibo pone «not yet» o «unknown».
- **Retry** y **ensayo de fallo**:
  - «Rehearse: next write fails» hace que la siguiente escritura falle;
  - Today pasa a «Recover: write Data.lua again»;
  - Retry vuelve a escribir.
  - En el escenario Sync error, Retry también funciona.

## 3. Compras
- En Partial buys, la fila dice «**140 of 220 bought · 80 left**».
- Wild Steelbloom muestra **«⚠ 60 bought before this entry was added»** dentro de la propia fila, a cualquier tamaño. «Bought before» pasa a ser columna principal.
- La Shopping list tiene un botón «All columns». Además, Enter o un clic sobre una fila abren un **detalle con todos los campos**, que se cierra con Esc.
- Hay **cuatro cifras con su propia etiqueta y su disponibilidad**:

  | Cifra | Qué es | Disponibilidad |
  |---|---|---|
  | Export limit (setting) | El ajuste | 2.0.619 |
  | Max cost of this list | Lo que costaría la lista actual | 2.0.619 |
  | Automatic spending this period | Gasto automático en 24 h | B2a |
  | Open exposure | Exposición abierta | B2b, sin construir |

## 4. LOCKED y decisiones B2a
- Hay un **único componente** «🔒 Automatic flips: LOCKED», con el mismo texto en Today, Flips, Shopping list, Settings › Essentials, Help › Glossary y los diálogos B2a. No lee ningún estado: ninguna interacción lo cambia.
- El escenario futuro de B2a separa **dos decisiones**:
  - «Choose installation…» elige una instalación y no toca el límite, que sigue en 0g;
  - «Change limit…» cambia el límite y no elige instalación.
- En los dos diálogos:
  - Cancel, ✕ y Esc cierran sin guardar;
  - Confirm cambia solo el valor mostrado y registra **una** entrada de auditoría marcada SIMULATED (ninguna si el valor no cambia);
  - el foco vuelve al botón que abrió el diálogo.
- El diálogo combinado de v2.2 (instalación y 0g → 20g a la vez) desaparece.

## 5. Venta
- Earthroot aparece como **WAIT** en Today (inversiones), Inventory, la ficha, Sell queue y Positions.
- Mientras se comprueba el mercado (escenario Invalidated), se muestra «**WAIT · checking live market…**» sin ningún precio. Antes se mostraba «CHECKING».
- La excepción manual es un recuadro secundario («your decision, not the app's advice»). Se quitó el botón «Switch to Live», que no hacía nada.
- **Positions** lleva un aviso «Demonstration»: depende de la corrección FIFO (ECO-04, informe 46) y, para la exposición, de B2b.
- **Maintenance** tiene cuatro tarjetas: Keep · Archive · Restore · Delete, cada una con su disponibilidad. Incluye un ejemplo de **retención 0 o 3 días** con archivos ficticios, en el que nunca se borra nada.

## 6. Guía y comparación
- Las capturas de main e010d83 se titulan «**HISTORICAL** … not the verified base 2.0.619 (beec461)» en la lista, en la vista y en «Compare».
- Etiquetas de disponibilidad:
  - Available in 2.0.619;
  - Proposed in B2a (#165, not merged);
  - Depends on B2b;
  - Depends on FIFO fix ECO-04;
  - Proposed UX.
- Todo botón sin efecto (los «noop» y los que solo muestran un aviso) lleva un borde discontinuo y la marca **SIM**. Ninguno se presenta como operativo.

## Acciones simuladas (lista completa)
- Aceptar un flip, añadir a la cola, escribir Data.lua, el recibo del addon, el fallo ensayado y Retry.
- Elegir instalación, cambiar el límite y la auditoría.
- Exclusiones y cambio de preset (de la v2.2).
- Todos los botones SIM: Download now, Verify archive, Restore, Back up now, Repost, Alert, Edit…

## Lo que la v2.3 empeora o deja abierto
- La franja de Today empuja hacia abajo «Sell opportunities». A 1280×720 al 150 %, el botón Queue de Khadgar's Whisker queda unos 690 px más abajo (en v2.2, unos 430). La siguiente acción segura sí está arriba.
- Las cuatro cifras de Shopping list bajan las tablas unos 100 px en ventanas pequeñas.
- Con tamaño de texto 125 % a 1366×768 al 150 %, la cabecera «Status» de la tabla de inversiones de Today queda tras el desplazamiento horizontal de la tabla.
- La persistencia vale solo para esta pestaña del navegador. La app real guardaría en la base de datos.
