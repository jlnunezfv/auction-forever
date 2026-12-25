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

## Decisiones del 23-12 (revisión de la fase 1 con un segundo asesor)

Valoración favorable, con observaciones. Efecto en el plan: [25](25_PLAN_IMPLEMENTACION.md) §13.

1. **Desplazamiento horizontal.** La reorganización de las tablas de Today y Flips se aplaza a N-20/N-23, con un criterio de aceptación **obligatorio**: las columnas para decidir y ejecutar la acción principal, visibles sin desplazamiento horizontal en los 9 tamaños aprobados, sin reducir la letra, midiendo por separado ventana, página y tabla interior.
2. **Selector de interfaz:** aprobados la fila «Interface» y la entrada de la bandeja. La clásica sigue siendo la predeterminada hasta que el PO acepte expresamente el MVP.
3. **generatedAt no es un recibo inequívoco.** Se mantiene D-06; el ack-load solo permite «carga sin confirmar»; prueba con dos exportaciones en el mismo segundo.
4. **PR económico independiente autorizado** (borrador, sin merge) para el fallo preexistente de «Add selected» / «Add all» tras un cambio de mercado: reproducir antes de corregir, filas del contexto mostrado y coincidente con el mercado y la región activos, acciones desactivadas durante una recarga incompatible, 12 pruebas mínimas, auditoría del mismo patrón en otras pantallas sin ampliar el alcance, revisión independiente específica.
5. **Capturas `ui-captures`:** conservadas 14 días; el resto de artefactos, sin cambios; estimar el almacenamiento.
6. **Workflow:** opciones `classic`/`new`/`both`, nunca automático en `main`; ejecución completa sobre el SHA final de integración en Windows real; informe automático; ZIP con índice HTML; origen de cada comprobación (offscreen, Windows real, manual).
7. **D-04 también en la clásica**, con aviso comprensible y pruebas de equivalencia.

**Demo:** en preview, «Preview · Game sync disabled», sin falsas alarmas; escenarios simulados disponibles; guion actualizado. **Demo en el ordenador del PO:** autorizada solo con instalación ficticia nueva en una carpeta temporal independiente, `--preview`, sin datos, credenciales, configuración ni instalación reales, sin tocar World of Warcraft, sin descargas de mercados ni API de Blizzard, sin cerrar su aplicación ni el juego, sin instalaciones globales; comprobar antes que no interfiere; entorno virtual aislado; si no se puede garantizar el aislamiento, detenerse y explicarlo. La aceptación personal del PO no se da por hecha.

**Fase 2:** diseño detallado permitido ([30](30_DISENO_FASE2.md)); implementación **no** autorizada. Ningún merge, publicación ni actualización de la instalación habitual. Se mantienen el bloqueo de flips automáticos y las protecciones económicas.

## Decisiones del 24-12 (revisión independiente del cierre de la fase 1)

Arquitectura de navegación: valoración favorable del segundo asesor.

1. **Cierre técnico de la fase 1.** Corregir la causa del desbordamiento de Help › Formulas (vista de 841 px, documento de 842 px, 1366×768 al 150 %). No aumentar la tolerancia, no eliminar la comprobación, no ocultar la barra horizontal dejando contenido inaccesible. Revisar todas las tablas HTML de la metodología en los 9 tamaños. CI completo de Linux y Windows sobre el SHA final. Actualizar la demo local a la versión final conservando la anterior hasta verificarla.
2. **Preview:** los mensajes reflejan siempre el estado efectivo (Today no recomienda Download now/Ctrl+D, la barra inferior no dice que no se envió al addon, Data › Status no muestra la frecuencia de descarga como activa); distinguir configuración guardada y comportamiento efectivo; revisar otras pantallas. What moved compacta y desplegable en ventanas pequeñas. **Backlog:** revisión de la iconografía de navegación (UX-047).
3. **F8:** el mercado de adquisición es explícito y editable en «Record a purchase» (reglas en el mensaje del PO: región y mercado siempre visibles; evidencia inequívoca como valor inicial; `sell_market` o mercado del personaje solo como sugerencia identificada; ambigüedad = selección explícita; corregible antes de confirmar; se conservan región, mercado, artículo, sufijo, unidades y coste; ningún cambio de contexto cambia el destino en silencio; una selección antigua de Holdings no prevalece sobre Profit by item). PR económico propio, sin merge.
4. **Otros hallazgos:** PR económicos autorizados para F1 (Market items), F2/F3 (crafting; Clear nombra el mercado y pide confirmación), F4/F5/F9 (solución común para cambios de región por cualquier vía, con acciones desactivadas durante la recarga) y F6 (ficha del artículo). F7, F10 y F11 aceptados sin cambios. Datos ficticios, pruebas que fallen antes de corregir, revisión económica independiente.
5. **Diario de recomendaciones:** PR independiente autorizado (reproducir en main y en la integración, documentar frente al Decision Journal antes de implementar, Data.lua idéntico, garantías de concurrencia, sin duplicados, aislamiento de Preview, un fallo del diario no invalida la exportación, base dividida y sin dividir, exportaciones manuales, automáticas y al cerrar, éxito de exportación y de registro separados, sin inventar historia).
6. **Fase 2:** D-F2-01 a D-F2-11 decididas (ver [30](30_DISENO_FASE2.md) §14).
7. **N-20:** criterios añadidos de productividad en Today (ver doc 30 §14) y demo de Today antes de completar la fase 2.
8. **Autonomía:** trabajo autónomo en los PR autorizados, revisiones independientes, cambios económicos separados de los de interfaz. Ningún merge sin revisar el SHA exacto. Sin publicación, sin actualizar la instalación habitual, sin tocar datos reales; flips automáticos bloqueados. La aceptación manual de la demo no se da por hecha.
