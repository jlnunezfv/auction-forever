# Auditoría de UX de la app de escritorio Auction Forever (20-12-2026)

Solo análisis, diseño y propuesta: no cambia código, base de datos ni algoritmos. Empieza por el
[resumen ejecutivo](00_RESUMEN_EJECUTIVO.md). Informe relacionado e independiente:
[45 · Integridad de las decisiones económicas y coherencia app ↔ addon](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md).

| Doc | Contenido |
|---|---|
| [00](00_RESUMEN_EJECUTIVO.md) | Resumen ejecutivo, decisiones para el PO y resumen para un segundo asesor |
| [01](01_INVENTARIO.md) | Inventario de la app actual |
| [02](02_AUDITORIA_IA.md) | Auditoría de la arquitectura de información |
| [03](03_RECORRIDOS.md) | Recorridos J01–J28 |
| [04](04_PANTALLAS.md) | Pantalla por pantalla, rúbrica 0–10 |
| [05](05_TABLAS_Y_VISUALIZACION.md) | Tablas y visualización de datos |
| [06](06_DECISION_ECONOMICA.md) | UX de la decisión económica, caso Earthroot, L1/L2/L3 |
| [07](07_AJUSTES_DIAGNOSTICO.md) | Ajustes, diagnóstico y mantenimiento |
| [08](08_ESCRITORIO_ACCESIBILIDAD.md) | Escritorio, resoluciones, escalado, teclado, accesibilidad, modo compacto |
| [09](09_APP_ADDONS.md) | App ↔ addons |
| [10](10_SISTEMA_VISUAL.md) | Sistema visual (tokens, componentes, estados) |
| [11](11_TERMINOLOGIA.md) | Terminología y microcopy |
| [12](12_ALTERNATIVAS.md) | Tres alternativas (A, B, C) y comparación |
| [13](13_MAQUETAS_Y_PROTOTIPO.md) | Maquetas y prototipo navegable |
| [14](14_BACKLOG_UX.md) | Backlog UX-001..045 (P0–P3) y ECO-01..12 |
| [15](15_EXPERIENCIA_RECOMENDADA.md) | Experiencia recomendada |
| [16](16_TRAZABILIDAD.md) | Trazabilidad función actual → destino |
| [17](17_HOJA_DE_RUTA.md) | Hoja de ruta |
| [18](18_PRUEBAS_Y_ACEPTACION.md) | Plan de pruebas de usabilidad y aceptación |
| [19](19_REVISION_INDEPENDIENTE.md) | Revisión independiente (revisor F) y respuesta del equipo |
| [20](20_DECISIONES_PO.md) | Decisiones del PO (UX-PO-01..08, 20-12 10:54) y resumen de la iteración 2 |
| [21](21_ATAJOS_TRANSICION.md) | Atajos (F1 = Ayuda) y plan de transición Clásica/Nueva |
| [22](22_PRESET_RIESGO.md) | Preset de riesgo: inventario de parámetros, coherencia y diálogo con diferencias |
| [23](23_REGISTRO_USO_DISENO.md) | Registro de uso local opcional (solo diseño) |
| [24](24_PRUEBAS_PO_COMPARATIVAS.md) | Pruebas comparativas con el PO (criterio: cero errores críticos) |
| [14 · UX-046](14_BACKLOG_UX.md) | Backlog: gestión del almacenamiento (solo backlog, 20-12) |

