# 46 — Exactitud económica del seguimiento de inversiones (FIFO / Positions)

Informe independiente pedido en la decisión **UX-PO-02** ("Positions e Investment Monitoring") y
relacionado con **I-05** (validación de objetivos de reventa de posiciones abiertas). Resuelve y
diseña la corrección de **ECO-04**. **Solo análisis:** no se ha modificado código, no se ha abierto
ningún PR y no se han tocado los datos reales del usuario.

- Código leído: `origin/main` en `e010d83` (19-12-2026, merge del PR #148), en un worktree
  temporal de solo lectura.
- Documentos: auditoría UX (`docs/audit/desktop-ux/`, rama `claude/project-thread-uqb3ln`:
  docs 12, 13, 14, 15, 17, 19) e informe 45 (`docs/audit/45_INTEGRIDAD_DECISIONES/`, §9).
- Reproducciones: [`repro/repro_fifo.py`](repro/repro_fifo.py), con bases de datos
  desechables en un directorio temporal. Salida al final de §3.
- Casos de prueba detallados: `46_casos_prueba.md`.

Etiquetas de evidencia: **[Código]** leído en el fichero y la línea citados; **[Reproducido]**
ejecutado con el script de reproducción; **[Datos 45]** cifra real tomada del informe 45 (no
consulté los datos del usuario); **[Inferido]** consecuencia que se deduce del código aplicado a
cifras del informe 45, sin ejecutarlo sobre datos reales.

Convención de importes: 1g = 100s = 10.000c. "Corte" = comisión de la casa de subastas (5 % en
las de facción, 15 % en la neutral; `sellmodel.py:44-45`).

---

## 0. Resumen ejecutivo

**Veredicto: el seguimiento económico actual NO es lo bastante fiable para autorizar Positions.**
Hoy no hay una sola cifra de "beneficio realizado" en la interfaz que cumpla la condición del PO
("no presentarás una estimación como beneficio realizado").

1. **Hay tres motores FIFO distintos y la interfaz usa los dos peores.**
   - `portfolio.py` alimenta Portfolio y la tarjeta de Home.
   - `flipresults.py` alimenta My flips.
   - `accounting.cost_basis` es el único correcto en lo esencial: coste desconocido ≠ 0,
     separación por personaje y sufijo, lote anterior a la publicación y etiqueta "estimated". Pero
     solo lo usa `validationbaseline.py:912` y no aparece en ninguna pantalla.

   Para la misma pregunta, cada pantalla puede dar un número distinto.
2. **ECO-04 está confirmado y es más grave de lo descrito.** En `portfolio.py:108-117` las compras
   se agrupan por `(item, suffix)` y las ventas por `(item, "")`. Una venta con sufijo nunca
   encuentra su compra: su coste desaparece y el lote queda abierto para siempre
   [Reproducido A]. **P0.**
3. **El coste desconocido se cuenta como 0 dentro del beneficio** (`portfolio.py:71-81, 204-209`).
   Ejemplo: se venden 100 unidades y solo 10 tenían compra; el beneficio se calcula con el precio de
   las 100 y el coste de las 10. Resultado: "Profit made" = +8g en vez de "coste desconocido para
   90 uds" [Reproducido B]. **P0.**
4. **"Not yet made" (no realizado) valora todas las unidades y solo resta el coste de las
   compradas.** Con 100 unidades en bolsa (10 compradas y 90 recolectadas) muestra +8g 50s "por
   ganar" [Reproducido C].

   Con Earthroot el problema es mayor. Valorado con su `price_24h_80` de 1s45c, mostraría unos
   +43g de "Not yet made". Con la mediana real del mercado (44c) el resultado es ≈ +1g 20s después
   de los depósitos [Inferido]. **P0.**
5. **My flips asigna a tu compra cualquier venta del mismo objeto**, sea de otro personaje, de otro
   mercado o de existencias anteriores (`flipresults.py:108-146, 265-290`). El resultado puede
   aparecer como beneficio o como pérdida "realizada" sin relación con la compra [Reproducido D, F].
   **P0 para Positions.**
6. **My flips presenta el capital inmovilizado como pérdida.** Un flip "Unsold (failed)" tiene
   `result = −coste − depósitos` (`flipresults.py:201-221`) y entra en "Money won / lost". Earthroot,
   con 4.302 uds todavía en posesión, sale como "lost" ≈ −16g 77s 78c. La realidad (informe 45) es:
   pérdida realizada 0, depósitos perdidos 86s 04c y capital pendiente 15g 91s 74c
   [Reproducido E con cifras análogas]. **P1.**
7. **Los depósitos perdidos valen ≈ 0 en Portfolio y en Home.** El correo de expiración del juego
   no trae depósito, y `portfolio.py:188-195` lee ese campo vacío. Los 86s 04c de Earthroot no
   aparecen en "Lost deposits" ni en "Made in 7 days" [Código]. **P1.**
8. **Falta información de base para lo que pide el PO:**
   - No se registran los movimientos de objetos entre personajes.
   - No hay inventario de apertura.
   - Las compras hechas fuera de la pestaña Broker Buy no son lotes.
   - El coste de lo fabricado es un coste de reposición, no histórico.
   - Las unidades publicadas no cuentan en las existencias.
   - Dos compras idénticas en el mismo segundo se fusionan en una [Reproducido G].

   **P1–P2.**

**Qué hay que arreglar primero** (detalle en §8):

- (a) Un único libro de lotes (`inv_lot` / `inv_event` / `lot_allocation`), construido sobre
  `accounting.cost_basis` y `outcomes.reconcile`, que sustituya a `portfolio.fifo_costs` y a
  `flipresults.follow`.
- (b) Clases de procedencia, con "Unknown cost" que **nunca** vale 0.
- (c) Niveles de confianza de atribución. El beneficio realizado solo se muestra con coste
  conocido, venta confirmada por correo y atribución ≥ `consistent`.
- (d) Clave completa `(market, character, item_id, suffix)` en compras, ventas y existencias.
- (e) Depósitos tomados de la publicación (o del libro de oro), no del correo.
- (f) Separación explícita de Realised / Capital recovered / Capital still in stock / Deposits
  lost / Estimate.
- (g) Las 29 pruebas de aceptación de `46_casos_prueba.md` en verde.

Los cambios del addon (registro de correo entre personajes, total de la compra, número de
secuencia, registro de fabricación) son una fase posterior. Mientras no existan, las cifras afectadas
se muestran como desconocidas.

---

## 1. Mapa de módulos que calculan dinero de inversiones

| Módulo | Qué calcula | Modelo de coste | Dónde se ve | Estado |
|---|---|---|---|---|
| `portfolio.py:58-82` `fifo_costs` | Coste FIFO por venta y lotes restantes | FIFO por `(item, suffix)` en compras y `(item, "")` en ventas; venta sin lote = coste 0 | Portfolio: "Profit made", "Profit by item" (`Cost (FIFO)`, `Profit`, `Return`) | **Defectuoso** (ECO-04, coste 0) |
| `portfolio.py:131-181` holdings | Valor de las existencias, su coste y "Not yet made" | Lotes restantes asignados a las unidades en posesión, de los más nuevos a los más viejos; valor por `liquidation_value` | Portfolio: "Holdings worth", "Not yet made"; Home: "Worth selling" | **Defectuoso** (sobrestima lo no realizado) |
| `portfolio.py:183-203` days | Flujo de caja diario: ventas − depósitos − compras | Caja, no beneficio | Portfolio: "Cash flow", "Profit by day"; **Home: "Made in 7 days"** (`page_home.py:93, 230-235`) | Depósitos ≈ 0; la etiqueta "Made" induce a error |
| `portfolio.py:226-271` paper | Resultado simulado de los flips en papel | Simulación | Portfolio: "Paper trades" | Separado, correcto como estimación |
| `flipresults.py` | Flips (compras agrupadas en 60 min), ventas FIFO, depósitos, estado | FIFO por objeto (todos los personajes, mercados y existencias) | Buy › My flips (`page_lists.py:135-174, 395-415`) | **Defectuoso** (atribución, pérdidas) |
| `accounting.py:270-418` `cost_basis` | Libro de lotes único; venta reconciliada → lote del mismo personaje, anterior a la publicación | FIFO estimado; desconocido ≠ 0, con motivo | **Ninguna pantalla**; solo `validationbaseline.py:912` | **Base correcta** que falta exponer |
| `accounting.py:141-248` `realized` | Capas: bruto → tras corte → tras depósitos perdidos; incompletos aparte | Sin coste de adquisición | Informes de validación | Correcto |
| `outcomes.py` `reconcile` | Publicación ↔ correo (exact/unique/ambiguous/unknown) | — | Base de `accounting` | Correcto; `exact` = 0 hoy (`outcomes.py:18-24`) |
| `sellresults.py` | Neto por publicación y margen sobre el más barato | Sin coste de adquisición | My auctions › Selling results | Correcto, pero no es beneficio |
| `goldledger.py` | Caja por fuente (`ah_buy`, `ah_deposit`, `ah_cut`…) | Caja | Gold | Correcto como caja; no se usa como prueba de compra |
| `wonmails.py` | Correos "Auction won" enlazados a `my_buys` | Prueba independiente de compra | Sync & health | No crea lotes |
| addon `CraftCost.lua:94-128`, `craftfloor.py` | Coste de fabricación = precio pagado medio de 30 d, si no el de mercado de hoy | Coste de reposición | Suelo de venta | No es coste histórico |
| addon `Data.lua:336-360` `FlipPrice` | Objetivo de reventa = último `resell` del buyLog durante 14 d | — | Precio del modo flip | Sin revalidar (I-05) |

---

## 2. Hallazgos transversales

| Id | Hallazgo | Evidencia | Sev. |
|---|---|---|---|
| F1 | ECO-04: claves de compra `(item, suffix)` y de venta `(item, "")`. La venta con sufijo no tiene coste; el lote con sufijo nunca se consume y luego da coste a unidades futuras | `portfolio.py:109-117` [Reproducido A] | **P0** |
| F2 | Venta sin lote = coste 0, mezclada en el mismo beneficio con unidades que sí tienen coste | `portfolio.py:71-81, 204-209`; la prueba `test_portfolio.py:14` lo fija como comportamiento esperado | **P0** |
| F3 | "Not yet made" = valor de **todas** las unidades − coste de las que tienen lote | `portfolio.py:167-177` [Reproducido C] | **P0** |
| F4 | My flips: cualquier resultado del objeto (de otro personaje, otro mercado o existencias previas) consume el flip más antiguo | `flipresults.py:108-146, 265-290` [Reproducido D, F] | **P0** (Positions) |
| F5 | My flips: con "unsold", el coste íntegro de unidades que siguen en posesión cuenta como "lost" | `flipresults.py:201-221, 228-229`; `page_lists.py:171-174` [Reproducido E] | P1 |
| F6 | Depósitos perdidos leídos del correo de expiración, que no los trae: Portfolio y Home muestran ≈ 0 | `portfolio.py:188-195` frente a `flipresults.py:15-20` y `scan_reader.py:551-574` | P1 |
| F7 | El FIFO de Portfolio no tiene mercado ni personaje: las compras en Horda pagan ventas en Alianza | `portfolio.py:109-117` | P1 |
| F8 | Portfolio incluye las compras `buy_for='craft'`: los reactivos consumidos quedan como lotes abiertos | `portfolio.py:109` (sin filtro; `flipresults.py:257` y `accounting.py:288` sí filtran) | P1 |
| F9 | Las unidades publicadas no están en `my_inventory`: su coste desaparece de "Holdings" (`in_lots = min(units, lots)`) | `portfolio.py:168`; `Inventory.lua:1-10` (bolsas, banco, correo) | P1 |
| F10 | No hay registro de objetos enviados entre personajes; las fotos de inventario de cada personaje son de momentos distintos | `Inventory.lua`; `accounting.py:326-327, 383-386` | P1 |
| F11 | El coste de un objeto fabricado no es un lote; el coste del addon es de reposición | `CraftCost.lua:94-128`; `craftfloor.py:1-20` | P1 |
| F12 | Tres motores y cifras divergentes; el bueno no se ve | §1 | P1 |
| F13 | Solo las compras de Broker Buy son lotes: las del interfaz estándar de la casa de subastas, los correos ganados y `ah_buy` del libro de oro no crean lote; el buyLog tiene un tope de 500 entradas | `Buy.lua:28, 750-763`; `wonmails.py:1-33`; `ownresults.py:420-445` | P2 |
| F14 | Índice único de `my_buys` sin número de secuencia: dos compras idénticas en el mismo segundo se fusionan | `schema.py:1247-1248`; `ownresults.py:495` [Reproducido G] | P2 |
| F15 | Las compras manuales tienen personaje "": Portfolio las usa y `accounting` las ignora | `market.py:800-809` | P2 |
| F16 | Orden por hora del correo y no por publicación: lo publicado antes de comprar consume el lote nuevo en Portfolio y My flips | `portfolio.py:64-65`; `flipresults.py:115-116` (en `accounting.py:326-327` está bien) | P2 |
| F17 | Etiquetas: "Made in 7 days" es caja; "Profit made" mezcla costes desconocidos; "Money won / lost" incluye capital vivo | `page_home.py:93`; `page_portfolio.py:109-112`; `page_lists.py:171` | P2 |
| F18 | Comercio de materias primas: se registra `unitPrice` sin el total, con redondeo de hasta 1c por unidad | `Buy.lua:1200-1206, 750-757` | P3 |
| F19 | Identidad de equipo: solo el sufijo sacado del nombre; no hay nivel de objeto ni bonus IDs | `schema.py:368` (`suffix` "from the name") | P2 |
| F20 | El objetivo de reventa persiste 14 días sin revalidarse y sin tener en cuenta el tamaño de la posición | `Data.lua:336-360`; informe 45 §9.4 | P1 (I-05) |

### 3. Reproducciones (salida literal)

```
A suffix: [('', 600000, None, None)] realized 0
B partial: [(100, 90000, 10000, 80000)] realized 80000
C holdings: 100 value 95000 cost 10000 unrealized 85000
D flip: loss sold 100 result -10000
E earthroot: unsold result -160464 summary lost -160464 net -160464
F other char: profit result 5000
G dedupe: (1, 200)
```

- **A.** 1 objeto "of the Eagle" comprado a 50g y vendido a 60g netos. Portfolio: venta en la clave
  `''` con coste `None` y beneficio realizado 0. La compra de 50g queda como lote abierto.
- **B.** 90 uds previas más 10 compradas a 10s, y 100 vendidas a 9s netos. Portfolio: coste 1g
  (solo 10 uds) y "Profit" +80.000c (8g). Lo correcto: 10 uds con −10s realizados, 90 uds con
  "Unknown cost" y 8g 10s de ingresos sin coste.
- **C.** 100 en bolsa, 10 compradas (10s) y 90 recolectadas, con precio de 10s. "Not yet made"
  = 9g 50s − 1g = +8g 50s. Lo correcto: estimación sobre las 10 de coste conocido
  = 10 × 10s × 0,95 − 1g = −5s, y las otras 90 "valor estimado, coste desconocido".
- **D.** 100 uds antiguas se venden a 9s (netos) justo después de comprar 100 a 10s. My flips:
  "Sold at a loss −1g", pero las 100 compradas pueden seguir en la bolsa. La venta no se puede
  atribuir con certeza.
- **E.** 4.302 a 37c sin vender, 3 expiraciones y 8 días. "Unsold (failed)", con "lost" igual a
  −(coste + depósitos).
- **F.** Otro personaje ("Alt") vende 10 del mismo objeto: el flip de "Me" sale "Sold with profit
  +50s".
- **G.** Dos compras idénticas de 200 a 37c en el mismo segundo: queda 1 fila de 200.

---

## 4. Las 17 dimensiones

Formato: **Hoy** (cómo lo trata la app) · **¿Correcto?** · **Fallo** (ejemplo numérico) · **Sev.** ·
**Diseño**.

### 4.1 Identidad de objeto y sufijo

- **Hoy.**
  - `my_buys`, `my_posts`, `my_inventory` y `my_auction_results` tienen `suffix`, que en los
    resultados se saca del nombre (`schema.py:368`).
  - Portfolio no usa el sufijo de las ventas (`portfolio.py:114-117`).
  - My flips usa el sufijo de la subasta API enlazada (`a.suffix`, `flipresults.py:265-268`), no el
    del correo, y solo si el objeto tiene más de un grupo (`:284-290`).
  - `accounting` usa `p.suffix` de la publicación reconciliada.
- **¿Correcto?** No en Portfolio ni en My flips. En `accounting`, sí para el sufijo. En ninguno
  para el nivel de objeto ni los bonus IDs.
- **Fallo.** Ejemplo A: beneficio realizado de 10g que se pierde y un lote de 50g fantasma. En My
  flips, si solo existe el grupo de sufijo "e", la venta de un objeto sin sufijo (u otro sufijo)
  también lo consume.
- **Sev.** P0.
- **Diseño.** `item_key = (item_id, suffix, variant)`. `variant` = nivel de objeto o bonus cuando el
  addon lo conozca; NULL = desconocido. Las reglas de coincidencia:
  - Coincide si `item_id` y `suffix` son iguales y `variant` es igual o desconocido en alguno de los
    lados. En ese segundo caso la confianza baja a `consistent`.
  - Nunca hay `suffix` comodín.
  - El sufijo de la venta se toma del correo (`my_auction_results.suffix`). Si el correo y la
    subasta API difieren, la venta queda `unattributed` con el motivo `suffix_conflict`.

### 4.2 Mercado

- **Hoy.**
  - Portfolio: el FIFO solo usa `region` (`portfolio.py:109-117`). Las existencias se valoran en el
    mercado del personaje (`:159`).
  - My flips: agrupa las compras por mercado (`:86-87`), pero las sigue con los resultados de todos
    los mercados (`:273, 283`).
  - `accounting`: lo distingue de forma indirecta por personaje.
- **¿Correcto?** No.
- **Fallo.**
  - Compra de 100 a 10c en Horda (`pve_horde`) y venta de 100 propias en Alianza a 30c netos
    (existencias farmeadas allí). Portfolio da +2.000c "realizado", y el lote de Horda sigue en la
    bolsa del personaje de Horda con coste 0.
  - Además, el corte difiere entre mercados: un corte del 15 % en la casa neutral frente al 5 % en
    la de facción.
- **Sev.** P1.
- **Diseño.** `market` es parte de la clave del lote (copiado del buyLog o de la casa del correo).
  Un lote solo se consume con ventas de su mismo mercado. Mover un lote entre mercados es un
  evento explícito (`mail_out`/`mail_in` entre personajes de facciones distintas no es posible;
  pasar por la casa neutral es una venta y una compra).

### 4.3 Procedencia del inventario

- **Hoy.** No existe. Una unidad tiene coste si existe un lote FIFO disponible; si no, Portfolio le
  pone coste 0 y My flips no la ve. `accounting` informa de los motivos (`no_purchase`,
  `lot_of_another_character`…) pero no tiene clases de procedencia.
- **¿Correcto?** No.
- **Fallo.** Ejemplos B y C.
- **Sev.** P0.
- **Diseño.** Clases de procedencia de lote (columna `provenance`):

| provenance | Coste | `cost_status` | Evidencia |
|---|---|---|---|
| `bought_broker` | Precio del buyLog (total si existe) | `known` | `my_buys` source "buy tab" |
| `bought_won_mail` | Bruto de la factura "Auction won" | `known` | `my_won_mails` sin compra enlazada |
| `bought_ledger` | Importe `ah_buy` del libro de oro con `item_id` | `derived` | `gold_ledger` |
| `bought_manual` | Lo que escribió el usuario | `declared` | `my_buys` source "manual" |
| `crafted` | Suma de los lotes de reactivos consumidos | `known` solo si todos son conocidos; si no, `unknown` | Evento `craft` (addon) |
| `farmed_declared` | 0 de caja, declarado por el usuario | `declared` | Ajuste del usuario por objeto o lote |
| `transfer_in` | El del lote de origen (se hereda) | El del origen | `mail_out` + `mail_in` del mismo par de personajes |
| `received_other` | Desconocido (correo o comercio de terceros) | `unknown` | Correo de un no propio |
| `opening_balance` | Desconocido | `unknown` | Primera foto de inventario antes de cualquier evento |
| `unexplained` | Desconocido | `unknown` | Diferencia positiva en la conciliación con la foto |

**"Unknown cost" no es nunca 0.** Su `unit_cost` es NULL. Cualquier suma que lo incluya muestra
"Unknown cost: N units" aparte y nunca lo convierte en beneficio.

### 4.4 Compras anteriores (al periodo o al inicio del registro)

- **Hoy.**
  - Portfolio y `accounting` recorren todo el histórico (bien).
  - My flips aplica `HISTORY_DAYS` después de seguir los flips (`flipresults.py:296-300`, bien).
  - Sin embargo:
    - Las compras anteriores al addon, o fuera de Broker Buy, no existen (F13).
    - El buyLog de más de 500 entradas pierde compras; `log_gaps` solo avisa (`ownresults.py:420-445`).
    - `buy_for` es NULL en las importaciones antiguas.
- **¿Correcto?** Parcialmente.
- **Fallo.** Se compran 300 en el interfaz estándar a 20c y 200 en Broker Buy a 25c, y se venden 300
  a 40c netos. Portfolio consume 200 a 25c y 100 a coste 0: "Profit" = 12.000 − 5.000 = 7.000c. Si las
  300 del interfaz estándar (anteriores) fueran lotes, FIFO daría 12.000 − 6.000 = 6.000c y
  quedarían 200 a 25c (5.000c) como capital pendiente; hoy esos 5.000c de compra figuran como
  vendidos y las 300 del interfaz estándar no existen.
- **Sev.** P2 (P1 si el usuario compra fuera de Broker Buy a menudo).
- **Diseño.** Se crean lotes `bought_won_mail` y `bought_ledger` para las compras que no están en
  `my_buys`, con deduplicación: un correo ganado enlazado (`wonmails.relink` → `one_purchase`) no
  crea un segundo lote. El hueco del buyLog se marca como un intervalo `capture_gap` por
  personaje; las ventas que dependen de él tienen como máximo `mixed`.

### 4.5 Existencias previas

- **Hoy.** No hay inventario de apertura. Portfolio y My flips suponen que cualquier venta
  posterior a una compra sale de la compra.
- **¿Correcto?** No.
- **Fallo.** Caso real 7971 [Datos 45]: "mezclado con existencias anteriores: 134 vendidas (neto
  23g 09s 37c), 895 expiradas, 98 canceladas". My flips atribuye esas 134 ventas y sus expiraciones
  a la compra automática de 192 a 11s 86c, aunque no se puede saber cuáles eran. El ejemplo D
  muestra el mecanismo.
