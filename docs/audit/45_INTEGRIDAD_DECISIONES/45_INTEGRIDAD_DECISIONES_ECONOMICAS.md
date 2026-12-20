# Integridad de las decisiones económicas y coherencia app ↔ addon

Iniciativa prioritaria pedida por el PO el 2026-12-20 07:03 UTC en el hilo del proyecto
"Audit desktop app UX and navigation". Informe independiente de la auditoría UX
(`docs/audit/desktop-ux/`), que lo enlaza.
Sólo investigación y diseño: **no se ha cambiado el repositorio** (`main e010d83`, `git status`
limpio salvo `docs/audit/desktop-ux/`, que ya estaba sin seguimiento antes de empezar), ni
se han modificado datos reales (la retrospectiva de §9.1 leyó los datos reales en solo lectura).

Etiquetas: **[Verificado en código]** (con `fichero:línea`), **[Reproducido]** (ejecutado de
verdad con el código del repo contra bases de datos temporales y ficticias, o con el Lua real del
addon bajo el mock de WoW del repo), **[Verificado en datos]** (consultas de solo lectura sobre los datos reales, §9.1) e
**[Hipótesis]**. Los precios van en cobre salvo que se diga otra cosa (1s = 100c, 1g = 100s).

Material entregado junto al informe:

| Fichero | Qué es |
|---|---|
| `repro/repro_app.py` → `repro/out_app.txt` | 6 escenarios de la app (A, C, D, E, E2, presupuesto/mercado, carrera) con el código real |
| `repro/repro_addon_sellqueue.py` → `repro/out_addon_sellqueue.txt` | El precio de la cola tapa el Wait del addon y el Journal lo registra como "seguido" |
| `repro/repro_addon_buycount.py` → `repro/out_addon_buycount.txt` | Contadores de unidades del Buy tab al cambiar de origen manual ↔ flip |
| `queries/retrospectiva.sql`, `queries/retro_readonly.py` | Retrospectiva de solo lectura (probadas sobre datos ficticios; la retrospectiva real de §9.1 se hizo con consultas equivalentes de solo lectura en la VM) |

Cómo se ejecutan: `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 python3 repro/<script>.py`
(crean y borran sus bases de datos temporales bajo `repro/`).

---

## 0. Resumen ejecutivo

**El problema de fondo.** Hoy una recomendación económica no viaja con su procedencia ni con
su caducidad. La app guarda en las listas (Sell queue, Buy list) **números sueltos** (un precio,
un máximo, unas unidades) copiados de una pantalla en un momento dado. Al exportarlos se
convierten en órdenes para el addon sin decir de dónde vienen, cuándo se decidieron ni si
siguen siendo válidos. El addon los obedece por encima de su propio análisis en vivo, y el
Decision Journal los registra como si fueran la recomendación. Además, que el addon reciba un
cambio depende de qué botón se haya pulsado.

**Confirmados (con reproducción).**
1. **A. La Sell queue sustituye el análisis en vivo.** Un precio de la cola reemplaza la
   sugerencia del addon, incluido un **Wait por suelo de la app o por coste de crafteo**: el
   botón pasa de "Type a price" a "Post", el tono naranja desaparece y se publica por debajo del
   suelo. El Journal guarda `rec_kind=POST`, `rec_price=<precio de cola>`, `action=POST`: la
   recomendación original **no se conserva** [Reproducido]. "Add the Sell rows to the sell
   queue" (Today) mete en bloque, sin confirmar, filas Sell a `price_24h_80` (no `rec_price`, sin
   mirar el Wait), además de filas "Let it expire, then repost" [Reproducido].
