# D. Flujos de trading y decisión económica (especialista D)

Auditoría UX de Auction Forever (escritorio, main `e010d83`, PR #148 fusionado), 2026-12-20.
Prefijo de hallazgos: **D-**. Idioma del informe: español; textos de UI propuestos: inglés.

Fuentes leídas: `gui/page_lists.py`, `flipbudget.py`, `flipsupport.py`, `flipping.py`,
`analysis.py` (809-814), `market.py`, `broker_export.py`, `gui/page_portfolio.py`, `portfolio.py`,
`flipresults.py`, `gui/page_home.py`, `gui/page_item.py`, `gui/item_analysis.py`, `myauctions.py`,
`gui/page_myauctions.py`, `gui/page_sellqueue.py`, `gui/page_crafting.py`, `gui/page_shuffle.py`,
`matrisk.py`, `sellplan.py`, `sellmodel.py` (liquidation_value), `tuning.py`, `gui/app.py`,
`gui/widgets.py`, addon `PriceBrokerForever` (`Data.lua`, `UI.lua`, `BuyUI.lua`, `Core.lua`),
`docs/audit/44_FLIP_RECENT_SUPPORT.md` y `docs/audit/evidence/44_flipsupport/` (`recon-2449.json`,
`pit1917.json`, `pit0728.json`, `e2e-after.json`, `DISCARDED_FLIPS.md`).
No había capturas en `/home/user/uxaudit/shots/` mientras trabajé: **ninguna afirmación de este
informe está verificada en captura**; todo es código, datos de evidencia o hipótesis.

Rutas abreviadas: `gui/x.py` = `downloader/auction_forever/gui/x.py`; `x.py` =
`downloader/auction_forever/x.py`; `PBF/x.lua` = `addon/PriceBrokerForever/x.lua`.

---

## ALERTA (posible pérdida de oro ahora mismo)

**ALERTA 1 — El lado de VENTA no tiene ningún control de "soporte reciente": la app y el addon
siguen empujando precios de antes del crash a un jugador que ya tiene 4.302 Earthroot.**
[Verificado en código] + [datos de `recon-2449.json`]

- PR #148 sólo apaga la recomendación automática de COMPRA (`analysis.py:809-814`,
  `flipsupport.py:199-204`). Todo el lado de venta sigue alimentado por `price_24h_80`, `p90`,
  `floor_price` y el mismo modelo de supervivencia que en Earthroot daba 0,90-0,94 de
  probabilidad casi plana entre 60c y 1s60c (doc 44 §3).
- El 19-12 a las 07:28 Earthroot tenía guardado `price_24h_80 = 145`, `p90 = 145`,
  `floor_price = 82` (`recon-2449.json`, "stored"), mientras las ventas inferidas de las últimas
  24 h tenían mediana 44c y 0 unidades a ≥1s45c (`pit0728.json`).
- Consecuencias concretas en la UI:
  1. **Today → fila "Sell"** usa `price = h["price"]` = `price_24h_80` (`portfolio.py:161`,
     `gui/page_home.py:44-48`) → "Sell · Earthroot · 4,302 · Price 1s 45c · Expected gold ≈59g"
     (estimación propia: 4.302 × 145c × 0,95 = 59g 26s; `liquidation_value` valora todo a
     `price_24h_80` porque 4.302 < 3 días × 14.221 de demanda, `sellmodel.py:826-839`). La fila
     se ordena por oro, así que sube arriba.
  2. **Botón primario "Add the Sell rows to the sell queue"** (`gui/page_home.py:147-160`)
     guarda ese precio en la cola, y en el juego el precio de la cola **sustituye** a la
     sugerencia del addon ("the price you set in the app's sell queue", `PBF/UI.lua` en
     `ApplySuggestion`, `UI.lua:1810`). Un clic fija 1s45c para todo el stock.
  3. **Addon: "Flip: resell at 1s 46c" en verde durante 14 días** (`PBF/Data.lua:336-360`,
     `flipPriceDays = 14` en `PBF/Core.lua:67`, texto en `PBF/UI.lua` ~2105-2109; botón
     "Flip price"). Es exactamente el ancla que el jugador usó el 18-12 (posts con razón
     `FLIP_RESALE`, doc 44 §2).
  4. **My auctions** puede decir "Keep" a un post de 1s46c: la decisión sólo mira
     `chance_left >= target` del modelo (`myauctions.py:357-362`); con el modelo plano de
     Earthroot la probabilidad seguiría ≈0,9. El texto resultante sería del tipo
     "94% chance it sells in the time it has left (up to 24 h); 15,501 units of others are
     cheaper." — contradictorio en la misma frase. **[Hipótesis]** basada en la curva del doc 44
     §3; no lo he ejecutado.
  5. **Holdings / My flips** muestran el stock a 1s45c como valor: "Not yet made ≈ +43g" y
     "If stock sells ≈ +43g" sobre un coste de ~15g 92s (ver §2 y D-07).
- Impacto: depósitos perdidos en cada repost, capital bloqueado, y al final una venta forzada
  mucho más baja que la que la app sigue mostrando como "valor". El jugador recibe la señal
  contraria a la que necesita (cortar pérdidas o bajar a precio de mercado reciente).
- Acción inmediata recomendada (no de código del modelo): mostrar en ventas el mismo dato que
  ya calcula PR #148 —unidades vendidas recientemente al precio propuesto— y no fijar precios
  desde Today en la cola cuando ese soporte falta. Ver D-01.

**ALERTA 2 — Las entradas manuales de la Buy list nunca caducan y saltan el control de
PR #148; además, una fila bloqueada ("Skip") ofrece "Add to the buy list..." prerrellenado con
los números bloqueados, sin aviso.** [Verificado en código]

- Menú contextual idéntico para filas Buy y Skip (`gui/page_lists.py:342-351`); `trade()`
  prerrellena unidades, "Most to pay" y "Resell at" del flip bloqueado (`gui/page_portfolio.py:58-80`).