- **Sev.** P0 (Positions).
- **Diseño.**
  - La primera foto de inventario de cada `(character, item_key)` anterior al primer evento crea un
    lote `opening_balance` con coste `unknown`.
  - Si en el momento de la publicación hay lotes de coste conocido y desconocido en el mismo
    personaje, la venta es `mixed`. Se informa del **rango** de beneficio (asignando primero el
    coste desconocido y luego el conocido), y se muestra "Cannot attribute this sale with
    certainty".
  - El realizado de la posición solo cuenta las unidades `consistent` o mejores.

### 4.6 Lotes

- **Hoy.**
  - Portfolio: lote = fila de `my_buys`.
  - My flips: "flip" = compras del mismo objeto, sufijo, mercado y personaje separadas como mucho
    60 min (`flipresults.py:79-105`); el objetivo es el de la última compra (`:94-95`).
  - `accounting`: lote = fila.
  - Ningún identificador de lote viaja con los objetos (el juego no lo permite), y la propia app lo
    dice: `actual_linked: 0` (`accounting.py:397`).
- **¿Correcto?** Como convención contable sí, siempre que se etiquete. Hoy no se etiqueta.
- **Fallo.** Dos intenciones distintas dentro de 60 min (un flip y una reposición de la lista
  manual) se funden en un flip con el objetivo de la última.
