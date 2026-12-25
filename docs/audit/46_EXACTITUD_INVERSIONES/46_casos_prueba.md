# 46 — Casos de prueba de aceptación (seguimiento de inversiones)

Complemento de `46_EXACTITUD_INVERSIONES.md`. Son las pruebas mínimas que deben pasar **antes** de
autorizar Positions. Cada prueba se ejecuta:

- contra el motor de lotes (`lots.allocate` o equivalente);
- contra las funciones que alimentan cada pantalla: `portfolio.load`, `flipresults.load`, la
  tarjeta de Home y Positions.

Así se garantiza que todas leen el mismo libro.

## Convenciones

- Región `eu`. Mercados `pve_horde` (H, corte 5 %), `pve_alliance` (A, corte 5 %) y `neutral`
  (N, corte 15 %). Objeto 10 ("Ore"). Personajes `Me`, `Alt` (Horda) y `Ally` (Alianza).
- `t0` = una hora fija; `h` = 3.600 s; `d` = 86.400 s. Importes en cobre (c).
- `buy(char, mkt, t, qty, unit, sfx='', intent=None)` = lote `bought_broker`.
- `post(char, mkt, t, qty, unit, dur_h, deposit)` = publicación.
- `sold(char, t, qty, gross, cut)`, `expired(char, t, qty)` = correos (sin depósito).
- `snap(char, t, {item_key: n})` = foto de inventario.
- Tipos de cada salida esperada:
  - **R** = realizado;
  - **C** = a coste;
  - **E** = estimación (debe llevar la etiqueta "estimate");
  - **U** = desconocido (no es 0).

---

### T01 `test_suffix_sale_consumes_only_same_suffix_lot`

**Entrada:**

- `buy(Me,H,t0,1,500000,'Eagle')` y `buy(Me,H,t0,1,400000,'Bear')`;
- `post(Me,H,t0+1h,1,650000,'Eagle',24,1000)`;
- `sold(Me,t0+3h,1,gross=650000,cut=32500,'Eagle')`.

**Esperado:**

- La venta se asigna al lote "Eagle" con confianza `exact`. Realised profit R = 617.500 − 500.000
  = **117.500**.
- El lote "Bear" queda abierto con 1 ud y 400.000 de capital pendiente (C). El lote "Eagle" queda
  cerrado.
- La venta no se asigna nunca a la clave `''`.

*(Hoy: Portfolio da `cost None`, realised 0 y el lote "Eagle" abierto. Es ECO-04, ejemplo A.)*

### T02 `test_suffix_conflict_is_unattributed`

**Entrada:** como T01, pero el correo dice "Eagle" y la subasta API enlazada dice "Bear".

**Esperado:** la venta es `unattributed` con el motivo `suffix_conflict`. Proceeds 617.500 sin
atribuir. Realised profit **sin cambios** (0 de esta venta).

### T03 `test_market_isolation`

**Entrada:**

- `buy(Me,H,t0,100,1000)`;
- `post(Ally,A,t0+1h,100,3000,…)` y `sold(Ally,t0+2h,100,gross=300000,cut=15000)`;
- `snap(Ally,t0,{10:100})` (existencias previas de Alianza).

**Esperado:**

- La venta de A no consume el lote de H. Las 100 vendidas son `opening_balance`: realised **U**,
  Proceeds (cost unknown) 285.000.
- El lote de H sigue con 100 uds abiertas y 100.000 de capital pendiente (C).

### T04 `test_unknown_cost_is_never_zero`

**Entrada:**

- `snap(Me,t0−1d,{10:90})`;
- `buy(Me,H,t0,10,1000)`;
- `post(Me,H,t0+1h,100,950,24,…)` y `sold(Me,t0+2h,100,gross=95000,cut=4750)`.

**Esperado:**

- Ninguna parte de la venta cuenta como realised profit con coste 0.
- Toda la venta es `mixed`: las 100 candidatas incluyen 90 de coste desconocido. Realised profit R
  de esta venta = **0 uds atribuidas**.
- "Cannot attribute this sale with certainty", con un rango **E** de beneficio de las 10 compradas
  entre (902,5 − 1.000) × 10 = **−975** y "sin vender aún" (si las 10 no estaban entre las
  vendidas).
- Proceeds (cost unknown) 90.250 como **U**.
- Prohibido: "Profit" = 90.250 − 10.000 = 80.250 (lo que da hoy Portfolio, ejemplo B).

### T05 `test_won_mail_purchase_creates_lot_once`

**Entrada:**