**Material:**
- **Plan de implementación (21-12, tras aprobar la v2.3.1):** [25_PLAN_IMPLEMENTACION.md](25_PLAN_IMPLEMENTACION.md) (navegación, sistema de diseño, 33 PR N-00…N-50, convivencia y reversión, dependencias económicas, pruebas en Windows, MVP, esfuerzo, decisiones D-01…D-13), [26_MAPA_FUNCIONES.md](26_MAPA_FUNCIONES.md) (mapa completo de funciones), revisiones [27_REVISION_PLAN.md](27_REVISION_PLAN.md), decisiones del 21-12 en [20_DECISIONES_PO.md](20_DECISIONES_PO.md). Sustituye a las fases 1–4 de [17](17_HOJA_DE_RUTA.md). Nada implementado.
- **Iteración 2.3.1 (21-12, aprobada como referencia de diseño):** [maquetas/v2_3_1/ABRIR_PROTOTIPO.html](maquetas/v2_3_1/ABRIR_PROTOTIPO.html), cambios [CAMBIOS_V2_3_1.md](maquetas/v2_3_1/CAMBIOS_V2_3_1.md), guion de aceptación [GUION_ACEPTACION_V2_3_1.md](maquetas/v2_3_1/GUION_ACEPTACION_V2_3_1.md), resultados y riesgos residuales [RESULTADOS_PRUEBAS_V2_3_1.md](maquetas/v2_3_1/RESULTADOS_PRUEBAS_V2_3_1.md) (regresión v2.3 1/17 → v2.3.1 17/17; 32/32 y 63/63 se mantienen), comparativa [maquetas/v2_3_1/comparativa/](maquetas/v2_3_1/comparativa/INDICE.md). Corrige los 5 problemas del segundo asesor (ventas tras Breakdown < 1440 px, límite que se perdía, coherencia de sincronización, detalle fuera de vista, prioridad de riesgos). Solo UX: nada trasladado a producción.
- **Iteración 2.3 (21-12):** [maquetas/v2_3/ABRIR_PROTOTIPO.html](maquetas/v2_3/ABRIR_PROTOTIPO.html), cambios [CAMBIOS_V2_3.md](maquetas/v2_3/CAMBIOS_V2_3.md), guion de 10 minutos [GUION_PRUEBA_10MIN.md](maquetas/v2_3/GUION_PRUEBA_10MIN.md), pruebas automáticas [RESULTADOS_PRUEBAS_V2_3.md](maquetas/v2_3/RESULTADOS_PRUEBAS_V2_3.md) (v2.2 0/32, v2.3 32/32; tareas en 9 ventanas 11/63 → 63/63), comparativa antes/después [maquetas/v2_3/comparativa/](maquetas/v2_3/comparativa/INDICE.md). Navegable con datos ficticios: aceptar/encolar persistente con etapas de sincronización, teclado, Ctrl+K, Esc al origen, LOCKED único, instalación y límite separados. Solo UX: nada trasladado a producción.
- **Iteración 2.2 (20-12, se conserva para comparar):** [maquetas/v2_2/ABRIR_PROTOTIPO.html](maquetas/v2_2/ABRIR_PROTOTIPO.html), cambios [CAMBIOS_V2_2.md](maquetas/v2_2/CAMBIOS_V2_2.md): refleja la fase 1 en producción (`beec461`: flips automáticos LOCKED, archivado de descargas) y B2a (límite de gasto automático, instalación autorizada, confirmación antes/después, "Bought before"). Sin cambio de estructura de menús. Imágenes de las pantallas cambiadas en [maquetas/v2_2/png/](maquetas/v2_2/png/).
- Iteración 2.1: [maquetas/v2_1/ABRIR_PROTOTIPO.html](maquetas/v2_1/ABRIR_PROTOTIPO.html) (decisiones P-01..P-13).
- **Iteración 2:** [maquetas/v2/ABRIR_PROTOTIPO.html](maquetas/v2/ABRIR_PROTOTIPO.html) (49 pantallas, 15 escenarios, resoluciones simuladas en navegador), guía [GUIA.md](maquetas/v2/GUIA.md), cambios [CAMBIOS_V2.md](maquetas/v2/CAMBIOS_V2.md), revisión [REVISION_V2.md](maquetas/v2/REVISION_V2.md), imágenes en [maquetas/v2/png/](maquetas/v2/png/).
- Iteración 1: [maquetas/prototipo.html](maquetas/prototipo.html): prototipo navegable (doble clic; "Compare with current"); imágenes en [maquetas/png/](maquetas/png/).
- [capturas/actual/](capturas/actual/): 38 capturas reales de `main e010d83` con base de datos ficticia (1920 oscuro y claro, 1366, 125 %, Pro). Hechas en Linux offscreen: fuentes y escalado pueden diferir de Windows.
- Informes relacionados: [45 integridad](../45_INTEGRIDAD_DECISIONES/) (incluye [diseño fase 2](../45_INTEGRIDAD_DECISIONES/FASE2_DISENO.md)), [46 exactitud de inversiones / FIFO](../46_EXACTITUD_INVERSIONES/).
- [especialistas/](especialistas/): informes A (IA), B (UX), C (visual), D (economía), E (escritorio). Se escribieron antes de tener capturas; donde dicen "no verificado en captura", las capturas posteriores confirmaron sus hallazgos principales (ver docs 01–05).
- [herramientas/](herramientas/): `make_fake_db.py` (base de datos ficticia), `shoot.py` (capturas de todas las páginas), `render_mockups.js` (maquetas a imagen).

Todos los datos de capturas y maquetas son **ficticios**.
