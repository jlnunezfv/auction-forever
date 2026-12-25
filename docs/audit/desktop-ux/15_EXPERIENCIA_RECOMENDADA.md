# 15. Experiencia recomendada

**Recomendación:** la dirección de la alternativa B, "orientada a tareas" ([12](12_ALTERNATIVAS.md)), implantada por fases. Primero va el suelo común de seguridad económica, que ya existe como PR borrador #150–#155 ([17](17_HOJA_DE_RUTA.md) fase 0), y después los cambios de A, que ya forman parte de B. Las decisiones del PO del [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §16 prevalecen sobre este documento. De la alternativa C solo se toman el panel de detalle acoplado y, más tarde, la paleta Ctrl+K.

## Por qué B

| Pregunta | Respuesta |
|---|---|
| ¿Qué problema principal resuelve? | Hoy el ciclo de trading (comprar → tener → publicar → vender → resultado) está repartido entre unas 10 pantallas, y en ninguna se ve una posición abierta ni el capital invertido ([02](02_AUDITORIA_IA.md), UX-010, UX-011, UX-019). B organiza la app según ese ciclo |
| ¿Por qué no A? | A arregla lo roto, pero deja Buy con 6 subpáginas, los resultados fragmentados y las posiciones sin un sitio propio |
| ¿Por qué no C? | C es la más eficiente para un experto, pero obliga a reescribir unas 14.000 líneas de GUI. Al recomponer las columnas de decisión se corre el riesgo de introducir errores económicos, y rompe todos los hábitos |
| ¿Qué cuesta B? | Unas 2,5 veces A (22–28 PR S/M/L). Cambian 5 de los 8 atajos y la ubicación de Crafting, Watchlist y App accuracy. Positions es una función nueva |
| Puntuación ponderada (juicio de equipo, no medición) | Tabla original corregida: Actual 55, A 66, **B 76**, C 60 sobre 95. Tabla revisada (riesgo económico tras el suelo común + encaje con el PO): 64 / 71 / **81** / 61 sobre 105. Según la variante, B gana por 6–12 puntos ([12 § sensibilidad](12_ALTERNATIVAS.md#comparación-con-los-mismos-criterios)). No es un argumento decisivo por sí solo |
| ¿De qué depende? | Positions y las cifras canónicas necesitan corregir ECO-04 (FIFO) y que el PO autorice UX-045. Sin eso, la ventaja de B sobre A se reduce mucho |

## Estructura objetivo

```
Barra superior: ◀ ▶ · Search (Ctrl+F / Ctrl+K) · [PvE Horde · EU ▾] · ● Data 12 min (scan 14:02) · In-game 13:40 · Written to Data.lua 14:07 — type /reload
Today     Ctrl+1   Next best action · Fix now · Sell now · Flips (resumen + enlace, no es bandeja) · Watch · franja de negocio
Sell      Ctrl+2   My auctions · Inventory · Positions (nuevo; depende de ECO-04 y UX-045) · Sell queue
Buy       Ctrl+3   Flips (bandeja única: Resale · Vendor · Between AH; filtro Held back) · Shopping list (Added by you · Flips you accepted · For crafting · Automatic flips, Off por defecto · Purchases)
Craft     Ctrl+4   Recipes · Shuffle · Craft list
Results   Ctrl+5   Overview · Trades · Profit · Gold ledger
Market    Ctrl+6   Items · Watchlist
— APP —
Data      Ctrl+7   Status · Downloads · In-game scans · Addon sync · Log · Maintenance
Settings  Ctrl+8   Essentials · Preferences · Strategy · Advanced · Files & addons
Help      F1       Getting started · Game ↔ app loop · Glossary · Formulas & methodology · Shortcuts · Release notes
[Lab]              Solo con Developer tools: App accuracy (completo) · Validation Center · Technical notes · Profiling
```

En [16_TRAZABILIDAD.md](16_TRAZABILIDAD.md) está, función por función, a dónde va cada cosa de hoy. Ninguna desaparece sin estar listada.

## Seis reglas de experiencia

1. **Una decisión, un sitio, una verdad.** Cada artículo tiene una sola línea de decisión (verbo + motivo) que es la misma en Today, en las tablas, en la ficha y en el addon. Las tablas no pueden contradecirla (UX-021).
2. **Lo bloqueado no enseña beneficio.** Una oportunidad retenida dice por qué, con los números que lo explican, y qué tendría que cambiar (UX-004, UX-040). Held back es un **filtro** de Flips: una fila está ofrecida o retenida, nunca las dos cosas, y los recuentos salen de la misma función (UX-012). "Add anyway…" existe como excepción manual etiquetada, que conserva el motivo del bloqueo en la app y en el addon (decisión 7). Maqueta: [B_blocked](maquetas/png/B_blocked.webp).
2b. **Una sola bandeja de oportunidades (decisión 2).** Se aceptan o rechazan flips solo en Buy › Flips. Today muestra un resumen con enlace ("3 offered · 3 held back · Open Flips"), sin botones de aceptar. Las filas REPOST de Today no se añaden a la cola: llevan a My auctions (decisión 11).
3. **Divulgación progresiva L1 / L2 / L3:**
   - L1, la fila: verbo + motivo + una cifra.
   - L2, el panel de detalle a la derecha: Why · Need · Gain after cut · Worst case · Recent sales · Changes if · Data age.
   - L3, la ficha y Methodology.

   Detalle en [06](06_DECISION_ECONOMICA.md).
4. **Lo que va al juego se dice con la evidencia que hay, y nada más** (C1 y B1):
   - Shopping list = exactamente la vista B1 "Prepared for addon" (lo que se exporta a AF-Buy).
   - La Sell queue muestra el mercado de la fila, el modo de precio (Live por defecto, Minimum, Manual; Manual nunca es un modo por defecto) y el comportamiento de la decisión 4: con WAIT la caja de precio queda vacía, se muestran motivo, precio manual, su edad, diferencia con el mercado y riesgo, y "Use my price" / "Use minimum price" quedan registrados.
   - Vocabulario único: "Saved" (en la app) → "Written to Data.lua HH:MM — type /reload" → "Loaded in game" **solo cuando exista el PR D** (no autorizado) → "Unknown". Nunca "Sent to game ✓".
   - La edad de los datos sale de `marketSnapshotAt` (A0 según F9) y, si no se conoce, se muestra "age unknown".

   Estado, precio y caducidad siguen el [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md).
5. **Cada cifra económica tiene un nombre único** (glosario en [11](11_TERMINOLOGIA.md)):
   - Realised profit
   - Cash flow
   - Capital at work
   - Paper value, que no es oro y no lleva color verde
   - Gain after cut
6. **El jugador no ve el laboratorio.** Validation Center, Model Lab, readiness y el detalle de App accuracy van a Lab, que solo aparece con Developer tools (UX-013).

## Políticas por defecto propuestas (las decide el PO)

| Tema | Propuesta | Fuente |
|---|---|---|
| Flips automáticos a la lista | **Off por defecto, también en instalaciones existentes** (ya en B1 #152). Si se activa, solo entran los que cumplen a la vez las 7 condiciones: mercado propio, confianza A, `flip_ok`, soporte reciente PR #148 válido, datos vigentes, límites de cantidad y presupuesto, sin exclusión del usuario. La aceptación manual sigue disponible | Informe 45 §16, decisión 2 (decidido) |
| Precio de la Sell queue | Live por defecto; Minimum y Manual por entrada. Manual muestra su edad, avisa a las 72 h y pide reconfirmación a los 14 días; nunca pasa a Live ni baja en silencio | Decisiones 3, 4, 6 (decidido) |
| Entradas manuales de la Shopping list | Se conservan, sin caducidad; muestran su edad. Un flip aceptado se revalida en cada exportación y avisa a las 12 h. Lo borrado no vuelve hasta que el usuario lo añada otra vez | Decisiones 5 y 10 (decidido); B1 |
| Materiales de crafting | Nunca bloqueados por los controles de flip; contador propio por intención | Decisiones 7 y 8 (decidido) |
| Dato viejo | Más de 60 min: banner y valores atenuados (propuesta UX). Flip automático: 6 h desde los datos de mercado | Decisión 5; 08 |
| Ventana | Mínimo 1280×720 lógicos, barra lateral plegable a iconos por debajo de 1440 px | UX-016, [08](08_ESCRITORIO_ACCESIBILIDAD.md) |
| Acciones destructivas | Confirmación con nombre ("Clear 12 items") o "Undo" | UX-018 |

## Qué se conserva

Se conservan las cosas que funcionan (resumen en [00](00_RESUMEN_EJECUTIVO.md)), entre ellas:

- los atajos Ctrl+n;
- el historial Alt+←;
- las preferencias de columnas;
- la ficha con pestañas;
- el tema oscuro;
- la luz de frescura (ahora con palabras);
- los textos "Why";
- el bloqueo de PR #148;
- el patrón de lista vacía "qué + por qué + acción".

## Transición

- **La primera vez** que se abra tras el cambio aparece un aviso "What moved" de una pantalla, con enlaces. Los atajos antiguos que cambian muestran un toast durante dos semanas.
- **Las preferencias guardadas** (`prefs.page`, `last_sub`) se migran con una tabla, y las columnas de cada tabla se conservan.
- **Cada fase se puede publicar por separado** y deja la app usable ([17](17_HOJA_DE_RUTA.md)).