- Correo "Auction won" de Me, objeto 10, 300 uds, bruto 6.000, sin `my_buys`.
- Otro correo ganado que `wonmails.relink` enlaza (`one_purchase`) a `my_buys` id 7 (200 a 25).

**Esperado:**

- Un lote `bought_won_mail` de 300 a 20 (`known`).
- El lote de `my_buys` 7 sin duplicar.
- Total: 2 lotes y 500 uds.

### T06 `test_capture_gap_caps_confidence`

**Entrada:** el buyLog de Me está lleno (500 entradas) y empieza 5 h después de la última compra
importada (`ownresults.log_gaps`). Entre medias se vende el objeto 10.

**Esperado:** las ventas del objeto 10 de Me cuya ventana de candidatos se solapa con el hueco son,
como mucho, `mixed`. Realised profit sin ellas. Aviso "purchase log gap".

### T07 `test_opening_balance_makes_sale_mixed_with_range`

**Entrada:**

- `snap(Me,t0−1d,{10:100})`;
- `buy(Me,H,t0,100,1000)`;
- `post(Me,H,t0+1h,100,1000,24,500)` y `sold(Me,t0+2h,100,gross=100000,cut=5000)`.

**Esperado:**

- La venta es `mixed`. Rango **E** del resultado de la compra: si se vendieron las compradas,
  95.000 − 100.000 = **−5.000**; si se vendieron las previas, la compra sigue abierta.
- My flips **no** muestra "Sold at a loss −5.000" como realizado.
- Capital still in stock: 100.000 (C) para 100 uds, con la nota "may include opening stock".

### T08 `test_lots_grouped_by_intent_not_by_time`

**Entrada:**

- `buy(Me,H,t0,50,1000,intent='flip:abc')`;
- `buy(Me,H,t0+30min,20,1200,intent='list:xyz')`;
- `buy(Me,H,t0+3h,50,1000,intent='flip:abc')`.

**Esperado:**

- Posición `flip:abc`: 100 uds y 100.000 de capital invested.
- Posición `list:xyz`: 20 uds y 24.000.
- Sin fusión por la regla de 60 min y sin partir `flip:abc` por el hueco de 3 h.

### T09 `test_partial_sale_realised_only_on_sold_units`

**Entrada:**

- `buy(Me,H,t0,100,1000)`;
- `post(Me,H,t0+1h,100,1579,24,0)`;
- `sold(Me,t0+3h,50,gross=78950,cut=3948)` (neto 75.002 ≈ 1.500/ud).

**Esperado:**

- Realised profit R = 75.002 − 50.000 = **25.002**.
- Capital recovered R = 75.002.
- Capital still in stock C = **50.000** (50 uds listed).
- Estado `open`. Tras FAIL_DAYS, el estado operativo es "Stuck", pero Realised **sigue siendo
  25.002**: nunca −25.000 como "lost".

### T10 `test_partial_fill_position_uses_bought_units`

**Entrada:** entrada de lista `flip:e1` con `planned_units=4302`, `planned_max_price=59` y
`planned_target=146`. Se compran solo 1.000 a 37.

**Esperado:**

- La posición tiene bought_units 1.000, fill_ratio 0,232, capital invested 37.000 y units_open
  1.000.
- Las validaciones I-05 usan 1.000, no 4.302.

### T11 `test_mail_transfer_keeps_cost`

**Entrada:**

- `buy(Me,H,t0,4302,37)`;
- `mail_out(Me→Alt,t0+1h,4002)` y `mail_in(Alt←Me,t0+1h+5min,4002)`;
- `post(Alt,H,…,4002,45,…)` y `sold(Alt,…,4002,gross=180090,cut=9005)`.

**Esperado:**

- Lote hijo `transfer_in` (Alt, 4.002 a 37, padre = lote de Me).
- Venta `exact` o `consistent`. Realised R = 171.085 − 148.074 = **23.011**.
- El lote de Me queda con 300 abiertas (11.100 C).

### T12 `test_transfer_without_log_is_inferred_or_unknown`

**Entrada:** como T11, sin `mail_out`/`mail_in`. Fotos: Me tiene 4.302 en `t0+30min` y 300 en
`t0+2h`; Alt tiene 0 en `t0` y 4.002 en `t0+2h`.

**Esperado:**

- `transfer_inferred`, con confianza `consistent` porque no hay otra fuente posible.
- Si Alt además tenía 1.000 farmeadas (`snap(Alt,t0,{10:1000})`), la venta de Alt pasa a `mixed`
  (realised **U** y rango **E**).

### T13 `test_other_character_sale_never_closes_my_lot`

**Entrada:**