- **Sev.** P2.
- **Diseño.**
  - `inv_lot` es una fila por compra atómica.
  - `position` agrupa lotes por `intent_id`: el `decision_id` u `opportunity_id` que el addon ya
    escribe en el journal, o la entrada de la lista de compra (`Buy.EntryKey`), nunca solo por
    tiempo.
  - Las materias primas son fungibles: la asignación de una venta a un lote es una **convención**
    (FIFO dentro de la misma clave). La suma por posición solo es exacta si todas las unidades
    candidatas tienen coste conocido.

### 4.7 Ventas parciales

- **Hoy.**
  - Portfolio reparte bien las unidades.
  - My flips reparte `net` por unidad (`:128-136`). Mientras queden unidades, `result=None`
    ("pending"), y al pasar a "unsold" `result = ingresos − coste TOTAL − depósitos`.
- **¿Correcto?** No para el realizado parcial.
- **Fallo.** 100 compradas a 10c y 50 vendidas a 15c netos: el realizado correcto es
  50 × (15 − 10) = +250c (beneficio realizado de las vendidas). Capital recuperado 750c de 1.000c,
  capital pendiente 500c (50 uds). My flips muestra "Pending" sin cifra y, a los 7 días, "Unsold
  (failed) −250c" como pérdida.
- **Sev.** P1.
- **Diseño.** Para cada posición, por separado:
  - realizado = Σ (neto − coste) solo de las unidades vendidas con confianza suficiente;
  - capital recuperado = Σ neto de ventas − depósitos perdidos;
  - capital pendiente = coste de las unidades no vendidas.

  "Failed" es un estado operativo, no una cifra económica.

