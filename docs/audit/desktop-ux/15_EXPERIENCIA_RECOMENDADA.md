# 15. Experiencia recomendada

**Recomendación:** alternativa B, "orientada a tareas" ([12](12_ALTERNATIVAS.md)), implantada por fases. Primero va el suelo común de seguridad económica y después los cambios de A, que ya forman parte de B. De la alternativa C solo se toman el panel de detalle acoplado y, más tarde, la paleta Ctrl+K.

## Por qué B

| Pregunta | Respuesta |
|---|---|
| ¿Qué problema principal resuelve? | Hoy el ciclo de trading (comprar → tener → publicar → vender → resultado) está repartido entre unas 10 pantallas, y en ninguna se ve una posición abierta ni el capital invertido ([02](02_AUDITORIA_IA.md), UX-010, UX-011, UX-019). B organiza la app según ese ciclo |
| ¿Por qué no A? | A arregla lo roto, pero deja Buy con 6 subpáginas, los resultados fragmentados y las posiciones sin un sitio propio |
| ¿Por qué no C? | C es la más eficiente para un experto, pero obliga a reescribir unas 14.000 líneas de GUI. Al recomponer las columnas de decisión se corre el riesgo de introducir errores económicos, y rompe todos los hábitos |
| ¿Qué cuesta B? | Unas 2,5 veces A (22–28 PR S/M/L). Cambian 5 de los 8 atajos y la ubicación de Crafting, Watchlist y App accuracy. Positions es una función nueva |
| Puntuación ponderada (juicio de equipo, no medición) | Actual 52, A 67, **B 80**, C 58 sobre 95 |

## Estructura objetivo

```
Barra superior: ◀ ▶ · Search (Ctrl+F / Ctrl+K) · [PvE Horde · EU ▾] · ● Data 12 min · In-game 13:40 · Sent to game 14:07 ✓
Today     Ctrl+1   Next best action · Fix now · Sell now · Buy · Watch · franja de negocio
Sell      Ctrl+2   My auctions · Inventory · Positions (nuevo) · Sell queue
Buy       Ctrl+3   Deals (Flips · Vendor · Between AH · Held back) · Shopping list (Added by you · Deals you accepted · For crafting · Purchases)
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
2. **Lo bloqueado no enseña beneficio.** Una oportunidad retenida dice por qué, con los números que lo explican, y qué tendría que cambiar (UX-004, UX-040). Maqueta: [B_blocked](maquetas/png/B_blocked.webp).
3. **Divulgación progresiva L1 / L2 / L3:**
   - L1, la fila: verbo + motivo + una cifra.
   - L2, el panel de detalle a la derecha: Why · Need · Gain after cut · Worst case · Recent sales · Changes if · Data age.
   - L3, la ficha y Methodology.

   Detalle en [06](06_DECISION_ECONOMICA.md).
4. **Lo que va al juego se ve y se confirma.**
   - Shopping list = exactamente AF-Buy.
   - La Sell queue muestra el modo de precio y el estado en el juego de cada entrada.
   - La barra superior dice "Sent to game … / waiting for /reload / Not sent".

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
| Deals enviados al juego | "Only ones I accept". "Confidence A automatically" es opcional y "Off" también se puede elegir | Informe 45 §6, decisión 2 |
| Precio de la Sell queue | Live por defecto; Minimum y Manual a elección. Manual muestra su edad, avisa a las 72 h y pide confirmación a los 14 días; nunca tapa un WAIT sin decirlo | Informe 45 §5 y §7.2 |
| Entradas manuales de la Shopping list | No caducan (son la protección del usuario). Muestran su edad y avisan si el mercado se aleja | Informe 45 §7.2 |
| Materiales de crafting | Nunca bloqueados por los controles de flip | Informe 45 §6 |
| Dato viejo | Más de 60 min: banner y valores atenuados. Los Deals no se envían con precios de más de 6 h | 08, informe 45 §7 |
| Ventana | Mínimo 1280×720 lógicos, barra lateral plegable a iconos por debajo de 1440 px | UX-016, [08](08_ESCRITORIO_ACCESIBILIDAD.md) |
| Acciones destructivas | Confirmación con nombre ("Clear 12 items") o "Undo" | UX-018 |

## Qué se conserva

Se conservan las 10 cosas que funcionan ([00](00_RESUMEN_EJECUTIVO.md) §3), entre ellas:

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