- `buy(Me,H,t0,10,1000)`;
- `post(Alt,H,t0+1h,10,1579,…)` y `sold(Alt,t0+2h,10,gross=15790,cut=790)`;
- sin transferencia de Me a Alt.

**Esperado:**

- El lote de Me sigue abierto (10 uds, 10.000 C).
- La venta de Alt es `unattributed` con el motivo `lot_of_another_character`: Proceeds 15.000 **U**.
- *(Hoy: My flips da "Sold with profit +5.000", ejemplo F.)*

### T14 `test_farmed_declared_vs_unknown`

**Entrada:** `snap(Me,t0,{10:90})`, sin compras. Caso a: el usuario declara el objeto 10 como
"farmed". Caso b: sin declaración. En ambos, 90 vendidas a un neto de 85.500.

**Esperado:**

- a: "Proceeds (farmed, no cash cost)" 85.500 (R). **No** entra en el Realised profit de
  inversiones ni en Positions.
- b: Proceeds (cost unknown) 85.500 (**U**).
- En ningún caso aparecen +85.500 de "Profit".

### T15 `test_crafted_lot_cost_from_consumed_reagents`

**Entrada:**

- `buy(Me,H,t0,50,2000,intent='craft:r1')` (50 hierbas, 100.000);
- evento `craft(Me,t0+1h, consume {herb:50}, output {potion:10})`.

**Esperado:**

- Lote `crafted` de 10 pociones a 10.000/ud (`known`).
- Las hierbas, consumidas (0 abiertas).
- Variante: si 25 de las hierbas eran `opening_balance`, el lote de pociones es `unknown`, no
  "50.000 para 10".

### T16 `test_craft_reagent_lots_are_consumed`

**Entrada:**

- `buy(Me,H,t0,50,2000,intent='craft')`;
- un `craft` que consume las 50;
- después, `snap(Me,t0+2d,{herb:50})` (farmeadas).

**Esperado:**

- Las 50 hierbas nuevas son `unexplained`/`unknown` (o `farmed_declared`) y no heredan el coste de
  100.000.
- *(Hoy: Portfolio les asigna 100.000 de coste, F8.)*

### T17 `test_cut_from_mail_and_unknown_proceeds`

**Entrada:** `sold` A con `gross=10000, cut=500`; `sold` B con `gross=NULL, cut=NULL, money=0` (oro
ya retirado).

**Esperado:**

- A tiene neto 9.500 (R).
- B tiene ingresos **U** ("proceeds unknown"), queda fuera del realised y del capital recovered, y
  sus unidades sí cuentan como vendidas en la conservación.
- B nunca vale neto 0.

### T18 `test_deposit_from_post_not_mail`

**Entrada:** `post(Me,H,t0,400,146,2,430)` y `expired(Me,t0+2h,400)`; el correo de expiración
trae `deposit` NULL.

**Esperado:**

- Deposits lost R = **430** en la posición, en Portfolio ("Lost deposits"), en el flujo de caja y en
  Home.
- *(Hoy: Portfolio muestra 0, F6.)*

### T19 `test_deposit_follows_sale_attribution`

**Entrada:**

- Dos posiciones abiertas del objeto 10 en Me: P1 (antigua, 100 uds) y P2 (nueva, 100 uds).
- Una publicación de 100 uds tras comprar P2 que expira, con un depósito de 500.
- No hay forma de saber de qué posición eran.

**Esperado:** si la atribución de las unidades publicadas es `consistent` (FIFO a P1), el depósito
va a P1. Si es `mixed`, el depósito queda en "Deposits not attributed" (R a nivel de cuenta, no de
posición). Nunca se asigna "al flip abierto más antiguo" sin regla.

### T20 `test_earthroot_unsold_is_not_realised_loss`

**Entrada (cifras del informe 45):**

- `buy(Me,H,T,4302,37,intent='flip:2449')`;
- 20 `post` a 146, 2 h, con depósitos que suman 8.604, y sus 38 correos `expired` (todas las uds
  vuelven);
- fotos: 300 en bolsas y 4.002 en el correo;
- `now = T + 8d`.

**Esperado (todas las pantallas):**

- Realised profit R = **0**.
- Deposits lost R = **8.604**.
- Capital invested R = **159.174**.
- Capital recovered R = **−8.604**.
- Capital still in stock C = **159.174** (4.302 held).
- Estado operativo "Stuck". Nada aparece en "lost" o "Money won / lost" salvo los 8.604 de
  depósitos.
- *(Hoy: My flips muestra −167.778 como "lost".)*

### T21 `test_capital_recovered_and_pending`

**Entrada:**

