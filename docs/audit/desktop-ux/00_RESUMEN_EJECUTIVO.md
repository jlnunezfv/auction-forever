# 00. Resumen ejecutivo: auditoría de UX, arquitectura de información y usabilidad de la app de escritorio

**Fecha:** 20-12-2026. **Código auditado:** `main` en `e010d83` (app 2.0.572, Price Broker 2.12.0, Scanner 1.10.0).

**Alcance:** solo análisis y propuesta.
- No se ha cambiado código de producción, ni la base de datos, ni los algoritmos.
- Las capturas son de la app real, pero con una base de datos **ficticia**, en Linux y sin addons configurados.
- Las maquetas usan datos ficticios.

**Informe relacionado:** la integridad de las decisiones económicas está en el [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md). Su fase 1 ya está implementada como PR en borrador, del #150 al #155.

## 1. Puntuación global

**5 / 10.** Es un juicio del equipo, no una medición.
- Las 27 pantallas puntuadas tienen una media simple de 5,4 ([04](04_PANTALLAS.md)).
- Las pantallas de uso diario puntúan más bajo: Today 4,7, In your bags 4,7, Buy list 4,1 y la ficha 5,8.
- Además, hoy había defectos que podían hacer perder oro (§4). Se están corrigiendo en los PR #150–#155.

La base técnica es buena: datos ricos, explicaciones "Why", atajos, historial y tema oscuro cuidado. El problema está en la organización y en la coherencia: el mismo dato y la misma decisión aparecen de forma distinta según la pantalla.

## 2. Las 10 debilidades principales

| # | Debilidad | Backlog |
|---|---|---|
| 1 | Lo que la app manda al juego no se ve ni se confirma. La cola, la lista automática y los borrados no se reenviaban (informe 45) | UX-001, 002, 006, 008 |
| 2 | La ficha de ítem se contradice. En Earthroot la cabecera verde dice "Sell at 37c" y la tabla dice "wait" ([captura](capturas/actual/1920-oscuro/item_earthroot_0_sell.webp)) | UX-021 |
| 3 | Las filas bloqueadas muestran beneficio y probabilidad como si fueran válidos | UX-004 |
| 4 | No hay una cifra canónica de "lo que gané": hay 7–8 cifras distintas, y "Not yet made" aparece en verde | UX-011, 023 |
| 5 | Las posiciones abiertas no tienen un sitio. Una compra como Earthroot no se sigue de la compra a la venta | UX-019, 005 |
| 6 | Hay páginas repartidas entre destinos, con cabeceras, Period y tarjetas ajenas | UX-010 |
| 7 | Las señales de frescura se contradicen: "Download API never" junto a "Data 06:46" | UX-009 |
| 8 | La ventana no cabe en 1366×768 ni al 125 %: el mínimo efectivo es de unos 1413×891. Las pestañas se recortan incluso a 1920 | UX-016 |
| 9 | Hay 351 ajustes a un solo nivel, y `only_my_house` borra datos | UX-017, ECO-06 |
| 10 | El jugador ve herramientas del laboratorio y del PO (Validation Center, "Arrives in G3") | UX-013 |

## 3. Las 10 cosas que hay que conservar

1. Los cinco destinos de trabajo y la zona APP separada, con los atajos Ctrl+1..8.
2. Today como bandeja priorizada, y el doble clic que lleva a la acción.
3. La memoria de la última subpágina y la reanudación en la última página.
4. Los badges de trabajo pendiente.
5. Los tiles de sincronización. Les falta el tercero, app → juego.
6. La luz de frescura por página, que ahora llevará palabras.
7. Settings Simple/Advanced con búsqueda, y Reconfigure que lleva a la pestaña exacta.
8. Los menús contextuales coherentes ("Open item sheet") y Ctrl+E para exportar.
9. Los textos "Why" y "More ▸": la explicación está ahí sin estorbar.
10. El bloqueo de PR #148 y el patrón de lista vacía "qué + por qué + acción".

## 4. Problemas que pueden hacer perder oro

Todos los del informe 45 tienen ya un PR en borrador. Ninguno está fusionado.

| Problema | Estado |
|---|---|
| El precio de la Sell queue tapaba el Wait del addon, y el botón masivo de Today metía filas sin control | A1 #154 |
| Lista automática de compras invisible, que incluía confianza B y C | B1 #152 (apagada por defecto) |
| Lo que se quitaba de las listas no llegaba al juego, y exportaciones viejas podían pisar a las nuevas | C1 #155 |
| Los datos se rejuvenecían al reexportar o recalcular | A0 #151 |
| El objetivo de reventa de un flip (Earthroot, 1s 46c) se usaba sin comprobar que se vendía | A2a #153 |
| Las posiciones abiertas no tienen control de soporte ni estrategia de salida | UX-005 y UX-045 (en el backlog, sin autorizar) |
| `only_my_house` borra datos de otras casas si la casa se detecta mal | ECO-06, P0 del backlog |

