# 11. Terminología y microcopy

**Estado:** propuesta del 20-12-2026. Auditoría sobre `main` `e010d83` (app 2.0.572). Sin cambios de código.
**Fuentes:** A-07 ([especialistas/A_IA.md](especialistas/A_IA.md)), C §2.2 y C-05 ([especialistas/C_VISUAL.md](especialistas/C_VISUAL.md)), D-08, D-09 y D-10 ([especialistas/D_ECON.md](especialistas/D_ECON.md)), E §3.3 ([especialistas/E_DESKTOP.md](especialistas/E_DESKTOP.md)), B-18 y B-19 ([especialistas/B_UX.md](especialistas/B_UX.md)), el informe [45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §5 y las capturas de [capturas/actual/](capturas/actual/). Backlog: **UX-041** (vocabulario común), además de UX-011, UX-023, UX-025 y UX-026.
**Etiquetas de la columna "Fuente":** `Cap` = visto en captura (base ficticia; nombre del fichero), `Cód` = en el código (citado por el especialista), letra = especialista. El texto propuesto está en **inglés**, como la interfaz.

Reglas generales:
1. **Un concepto, un nombre** en toda la app y en los addons; **un nombre, un concepto**.
2. Las cifras dicen su naturaleza: *expected*, *(est.)*, *paper* o nada si es observada ([06](06_DECISION_ECONOMICA.md) §3).
3. Los botones dicen la acción y, si es en bloque, cuántos elementos ("Queue 7 items").
4. Ningún texto de interfaz cita una pantalla que no exista (test contra `DESTINATIONS`, B-19).
5. Nunca se muestran códigos internos (`low_volume`) ni excepciones de Python.

---

## 1. Navegación

| # | Texto actual | Propuesto | Motivo | Fuente |
|---|---|---|---|---|
| 1 | "In your bags" | "Inventory" | Incluye banco y correo, no solo bolsas | A P8; Cap `sell_bags` |
| 2 | Menú "Database", título "Maintenance" | "Maintenance" (en Data) | Menú ≠ título | A-07; Cód `page_tools.py:33` |
| 3 | Menú "Downloads", título "Download status" | "Downloads" | Un nombre por página | A-07 |
| 4 | "Data & health" | "Data" | Más corto; "health" no dice nada al jugador | 12 (alt. B) |
| 5 | "Sync & health" (se dibuja "Sync _health") | "Addon sync" (y escribir "&&" donde haya "&") | Mnemónico roto; nombre centrado en evidencia | Cap `data_synchealth`; UX-032 |
| 6 | "Validation Center" | Dentro de "Lab" (solo con Developer tools) | Herramienta del Product Owner | Cap `data_validation`; UX-013 |
| 7 | "Explore › Market" | "Market › Items" | Destino con nombre de tarea | 12 (alt. B) |
| 8 | "Auction browser" | "Download history" | Son descargas guardadas, no un buscador | A P6; UX-042 |
| 9 | "Buy list" | "Shopping list" | Es lo que AF-Buy compra (Automatic · Added by you · For crafting) | UX-002 |
| 10 | "Flips" (subpágina con Vendor y Between) | Se mantiene **"Flips"** (pestañas Resale · Vendor · Between auction houses; filtro Held back). Antes se proponía "Deals"; se retira porque el PO nombró Flips como bandeja principal (decisión 2) | Solo cambiaría con aprobación explícita del PO | 12 (alt. B); revisión 19 §3.1 |
| 11 | "Show near misses" | "Show held back" / pestaña "Held back" | Dice por qué no aparecen | D-05; UX-025 |
| 12 | "Results › Gold" | "Gold ledger" | Distingue el libro de todo el oro del beneficio comercial | A P7 |
| 13 | "Results › Profit" | "Profit" con la frase fija "Only auction trading" | Profit ≠ Gold | A P7 |
| 14 | "Crafting", "Crafting Shuffle" (en Buy) | "Craft › Recipes", "Craft › Shuffle", "Craft › Craft list" | Producción, no compra | A P4–P5 |
| 15 | "App accuracy" (en Results) | "Reliability" (resumen en Results › Overview) + "Lab › App accuracy" | Separa al jugador del laboratorio | A P11 |
| 16 | "Follow (watchlist)", "☆ Follow" | "Add to watchlist" / "Watching" | El mismo verbo servía para dos cosas | A-07 |
| 17 | "Follow on paper…" | "Paper trade…" | Ídem | A-07 |
| 18 | "(Settings, Advice)" en la barra de estado | "(Settings › Strategy)" | La pestaña "Advice" no existe | A-07; Cód `main_window.py:655` |
| 19 | "Opportunities", "Portfolio", "Item analysis", "Checks of the method" en textos | Nombres reales de pantalla | Rutas inexistentes | A-07 |
| 20 | Addon: "Opportunities, right-click", "Portfolio, Buy list", "Settings > Price Broker Forever" | "Buy › Flips", "Buy › Shopping list", la ruta real | Textos obsoletos entre app y addon | B-19 |
| 21 | "Pro columns (every table)" | "Analyst columns" (por tabla, en el menú de cabecera) | Solo afectaba a 3 tablas | C-03; UX-020 |
| 22 | F1 → lista de atajos | F1 → ayuda de la página; "Help › Shortcuts" | F1 es ayuda por convención | A-17 |
| 23 | Pestaña de la ficha "Sell" = "posting assistant" en menús | "Post" en ambos sitios | Un nombre | A-07 |

## 2. Decisiones y motivos

| # | Texto actual | Propuesto | Motivo | Fuente |
|---|---|---|---|---|
| 24 | Columna "Recent support" con `supported` | "Evidence" con "✓ Selling at this price" | Código interno en la vista Simple | Cap `buy_flips`; D-05, C-15 |
| 25 | `low_volume` | "✕ Not selling at this price" | Ídem | D-05 |
| 26 | `low_activity` | "? Too few recent sales" | Ídem | D-05 |
| 27 | `stale` | "! Data too old" | Ídem | D-05 |
| 28 | "Bought at resale" (cabecera truncada) | "Sold at resale price, 24 h (est.)" | Lo que se cuenta son ventas inferidas | Cap `buy_flips`; D §2 |
| 29 | "Why not" (mezcla bloqueos y notas) | "Blocked by" + "Note" | "Buy" con "Why not" no vacío confunde | D-10 |
| 30 | "only −2.7 sd under fair value" | "Not cheap enough (needs 3× the usual swing below fair value)" | Jerga estadística | D-10 |
| 31 | "could be chance (false discovery rate)" | "Could be a fluke among many items" | Ídem | D-10 |
| 32 | "Kelly size too small for one unit" | "Stake too small for one unit" | Ídem [Hipótesis de redacción] | D-10 |
| 33 | "No flip now. Fair price 92c." | "No deal now. Recent sales 44c (usual 92c)." | El precio "justo" ancla a un mercado pasado | D §1.10 |
| 34 | "No deal · fair value 92c · z -28.9" | "Held back · recent sales 44c" (z solo en Analyst) | Contradictorio sin explicación | D-18 |
| 35 | Cabecera "Sell at 37c each · 63% chance within 8 h · post for 2 h" junto a "wait: needs 37c, under the min price" | Una sola línea que manda: "WAIT  Price falling and your target has no recent sales." | La ficha se contradice | Cap `item_earthroot_0_sell`; UX-021 |
| 36 | "wait: needs 37c, under the min price" | "Wait: selling in 2 h needs 37c, below your minimum (40c)" | No dice de quién es el mínimo ni cuál es [Hipótesis sobre la semántica exacta] | Cap `item_earthroot_0_sell` |
| 37 | "I want to sell 1 units" | "I want to sell 4,302 units (all you hold)" | Plural roto; por defecto debe ser lo que tienes | Cap `item_earthroot_0_sell`; UX-021 |
| 38 | Icono "!" en "Repost lower" | Chip "REPOST" + "Repost lower to 41c" | "!" es de avisos, no de consejos | C-13 |
| 39 | "Sells in time" | "Sells in 24 h" | "In time" no dice el horizonte | D §1.1 |
| 40 | "Exit (h)" (con valores "2.3 days") | "Back in" (`45 min`, `6 h`, `1.5 d`) | La unidad de la cabecera contradice el valor | C-07 |
| 41 | "Bad case" | "Worst case" (visible en Simple) | Más claro; ver ECO-01 | D-04 |
| 42 | "Confidence" A/B/C sin leyenda | Chip "A" / "B" / "C" con *tooltip* "reliable / approximate / little data" | Letras sin explicación visible | D §1.1 |
| 43 | Watchlist "Max price" / "Min price" | "Sells in 8 h at" / "Alert when below" | "Max price" se lee como precio de compra | D-15; UX-033 |
| 44 | "Lowest now", "Lowest price", "Lowest listed", "Lowest of others", "Buy now" | "Cheapest now" ("Cheapest of others" si excluye lo tuyo) | Seis nombres para un dato | C §2.2 |
| 45 | "Pay at most", "Most to pay", "Broker Buy limit" | "Pay at most" | Tres nombres | C §2.2 |
| 46 | "Sells in 100%" / "0%" | "> 99 %" / "< 1 %" | Exagera la certeza | Cap `buy_flips`; C-06 |

## 3. Conceptos de dinero

| # | Texto actual | Propuesto | Motivo | Fuente |
|---|---|---|---|---|
| 47 | "Net profit" (Flips) | "Expected profit" (en L1: "Gain after cut", con "expected" en la cabecera) | Es una esperanza, no un hecho | D-09 |
| 48 | "Expected gold" (Today) | Dos columnas: "Gain after cut" y "Value" | Mezcla valor del stock, EV de repost y beneficio de flip | Cap `today_today`; C-02 |
| 49 | "Price" (Today) | "Unit price" | No dice que es por unidad | C-02 |
| 50 | "Made in 7 days" | "Cash flow, 7 days" | Es flujo de caja: comprar parece perder | Cap `today_today`; D-08 |
| 51 | "Profit made" | "Realised profit" | Cifra canónica (FIFO) | Cap `sell_bags`; UX-011 |
| 52 | "Not yet made" (en verde) | "Paper value over cost" (en gris) | Se lee como oro seguro | Cap `sell_bags`; UX-023 |
| 53 | "Holdings worth", "Worth (after cut)" | "Paper value" / "Paper value (after cut)" | Valor teórico | D-07 |
| 54 | Tarjeta "Worth selling" (Today) | "Paper value in your bags" | Ídem | Cap `today_today` |
| 55 | "Stock value" (My flips) | "Paper value of the rest" | Ídem | D §1.4 |
| 56 | "If stock sells" | "If the rest sells at target" | Dice el supuesto | D §1.4 |
| 57 | "Profit" (Between auction houses) | "Profit if all sell" | Otra semántica que "Net profit" | D §1.3 |
| 58 | "Margin" (Crafting = beneficio / coste), "Margin %" (Shuffle), "Profitability" | "Return" | Es un ROI; "margin" sugiere otra fórmula | C-05 |
| 59 | "Result" (dinero en Paper trades y Today › days) | "Profit / loss" o "Cash flow"; "Status" para texto | Un nombre para dos tipos | C §2.2 |
| 60 | "Cost" (Flips) | "Cost" + nota "Deposits not included" | El capital necesario se infraestima | D §6 y §7 (E-12 económico) |
| 61 | "Usual sale price: median of genuine sales" | "Median sale (est.)" | Son ventas inferidas, no "genuine" | D §2 |
| 62 | "Gold made, 7 days" | "Gold from sales, 7 days (mailbox)" | Distinguirlo del "Expected gold" contiguo | D §1.7 |
| 63 | (no existe) | "Capital at work" | Exposición total, hoy repartida | D §6; A P9 |

## 4. Frescura y sincronización

| # | Texto actual | Propuesto | Motivo | Fuente |
|---|---|---|---|---|
| 64 | "Prices sent to the addon: never yet." | "Not sent to game yet" | Tercera señal de la barra | Cap `today_today` |
| 65 | "Prices sent to the addon: 14:05 (x min ago), N item(s)" | "Written to Data.lua 14:07 — type /reload"; "Loaded in game" solo con el futuro PR D | No dice si el juego lo cargó | E-11; UX-008 |
| 66 | *Tile* "Download API never · no download yet" junto a "Data: 06:46" | "Data 12 min" (una sola señal) | Dos señales contradictorias | Cap `today_today`; UX-009 |
| 67 | "⚠ Old data" (rojo) | "Data 3 h 40 min old" (ámbar, con edad) | Dice cuánto | C-17 |
| 68 | "Import in-game" | "Import from game" | También importa Price Broker, no solo escaneos | E §3.3 |
| 69 | "Send to Price Broker now", "Send to addon", "Send prices now" | "Send to game" | Cuatro nombres para una acción | B-18 |
| 70 | "Added to the sell queue…" | "Added to the sell queue of PvE Horde (live price)" | Dice la casa y el modo de precio | E-14 |
| 71 | Tarjeta "To fix – · open My auctions" | "To fix: checking…" → "To fix 2 · checked 14:05" | Hoy exige abrir otra página | Cap `today_today`; UX-007 |
| 72 | Tarjeta "In game" con solo HH:MM | "In-game scan Dec 19 22:40" | Un escaneo de ayer parece de hoy | E-23 |
| 73 | Pie "Showing: PvE Horde auction house" | Chip "PvE Horde · EU ▾"; si no es la tuya: "Viewing PvE Alliance — not your house" | Contexto escondido | Cap (pie); UX-014 |
| 74 | "Receipt loaded by the addon" (etapa 7) | "Loaded in game" (cuando exista el PR D; hoy va a Data › Addon sync como detalle técnico) | Jerga de evidencia | Cap `data_synchealth` |
| 75 | "[?] Arrives in G3" | Ocultar el indicador hasta que exista | Marcador de desarrollo | Cap `results_accuracy` |
| 76 | Subtítulo "Where your saved files, evidence, receipts and scans are…" | "Is everything flowing between Blizzard, the game and the app?" | Pregunta del jugador | Cap `data_synchealth` |
| 77 | Precio de cola sin modo ni fecha | "Live" / "Minimum" / "Manual · set 3 d ago" | Procedencia y edad | Informe 45 §5.2 |
| 78 | Addon: "Flip: resell at 1s 46c" (verde, 14 días) | "Flip target 1s 46c (bought 18 Dec) — recent sales 44c" (ámbar cuando no hay soporte) | Ancla sin aviso | D §5.c |

## 5. Errores y estados vacíos

| # | Texto actual | Propuesto | Motivo | Fuente |
|---|---|---|---|---|
| 79 | "Analysing my auctions failed: unsupported operand type(s) for /: 'NoneType' and 'int'" | "Could not analyse your auctions. Advice may be incomplete. [Open log]" | Excepción cruda | Cap (barra de estado); UX-026 |
| 80 | "Last try failed: …" (naranja fijo) | "[X] Saved, but Data.lua could not be written: <reason>. [Retry now]" | Estado sin acción | E §3.4 |
| 81 | "In-game scans failed: …" | "Could not import from the game: <reason>. [Retry] [Open log]" | Ídem | E §3.4 |
| 82 | "No flip now. Tick "Show near misses"… or lower the thresholds in Settings, Flipping." | "No flips pass every check now. 3 are held back. [Show held back]" | Invita a relajar el control que salvó oro | D-05; UX-025 |
| 83 | (Data.lua no escrito, sin aviso en la página) | "Your changes are saved in the app, but Data.lua could not be written." | Hoy no hay aviso | Maqueta [B_syncerr](maquetas/png/B_syncerr.webp) |
| 84 | Instalar addons sin token → lleva a Settings | "Addon updates need a GitHub token while the addons are private. [How to get one]" | Fricción sin explicación | E-22 |
| 85 | Celdas vacías o "0" cuando no hay estimación | "—" + *tooltip* "Not estimated: <reason>" | 0 parece un dato | C §5.5 |

## 6. Botones y acciones

| # | Texto actual | Propuesto | Motivo | Fuente |
|---|---|---|---|---|
| 86 | "Add the Sell rows to the sell queue" (primario, sin confirmar) | "Review sell list…" → diálogo → "Queue 7 items" | Acción en bloque sin control | Cap `today_today`; UX-001 |
| 87 | "Add to sell queue" (ficha) | "Add to sell queue (live price)" | Dice el modo | Informe 45 §5.4 |
| 88 | "Add all to the buy list" (primario) | "Add all 5 to shopping list…" (secundario, con resumen) | Lote sin revisión | C-16 |
| 89 | "Add to the buy list..." en una fila Skip | "Add to shopping list anyway…" + motivo | Override sin aviso | D-02; UX-003 |
| 90 | "Analyse again" (primario) | "Refresh" (secundario) | Un refresco no es la siguiente acción | C-19 |
| 91 | "Save settings" | "Save 4 changes" (con diff) | Dice cuánto cambia | E-16; UX-017 |
| 92 | Diálogos "Yes" / "No" | Botón con la acción: "Clear 12 items", "Delete purchase", "Quit anyway" | Regla del sistema de diseño | E-20; UX-018 |
| 93 | "Clear the queue" | "Clear 12 items…" (con confirmación) | Borra sin confirmar | C-16 |
| 94 | "Delete" (compra) | "Delete purchase…" | Altera el FIFO | C-16 |
| 95 | "Stop following" | "Remove from watchlist" + "Undo" | Coherente con "watchlist" | A-07 |
| 96 | "Install / update both addons" | "Update addons…" (con versión de → a) | Instala sin confirmar | E §2.4 |
| 97 | TradeDialog "Price paid per unit" prellenado con Pay at most | "Price you paid" (vacío o con el último precio real) | Coste FIFO erróneo | B-14; UX-022 |
| 98 | Asistente de configuración "Close" (marca `setup_done`) | "Finish later" / "Done" | Cerrar ≠ terminar | UX-034 |

---

## 7. Glosario canónico

Va en **Help › Glossary** y en los *tooltips* de cabecera. Definiciones en inglés, como la interfaz.

| Término | Definition (UI text) | Dónde se usa | No confundir con |
|---|---|---|---|
| **Realised profit** | "Money from sales, minus what those units cost (first bought, first sold), the auction house cut and deposits. Only what has actually sold." | Results › Overview, Profit, Today | Cash flow |
| **Cash flow** | "Gold in minus gold out in the period. Buying stock lowers it even if you have lost nothing yet." | Today ("Cash flow, 7 days"), Profit | Realised profit |
| **Paper value** | "What your unsold items would bring at today's reference price, after the cut. Not gold until it sells." Siempre en gris y con la fuente del precio | Inventory, Positions, My flips | Realised profit |
| **Capital at work** | "Gold you have spent on items you have not sold yet, at what you paid." | Results › Overview, Positions | Paper value |
| **Gain after cut** | "What you are expected to earn on this action after the 5 % auction house cut and deposits. An estimate." | Today, Flips, panel L2 | Value (lo que vale el stock) |
| **Expected profit** | "Average result if you made this trade many times: it already counts the chance that it does not sell." | Flips (Analyst), Budget picker | Gain after cut observado |
| **Worst case** | "What you lose if it goes wrong: the units that do not sell are valued at recent sales." | Flips, Budget picker | — |
| **Confidence A / B / C** | "A: reliable data. B: approximate. C: little data — treat with care." | Chip en Flips, Today, ficha | Probabilidad de venta |
| **Held back** | "Looks cheap, but failed a safety check (for example, its resale price has not sold recently). Not prepared for the addon unless you add it anyway." | Flips, filtro Held back (no es otra bandeja; sin beneficio) | Skip por falta de margen |
| **Live price** | "Price Broker decides the price at the auction house with live data. It can still say WAIT." | Sell queue (modo por defecto) | Precio de la app |
| **Minimum price** | "Live price, but never below the minimum you set." | Sell queue | Floor del modelo |
| **Manual price** | "Your exact price. The game shows it as your price, with the live advice next to it, and shows how old it is." | Sell queue | Precio sugerido por la app (que ya no es un modo, informe 45 §5.2) |
| **Saved / Written to Data.lua / Loaded in game** | "Saved: kept in the app. Written: the app wrote Data.lua; type /reload so the game reads it. Loaded: the game reported it loaded the file (future, needs PR D)." | Barra de contexto, Data › Status | "Sent to game" (no se usa: no hay evidencia) |
| **Prepared for addon** | "Exactly what the next Data.lua will contain for AF-Buy." | Shopping list (vista B1) | "Sent" |
| **Add anyway** | "Your manual exception to a negative recommendation. The block reason stays with the entry." | Flips › Held back | Recomendación |
| **Est.** | "Counted from auction house scans, not seen directly." | Cabeceras de ventas inferidas | Observed |
