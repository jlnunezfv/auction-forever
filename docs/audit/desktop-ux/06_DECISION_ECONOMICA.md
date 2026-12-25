# 06. Decisión económica: cómo presenta la app sus recomendaciones

**Estado:** propuesta del 20-12-2026. Auditoría sobre `main` `e010d83` (app 2.0.572, PR #148 fusionado). No hay cambios de código.
**Fuente principal:** [especialistas/D_ECON.md](especialistas/D_ECON.md) §1–6 y §8. Complementos: C §2.2–2.5, el backlog [14_BACKLOG_UX.md](14_BACKLOG_UX.md) y el informe de integridad [45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md).

**Etiquetas:** [Código] verificado leyendo el código (con `fichero:línea`; rutas `gui/x.py` = `downloader/auction_forever/gui/x.py`, `PBF/` = `addon/PriceBrokerForever/`). [Captura] visto en una captura real de `main` con **base de datos ficticia**. [Especialista X] tomado del informe del especialista, que a su vez cita el código. [Datos] cifras reales del caso Earthroot (doc 44 y §9 del informe 45). [Hipótesis] inferencia no observada.

> Este documento trata de **cómo se presenta** una decisión económica. Los problemas de integridad de la cola, la lista de compra y la sincronización (precio de cola que tapa el Wait, compras que reaparecen, quitar sin reenviar) están en el [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) y no se repiten aquí.

---

## 1. Resumen

1. La app dice bien **qué** recomienda (verbo + icono en Flips, My auctions y Today) y PR #148 escribe el mejor "por qué no" de la app. [Especialista D §1.1, §5.b]
2. No dice **cuánto puedes perder**: el peor caso ("Bad case") es una columna Pro oculta y, en Earthroot, salió **positivo** (+27g 75s). [Especialista D §3; Datos `recon-2449.json`]
3. La interfaz **no distingue la naturaleza del dato**: "Net profit" (esperanza matemática), "Worth" (valor teórico) y "Profit / loss" (dinero real) se pintan igual. [Especialista D §2]
4. Una fila bloqueada sigue mostrando su beneficio como la cifra más grande de la fila. [Especialista D ALERTA 3; UX-004]
5. Tras PR #148 la **entrada** de Earthroot está bloqueada, pero la **posición** (las 4.302 unidades que ya tienes) no tiene ninguna señal: el lado de venta sigue anclado a 1s 45c–1s 46c. [Especialista D ALERTA 1; UX-005]

---

## 2. Recomendaciones, pantalla a pantalla

| Pantalla | Qué recomienda y cómo | Lo que funciona | Lo que falla | Backlog |
|---|---|---|---|---|
| Buy › Flips | "Buy"/"Skip" + Pay at most, Resell at, Buy units, Net profit, Sells in time, Why not (`gui/page_lists.py:60-100`) [Código] | Verbo + icono; orden `flip_ok DESC` primero | Net profit es una esperanza sin rotular; Return, Confidence, Exit y Bad case son Pro; "Recent support" pinta `low_volume` en crudo [Especialista D §1.1]; "Sells in time 100%" [Captura [buy_flips](capturas/actual/1920-oscuro/buy_flips.webp)] | UX-004, UX-020, UX-025, UX-039 |
| Budget picker | N flips, Cost, Expected profit (+x %), Budget left (`page_lists.py:304-308`) [Código] | "Expected" bien usado; Return/Exit/Confidence visibles | Sin peor caso agregado; un flip puede llevarse el 100 % (`ITEM_SHARE = 1.0`) [Especialista D §1.2] | UX-036, ECO-05 |
| Between AH | "Profit" = (net − buy) × unidades (`market.py:362-364`) [Código] | Columnas claras | Misma palabra "Profit" con otra semántica (venta total, sin probabilidad) [Especialista D §1.3] | UX-041 |
| Results › My flips | Profit / loss real, Stock value, If stock sells (`page_lists.py:128-175`) [Código] | **La mejor separación realizado / estimado de la app. Conservar.** | Stock valorado a `price_24h_80` sin aviso [Especialista D §1.4] | UX-005, UX-023 |
| Buy › Buy list | Most to pay, Units, Resell at… (`page_portfolio.py:157-224`) [Código] | — | Solo entradas manuales; no dice si sigue siendo un flip válido [Especialista D §1.5] | UX-002, UX-003 |
| Crafting / Shuffle | Profit, **Profit at 80 %**, Chance of profit [Código `page_crafting.py:135-206`] | **Único downside legible en vista normal. Copiarlo a Flips.** | 25 columnas sin vista Simple [Captura [buy_crafting](capturas/actual/1920-oscuro/buy_crafting.webp)] | UX-037 |
| Sell › My auctions | Keep / Repost lower / Wait… + frase "why" con números (`myauctions.py:300-381`) [Código] | Frases concretas | Sin coste de compra ni break-even; "Expected gold" junto a "Gold made, 7 days" sin distinción visual [Especialista D §1.7] | UX-019 |
| Sell › In your bags | 24 h price, Worth (after cut), Cost, Not yet made | Concepto de no realizado correcto | "Not yet made 14g 49s" en **verde**, junto a "Profit made" y "Cash flow" [Captura [sell_bags](capturas/actual/1920-oscuro/sell_bags.webp)] | UX-023, UX-010 |
| Sell › Sell queue | Price / unit congelado, Added | — | Precio sin edad ni comparación (ver informe 45, hallazgo A) | UX-001 |
| Ficha de ítem | Línea de decisión + pestañas Sell/Analysis | Asistente de venta muy completo | Se contradice: cabecera verde "Sell at 37c each · 63% chance within 8 h · post for 2 h" y tabla "wait: needs 37c, under the min price"; "Try a price" 1s 47c con 0 %; cantidad "1 units" [Captura [item_earthroot_0_sell](capturas/actual/1920-oscuro/item_earthroot_0_sell.webp)] | UX-021 |
| Today | Decision / Item / Units / Why / Price / Expected gold | Una sola tabla de acciones | "Expected gold" mezcla valor de stock (Sell), EV de repost y beneficio de flip; botón primario "Add the Sell rows to the sell queue"; "Made in 7 days" es cash flow [Captura [today_today](capturas/actual/1920-oscuro/today_today.webp); Especialista D §1.11] | UX-001, UX-011 |
| Notificación de flips | "Earthroot: buy 4,302 up to 59c, profit 40g" | — | Sin reventa, confianza ni riesgo; el clic abre Watchlist (`gui/app.py:656`) [Código] | UX-012 |

---

## 3. ¿Distingue la interfaz la naturaleza del dato?

### 3.1 Cuatro naturalezas y cómo deberían verse

| Naturaleza | Definición para el jugador | Ejemplos actuales | Hoy | Marca propuesta |
|---|---|---|---|---|
| **Observed** | Lo has visto o te ha pasado: listados actuales, tu buzón, tus compras | "Lowest now", "Gold made", "Profit / loss" de My flips | ✅ casi siempre | Sin marca; texto normal. Fuente en tooltip ("from your mailbox") |
| **Estimated** | Contado a partir de escaneos, no visto directamente (ventas inferidas) | "Bought at resale", "Recent sales at", "Usual sale price" | ⚠️ solo PR #148 dice "inferred"; My auctions llama "genuine sales" a ventas inferidas (`page_myauctions.py:88`) | Sufijo de cabecera "(est.)" o palabra "about"; tooltip "counted from scans, not seen directly" |
| **Model** | Lo que calcula el modelo: probabilidades, beneficio esperado, precio recomendado | "Net profit", "Sells in time", "Exit (h)", "Expected gold" | ⚠️ "Expected" solo en algunas | Cabecera con "Expected" o "Chance"; valor precedido de "~" en la ficha (C §5.5) |
| **Theoretical** | Valor si todo saliera según un precio de referencia; no es oro | "Worth", "Holdings worth", "Not yet made", "Stock value", "Worth selling" | ❌ se leen como dinero seguro | **"Paper value"** en `--text-muted`, nunca en verde, con "at <price> (<source>)" |

La regla de redacción: **solo lo observado puede ir en verde o rojo como dinero ganado o perdido.** Lo estimado y lo modelado llevan una palabra que lo diga; lo teórico se llama siempre *Paper value*. [Hipótesis de diseño; coherente con C §5.1 y D §2]

### 3.2 Confusiones concretas (cifras reales de Earthroot, 19-12 07:28)

1. Una misma fila dice "Skip", pero también "Net profit 40g 36s 74c", "Sells in time 90%" y "Recent support `low_volume`" con "Bought at resale 0". Tres columnas dicen "gran negocio" y una dice "bloqueado" en código interno. [Especialista D §2; Datos `recon-2449.json`]
2. "Bad case" (Pro) = **+27g 75s**: la columna que se define como "lo que pierdes si sale mal" muestra una ganancia (ECO-01). [Especialista D §2]
3. Holdings: "Worth ≈59g · Cost ≈15g 92s · Not yet made ≈+43g" sobre un stock que el mercado pagaba a una mediana de 44c (≈18g a ese precio; estimación del especialista D). [Especialista D §2, D-07]
4. Today: "Made in 7 days" en rojo por la compra mientras "Worth selling" sube: "perdí 16 y tengo 59", ambas engañosas. [Especialista D §2]
5. Ficha: "No deal · fair value 92c · z −28.9": el "fair value" se presenta como verdad cuando el mercado ya estaba en 44c. [Especialista D §1.10, D-18]

---

## 4. Divulgación progresiva (L1 fila · L2 panel · L3 ficha y método)

Principio: **L1** cabe en la fila y responde "¿qué hago?"; **L2** es el panel de detalle a la derecha (alternativa B) y responde "¿por qué, cuánto necesito, cuánto puedo perder, qué lo cambiaría?"; **L3** es la ficha (pestaña Analysis) y Help › Formulas & methodology. Los números de 4.1 y 4.2 son **ficticios**; los de Earthroot (4.3 y §5) son reales.

### 4.1 Flip recomendado

**L1 (Buy › Flips, vista Simple):** columnas `Decision · Item · Conf. · Pay at most · Resell at · Units · Gain after cut · Worst case · Evidence`.

```
BUY   Linen Cloth   A   ≤ 18s   → 31s   1,200   +62g (expected)   −9g   ✓ 2,900 sold ≥ 31s in 24 h
```

**L2 (panel):**
```
Why buy: listed 38 % under recent sales. In the last 24 h buyers took 2,900 at 31s or more (your lot: 1,200).
You need: 216g now, plus about 3g in deposits. Back in: about 10 h (up to 24 h).
If it goes wrong: you keep about 400 units; selling them at the recent median (24s) loses about 9g.
Changes to Skip if: fewer than 1,200 sell at 31s or more, or the cheapest listing rises above 18s.
Confidence: B (approximate) · data 25 min old · re-checked at every export to the addon.
[Add to shopping list]   [Open item sheet ›]
```

**L3 (ficha › Analysis, "How is this computed?"):** fair value, z, half-life, curva precio → probabilidad, escenarios del peor caso, Kelly, FDR, ventana de soporte reciente e histograma de ventas inferidas por precio de 24–72 h, con enlace a Methodology §8. Todo esto ya existe en Pro o en Analysis; L3 lo **ordena**, no lo inventa. [Especialista D §4.1]

### 4.2 Venta o posición

**L1 (Today, My auctions, Inventory):**
```
SELL      Silk Cloth   200   at 1g 10s   ~186g in 8 h (82 %)   You paid 80s → +52g
```
**L2:**
```
Market now: in the last 24 h 1,900 sold, median 1g 08s; 640 sold at 1g 10s or more.
Your cost: 80s / unit (160g), bought 2 days ago. Break-even after cut: 85s.
Options: 1g 10s (82 % in 8 h) · 1g 04s (95 % in 8 h) · hold (no cost while in your mail).
```
**L3:** curva precio → probabilidad, ventas inferidas por franja, historial de tu buzón y parámetros (objetivo 80 %, coste de espera, salvage). [Especialista D §4.2]

### 4.3 Flip bloqueado (fila Skip, "Held back")

**L1:** el beneficio y la probabilidad **no se muestran** ("— not shown", tooltip "Not valid: <reason>"); la última columna dice el motivo en una frase.
```
SKIP   Earthroot   B   ≤ 57c   → 1s 45c   4,266   — not shown   ✕ Not selling at 1s 45c: 0 of 4,266 in 24 h (median 44c)
```
**L2:** ver §5.c. **L3:** histograma de ventas y serie diaria del precio.

### 4.4 Reglas de redacción

- Cada cifra de dinero dice si es **por unidad** o **del lote** cuando no es evidente ("/ unit", "(lot)"). [C §2.3]
- "Gain after cut" es siempre **ganancia** (después de corte y depósitos); "Value" es siempre **valor**. Nunca se ordenan juntas. [UX-011]
- Probabilidades con tope "> 99 %" / "< 1 %". [UX-039]
- Toda fila Skip, Wait o Held back lleva **la condición que la cambiaría** en L2 ("Becomes a Buy again if…"). [UX-040]
- El estado vacío de Flips no sugiere "lower the thresholds" (`page_lists.py:123-124`): propone "Show held back". [UX-025]

---

## 5. Caso obligatorio: Earthroot

**Cifras reales** [Datos: doc 44 §2 y §3, informe 45 §9.1 y §9.4]: el 18-12 el jugador compró **4.302 Earthroot a 37c de media (15g 91s 74c)** desde la lista automática de flips (**grado B**). Las publicó a **1s 46c, 2 h**, en el modo *flip price* del addon (códigos `USER_MODE, FLIP_RESALE`, unos 11 posts), no desde la Sell queue. **No se ha vendido nada**, se han perdido **86s 04c en depósitos** y las unidades **siguen en su poder**. Tras PR #148 la recomendación queda bloqueada como `low_volume` en las tres ejecuciones reconstruidas.

> Las capturas de Earthroot de [capturas/actual/](capturas/actual/) usan la base **ficticia**: sirven para ver la interfaz (y sus contradicciones), no para las cifras reales.

### 5.a Antes: app 2.0.550, 18-12 19:17 (reconstruido de código y datos, sin captura)

| Superficie | Lo que veía el jugador |
|---|---|
| Today | Fila "+ Buy · Earthroot · 4,302 · resell at 1s 46c · Price 59c · Expected gold ~40g" (`page_home.py:50-56`) [Especialista D §5.a] |
| Bandeja | "Auction Forever: flips — Earthroot: buy 4,302 up to 59c, profit 40g"; el clic abría Watchlist [Código `gui/app.py:626-656`] |
| Buy › Flips (Simple) | "+ Buy · 4,302 · Pay at most 59c · Resell at 1s 46c · Sells in time 94% · Net profit ~40g". Pro: "Bad case" positivo [Especialista D §5.a] |
| Addon, Buy tab | "BUY · Up to 4302 at most 59c each · Resale 1s 46c (app estimate): about 80c per unit after the cut" (`PBF/BuyUI.lua:233-238`) [Código] |
| Addon, Sell tab tras comprar | "Flip: resell at 1s 46c" en verde durante 14 días (`PBF/Data.lua:336-360`, `Core.lua:67`) [Código] |
| Lo que **ninguna** pantalla decía | Que la mediana de las últimas 24 h era **66c** y que solo **225** unidades (5 % del lote) se habían vendido a ≥1s 46c [Datos `pit1917.json`] |

Diagnóstico de presentación: todas las superficies empujaban en la misma dirección, con la cifra de beneficio como protagonista y sin ninguna evidencia de liquidez visible.

### 5.b Ahora: app 2.0.572, tras PR #148 (verificado en código)

| Superficie | Lo que ve el jugador | Valoración |
|---|---|---|
| Buy › Flips por defecto | Earthroot **desaparece** (`flips_near = False`, `prefs.py:29`). Si no queda ninguno: "No flip now. Tick "Show near misses"… or lower the thresholds in Settings, Flipping." | ✅ entrada bloqueada; ⚠️ el jugador no aprende nada y se le invita a relajar el control |
| Today, bandeja, Buy tab del addon | Sin fila Buy, sin aviso, sin entrada automática | ✅ |
| Flips con "Show near misses" | Fila gris: `– Skip · Earthroot · 4,266 · 57c · 17g 07s 29c · 1s 45c · 90% · 40g 36s 74c · low_volume · 0 · one seller holds most units; Not enough recent volume at the resale price: last 24 h, 0 inferred units bought at 1s 45c or more…` [Especialista D §5.b] | ✅ texto de Why not excelente; ❌ beneficio y 90 % siguen visibles; ❌ código `low_volume` |
| Ficha | "No flip now. Fair price 92c."; tarjeta "No deal · fair value 92c · z −28.9"; Analysis con beneficio 40g relleno | ❌ contradictorio |
| Menú de la fila Skip | "Add to the buy list..." disponible y prerrellenado, sin aviso [Código `page_lists.py:342-351`] | ❌ (UX-003) |
| **Posición ya comprada** | My flips "Pending · Planned resale 1s 46c"; Holdings "Not yet made ≈+43g"; Today "Sell · 1s 45c"; addon "Flip: resell at 1s 46c" en verde | ❌ **nada avisa de que la tesis cayó** (UX-005, ECO-02) |

### 5.c Propuesto (alternativa B)

**1. Buy › Flips, vista por defecto.** Franja sobre la tabla, sin ocultar el bloqueo:
```
[i] 3 flips held back: their resale price has not sold recently (Earthroot, Briarthorn, Mountain Silversage). [Show held back]
```

**2. Held back (L1 + L2).** Maqueta: [B · Blocked flip](maquetas/png/B_blocked.webp) (`prototipo.html#B_blocked`).
```
SKIP  Earthroot  B   Not enough recent volume at the resale price
[X] Blocked by the recent-support check (since app 2.0.572). Not prepared for the addon. [Add anyway…] = your manual exception, keeps this reason.
Resell target      1s 46c (highest 10 % of sales, last 14 days)
Sold ≥ 1s 46c      0 units in 24 h (needs 4,266)
Median sale, 24 h  44c
What would change this: at least 4,266 units sold at 1s 46c or more within 24 h,
or a lower resale target that still pays.
Your exposure: you hold 4,302 Earthroot bought at 37c (15g 91s 74c). See Sell › Positions.
[Add to shopping list] (disabled)   [Open item sheet (L3) ›]
```
Si el jugador quiere añadirlo igualmente (menú contextual), un diálogo con el motivo:
`Recent buyers did not pay 1s 45c. Add 4,266 at 57c or less anyway? In the game this entry will show "The app no longer recommends this flip".` → **[Add anyway]** **[Cancel]**. (Texto del juego tomado del informe 45 §6.4.)

**3. La posición: Sell › Positions.** Maqueta: [B · Positions](maquetas/png/B_positions.webp) (`#B_positions`). La fila de Earthroot con datos reales sería:
```
Earthroot   Bought ✓ → Posted ~11× at 1s 46c, none sold → Sold –
Units 4,302 · Cost 15g 91s 74c (37c) · Deposits lost 86s 04c · Target 1s 46c
Target status: ✕ no sales at target (0 ≥ 1s 45c in 24 h, median 44c) · Age 2 d
Break-even: 39c after cut (42c including the deposits already lost)
```
Break-even calculado aquí: 15g 91s 74c ÷ (4.302 × 0,95) ≈ 39c; con los 86s 04c de depósitos ≈ 42c [Hipótesis: cálculo propio; la app debe calcularlo con su FIFO]. El panel "what to do" de la maqueta no decide por el jugador: lista opciones (guardarlo en el correo sin coste, publicar a precio en vivo, esperar) con su efecto. Si se vendiera todo a la mediana de 44c quedarían unos +1g 20s tras depósitos; al VWAP de 29c del 19-12, unos −4g 93s [Hipótesis: cálculo propio, solo para dimensionar el rango; el mercado ha seguido moviéndose].

**4. Ficha de ítem.** Maqueta: [B · Item sheet](maquetas/png/B_item.webp) (`#B_item`). Una sola línea de decisión que manda sobre todas las pestañas:
```
WAIT  Price falling for 3 days and your target (1s 46c) has no recent sales.   [Add to sell queue (live price)]
Cheapest now · Usual (30 d) 92c · Median sale 24 h 44c · You hold 4,302 @ 37c
```
y el gráfico con la línea discontinua "target 1s 46c (no sales)". La tabla Sell dice por fila "below your cost after deposit" / "break-even" / "+2c / unit", en lugar de "wait: needs 37c, under the min price".

**5. Today.** El problema sube a **Fix now**: `[!] Earthroot: 4,302 held, target 1s 46c not selling  [Decide]` ([B · Today](maquetas/png/B_main.webp)).

**6. Addon.** El verde "Flip: resell at 1s 46c" pasa a ámbar: `Flip target 1s 46c (bought 18 Dec) — recent sales 44c`. Requiere que la app exporte un indicador de objetivo sin soporte (D-01; decisión ECO-02 para el lado de venta).

---

## 6. Huecos del flujo de trading que afectan a la decisión

| Hueco | Hoy | Propuesta | Backlog |
|---|---|---|---|
| Exposición total | Solo "1 pending (15g 91s in play)" en My flips [Especialista D §1.4] | "Capital at work" en Results › Overview y Positions | UX-019 |
| Capital bloqueado y tiempo | "Exit (h)" Pro y saturado a 24 | Columna "Age" y "Stuck > 3 d" | UX-019 |
| Coste base en venta | No existe en My auctions ni en la ficha | "You paid" y "vs your cost" | UX-019, UX-021 |
| Guía de salida | No hay break-even ni "cut loss" | Break-even y opciones en L2 de posición | UX-019 |
| Peor caso | Pro, puede ser positivo | "Worst case" en Simple; patrón "Profit at 80 %" | UX-004, ECO-01 |
| Riesgo correlacionado | Cuatro hierbas = un riesgo, no se agrega | "Largest single item: X % of budget" en el picker | UX-036, ECO-05 |

Los problemas de procedencia, caducidad y sincronización de las listas (seis edades, modos Live/Minimum/Manual, revisiones) están en el [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §5–8 y en [09_APP_ADDONS.md](09_APP_ADDONS.md).

---

## 7. Qué conservar

- El texto de Why not de PR #148 (ventana, unidades inferidas, lote, mediana) (`flipsupport.py:76-92`). [Especialista D §9]
- La separación realizado / stock / "if stock sells" de My flips y la tarjeta "Money won / lost" solo con flips cerrados.
- Paper trades como concepto separado.
- "Profit at 80 %" y "Chance of profit" de Crafting/Shuffle.
- Las frases "why" con números de My auctions y el desglose Gross / AH cut / Deposit / Deposit lost / Net.

## 8. Trazabilidad

| Tema de este documento | Hallazgos de origen | Backlog |
|---|---|---|
| Filas bloqueadas con beneficio | D-03, D-04, C-01 | UX-004 |
| Posición sin control de soporte | D-01, D-07 | UX-005, ECO-02 |
| Buy list sin revalidación | D-02, D-12 | UX-002, UX-003 |
| Naturaleza del dato y vocabulario | D-07, D-08, D-09, C-05 | UX-011, UX-023, UX-041 |
| Divulgación L2 ("qué lo cambiaría") | D-11 | UX-040 |
| Estado `low_volume` y near misses ocultos | D-05, C-15 | UX-025 |
| Ficha contradictoria | D-18, B-04, B-05 | UX-021 |
| Positions y capital | D-06, A-14, B-15, B-16 | UX-019 |