**Impacto real medido en tus datos (solo lectura):**
- No hay ninguna pérdida realizada demostrable.
- Earthroot suma 86s 04c de depósitos perdidos y unos 15g 92s inmovilizados.

## 5. Estructura de menús actual

```
Today · Sell (My auctions · In your bags · Sell queue) · Buy (Flips [Flips · Vendor · Between AH] · Buy list [Buy list · Purchases] · Crafting · Crafting Shuffle · Watchlist)
Results (Profit [by item · by day · Paper trades] · Gold · My flips · App accuracy) · Explore (Market · Auction browser)
APP: Data & health (Downloads · Validation Center · Sync & health · In-game scans · Log · Database) · Settings · Help
```

El detalle completo está en [01](01_INVENTARIO.md).

## 6. Las tres alternativas

Las puntuaciones son juicio del equipo, recalculadas tras la revisión independiente ([12](12_ALTERNATIVAS.md)). Máximo 105.

| Alternativa | Idea | Puntuación |
|---|---|---|
| Actual | — | 64 |
| **A · conservadora** | Mismos destinos. Barra de contexto, "Fix now", Purchases como página propia y el laboratorio oculto | 71 |
| **B · orientada a tareas** | Today · Sell (My auctions, Inventory, Positions, Sell queue) · Buy (Flips, Shopping list) · Craft · Results (Overview, Trades, Profit, Gold ledger) · Market (Items, Watchlist) · Data · Settings · Help, y Lab solo para desarrollador | **81** |
| **C · cockpit** | Modos Now / Workbench / Book / Insights, tabla maestra con lentes, paleta ⌘K y ventana mini | 61 |

## 7. Recomendación

**La dirección de B, implantada por fases (A → B).** De C solo se toman el panel de detalle L2 y, más adelante, la paleta Ctrl+K.

**Por qué B:**
- Organiza la app según el ciclo de trading: comprar, tener, publicar, vender y resultado.
- Da un sitio a las posiciones y al capital.
- Deja una cifra por concepto.
- Mantiene Flips como bandeja única de oportunidades (decisión 2).

**Límites de la recomendación:**
- La ventaja sobre A es moderada (+6 a +12 según la variante, [12](12_ALTERNATIVAS.md) §sensibilidad).
- Las fases 3–4 (Positions, Results › Overview) dependen de corregir el FIFO (ECO-04) y de tener datos de uso.
- Si Positions no se autoriza, quedarse en A es razonable.

El detalle está en [15](15_EXPERIENCIA_RECOMENDADA.md).

## 8. Maquetas

- **[Prototipo navegable](maquetas/prototipo.html):** se abre con doble clic. Tiene "Compare with current" y tema claro u oscuro.
- **Imágenes:** [maquetas/png/](maquetas/png/). La lista y lo que muestra cada una están en [13](13_MAQUETAS_Y_PROTOTIPO.md).
- **Imprescindibles:**
  - [B · Today](maquetas/png/B_main.webp)
  - [B · Flips con detalle](maquetas/png/B_buy.webp)
  - [B · Flip bloqueado (Earthroot)](maquetas/png/B_blocked.webp)
  - [B · Sell queue](maquetas/png/B_queue.webp)
  - [B · Positions](maquetas/png/B_positions.webp)
  - [B · Shopping list](maquetas/png/B_shopping.webp)
  - [B · Data › Status](maquetas/png/B_data.webp)
  - [B · error de sincronización](maquetas/png/B_syncerr.webp)
  - [B · datos viejos](maquetas/png/B_stale.webp)

## 9. Más valor con menos esfuerzo

Son quick wins de tamaño S ([14](14_BACKLOG_UX.md)):
- Filas bloqueadas sin beneficio y con "Add anyway" (UX-004).
- Recuentos coherentes de flips (UX-012).
- Casa en la barra superior (UX-014).
- Confirmaciones y "Undo" (UX-018).
- "Paper value" en gris (UX-023).
- Textos legibles de Recent support (UX-025).
- Errores sin excepción de Python (UX-026).
- Contraste del tema claro (UX-030).
- "Sync && health" (UX-032).
- Formatos sin falsos 100 % (UX-039).
- Una sola línea de decisión en la ficha (UX-021, tamaño M).

## 10. Hoja de ruta

Detalle en [17](17_HOJA_DE_RUTA.md).

0. **Seguridad económica.** Son los PR #150–#155 (E0 → A1 → B1 → A0 → A2a → C1), más UX-Q1 y UX-Q2.
1. **Quick wins.** Antes, una campaña de capturas en Windows.
2. **Contexto y sincronización:** barra superior, frescura única, refresco que no pierde el estado y ventana de 1366×768.
3. **Estructura B.** Requiere antes la corrección de ECO-04, registro de uso y un interruptor de vuelta atrás.
4. **Pulido:** teclado, accesibilidad, Help y Ctrl+K.