### 4.8 Compras parciales

- **Hoy.**
  - Broker Buy cuenta lo comprado por entrada (`buyCount`, `Buy.lua:831-882`).
  - `my_buy_tries` guarda los intentos (bought/gone/above).
  - `flipresults` y `portfolio` no conocen la cantidad prevista.
- **¿Correcto?** Incompleto para Positions e I-05.
- **Fallo.** Earthroot: la recomendación era de 4.302 uds a ≤59c [Datos 45]. Si solo se hubieran
  comprado 1.000, la validación tiene que juzgar 1.000 uds pendientes, no 4.302; y si se compran
  4.302 en varias tandas de más de 60 min, My flips muestra varios "flips" distintos.
- **Sev.** P2.
- **Diseño.** `position` guarda `planned_units`, `planned_max_price`, `planned_target` (de la
  entrada), `bought_units`, `avg_cost` y `fill_ratio`. Los lotes de la misma `intent_id` se suman
  aunque estén separados en el tiempo.

### 4.9 Movimientos entre personajes

- **Hoy.**
  - No se registran.
  - Portfolio ignora al personaje (cualquiera consume cualquier lote).
  - `accounting` exige el mismo personaje; si no, `lot_of_another_character` = coste desconocido
    (conservador, correcto).
  - My flips ignora al personaje (ejemplo F).
  - Las fotos de inventario son por personaje y de momentos distintos: lo que está en camino puede
    no aparecer o aparecer dos veces.
- **¿Correcto?** Solo `accounting`, y a costa de perder cobertura.
- **Fallo.**
  - El banquero compra 4.302 y envía 4.002 a un alternativo, que las vende a 45c (netos 42,75c).
    `accounting` da coste desconocido a 4.002 ventas (correcto, pero inútil para Positions).
    Portfolio les asigna 37c sin saber si eran esas.
  - Si el alternativo tenía además 1.000 farmeadas, Portfolio subestima el coste del lote restante.
- **Sev.** P1.
- **Diseño.**
  - El addon registra `MAIL_SEND` (destinatario, adjuntos: item, sufijo, cantidad) y "tomar
    adjunto" del buzón con remitente. Es un cambio del addon que hoy no existe.
  - La app empareja `mail_out` del personaje A con `mail_in` del personaje B (mismo `item_key`, misma
    cantidad, ventana ≤ 1 h tras el envío) y mueve unidades entre lotes conservando el coste: el lote
    hijo es `transfer_in` con `parent_lot_id`.
  - Sin ese registro, la transferencia se detecta por la conciliación de fotos (−N en A, +N en B) y
    se marca `transfer_inferred`, con confianza `consistent` si no hay otra fuente posible y `mixed`
    si la hay.
  - El oro enviado entre personajes propios ya se trata como transferencia (`goldledger.py:90`).

### 4.10 Materiales obtenidos jugando

- **Hoy.** No se distinguen de "sin compra". Portfolio les pone coste 0 (y si hay algún lote, entran
  en la mezcla); `accounting` los trata como `no_purchase` (desconocido).
