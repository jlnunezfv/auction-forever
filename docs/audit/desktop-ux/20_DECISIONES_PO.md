# 20. Decisiones del PO sobre la auditoría UX (20-12-2026, 10:54 UTC)

Este documento prevalece sobre las propuestas de los documentos 00–19 donde difieran.

**Resumen:** el PO aprueba el diagnóstico y la **dirección B** (orientada a tareas), implantada por fases mediante la transición A → B. **No** autoriza todavía la reestructuración completa de la navegación, Positions, el registro de uso ni cambios en los algoritmos económicos. Las maquetas v1 no son el diseño definitivo: pide una segunda iteración.

| Id | Decisión (resumen fiel) | Entregable de esta iteración |
|---|---|---|
| UX-PO-01 | Arquitectura objetivo: Today · Sell (My auctions, Inventory, Positions, Sell queue) · Buy (Flips, Shopping list) · Craft (Recipes, Shuffle, Craft list) · Results (Overview, Trades, Profit, Gold ledger) · Market (Items, Watchlist) · Data (Status, Downloads, In-game scans, Addon sync, Log, Maintenance) · Settings (Essentials, Preferences, Strategy, Advanced, Files & addons) · Help (Getting started, Game and app workflow, Glossary, Formulas & methodology, Shortcuts, Release notes) · Lab (solo con Developer tools). Flips = única bandeja de oportunidades. Today = centro operativo. Se conserva el panel de detalle de la alternativa C cuando aporte valor | Prototipo v2 con esta arquitectura ([maquetas/v2](maquetas/v2/ABRIR_PROTOTIPO.html)) |
| UX-PO-02 | Positions e Investment Monitoring aprobados como producto y prioridad estratégica. Antes, resolver o diseñar ECO-04 (FIFO) y un informe independiente de exactitud económica. Ninguna estimación se presenta como beneficio realizado. Positions no se autoriza hasta que el seguimiento sea fiable | [Informe 46](../46_EXACTITUD_INVERSIONES/46_EXACTITUD_INVERSIONES.md): **todavía no es fiable**. Bloque 1 a corregir primero y tests T01–T29 |
| UX-PO-03 | Nuevos atajos y Help con F1 aceptados. Transición que minimice la pérdida de hábitos (valorar Classic/New) sin complejidad innecesaria | [21_ATAJOS_TRANSICION.md](21_ATAJOS_TRANSICION.md) |
| UX-PO-04 | Validation Center, validación interna y profiling detrás de Developer tools. Una "App accuracy" sencilla para el jugador queda en Results | Prototipo v2 (Lab y Results > App accuracy) |
| UX-PO-05 | only_my_house = **P0**. Separar "descargar solo mi mercado" de "borrar histórico de otros mercados". Borrar solo como acción explícita en Maintenance, con vista previa completa y confirmación. Una detección errónea nunca borra. Proteger las instalaciones existentes | PR Draft [#156](https://github.com/jlnunezfv/auction-forever/pull/156): ya no se borra nada automáticamente; acción manual con vista previa y doble confirmación. La copia actual **no** recupera los json.gz |
| UX-PO-06 | Mantener el preset de riesgo y sus parámetros. Al elegirlo, mostrar los cambios (valor anterior → nuevo), su impacto y permitir cancelar. Inventario y coherencia con las decisiones económicas recientes | [22_PRESET_RIESGO.md](22_PRESET_RIESGO.md): ningún preset reactiva los flips automáticos ni relaja las 6 h, la confianza A o el soporte reciente. "Bold" envía más flips automáticos si se reactivan, por lo que el diálogo debe ir después de B1 |
| UX-PO-07 | Registro de uso local y opcional (desactivado por defecto, sin envío, sin datos personales ni pulsaciones; consultar y borrar; retención configurable). Primero el diseño | [23_REGISTRO_USO_DISENO.md](23_REGISTRO_USO_DISENO.md). No se ha implementado |
| UX-PO-08 | Pruebas primero con el PO; evaluación comparativa antes/después. Criterio prioritario: cero errores críticos. Jugadores externos, más adelante | [24_PRUEBAS_PO_COMPARATIVAS.md](24_PRUEBAS_PO_COMPARATIVAS.md) |

## Segunda iteración de maquetas (v2)
- **Qué es:** paquete autocontenido `prototipo_v2.zip` (en `/mnt/project-files/desktop-ux-audit/`). Se abre con doble clic en `ABRIR_PROTOTIPO.html`, sin conexión. Su copia en el repositorio está en [maquetas/v2](maquetas/v2/).
- **Contenido:** 49 pantallas y 15 escenarios. Selector de resolución: 1366, 1920, 2560 y 3840, con escalado 100/125/150 %, todo **simulado en navegador** (no son pruebas en Windows con PySide6).
- **Compare with current:** usa capturas de la app actual.
- **Datos:** un único conjunto ficticio del que salen todas las cifras. El script `check.js` comprueba la coherencia matemática (8.355 comprobaciones, 0 fallos).
- **Los 5 problemas del segundo asesor, corregidos:**
  - Today aprovecha el espacio y sigue la jerarquía 1–7.
  - Mageweave muestra 2g 36s bruto y 2g 24s 20c neto.
  - Las probabilidades de los flips se calculan por objeto (no hay un 80 % fijo).
  - En Earthroot no aparece ninguna acción principal de venta junto a WAIT.
  - En Positions cuadran liquidación, por recuperar, realizado y no realizado.
- **Documentos:** cambios y puntos abiertos en [maquetas/v2/CAMBIOS_V2.md](maquetas/v2/CAMBIOS_V2.md); autorrevisión en [maquetas/v2/REVISION_V2.md](maquetas/v2/REVISION_V2.md).

## No autorizado todavía
- Fusionar PR.
- Publicar versiones o instalar.
- Modificar los datos reales o la configuración del PO.
- Reestructurar los menús.
- Implementar Positions.
- Implementar el registro de uso.
- Modificar algoritmos económicos.
- El resto de la fase 2.
