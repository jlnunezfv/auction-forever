# Fase 2 de integridad económica: diseño (no autorizada para implementación)

Fecha: 20-12-2026. Base: decisiones del PO de las 07:49 (§16 del informe 45) y de las 10:54 (I-01 a I-05, R-01 a R-03), cierre de la fase 1 (`/mnt/project-files/integridad-fase1/CIERRE_FASE1.md`) e informe 46 (exactitud de inversiones, `46_EXACTITUD_INVERSIONES.md`).

**Regla general:** nada de esta fase cambia los algoritmos de precio ni las estadísticas. Cada PR es independiente, en Draft, con revisión independiente, y solo se fusiona con autorización expresa del SHA.

## 0. PR de la fase 2 y orden

| Orden | PR | Contenido | Depende de |
|---|---|---|---|
| 1 | **B2** | Contadores por intención, gasto acumulado, exposición, exclusiones visibles, revalidación de flips aceptados | Fase 1 fusionada |
| 2 | **A3** | Identidad estable de las entradas de la Sell queue y atribución de publicaciones (I-03). Primero la propuesta técnica (§3) y después el PR | A1 |
| 3 | **A2b** | Modos Live, Minimum y Manual de la cola, "Use my price" y Journal ampliado (decisiones 3, 4 y 6) | A3 |
| 4 | **A4** | Taxonomía de antigüedades y el ajuste avanzado de 24 h (I-04) | A0 |
| 5 | **D** | Procedencia completa, revisiones y estados de sincronización por lista | C1 |
| 6 | **E1** | Aceptación de punta a punta (app → Data.lua → addon → Journal → importación) | Todo lo anterior |
| — | **Investment Monitoring** | I-05 (validación de compras recientes y posiciones). Depende del bloque 1 del informe 46 (libro de lotes) | Informe 46 |

**Los flips automáticos siguen desactivados hasta que B2 esté fusionado y aceptado** (R-03).

## 1. Presupuesto: tres conceptos distintos (I-02)

| Concepto | Qué limita | Hoy (fase 1) | Fase 2 |
|---|---|---|---|
| **1. Límite por exportación** | Coste máximo (precio máximo × unidades) de los flips automáticos presentes en la lista **a la vez** | Existe (`AUTO_BUDGET`). Se recalcula desde cero en cada exportación | Se mantiene, con el nombre "Automatic flips on the list at once" |
| **2. Gasto acumulado por periodo** | Oro realmente gastado en flips automáticos dentro de una ventana (por ejemplo 24 h o 7 días) | **No existe** | Nuevo: "Automatic flips: spend per period" |
| **3. Capital comprometido** | Coste de las posiciones abiertas (unidades compradas aún no vendidas, a coste conocido, más un recargo explícito por coste desconocido) y de las compras pendientes | **No existe** | Nuevo: "Capital tied up in open positions: at most". Requiere el libro de lotes del informe 46 |

### 1.1 Ejemplo obligatorio (presupuesto 20g, compras 15g, nueva exportación)
- **Hoy:** la app vuelve a ofrecer hasta 20g. El límite por exportación no es una garantía de gasto.
- **Fase 2:** gasto en la ventana = 15g, así que el límite del periodo deja 5g. La app solo exporta flips cuyo coste máximo quepa en 5g (`min(límite por exportación, restante del periodo, restante de capital)`).
- **En el juego:** el addon recibe `autoSpend = { cap, windowH, spentAtExport, exportAt }` y suma sus propias compras automáticas de `buyLog` posteriores a `exportAt`. Rechaza Ask price y Confirm si la compra supera lo restante, así que dos compras entre exportaciones tampoco superan el límite.
- **Si el gasto no se puede calcular** (falta `buyLog`, importación atrasada): el restante se trata como 0, es decir, no se compra nada automático.

### 1.2 Capital comprometido
- **Capital comprometido** = suma, por lote abierto, de unidades restantes × coste unitario conocido, más las compras en curso o desconocidas (UNKNOWN cuenta como compradas).
- **Lotes de coste desconocido:** cuentan con un valor de sustitución declarado (por ejemplo el precio máximo de la recomendación). Nunca cuentan como 0.
- **Hasta que exista el libro de lotes** (informe 46, bloque 1), este control no puede calcularse con fiabilidad. Por eso los flips automáticos no se habilitan.

## 2. Contadores y exclusiones (decisiones 8 y 10, I-01)