- **¿Correcto?** Portfolio no; `accounting` sí.
- **Fallo.** Ejemplo C: 90 recolectadas inflan "Not yet made" en +8g 55s.
- **Sev.** P1.
- **Diseño.**
  - Un objeto recolectado tiene coste de caja 0, pero solo se puede afirmar con evidencia: el
    usuario lo declara (`farmed_declared`, por objeto: "I farm this item") o el addon registra el
    botín (posible ampliación de `Ledger.lua`).
  - Sin evidencia es `unexplained`/`opening_balance` = desconocido.
  - El beneficio de un recolectado declarado se muestra como "Proceeds (farmed, no cash cost)",
    nunca dentro del "Realised profit" de inversiones. Positions solo sigue capital invertido.

### 4.11 Objetos fabricados

- **Hoy.**
  - Portfolio: el objeto fabricado no tiene lote (coste 0), y los reactivos comprados con
    `buy_for='craft'` siguen siendo lotes abiertos (F8).
  - My flips y `accounting` excluyen las compras de fabricación.
  - El addon calcula un coste de reposición (precio pagado medio de 30 d en cualquier
    personaje o mercado, si no el de mercado de hoy; `CraftCost.lua:94-128`) que solo sirve de
    suelo de venta.
- **¿Correcto?** No hay coste histórico de lo fabricado.
- **Fallo.**
  - Se compran 50 hierbas a 20s para fabricar (1.000s) y se fabrican 10 pociones. Portfolio: las 10
    pociones tienen coste 0, de modo que al venderlas a 1g netas da +10g "sin coste" (excluido como
    beneficio, pero en "Not yet made" mientras tanto); y las 50 hierbas siguen como lote.
  - Al farmear luego 50 hierbas, las existencias muestran coste 10g, y su venta da un "Profit"
    calculado con el coste de las otras.
- **Sev.** P1.
- **Diseño.**
  - El evento `craft` (el addon ya lo observa con `TRADE_SKILL_ITEM_CRAFTED_RESULT`, pero no lo
    exporta como evento de inventario) consume N unidades de lotes de reactivos del mismo personaje
    (FIFO) y crea el lote `crafted`, cuyo coste es la suma de lo consumido.
  - Si algún reactivo es desconocido, el lote es desconocido (no parcial). Opción: rango.
  - Los reactivos de proveedor tienen coste conocido si `vendor_buy` aparece en el libro de oro.

### 4.12 Comisiones (corte)

- **Hoy.**
  - El correo de venta trae `gross` y `cut` (`scan_reader.py:560-574`), y el neto es `gross − cut`.
  - Portfolio y My flips usan `net`.
  - `accounting.realized` separa "cut unknown" (`:157-167`).
  - Las estimaciones usan `cut_of(faction)`; con mercado vacío, 15 % (`sellmodel.py:92-93`) en
    Portfolio, frente a `CUT_FACTION` en My flips (`flipresults.py:305`).
- **¿Correcto?** En lo realizado sí. En las estimaciones, con una pequeña inconsistencia.
- **Fallo.** Una venta sin `gross` usa `money − deposit` (`scan_reader.py:574`). Si el oro ya se
  había retirado, `money` es 0 y el neto 0 (−100 % de ingresos) en vez de desconocido.
- **Sev.** P3.
- **Diseño.** `net_known` solo si `gross` y `cut` son conocidos; si no, la venta es `proceeds
  unknown` y queda fuera del realizado (como hace `accounting`). El corte estimado siempre sale del
  mercado del lote.

### 4.13 Depósitos

- **Hoy.**
  - Los correos de expiración y cancelación no traen depósito.
  - My flips lo toma de la publicación (`fill_deposits`, `flipresults.py:149-191`; bases `post`,
    `median`, `unknown`) y lo carga al flip abierto más antiguo (`:139-146`), sea o no de esa
    publicación.
  - Portfolio suma `r["deposit"]` de esos correos (`:188-195`), es decir ≈ 0.
  - `accounting` lo hace bien: depósito de la publicación × unidades fallidas / unidades, con los
    casos contradictorios y los desconocidos aparte (`:171-188`).
  - El libro de oro tiene `ah_deposit` (caja real).
- **¿Correcto?** Solo `accounting`.
- **Fallo.** Earthroot [Datos 45]: 86s 04c de depósitos perdidos (20 publicaciones, 38 correos de
  expiración). Portfolio muestra "Lost deposits" ≈ 0 y "Cash flow" sobrestimado en 86s 04c. My
  flips los incluye, pero si el mismo objeto tuviera otra posición abierta más antigua, se los
  cargaría a ella.
- **Sev.** P1.
- **Diseño.**
  - El depósito es un evento de la **publicación**.
  - Se atribuye al lote o lotes de las unidades publicadas con la misma regla y confianza que la
    venta.
  - La caja de depósitos (`ah_deposit` − `ah_deposit_back`) sirve como cuadre global; la diferencia
    se muestra como "Deposits not attributed".
  - Para la publicación siguiente, el depósito previsto entra en el break-even como coste esperado
    (estimación).

### 4.14 Costes desconocidos

