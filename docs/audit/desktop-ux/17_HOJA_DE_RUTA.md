# 17. Hoja de ruta

> **Sustituida (21-12-2026):** la fase 0 de este documento ya está en `main` (#164). Las fases 1–4 se sustituyen por el plan de implementación [25_PLAN_IMPLEMENTACION.md](25_PLAN_IMPLEMENTACION.md), sobre el diseño aprobado v2.3.1. Este documento se conserva como histórico.

Nada de esto se implementa sin la aprobación explícita del PO. Los esfuerzos (S/M/L) son estimaciones del equipo de auditoría. Las decisiones del PO del [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §16 prevalecen sobre este documento. Revisado el 20-12-2026 tras la [revisión independiente](19_REVISION_INDEPENDIENTE.md) §3.5 y §4.1.

## Fase 0: seguridad económica (ya implementada como PR borrador)

La fase 1 de integridad del informe 45 ya existe en seis PR **en borrador**, sin merge, sin publicación y sin instalación. Se fusionan en este orden (cada uno tiene como base el anterior) [estado de la fase 1, 20-12-2026]:

| Orden | PR | Qué hace | Decisiones | UX que cubre (la UX verifica) |
|---|---|---|---|---|
| 1 | [E0 #150](https://github.com/jlnunezfv/auction-forever/pull/150) | Arnés de regresión: A–E y F1–F11 como tests; fallos conocidos como `xfail` estrictos | — | Base de los criterios de aceptación de esta fase |
| 2 | [A1 #154](https://github.com/jlnunezfv/auction-forever/pull/154) | Sell queue segura: no exporta precios antiguos (se conservan en la BD), sin sobrescrituras, mercado de la fila, botón de Today con resumen y solo inventario vendible, vaciar pide confirmación | 9, 11, 14 | UX-001 (parte), UX-006 (mercado), UX-018 (vaciar) |
| 3 | [B1 #152](https://github.com/jlnunezfv/auction-forever/pull/152) | Lista automática apagada por defecto (también en instalaciones existentes) con aviso único; vista veraz **"Prepared for addon"**; exclusiones hasta que el usuario vuelva a añadir | 2, 7 (parte), 10 (parte), 13 | UX-002, UX-003 (parte) |
| 4 | [A0 #151](https://github.com/jlnunezfv/auction-forever/pull/151) | Antigüedad real según **F9**: `marketSnapshotAt` (escaneo realmente usado, por mercado), distinto de `computedAt`, `publishedAt` y `generatedAt`; si no se conoce, "desconocida". App + addon | 5 (parte) | UX-009 (fuente de la edad) |
| 5 | [A2a #153](https://github.com/jlnunezfv/auction-forever/pull/153) | Precio de reventa de flip seguro (F10): el objetivo original es referencia histórica; las 8 rutas del addon lo revalidan; "Flip price" manual queda registrado. App + addon | 12 | UX-001 (entrada sin precio en modo "flip"), UX-005 (parte) |
| 6 | [C1 #155](https://github.com/jlnunezfv/auction-forever/pull/155) | Sincronización fiable de listas: toda mutación exporta, orden conservado, una exportación vieja nunca gana; no dice Saved/Exported/Loaded sin evidencia | 1, 14 | UX-006, UX-008 (parte) |

**Trabajo UX de la fase 0:** verificar estos PR contra los criterios de UX, no reimplementarlos. En concreto: textos de B1 y C1 con el vocabulario de [11](11_TERMINOLOGIA.md) ("Saved", "Written to Data.lua HH:MM — type /reload", "Prepared for addon"); recuentos de B1 coherentes con Flips; y un PR UX pequeño:

| PR | Qué | UX | Esfuerzo |
|---|---|---|---|
| UX-Q1 | Filas bloqueadas o retenidas sin beneficio ni probabilidad; "Add to shopping list" deshabilitado con motivo y "Add anyway…" como excepción manual (decisión 7, si B1 no la cubre entera) | UX-004, UX-003 (parte) | S |
| UX-Q2 | Confirmación de `only_my_house` antes de borrar datos de otras casas, y aviso de cambios sin guardar en Settings | ECO-06 / UX-017 (parte), UX-015 (parte) | S |

**Riesgos pendientes de la fase 0** (de los PR, no de la UX): app y addon deben publicarse juntos (si no, F9 y F10 siguen abiertos); tras actualizar, todos los mercados muestran "edad desconocida" hasta el primer cálculo; la atribución de publicaciones a una entrada de cola necesita un PR del addon.

**Criterio de salida:** #150–#155 fusionados en orden, con E0 en verde (sin `xfail` de la fase 1), publicación conjunta app + addon autorizada por el PO, y ninguna tabla muestra beneficio en filas bloqueadas o retenidas.

## Fase 1: quick wins visibles (A, compatible con B)

Empieza **después** de fusionar #150–#155, para no reescribir pantallas que esos PR acaban de tocar (Sell queue, vista B1). Antes de empezarla se recomienda la campaña de capturas en Windows (1366×768 125 %, 1920×1080 150 %) de [08](08_ESCRITORIO_ACCESIBILIDAD.md), porque UX-016 y UX-029 se dimensionaron con fuentes Linux.

UX-012 (recuentos), UX-014 (casa en la barra superior), UX-018 (confirmaciones restantes), UX-020 (Pro → Analyst por tabla), UX-022 (diálogo de compra), UX-023 (Paper value), UX-025 (textos de Recent support), UX-026 (errores legibles), UX-030 (contraste del tema claro), UX-032 ("Sync & health" con "&&"), UX-039 (formatos) y UX-021 (una sola línea de decisión en la ficha). Pruebas de teclado desde esta fase.

Son unos 8–10 PR S. **Criterio de salida:** estas 10 observaciones de captura ([Captura], `main` e010d83, BD ficticia; detalle en [04](04_PANTALLAS.md)) dejan de reproducirse con [herramientas/shoot.py](herramientas/shoot.py), salvo las marcadas como posible artefacto del entorno:

1. Tamaño mínimo efectivo ≈1413×891 (≈1484×925 en Settings, Data & health y ficha) — medir en Windows (UX-016).
2. Pestañas de subnav recortadas a 1920 ("Watch◂▸", "Datab◂▸") (UX-016).
3. "Sync & health" dibujado "Sync _health" (UX-032).
4. Excepción Python cruda en la barra de estado — posible artefacto de la BD ficticia (UX-026).
5. Ficha de Earthroot contradictoria (cabecera verde frente a "wait" en la tabla; "Try a price" 1s47 con 0 %; "1 units") (UX-021).
6. Today: botón masivo de cola, "Expected gold" mezclado, "To fix –, open My auctions", "Prices sent to the addon: never yet", "Download API never" junto a "Data: 06:46" — "never" en parte artefacto (UX-001, 007, 008, 009, 011).
7. Flips: "Sells in time 100%", estado crudo "supported", cabecera truncada (UX-024, 025, 039).
8. In your bags: Period y tarjetas ajenas; "Not yet made" en verde (UX-010, 023).
9. Validation Center con herramientas del PO (UX-013).
10. App accuracy con "[?] Arrives in G3" (UX-013).

## Fase 2: contexto y sincronización

- **UX-008:** barra superior con tres señales y Data › Status. Lo que se puede mostrar ya con #150–#155: "Saved", "Written to Data.lua HH:MM — type /reload", "Not written" y la edad desde `marketSnapshotAt`. "Loaded in game" y el estado por lista o por entrada **dependen del PR D**, que no está autorizado; mientras tanto, esa columna dice "unknown".
- **UX-009:** una sola señal de frescura.
- **UX-015:** el refresco conserva la selección y el scroll.
- **UX-007:** Today calcula las subastas sin visitar My auctions.
- **UX-016:** la ventana cabe en 1366×768 y 125 % (medido en Windows).

## Fase 3: estructura B

**Requisitos previos:** fases 0 y 2 cerradas; **ECO-04** (FIFO con sufijos) corregido antes de UX-011 y UX-019; 2–4 semanas de registro de uso local y opcional para recalcular J02, J06–J08 y J20; e interruptor de navegación anterior como plan de reversión.

- **UX-010:** una subpágina = una página.
- **UX-013:** Lab detrás de Developer tools.
- **UX-011:** Results › Overview con cifras canónicas (tras ECO-04).
- **UX-019:** Sell › Positions (tras ECO-04 y con la autorización de UX-045).
- **UX-002 (resto):** Shopping list con las secciones de [B_shopping](maquetas/png/B_shopping.webp) y Purchases; contadores por intención cuando exista B2.
- **UX-017:** Craft y Market como destinos y Settings en 5 niveles.
- **Panel L2:** primero solo en Flips; después en Sell y Market.
- **Migración:** de `prefs.page` y aviso "What moved".

Es la fase más grande: unos 10–12 PR M/L, más migración y cambios de copy en el addon (sin estimar). **Criterio de salida:** las pruebas de [18](18_PRUEBAS_Y_ACEPTACION.md) dentro de los objetivos.

## Fase 4: pulido y crecimiento

- UX-024 (anchos de tabla), UX-028 (Help y glosario), UX-029 (teclado y accesibilidad), UX-031 (semántica de color), UX-033 (alertas como estado) y UX-034 a UX-043.
- Paleta Ctrl+K (UX-044).

## Fase 2 del informe 45 (no autorizada) y backlog

| PR | Alcance | Efecto en esta hoja de ruta |
|---|---|---|
| B2 | Revalidación completa, intención y contadores (decisiones 8 y 10) | Columnas Recommended / Authorised / Bought / Remaining de la Shopping list |
| A2b | Editor Manual/Minimum y Journal ampliado (decisión 4) | Flujo "Use my price" / "Use minimum price" registrado de [B_queue](maquetas/png/B_queue.webp) |
| D | Procedencia completa, revisiones y estados de sincronización | "Loaded in game" y estados por lista y por entrada |
| E1 | Aceptación de punta a punta | Criterios T5 y T6 de [18](18_PRUEBAS_Y_ACEPTACION.md) |

**UX-045 "Investment monitoring & exit strategy"** queda en el backlog ([14](14_BACKLOG_UX.md)); su implementación no está autorizada.

## Dependencias y paralelismo

```
Fase 0 (#150 E0 → #154 A1 → #152 B1 → #151 A0 → #153 A2a → #155 C1, + UX-Q1, UX-Q2)
   │
   ├──► Fase 1 (quick wins; tras el merge de #150–#155)
   │
   └──► Fase 2 (contexto; "Loaded in game" solo si se autoriza PR D)
             │
             └──► Fase 3 (estructura B; requiere ECO-04, datos de uso y plan de reversión) ──► Fase 4
```

- La fase 3 no empieza hasta que las fases 0 y 2 hayan cerrado lo que se puede demostrar del ciclo app → juego. Si no, la estructura nueva mostraría estados de sincronización que no existen.
- Los cambios económicos de fondo (ECO-01..12: sigma, Hampel, regime test, soporte en venta) **no** forman parte de esta hoja de ruta, salvo ECO-04 como requisito de la fase 3. Necesitan su propia decisión y validación. El preset Risk (Careful / Normal / Bold) que se propuso en Settings cambia parámetros económicos: se lleva al PO como decisión ECO, no como UX.
