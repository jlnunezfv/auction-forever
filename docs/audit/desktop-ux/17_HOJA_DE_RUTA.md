# 17. Hoja de ruta

Nada de esto se implementa sin la aprobación explícita del PO. Los esfuerzos (S/M/L) son estimaciones del equipo de auditoría.

## Fase 0: seguridad económica (antes de cualquier rediseño)

Coincide con el plan urgente del [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §11. Va primero porque son los problemas que pueden hacer perder oro hoy.

| PR | Qué | UX | Esfuerzo |
|---|---|---|---|
| A0 (addon) | La antigüedad se mide con la fecha de los datos (`dataAt`), no con `generatedAt` | UX-009 | S |
| A1 | Sell queue: altas sin precio (Live), no se exporta el precio guardado hasta A2, mercado de la fila, "Review sell list…" en lugar del botón masivo | UX-001, UX-006 (mercado) | S |
| B1 | Flips automáticos desactivados por defecto, con aviso a quien los tenía; vista "Sent to the addon" | UX-002 | S/M |
| C1 | Toda mutación de lista exporta; mensajes veraces ("Saved; NOT sent…") | UX-006, UX-008 (parte) | M |
| UX-Q1 | Filas bloqueadas sin beneficio; "Add to shopping list" deshabilitado con motivo | UX-004, UX-003 (parte) | S |

**Criterio de salida:** los escenarios A–E del informe 45 se convierten en tests y pasan, y las filas bloqueadas no muestran beneficio en ninguna tabla.

## Fase 1: quick wins visibles (A, compatible con B)

UX-012 (recuentos), UX-014 (casa en la barra superior), UX-018 (confirmaciones), UX-020 (Pro → Analyst por tabla), UX-022 (diálogo de compra), UX-023 (Paper value), UX-025 (textos de Recent support), UX-026 (errores legibles), UX-030 (contraste del tema claro), UX-032 ("Sync & health" con "&&"), UX-039 (formatos) y UX-021 (una sola línea de decisión en la ficha).

Son unos 8–10 PR S. **Criterio de salida:** las 10 observaciones de captura de [00](00_RESUMEN_EJECUTIVO.md) §2 dejan de reproducirse.

## Fase 2: contexto y sincronización

- **UX-008:** barra superior con tres señales y Data › Status, con revisiones por lista. Depende de PR D del informe 45.
- **UX-009:** una sola señal de frescura.
- **UX-015:** el refresco conserva la selección y el scroll.
- **UX-007:** Today calcula las subastas sin visitar My auctions.
- **UX-016:** la ventana cabe en 1366×768 y 125 %.

## Fase 3: estructura B

- **UX-010:** una subpágina = una página.
- **UX-013:** Lab detrás de Developer tools.
- **UX-011:** Results › Overview con cifras canónicas.
- **UX-019:** Sell › Positions.
- **UX-002 (resto):** Shopping list con tres orígenes y Purchases.
- **UX-017:** Craft y Market como destinos y Settings en 5 niveles.
- **Panel L2:** en Buy, Sell y Market.
- **Migración:** de `prefs.page` y aviso "What moved".

Es la fase más grande: unos 10–12 PR M/L. **Criterio de salida:** las pruebas de [18](18_PRUEBAS_Y_ACEPTACION.md) con J02, J06–J08, J12, J20, J22 y J23 dentro de los objetivos.

## Fase 4: pulido y crecimiento

- UX-024 (anchos de tabla), UX-028 (Help y glosario), UX-029 (teclado y accesibilidad), UX-031 (semántica de color), UX-033 (alertas como estado) y UX-034 a UX-043.
- Paleta Ctrl+K (UX-044).

## Dependencias y paralelismo

```
Fase 0 (A0, A1, B1, C1, UX-Q1) ──► Fase 2 (sincronización, necesita PR D del informe 45)
        │                                   │
        └──► Fase 1 (quick wins, en paralelo) ──► Fase 3 (estructura B) ──► Fase 4
```

- La fase 1 puede ir en paralelo con la 0 porque toca otras pantallas.
- La fase 3 no empieza hasta que las fases 0 y 2 hayan cerrado el ciclo app → juego. Si no, la estructura nueva mostraría estados de sincronización que no existen.
- Los cambios económicos de fondo (ECO-01..12 del backlog: sigma, Hampel, regime test, soporte en venta) **no** forman parte de esta hoja de ruta. Necesitan su propia decisión y validación.