### 2.1 Clave del contador
- **La clave es mercado + objeto + sufijo + intención** (`resale` o `craft`), no el origen de la entrada. Reventa manual y flip comparten contador; crafting tiene otra intención.
- **Identidad estable:** la app asigna `entry_id` (UUID) a cada decisión de compra (`my_shopping.entry_id`, más `intent` y `decided_at`) y lo exporta. Editar el precio o volver a guardar la entrada no cambia ese id (sin REPLACE de `added`).
- **Contador en el addon (`buyCount`):** por clave de intención. Guarda lo comprado desde la decisión vigente (`decided_at`) y no se reinicia cuando un flip sale de la lista y vuelve, ni cuando cambia el origen (resuelve E0:D-source, D-resave y D-flipback).
- **Solo una nueva intención explícita reinicia:** que vuelvas a añadir la entrada o que amplíes la cantidad. Ampliar de 100 a 200 deja 100 restantes.
- **Migración:** al cargar se crea el contador nuevo a partir de `buyLog` por clave de intención, igual que la siembra de 2.4.1.
- **En la app:** desglose por intención con cantidad recomendada, autorizada, comprada, autorizada restante y adicional potencial (decisión 10).

### 2.2 Exclusiones (I-01)
- **Ya implementado (B1):** la exclusión se guarda en la BD y dura entre reinicios, recálculos, descargas y exportaciones. Es por región, mercado, objeto, sufijo e intención, y no afecta a crafting.
- **Fase 2, pantalla "Exclusions":** lista de exclusiones activas con motivo y fecha, y botón "Re-enable" por fila.
- **Flips:** el objeto sigue apareciendo en Flips con la etiqueta "Excluded from automatic buy list" para que puedas reconsiderarlo. La exclusión solo afecta a la incorporación automática.

### 2.3 Revalidación de flips aceptados (decisión 5)
- **En cada exportación:** se revalida el soporte reciente de los flips aceptados.
- **Aviso:** a las 12 h.
- **Si pierde el soporte:** el flip sigue en tu lista (es tu decisión), pero se exporta con `warn`, y AF-Buy pide "Buy anyway" con el motivo.

## 3. Identidad de las entradas de la Sell queue y atribución de publicaciones (I-03), propuesta técnica

**Principio:** solo las publicaciones hechas **desde una entrada concreta** consumen las unidades de esa entrada.

| Aspecto | Diseño |
|---|---|
| Identidad | `my_sell_queue.entry_id` (UUID estable) creado en el alta. Se exporta en `sellQueue[i].id`. Una reincorporación de una entrada completada = **nueva** entrada con nuevo id (nueva intención), nunca reabre la antigua |
| Origen de la publicación | Al publicar con una fila de la cola seleccionada, el addon guarda en el registro de la publicación `qe = entry_id` y la cantidad. Una publicación desde las bolsas del mismo objeto **no** lleva `qe` y no consume la entrada |
| Estados por publicación | `sent` (pulsado) → `created` (AUCTION_CREATED / confirmación) → `failed` (error del juego) / `unknown` (sin respuesta) |
| Consumo | Solo `created` consume. `failed` no consume. `unknown` **reserva** las unidades (se muestran como pendientes) y nunca se cuenta dos veces. Se resuelve al importar o al ver la subasta |
| Publicaciones parciales | Se acumulan. La entrada queda abierta mientras queden unidades |
| Cancelaciones | Cancelar una subasta creada desde la entrada **devuelve** sus unidades a la entrada (vuelven a las bolsas). La cancelación se enlaza por id de subasta |
| Varios personajes | La entrada pertenece al mercado de la fila (decisión 14). Cualquier personaje de ese mercado puede consumirla, y siempre con `qe` |
| Mercados | Una publicación en otro mercado nunca consume la entrada |
| /reload y reinicio de la app | El addon guarda las publicaciones `sent`/`unknown` en SavedVariables con su `qe`. La app importa por id de publicación (idempotente), así que no hay doble descuento |
| Correos | Ventas y expiraciones se enlazan a la subasta y de ahí a la entrada. Sirven para los resultados, **no** para las unidades (expirar no reabre unidades; se repone como acción explícita) |
| "Vender todo" sin cantidad | `units = nil` significa "las unidades del objeto en las bolsas del personaje que publica desde la entrada". La entrada se completa cuando una publicación desde ella deja **0 unidades** del objeto en esas bolsas. Publicar un lote parcial **no** la completa |
| Doble descuento | La clave de consumo es (entry_id, id de publicación). Un mismo id nunca se suma dos veces |