- `my_shopping` sólo se borra a mano (`market.py:742-753`; nota explícita en
  `gui/page_portfolio.py:193-198`: "An entry stays here until you remove it, also when its cheap
  listing is gone"). `broker_export.shopping` envía cada entrada al Buy tab con su `resell`
  (`broker_export.py:272-277`) y el addon lo presenta como **"BUY · Up to N at most X each ·
  Resale 1s 45c (app estimate): about Y per unit after the cut."** (`PBF/BuyUI.lua:233-238`).
- El budget picker escribe en esa misma tabla (`gui/page_lists.py:316-327`) con precio y
  unidades congelados: un flip elegido por presupuesto hoy sigue en el Buy tab después del crash.
- El doc 44 §12 lo decidió así ("manual and crafting buy-list entries unchanged") y lo testea.
  Lo cuestiono: la decisión protege la autonomía, pero sin **aviso** la entrada manual
  sobrevive al motivo que la justificaba. Ver D-02.

**ALERTA 3 — Una fila bloqueada sigue enseñando "Net profit +40g" y "Sells in time 90%".**
[Verificado en código] Para Earthroot 19-12 07:28 (`recon-2449.json`): `flip_profit` 403.674c
= 40g 36s 74c, `flip_prob` 0,905, `flip_roi` 2,36, `flip_cvar` **+277.574c (= +27g 75s: el
"Bad case" era una ganancia)**. Esos números se pintan tal cual en la fila "Skip" de near misses
(`gui/page_lists.py:65-99`, sólo atenuada en gris, `:329-335`) y en la pestaña de análisis
de la ficha (`gui/item_analysis.py:400-407`). El bloqueo es una frase en la última columna;
el beneficio es la cifra más grande de la fila. Invita al override manual de la ALERTA 2. Ver D-03.

---

## 1. Cómo se presentan las recomendaciones económicas, pantalla a pantalla

Leyenda de comprensibilidad: ✅ claro · ⚠️ ambiguo/jerga · ❌ ausente o engañoso.
"Simple" = vista por defecto (`prefs.pro_columns = False`, `prefs.py:41`); "Pro" = columnas con
`pro=True`, ocultas por defecto (`gui/widgets.py:57-60`).

### 1.1 Buy → Flips (`gui/page_lists.py:60-100`)

| Concepto | Dónde / etiqueta | Visible en Simple | Comprensible |
|---|---|---|---|
| Recomendación | `decision` "Decision": "Buy"/"Skip" (`:61`, `:377-378`) con icono `+`/`–` (`widgets.py:42-46`) | Sí | ✅ verbo claro; ⚠️ "Skip" sólo aparece con near misses |
| Precio recomendado (compra) | `flip_max_buy` "Pay at most" (`:67`) | Sí | ✅ |
| Precio mínimo | — no existe para compra | — | n/a |
| Precio objetivo de reventa | `flip_resell` "Resell at" (`:69`) | Sí | ⚠️ no dice de dónde sale (P90 de 14 d acotado; doc 44 §3) |
| Cantidad recomendada | `flip_units` "Buy units" (`:65`) | Sí | ✅; tooltip explica el tope por demanda |
| Stack size | — no se muestra (el addon decide) | No | ❌ irrelevante en commodities; relevante en gear |
| Coste total | `flip_cost` "Cost" (`:68`) | Sí | ✅ |
| Capital comprometido | "Cost" + no incluye depósitos de repost | Parcial | ⚠️ no hay "capital needed incl. deposits" |
| Beneficio bruto | — no se muestra | No | ❌ |
| Beneficio neto | `flip_profit` "Net profit" (`:72`) | Sí | ⚠️ es un **valor esperado** (`flipping.py:310-311`: prob × venta + (1-prob) × valor liquidación − coste) y no lo dice la cabecera; el tooltip sí ("Expected profit...") |
| AH cut | incluido en Net profit | No | ⚠️ |
| Depósitos | incluidos en Net profit (depósito × 24 h × unidades) | No | ⚠️ |
| ROI | `flip_roi` "Return" (`:84`) | **Pro** | ⚠️ |
| Prob. de venta | `flip_prob` "Sells in time" (`:70`), "calibrated" en tooltip | Sí | ⚠️ "in time" = 24 h (HORIZON) no explícito en cabecera |
| Tiempo de venta | `flip_exit_h` "Exit (h)" (`:87`) | **Pro** | ⚠️ |
| Volumen | `velocity_per_hour` "Sales / hour" (`:97`) | **Pro** | ⚠️ |
| Liquidez reciente | `flip_support_units` "Bought at resale" (`:79`), `flip_recent_median` "Recent sales at" (`:82`, **Pro**) | Parcial | ⚠️ hay que comparar mentalmente con "Buy units" |
| Competencia | sólo en Why not ("one seller holds most units") | Indirecto | ❌ no hay "units listed below resale" |
| Exposición acumulada | ❌ en ningún sitio | — | ❌ |
| Riesgo | `flip_cvar` "Bad case" (`:85`) | **Pro** | ❌ oculto por defecto y, en Earthroot, positivo (+27g) |
| Calidad de datos | `grade` "Confidence" (`:98`, **Pro**); filtro A/B/C en la barra (`:40-48`, C desmarcado) | Parcial | ⚠️ letras sin leyenda visible (sólo tooltip "reliable/approximate/little data") |
| Antigüedad de datos | ❌ por fila; sólo el estado `stale` de support y la luz global | — | ❌ |
| Nivel de confianza | mismo "Confidence" | Pro | ⚠️ |
| Motivos de bloqueo | `flip_why` "Why not" (`:99`) + `flip_support` "Recent support" (`:74-78`) | Sí | ⚠️ "Recent support" pinta el código crudo `low_volume`, `low_activity`, `stale`, `supported` (no hay mapeo; `widgets.cell_text` devuelve el string) |
| Señal estadística | `flip_z` "Signal (z)", `fair_value`, `half_life_h`, `flip_kelly` "Stake" | Pro/ocultas | ⚠️ jerga de analista, correcto que estén en Pro |

Observaciones:
- Una fila con `flip_ok = 1` puede llevar texto en "Why not" ("one seller holds most units" no
  bloquea, `flipping.py:378-383`): **"Buy" + "Why not: one seller..."** en la misma fila. ⚠️
- Los textos de Why not mezclan dos registros: los nuevos de PR #148 son frases completas
  (`flipsupport.py:76-92`); los antiguos son jerga en minúscula ("only -2.7 sd under fair value",
  "Kelly size too small for one unit", "could be chance (false discovery rate)",
  `flipping.py:357-381`, `:457`).
- Orden por defecto: `flip_ok DESC, flip_score DESC` (`market.py:321`) — bien: las Buy primero.

### 1.2 Budget picker (`gui/page_lists.py:201-308`, `flipbudget.py`)

- Entradas: "Budget" (oro) y "Flip time" (2/8/24 h/Any, filtra por Exit (h)) ✅.
- Resumen (`:304-308`): "**N** of M flips picked / Cost / Expected profit (+x%) / Budget left" —
  "Expected" bien usado ✅. No muestra el peor caso agregado ni la concentración ❌.
- Tabla de picks: "Buy units", "Pay at most", "Cost" (con tooltip honesto sobre parciales),
  "Resell at", "Sells in time", "Net profit", "Return", "Exit (h)", "Confidence", "Note" ("part of
  the flip"). Aquí **Return, Exit y Confidence sí son visibles** (no son pro) — inconsistente con la
  tabla de arriba, pero es la buena decisión.
- Riesgo de diseño: `ITEM_SHARE = 1.0` (`flipbudget.py:41`) → un único flip puede llevarse el
  100 % del presupuesto, y `FEW_ITEMS_LOSS = 0.10` empuja activamente a **pocos flips grandes**
  (`:26-30`). Con Earthroot (cost 17g, ROI 236 %) el picker lo habría elegido primero. La
  penalización CVaR (`RISK_WEIGHT 0.5`) no ayuda cuando el CVaR es positivo. [Verificado en código]
- `ONLY_CLEAR = True` (`:43`) excluye las filas bloqueadas ✅, pero es desactivable
  ("budget_only_clear", `tuning.py:~711`) y entonces puede elegir near misses bloqueadas por
  soporte y escribirlas en `my_shopping` sin aviso.

### 1.3 Vendor y Between auction houses (`gui/page_lists.py:102-122`)

- Vendor: "Lowest now", "Vendor pays", "Units", "Profit" ✅ (beneficio casi cierto; falta el
  riesgo de que el listado ya no esté, que el app sí mide para flips con `flip_fill`).
- Between: "Buy here at", "24 h price there", "Net there", "Return", "Profit", "Sales / hour
  there", "Confidence there". "Profit" = (net − buy) × unidades (`market.py:362-364`), es decir
  **beneficio si todo se vende al precio de 24 h**, sin probabilidad, sin depósito, sin coste de
  traslado/tiempo. Misma palabra "Profit" que en Flips ("Net profit", esperado) con semántica
  distinta ⚠️. Sin soporte reciente ❌ (el mismo fallo de Earthroot aplica al otro AH).

### 1.4 My flips (`gui/page_lists.py:128-175`, `flipresults.py`)

- La mejor pantalla de "realizado vs estimado" de la app ✅: "Profit / loss" = dinero real
  ("Money really in and out so far... (the units left are not counted)"), "Stock value" y
  "If stock sells" separados, tarjeta "Money won / lost" sólo con flips cerrados y el stock
  aparte. **Preservar.**
- Pero "Stock value" usa `price_24h_80` vía liquidación (`flipresults.py:306-308`, `UNSOLD_VALUE
  = 1.0` en `:53`) → en Earthroot ≈59g de stock sobre 15g 92s de coste ⇒ "If stock sells" ≈ +43g
  [estimación propia con los números de `recon-2449.json`]. Valor teórico sin aviso de que el
  precio de referencia no se ha visto en 24 h ❌.
- Estado "pending" hasta `FAIL_DAYS = 7` (`flipresults.py:51`) o 3 expiraciones: durante una
  semana el flip no tiene resultado ni alerta; la tarjeta "Flips tried" dice "1 pending (15g 91s
  in play)" ✅ (único sitio con capital comprometido).

### 1.5 Buy → Buy list (`gui/page_portfolio.py:157-224`, `market.py:502-518`)

- Columnas: "Most to pay", "Units", "Resell at", "For sale now", "Lowest now", "Listed", "Added".
- **Sólo lista las entradas manuales** (`my_shopping`). Los flips automáticos y los reactivos de
  crafting que también van al Buy tab del addon (`broker_export.py:262-283`) **no aparecen**: lo
  que el jugador ve en la app ≠ lo que el addon le pide comprar ❌. [Verificado en código]
- Ninguna columna dice si la entrada **sigue siendo un flip válido** (flip_ok, soporte reciente,
  edad) ❌. "For sale now" sólo mira si hay listados ≤ límite.

### 1.6 Crafting (`gui/page_crafting.py:135-206`) y Crafting Shuffle (`gui/page_shuffle.py:92-128`, `matrisk.py`)

- Crafting: "AH value" (neto de cut y depósito esperado ✅), "Material cost" (reactivos propios a
  coste de oportunidad, explicado en tooltip ✅), "Profit" ("today's prices"), "Profit at 80 %",
  "Chance of profit", "Mats vs usual", "Buy mats", "Best batch", "Batch profit", "Batch sells in
  (days)", "Competing / Listed at or below", "Sells in (days)", "Confidence". **Es la única pantalla
  que muestra un downside legible en vista normal**: "Profit at 80 %" con "Below 0: the profit
  depends on today's prices" ✅ **Preservar y copiar a Flips.**
- Ninguna columna `pro=True` en Crafting ni Shuffle (grep: 0) → tablas de ~25 columnas sin modo
  Simple ⚠️ (inconsistente con Flips/My auctions).
- Shuffle: "Shuffle margin", "Margin at 80 %", "Chance of profit", "Materials sell in (days)",
  "Sell item instead" ✅. Sin "Confidence" ni edad de datos ❌. La volatilidad (`matrisk.py`) es
  un riesgo de **precio diario**, no un riesgo de liquidez/crash: tras un crash como el de las
  hierbas, la "usual price" (mediana 14 d) sigue alta y "Mats vs usual" dirá "Cheap now: buy"
  [Hipótesis basada en la definición de `matrisk.py:15-35`].

### 1.7 My auctions (`gui/page_myauctions.py:41-100`, `myauctions.py:300-381`)

- Decisiones: "Keep", "Repost lower", "Priced low", "Wait", "Not enough data", "Let it expire,
  then repost" (`myauctions.py:45-46`) con icono ✅ y una frase "why" con números concretos ✅.
- Simple: "Decision", "Item", "Character", "Units", "My price / unit", "Lowest of others",
  "Sells in 24 h", "Suggested price", "When to sell". Pro: "Units cheaper", "Sells in time left",
  "Expected gold", "If reposted", "Usual sale price"...
- Tarjetas: "Expected gold" (estimación) al lado de "Gold made, 7 days" (confirmado buzón) —
  el tooltip lo distingue, la tarjeta no ⚠️.
- ❌ **No hay coste de compra** en ninguna parte del flujo de venta (grep de "Paid/cost basis/
  break even" en `page_item.py`, `item_analysis.py`, `page_myauctions.py`: nada). "Repost lower
  to 41c" no dice "you paid 37c: this locks in a 4c/unit gain" ni "below your cost".
- La pestaña "History" de posts sí separa "Gross", "AH cut", "Deposit", "Deposit lost", "Net"
  (`:185-191`) ✅ — buena granularidad realizada.

### 1.8 In your bags / Holdings y Profit (`gui/page_portfolio.py:101-129`, `portfolio.py:153-176`)

- Holdings: "24 h price", "Worth (after cut)", "Cost", "Not yet made". Tarjetas "Holdings worth",
  "Not yet made", "Profit made", "Cash flow", "Paper trades" (`:101-112`).
- "Not yet made" es P&L no realizado (bien concebido) pero valorado a `price_24h_80` sin señal de
  frescura ❌ (Earthroot +43g teóricos). Sin decisión de venta, sin antigüedad de la posición ❌.
- Profit by item: "Cost (FIFO)", "Profit" (realizado) ✅.

### 1.9 Sell queue (`gui/page_sellqueue.py:20-40`)

- "#", "Item", "Units", "Price / unit" ("empty = Price Broker's suggestion"), "Posted", "Added".
- Precio congelado en el momento de encolar; no se compara con el precio actual ni avisa de que
  envejece ❌. Combinado con el override del addon (ALERTA 1.2) es un precio fijo sin caducidad.

### 1.10 Ficha de ítem (`gui/page_item.py`, `gui/item_analysis.py`)

- Cabecera `decision_line` (`page_item.py:87-117`): "Sell at X each · 82% chance within 8 h ·
  post for 8 h" o "Wait: ..." ✅; línea de compra "Buy: up to N units at X or less pays Y net (a
  flip)." sólo si `flip_ok` ✅, si no "No flip now. Fair price 92c." ⚠️ (en Earthroot "fair price
  92c" con mercado a 44c refuerza el ancla).
- Tarjeta "Flip": si no hay flip → "No deal · fair value 92c · z -28.9" (`page_item.py:509-516`).
  Un z de −28,9 ("extremadamente barato") junto a "No deal" es contradictorio sin explicación ⚠️.
- Pestaña Analysis (`item_analysis.py:391-420`): tarjetas plan/profit/risk **se rellenan aunque
  esté bloqueado** (profit 40g, "return 236% · resell at 1s 45c", risk = CVaR + "Kelly") y debajo
  "No flip now: one seller holds most units; Not enough recent volume at the resale price: ..." ❌
  (ALERTA 3).
- Pestaña Sell (assistant, `page_item.py:267-318`, `:619-700`): "Sell within / Price per unit /
  Interval / Chance / Expected time / Listing / Net for all", simulador "Try a price" y curva
  ✅ muy buena para el analista. Falta: soporte reciente por precio ("sold in last 24 h at or
  above"), coste del jugador y break-even ❌. Cantidad por defecto 1 unidad, no lo que tienes ⚠️.

### 1.11 Today (`gui/page_home.py:22-57`, `:80-130`, `:225-245`)

- Tabla "What to do now": "Decision / Item / Units / Why / Price / Expected gold".
- "Expected gold" mezcla tres magnitudes distintas en una columna (`:121-122`): valor de
  liquidación del stock (Sell; **sin probabilidad**), EV de repost (Repost), beneficio neto
  esperado (Buy) ⚠️. Ordenar por esa columna compara peras con manzanas.
- Tarjeta "Made in 7 days" = **cash flow** (ventas − depósitos − **compras**, `:89-91`): el día que
  compras 4.302 Earthroot sale en rojo aunque no hayas perdido nada aún, y el día que las vendes
  sale en verde aunque pierdas. El tooltip lo dice; la etiqueta "Made" no ❌.
- Tarjeta "Worth selling" = valor teórico de holdings ⚠️.
- Flips: sólo `flip_ok` (`:236`) ✅ tras PR #148.

### 1.12 Watchlist y alertas (`gui/page_lists.py:461-478`, `gui/app.py:625-640`)

- Columnas sin tooltip: "Max price", "Min price", "Sells in 8 h", "vs usual"... En una lista de
  seguimiento orientada a comprar, "Max price" se lee como "lo máximo que pagar"; en realidad es
  "the most to ask so it most likely sells within 8 hours" (`fmt.py:77`) ⚠️.
- Notificación de flips en bandeja: "Earthroot: buy 4,302 up to 59c, profit 40g" sin precio de
  reventa, probabilidad, riesgo ni soporte; y **hacer clic en el aviso abre Watchlist**, no Flips
  (`gui/app.py:657`, `messageClicked` compartido) ⚠️. Ahora filtrado por `flip_ok` (`market.py:377-383`) ✅.

---

## 2. ¿Distingue la UI la naturaleza del dato?

| Naturaleza | Cómo aparece | ¿Distinguible? |
|---|---|---|
| Ventas propias confirmadas | buzón: My auctions history, My flips "Sold", Profit by item, "Gold made" | ✅ etiquetado "mailbox" en tooltips |
| Ventas inferidas del mercado | "Bought at resale", "Recent sales at", "Sales / hour", "Usual sale price"; Why not dice "inferred units" | ⚠️ sólo PR #148 usa la palabra "inferred"; "Usual sale price: median of genuine sales" (`page_myauctions.py:88`) llama "genuine" a ventas inferidas |
| Precios observados | "Lowest now", "Lowest of others", "Listed" | ✅ |
| Estimaciones | "Net profit", "Expected gold", "Worth", "Stock value" | ⚠️ "Expected" sólo en algunas; "Net profit" y "Worth" parecen hechos |
| Predicciones | "Sells in time", "Sells in 24 h", "Exit (h)", "When to sell" | ✅ en %/h |
| Simulaciones (paper) | "Paper trades" pestaña y tarjeta propias, diálogo explica (`page_portfolio.py:45-48`) | ✅ **preservar** |
| Beneficio realizado | My flips "Profit / loss", "Profit made", "Net" del historial | ✅ |
| Beneficio potencial | Flips "Net profit", picker "Expected profit", Between "Profit" | ⚠️ tres semánticas con nombres parecidos |
| Valoración teórica | "Holdings worth", "Not yet made", "Stock value", "If stock sells", Today "Worth selling" | ⚠️ sin aviso cuando el precio base no tiene soporte reciente |
| Datos insuficientes | "Not enough data", "C" en Confidence, `low_activity` | ⚠️ `low_activity` crudo |
| Datos obsoletos | `stale` (sólo flips), aviso de Today a 90 min, luz global | ❌ por recomendación de venta no hay nada |

Ejemplos concretos de confusión (todos con números Earthroot 19-12 de `recon-2449.json`):

1. Misma fila: **"Skip"** · "Net profit **40g 36s 74c**" · "Sells in time **90%**" · "Recent
   support **low_volume**" · "Bought at resale **0**". Tres columnas dicen "gran negocio", una dice
   "bloqueado" en código interno.
2. Pro "Bad case" = **+27g 75s**: la columna que la ayuda define como "what you lose when it
   goes wrong" muestra una ganancia, porque el escenario malo valora lo no vendido a
   `UNSOLD_VALUE × liquidation_value(price_24h_80=1s45)`.
3. Holdings: "Worth (after cut) ≈59g · Cost ≈15g 92s · Not yet made ≈+43g" sobre un stock que
   el mercado compraba a 44c (valor a precio reciente ≈4.302×44×0,95 ≈ 18g; estimación propia).
4. Today: "Made in 7 days" en rojo (−15g 92s de compra) mientras "Worth selling" sube ≈59g: el
   jugador ve "perdí 16 y tengo 59", ambas engañosas en sentidos opuestos.
5. Ficha: "No deal · fair value 92c · z -28.9" — "fair value" presentado como verdad cuando el
   doc 44 §3 demuestra que era "correct about the past and wrong about the present".

---

## 3. ¿Puede el jugador entender...?

| Pregunta | Respuesta actual | Evidencia |
|---|---|---|
| Qué recomienda | Sí en Flips/My auctions/Today (verbo + icono) | `widgets.py:42-54` |
| Por qué | Sólo en negativo ("Why not"); una fila "Buy" no tiene "Why" positivo (z, soporte, demanda) salvo en Pro | `page_lists.py:99` |
| Cuánto puede ganar | Sí, "Net profit" (EV, no rotulado como EV en la cabecera) | `:72` |
| Cuánto puede perder | **No en vista Simple**. "Bad case" es Pro y puede ser positivo; no hay "max loss if it doesn't sell" ni "loss if you dump at recent price" | `:85`, `flipping.py:325-328` |
| Capital necesario | "Cost" sí; depósitos de repost y exposición total abierta no | — |
| Cuánto tiempo bloqueado | "Exit (h)" Pro; en Earthroot = 24,0 (el horizonte, `flipping.py:324` usa `or float(HORIZON)`) — no informativo | `recon-2449.json` `flip_exit_h 24.0` |
| Evidencia | PR #148 añade "Bought at resale" ✅; no hay enlace "show the sales" | — |
| Qué tendría que cambiar | No se dice nunca ("would be a Buy if ≥4,266 units sold at ≥1s45 in 24 h" o "if price ≤ X") | — |

---

## 4. Propuesta de divulgación progresiva

Principio: **Nivel 1 cabe en la fila; Nivel 2 en un panel lateral/tooltip rico al seleccionar;
Nivel 3 en la ficha (pestaña Analysis) y Methodology.** Los números de los ejemplos son
**ficticios** salvo donde se indique.

### 4.1 Fila de flip (tabla Flips, vista Simple)

**Nivel 1 — decisión + acción** (columnas: Decision · Item · Buy · Pay at most · Resell at ·
Expected profit · Worst case · Evidence):

```
+ Buy   Linen Cloth   1,200   ≤ 18s   → 31s   +62g (EV)   −9g   ✓ 2,900 sold ≥31s (24 h)
– Skip  Earthroot     4,266   ≤ 57c   → 1s45  —           —     ✗ 0 sold ≥1s45 (24 h)
```
- En "Skip" el beneficio y la probabilidad **no se muestran** (o se muestran tachados/grises con
  "not valid"): la fila dice por qué no, no cuánto ganarías.
- Columna "Evidence" sustituye a "Recent support"+"Bought at resale": icono y frase corta.

**Nivel 2 — justificación + riesgos** (panel al seleccionar):

```
Why buy: listed 38% under recent sales. Last 24 h buyers took 2,900 at 31s or more
(lot: 1,200).
You need: 216g now + ~3g deposits. Back in: ~10 h (up to 24 h).
If it goes wrong: you keep ~400 units; selling them at the recent median (24s) loses ~9g.
Changes to Skip if: fewer than 1,200 sell at ≥31s in the next scans, or the cheapest
listing rises above 18s.
Confidence: B (approximate) · data 25 min old · 23 of 24 h scanned.
```

**Nivel 3 — datos y método** (ficha → Analysis / link "How is this computed?"):
fair value, z, half-life, curva de probabilidad por precio, escenarios CVaR, Kelly, FDR,
ventana de soporte, histograma de ventas inferidas por precio de las últimas 24-72 h, sección 8
de Methodology.

### 4.2 Fila de venta (Today / My auctions / Holdings)

**Nivel 1:**
```
$ Sell    Silk Cloth   200   at 1g 10s   ~186g in 8 h (82%)   you paid 0.80g → +52g
! Reprice Earthroot  4,302   at 46c      ~19g in 24 h          you paid 37c → +3g   was 1s46
```

**Nivel 2:**
```
Market now: last 24 h 14,506 bought, median 44c; 0 bought at 1s45 or more.
Your posts at 1s46: 3% chance in 24 h; each repost costs ~0.8g in deposits.
Options: 46c now (+3g realised) · 60c (40% in 24 h) · hold (no recent buyers above 70c).
Your cost: 37c/unit (15g 92s), bought 2 days ago.
```

**Nivel 3:** curva precio→probabilidad, ventas inferidas por franja, histórico del buzón del
jugador, parámetros (target 80 %, carry 1 %/día, salvage 85 %).

---

## 5. Caso de estudio obligatorio: Earthroot

### 5.a Experiencia previa (app 2.0.550, 18-12 19:17)

Lo que el jugador veía (reconstruido de código + `pit1917.json` + doc 44 §2; **no captura**):
- Today → tarjeta "Flips to buy: N · best ~40g net"; fila "+ Buy · Earthroot · 4,302 · resell at
  1s 46c · Price 59c · Expected gold ~40g" (`page_home.py:50-56`).
- Bandeja: "Auction Forever: flips — Earthroot: buy 4,302 up to 59c, profit 40g" (≥5g,
  `alerts.py:5`).
- Flips: "+ Buy · Buy units 4,302 · Pay at most 59c · Cost ~17g · Resell at 1s 46c · Sells in
  time 94% · Net profit ~40g" (Simple). Pro: "Bad case" positivo, "Signal (z) −13.8".
- Addon Buy tab: "BUY · Up to 4302 at most 59c each · Resale 1s 46c (app estimate): about 80c per
  unit after the cut" (`PBF/BuyUI.lua:233-238`; 146×0,95−59 ≈ 80c, estimación propia).
- Tras comprar: "Flip: resell at 1s 46c" en verde en la pestaña Sell del addon durante 14 días.
- **Nada** en la ruta mencionaba que la mediana de ventas del día era 66c y sólo 225 unidades
  (5 % del lote) se habían vendido a ≥1s46c.

### 5.b Experiencia actual tras PR #148 (verificado en código)

Mismo mercado (19-12 07:28: lote 4.266, ≤57c, 1s45c):
- **Por defecto Earthroot desaparece**: `flips_near = False` (`prefs.py:29`) y
  `opportunities()` filtra `flip_ok = 1` (`market.py:316`). Si no quedan flips: "No flip now.
  Tick "Show near misses" to see the items that fail one check, or lower the thresholds in
  Settings, Flipping." (`page_lists.py:123-124`). ⚠️ "lower the thresholds" invita a relajar
  justamente el control que salvó oro.
- Today: sin fila Buy; tarjeta "Flips to buy 0 · none pass every check now". Bandeja: sin aviso.
- Addon Buy tab: sin entrada automática (`broker_export.py:262-271`; e2e doc 44 §7) ✅.
- Con "Show near misses" marcado, fila atenuada:
  `– Skip | Earthroot | 4,266 | 57c | 17g 07s 29c | 1s 45c | 90% | 40g 36s 74c | low_volume | 0 |
  one seller holds most units; Not enough recent volume at the resale price: last 24 h, 0
  inferred units bought at 1s 45c or more, lot of 4,166 (14,842 bought in all, median 44c)`
  (Why not real de `e2e-after.json` para la ejecución de 6 ítems; lote 4.166 en esa ejecución).
- Ficha: cabecera "No flip now. Fair price 92c."; tarjeta "No deal · fair value 92c · z -28.9";
  Analysis con plan/beneficio/riesgo rellenos y "No flip now: ...".
- Clic derecho → "Add to the buy list..." sigue disponible y prerrellenado (ALERTA 2).
- **Si ya compraste**: My flips "Pending · Planned resale 1s 46c"; Holdings "Not yet made ≈+43g";
  Today "Sell · 1s 45c"; addon "Flip: resell at 1s 46c". Ningún aviso de que la tesis cayó
  (ALERTA 1).

Valoración: PR #148 **resuelve bien el punto de entrada automático** (el riesgo más grande) y su
texto de Why not es el mejor de la app: concreto, con unidades, mediana y lote. **Preservar**.
Pero (1) el bloqueo es invisible por defecto (el jugador no aprende nada), (2) la fila bloqueada
sigue vendiendo el beneficio, (3) el estado se muestra en código interno, (4) el lado posición/
venta queda intacto.

### 5.c Experiencia propuesta

**Flips, vista por defecto** — una franja sobre la tabla cuando hay bloqueos de soporte:
```
3 flips held back: their resale price has not sold recently (Earthroot, Briarthorn,
Mountain Silversage). [Show them]
```
**Nivel 1 (fila, con near misses):**
```
– Skip  Earthroot  4,266 ≤57c → 1s45   —   ✗ Not selling at 1s45: 0 of 4,266 in 24 h (median 44c)
```
(Beneficio/probabilidad ocultos o tachados; acción "Add to the buy list..." deshabilitada o con
confirmación.)

**Nivel 2 (panel):**
```
Held back: buyers paid a median of 44c in the last 24 h (14,506 units); none paid 1s45 or more.
The 1s45 target comes from sales of the last 14 days, before the price fell.
At recent prices this is not a flip: buy ≤57c, sell ~44c → loss after the cut.
Becomes a Buy again if ≥4,266 units sell at 1s45 or more within 24 h.
[Add to buy list anyway…] → confirmation: "Recent buyers did not pay 1s45. Add 4,266 at ≤57c
anyway? This entry will not update by itself." [Add anyway] [Cancel]
```
**Nivel 3:** histograma de ventas inferidas 72 h por precio, serie diaria VWAP (1s01 → 63c → 29c,
doc 44 §3), fair value y por qué el filtro la mantiene, enlace a Methodology §8.

**Posición (si ya compraste):** en Today, primera fila:
```
! Reprice  Earthroot  4,302 posted at 1s46   Market 44c (24 h), 0 sold ≥1s45
           You paid 37c. Repost at 46c → about +3g, or hold (deposit ~0.8g per repost).
```
y en el addon el texto verde "Flip: resell at 1s 46c" pasa a ámbar "Flip target 1s46 (bought
18 Dec) — recent sales 44c" cuando el app exporta que el objetivo no tiene soporte.

---

## 6. Huecos del flujo de trading

1. **Exposición** ❌: ni total abierto ("in flips now"), ni por ítem, ni por categoría (cuatro
   hierbas = un único riesgo correlacionado, doc 44 §5). Sólo "pending_cost" en la tarjeta de My
   flips (`page_lists.py:391-395`).
2. **Capital bloqueado** ⚠️: "Exit (h)" Pro y saturado al horizonte; nada de "capital × días".
3. **Stop-loss / guía de salida** ❌: no existe break-even, ni "cut loss" (grep sin resultados).
   `sellplan.py` modela el carry (`CARRY_RATE_DAY 0.01`) y un salvage al 85 % del suelo, pero no
   lo muestra como "exit plan".
4. **Envejecimiento de inventario** ❌: Holdings tiene "Seen" (última vez guardado), no "held
   since". My flips declara "unsold" a los 7 días (`FAIL_DAYS`) sin aviso previo.
5. **Vista de posición** ❌: compra (Purchases) → stock (Holdings) → posts (My auctions) →
   resultado (My flips) están en 4 páginas de 3 destinos distintos, sin un hilo común.
6. **Realizado vs no realizado** ⚠️: concepto correcto (Profit made / Not yet made / If stock
   sells) pero la parte no realizada se valora a un precio sin soporte y sin rotularse como
   "at 24 h model price".

Propuesta mínima: página "Positions" (o pestaña en Results) con una fila por compra abierta:
`Item · Bought (age) · Units left · Cost · Target · Market now (24 h median) · At market (P&L) ·
At target (P&L) · Status (On track / Target not selling / Aging)` y una acción "Reprice".

---

## 7. Posibles problemas económicos (no se arreglan aquí)

| # | Posible problema económico | Evidencia |
|---|---|---|
| E-1 | Fair value 30 d con filtro Hampel y Kalman lento sigue alto tras un crash (92c vs 29-44c) | doc 44 §3, §9 |
| E-2 | Modelo de supervivencia con término de precio débil (`b_price −1.05`) y demanda de 28 d: prob. ≈0,9 plana de 60c a 1s60c | doc 44 §3 |
| E-3 | Detector de régimen exige dos días marcados seguidos; no salta en caídas dentadas | doc 44 §4 |
| E-4 | CVaR valora lo no vendido con `UNSOLD_VALUE × liquidation_value(price_24h_80)` → "Bad case" puede ser **positivo** en un crash | `flipping.py:289-293`, `:318-326`; `recon-2449.json` `flip_cvar 277574` |
| E-5 | `flip_exit_h` cae al horizonte (`or float(HORIZON)`) → "Exit (h)" = 24 sin información | `flipping.py:324`; `recon-2449.json` |
| E-6 | Valor de holdings y de stock de My flips usan `price_24h_80` sin soporte reciente; `UNSOLD_VALUE` de My flips = 1,0 (no descuenta) | `portfolio.py:161-166`, `flipresults.py:53` |
| E-7 | `sell_floor`/`floor_price` (P25 14 d = 82c) puede impedir sugerir el precio real del mercado tras un crash ("Wait") | `analysis.py` (sell_floor), `PBF` NEVER_BELOW; [Hipótesis] |
| E-8 | Budget picker sin diversificación por defecto (`ITEM_SHARE 1.0`) y sesgado a pocos flips grandes (`FEW_ITEMS_LOSS 0.10`); riesgos correlacionados (hierbas) no se agregan | `flipbudget.py:41-45` |
| E-9 | Between AH "Profit" asume venta total al precio de 24 h, sin probabilidad ni tiempo | `market.py:358-364` |
| E-10 | `matrisk` "usual price" = mediana 14 d → tras un crash "Mats vs usual" invita a comprar | `matrisk.py:15-35`; [Hipótesis] |
| E-11 | Soporte reciente: sesgo retrospectivo (no ve el crash futuro; Silversage 18-12 13:25) y bloquea ilíquidos que luego sí venden (11/221) | doc 44 §7, §9 |
| E-12 | Coste del flip no incluye depósitos de repost en "Cost" (sí en profit); el capital necesario está infraestimado | `flipping.py:306-311` |

---

## 8. Hallazgos

### D-01 · P0 · Sin control de soporte reciente en venta/posición (Today, cola, addon, holdings, My auctions)
- **Evidencia** [Verificado en código]: `page_home.py:44-48` (precio = `price_24h_80`),
  `page_home.py:147-160` (cola con precio fijo), override del precio de cola en `PBF/UI.lua`
  `ApplySuggestion`, `PBF/Data.lua:336-360` + `Core.lua:67` (ancla 14 días), `myauctions.py:357-362`
  (Keep sólo por probabilidad del modelo), `portfolio.py:161-176`. Datos Earthroot:
  `recon-2449.json` (`price_24h_80 145`) vs `pit0728.json` (mediana 44c, 0 a ≥1s45). "Keep"
  concreto = [Hipótesis].
- **Impacto**: el jugador que ya cayó en Earthroot recibe refuerzo para mantener 1s45-1s46:
  depósitos perdidos, capital bloqueado, venta final peor. Repetible en cada crash.
- **Propuesta**: reutilizar `flipsupport.evaluate` para (a) el precio de las filas Sell de Today,
  (b) My auctions (nuevo veredicto "Not selling at this price" con mediana reciente), (c) Holdings
  ("Worth at recent prices"), (d) exportar al addon un flag `targetUnsupported` que pase el texto
  verde a ámbar y desactive el modo flip para ese ítem; (e) no fijar precio en la cola desde Today
  cuando falta soporte (dejar vacío = sugerencia del addon).
- **Esfuerzo** M · **Riesgo de regresión** medio (cambia lo que se exporta al addon; testear la
  ruta e2e como en doc 44 §7).

### D-02 · P0 · Entradas manuales/picker de la Buy list sin caducidad ni revalidación; "Add to the buy list..." en filas bloqueadas sin aviso
- **Evidencia** [Verificado en código]: `page_lists.py:342-351`, `page_portfolio.py:58-80`,
  `market.py:742-753`, `page_portfolio.py:193-198`, `broker_export.py:272-277`,
  `PBF/BuyUI.lua:233-238`, `page_lists.py:316-327`.
- **Impacto**: un clic convierte un flip bloqueado en orden de compra permanente con objetivo
  "app estimate"; entradas del picker sobreviven al crash.
- **Propuesta**: (1) confirmación con el motivo de bloqueo al añadir una fila Skip; (2) columna
  "Still a flip?" en Buy list (Yes / Held back: <reason> / No longer cheap) y en el addon un
  estado "HOLD — app no longer backs this resale"; (3) caducidad opcional de entradas con
  `resell` (p.ej. 24 h = el horizonte del flip) con texto "Expired: re-add from Flips".
  Cuestiono la decisión §12 del doc 44: mantener la entrada está bien; mantenerla **sin decir que
  ya no está respaldada** no.
- **Esfuerzo** S-M · **Riesgo** bajo (aditivo; no borra nada sin aviso).

### D-03 · P0 · Las filas bloqueadas muestran beneficio y probabilidad como si fueran válidos
- **Evidencia** [Verificado en código]: `page_lists.py:65-99`, `:329-335` (sólo gris),
  `item_analysis.py:400-412`; valores Earthroot `recon-2449.json`.
- **Impacto**: el número más visible contradice la decisión; incita a override (D-02).
- **Propuesta**: para `flip_ok = 0`, mostrar "—" en Net profit / Sells in time / Return (o
  tachado con tooltip "not valid: <reason>"); en Analysis, tarjeta "Flip" con "Held back" en
  lugar de "40g".
- **Esfuerzo** S · **Riesgo** bajo.

### D-04 · P1 · El downside no se ve en vista Simple, y cuando se ve puede ser positivo
- **Evidencia**: "Bad case" `pro=True` (`page_lists.py:85`); CVaR +27g en Earthroot
  (`recon-2449.json`); picker sin peor caso agregado (`page_lists.py:304-308`).
- **Impacto**: el jugador no puede responder "¿cuánto puedo perder?".
- **Propuesta**: columna Simple "If it fails" = coste − valor a mediana reciente de lo no vendido
  (independiente del modelo de 14-28 d; método a decidir por el equipo económico); en el picker
  "Worst case: −Xg"; copiar el patrón "Profit at 80 %" de Crafting (que funciona).
- **Esfuerzo** M · **Riesgo** medio (nueva métrica; marcar como estimación).

### D-05 · P1 · Estado "Recent support" en código interno y bloqueo invisible por defecto
- **Evidencia**: `page_lists.py:74-78` (valores crudos `low_volume`...; sin mapeo en
  `widgets.cell_text`); `prefs.py:29` (`flips_near False`); empty state que sugiere bajar umbrales
  (`page_lists.py:123-124`).
- **Impacto**: el jugador no se entera de que la app retuvo flips ni aprende del caso; si mira,
  lee jerga.
- **Propuesta**: textos "Selling at this price" / "Not selling at this price" / "Too few recent
  sales" / "Data too old"; franja "N flips held back..." con [Show them]; empty state sin "lower
  the thresholds".
- **Esfuerzo** S · **Riesgo** bajo.

### D-06 · P1 · No hay vista de posición ni coste base en el flujo de venta
- **Evidencia**: grep sin "cost basis/break-even" en `page_item.py`, `item_analysis.py`,
  `page_myauctions.py`; ciclo repartido en Purchases / Holdings / My auctions / My flips.
- **Impacto**: no se puede decidir "reprice vs hold vs cut loss"; capital bloqueado invisible.
- **Propuesta**: página/pestaña "Positions" (§6); columna "You paid" y "vs your cost" en My
  auctions y en la pestaña Sell de la ficha.
- **Esfuerzo** L · **Riesgo** medio (datos FIFO ya existen en `portfolio.py`).

### D-07 · P1 · Valoraciones teóricas presentadas como "worth"/"not yet made" sin calificativo
- **Evidencia**: `portfolio.py:161-176`, `flipresults.py:195-221`, `page_portfolio.py:101-129`,
  Today "Worth selling" (`page_home.py:88-90`).
- **Impacto**: P&L no realizado inflado (Earthroot ≈+43g teóricos frente a ≈+2g a precio
  reciente; estimación propia).
- **Propuesta**: rotular "at model price (24 h)"; añadir "at recent sales" y marcar en ámbar
  cuando difieren >X %.
- **Esfuerzo** S-M · **Riesgo** bajo.

### D-08 · P2 · "Made in 7 days" es cash flow, no beneficio
- **Evidencia**: `page_home.py:93-94`, `:230-235`.
- **Impacto**: comprar parece perder y vender parece ganar; mala señal en días de flips.
- **Propuesta**: renombrar "Cash flow, 7 days" o mostrar "Profit made, 7 days" (FIFO realizado,
  ya calculado en Portfolio) con cash flow como subtítulo.
- **Esfuerzo** S · **Riesgo** bajo.

### D-09 · P2 · "Expected gold" / "Profit" / "Net profit" con semánticas distintas según pantalla
- **Evidencia**: Today columna mixta (`page_home.py:121-122`, `:44-56`); Between "Profit" sin
  probabilidad (`market.py:362-364`); Flips "Net profit" = EV (`flipping.py:310-311`).
- **Propuesta**: glosario único: "Expected profit (EV)", "Profit if all sell", "Value at model
  price", "Realised"; Today separado en bloques Sell/Repost/Buy o columna con unidad explícita.
- **Esfuerzo** S · **Riesgo** bajo.

### D-10 · P2 · "Why not" mezcla jerga y razones no bloqueantes; "Buy" con "Why not" no vacío
- **Evidencia**: `flipping.py:357-383`, `:457`; `e2e-after.json` ("one seller holds most units;
  Not enough...").
- **Propuesta**: separar "Blocked by" (bloqueantes) y "Note" (penalizaciones); reescribir
  "only −2.7 sd under fair value" → "Not cheap enough (needs 3× the usual swing below fair
  value)"; "could be chance (false discovery rate)" → "Could be a fluke among many items".
- **Esfuerzo** S · **Riesgo** bajo.

### D-11 · P2 · Falta "qué tendría que cambiar" y "evidencia" positiva en filas Buy
- **Evidencia**: no hay texto "Why buy"; "Recent sales at" es Pro (`page_lists.py:82`).
- **Propuesta**: Nivel 2 de §4.1 ("Changes to Skip if...").
- **Esfuerzo** M · **Riesgo** bajo.

### D-12 · P2 · Buy list de la app ≠ Buy tab del addon
- **Evidencia**: `market.py:502-518` sólo `my_shopping`; `broker_export.py:254-285` añade flips
  y crafting.
- **Propuesta**: mostrar todas las fuentes con columna "From" (Flips auto / You / Crafting) y
  estado de validez.
- **Esfuerzo** S-M · **Riesgo** bajo.

### D-13 · P2 · Budget picker sin diversificación ni riesgo agregado visibles
- **Evidencia**: `flipbudget.py:41-45`, `page_lists.py:304-308`.
- **Propuesta**: mostrar "Largest single flip: X% of budget" y "Worst case"; considerar default
  `ITEM_SHARE` < 1 (decisión económica, E-8).
- **Esfuerzo** S · **Riesgo** bajo (UI) / medio (default).

### D-14 · P2 · Precios congelados en la Sell queue sin edad ni comparación con el mercado
- **Evidencia**: `page_sellqueue.py:28-31`; override en addon.
- **Propuesta**: columna "Now suggests" y aviso si difiere >X % o tiene >24 h.
- **Esfuerzo** S · **Riesgo** bajo.

### D-15 · P3 · Watchlist: "Max price"/"Min price" sin tooltip y ambiguos en contexto de compra
- **Evidencia**: `page_lists.py:464-473` sin `tip`; significado en `fmt.py:77-79`.
- **Propuesta**: "Sell-in-8 h price", "Floor (P25 of sales)" + tooltips de `fmt.KPI_FIELDS`.
- **Esfuerzo** S · **Riesgo** bajo.

### D-16 · P3 · Notificación de flips: sin reventa/riesgo y el clic abre Watchlist
- **Evidencia**: `gui/app.py:627-633`, `:657`.
- **Propuesta**: "Earthroot: buy ≤59c → resell 1s46 · +40g expected (90%)"; clic → Buy, Flips.
- **Esfuerzo** S · **Riesgo** bajo.

### D-17 · P3 · Crafting y Shuffle sin modo Simple; Shuffle sin Confidence
- **Evidencia**: 0 columnas `pro=True` en `page_crafting.py`/`page_shuffle.py`.
- **Propuesta**: Simple = Recipe · Profit · Profit at 80 % · Chance · Sells in (days) · Best use.
- **Esfuerzo** S · **Riesgo** bajo.

### D-18 · P3 · Ficha: "No deal · fair value 92c · z −28.9" contradictorio
- **Evidencia**: `page_item.py:509-516`, `:114-115`.
- **Propuesta**: si bloqueado por soporte: "Held back · recent sales 44c"; z sólo en Pro.
- **Esfuerzo** S · **Riesgo** bajo.

---

## 9. Lo que funciona y hay que preservar

- Texto de "Why not" de PR #148: concreto (ventana, unidades inferidas, lote, mediana) y honesto
  ("inferred") — `flipsupport.py:76-92`.
- Separación realizado / stock / "if stock sells" en My flips y la tarjeta "Money won / lost"
  sólo con flips cerrados (`page_lists.py:145-173`).
- Paper trades como concepto separado y explicado (`page_portfolio.py:45-48`).
- Columna Decision con verbo + icono, mismos verbos que el addon (`widgets.py:40-54`).
- "Profit at 80 %" y "Chance of profit" en Crafting/Shuffle: el mejor patrón de downside de la app.
- Frases "why" de My auctions con números (`myauctions.py:357-381`) y el detalle Gross/AH cut/
  Deposit/Deposit lost/Net del historial de posts.
- Tooltip honesto del coste parcial en el picker (`page_lists.py:244-245`).

---

## 10. Notas para memoria (para la sesión principal)

Nada nuevo sobre el usuario. Datos de proyecto aprendidos en el repo (no de memoria): PR #148
está fusionado en `e010d83`, aunque `docs/audit/44_FLIP_RECENT_SUPPORT.md` aún dice "not merged".