2. **B. Buy list automática.** Con el ajuste por defecto ("Send every clear flip to the Buy
   tab" = on, `flipping.py:50`), cada `flip_ok=1` de **todos los mercados**, incluida la
   confianza C, va al Buy tab del juego. La Buy list de la app no lo muestra y no hay
   revalidación al exportar ni al ejecutar, salvo la de PR #148, que se hace en la ejecución de
   estadísticas [Reproducido].
3. **C. Quitar o vaciar no reenvía.** Quitar o vaciar en la Sell queue o la Buy list no
   reescribe Data.lua, y tampoco lo hacen las altas manuales en la Buy list. **Respuesta
   explícita: las altas manuales a la Buy list NO provocan un envío inmediato; sólo actualizan la
   base de datos** [Reproducido].
4. **D. Las compras borradas reaparecen.** Al borrar una entrada manual reaparece el flip
   automático de la misma clave con otro máximo, otras unidades y otra reventa (en la
   reproducción: 40c/100 uds → 59c/4.302 uds, de 4.000c a 253.818c de exposición) [Reproducido].
   El contador de unidades compradas del addon depende del origen: con 100 ya compradas como
   entrada manual, el flip vuelve a ofrecer 4.302. Un flip que sale y vuelve, o una entrada
   manual que se guarda de nuevo, también empieza de cero [Reproducido].
5. **E. Las altas sobrescriben decisiones anteriores.** Toda alta a la cola sobrescribe precio y
   unidades de una entrada existente y conserva su posición y su `added_at` [Reproducido].
   Consecuencia: si el artículo ya se publicó, volver a añadirlo **no llega nunca al addon**
   (queda "hecho" para siempre) aunque la app diga "Added to the sell queue" [Reproducido].
6. **Otros del mismo tipo.**
   - La cola se guarda en el **mercado mostrado**, no en el de la fila (una subasta de Alianza
     acaba en la cola de Horda) [Reproducido].
   - El envío manual no incluye el presupuesto ni escribe `rec_journal` [Reproducido].
   - Una carrera con escrituras diferidas manda un Data.lua sin el cambio y nunca reenvía
     [Reproducido].
   - El addon mide la "antigüedad" por `generatedAt`, de modo que **regenerar Data.lua rejuvenece
     recomendaciones viejas** [Verificado en código].

**Riesgo económico real.** El riesgo más alto es vender por debajo del valor (precio de cola
viejo o bajo el suelo) y comprar grandes lotes automáticos sin revalidar. **Earthroot no lo
causó la Sell queue.** Las publicaciones del 18-12 llevan los códigos `USER_MODE, FLIP_RESALE`,
no `APP_QUEUE_PRICE` (doc 44 §2). La compra sí vino del flip automático, que PR #148 habría
bloqueado. **Impacto histórico real (§9.1, solo lectura):** 0 publicaciones con precio de la
cola registrado (cota inferior); 3 compras automáticas (4.495 uds, 42g 10s 86c); ninguna de grado C
entre las 2 con evidencia de confianza (Earthroot era B; 12027 sin foto); ninguna pérdida realizada demostrable. Earthroot cuesta hoy 86s 04c de
depósitos y tiene ≈15g 92s inmovilizados (4.302 uds sin vender).

**Hoy, sin código (§12; el orden importa).**
- Revisar la Sell queue en todos los mercados y quitar las entradas con precio (hoy está vacía).
- Desactivar "Send every clear flip to the Buy tab", y sólo después enviar y hacer /reload.
- No usar "Add the Sell rows to the sell queue"; usar "Add to sell queue" de la ficha, que deja
  el precio vacío (precio en vivo).
- Tras quitar o vaciar algo, pulsar "Send to Price Broker now" y hacer /reload.
- En el juego, desconfiar de "Why: the price you set in the app's sell queue".

**Plan (§11).** Cuatro PR urgentes y pequeños (A0 antigüedad en el addon, A1 cola segura sin
precios exportados, B1 flips automáticos fuera por defecto + transparencia, C1 toda mutación
exporta) y tres estructurales (A2 addon/Journal,
D procedencia/frescura/sincronización por revisiones, E pruebas de punta a punta).

**Revisión independiente (§15).** Hecha. Confirma el diagnóstico y ha cambiado el plan: A1 deja
de exportar precios de cola, nuevo PR A0 en el addon, `FLIP_RESALE` entra en A2, y las medidas
de hoy se reordenan (limpiar antes de enviar).

---

## 1. Principio de diseño y análisis del ciclo de vida

**Principio propuesto (para aprobación del PO).**

> Una decisión económica viaja con su **procedencia** (quién o qué la generó, con qué datos, de
> qué fecha) y su **modo** (intención, mínimo o precio explícito). Quien la ejecuta la
> **revalida** contra la información más reciente disponible.
> Ningún dato automático sustituye en silencio una decisión explícita del usuario, y ninguna
> instantánea antigua sustituye en silencio un análisis más reciente.
> El usuario puede contradecir al sistema de forma consciente, y ese desacuerdo queda registrado
> como tal.
> Escribir un fichero no es entregarlo; entregarlo no es cargarlo; cargarlo no es ejecutarlo.

### 1.1 Tabla de las 12 etapas

| # | Etapa | Dónde ocurre | Puntos de pérdida, obsolescencia o cambio de significado | Evidencia |
|---|---|---|---|---|
| 1 | Generación | `kpis.compute_kpis` → `analysis.market_v2` → `item_kpis` (rec_price, sell_when, price_24h_80, flip_*) | Cada ejecución **borra y reescribe** `item_kpis` por región: no queda historial salvo la foto diaria (`kpi_snapshots`, 1/día) y `rec_journal` (sólo en exportaciones automáticas). PR #148 se evalúa aquí y sólo aquí | `kpis.py:1309-1311`, `analysis.py:809-821`, `broker_export.py:652-656` [Verificado en código] |
| 2 | Presentación | Today, Flips, My auctions, Holdings, ficha | Today usa como precio Sell el **24 h price** (`portfolio.py:161`), no `rec_price`, y no aplica el Wait a filas Sell (`page_home.py:47-51`); My auctions sí filtra Wait (`:30`). Flips oculta el grado C por defecto (`page_lists.py:42-46`), pero la exportación automática lo envía | [Verificado en código] |
| 3 | Selección | Menús contextuales, botones | El precio que viaja depende del punto de entrada (tabla §4): "suggested", "24 h price", "price now" de una **alerta de compra**, o ninguno | `page_home.py:121-123`, `page_myauctions.py:408-409`, `page_item.py:165-166` [Verificado en código] |
| 4 | Incorporación | `sellqueue.ADD_SQL`, `add_shopping` | Upsert que **sobrescribe** precio y unidades y conserva `position`/`added_at` (cola); `INSERT OR REPLACE` que **reinicia `added_at`** (Buy list). Mercado = el mostrado (`ctx.market`), no el de la fila | `sellqueue.py:26-31`, `market.py:742-749`, `core.py:243` [Reproducido] |
| 5 | Persistencia | `WatchlistStore._write` → `LateWrites` | Si la BD está ocupada, la escritura se difiere; tras 5 intentos se descarta con un aviso sólo en el log ("A change of yours could not be saved") | `market.py:699-714`, `background.py:478-503` [Verificado en código] |
| 6 | Exportación | `broker_export.collect/export` | Las entradas no llevan origen detallado ni fecha de decisión; los flips no llevan ninguna fecha. Precedencia por clave: el manual pisa al flip y el flip reaparece al borrar el manual. El envío manual va sin presupuesto, con conexión de solo lectura (sin `prune_posted` ni `rec_journal`). No hay id de exportación ni revisión de lista | `broker_export.py:254-290, 346-348`, `page_settings.py:592-594` [Reproducido] |
| 7 | Carga en el addon | `/reload` o login | El addon sólo ve Data.lua tras /reload. La app **no sabe** qué versión cargó salvo por la línea `dj.ackLoads` (`L|session|at|generatedAt|…`), que llega en la siguiente importación de SavedVariables | `Journal.lua:670-680`, `synchealth.py:7-24` [Verificado en código] |
| 8 | Mercado en vivo | `Data.Suggest`, búsqueda de la AH | Para el addon, un dato es "viejo" si `generatedAt` > 24 h, no si el dato de mercado (`dataAt`) es viejo: **reexportar rejuvenece** | `UI.lua:1830`, `Data.lua:139`, `BuyUI.lua:756-757` [Verificado en código] |
| 9 | Ejecución | `UI:ApplySuggestion`/`DoPost`, `Buy` Confirm | El precio de la cola **reemplaza** la sugerencia, incluso un Wait. El Buy tab sólo protege con `maxPrice` y la antigüedad de la cotización (30 s); el presupuesto es informativo | `UI.lua:1809-1814`, `Buy.lua:554, 1209`, `BuyUI.lua:17` [Reproducido] |
| 10 | Confirmación | Eventos de la AH, `buyLog`, `postLog` | Compras ambiguas → UNKNOWN y respuesta manual (`/pbf buy bought/failed`); está bien resuelto | `Buy.lua:592-680` [Verificado en código] |
| 11 | Registro | Decision Journal (`dj.ring`), `postLog`, `buyLog` | El Journal **no guarda** la recomendación previa a la sustitución por la cola; sólo el código `APP_QUEUE_PRICE` (máx. 3 códigos, los `USER_*` primero). Publicar al precio de la cola cuenta como `action=POST` ("seguido") | `Journal.lua:1834-1860, 238-258` [Reproducido] |
| 12 | Reconciliación | Importación (`ownresults`, `decisionjournal`, `wonmails`), `prune_posted` | Una entrada de la cola sale cuando hay posts **posteriores a su `added_at`**. Como el upsert conserva `added_at`, una entrada re-añadida queda "hecha". La poda sólo ocurre en exportaciones con conexión de escritura | `sellqueue.py:60-103`, `broker_export.py:400-411` [Reproducido] |

---

## 2. Hallazgos A, B, C

### Hallazgo A — La Sell queue sustituye el precio en vivo (y el botón masivo de Today)

**Causa raíz.** La cola guarda un **precio absoluto** copiado de una pantalla y el addon lo
trata como una orden que prevalece sobre todo su análisis en vivo:

```lua
-- addon/PriceBrokerForever/UI.lua:1809-1811
local q = self.selectedQueue and self.selectedQueue.entry
if q and q.price and q.price > 0 then
    price, reason = ns.RoundPrice(q.price), "the price you set in the app's sell queue"
```

Esto ocurre **después** de `Data.Suggest`, que ya había calculado suelo, suelo de crafteo, Wait
y muro. `waitSuggested` se recalcula a partir del `price` sustituido (`UI.lua:1814`).

**Archivos y líneas.**
- Addon: `UI.lua:1795-1840` (ApplySuggestion), `UI.lua:1566-1578` (PostTone: sólo el Wait por
  tiempo de la app sobrevive como tinte).
- App: `gui/page_home.py:158-170` (`_queue_all`), `:18-60` (`actions`), `:121-123` (menú
  contextual), `portfolio.py:161` (precio Sell = `price_24h_80`), `sellqueue.py:26-31`.
- Journal: `Journal.lua:1824-1832, 1834-1860`.

**Condiciones.** Una entrada de la cola con `price` > 0 para el artículo abierto, en el mercado
actual. La pestaña la abre sola: la primera entrada de la cola se selecciona automáticamente.

**Escenario reproducible** [Reproducido, `repro_addon_sellqueue.py`, Lua real]. Datos: app p8
1.000c, suelo 800c; en vivo, 50 uds de otro vendedor a 500c.

| Caso | Precio en la caja | Botón | Tono | Razón mostrada | Journal (rk / rp / acción / códigos) |
|---|---|---|---|---|---|
| Sin cola | vacío | "Type a price" | wait | "Wait: the app's floor (800) is above the cheapest auction (500)…" | — |
| Cola 1.450 | 1.450 | Post | ninguno | "the price you set in the app's sell queue" | POST / 1450 / **POST** / APP_QUEUE_PRICE |
| Cola 600 | 600 (**bajo el suelo**) | Post | ninguno | ídem | POST / 600 / **POST** / APP_QUEUE_PRICE |
| Wait por tiempo (later, 12 h), en vivo 950, sin cola | 949 | Post | wait | "undercut it" | POST / 949 / POST / BASE_UNDERCUT |
| ídem, cola 700 (26 % bajo el más barato) | 700 | Post | wait | "the price you set…" | POST / 700 / POST / APP_QUEUE_PRICE |

Y en la app [Reproducido, `repro_app.py` escenario A/E]: con Earthroot ficticio en la cola desde
la ficha (precio vacío = en vivo) y Silverleaf desde My auctions a 50c, "Add the Sell rows" deja
Earthroot a **145** (su `price_24h_80`, aunque `sell_when='later'` y `rec_price=60`), Silverleaf
a **45** y añade una fila "Let it expire, then repost" de otro mercado. Todo sin confirmación y
en un único envío.

**Alcance.** Cualquier entrada con precio: Today (fila y botón), My auctions (`suggested`) y
filas Alert de Today (§10, precio de **compra**). Sólo la ficha (`page_item.py:165-166`) y
Holdings (`page_portfolio.py:131-132`) encolan sin precio.

**Consecuencias económicas.** Precio por encima del mercado: no vende, se pierden depósitos y
el capital queda inmovilizado. Precio por debajo del mercado o del suelo: **pérdida realizada**
frente al precio disponible. Unidades = todas las que se tienen (`units` siempre `None` en
todos los puntos de entrada, §4): se publica stock reservado para crafteo o flips.

**Controles existentes.** El texto de la razón dice que el precio viene de la cola. El tinte
naranja aparece si la app había dicho Wait por tiempo. El usuario puede escribir otro precio.
My auctions excluye Wait de Today.

**Límites.** El tinte no cubre los Wait del suelo ni del crafteo. La razón no dice ni la edad
ni el precio que el addon habría propuesto. El Journal pierde la recomendación real (§9.3).
Today no filtra Wait en filas Sell.

**Propuesta.** §5 (modos Live / Minimum / Manual; el addon calcula siempre primero y la cola
no puede ocultar un Wait). Inmediato: PR A1 (§11).

**Alternativas descartadas.**
- Quitar la cola: perdería la intención y el orden, que funcionan bien.
- Bloquear la publicación con Wait: el PO lo prohíbe y hoy existe la intervención consciente.
- Guardar el `rec_price` en lugar del `price_24h_80`: sigue siendo una instantánea que caduca.

**Tests.** Lupa: Wait del suelo, Wait del crafteo y Wait por tiempo, con cola Live, Minimum y
Manual. Journal: `rk` = recomendación del addon, `action=OVERRIDE` cuando se publica al precio
manual distinto. App: `_queue_all` no sobrescribe, no lleva precio y excluye ENDING/Alert/Buy.

**Riesgo de regresión.** Medio: cambia lo que ve el jugador en la pestaña Sell y el contrato de
`sellQueue`. Mitigación: campo `mode` opcional; sin él, un addon nuevo trata `price` como
Manual con aviso, y un addon viejo ignora los campos nuevos.

### Hallazgo B — Buy list automática, confianza de los flips y ausencia de revalidación

**Causa raíz.** `AUTO_BUY_LIST = True` (`flipping.py:50`, ajuste "Send every clear flip to the
Buy tab", `tuning.py:590-593`). `broker_export.shopping` añade **cada** `flip_ok=1 AND
flip_max_buy>0` de **todos** los mercados de la región, sin filtro de grado, de mercado, de
edad ni de presupuesto (`broker_export.py:262-271`).

**Lo que el usuario ve y lo que no.**
- La Buy list de la app sólo lee `my_shopping` (`market.py:502-523`). Su texto lo admite en el
  diálogo de vaciado: "The flips the app finds by itself are not part of this list and stay in
  the game's Buy tab" (`page_portfolio.py:387-389`).
- Flips sólo muestra el mercado de contexto y oculta C por defecto (`page_lists.py:42-46`).
- [Reproducido] (escenario D): con la Buy list de la app vacía, Data.lua lleva 2 entradas
  (`pve_horde` grado C y `pvp_alliance`).

**Revalidación existente.**
- PR #148 (`analysis.py:809-814`, `flipsupport.py`) pone `flip_ok=0` si la reventa no se vendió
  recientemente. Es un control bueno y debe preservarse.
- Pero sólo se evalúa en la ejecución de estadísticas. Un Data.lua regenerado más tarde (envío
  manual, cambio de cola, crafteo) reexporta el `flip_ok` de entonces, con un `generatedAt` nuevo.
- Los flips no llevan fecha propia en Data.lua. Sólo `markets[m].dataAt`. Para el Buy tab, la
  "primera vez visto" es la fecha de inicio del contador (`Buy.lua:808-827`).
- El addon avisa "[!] app data" con `generatedAt` > 24 h (`BuyUI.lua:756-757`) y nunca bloquea.

**Condiciones.** El ajuste por defecto y al menos un flip_ok=1.

**Alcance.** Todo el Buy tab, sección "Flips found by the app" (`Buy.lua:30-33`).

**Consecuencias.** Capital inmovilizado y pérdida si la reventa no llega (Earthroot: compra de
4.302 uds, §9). Exposición en mercados que el jugador no mira.

**Controles y límites.**
- La sección propia del Buy tab separa el origen. Está bien y debe preservarse.
- `maxPrice` en Confirm (`Buy.lua:554, 1209`) está bien.
- El contador de unidades existe, pero depende del origen (Hallazgo D).

**Propuesta.** §6: desactivado por defecto, bandeja de oportunidades que requiere aceptación,
política explícita opcional, revalidación al exportar y al ejecutar, y vista "Sent to the addon".

**Alternativas descartadas.**
- Mantenerlo activado sólo con grado A: no resuelve la invisibilidad ni la edad, y Earthroot no
  era C.
- Filtrar por grado en el addon: el addon no conoce la política del usuario.

**Tests.**
- `collect()` sin flips por defecto.
- Con política (A, home, ≤ 6 h): sólo pasan los que la cumplen.
- La vista "Sent to the addon" coincide con `collect()['shopping']`.
- Lupa: un flip con `dataAt` > 12 h aparece como "expired" y no se compra sin confirmación.

**Riesgo de regresión.** Bajo en el código. Alto en el comportamiento para quien dependía de la
lista automática: el cambio debe anunciarse.

### Hallazgo C — Quitar, vaciar o modificar sin actualizar el addon

**Causa raíz.** Sólo `Shared.queue_to_sell` llama a `send_broker_prices` (`core.py:253-258`).
Ninguna otra mutación exporta: quitar o vaciar la cola (`page_sellqueue.py:69-77`), altas y
bajas de la Buy list (`page_portfolio.py:74-76, 365-371`, `page_lists.py:316-327`), crafteo
(`page_crafting.py` `set_craft`, salvo el botón Send) ni el presupuesto.

**Escenario** [Reproducido, `repro_app.py` C]:
- Un alta a la cola (que sí envía) y un alta manual a la Buy list (envíos provocados: **0**).
- Envío manual.
- Quitar la entrada de la cola con `SellQueuePage._remove` y la de la Buy list con
  `PortfolioPage._remove_entries`: exportaciones provocadas **0**, Data.lua **idéntico**.
- El juego sigue ofreciendo vender la entrada quitada a 145 y comprar la otra a 40.

**Alcance.** Hasta el siguiente Data.lua automático (tras una descarga con estadísticas) o
manual, y un /reload.

**Consecuencias.** Se ejecuta lo que el usuario ya había retirado. Peor justo después de un
"Clear" motivado por un cambio de mercado.

**Controles.** El texto de la Buy list dice "The game shows the change after the next export
and /reload" (`page_portfolio.py:195-200`). Hay botones "Send to Price Broker now" en la Sell
queue y en Settings.

**Límites.** La Sell queue no lo dice. La exportación automática puede tardar horas.

**Propuesta.** §8 (revisión por lista y exportación tras cada mutación, con antirrebote y
después de las escrituras diferidas). Urgente: PR C1.

**Tests.** Cada mutación de §4 incrementa la revisión y programa una exportación. Una mutación
diferida (BD ocupada) exporta cuando se escribe. Un "Remove" seguido de una exportación fallida
deja el estado "Pending export".

**Riesgo de regresión.** Bajo y medio: más escrituras de Data.lua (con antirrebote), y una
exportación con estadísticas a medio calcular ya está protegida (`page_settings.py:575-582`).

---

## 3. Hallazgos D y E

### Hallazgo D — Reaparición de compras eliminadas

**Mecanismo** (`broker_export.py:262-277`). El diccionario `out` usa la clave `(market, item,
suffix)`. Los flips se insertan primero y las entradas manuales después, así que el manual
**sustituye** al flip. Las entradas de crafteo usan la clave `(market, item, "craft")` y se
añaden **además** (`:281-284`).

**¿Reaparece al borrar el manual? Sí.** [Reproducido, escenario D]

| | maxPrice | units | resell | exposición máx. | origen | grado |
|---|---|---|---|---|---|---|
| Entrada manual (decisión del usuario) | 40 | 100 | 80 | 4.000c | list | — |
| Tras borrarla (siguiente export) | **59** | **4.302** | **146** | **253.818c** | flip | **C** |

Puede reaparecer con un precio máximo superior, más unidades, otro objetivo de reventa, mayor
exposición y menor confianza: los cinco casos que pregunta el PO. El mensaje de vaciado de la
Buy list advierte que los flips "stay in the game's Buy tab", pero no dice que la entrada
borrada **puede volver** con otros números.

**Seguimiento de unidades al cambiar de origen** [Reproducido, `repro_addon_buycount.py`, Lua real]:

| Paso | `Buy.Remaining` |
|---|---|
| Entrada manual 100 uds, antes de comprar | 100 |
| Tras comprar 100 (`Buy.Log` + `Buy.Count`, como Confirm) | 0 |
| La misma clave llega como flip (4.302) | **4.302** (las 100 compradas no cuentan) |
| Entrada manual re-guardada (INSERT OR REPLACE → `added` nuevo) | **100** otra vez |
| Flip comprado entero (50), sale de una carga y vuelve en la siguiente | **50** otra vez |

**Causa.** El contador se identifica por `market:item:suffix:source` más `Since(e)`:
`added` para las manuales, `since` para crafteo y "first seen" para los flips (`Buy.lua:771-827,
852-860`). `Buy.Logged` filtra `b.source == e.source`. `PruneFirstSeen` borra los "first seen"
de las entradas ausentes en la carga (`:779-799`). En la app, `add_shopping` es `INSERT OR
REPLACE` con `added_at = now` (`market.py:746-749`), y crafteo usa `since = MAX(added_at)` de
toda la lista (`crafting.py:1113-1125`): cambiar una receta reinicia el contador de todos los
materiales.

**Consecuencias.** Compras adicionales no deseadas: se supera la cantidad que el usuario quería
para ese artículo. Hay doble límite cuando el mismo artículo está en lista y crafteo (dos
entradas con sus propias unidades; es intencionado, pero no se muestra el total).

### Hallazgo E — Sobrescritura de decisiones manuales en la Sell queue

`ADD_SQL ... ON CONFLICT DO UPDATE SET units = excluded.units, price = excluded.price`
(`sellqueue.py:26-31`). Mantiene `position` y `added_at`.

Respuestas a las preguntas del PO sobre el botón masivo de Today (`page_home.py:158-170`)
[Reproducido, escenario A/E]:

| Pregunta | Respuesta | Evidencia |
|---|---|---|
| ¿Sobrescribe un precio elegido manualmente? | **Sí**: cualquier precio existente (50 → 45), y también pasa una entrada "en vivo" (NULL) a precio fijo (NULL → 145). Nota: hoy **no existe** un editor de precio en la cola, así que "manual" significa "elegido al pulsar en otra pantalla" | `out_app.txt` |
| ¿Sustituye una cantidad limitada por todas las unidades? | Sí, si la hubiera: el botón pasa `units=None`. En e010d83 **ningún** punto de entrada pasa unidades (§4), así que hoy toda entrada es "todo lo que tienes", incluso una fila "Repost lower" de 5 uds | `page_home.py:163-165`, `page_myauctions.py:408` |
| ¿Sustituye una decisión reciente por otra anterior? | Sí: las filas de Today pueden ser viejas. `shared.my_listed` es el último análisis de My auctions (`page_myauctions.py:327`) y el precio Sell, de la última estadística | [Verificado en código] |
| ¿Mantiene una fecha que ya no representa la última decisión? | Sí: `added_at` y `position` intactos (en la reproducción, `added-T0` sigue en 0 y 60 s tras el cambio) | `out_app.txt` |
| ¿Genera inconsistencias con publicaciones hechas? | **Sí, dos.** (1) Re-añadir un artículo ya publicado: `added_at` viejo → `posted` > 0 → `is_done` → no se exporta **nunca**, aunque la app diga "Added" y la página lo liste [Reproducido, E2]. (2) Una fila "Let it expire, then repost" se encola ya: el addon ofrece publicar **todas** las unidades en bolsa mientras la subasta original sigue viva | `sellqueue.py:89-118`, `page_home.py:160-161` |

**Otros puntos de entrada con el mismo efecto.** Todos los que escriben `ADD_SQL`: menú de
Today, menú de My auctions, menú de Holdings ("In your bags"), botón de la ficha. Los cuatro
sobrescriben. Los que pasan `price=None` **borran** el precio de una entrada existente.

**Agravante E2.** La poda (`prune_posted`) sólo funciona en exportaciones con conexión de
escritura (las automáticas). El envío manual abre la BD en solo lectura (`page_settings.py:592`)
y la poda falla con un aviso en el log [Reproducido: "The sell queue could not be pruned:
attempt to write a readonly database"].

---

## 4. Inventario completo de puntos de entrada

Leyenda de "Export inmediato": **Sí** = llama a `send_broker_prices`; **No** = sólo escribe la BD.

| Pantalla / acción | file:line | Escribe | Export inmediato | Precio / unidades que viajan |
|---|---|---|---|---|
| Today, botón "Add the Sell rows to the sell queue" | `gui/page_home.py:132-136, 158-170` | `my_sell_queue` (upsert ×N, mercado = `ctx.market`) | Sí (una vez, vía `queue_to_sell` de la 1.ª fila) | `price` de la fila (Sell = `price_24h_80`; Repost/Priced low/ENDING = `suggested`); units = None |
| Today, menú "Add to sell queue" | `page_home.py:121-123` | upsert | Sí | Fila Alert: **precio actual de la alerta de compra**; Buy: None (encola un artículo que no se tiene); resto como arriba |
| My auctions, menú "Add to sell queue" | `page_myauctions.py:407-409` | upsert, **mercado mostrado** aunque la subasta sea de otro | Sí | `suggested`; units None |
| In your bags (Holdings), menú | `page_portfolio.py:130-132` | upsert | Sí | None / None (en vivo) |
| Ficha de ítem, "Add to sell queue" | `page_item.py:161-166` | upsert | Sí | None / None (borra un precio existente) |
| Sell queue, "Remove from the queue" / "Remove selected" | `page_sellqueue.py:35, 43-45, 69-73` | DELETE | **No** | — |
| Sell queue, "Clear the queue" | `page_sellqueue.py:46-47, 75-77` | DELETE del mercado mostrado (sin confirmación) | **No** | — |
| Sell queue, "Send to Price Broker now" | `page_sellqueue.py:48-51, 79-83` | — | Sí (manual, sin budget) | — |
| Flips, menú "Add to the buy list..." (también en filas **Skip** bloqueadas por PR #148) | `page_lists.py:342-358` → `page_portfolio.py:59-80` | `my_shopping` INSERT OR REPLACE (mercado mostrado) | **No** | Diálogo prerrellenado: flip_units, flip_max_buy, flip_resell |
| Vendor, menú | ídem (`page_lists.py:109`) | ídem | **No** | units = vendor_units, price = min_price_now, resell = sell_price (lo que paga el vendedor) |
| Between auction houses, menú | ídem (`page_lists.py:122`) | ídem; mercado de compra = mostrado | **No** | price = `buy` (media de los baratos), resell = 24 h price **del otro mercado** |
| Budget picker, "Add selected" / "Add all" | `page_lists.py:316-327` | `my_shopping` ×N (note "budget picker") | **No** | flip_max_buy, pick_units, flip_resell |
| Explore/Market, menú "Add to the buy list..." | `page_market.py:105, 111-116` | `my_shopping` | **No** | min_price |
| Ficha, "Buy / track ▾ → Add to the buy list..." | `page_item.py:152-160, 760-769` | `my_shopping` | **No** | kpis del contexto (flip_* si hay) |
| Buy list (Portfolio), quitar / quitar seleccionados / "not for sale" / Clear | `page_portfolio.py:169-170, 332-390` | DELETE | **No** | — |
| Crafting, "Add to craft list" / plan / quitar / vaciar | `page_crafting.py:551-552, 570, 609, 664, 669` | `craft_queue` | **No** (sólo con el botón Send, `:672-687`) | Data.lua las convierte en entradas `craft` (maxPrice calculado **al exportar**) |
| Crafting, compradores | `page_crafting.py:655` | `craft_buyers` | **No** | — |
| Crafting Shuffle | `page_shuffle.py:304-308` | nada (sólo navega a Crafting) | — | — |
| Watchlist / Follow / alertas | `page_lists.py:350-351`, `page_market.py:107`, `page_auctions.py:617`, `page_ingame.py:195` | `watchlist` | No (no va a Data.lua) | Alimenta las filas Alert de Today (y por tanto el menú de la cola) |
| Settings, "Send prices now" | `page_settings.py:467, 565-615` | — | Sí (RO, sin budget) | — |
| Presupuesto (Simple / Flips) | `settings_simple.py:195`, `page_lists.py:276-278` | `prefs.json` | **No**; además **sólo** la exportación automática lo envía | — |
| Exportación automática tras estadísticas | `statsjob.py:167-176` → `broker_export.export_after_download` (`:780-796`) | Data.lua, `rec_journal`, `prune_posted`, `sync_publish_log` | — | Con budget; escribe rec_journal |
| Ajuste "Send every clear flip to the Buy tab" | `tuning.py:590-593` | ajuste | No | Activa los flips automáticos (todos los mercados) |
| Addon: Buy tab Confirm / Sell tab Post | `Buy.lua`, `UI.lua:2327+` | `buyLog`, `buyCount`, `postLog`, `dj.ring` | — | — |

**Respuesta explícita:** las altas manuales a la Buy list (Flips, Vendor, Between AH, Budget
picker, Explore, ficha) **sólo actualizan la base de datos**. No hay envío inmediato
[Reproducido: "sends after add_shopping: 0"; Verificado en código: ninguna de esas rutas llama
a `send_broker_prices`].

---

## 5. Política propuesta para la Sell queue

**Qué representa una entrada:** la **intención** de vender: mercado, artículo, sufijo, unidades
opcionales, condiciones y procedencia. No representa un precio.

### 5.1 Precios que hay que distinguir (nombres de campo propuestos)

| Concepto | De dónde sale | ¿Viaja en la cola? |
|---|---|---|
| Model recommended price | `item_kpis.rec_price` (app) | Sólo como **referencia** con su `data_at` y `run_id` (`ref`) |
| Live market recommendation | `Data.Suggest` en el addon (siempre se calcula) | No: se calcula en el juego |
| Minimum acceptable price | Usuario (o suelo de crafteo / coste de un flip, si el usuario lo elige) | Sí: `min` |
| Investment target price | `my_buys.target_price` / resell del flip | Sólo como referencia; nunca como precio de publicación por defecto |
| Explicit user price | Usuario, escrito en un editor (no copiado de una celda) | Sí: `price` con `mode = "manual"` y `decidedAt` |
| Price finally posted | Addon (Post) | Se registra en `postLog`/Journal |

### 5.2 Modos y recomendación

- **Live (por defecto)**: sin precio. El addon usa `Data.Suggest`.
- **Minimum**: el addon usa la sugerencia en vivo, pero nunca por debajo de `min`. Si la
  sugerencia queda por debajo, muestra WAIT con "below your minimum (X)".
- **Manual**: precio explícito del usuario. Prevalece **sobre el precio**, pero no oculta nada:
  se ven el Wait, el suelo, el suelo de crafteo y la diferencia con el mercado en vivo.

**"Suggested price" (instantánea de la app) no debe ser un modo de precio.** Es la causa del
hallazgo A: una cifra calculada sobre datos de otra hora y aplicada sin revalidar. Se conserva
como referencia visible ("App suggested 1s45 · 18 Dec 19:17 · 2 d old"). Hacen falta los tres
modos (Live, Minimum, Manual). Minimum cubre el caso legítimo del "no lo malvendas" sin congelar
el precio.

### 5.3 Reglas de precedencia en el addon (siempre en este orden)

1. Calcular `Data.Suggest` completo (Wait por tiempo y por suelo, suelo de crafteo, muro, gear).
2. Live: usar el resultado.
3. Minimum: `max(resultado, min)`. Si el resultado es Wait, sigue en Wait.
4. Manual: la caja se rellena con `price` **sólo si no hay Wait ni violación de suelo**. Si la
   hay, la caja queda vacía, el botón dice "Type a price" (como hoy con Wait) y la línea dice:
   `Why: Wait: <razón>. Your sell-queue price: 1s 45c (set in the app 2 d ago) — click "Use my
   price" to post anyway.`
   Un botón **"Use my price"** rellena la caja: es la intervención manual consciente, sin
   prohibición. Sin Wait pero con una diferencia > 25 % frente al más barato en vivo: se
   rellena, con tono naranja y "Your price is 40 % above / below the cheapest auction now".
5. Límites económicos de la operación (nuevo `min` desde `target_price` sólo si el usuario lo
   eligió): se tratan como Minimum.
6. Journal: `rk/rp` = **lo que el addon recomendaba** (paso 1). La cola va en campos nuevos
   (`qm` modo, `qp` precio, `qa` decidedAt). Publicar a un precio Manual distinto de `rp` →
   `action=OVERRIDE` con `APP_QUEUE_PRICE`, y ese código se reserva **siempre** (no compite por
   los 3 huecos).

### 5.4 Altas y modificaciones en la app

- Las altas desde Today, My auctions, Holdings y la ficha crean entradas **Live** con el
  **mercado de la fila** (`market_key` de My auctions; el mercado de la tenencia).
- Si ya existe la entrada: **no se toca**. Se cuenta como "already in the queue (kept)". Sólo un
  editor explícito en la Sell queue (columnas Mode / Price / Min / Units) modifica, y escribe
  `decided_at = now`.
- Una entrada "hecha" (posteada) que se vuelve a añadir se **re-arma**: `armed_at = now`, desde
  donde cuenta `posted`. Corrige E2.
- Botón de Today: renombrar a "Queue the Sell rows (live price)". Confirmación con resumen:
  `Queue 12 items at the addon's live price? 3 already in the queue are kept as they are; 2 rows
  "Let it expire" and 1 Wait are left out.` [Add 12] [Cancel]. Excluir Alert, Buy, ENDING y Wait.

### 5.5 Caducidad y revalidación (Sell)

- Live y Minimum se revalidan solos (el addon calcula en vivo).
- Manual: se muestra la edad siempre. Más de 72 h → tono naranja y "Price set 3 d ago — check
  it". Más de 14 días → la app la marca "Stale manual price" y la exporta en modo Live con
  `min` = precio manual × 0,9 **sólo si el usuario lo acepta en la propia Sell queue**: nunca
  cambia en silencio. Pendiente de decisión del PO (§13).
- La referencia `ref` lleva `data_at`; el addon la muestra con la edad real del dato, no con la
  del fichero (§7).

---

## 6. Política propuesta para la Buy list

### 6.1 Modelo de orígenes (campo `origin` en `my_shopping` y en Data.lua)

| Origen | Cómo entra | Revalidación al exportar | Revalidación al ejecutar | ¿Puede bloquearla un control de flip? |
|---|---|---|---|---|
| `manual` (Manual purchases) | Escrita por el usuario | Ninguna sobre la tesis; sólo existencia del artículo | `maxPrice` | **Nunca** |
| `flip_accepted` (Recommended flip, aceptado) | "Add to buy list" desde Flips, Budget picker o ficha con flip | Sí: flip_ok actual, PR #148, caída de `flip_max_buy`, edad | Aviso + 2.º clic si la tesis cayó | Avisa, no borra |
| `flip_auto` (si la política lo permite) | Política del usuario | Sí, estricta: fuera si falla | Expira por edad | Sí (se excluye) |
| `craft` (Crafting materials) | Lista de crafteo | maxPrice recalculado (ya se hace) | `maxPrice` | **Nunca** |
| `vendor` (Vendor opportunities) | Vendor | Sigue habiendo margen frente al precio del vendedor | `maxPrice` ≤ precio vendedor − margen | Su propio control |
| `cross_market` (Between AH) | Between AH | `net` > 0 con los precios actuales de ambos mercados; guarda el **mercado de venta** | `maxPrice` | Su propio control |

Una entrada escrita a mano, o un material de crafteo, no se bloquea nunca por "no es un flip
rentable". Hoy no ocurre y la propuesta lo garantiza por diseño: la regla depende del origen.

### 6.2 Flips automáticos: recomendación

**Recomiendo: desactivados por defecto y sustituidos por una bandeja de oportunidades que
requiere aceptación (la página Flips ya lo es), con una política explícita opcional para quien
quiera automatismo.** La política tendría tres condiciones mínimas:
`Grade A only` + `Home market only` + `Recent support required` (fijo) + `data ≤ 6 h`, más un
tope de gasto por día.

Justificación:
- (a) Earthroot: la compra automática fue la puerta de la pérdida, y PR #148 cubre una sola
  causa.
- (b) Hoy la lista automática es invisible en la app y abarca mercados que no se miran: viola el
  principio.
- (c) El grado C se oculta en Flips por defecto, pero se envía.
- (d) Aceptar cuesta un clic por oportunidad y añade un momento de juicio humano barato.
- (e) Las otras opciones (sólo ciertos grados, siempre activos) dejan sin resolver la
  invisibilidad y la edad.

### 6.3 Transparencia: "Sent to the addon"

Nueva vista (pestaña en la Buy list y en la Sell queue) que lista **exactamente**
`collect()['shopping']` y `['sellQueue']` del último Data.lua escrito:
`Origin · Item · Market · Pay at most · Units (wanted / bought) · Resell · Data age · Decided · State`.
Sobre ella va la línea de estado de §8 ("Exported 14:07 · rev 42 · Pending game reload").

### 6.4 Revalidación de flips (incluye PR #148)

- **Al exportar** (`broker_export.shopping`):
  - `flip_auto`: `flip_ok=1` **y** `computed_at` ≥ ahora − 6 h (el mismo `MAX_AGE_H` de
    `flipsupport`) **y** la política.
  - `flip_accepted`: si hoy `flip_ok=0` por soporte, por FDR, o porque `flip_max_buy` < 85 % del
    `maxPrice` guardado, se exporta con `warn = "<flip_why>"` y `thesisAt`.
- **Al ejecutar** (addon): una entrada con `warn` o con `dataAt` > 12 h → aviso naranja antes de
  "Ask price":
  `The app no longer recommends this flip: Not enough recent volume at 1s 45c (0 of 4,266 in 24 h). Buy anyway?`
  [Buy anyway] [Skip]. Una entrada `manual` o `craft` nunca recibe este aviso.
- **Flips, fila Skip**: "Add to the buy list..." se mantiene, pero el diálogo muestra el motivo
  del bloqueo y crea `flip_accepted` con `warn`, de modo que en el juego lleva el aviso
  (complementa D-02 y ALERTA 2 de `D_ECON.md`).

### 6.5 Límites de cantidad coherentes

- **Identidad estable** por entrada: `entry_id` (UUID en `my_shopping`; para `flip_auto`,
  `run_id:item`). El contador del addon se indexa por `market:item:suffix:intent`, donde
  `intent` es `resale` para manual, flips y cross-market, y `craft` para crafteo. Ya no por
  `source`. Cambiar de manual a flip **no** reinicia.
- `since` de una entrada = `decided_at` de la **primera** decisión activa de ese intent. Editar
  precio o unidades no lo reinicia. Sólo "Reset bought count" lo reinicia, a propósito.
- Crafteo: `since` por material (cuándo cambió la necesidad de ese material), no `MAX(added_at)`
  global.
- El mismo artículo por varios motivos se muestra como **una fila con desglose** ("Wanted 300 =
  200 for resale + 100 for crafting · bought 120"). Cada compra descuenta primero del motivo
  seleccionado.
- La app recibe `buyCount` en la importación y lo muestra en "Sent to the addon"
  (wanted/bought), lo que permite detectar divergencias.

---

## 7. Caducidad y revalidación

### 7.1 Las seis edades (todas visibles y distintas)

| Edad | Definición | Fuente hoy | Fuente propuesta |
|---|---|---|---|
| Datos de mercado | Ahora − escaneo más nuevo usado | `markets[m].dataAt` (existe) | Igual, por entrada (`dataAt`) |
| Recomendación | Ahora − `computed_at` de la ejecución que la produjo | `computedAt` por mercado (existe, `MARKET_PROV`) | Por entrada (`recAt`, `runId`) |
| Decisión manual | Ahora − `decided_at` | No existe (`added_at` se conserva o se reinicia según la tabla) | `decided_at` en cola y lista |
| Exportación | Ahora − `generatedAt` | Existe | Igual + `exportId` |
| Última carga en el addon | Ahora − carga que usó ese `exportId` | Sólo `dj.ackLoads` (gen) tras importar | `exportId` en la línea de carga |
| Cotización en vivo | Ahora − búsqueda en la AH / cotización | `search.at`, `QUOTE_MAX_AGE` 30 s (existen) | Igual |

**Regla:** el addon decide "stale" con `dataAt`/`recAt` por entrada, **nunca** con
`generatedAt` (hoy `UI.lua:1830`, `Data.lua:139`, `BuyUI.lua:756`). Regenerar Data.lua copia
`dataAt`, `recAt` y `decidedAt` sin tocarlos. Así una exportación nueva no rejuvenece nada.

### 7.2 Periodos propuestos (justificados; son puntos de partida para que el PO los decida)

| Objeto | Caduca / revalida | Por qué |
|---|---|---|
| Recomendación de compra (flip automático) | Fuera a las **6 h** de `computed_at` | Coherente con `flipsupport.MAX_AGE_H = 6`. Los listados baratos desaparecen en horas. Riesgo alto (capital) |
| Flip aceptado por el usuario | Aviso a las **12 h**; tesis revalidada en cada exportación | La decisión es del usuario, pero la tesis caduca como la del mercado |
| Recomendación de venta (referencia de la app) | Referencia "old" a las **24 h** | Las estadísticas se recalculan tras cada descarga. Riesgo moderado: el addon calcula en vivo |
| Precio manual de venta | Aviso a las **72 h**; "stale" a los **14 días** (sin cambio silencioso) | Decisión del usuario: se respeta; la edad se enseña |
| Precio objetivo de reventa (`target_price`, FlipPrice 14 d) | Referencia; "target not supported" cuando la app exporte `flip_support≠supported` para ese artículo | Earthroot: "Flip: resell at 1s 46c" verde durante 14 días (`Data.lua:336-360`, `D_ECON.md` ALERTA 1) |
| Límites de compra (`maxPrice`) manuales | No caducan; edad visible; aviso a los 7 días si `min_price_now` > 1,5× límite | Es la protección del usuario: caducarla sería quitar seguridad |
| Cantidades | No caducan; el contador sí persiste (§6.5) | Una cantidad es una intención; lo que cambia es lo comprado |
| Oportunidades entre mercados | **6 h** | Dos mercados y un traslado: doble volatilidad |
| Materiales de crafting | `maxPrice` recalculado en cada exportación (ya ocurre); la lista no caduca | Intención estable; el precio sí se revalida |
| Datos históricos (30 d, P90 de 14 d) | No "caducan", pero se prefiere la señal reciente: PR #148 en compra y propuesta de "recent support" en venta (§10) | El riesgo de modelo de Earthroot (lista aparte) |
| Mercado en vivo (búsqueda, cotización) | Búsqueda: 5 min para Post; cotización: 30 s (existe) | Lo único realmente actual |

La liquidez y la volatilidad por artículo (`velocity_per_hour`, sigma) podrían acortar estos
periodos. Lo dejo como mejora estructural: no es un cambio de modelo económico.

---

## 8. Sincronización app ↔ addon

### 8.1 Diseño

- `list_rev` (tabla nueva en addon.db): `list` (sell_queue, shopping, craft, budget), `rev`
  INTEGER, `changed_at`, `pending_export` BOOL. Cada mutación de §4 hace `rev += 1` en la misma
  transacción que el cambio. **Corrección de la revisión independiente:** `LateWrites` **no** garantiza el
  orden. `pending()` usa `qsize()` (`market.py:702`, `background.py:466`): mientras una escritura
  diferida se está ejecutando la cola ya está vacía, y una mutación posterior va directa y puede
  adelantarla (un "quitar" antes de un "añadir" previo). Además, `done()` también se llama cuando
  la escritura se **descarta** tras 5 intentos (`background.py:501-506`). El diseño exige: contar
  la escritura en curso como pendiente, y que `done()` informe de éxito o descarte.
- **Exportación**: `exportId` (UUID) + `generatedAt` + `lists = { sellQueue = { rev, hash },
  shopping = { rev, hash }, … }` en Data.lua. `sync_publish_log` (existe) añade `export_id` y
  las revisiones. Tras escribir: `pending_export = 0` para las revs exportadas.
- **Disparo**: tras cada mutación, con antirrebote de 2 s, **después** de que `LateWrites` haya
  vaciado su cola **con éxito** (si se descartó, no se exporta ni se dice "Sent") (`late.done` ya existe: `core.py:88`). También tras cambiar el presupuesto. El
  envío manual usa la misma función, con `budget` (corrige `page_settings.py:594`).
- **Addon**: al cargar, añade `exportId` y las revs de las listas a la línea `L|…` de
  `dj.ackLoads` (o a una línea hermana) que ya se guarda en SavedVariables
  (`Journal.lua:670-680`).
- **App**: al importar SavedVariables, la línea con el `exportId` más reciente marca "Loaded".

### 8.2 Estados (por lista y por entrada)

| Estado | Cuándo se puede afirmar |
|---|---|
| Saved in app | Fila escrita en la BD (no diferida) |
| Pending export | `rev` > rev exportada, o escritura diferida en curso |
| Exported to Data.lua | `sync_publish_log` `written` con esa rev |
| Pending game reload | Exportado y ninguna carga posterior observada |
| Loaded by addon | Línea de carga importada con ese `exportId` (llega **tras** el siguiente /reload o logout y la importación: siempre con retraso) |
| Executed | `postLog`/`buyLog` importados que referencian la entrada (`entry_id`) |
| Confirmed | Confirmación de la AH (`dj_execution confirmed`, compra "bought") |
| Failed | Exportación fallida, o ejecución fallida |
| Unknown | Sin evidencia (p. ej. compra UNKNOWN, carga no observada en 24 h, addon antiguo sin `exportId`) |

Nunca se dice "received" porque Data.lua esté escrito. Texto en Today:
`Lists: saved · exported 14:07 (rev 42) · not loaded in the game yet — type /reload`.

### 8.3 Límites reales de WoW

- El addon no lee ficheros en caliente: hace falta /reload o login.
- SavedVariables sólo se escriben al recargar o salir, de modo que "Loaded" se observa en la
  sesión siguiente.
- Un crash del cliente pierde lo no guardado; `Journal` y `Buy` ya lo tratan como UNKNOWN.
- No hay canal de vuelta en tiempo real.
- El estado "Loaded" de la sesión **actual** sólo lo ve el jugador dentro del juego: la línea
  "App data written … rev 42" de la sección Sync & health del addon (`SyncUI.lua`) debería
  mostrar el `exportId` y las revs.

### 8.4 Detección de divergencias y recuperación

- Al importar, comparar el `exportId` cargado con el último escrito y, si difiere, avisar "The
  game is using lists from 13:02 (rev 40); current rev 42".
- Comparar `buyCount`/`postLog` con las entradas: avisar de entradas exportadas que el addon no
  reconoce y de compras de entradas ya retiradas.
- Recuperación:
  - Exportación fallida → "Failed", y el fichero anterior se mantiene (ya ocurre, `write` es
    atómico).
  - Escritura diferida descartada tras 5 intentos → estado "Failed" visible en la lista, no sólo
    en el log.

### 8.5 Condiciones de carrera

| # | Carrera | Hoy | Propuesta |
|---|---|---|---|
| 1 | Cambio de lista diferido (BD ocupada) y exportación inmediata | Data.lua sin el cambio y nunca se reenvía [Reproducido] | Exportar tras `late.done`; rev pendiente |
| 2 | Exportación automática (statsjob) y envío manual a la vez | Dos escritores atómicos; gana el último. Con distinto budget [Reproducido] | Un solo exportador serializado (cola) |
| 3 | Recalcular estadísticas mientras se exporta | `send_broker_prices` rechaza mientras se prepara la BD (`page_settings.py:575`); statsjob exporta tras publicar | Mantener; añadir `runId` por entrada |
| 4 | Importar SavedVariables (posts) y poda de la cola | La poda sólo en exportaciones de escritura; una re-alta entre la importación y la siguiente exportación automática se pierde (E2) [Reproducido] | `armed_at` + poda en la importación |
| 5 | Reinicio de la app con escrituras diferidas en cola | `LateWrites` es un hilo daemon en memoria: se pierden [Hipótesis: no reproducido] | Escribir en el hilo de la UI con reintento visible, o diario persistente |
| 6 | Fallo durante la escritura de Data.lua | `_write_atomic` + `os.replace` (bien). La `.toc` se escribe después: ventana mínima [Verificado en código] | Mantener |
| 7 | /reload del juego durante la escritura | `os.replace` atómico en Windows salvo bloqueo de lectura [Hipótesis] | Reintento |
| 8 | Dos instancias de la app | No analizado a fondo [Pendiente] | Bloqueo de exportador |

---

## 9. Investigación retrospectiva

### 9.1 Estado: **ejecutada en solo lectura sobre los datos reales (20-12, ~07:40 UTC)**

Carpeta `D:\World of Warcraft\ADDON JLN AUCTION FOREVER` conectada **en solo lectura** (permiso
concedido por el PO en esta sesión). Las BD se abrieron con `?mode=ro&immutable=1` porque la app
estaba abierta: `immutable=1` **ignora el `-wal`**, así que pueden faltar las escrituras de los
últimos minutos. No se escribió nada en la carpeta del usuario; las consultas viven en el espacio
temporal de la VM. Lo que **no** se ejecutó: la reevaluación de PR #148 para las compras que no son
Earthroot (el código del repositorio no se llevó a la VM) y `flipresults` por origen.

**Cobertura.** `dj_decision` 425 filas (Journal v2, del 16-12 al 20-12); `rec_journal` 114.027;
`my_posts` 602; `my_buys` reales 6; `my_buy_tries` 32; `kpi_snapshots` 204.598;
`sync_publish_log` 75 (todas "written", desde el 18-12).

| Pregunta del PO | Resultado [Verificado en datos] | Límite |
|---|---|---|
| Publicaciones con precio de la Sell queue | **0** (`APP_QUEUE_PRICE` en `reasons`) | Cota inferior (máx. 3 códigos, `USER_*` primero); sólo desde Journal v2 |
| Depósitos perdidos en publicaciones de la cola | **0** | Ídem |
| Cola y lista de compra actuales | `my_sell_queue` vacía, `my_shopping` vacía | Foto del momento |
| Motivos de las decisiones | `FLOOR_WAIT`/WAIT 212; `BASE_UNDERCUT` POST 36; `USER_MODE,FLIP_RESALE` POST 21 (Earthroot); `APP_PRICE` POST 13; resto menores | — |
| Compras por origen | craft 2 (176 uds, 17g 75s 44c); lista manual 1 (2 uds, 28c); **flip automático 3 (4.495 uds, 42g 10s 86c)** | `buy_for` |
| Grado de confianza de las compras automáticas | 7971: **A** (192 @ 11s86c, objetivo 15s53c); 12027: sin foto; **Earthroot 2449: B** (4.302 @ 37c, objetivo 1s46c). **No se ha identificado ninguna compra C entre las que tienen evidencia de confianza** (12027 no tiene foto: su grado es desconocido; corrección F11) | Una foto de `kpi_snapshots` por día |
| Compras con recomendaciones obsoletas | No medible: `my_buy_tries` con `result='bought'` no tiene `data_at` | — |
| Bloqueadas por PR #148 | Earthroot: sí (`low_volume`, ya reconstruido en el doc 44). 7971 y 12027: **no evaluado** | — |

**Resultado económico de las 3 compras automáticas** (separando magnitudes):

| Artículo | Pérdida realizada | Depósitos perdidos | Capital inmovilizado | Comentario |
|---|---|---|---|---|
| 12027 | 0 (vendido, neto 4g 91s 15c frente a 3g 42s pagados) | 37s 54c | 0 | Pequeño beneficio |
| 7971 | No separable | 3g 03s 50c (de todo el artículo) | Parte de lo no vendido | Mezclado con existencias anteriores: 134 vendidas (neto 23g 09s 37c), 895 expiradas, 98 canceladas |
| Earthroot 2449 | **0 hasta hoy** (nada vendido) | **86s 04c** (20 publicaciones, 8.604 uds, todas a 1s46c, 2 h, `price_mode` flip; 38 correos de expiración) | **≈15g 92s** (las 4.302 siguen: 300 en bolsas, 4.002 en el correo) | Ninguna venta a 1s46c |

No hay pérdida realizada demostrable en ninguna de las tres. **Corrección F11:** el script
`queries/retro_readonly.py` sumaba antes `loss` y `unsold` en una sola cifra de "pérdida"; un
flip `unsold` puede conservar unidades y tener `closed_at = None` (`flipresults.py:194-218`). Ahora
se separan pérdida realizada en cierres, depósitos, capital pendiente (coste de lo que sigue en
posesión) y unidades pendientes; el valor estimado del inventario y la pérdida potencial no se
suman a ninguna de ellas. La evaluación de PR #148 forzaba antigüedad cero (`bought_at` como fin
de ventana y como `now`): ahora distingue "al recomendar" (escaneo usado, si se recupera) y "al
comprar" (último escaneo antes de la compra) y marca como aproximación lo que no se conoce. Las
cifras de esta sección se obtuvieron con consultas directas, no con esa función, así que no
cambian; la reevaluación de 7971 y 12027 sigue pendiente. El coste real de Earthroot hoy es
depósitos (≈86s) más capital bloqueado (≈15g 92s, a coste); si se vende por debajo de 37c habrá
pérdida realizada, todavía no.

### 9.2 Procedimiento de solo lectura (para la sesión principal o para el PO)

1. Conectar (o confirmar) la carpeta `D:\World of Warcraft\ADDON JLN AUCTION FOREVER`, sólo
   lectura si es posible.
2. Con la app **cerrada**, o aceptando una copia "en caliente", copiar `history.db`, `stats.db`,
   `addon.db` **y sus `-wal`** (no los `-shm`, nunca `config.json`) a una carpeta de trabajo
   fuera de `mnt` (`$HOME/retro/` en la VM) o al contenedor con `device_stage_files`. Comprobar
   antes el tamaño: si supera unos 2 GB, preparar la copia en varios pasos o hacerla en el
   contenedor.
3. Ejecutar sobre la **copia**: `python -I queries/retro_readonly.py <copia> <salida> eu
   pve_horde`. Abre con `mode=ro` (no `immutable=1`, que ignora el `-wal`) y `PRAGMA
   query_only`. Probado sobre datos ficticios: todas las consultas corren y la reevaluación de
   PR #148 devuelve `supported`, `low_volume` o `low_activity` por compra.
4. Opcional: `PriceBrokerForever_Data\Data.lua` actual, para ver qué flips y qué cola hay ahora
   en el juego.
5. SavedVariables (`WTF\…\SavedVariables`): **pendiente**, no aprobado. Sólo hace falta para
   `buyCount`/`buyFirstSeen`/`postLog` crudos; casi todo está ya importado en addon.db.

### 9.3 Qué responde cada consulta y sus límites

| Pregunta del PO | Consulta | Límite |
|---|---|---|
| Publicaciones con precio de Sell queue | Q1 (`reasons LIKE '%APP_QUEUE_PRICE%'`) | **Cota inferior**: máx. 3 códigos y los `USER_*` van antes (`Journal.lua:238-258`). Antes del Journal v2 no hay códigos |
| Cuántas diferían del precio razonable | Q2/Q3: frente a `rec_journal` (última recomendación ≤ hora) y `baseline_price` (en vivo) | `rec_journal` sólo se escribe en exportaciones automáticas y `INSERT OR IGNORE` por hora de datos. `baseline_price` sólo si la búsqueda había terminado |
| Cuántas pudieron ignorar un Wait | Q3: `sell_when IN (later, days, queue)` en rec_journal; `baseline < sell_floor` (habría salido Wait de suelo) | **No se puede saber con certeza**: el Journal no guarda la recomendación previa a la sustitución. Es una inferencia |
| Compras de oportunidades automáticas | Q4 (`my_buys.buy_for='flip'`) | `buy_for` NULL antes de PR 5: origen desconocido |
| Cuántas con confianza C | Q5 (`kpi_snapshots.grade` del día) | Una foto por día; aproximado |
| Recomendaciones obsoletas | Q6 (`tried_at − data_at` de `my_buy_tries`) y `dj_decision.data_age_s` | `data_at` = dato de la entrada, no `generatedAt` |
| Cuántas habría bloqueado PR #148 | `retro_readonly.py` → `flipsupport.check` en la hora de cada compra | Casas = todas las del mercado; reventa = `target_price`; ventas inferidas como están **ahora** en la BD (igual que en doc 44) |
| Capital inmovilizado | `flipresults.load`: flips `pending`, coste proporcional de las unidades restantes | Valor a coste, no a mercado |
| Depósitos perdidos | Q8 (`dj_outcome.deposit_lost` de decisiones de cola) y depósitos de My flips | Sólo lo reconciliado |
| Oro perdido demostrable | `flipresults`: `result` < 0 de flips **cerrados**, por origen | Sólo ventas confirmadas por correo; las unidades sin vender no son pérdida realizada |

Al presentar cifras hay que separarlas en: pérdida realizada (flips cerrados con resultado
negativo), depósitos perdidos, capital inmovilizado (coste de lo no vendido), coste de
oportunidad (no medible con estos datos), beneficio potencial no obtenido (estimación de
modelo, **no** pérdida) y diferencias teóricas de valoración (Holdings "Not yet made": no es
oro).

**Limitación del Journal (respuesta explícita) [Reproducido].** Con un precio de cola,
`Journal.Recommend` recibe `kind="POST", price=<cola>` (`UI.lua:1816-1830`). La recomendación
que el addon habría hecho (Wait de suelo, precio en vivo) **no se guarda en ningún campo**. Lo
único que queda es el código `APP_QUEUE_PRICE`, y publicar a ese precio queda como
`action=POST`, es decir, como recomendación seguida.

### 9.4 Earthroot: reconstrucción y explicación de cada cifra

Todas las cifras proceden de `docs/audit/44_FLIP_RECENT_SUPPORT.md` y de
`docs/audit/evidence/44_flipsupport/*.json` (lecturas previas de la sesión que escribió el
doc 44, no mías). Mercado PvE Horde, casa 114, región eu. Ventas **inferidas** de escaneos de la
API, salvo indicación.

| Cifra | Fecha / hora (UTC) | Qué es | Muestra / ventana | Origen |
|---|---|---|---|---|
| 4.302 uds, ≤59c, reventa 1s46c, chance 0,942 | Escaneo 18-12 19:17 (ejecución estadística; Data.lua 19:23; cargado 20:09) | Recomendación de flip (`flip_units`, `flip_max_buy`, `flip_resell`) | Demanda q50 de 24 h × 0,30 (14.342 × 0,30). P90 de 14 d de ventas genuinas | Doc 44 §2 (`claude-pit.py`, PIT) |
| 37c | 18-12 20:12 | **Precio medio pagado** de las 4.302 (`my_buys` 6), no el máximo | La compra | Doc 44 §2 |
| ~11 × 402-420 a 1s46c, 2 h | 18-12 20:13-20:20 | Publicaciones (`dj_decision`) con códigos **USER_MODE, FLIP_RESALE**: modo flip del addon, **no la Sell queue** | 11 posts | Doc 44 §2 |
| Mediana **66c**, 225 uds ≥1s46c, 15.234 uds | Ventana de 24 h que acaba 18-12 19:17 | Ventas inferidas de la ventana de PR #148 (regla `unknown_share`) | 874 subastas, cobertura 0,958 | `pit1917.json` |
| Mediana **74c**, 225 ≥1s46c, 13.130 uds | Ventana de 24 h que acaba 18-12 13:24 | Ídem, ejecución anterior (flip 4.103 / 87c) | 823 subastas | `pit1325.json` |
| 4.266 uds, ≤57c, 1s45c, chance 0,905 | Ejecución 19-12 07:28 (escaneo 07:27) | Recomendación reproducida exactamente | — | `recon-2449.json`, doc 44 §2 |
| Mediana **44c**, 0 ≥1s45c, **14.506** uds | Ventana de 24 h que acaba 19-12 07:27 | Ventas inferidas (regla de PR #148) | 863 subastas | `pit0728.json` |
| Mediana 44c, **13.964** uds en 847 ventas | Últimas 24 h a 19-12 07:27 | Ventas inferidas **genuinas** (sin cancelaciones) del análisis "Listed/confirmed/inferred" | Otra regla de conteo | Doc 44 §3 |
| Mediana 44c, **14.842** uds, lote 4.166 | Ejecución de prueba 19-12 ~09:54 (ajustes de la ejecución de 09:29) | E2E en un sandbox de **6 artículos**, más tarde y con otra ventana | — | `e2e-after.json` |
| Valor justo 96c / 92c | 18-12 19:17 / 19-12 | Kalman sobre medias diarias de 30 d con filtro Hampel | 30 d | Doc 44 §3 |
| 1s46c vs 1s45c | — | El mismo P90; redondeo (1s46c almacenado, 1s45c en el PIT) | — | Doc 44 §2 |
| `price_24h_80 = 145`, `floor_price = 82` | 19-12 07:28 | Lo que hoy alimentaría una fila Sell de Today y la cola | — | `recon-2449.json` (vía `D_ECON.md` ALERTA 1) |

Las medianas 44c y 66c no se contradicen: son **ventanas distintas** (la que termina el 19-12
07:27 y la que termina el 18-12 19:17) de un mercado en caída (VWAP genuino 1s01 → 63c → 29c del
17 al 19-12). Las tres cifras de unidades del 19-12 (13.964 / 14.506 / 14.842) difieren por la
regla de conteo (genuinas frente a `unknown_share`) y por la hora de la ventana.

**Causalidad.** La compra vino de la lista automática (`buy_for` flip, según doc 44). PR #148
la habría bloqueado: `low_volume` en las tres ejecuciones reconstruidas. La publicación a 1s46c
vino del modo flip del addon (`FLIP_RESALE`), **no** de la Sell queue. El resultado económico real está en §9.1: nada vendido, 86s 04c de depósitos, ≈15g 92s
inmovilizados.

---

## 10. Otros problemas de la misma naturaleza (checklist del PO)

| # | Situación | Estado | Evidencia |
|---|---|---|---|
| 1 | La app recomienda una cosa y el addon ejecuta otra | **Encontrado**: cola frente a Suggest (A). Today "Sell" usa `price_24h_80` mientras My auctions/addon usan `rec_price`/vivo. Addon "Flip: resell at" 14 días (`Data.lua:336-360`) aunque la app ya no lo apoye | [Reproducido] / [Verificado en código] |
| 2 | El usuario ve información diferente en ambos sistemas | **Encontrado**: Buy list ≠ Buy tab (B). Presupuesto presente o ausente según la última exportación [Reproducido]. Flips grado C ocultos en la app y presentes en el juego | `page_settings.py:594`, `page_lists.py:42-46` |
| 3 | Un límite de seguridad anulado por otra funcionalidad | **Encontrado**: Wait/suelo/suelo de crafteo anulados por la cola (A). PR #148 rodeable con "Add to the buy list..." en filas Skip sin aviso. Grado C oculto pero exportado | [Reproducido] / `page_lists.py:342-351` |
| 4 | Un dato inferido usado como confirmado | **Encontrado (parcial)**: la "edad" del addon es la del fichero. `is_done` de la cola usa posts importados (correcto), pero la cola cuenta "posted" de **cualquier** publicación del artículo desde `added_at`, aunque no viniera de la cola | `sellqueue.py:64-68` |
| 5 | Una recomendación bloqueada sigue disponible desde otro punto de entrada | **Encontrado**: filas Skip de Flips, ficha "Buy / track", Explore. Holdings/Today siguen ofreciendo vender a la reventa sin soporte (ALERTA 1 de D_ECON) | §4 |
| 6 | Una entrada eliminada vuelve a aparecer | **Encontrado**: D (flip tras borrar manual) [Reproducido]. Además, quitar no reenvía (C): sigue en el juego | §3 |
| 7 | Se duplica una compra | **No encontrado** como doble ejecución: Confirm cuenta al enviar y UNKNOWN bloquea (`Buy.lua:592-680`). **Pendiente** en juego: compras sin respuesta tras /reload | [Verificado en código] |
| 8 | Se supera la cantidad deseada | **Encontrado**: el contador se reinicia al cambiar de origen, al re-guardar una manual y cuando un flip vuelve (D) [Reproducido]. Doble límite lista + crafteo | `Buy.lua:771-910` |
| 9 | Se pierde un precio manual | **Encontrado**: cualquier alta sobrescribe (E). Las altas sin precio borran el precio [Reproducido] | `sellqueue.py:30-31` |
| 10 | Mercado o personaje equivocado | **Encontrado**: la cola usa `ctx.market` para filas de otro mercado (My auctions, Today) [Reproducido]. Buy list: `trade()` usa `ctx.market` (correcto para comprar aquí); Between AH pierde el mercado de venta | `core.py:243`, `page_portfolio.py:63` |
| 11 | Compra parcial mal interpretada | **No encontrado** en código: commodities con cotización y `maxPrice`; el parcial cuenta por unidades. **Pendiente** de prueba en juego | `Buy.lua:532-560` |
| 12 | Una recomendación antigua considerada actual | **Encontrado**: `generatedAt` como edad. Los flips no llevan fecha. El precio de la cola no lleva edad ni la muestra | §7 |
| 13 | Una actualización automática sustituye una decisión del usuario | **Encontrado**: el botón masivo de Today sobre entradas existentes (E). El flip automático sustituye la entrada manual borrada (D). `INSERT OR REPLACE` reinicia `added` | [Reproducido] |

**Interacción con los últimos PR.**
- PR #148 está bien aplicado en la ruta automática y no toca manual ni crafteo, como decidió el
  PO.
- Su protección no se propaga a: (a) Data.lua regenerado horas después; (b) filas Skip;
  (c) el lado de venta (Today/Holdings/cola/FlipPrice del addon).
- PR 146 (ackLoads) da la base para "Loaded by addon": aprovecharlo.

**Lista aparte: posibles problemas de modelo (fuera de alcance, no se proponen cambios).**
- Reventa = P90 de 14 d sin peso de lo reciente.
- La detección de régimen necesita dos días marcados.
- Chance casi plana entre 60c y 1s60c.
- `liquidation_value` valora todo a `price_24h_80`.

(Doc 44 §3-4, `D_ECON.md` §7.)

---

## 11. Plan de corrección

**Urgentes (antes del rediseño UX): A1, B1, C1. Estructurales: A2, B2, D, E.** Cada PR es
independiente y reversible por `git revert`, salvo donde se indica una migración aditiva.

### PR A1 — Sell queue: altas seguras (urgente, esfuerzo S)

- **Resuelve:** A (app), E, E2, mercado equivocado, filas Alert/Buy/ENDING en la cola.
- **Alcance y archivos:** `sellqueue.py` (alta = `ON CONFLICT DO NOTHING`, salvo una función
  `update` explícita; re-armar las entradas hechas), `gui/page_home.py` (botón Live, exclusiones,
  confirmación, mercado de la fila), `gui/core.py` (`queue_to_sell(market=...)`),
  `page_myauctions.py`, `page_portfolio.py`, `page_item.py`.
- **Cambios de comportamiento:** las altas no llevan precio (Live). Una entrada existente se
  conserva. Mercado = el de la fila. **Además (revisión independiente): dejar de exportar
  `price` en `sellqueue.export_entries` hasta A2.** Sin esto, las entradas que ya tienen precio
  se conservan con `DO NOTHING` y siguen tapando los Wait: el P0 de A quedaría abierto. Así se
  neutralizan también las entradas existentes sin publicar una versión del addon. Excluir del
  botón de Today también "Repost lower" y "Priced low".
- **Interfaz:** botón "Queue the Sell rows (live price)" con diálogo de resumen (§5.4); mensaje
  "N added, M kept".
- **Compatibilidad:** Data.lua igual (`price` nil). Funciona con addons viejos (usan Suggest).
- **Migración:** columna `armed_at` (aditiva; NULL = `added_at`).
- **Riesgos:** quien usaba el botón para fijar precios pierde esa vía hasta A2 (editor).
- **Tests:** unitarios de `sellqueue`. GUI offscreen de `_queue_all`. Escenarios A/E/E2 de
  `repro_app.py` convertidos en asserts.
- **En juego:** encolar desde Today y comprobar que la razón no es "the price you set…".
- **Aceptación:** los escenarios A/E/E2/mercado pasan.
- **Reversión:** revert. **Dependencias:** ninguna.

### PR B1 — Flips automáticos fuera por defecto + "Sent to the addon" (urgente, S/M)

- **Resuelve:** B y la invisibilidad.
- **Archivos:** `flipping.py:50` (`AUTO_BUY_LIST=False`), `tuning.py:590-593` (texto),
  `broker_export.shopping` (si está activado: home + A + ≤ 6 h), vista nueva en
  `gui/page_portfolio.py`.
- **Comportamiento:** el Buy tab sólo lleva lo aceptado y el crafteo.
- **Interfaz:** pestaña "Sent to the addon".
- **Compatibilidad:** total.
- **Migración:** ninguna. **Ojo (revisión independiente):** Settings sólo guarda los valores
  distintos del predeterminado (`gui/page_settings.py:1076-1085`), así que quien lo tiene en ON
  hoy no tiene nada guardado y pasará a OFF **sin aviso**. No se puede "respetar su elección":
  hay que anunciar el cambio (aviso único en la app) (**decisión del PO**, §13).
- **Riesgos:** menos oportunidades ejecutadas.
- **Tests:** `collect()` por defecto sin flips; con la política, filtrado; la vista coincide
  con `collect`.
- **En juego:** la sección "Flips found by the app" desaparece.
- **Aceptación:** escenario D sin reaparición por defecto.
- **Reversión:** cambiar el ajuste. **Dependencias:** ninguna.

### PR C1 — Toda mutación exporta (urgente, M)

- **Resuelve:** C, la carrera 1 y el presupuesto en el envío manual.
- **Archivos:** `gui/core.py` (función `lists_changed()` con antirrebote), `market.py`
  (`WatchlistStore` devuelve si la escritura se difirió), `background.LateWrites.done` →
  exportar; `page_sellqueue.py`, `page_portfolio.py`, `page_lists.py`, `page_crafting.py`,
  `settings_simple.py`; `page_settings.py:594` (`budget=flip_budget(...)`).
- **Comportamiento:** quitar, vaciar o añadir → Data.lua en ≤ 2 s (o tras la escritura
  diferida).
- **Interfaz:** mensajes veraces ("Saved; sending to the addon…" / "Sent: type /reload in the
  game" / "Saved; NOT sent: …").
- **Compatibilidad:** total.
- **Riesgos:** más escrituras de Data.lua; exportar mientras se preparan las estadísticas (ya
  rechazado y reintentado).
- **Tests:** cada fila de §4 provoca una exportación. Prueba de carrera de `repro_app.py`. El
  presupuesto se conserva.
- **En juego:** quitar → /reload → la entrada ya no está.
- **Aceptación:** escenario C con Data.lua actualizado.
- **Reversión:** revert. **Dependencias:** ninguna (mejor después de A1).

### PR A2 — Addon: precedencia y Journal fiel (estructural, M/L)

- **Resuelve:** A (addon), la limitación del Journal y Minimum/Manual.
- **Archivos:** `UI.lua` (ApplySuggestion, "Use my price"), `Queue.lua`, `Journal.lua` (campos
  `qm/qp/qa`, código reservado), `decisionjournal.py` (importación de campos nuevos),
  `broker_export.py` (`mode`, `min`, `decidedAt`, `ref`), `sellqueue.py` y la Sell queue (editor
  de modo, precio, mínimo y unidades).
- **Compatibilidad:** campos opcionales. Addon nuevo + app vieja: `price` sin `mode` = Manual
  con aviso. App nueva + addon viejo: Live funciona; Manual se comporta como hoy.
- **Migración:** columnas `mode`, `min_price`, `decided_at` (aditivas). Versión de registro del
  Journal (como 1→2).
- **Riesgos:** el formato del Journal: seguir el procedimiento de 06/15/18.
- **Tests:** lupa (matriz de §2 A: Wait por suelo, crafteo y tiempo × Live/Min/Manual).
  Importación del Journal.
- **En juego:** casos 1-5 de la tabla de A.
- **Aceptación:** con Manual no se oculta ningún Wait. Journal `rk` = recomendación del addon,
  `OVERRIDE` al desviarse.
- **Reversión:** revert del addon (los campos se ignoran). **Dependencias:** A1.

### PR B2 — Revalidación y cantidades coherentes (estructural, M)

- **Resuelve:** D (contador), la ruta de rodeo de PR #148 y Between AH.
- **Archivos:** `my_shopping` (`origin`, `entry_id`, `decided_at`), `market.add_shopping` (sin
  REPLACE del `added`), `broker_export.shopping` (`warn`, `thesisAt`, `origin`), `crafting.py`
  (`since` por material), `Buy.lua`/`BuyUI.lua` (clave por `intent`, aviso "Buy anyway", fila
  agregada), `page_portfolio.trade` (motivo del bloqueo).
- **Compatibilidad:** el addon viejo ignora `warn`; la clave nueva migra los contadores (sembrar
  desde `buyLog` por artículo).
- **Riesgos:** la migración de contadores en SavedVariables.
- **Tests:** `repro_addon_buycount.py` convertido a asserts (esperado: 0 / 0 / 0 en los tres
  casos).
- **En juego:** comprar parcial, borrar, ver el flip.
- **Aceptación:** no se puede superar lo deseado por un cambio de origen.
- **Dependencias:** B1.

### Añadidos de la revisión independiente al plan

- **PR A0 (addon, pequeño, urgente):** el addon mide la antigüedad con `dataAt`/`computedAt`
  del mercado, no con `generatedAt`. Debe ir **antes o junto a C1**, porque C1 exporta tras
  cada cambio y, sin A0, rejuvenecería más a menudo recomendaciones viejas.
- **A2 incluye `Data:FlipPrice` / `FLIP_RESALE`** (`Data.lua:336-360`): la reventa a 14 días
  debe quedar sujeta al mismo soporte reciente de PR #148 o desaparecer.
- **Exportador único con bloqueo de fichero:** el statsjob es otro proceso; una cola en la GUI no
  lo serializa.
- **Trazabilidad:** `entry_id` estable por entrada (no `run_id:item`, que cambia en cada
  ejecución).
- **PR E primero como arnés:** tests xfail que se vuelven verdes con cada PR.
- **Simplificación posible:** en lugar de `list_rev`, un hash de cada lista en Data.lua devuelto
  por el addon en `ackLoads`. El riesgo de límite de constantes es bajo (Data.lua real usa un
  27 %, `docs/audit/02_DATA_QUALITY_REPORT.md:164`).
- **Contradicción a resolver:** en modo Minimum, §5.2 dice "mostrar WAIT" y §5.3 "publicar a
  `max(resultado, min)`". Propuesta: mostrar Wait con la caja rellena al mínimo; publicar exige
  pulsar.

### PR D — Procedencia, frescura y sincronización por revisiones (estructural, L)

- **Resuelve:** §7 y §8 (edades, `exportId`, revs, estados, divergencias, carreras 2, 4 y 5).
- **Archivos:** `broker_export.py`, `synchealth.py` (estados por lista), `list_rev`,
  `Journal.lua`/`SyncUI.lua` (`exportId` en la línea de carga), `Data.lua`/`UI.lua`/`BuyUI.lua`
  (staleness por `dataAt`), Today y las listas (línea de estado).
- **Compatibilidad:** campos opcionales; el addon viejo → estado Unknown.
- **Migración:** tablas aditivas.
- **Riesgos:** límite de constantes Lua (`luacheck`, 262.143): las revs y fechas por entrada
  añaden constantes; medir.
- **Tests:** máquina de estados; "regenerar no rejuvenece" (dos exportaciones, el mismo
  `dataAt`).
- **En juego:** /reload → la siguiente importación marca Loaded.
- **Dependencias:** C1.

### PR E — Pruebas de integridad de punta a punta (estructural, M)

Convertir `repro/*.py` en `downloader/tests/test_decision_integrity.py` y
`addon/tests/test_queue_integrity.py`. Cubre la matriz app → Data.lua → addon → Journal →
importación. Criterio: cada hallazgo de §14 tiene un test que falla en `e010d83` y pasa con su
PR. Puede empezar ya (tests marcados como xfail).

---

## 12. Medidas provisionales que el PO puede adoptar hoy (sin código)

**El orden importa** (corregido tras la revisión independiente): primero limpiar, después enviar.

1. **Revisar la Sell queue en TODOS los mercados** (la página sólo muestra el mercado
   seleccionado: cambiarlo en Settings › Advanced › Window y mirar cada uno). Cualquier entrada
   con "Price / unit" relleno se publicará a ese precio: quitarla y volver a añadirla desde la
   ficha o Holdings ("Add to sell queue" no lleva precio). Hoy (20-12) la cola real está vacía.
2. **Desactivar los flips automáticos:** Settings → Flipping → desmarcar "Send every clear flip
   to the Buy tab".
3. **Sólo entonces, enviar:** "Send to Price Broker now" (Sell queue o Settings) y /reload en el
   juego. Hacerlo cuando **no** se esté recalculando estadísticas (otro proceso,
   `statsjob.py:71-76`, que exporta con lo que lea y puede pisar el envío). Comprobar en el Buy
   tab que no aparece "Flips found by the app". Nota: el envío pone un `generatedAt` nuevo y
   oculta el aviso "[!] app data" aunque los precios sean viejos.
4. **Tras cualquier quitar o vaciar** (cola, Buy list, crafteo), repetir el paso 3. Hoy sólo
   añadir a la cola envía.
5. **No usar "Add the Sell rows to the sell queue"** de Today.
6. **En el juego**, si la línea dice "Why: the price you set in the app's sell queue", comparar
   con el más barato en vivo y con el suelo antes de pulsar Post.
7. **Encolar sólo con el mercado correcto seleccionado**: las subastas de otra facción o tipo de
   servidor se encolan en el mercado mostrado.
8. **Si se vuelve a añadir a la cola un artículo ya publicado** (E2), quitarlo y añadirlo de
   nuevo y enviar: así llega al addon. Comprobar en la Sell queue que "Posted" es 0.
9. **No confiar en "Units still wanted"** tras borrar o re-guardar entradas de la Buy list.
   Llevar la cuenta de lo comprado (My flips / Purchases).
10. **Para artículos en caída** (como las hierbas de diciembre), no usar el modo de precio "flip"
    del addon (`FLIP_RESALE`, 14 días). Es la única ruta con coste real demostrado (Earthroot).
11. Considerar el presupuesto del Buy tab sólo informativo; desaparece tras un envío manual.

Nota: el Buy tab nunca compra solo. Cada compra exige "Ask price" + "Confirm" y respeta
`maxPrice` (`Buy.lua`). El riesgo de B es que el listado empuja a comprar, no una compra
automática.

---

## 13. Decisiones de producto (preguntas originales; respuestas del PO en §16)

1. ¿Aprobar el **principio** de §1?
2. Flips automáticos: ¿**desactivados por defecto** (recomendado) y bandeja con aceptación? ¿Se
   respeta el valor del usuario que lo tenga activado o se fuerza a off una vez con aviso?
3. Modos de la Sell queue: ¿Live / Minimum / Manual (recomendado) y quitar "Suggested" como
   modo?
4. Con Manual y Wait: ¿caja vacía + "Use my price" (recomendado) o caja llena con tono naranja?
5. Periodos de §7.2 (6 h / 12 h / 24 h / 72 h / 14 d): ¿aprobarlos como valores iniciales
   ajustables?
6. Precio manual muy viejo (14 d): ¿sólo aviso o propuesta de pasar a Live con mínimo?
7. Filas Skip (bloqueadas por PR #148): ¿"Add anyway" con aviso persistente en el juego
   (recomendado) o deshabilitado?
8. Contador de unidades por intent (resale / craft): ¿aceptar que cambiar de manual a flip no
   reinicia?
9. ¿Qué hacer con los **precios de cola ya guardados**: dejar de exportarlos (recomendado,
   A1), migrarlos a NULL o mantenerlos?
10. **Tope de unidades** cuando un artículo está a la vez en compra manual y flip: ¿contador
    compartido (tras 100 manuales, el flip ofrece 4.202) o separado por intent?
11. ¿Qué significa encolar una fila **"Repost lower"** o **"Priced low"**? (Hoy entra en la cola
    con precio.)
12. **`FLIP_RESALE` del addon** (reventa a 14 días, `Data.lua:336-360`): ¿se retira, se limita a
    datos frescos o pasa a requerir confirmación? Recomendado: entra en A2.
13. **Cómo comunicar B1** a quien hoy tiene los flips automáticos activados (no queda guardado:
    pasarán a off).
14. Mercado de cada entrada: ¿la cola es por mercado de la fila (recomendado) o una sola cola
    global?

Decisiones técnicas que no necesitan al PO: exportar tras cada cambio con antirrebote (antes
#9) y el acceso de solo lectura, ya concedido y usado en §9.1 (antes #10). Acceso a
SavedVariables: sólo si se quiere el detalle crudo de `buyCount`/`postLog`.

---

## 14. Hallazgos confirmados / descartados / pendientes

| Id | Hallazgo | Estado | Evidencia | Severidad |
|---|---|---|---|---|
| A | El precio de la cola sustituye Suggest, incluido el Wait de suelo/crafteo; publica bajo el suelo | Confirmado | [Reproducido] `out_addon_sellqueue.txt` | P0 |
| A-b | Botón masivo de Today: `price_24h_80`, sin Wait, incluye ENDING, sin confirmar | Confirmado | [Reproducido] `out_app.txt` | P0 |
| A-c | Journal sin la recomendación original; "seguido" | Confirmado | [Reproducido] | P1 |
| B | Flips automáticos de todos los mercados y grado C, invisibles en la app | Confirmado | [Reproducido] escenario D | P0 |
| B-b | Sin revalidación al exportar ni al ejecutar (salvo PR #148 en la ejecución de estadísticas) | Confirmado | [Verificado en código] | P1 |
| C | Quitar/vaciar/altas manuales en la Buy list/crafteo no reenvían | Confirmado | [Reproducido] | P0 |
| D | El flip reaparece con más precio, más unidades y menos confianza tras borrar el manual | Confirmado | [Reproducido] | P0 |
| D-b | Contador de unidades reiniciado por cambio de origen, re-guardado o flip que vuelve | Confirmado | [Reproducido] | P1 |
| E | El alta sobrescribe precio y unidades; conserva posición y fecha | Confirmado | [Reproducido] | P1 |
| E2 | Re-añadir un artículo publicado no llega nunca al addon | Confirmado | [Reproducido] | P1 |
| F1 | La cola se guarda en el mercado mostrado, no en el de la fila | Confirmado | [Reproducido] | P1 |
| F2 | Fila Alert → cola con el precio de una alerta de **compra** | Confirmado (código); no reproducido en la GUI | [Verificado en código] `page_home.py:44-46, 121-123` | P1 |
| F3 | El envío manual: sin presupuesto, sin `rec_journal`, sin poda | Confirmado | [Reproducido] | P2 |
| F4 | Escritura diferida + exportación inmediata → Data.lua sin el cambio, sin reenvío | Confirmado | [Reproducido] | P1 |
| F5 | Edad = `generatedAt`: reexportar rejuvenece | Confirmado | [Verificado en código] | P1 |
| F6 | `APP_QUEUE_PRICE` puede perderse por el límite de 3 códigos | Confirmado (código) | `Journal.lua:238-258, 1842-1860` | P2 |
| F7 | "Clear the queue" sin confirmación | Confirmado | `page_sellqueue.py:46-47, 75-77` | P2 |
| F8 | Escrituras diferidas perdidas al cerrar la app | Pendiente | [Hipótesis] (hilo daemon en memoria) | P1 si se confirma |
| X1 | Earthroot causado por la Sell queue | **Descartado** | Doc 44 §2: códigos USER_MODE, FLIP_RESALE | — |
| X2 | Doble compra por doble Confirm | Descartado en código | `Buy.lua` inflight/UNKNOWN | — |
| X3 | Las entradas de crafteo bloqueadas por controles de flip | Descartado | `crafting.py:1100-1126` (no pasan por `flip_ok`) | — |
| P1 | Impacto histórico real | Hecho en parte (falta PR #148 para 7971/12027 y `flipresults` por origen) | §9.1 | — |
| P2 | Compras parciales y /reload con compra en vuelo, en juego | Pendiente | Prueba en juego | — |
| P3 | Dos instancias de la app exportando | Pendiente | — | — |

---

## 15. Revisión independiente

**Hecha** el 20-12 por un revisor independiente (agente separado que leyó el código por su cuenta
antes que este informe). Texto completo: [REVISION_INDEPENDIENTE.md](REVISION_INDEPENDIENTE.md).

**Veredicto:** el diagnóstico es correcto; A–E, F2–F5 y casi todo §10 se confirman en el código.
Los puntos débiles estaban en el plan, las medidas provisionales y la coherencia interna.

| Prioridad | Objeción | Cómo queda en el informe |
|---|---|---|
| P0 | A1 con `DO NOTHING` deja vivas las entradas con precio | A1 deja de exportar `price` hasta A2 (§11) |
| P0 | `LateWrites` no ordena (`qsize`) y `done()` se llama también al descartar | Corregido en §8.1 y en el disparo de C1 |
| P0 | B1 no puede respetar la elección (sólo se guardan valores no predeterminados) | §11 B1 y decisión 13 |
| P0 | Orden de las medidas provisionales; statsjob puede pisar el envío; cola por mercado | §12 reescrito |
| P0 | Incoherencias (cabecera, §13.10, memoria) | Corregidas |
| P1 | `FLIP_RESALE` sin PR | En A2 y decisión 12 |
| P1 | Falta PR de addon para la antigüedad (F5) | PR A0 |
| P1 | Exportador sin bloqueo entre procesos | Añadido al plan |
| P1 | Minimum contradictorio; contador por intent vs test; `entry_id` inestable | Añadidos al plan / decisiones 10 |
| P1 | B no compra solo (Ask price + Confirm, `maxPrice`); cifras de D son del fixture | Nota en §12; las cifras de D son de la reproducción ficticia |
| P2 | Simplificar `list_rev`, estados y orígenes; adelantar PR E | Recogido como opción en §11 |

Las objeciones propias previas (no independientes) se integraron en §5-§8.

---

---

## 16. Decisiones del PO y observaciones de su revisión (2026-12-20 07:49 UTC)

El PO aprobó el diagnóstico de A–E y autorizó la **fase 1** de correcciones en ramas y PR
independientes, **sin merge, sin publicación, sin instalación y sin tocar sus datos reales ni su
configuración**. Este apartado prevalece sobre §5–§8, §11 y §13 donde difieran.

### 16.1 Decisiones (resumen fiel)

| # | Decisión |
|---|---|
| 1 | Principio de §1 aprobado. Toda decisión conserva procedencia, antigüedad, intención y condiciones económicas; nada automático sustituye en silencio una decisión expresa |
| 2 | Lista automática **desactivada por defecto, también en instalaciones existentes**, con aviso único; no se intenta deducir un ON explícito. Flips es la bandeja principal (no hay segunda bandeja). Si se reactiva, solo entra lo que cumpla a la vez: mercado propio, confianza A, `flip_ok`, soporte reciente PR #148 válido, datos vigentes, límites de cantidad y presupuesto, y ninguna exclusión vigente del usuario. Si faltan garantías, la opción queda deshabilitada o limitada con explicación. B sigue disponible para aceptación manual |
| 3 | Modos de cola: **Live** (predeterminado), **Minimum**, **Manual**. Suggested es solo referencia. Sin más modos sin justificación |
| 4 | Con Wait, suelo vulnerado o incompatibilidad: caja vacía; mostrar recomendación, motivo del Wait, precio manual, su edad, diferencia con el mercado y riesgo; "Use my price" = intervención consciente **registrada**. Minimum bajo el recomendado → Wait + diferencia + "Use minimum price"; nunca prerrelleno silencioso ni suponer demanda |
| 5 | Caducidades provisionales: flip automático 6 h desde los datos de mercado; flip aceptado revalidado en cada exportación y aviso a 12 h; referencia de venta aviso 24 h; precio manual aviso 72 h y reconfirmación a 14 d; entre mercados 6 h (ambos mercados); límites y cantidades manuales se conservan; cotizaciones en vivo 30 s. La pérdida de soporte invalida una recomendación automática antes de su límite |
| 6 | Precio manual antiguo: se conserva; aviso a 72 h; reconfirmación explícita pasados 14 d; nunca pasa a Live ni se rebaja en silencio |
| 7 | Skip: "Add anyway" como decisión manual diferenciada, con el motivo del bloqueo conservado en app y addon. Lo bloqueado por PR #148 nunca reaparece como recomendación positiva sin nueva evaluación válida. Se distinguen recomendación automática, aceptada, compra manual deliberada y excepción manual frente a una recomendación negativa. Los controles de flip no se aplican a materiales ni crafting |
| 8 | Contador compartido por mercado + objeto + sufijo + intención. Reventa manual y flip comparten; crafting es otra intención. Editar precio, cambiar origen, borrar y re-añadir o recalcular estadísticas no reinicia lo comprado; solo una nueva intención explícita |
| 9 | A1 deja de exportar los precios de cola existentes; se **conservan** en la BD, sin borrar ni convertir; se informa de que se usa Live. Con los modos nuevos, un precio antiguo no pasa a Manual activo sin evidencia de elección expresa |
| 10 | **Modifica la propuesta:** un flip automático nunca amplía un límite manual. Autorizadas 100, compradas 40, flip de 4.302 → quedan 60; compradas 100 → quedan 0; el usuario amplía a 200 → quedan 100; 100 reventa + 50 crafting → desglose y consumo por intención. Se distinguen cantidad recomendada, autorizada, comprada, autorizada restante y adicional potencial. Borrar una entrada = "ya no quiero esta operación": política de exclusión que evite la reaparición automática sin bloquear decisiones futuras |
| 11 | El botón masivo de Today excluye Buy, Alert, Repost lower, Priced low, "Let it expire, then repost" y todo lo que no sea vender inventario disponible. Lo relativo a subastas publicadas lleva a My auctions con su contexto. Resumen previo con nuevas, conservadas, omitidas y en conflicto |
| 12 | FLIP_RESALE, urgente: el objetivo original es una referencia histórica de la inversión; no actúa como precio recomendado sin soporte reciente o sin datos para validarlo; se conserva el uso manual consciente; la app distingue objetivo original y recomendación de salida actual |
| 13 | Aviso único al actualizar sobre B1 (qué, por qué, dónde se configura, cómo actualizar el addon, que lo manual y crafting se conserva) y explicación en Settings |
| 14 | Cada operación pertenece al mercado de la fila; el mercado mostrado no la sustituye; si no se puede determinar, pedir selección o impedir la incorporación explicando el motivo |

### 16.2 Observaciones de la revisión del PO

**F9 — `dataAt` no es el escaneo [Verificado en código].** `broker_export.py:300-315` toma
`max(computed_at)` de `item_kpis` como `markets[m].dataAt`; `kpis.py:924` pone
`computed_at = now` y `kpis.py:1208` toma `now` del reloj de la ejecución; el Journal recupera
`computedAt` de la ejecución (`decisionjournal.py:990-1009`). Cambiar `generatedAt` por
`dataAt` (A0 original) evita el rejuvenecimiento al reexportar, pero **no** al recalcular sobre
escaneos viejos. **A0 corregido:** distinguir `marketSnapshotAt` (último escaneo realmente usado
por esa ejecución, por mercado), `computedAt`, `publishedAt`, `generatedAt` y `loadedAt` (cuando
el addon lo pueda observar). Nunca tomar el último escaneo de la BD si es posterior a la
ejecución; si no se conoce, antigüedad **desconocida**. Tests obligatorios: reexportar, recalcular
con los mismos escaneos, descargar sin recalcular, actualizar otro mercado y procedencia
desconocida: ninguno rejuvenece.

**F10 — Rutas de FLIP_RESALE [Verificado en código].** `Data:FlipPrice` (`Data.lua:336-360`)
mira primero `buyLog` (14 días) y, si no, `app.shopping` **sin caducidad propia**. Se usa en el
modo de precio "flip" (`Data.lua:711-713`), en el botón "Flip price" (`UI.lua:1314-1325`), en
la línea verde "Flip: resell at" (`UI.lua:2105-2109`), en el historial (`UI.lua:2085, 2095`), en
`UI.lua:1802` y en el Journal (`FLIP_RESALE`, `Journal.lua:232-233`). Todas deben revalidarse
igual (PR A2a). Además, una entrada de cola **sin precio** (Live) con el modo "flip" del addon
seleccionado sigue publicando al objetivo de reventa: dejar de exportar el precio de cola (A1) no
lo resuelve; lo resuelve A2a.

**F11 — Retrospectiva y pérdidas.** Corregido en §9.1 (ver arriba) y en
`queries/retro_readonly.py`.

### 16.3 Fase 1 autorizada (sin merge)

| PR | Alcance | Decisiones |
|---|---|---|
| E0 | Arnés de regresión: A–E y F1–F11 reproducibles como tests; fallos conocidos como `xfail(strict=True)` con id y PR que los resuelve | — |
| A1 | Seguridad de la Sell queue: no exportar precios antiguos, sin sobrescrituras silenciosas, cantidades, re-altas, mercado de la fila, confirmación de alta masiva y de vaciado, conservar el original, sin doble alta de la primera fila de Today; investigar la atribución de publicaciones ajenas a una entrada | 9, 11, 14 |
| B1 | Lista automática desactivada por defecto + aviso único + vista veraz "Prepared for addon" (no "Sent") con manual / crafting / flips / bloqueadas / estado de exportación conocido; sin reaparición de borrados; sin arquitectura de navegación nueva | 2, 7 (parte), 10 (parte), 13 |
| A0 | Antigüedad real de los datos según F9, app + addon si hace falta, compatible con versiones antiguas sin inventar antigüedad | 5 (parte) |
| A2a | Precio de reventa de flip seguro (decisión 12 + F10): referencia histórica salvo validación; recomendación actual con las protecciones existentes; la app exporta la evidencia (sin estadística compleja en Lua); uso manual consciente | 12 |
| C1 | Sincronización fiable de listas (después de A0 o condicionado): todas las mutaciones, escrituras diferidas y en curso, fallos definitivos, orden, GUI frente a statsjob, dos procesos, ajustes viejos, presupuesto, recuperación, cierre con pendientes; una exportación obsoleta nunca puede quedar como la última efectiva; no decir Saved / Exported / Loaded sin evidencia | 1, 14 |

**Fase 2 (diseñada, no autorizada):** B2 (revalidación completa, intención y contadores), A2b
(editor Manual/Minimum y Journal ampliado), D (procedencia completa, revisiones y estados de
sincronización), E1 (aceptación de punta a punta). **Iniciativa nueva en el backlog:**
"Investment monitoring & exit strategy" (ver `docs/audit/desktop-ux/14_BACKLOG_UX.md`, UX-045).


---

## 17. Decisiones del PO del 20-12 (10:54 UTC) y cierre de la fase 1

Este apartado prevalece sobre los anteriores donde difieran. Mensaje del PO: diagnóstico de ambas iniciativas aprobado. Antes de autorizar los merges cerró las decisiones I-01 a I-05 y las observaciones R-01 a R-03.

### 17.1 Decisiones de integridad
| Id | Decisión (resumen fiel) | Estado |
|---|---|---|
| I-01 | Exclusiones confirmadas: una entrada eliminada no reaparece hasta que la vuelvas a añadir. Persisten entre reinicios, recálculos, descargas y exportaciones. Son por región, mercado, objeto, sufijo e intención, y no bloquean el crafting. Se pueden consultar (motivo y fecha) y rehabilitar una a una. El objeto sigue visible en Flips | Persistencia y clave: B1 (fase 1). Pantalla de consulta y rehabilitación: B2 (`FASE2_DISENO.md` §2.2) |
| I-02 | Confirmado: incorporación automática OFF, presupuesto 0, sin envío con 0, 6 h desde los datos, solo mercado propio, solo confianza A, soporte reciente válido. Distinguir: presupuesto por exportación, gasto acumulado por periodo y capital comprometido. No presentar el límite por exportación como garantía de gasto | Fase 1 = solo por exportación, descrito sin falsa garantía. Gasto y exposición: B2 (`FASE2_DISENO.md` §1) |
| I-03 | Solo las publicaciones hechas desde una entrada de la Sell queue consumen sus unidades. Identidad estable de la entrada; PR independiente de la fase 2 con propuesta técnica previa | Propuesta en `FASE2_DISENO.md` §3 (PR A3) |
| I-04 | El umbral general de 24 h pasa a ser un ajuste avanzado (24 h por defecto), exportado al addon con respaldo compatible. Nunca anula protecciones más estrictas. Sin ajustes equivalentes | Fase 2, PR A4 (`FASE2_DISENO.md` §4) |
| I-05 | La app valida los objetivos de reventa de compras recientes y posiciones abiertas, con todos los factores. La evidencia de un lote pequeño no valida una posición mayor. Forma parte de Investment Monitoring & Exit Strategy | `FASE2_DISENO.md` §5; requiere el libro de lotes del informe 46 |

### 17.2 Observaciones y su resolución
| Id | Observación | Resultado |
|---|---|---|
| R-01 | Earthroot / Smart fallback: el precio provisional de 145c se podía publicar antes de leer la subasta | **Corregido** en PR #157 (`5ded2ac`). Sin precio automático mientras se comprueba el mercado en vivo, en los modos Flip, Smart y Undercut, para objetos con objetivo de flip no soportado. Test Earthroot 1-7. Revisión: aprobado con observaciones |
| R-02 | ¿AF-Buy compra un flip automático con datos de más de 6 h si Data.lua se cargó antes? | **Confirmado**. Corregido en PR #158 (`e64b9a1`): se comprueba la edad al pulsar Ask price y Confirm, solo para flips automáticos. Revisión: aprobado con observaciones |
| R-03 | Garantías reales de B1 y 5 expected failures | Verificado: B1 solo limita por exportación. Ejemplo 20g / 15g: vuelve a ofrecer 20g. D-flipback afecta a los flips automáticos, así que deben seguir **desactivados hasta B2**. A-addon, A-journal, D-source y D-resave no invalidan garantías de la fase 1 si la app y el addon se publican juntos |

Cierre de la fase 1 (SHA, orden, CI, compatibilidad, riesgos, publicación, reversión y recomendación de merge): `/mnt/project-files/integridad-fase1/CIERRE_FASE1.md`. Diseño de la fase 2: [`FASE2_DISENO.md`](FASE2_DISENO.md). Exactitud del seguimiento de inversiones: [`../46_EXACTITUD_INVERSIONES/46_EXACTITUD_INVERSIONES.md`](../46_EXACTITUD_INVERSIONES/46_EXACTITUD_INVERSIONES.md).
