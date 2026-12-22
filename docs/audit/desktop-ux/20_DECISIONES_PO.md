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

---

# Decisiones del PO del 21-12-2026

## Prototipo v2.3.1 (19:27 UTC)

**Lo que aprueba el PO:**
- El diseño de la v2.3.1 como **referencia para la futura implementación** de la nueva UX. La iteración del prototipo queda cerrada.
- La prioridad de **Recover** sobre las oportunidades de venta cuando falla la sincronización, incluido el desplazamiento adicional de hasta 361 px en ventanas pequeñas. Era el riesgo residual 2 de [RESULTADOS_PRUEBAS_V2_3_1](maquetas/v2_3_1/RESULTADOS_PRUEBAS_V2_3_1.md).
- Pasar al diseño técnico y al plan de implementación sobre la app PySide6: [25_PLAN_IMPLEMENTACION.md](25_PLAN_IMPLEMENTACION.md) y [26_MAPA_FUNCIONES.md](26_MAPA_FUNCIONES.md).

**Lo que sigue sin autorizar:**
- implementar en producción;
- hacer merge;
- modificar datos o configuración.

Se conservan todas las versiones del prototipo (v1, v2, v2.1, v2.2, v2.3 y v2.3.1). Los flips automáticos siguen bloqueados.

## Observación del segundo asesor: «loaded: unknown» (pendiente de decisión D-06)

**La observación:** cuando Data.lua está escrito pero no hay confirmación de que el juego lo haya cargado («loaded: unknown»), la interfaz debe distinguir claramente esa situación de una sincronización confirmada. Pide estudiar si conviene sustituir la recomendación directa de publicar por una indicación de comprobar la cola en AF-Sell, sin introducir un bloqueo permanente cuando no exista recibo.

**Estudio:** está en [25](25_PLAN_IMPLEMENTACION.md) §3.4.

**Propuesta:**
1. Un chip propio «Written HH:MM · load not confirmed», con icono «?». El verde queda reservado para un recibo del addon.
2. El texto de la acción pasa a «Check in AF-Sell, then post: 200 Mageweave Cloth · expected 2g 36s each», manteniendo «Open Sell queue». La acción sigue en la lista; no pasa a «Postponed».
3. No hay bloqueo: hoy no existe recibo por lista (PR D sin autorizar), así que bloquear sería permanente.
4. El verbo directo vuelve con el recibo (PR D), o, si el jugador marca «Checked in game», hasta la siguiente escritura. Esa marca nunca pone el chip en verde.
6. «/reload pending» tampoco bloquea para siempre: pasa a «loaded: unknown» con la primera de estas señales: registro de carga del addon posterior a la escritura, botón «I typed /reload» o 30 minutos.
5. El mismo texto aparece en la barra superior, en Today, en Sell queue y en Data › Status, con una prueba que lo compara.

Se implementa en N-12 y N-20, sin otra iteración del prototipo. **Pendiente de la decisión D-06 del PO.**

---

# Decisiones del PO del 22-12-2026 (06:07 UTC), sobre el plan 25–27

**Aprobadas: D-01 a D-13.** Detalle y efecto en el plan: [25](25_PLAN_IMPLEMENTACION.md) §12.

**Las que acotan el trabajo:**
- **D-08.** Se autoriza implementar **solo** N-00, N-01, N-02, N-03, N-04, N-05, N-06, N-10, N-11, N-12 y N-13, en PR **borrador**. No hay merge, publicación, instalación ni cambios en los datos o la configuración reales.
- **D-03.** El MVP queda aprobado como objetivo de diseño; implementarlo requerirá una autorización posterior.
- **D-07.** Ejecutar pruebas en el ordenador del PO o usar copias de sus datos requiere una autorización expresa posterior.
- **D-09.** La interfaz clásica nunca se retira automáticamente.

**D-04.**
- Se ocultan «Net realised profit» y «Capital at cost» en Today y Results hasta que ECO-01 esté fusionado y **verificado**.
- «Cash flow 7 d» se mantiene, con su explicación.
- Las pantallas históricas con FIFO llevan una advertencia visible.

**D-06** se aprueba con estas condiciones:
- un indicador distinto del estado confirmado;
- **nunca verde** sin un recibo válido de **la revisión exportada**;
- la acción «Check in AF-Sell, then post» y la cola consultable;
- 30 minutos para pasar de «pending» a «loaded: unknown». Ni el tiempo ni «I typed /reload» son evidencia de carga;
- **no** se implementa «Checked in game»;
- una exportación nueva invalida cualquier confirmación anterior;
- un recibo retrasado de una revisión anterior nunca confirma la actual;
- los estados persisten al cerrar y volver a abrir la app.

**Condiciones del asesor:**
- tamaños de Windows coherentes con el prototipo (853×432 a 1920×1032);
- inventario y referencia de comportamiento independiente para N-06, con revisión económica específica;
- aislamiento activo de `--preview`;
- comprobaciones de la convivencia de interfaces;
- informe al final de la fase 0;
- demostración y guion de 15 minutos al final de la fase 1, antes de la fase 2.