**Tests de aceptación:** parcial 40 de 100; publicación manual del mismo objeto (no consume); reincorporación (id nuevo); cancelación; fallo; desconocido + /reload; dos personajes; otro mercado; reinicio de la app; "vender todo" con un lote parcial.

## 4. Antigüedad de los datos (I-04): un solo esquema, sin ajustes contradictorios

| Concepto | Qué mide | Ajuste | Valor inicial | Dónde se aplica |
|---|---|---|---|---|
| Antigüedad general de mercado | Edad del escaneo usado (`marketSnapshotAt`) | **Advanced: "Market data is stale after"** (nuevo, exportado como `staleMarketH`) | 24 h | Avisos y luz de datos de app y addon |
| Caducidad de recomendaciones de compra | Flip automático | `flip_auto_max_age` (existente) | 6 h | Exportación + Ask price/Confirm (R-02) |
| Caducidad de evidencia de reventa | `fsAt` del soporte reciente | `flip_target_max_age` (existente) | 6 h | Data:FlipCheck (A2a) |
| Antigüedad de precios manuales | Edad de tu precio en la cola | Aviso 72 h, reconfirmación 14 d (decisión 6) | 72 h / 14 d | A2b |
| Cotizaciones en vivo | Cotización del juego | Fijo | 30 s | Buy:Confirm |

**Reglas:**
1. Límite efectivo de cada protección = `min(específico, general)`. El general **nunca** relaja un límite más estricto.
2. El addon usa 24 h si `staleMarketH` falta (Data.lua antiguo): mismo comportamiento que hoy.
3. Un solo ajuste por concepto: no se crean ajustes equivalentes.
4. El texto de Settings muestra la relación ("never loosens the 6 h limits").

## 5. Validación de compras recientes y posiciones (I-05), parte de Investment Monitoring

- **Qué se evalúa:** cada lote abierto del libro de lotes (informe 46), aunque el objeto ya no sea candidato a flip.
- **Entradas:** objetivo original, precio de adquisición, cantidad comprada y pendiente, volumen reciente al objetivo, liquidez, inventario competidor, antigüedad, depósitos perdidos, comisión, coste acumulado, precio de equilibrio (`coste acumulado / unidades pendientes / (1 − comisión)` más depósitos esperados), mercado actual y calidad de la evidencia.
- **Regla de tamaño:** la evidencia lleva `evidence_units` (unidades vendidas a ese precio en el horizonte). Si las unidades pendientes superan `k × evidence_units` (k a decidir), el estado es "cannot validate this size". La evidencia de un lote pequeño nunca valida una posición mucho mayor.
- **Estados:**
  - "On track"
  - "Target not supported now"
  - "Below break-even at current market"
  - "Cannot evaluate", con el motivo
  - Ninguno se presenta como beneficio realizado.
- **Requisito previo:** el libro de lotes con coste desconocido explícito (informe 46, bloque 1). Sin él no se autoriza Positions (UX-PO-02).

## 6. Observaciones abiertas de la fase 1 que pasan a la fase 2
- Modo Undercut para objetos **sin** objetivo de flip: muestra el precio de la app hasta que llega la búsqueda. Propuesta: el mismo estado "Checking live market..." en Undercut para todos los objetos, porque ese modo depende por definición de la subasta.
- Cambiar un ajuste mientras se comprueba el mercado borra un precio escrito a mano (comportamiento previo). Propuesta: conservar `priceEdited` en los cambios de ajuste que no afectan al precio.
- Las pruebas del ejecutable de Windows solo se ejecutan en main.

## 7. Criterios de aceptación de la fase 2 (resumen)
1. Los 5 expected failures de E0 pasan a ser tests normales: A-addon y A-journal con A2b; D-source, D-resave y D-flipback con B2.
2. Ejemplo 20g / 15g: la siguiente exportación ofrece como máximo 5g, y el addon rechaza superar el restante entre exportaciones.
3. Ninguna publicación sin `qe` consume una entrada de la cola, y ningún (entry_id, publicación) se cuenta dos veces.
4. Ningún límite específico se relaja por el ajuste general.
5. Los flips automáticos se pueden activar solo con B2 fusionado y aceptado en el juego.