- `buy(Me,H,t0,100,1000)`;
- primera venta de 30 con neto 36.000;
- una expiración de 20 con depósito 200;
- segunda venta de 20 con neto 21.000;
- 50 siguen en la bolsa.

**Esperado:**

- Realised profit R = (36.000 − 30.000) + (21.000 − 20.000) = **7.000**.
- Capital recovered R = 57.000 − 200 = **56.800**.
- Capital still in stock C = **50.000**.
- Recovery ratio = 56,8 %.
- break_even_unit = (100.000 + 200 − 57.000) / 50 / 0,95 = **909,5** → 910.

### T22 `test_listed_units_count_as_pending_capital`

**Entrada:** `buy(Me,H,t0,4302,37)`; 2.000 publicadas y activas; la foto muestra 2.302.

**Esperado:**

- Capital still in stock C = **159.174**, desglosado en held 85.174 y listed 74.000.
- Conservación con `unaccounted = 0`.
- *(Hoy: Portfolio muestra 85.174, F9.)*

### T23 `test_post_before_purchase_never_uses_new_lot`

**Entrada:**

- `snap(Me,t0−1d,{10:100})`;
- `post(Me,H,t0,100,1000,24,…)` y luego `buy(Me,H,t0+1h,100,800)`;
- `sold(Me,t0+2h,100,gross=100000,cut=5000)`.

**Esperado:**

- La venta no consume el lote comprado después de la publicación (motivo
  `lot_bought_after_the_post`). Realised **U** (opening_balance).
- El lote nuevo sigue abierto: 100 uds, 80.000 C.

### T24 `test_identical_buys_same_second_both_kept`

**Entrada:** dos entradas de buyLog de Me con `at=T`, objeto 10, 200 uds a 37, sin `seq` (datos
antiguos), y dos con `seq` 1 y 2 (addon nuevo).

**Esperado:**

- Con `seq`: 2 lotes y 400 uds.
- Sin `seq`: 1 lote de 200 y un aviso de "possible merged purchase". El cuadre con `gold_ledger
  ah_buy` (−14.800 en T) lo detecta como diferencia de 7.400.

### T25 `test_single_realised_figure_across_pages`

**Entrada:** el conjunto de T01–T24 en una sola base de datos.

**Esperado:** para el mismo periodo, Realised profit, Deposits lost y Capital still in stock son
**idénticos** en Portfolio, My flips (suma de posiciones de flip más las otras intenciones
desglosadas), Home y Positions. Una diferencia de 1c hace fallar la prueba.

### T26 `test_estimate_never_labelled_realised`

**Entrada:** cualquier fixture con unidades abiertas y precio de mercado.

**Esperado:**

- Toda cifra calculada con precios de mercado o con atribución `mixed` lleva `kind='estimate'` en
  el modelo y el texto "(estimate)" en la UI.
- Ninguna tarjeta suma `estimate` y `realised`.
- Comprobación estática: las tarjetas "Profit made", "Made in 7 days" y "Money won / lost" ya no
  existen con esas etiquetas.

### T27 `test_conservation_per_lot`

**Entrada:** el conjunto de T25.

**Esperado:** para cada lote,
`qty = sold + listed + held + in_transit + consumed + unaccounted`. `unaccounted` es 0 en todas
las fixtures salvo en la que lo provoca a propósito (foto con 10 uds menos sin evento), donde vale
10 y genera `inv_reconcile_issue(kind='shortfall')`.

### T28 `test_break_even_earthroot`

**Entrada:** T20.

**Esperado:**

- break_even_unit = (159.174 + 8.604) / 4.302 / 0,95 = **41,05**, que se muestra como "42c".
- Con `next_deposit_est` incluido, el valor sube en esa cantidad por unidad.
- El valor "If sold now (estimate)" con un mercado de 44c es 179.824 − 159.174 = 20.650 (antes de
  depósitos) y **12.046** tras los depósitos perdidos, con la etiqueta "estimate".

### T29 `test_i05_small_lot_evidence_does_not_validate_big_position`

**Entrada:**

- Posición `flip:x` validada con `evidence_units=100`: en 24 h se vendieron 150 uds ≥ el objetivo
  de 146.
- Después se compran 4.000 más con la misma intención: `units_open=4.100`.
- En la ventana actual, 150 uds ≥ 146.

**Esperado:**

- Estado "Evidence too small for this position", o "Target not supported recently" tras
  recalcular (`flipsupport.check` con `SHARE × 4.100`).
- Nunca "Target supported" heredado del cálculo de 100 uds.
- Variante: si no hay datos recientes (último escaneo de más de 6 h), "Data out of date".