## 11. Decisiones de producto que necesito de ti

> **Respondidas por el PO el 20-12 a las 10:54:** ver [20_DECISIONES_PO.md](20_DECISIONES_PO.md), que prevalece sobre este apartado.

1. ¿Apruebas la dirección B por fases? ¿O prefieres quedarte en A si no se autoriza Positions?
2. ¿Autorizas Positions (UX-019) y la iniciativa "Investment monitoring & exit strategy" (UX-045), sabiendo que dependen de ECO-04 (FIFO)?
3. Cambian 5 de los 8 atajos y Help pasa a F1. ¿Lo aceptas?
4. ¿Mover el laboratorio (Validation Center, App accuracy completo) detrás de "Developer tools"?
5. ¿Pasa `only_my_house` a pedir confirmación antes de borrar (P0)?
6. ¿Mantenemos el preset de riesgo? Es una decisión económica, no de UX.
7. ¿Registro de uso local y opcional, para validar las fases 3–4?
8. ¿Pruebas con 3–5 jugadores ([18](18_PRUEBAS_Y_ACEPTACION.md))?

## 12. Limitaciones: lo que no está verificado

- **No hubo pruebas con usuarios.** Los clics y tiempos de [03](03_RECORRIDOS.md) son estimaciones a partir del código y las capturas.
- **Las capturas tienen tres límites:**
  - Se hicieron en Linux, con fuentes Linux y sin escalado de Windows.
  - No hay capturas reales a 2560 ni 4K.
  - Datos ficticios sin addons: UX-009, UX-016 y UX-026 pueden deberse en parte a ese entorno.
- **Cifras de Earthroot en las maquetas:** se mezclan cifras reales con otras ilustrativas.
- **Las puntuaciones son juicio del equipo.** La revisión independiente corrigió un error de suma.
- **Positions y las cifras canónicas** dependen de un FIFO con un problema conocido (ECO-04).

## 13. Documentación y PR

- **[PR 149](https://github.com/jlnunezfv/auction-forever/pull/149)** (Draft, solo documentación, sin merge). Índice en [README.md](README.md).
- **[Revisión independiente](19_REVISION_INDEPENDIENTE.md)** y respuesta del equipo al final del doc 19.

---

## Resumen autónomo para un segundo asesor de producto

**Qué es.** Auction Forever es una app de escritorio (PySide6) que descarga los precios de la casa de subastas de WoW Classic Forever, los analiza y prepara qué comprar, vender y craftear. Dos addons ejecutan esas decisiones en el juego: Price Broker publica y compra, y Scanner escanea.

**Qué se hizo.**
- Auditoría con cinco especialistas (arquitectura de información, UX, visual, decisiones económicas y escritorio/accesibilidad) y un revisor crítico independiente.
- 38 capturas reales de la app con datos ficticios.
- Recorridos J01–J28 y 27 pantallas puntuadas.
- Backlog UX-001..045.
- Tres alternativas y un prototipo navegable con 25 pantallas.

**Diagnóstico.**
- Los datos y la lógica son ricos, pero la presentación es incoherente: la misma decisión dice cosas distintas según la pantalla.
- El ciclo app → juego no se cierra: no se veía qué recibía el addon.
- Las cifras de resultado se multiplican y las posiciones abiertas no existen como concepto.
- La ventana no cabe en portátiles.
- El laboratorio del PO está a la vista del jugador.
- Lo más grave era económico: el precio de cola que tapaba el Wait, la lista automática invisible, los borrados que no llegaban y los datos que se rejuvenecían. Está en un informe aparte (45) y su corrección ya existe en seis PR en borrador, revisados de forma independiente.

**Propuesta.**
- Dirección "orientada a tareas" (B) por fases, con Flips como bandeja única de oportunidades.
- Una línea de decisión por artículo, que no se contradice entre pantallas.
- Divulgación L1 (fila), L2 (panel lateral) y L3 (ficha).
- Una cifra canónica por concepto: Realised profit, Cash flow, Capital at work, Paper value.
- Sell › Positions para seguir cada inversión.
- Una barra de contexto con casa, edad real de los datos y estado de escritura en Data.lua.
- Lab oculto.

**Margen de la propuesta.** B gana a A por un margen moderado (unos 10 puntos sobre 105), así que no es una victoria clara.

**Qué falta.**
- Validación con usuarios y en Windows.
- La corrección del FIFO (ECO-04) antes de Positions.
- Las decisiones del PO de §11.

**Riesgo principal.** Rediseñar la navegación antes de cerrar la integridad app ↔ juego, por eso la fase 0 va primero.