- **Hoy.**
  - Portfolio: 0 (`fifo_costs`, `:71-81`; prueba `test_portfolio.py:14`, "a sale before any purchase
    has no cost (farmed units)").
  - My flips: invisible (la venta consume el flip).
  - `accounting`: `unknown_cost.units` con motivos y `profit: None`.
- **¿Correcto?** Solo `accounting`.
- **Fallo.** Ejemplo B: +8g de beneficio ficticio.
- **Sev.** P0.
- **Diseño.**
  - `unit_cost NULL` se propaga.
  - Cada agregado devuelve `{known: …, unknown_units: n, unknown_proceeds: x}`.
  - La interfaz muestra "Unknown cost — not zero" con el motivo.
  - Hay que cambiar la prueba `test_fifo_costs_matches_oldest_first` (que hoy fija el error).

### 4.15 Capital recuperado

- **Hoy.** No se calcula. My flips tiene `revenue` (contaminado por F4), y Portfolio, la caja del día.
- **¿Correcto?** No existe.
- **Fallo.** Para decidir si salir de Earthroot hace falta saber qué parte de los 15g 91s 74c ha
  vuelto. Hoy, 0 [Datos 45], pero ninguna pantalla lo dice.
- **Sev.** P1 (requisito de Positions).
- **Diseño.**
  - `capital_recovered = Σ net_known de ventas atribuidas (≥ consistent) − deposits_lost atribuidos`.
  - `recovery_ratio = capital_recovered / capital_invested`.
  - Es dinero realizado, pero no beneficio. Se muestra "Capital recovered 0g of 15g 91s 74c (0 %)".

### 4.16 Capital pendiente

- **Hoy.**
  - My flips: `pending_cost` = coste íntegro de los flips "pending", sin descontar lo vendido
    (`flipresults.py:240`), y los "unsold" ni siquiera cuentan (pasan a "lost").
  - Portfolio: coste de las unidades **en posesión** que tienen lote. Las publicadas se pierden (F9).
- **¿Correcto?** No.
- **Fallo.** Earthroot con 2.000 publicadas y 2.302 en la bolsa o el correo: Portfolio da coste
  2.302 × 37 = 851s 74c, cuando el capital pendiente real es 15g 91s 74c (los 740s de lo publicado
  desaparecen). My flips, con "unsold", le da 0 de pendiente y −16g 77s 78c de "lost".
- **Sev.** P1.
- **Diseño.**
  - `capital_pending = Σ unit_cost × units_open` del lote, con desglose por ubicación: held (bolsas,
    banco, correo), listed (subastas propias activas: `myauctions`/`my_posts` sin resultado),
    in_transit (`mail_out` sin `mail_in`) y unaccounted (conservación incumplida).
  - Las unidades de coste desconocido se muestran aparte como "units, cost unknown".

### 4.17 Ventas que no se pueden atribuir con certeza

- **Hoy.** Portfolio y My flips fuerzan siempre FIFO, sin confianza. `outcomes.reconcile` distingue
  publicación ↔ correo (unique, ambiguous o unknown; `exact` vale 0 porque los espacios de ID no
  coinciden, `outcomes.py:18-24`), y `accounting` marca la atribución a lote como "estimated".
- **¿Correcto?** Solo la capa `outcomes`/`accounting`.
- **Fallo.** Ejemplos D y F, y el caso 7971.
- **Sev.** P0 (Positions).
- **Diseño.** Niveles de confianza de atribución venta → lote:

| Nivel | Condición | ¿Cuenta como realizado? |
|---|---|---|
| `exact` | La publicación se reconcilia con el correo de forma `unique`. En la clave `(market, character, item_key)` había **un único** lote abierto con unidades, sin `opening_balance`/`unexplained` y con conservación cuadrada | Sí |
| `consistent` | Reconciliación `unique`. Todas las unidades candidatas (lotes abiertos de la clave antes de la publicación) tienen coste conocido; la asignación entre ellas es FIFO (convención) | Sí, con la etiqueta "FIFO" en el detalle |
| `mixed` | Entre las candidatas hay unidades de coste desconocido, o hay un `capture_gap`, o una transferencia inferida | No: "Cannot attribute this sale with certainty", con el rango [mín, máx] como **estimación** |
| `unattributed` | Correo `ambiguous`/`unknown`, `suffix_conflict`, venta de otro personaje sin transferencia o ingresos desconocidos | No: solo "Proceeds not attributed" |

---

## 5. Modelo correcto propuesto

### 5.1 Principios

1. **Un solo libro.** Portfolio, My flips, Home, Results › Overview y Positions leen el mismo
   `lot_allocation`. Ninguna página tiene su propio FIFO.
2. **Desconocido no es cero.** `unit_cost NULL`, `net NULL` y `deposit NULL` se propagan.
3. **Realizado solo con: venta confirmada por correo, ingresos conocidos, coste conocido y
   atribución ≥ `consistent`.** Todo lo demás es estimación o queda sin atribuir, y se etiqueta.
4. **Conservación por lote.**
   `bought = sold + listed + held + in_transit + consumed (craft/vendor/destroy) + unaccounted`.
   `unaccounted ≠ 0` es un aviso visible.
5. **La caja cuadra con el libro de oro.** Σ `ah_buy` frente a Σ coste de lotes comprados, y Σ
   `ah_deposit − ah_deposit_back` frente a depósitos atribuidos. La diferencia se muestra, no se
   reparte.
6. **Append-only y reproducible.** Los eventos no se reescriben. La asignación se recalcula de forma
   determinista (orden: hora de la publicación, hora del correo, clave) y lleva `policy_version`,
   como `outcomes.POLICY_VERSION`.

### 5.2 Vocabulario y textos de UI (en inglés)

| Concepto | UI text | Tipo |
|---|---|---|
| Beneficio realizado | **Realised profit** | Realizado |
| Ingresos sin coste conocido | **Proceeds (cost unknown)** | Realizado (ingresos), no beneficio |
| Capital invertido | **Capital invested** | Realizado (caja) |
| Capital recuperado | **Capital recovered** | Realizado (caja) |
| Capital pendiente | **Capital still in stock** (held · listed · in transit) | A coste |
| Depósitos perdidos | **Deposits lost** | Realizado |
| Valor de salida estimado | **Estimated exit value (estimate)** | Estimación |
| Resultado si se vende ahora | **If sold now (estimate)** | Estimación |
| Punto muerto | **Break-even price** | Cálculo |
| Venta ambigua | **Cannot attribute this sale with certainty** | Aviso |
| Coste desconocido | **Unknown cost — not zero** | Aviso |
| Caja de Home | **Cash flow, 7 days** (sustituye a "Made in 7 days") | Caja |

Regla de presentación: ninguna tarjeta suma una estimación a una cifra realizada. "If stock sells"
(My flips) y "Not yet made" (Portfolio) pasan a "If sold now (estimate)" y se calculan solo sobre
las unidades de coste conocido.

### 5.3 Fórmulas de la posición

Para una posición P (lotes con la misma `intent_id`; si no hay intención, la clave
`(market, item_key)`):

```
capital_invested   = Σ lot.qty × lot.unit_cost                                [lotes known]
units_sold_attr    = Σ alloc.qty  (sale, confidence ≥ consistent)
realised_profit    = Σ alloc.qty × (sale.net_per_unit − lot.unit_cost)        [≥ consistent, net known]
deposits_lost      = Σ deposit_lost atribuido a P (misma regla de confianza)
capital_recovered  = Σ alloc.qty × sale.net_per_unit − deposits_lost
capital_pending    = Σ units_open × lot.unit_cost      (held + listed + in_transit)
break_even_unit    = (capital_invested + deposits_lost − Σ net ventas) / units_open / (1 − cut)
estimate_if_sold   = exit_value(units_open, mercado actual) − capital_pending − next_deposit_est
```

Las ventas `mixed`/`unattributed` de la clave se listan aparte, con ingresos y rango.

### 5.4 Ejemplo resuelto: Earthroot 2449 (PvE Horda)

Entradas [Datos 45]:

- 4.302 uds compradas el 18-12 20:12 a 37c de media (máximo 59c), `buy_for` flip, grado B.
- Ninguna venta.
- 20 publicaciones a 1s 46c, 2 h; 38 correos de expiración; depósitos perdidos 86s 04c.
- Al cierre del informe 45: 300 uds en bolsas y 4.002 en el correo.
- Mercado del 19-12: mediana de las ventas genuinas de 24 h, 44c; 0 uds ≥ 1s 45c.

| Línea | Valor | Tipo |
|---|---|---|
| Capital invested | 4.302 × 37c = **15g 91s 74c** | Realizado (caja) |
| Realised profit | **0** (nada vendido) | Realizado |
| Deposits lost | **86s 04c** | Realizado |
| Capital recovered | **−86s 04c** (0 % del capital; los depósitos se han perdido) | Realizado |
| Capital still in stock | 15g 91s 74c (300 held, 4.002 held in mail, 0 listed) | A coste |
| Break-even price | (159.174 + 8.604 − 0) / 4.302 / 0,95 = **41,05c ≈ 42c** (más el depósito de la siguiente publicación) | Cálculo |
| If sold now (estimate) | 4.302 × 44c × 0,95 = 17g 98s 24c − 15g 91s 74c = +2g 06s 50c; tras los depósitos ya perdidos, **≈ +1g 20s 46c** (sin contar la profundidad del libro de órdenes ni el depósito siguiente) | **Estimación** |
| Target status (I-05) | 1s 46c: **Not supported recently** (0 uds ≥ objetivo en 24 h, frente a 4.302 pendientes) | Evidencia |

Hoy la app muestra para el mismo caso [Inferido del código]:

- **My flips:** "Unsold (failed)", Profit / loss −16g 77s 78c, sumado a "lost".
- **Portfolio:**
  - "Lost deposits" ≈ 0.
  - Si `price_24h_80` = 1s 45c (valor del 19-12 07:28 [Datos 45]), "Worth (after cut)"
    = 4.302 × 145 × 0,95 ≈ 59g 26s y "Not yet made" ≈ **+43g 34s**.
- **Home:** "Made in 7 days" incluye −15g 91s 74c de compras y ningún depósito.

Ninguna de las tres cifras es correcta como realizado ni como estimación prudente.

---

## 6. Modelo de datos y migración

### 6.1 Tablas nuevas (`addon.db`, junto a `my_buys`)

```sql
CREATE TABLE inv_lot (
  lot_id        INTEGER PRIMARY KEY,
  region TEXT NOT NULL, market TEXT, character TEXT,          -- NULL = unknown
  item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '', variant TEXT,
  provenance    TEXT NOT NULL,   -- §4.3
  acquired_at   INTEGER NOT NULL,
  qty           INTEGER NOT NULL,
  unit_cost     REAL,            -- NULL = unknown (never 0 by default)
  total_cost    INTEGER,         -- copper, when the source gives the total
  cost_status   TEXT NOT NULL,   -- known / derived / declared / unknown
  evidence_ref  TEXT,            -- my_buys:<id> / won:<char>:<mail_key> / ledger:<char>:<at>:<seq> / snapshot:<...>
  intent_id     TEXT,            -- decision_id / opportunity_id / buy-list entry key
  intent_kind   TEXT,            -- flip / list / craft / manual / none
  planned_units INTEGER, planned_max_price INTEGER,
  target_price  INTEGER, target_source TEXT, target_set_at INTEGER,
  grade_at_buy  TEXT,
  parent_lot_id INTEGER REFERENCES inv_lot(lot_id),
  created_at    INTEGER NOT NULL, policy_version TEXT NOT NULL
);
CREATE TABLE inv_event (
  event_id   INTEGER PRIMARY KEY,
  region TEXT NOT NULL, market TEXT, character TEXT,
  item_id INTEGER NOT NULL, suffix TEXT NOT NULL DEFAULT '', variant TEXT,
  kind       TEXT NOT NULL,  -- post / sale / expire / cancel / vendor / craft_consume /
                             -- craft_output / mail_out / mail_in / destroy / snapshot_adjust
  at         INTEGER NOT NULL, posted_at INTEGER,
  qty        INTEGER NOT NULL,
  gross INTEGER, cut INTEGER, net INTEGER, deposit INTEGER, deposit_basis TEXT,
  source_ref TEXT NOT NULL,  -- post key / mail key / decision_id / ledger row
  match      TEXT,           -- outcomes.reconcile class of the mail (unique/ambiguous/...)
  counterpart TEXT,          -- mail_out/in: the other character
  imported_at INTEGER NOT NULL,
  UNIQUE (region, kind, source_ref)
);
CREATE TABLE lot_allocation (
  event_id INTEGER NOT NULL REFERENCES inv_event(event_id),
  lot_id   INTEGER REFERENCES inv_lot(lot_id),   -- NULL = not attributed
  qty      INTEGER NOT NULL,
  method   TEXT NOT NULL,      -- sole_lot / fifo_same_key / transfer / range / none
  confidence TEXT NOT NULL,    -- exact / consistent / mixed / unattributed
  reason   TEXT,               -- lot_bought_after_the_post, suffix_conflict, capture_gap, ...
  policy_version TEXT NOT NULL, computed_at INTEGER NOT NULL,
  PRIMARY KEY (event_id, lot_id, policy_version)
);
CREATE TABLE inv_reconcile_issue (    -- snapshot vs. ledger per (character, item_key)
  region TEXT, character TEXT, item_id INTEGER, suffix TEXT, at INTEGER,
  expected INTEGER, observed INTEGER, listed INTEGER, kind TEXT,  -- surplus / shortfall
  resolved_by TEXT, PRIMARY KEY (region, character, item_id, suffix, at)
);
```

`position` es una **vista** (o una función en Python) sobre `inv_lot` + `lot_allocation`, no una
tabla: no almacena cifras derivadas que puedan desincronizarse.

### 6.2 Migración (no destructiva, por pasos)

| Paso | Qué | Fuente | Notas |
|---|---|---|---|
| M1 | Crear las tablas y subir la versión del esquema | — | Solo añade; las páginas antiguas siguen funcionando |
| M2 | Lotes desde `my_buys` (paper = 0) | `provenance` según `source`/`buy_for`; `character ''` → NULL | Mismo filtro de `craft` que `accounting.py:288`, pero como `intent_kind='craft'` (no se descarta) |
| M3 | Lotes desde `my_won_mails` con `no_purchase` y desde `gold_ledger.ah_buy` con `item_id` sin `my_buys` ni correo ganado | `bought_won_mail` (`known`), `bought_ledger` (`derived`) | Deduplicación: un `one_purchase` enlazado no crea lote |
| M4 | Inventario de apertura: primera foto de `my_inventory` por personaje y clave anterior al primer evento → `opening_balance` desconocido | `my_inventory.updated_at` | Solo hay la última foto (PK sin tiempo): el histórico de fotos hay que guardarlo a partir de ahora (tabla `inv_snapshot`) |
| M5 | Eventos: publicaciones (`my_posts`), correos (`my_auction_results`) a través de `outcomes.reconcile`; ventas a proveedor (`dj_decision VENDOR`); depósitos de la publicación | Reutilizar `accounting.Book` | — |
| M6 | Motor de asignación (`lots.allocate`) que sustituye a `portfolio.fifo_costs` y `flipresults.follow`; `compare_legacy` como en `outcomes.py:1022` | — | Detrás de un interruptor; se comparan las tres cifras durante un periodo |
| M7 | Addon (fase 2): `Buy.Log` con `total` y `seq`; registro de `MAIL_SEND`/toma de adjuntos con remitente; eventos de fabricación; historial de fotos | Price Broker Forever | El índice único de `my_buys` pasa a incluir `seq` (los datos antiguos no se pueden recuperar) |
| M8 | Interfaz: Portfolio, My flips y Home leen el libro; se cambian etiquetas (§5.2); Positions se abre solo cuando pasan las pruebas | — | Plan de vuelta atrás: el interruptor de M6 |

---

## 7. Pruebas de aceptación mínimas (resumen)

El detalle (entradas y salidas esperadas) está en `46_casos_prueba.md`. Todas deben pasar con el
motor nuevo **y** a través de las funciones que alimentan cada pantalla (Portfolio, My flips, Home y
Positions), incluida la prueba de cifra única (T25).

| # | Nombre | Dimensión |
|---|---|---|
| T01 | `test_suffix_sale_consumes_only_same_suffix_lot` | 4.1 |
| T02 | `test_suffix_conflict_is_unattributed` | 4.1, 4.17 |
| T03 | `test_market_isolation` | 4.2 |
| T04 | `test_unknown_cost_is_never_zero` | 4.3, 4.14 |
| T05 | `test_won_mail_purchase_creates_lot_once` | 4.4 |
| T06 | `test_capture_gap_caps_confidence` | 4.4 |
| T07 | `test_opening_balance_makes_sale_mixed_with_range` | 4.5, 4.17 |
| T08 | `test_lots_grouped_by_intent_not_by_time` | 4.6, 4.8 |
| T09 | `test_partial_sale_realised_only_on_sold_units` | 4.7 |
| T10 | `test_partial_fill_position_uses_bought_units` | 4.8 |
| T11 | `test_mail_transfer_keeps_cost` | 4.9 |
| T12 | `test_transfer_without_log_is_inferred_or_unknown` | 4.9 |
| T13 | `test_other_character_sale_never_closes_my_lot` | 4.9, 4.17 |
| T14 | `test_farmed_declared_vs_unknown` | 4.10 |
| T15 | `test_crafted_lot_cost_from_consumed_reagents` | 4.11 |
| T16 | `test_craft_reagent_lots_are_consumed` | 4.11 |
| T17 | `test_cut_from_mail_and_unknown_proceeds` | 4.12 |
| T18 | `test_deposit_from_post_not_mail` | 4.13 |
| T19 | `test_deposit_follows_sale_attribution` | 4.13 |
| T20 | `test_earthroot_unsold_is_not_realised_loss` | 4.15, 4.16 |
| T21 | `test_capital_recovered_and_pending` | 4.15, 4.16 |
| T22 | `test_listed_units_count_as_pending_capital` | 4.16 |
| T23 | `test_post_before_purchase_never_uses_new_lot` | 4.17 |
| T24 | `test_identical_buys_same_second_both_kept` | 4.6 |
| T25 | `test_single_realised_figure_across_pages` | todas |
| T26 | `test_estimate_never_labelled_realised` | regla del PO |
| T27 | `test_conservation_per_lot` | todas |
| T28 | `test_break_even_earthroot` | 4.15, I-05 |
| T29 | `test_i05_small_lot_evidence_does_not_validate_big_position` | I-05 |

---

## 8. Encaje con I-05 (validación de objetivos de reventa de posiciones)

I-05 necesita exactamente las magnitudes de la posición de §5.3. Propuesta de "Position check" por
posición abierta, con las fuentes de cada campo:

| Campo de I-05 | Fuente en el modelo |
|---|---|
| Original target | `inv_lot.target_price`, `target_source` (flip / list / manual) y `target_set_at` |
| Acquisition price | `unit_cost` medio ponderado (solo de los lotes `known`) |
| Quantity bought / pending | `bought_units` / `units_open`, con desglose held · listed · in transit |
| Recent volume at target | `flipsupport` con `SHARE × units_open` (no `× lot`) en la ventana del horizonte |
| Liquidity | Demanda q50 de 24 h, y `units_open / demanda` (días para salir) |
| Competing inventory | Unidades en venta ≤ objetivo (`item_kpis.listed_units`, libro de órdenes) |
| Age | `now − acquired_at` del lote más antiguo abierto |
| Lost deposits | `deposits_lost` de la posición |
| Cut | Corte del mercado del lote |
| Accumulated cost | `capital_pending + deposits_lost − net recovered` |
| Break-even | `break_even_unit` |
| Current market | Mediana de las ventas genuinas de 24 h y el precio más bajo ahora |
| Evidence quality | Grado (A/B/C), cobertura, edad del dato y `evidence_units` |

**Regla del tamaño de la evidencia.**

- Cada veredicto de I-05 guarda `evidence_units`, las unidades para las que se calculó: el lote de
  la recomendación o las pendientes en ese momento.
- Si `units_open > evidence_units`, el veredicto no sirve y hay que recalcularlo. Si no se puede
  recalcular, el estado es **"Evidence too small for this position"**.
- `flipsupport` ya exige `SHARE × units` vendidas al objetivo. La posición debe pasar sus
  `units_open`, nunca la cantidad del lote pequeño con la que se validó.
- Ejemplo: 100 uds validadas con 150 ventas ≥ objetivo; luego se compran 4.000 más con la misma
  entrada. Con 4.100 pendientes, 150 < 4.100 y el estado es "Target not supported" o "Evidence too
  small".

Estados propuestos (UI): **Target supported** · **Target not supported recently** · **Evidence too
small for this position** · **Data out of date** · **Below break-even at market** · **Cost unknown —
cannot judge break-even**. Earthroot: "Target not supported recently" (0 de 4.302 a ≥ 1s 45c) y un
mercado de 44c por encima del break-even de 41–42c, por lo que salir a mercado recupera el capital
(**estimación**).

El objetivo del addon (`Data.lua:336-360`, 14 días) debe consultar el estado I-05 exportado por la
app. Si el estado no es `supported`, no se publica en modo flip al objetivo sin aviso (es el mismo
mecanismo que el informe 45 propone para "target not supported").

---

## 9. Orden de corrección y criterio de autorización de Positions

**Bloque 1 — imprescindible antes de Positions (solo app, sin cambios del addon):**

1. Motor único de lotes (M1, M2, M5, M6) a partir de `accounting.cost_basis`, con clave
   `(market, character, item_id, suffix)` y depósitos de la publicación. Corrige F1–F4, F6–F8, F12
   y F16.
2. Clases de procedencia `known`/`unknown`, inventario de apertura (M4) y niveles de confianza
   (§4.17).
3. Capital pendiente con las unidades publicadas (F9) y conservación por lote.
4. Etiquetas y tarjetas (§5.2): quitar "Made in 7 days", "Profit made" con coste 0 y "Money won /
   lost" con capital vivo.
5. Lotes a partir de correos ganados y del libro de oro (M3). Corrige F13 en parte.
6. Las pruebas T01–T29, más el cambio de `test_portfolio.py:14`, que hoy fija el error.

**Bloque 2 — mejora de cobertura (addon):** total y `seq` de compra (F14, F18); registro de correo
entre personajes (F10); eventos de fabricación (F11); historial de fotos de inventario; nivel de
objeto y bonus (F19).

**Criterio de autorización de Positions (propuesto):**

- (a) El bloque 1 está completo y T01–T29 en verde.
- (b) Sobre una copia de los datos reales, la conservación por lote cuadra con `unaccounted = 0`, o
  bien se explica cada caso.
- (c) El cuadre de caja con el libro de oro (`ah_buy`, `ah_deposit`) muestra las diferencias
  visibles.
- (d) Hay métricas de cobertura en la propia pantalla: "% sold units with known cost", "% realised
  at ≥ consistent", "units with unknown cost". Sin umbral mínimo para mostrarse, pero con aviso
  cuando la cobertura sea < 80 %.
- (e) Positions no muestra ninguna estimación sin la palabra "estimate".

Hasta entonces, la recomendación es no autorizar Positions ni las cifras canónicas de Results ›
Overview (UX-011 y UX-019), en línea con la revisión independiente de la auditoría UX
(doc 19, §4.1).

---

## 10. Limitaciones de este informe

- No he leído los datos reales del usuario. Las cifras reales son las del informe 45, y lo que la app
  muestra hoy para Earthroot se ha deducido del código ([Inferido]), no se ha observado.
- Las reproducciones usan bases de datos sintéticas mínimas.
- No he revisado `kpis.py`, `outcomes.py` ni `sellresults.py` línea por línea. Me he basado en sus
  docstrings y en su uso desde `accounting`.
- No he medido el rendimiento de un motor de asignación sobre el histórico completo.
- La viabilidad de los eventos del addon (correo entre personajes, fabricación) depende de la API
  del cliente de WoW Forever. Se ha supuesto por los eventos que el addon ya usa (`MAIL_*`,
  `TRADE_SKILL_ITEM_CRAFTED_RESULT`), sin comprobarla en el juego.
