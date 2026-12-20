# B. UX y diseño de interacción — Auction Forever 2.0 (main `e010d83`)

Especialista B (UX & Interaction Design). Prefijo de hallazgos: **B-**.
Fuente: solo el código del repositorio (no había capturas en `/home/user/uxaudit/shots/`
durante el trabajo: carpeta vacía). Por tanto **ninguna afirmación está marcada
[Verificado en captura]**; todo lo que no es lectura directa del código va como
**[Hipótesis]**. Los clics son **estimaciones derivadas del código** (contando clics de
ratón/teclas necesarios en el camino feliz), no mediciones.

Leyenda de tipos de problema en los journeys: **NAV** = problema de navegación/interacción;
**CF** = *carencia funcional*; **ECO** = *posible problema económico* (fuera de alcance de
corrección, listado aparte en §5).

---

## ALERTA (posible pérdida de oro ahora mismo)

1. **El juego recibe automáticamente una lista de compra que el jugador no ve en la app
   y que ignora sus filtros y su presupuesto** (B-01, P0). `flipping.AUTO_BUY_LIST = True`
   por defecto (`flipping.py:50`, `tuning.py:590-593`) y `broker_export.shopping()` envía
   a la pestaña Buy de Price Broker **cada** `flip_ok = 1` de **todos** los mercados, de
   **cualquier** grado de confianza (A, B y C), con `flip_units` completos
   (`broker_export.py:253-272`). En la app, Buy > Flips oculta el grado C por defecto
   (`page_lists.py:42-47`, `market.py:310-322`), el Budget picker no limita lo enviado
   (`page_lists.py:316-327` solo afecta a `my_shopping`) y Buy > Buy list declara que esas
   entradas "no son parte de esta lista" (`page_portfolio.py:388-389`). El incidente
   Earthroot (4.302 unidades compradas a partir de un flip de la lista automática,
   `docs/audit/44_FLIP_RECENT_SUPPORT.md` §1-2) es exactamente este camino. **[Verificado
   en código]**; el impacto en oro está documentado en el doc 44.
2. **El botón principal de Today pone hasta ~30 artículos en la cola de venta con un
   precio explícito que sustituye al de Price Broker, sin vista previa ni confirmación**
   (B-03, P0). `_queue_all` (`page_home.py:158-170`) añade todas las filas Sell y las de
   Repost con `price = h["price"]` = `price_24h_80` (`portfolio.py:161`), incluso de
   objetos que la propia app aconseja *Wait* (no se mira `sell_when`), de objetos en banco
   o correo y de subastas **todavía publicadas** (filas Repost/Let it expire). **[Verificado
   en código]**; que el precio de 24 h sea peor que el recomendado en casos concretos es
   **[Hipótesis]** razonable (la app calcula aparte `rec_price` con calibración y timing).
3. **Today puede no mostrar las subastas que hay que corregir** (B-02, P0/P1). Las filas
   *Repost lower / Priced low*, la tarjeta *To fix* y el badge de *Sell* salen de
   `shared.my_summary`, que **solo** se calcula cuando el usuario abre Sell > My auctions
   (`page_myauctions.py:204-215, 323-331`; nadie más llama a ese análisis, `grep`). Tras
   arrancar, Today muestra "–, open My auctions" y ninguna fila de reposteo; tras cada
   descarga los datos de My auctions de Today quedan congelados en la última visita.
   **[Verificado en código]**.

---

## 1. Rúbrica de puntuación 0–10

| Criterio | 0 | 3 | 5 | 7 | 10 |
|---|---|---|---|---|---|
| Claridad | No se entiende qué es ni qué muestra | Propósito adivinable leyendo ayuda | Propósito claro, términos opacos | Propósito y casi todos los términos claros | Todo autoexplicativo para el usuario objetivo |
| Facilidad de uso | No se puede completar la tarea | Solo con ayuda externa o ensayo/error | Se completa con fricción notable | Se completa con poca fricción | Sin fricción, sin aprendizaje |
| Eficiencia | Tarea imposible o >3× pasos necesarios | Muchos pasos/cambios de pantalla redundantes | Pasos aceptables con rodeos | Camino corto, algún paso sobrante | Mínimo de pasos, acciones en bloque, atajos |
| Jerarquía visual | Todo pesa igual; nada guía la vista | El foco está en lo secundario | Hay un foco pero compite con ruido | Foco claro, secundarios agrupados | Lectura en Z evidente, 1 acción primaria |
| Consistencia | Patrones contradictorios | Varios nombres/comportamientos distintos para lo mismo | Mayoritariamente consistente con excepciones visibles | Consistente salvo detalles | Idéntico patrón y vocabulario en toda la app |
| Soporte a la decisión | Datos sin interpretar | Datos con alguna pista | Recomendación sin razón ni confianza | Recomendación + razón + confianza | Recomendación, razón, confianza, alternativa y consecuencia |
| Prevención de errores | Acciones destructivas/caras sin aviso | Avisos inconsistentes | Avisos en lo grave, valores por defecto dudosos | Confirmación/undo en lo relevante | Errores imposibles por diseño + undo |
| Accesibilidad | Solo ratón, solo color, texto ilegible | Graves carencias (foco, color) | Usable con limitaciones | Teclado + no solo color, buen contraste | Cumple WCAG AA de facto |
| Descubrimiento | Funciones ocultas sin pista | Se descubren por menú contextual o ayuda larga | Visible pero ambiguo | Visible y etiquetado | Se descubre en el flujo natural |

---

## 2. User journeys J01–J28 (reconstruidos del código; clics = estimación)

> Convención: "Clics" cuenta clics/teclas del camino feliz suponiendo que el usuario sabe
> dónde ir. "Pantallas" = cambios de página/pestaña/diálogo. "App↔juego" = cambios de
> ventana entre la app y WoW. Todas las secuencias son **[Verificado en código]** salvo que
> se indique; el comportamiento real en pantalla es **[Hipótesis]** mientras no haya
> capturas.

### J01 — Primera instalación y configuración
| Campo | Contenido |
|---|---|
| Inicio / objetivo | Primer arranque sin API keys → app descargando y addons instalados |
| Secuencia actual | Wizard se abre solo si faltan keys (`page_settings.py:1197-1208`) y a la vez la ventana va a Settings si hay problemas (`app.py:749-752`). Paso 1 AddOns (Find/Browse), paso 2 **GitHub token** + "Install both addons", paso 3 Client ID/secret/Region en develop.battle.net, paso 4 entrar al juego, abrir la AH, `/reload`, "Look for my scan now" (`setup_wizard.py:33-246`) |
| Clics (est.) | ~18–25 + crear cliente Battle.net y token GitHub fuera de la app |
| Pantallas | 4 pasos + navegador externo ×2 + juego |
| App↔juego | 1–2 |
| Memorizar | Client ID/secret, token GitHub, `/reload` |
| Decisiones | Instalar puente TSM, región |
| Fricciones | Token GitHub (concepto de desarrollador) obligatorio para instalar addons (`setup_wizard.py:95-110`); paso 2 nunca valida (Next siempre activo); cerrar el wizard en el paso 1 marca `setup_done = True` (`setup_wizard.py:268-276`) y no vuelve a abrirse solo si las keys ya existían; no hay paso de personajes ni explicación de qué hace cada addon en el juego |
| Errores / consecuencia | Addons no instalados → Today vacío de bolsas y subastas sin que nada lo diga en Today (solo el empty state genérico) |
| Ideal | Wizard de 3 pasos con verificación verde por paso, instalación de addons sin token (release pública o paquete incluido), checklist final persistente en Today ("Setup 3/4: scan once in game") |
| Reducción | ~30–40 % de pasos; elimina 1 web externa |
| Aceptación | Un usuario nuevo llega a "datos + addons OK" sin conocer GitHub; Today muestra el estado de setup hasta completarlo |
| Tipo | NAV + CF (estado de setup persistente) |

### J02 — Abrir la app y entender qué hacer hoy
| Campo | Contenido |
|---|---|
| Inicio / objetivo | Arranque → saber qué es lo más valioso ahora |
| Secuencia actual | Abre en la última página visitada (`main_window.py:160-161`), no necesariamente Today. En Today: línea de push de precios, notice, 5 tarjetas, tabla "What to do now" (`page_home.py:71-148`) |
| Clics (est.) | 0–1 (Ctrl+1) |
| Pantallas | 1 |
| App↔juego | 0 |
| Memorizar | Que *To fix* exige visitar My auctions |
| Decisiones | Qué fila atacar primero |
| Fricciones | Sin visita previa a My auctions no hay filas de reposteo (B-02); el orden mezcla valor de stack (Sell) con beneficio neto (Buy) (`page_home.py:59`, B-06); alertas viejas acumuladas (B-17) |
| Errores | Ignorar subastas socavadas; vender en vez de comprar el flip mejor |
| Ideal | Today siempre abre al arrancar (o "Open on Today" por defecto), con bloques separados "Fix now / Sell / Buy / Watch" y un "Next best action" |
| Reducción | 1 clic; sobre todo reducción cognitiva |
| Aceptación | Con datos de prueba, Today muestra reposteos sin haber visitado My auctions; los bloques no mezclan unidades de valor |
| Tipo | NAV + CF |

### J03 — Comprobar que los datos son frescos/fiables
| Campo | Contenido |
|---|---|
| Secuencia actual | Mirar: luz de página (estado de procesamiento, no edad: `freshness.py:15-25, 230-240`), barra de estado "Data: …" roja a 90 min (`main_window.py:645-655`, `alerts.py:3`), tiles del sidebar (naranja a 2 intervalos, `syncstate.py:25-27`), línea "Prices sent to the addon" (Today), tarjeta *In game* (naranja a 6 h, `page_home.py:247-249`) |
| Clics (est.) | 0 + hover de 2–3 tooltips |
| Memorizar | Qué significa cada color en cada sitio |
| Fricciones | Cinco indicadores con umbrales distintos; la luz verde no garantiza datos recientes y la roja significa "recalculando", no "malo" (B-09) |
| Errores | Confiar en datos viejos con luz verde; desconfiar de datos buenos con luz roja |
| Ideal | Un único "Data trust" en cabecera global: edad API, edad in-game, último envío al addon, con un estado agregado |
| Reducción | De 5 lugares a 1 |
| Aceptación | Con datos de 10 h y sin jobs en marcha la cabecera no está en verde |
| Tipo | NAV |

### J04 — Actualizar datos de la API
| Campo | Contenido |
|---|---|
| Secuencia | Tile "Download API" (siempre visible) o Ctrl+D o Data & health > Downloads > "Download now". Si ya corre, el tile lleva a Downloads (`main_window.py:843-850`) |
| Clics | 1 |
| Fricciones | Ninguna grave; el feedback es la barra de estado y el tile. Buen diseño |
| Ideal | Igual; añadir ETA |
| Tipo | — (preservar) |

### J05 — Importar información del addon
| Campo | Contenido |
|---|---|
| Secuencia | En el juego `/reload` o logout → la app mira cada 5 min o tile "Import in-game" (`main_window.py:852-860`) |
| Clics | 1 en app + `/reload` en juego |
| App↔juego | 2 |
| Memorizar | Que WoW solo escribe en `/reload`/logout (repetido en muchos textos) |
| Fricciones | No hay confirmación en Today de "lo nuevo importado" (cuántas ventas, compras, bolsas) |
| Ideal | Toast "Imported: 12 sales, 3 purchases, bags of 2 characters" con enlace |
| Tipo | NAV |

### J06 — Encontrar un flip rentable
| Campo | Contenido |
|---|---|
| Secuencia | Sidebar Buy (badge = todos los flips de todos los grados, `market.py:371-375`) → Flips (filtro A/B por defecto) → ordenar por Net profit → doble clic para ficha |
| Clics | 2–4 |
| Fricciones | Tres recuentos distintos (badge, tarjeta Today = top 10 A/B `page_home.py:217,236`, página) (B-07); sin filtro por texto, coste máximo o beneficio mínimo en la página; Budget picker bajo un splitter (`page_lists.py:183-188`) |
| Errores | Creer que hay N flips cuando el juego recibirá otros (B-01) |
| Ideal | Filtros rápidos "Fits my gold", "Min profit", búsqueda; badge = mismo número que la página |
| Reducción | 1–2 clics y menos confusión |
| Tipo | NAV + ECO (B-01) |

### J07 — Evaluar riesgo/liquidez de una oportunidad
| Campo | Contenido |
|---|---|
| Secuencia | En Flips: columnas *Sells in time*, *Recent support*, *Bought at resale*; riesgo (*Bad case*, *Exit (h)*, *Signal (z)*) solo con "Pro columns"; ficha → Analysis (scroll largo) |
| Clics | 3–6 |
| Memorizar | Significado de z, CVaR, Kelly, half-life |
| Fricciones | Riesgo oculto en vista Simple; la confianza (grade) es columna Pro (`page_lists.py:98`); no hay "semáforo de riesgo" por fila |
| Ideal | Columna Simple "Risk" (Low/Med/High) con tooltip de causas (support, exit, bad case) |
| Tipo | NAV |

### J08 — Preparar una compra y pasarla al addon
| Campo | Contenido |
|---|---|
| Secuencia | Flips → clic derecho → "Add to the buy list..." → diálogo (units/price/resell) → OK; o Budget picker → "Add all to the buy list". Envío: "with the next export" (sin botón en Buy list) → juego `/reload` → pestaña Buy |
| Clics | 4–6 por artículo; 3 en bloque |
| App↔juego | 2 |
| Memorizar | Que además de su lista el juego trae todos los flips automáticos |
| Fricciones | Acción solo en menú contextual (descubrimiento); no se sabe cuándo sale el próximo export; lista automática invisible (B-01) |
| Errores | Comprar unidades/artículos no revisados (Earthroot) |
| Ideal | Buy list = "What the game will offer you" con secciones *Added by you* / *Automatic flips* (excluibles) / *Crafting*, total de oro, botón "Send to game now" |
| Tipo | NAV + CF + ECO |

### J09 — Registrar/verificar la compra
| Campo | Contenido |
|---|---|
| Secuencia | Automático desde Price Broker; manual: Flips → clic derecho → "Record a purchase..." (precio prellenado con *Pay at most*, `page_portfolio.py:66-68`) o Buy > Purchases > "Record a purchase..." que exige fila seleccionada en Holdings/Profit by item, pestañas **ocultas** en ese destino (`page_portfolio.py:392-397`, `main_window.py:52`) |
| Clics | 3–5; el botón de Purchases falla siempre en el flujo normal |
| Fricciones | Botón muerto (B-12); prellenado erróneo (B-14); borrar compra sin confirmación (B-13) |
| Errores | Coste base erróneo → beneficio erróneo en Profit/My flips |
| Ideal | Diálogo con buscador de artículo, precio vacío obligatorio, importado vs manual distinguido |
| Tipo | NAV + CF |

### J10 — Ver inventario disponible para vender
| Campo | Contenido |
|---|---|
| Secuencia | Sell > In your bags (Holdings) con combo de personaje |
| Clics | 2 |
| Fricciones | La página muestra tarjetas de Profit/Cash flow/Paper trades y combo Period irrelevantes (`page_portfolio.py:92-117`); no distingue lo ya en cola/publicado; sin antigüedad ni recomendación por fila |
| Ideal | Holdings con columnas *Advice* (Sell now / Wait / Stuck), *In queue*, *Listed*, *Age* |
| Tipo | NAV + CF |

### J11 — Decidir precio, duración y tamaño de stack
| Campo | Contenido |
|---|---|
| Secuencia | Ficha → pestaña Sell: spinbox "I want to sell" (empieza en 1 y conserva el valor del artículo anterior, `page_item.py:274-278, 342-367`) → tabla 2/8/24 h + "Most gold per hour" → "Try a price" |
| Clics | 4–6 |
| Memorizar | El precio elegido, para teclearlo en el juego o confiar en Broker |
| Fricciones | Cantidad por defecto errónea (B-05); no hay acción "queue at this price"; el botón "Add to sell queue" de cabecera usa el precio de Broker, no el simulado; tamaño de stack no se aconseja |
| Errores | Precio para 1 unidad aplicado a 400 |
| Ideal | Qty = unidades que tienes; botón "Queue N at X for Yh" en la fila elegida |
| Tipo | NAV + CF |

### J12 — Preparar cola de venta y usarla en el juego
| Campo | Contenido |
|---|---|
| Secuencia | Añadir desde Today (botón o menú), My auctions, In your bags o ficha → Sell > Sell queue → "Send to Price Broker now" → juego `/reload` → pestaña Price Broker |
| Clics | 2–3 por artículo + 1 envío |
| Fricciones | Cola no editable (ni unidades, ni precio, ni orden pese a la columna "#", `page_sellqueue.py:25-37`); "Clear the queue" sin confirmación; no muestra si el artículo está en bolsa |
| Errores | Precios explícitos del botón de Today (B-03) |
| Ideal | Cola editable inline, reordenable, con "Expected gold" total y aviso de artículos no en bolsa |
| Tipo | NAV + CF |

### J13 — Revisar subastas activas y detectar las que requieren intervención
| Campo | Contenido |
|---|---|
| Secuencia | Sell > My auctions (lanza el análisis) → pestaña Listed now ordenada por tono → seleccionar fila para leer "why" |
| Clics | 2–3 |
| Fricciones | Análisis solo al abrir (B-02); la selección y el "why" se pierden en cada refresco automático (`page_myauctions.py:356` sin `keep`) (B-10); tabla vacía sin empty state |
| Ideal | Análisis en segundo plano tras cada descarga/import; filtro "Needs attention" por defecto |
| Tipo | NAV + CF |

### J14 — Decidir mantener/cancelar/repostear/dejar expirar
| Campo | Contenido |
|---|---|
| Secuencia | My auctions → leer Decision + why → ir al juego y cancelar a mano → volver a publicar (cola o Broker) |
| App↔juego | 2+ |
| Memorizar | Qué subastas cancelar (la app no genera lista de cancelación; el addon no la soporta, `grep CancelAuction` solo en hooks) |
| Fricciones | La decisión "Repost lower" no tiene acción completa (B-15) |
| Ideal | "Cancel list" enviada al addon + re-post automático en cola tras cancelar |
| Tipo | **CF** |

### J15 — Precio e historial de ventas de un artículo
| Campo | Contenido |
|---|---|
| Secuencia | Ctrl+F → nombre → Enter → ficha → Price chart (rango) / Analysis (My results) |
| Clics | 3–5 |
| Fricciones | Historial propio (mis ventas de ese artículo) disperso: Analysis "My results", My auctions > My results (30 días), Gold > Top items |
| Ideal | Pestaña "My history" en la ficha |
| Tipo | NAV |

### J16 — Buscar un artículo desde cualquier pantalla
| Campo | Contenido |
|---|---|
| Secuencia | Ctrl+F (global) → 2+ letras → completer → Enter (`main_window.py:395-423`) |
| Clics | 2 + escritura |
| Fricciones | Mínimas. No busca páginas/ajustes. **Preservar** |
| Tipo | — |

### J17 — Crear/gestionar una alerta de precio
| Campo | Contenido |
|---|---|
| Secuencia | Ficha → "☆ Follow" → "Alert..." → diálogo; gestionar en Buy > Watchlist |
| Clics | 4–5 |
| Fricciones | Texto del diálogo obsoleto ("chosen at the top", "on Home", `page_item.py:72-73`); alertas solo se comprueban en el mercado mostrado; lista de alertas en memoria, nunca se limpia (`core.py:312-324`); clic en la notificación de flips abre Watchlist (`app.py:657`) |
| Ideal | Bandeja de alertas con estado (new/seen/expired) y mercado explícito |
| Tipo | NAV + CF |

### J18 — Oportunidad de crafteo
| Campo | Contenido |
|---|---|
| Secuencia | Buy > Crafting → filtros (Profession, Known, Only profitable, búsqueda, rangos) → seleccionar recetas → nº de crafts → "Add to craft list" → "Send to addon" → juego |
| Clics | 6–10 |
| Fricciones | Subtítulo de ~20 líneas tras "More" (`page_crafting.py:45-66`); significado de filas verdes/naranjas solo por color |
| Tipo | NAV |

### J19 — Crafting shuffle
| Campo | Contenido |
|---|---|
| Secuencia | Buy > Crafting Shuffle → filtros → fila → clic derecho "Open on the Crafting page" (rellena búsqueda) → añadir a craft list allí |
| Clics | 6–9; 1 salto de página |
| Fricciones | No se puede añadir a la craft list desde Shuffle; "Margin at 80 %" vs "Profit at 80 %" |
| Ideal | "Add to craft list" en Shuffle |
| Tipo | NAV |

### J20 — Oro ganado hoy/semana/mes
| Campo | Contenido |
|---|---|
| Secuencia | Hay ≥6 cifras: Today "Made in 7 days" (= cash flow, resta compras, `page_home.py:230-235`), Results > Profit "Profit made" (FIFO) y "Cash flow", My auctions "Gold made, 7/30 days" (mailbox), Selling results "Net earned", My flips "Money won / lost", Gold "Net"/"Earned" |
| Clics | 2–4, pero ¿cuál es la respuesta? |
| Fricciones | Sin definición única (B-08); periodo de Today fijo a 7 días |
| Errores | Pensar que se pierde dinero tras invertir (cash flow negativo etiquetado "Made") |
| Ideal | Results > Overview con Hoy/7d/30d: Realised profit, Cash flow, Net worth change, enlazando a la definición |
| Tipo | NAV + ECO (definición de métrica) |

### J21 — Qué artículos/estrategias ganan más
| Campo | Contenido |
|---|---|
| Secuencia | Profit by item (solo artículos con compras registradas), Gold > Top items, Selling results "By price mode" |
| Fricciones | No hay desglose por estrategia (flip / craft / farm / reventa entre AH) |
| Tipo | **CF** |

### J22 — Resultado completo de un flip
| Campo | Contenido |
|---|---|
| Secuencia | Results > My flips → fila (cost, sold, left, deposits, result, stock value, if stock sells) |
| Clics | 2–3 |
| Fricciones | Buena tabla; ausencia de drill-down a ventas/posts concretos de ese flip |
| Tipo | NAV (menor). **Preservar** columnas Result vs If stock sells |

### J23 — Mercancía estancada / inversiones problemáticas
| Campo | Contenido |
|---|---|
| Secuencia | No existe vista. Pistas sueltas: My auctions "Unsold in a row" (Pro), My flips estado "unsold", ficha "When to sell" = stuck |
| Fricciones | El usuario debe cruzar 3 páginas |
| Tipo | **CF** (B-16) |

### J24 — ¿Son fiables las recomendaciones?
| Campo | Contenido |
|---|---|
| Secuencia | Results > App accuracy (5 pestañas: Market data, Forecasts, Strategy, Economic performance, Model Lab) + Selling results "Promised vs achieved" + Validation Center |
| Clics | 2–6 |
| Fricciones | Información de nivel analista; ninguna señal de confianza en Today ni junto a cada recomendación (más allá del grade Pro) |
| Ideal | Línea en Today: "Last 30 days: sell chances promised 80 %, achieved 74 % · flips 12/15 profitable" con enlace |
| Tipo | NAV |

### J25 — Diagnosticar y arreglar un problema de sync
| Campo | Contenido |
|---|---|
| Secuencia | Tiles del sidebar → Data & health > Sync & health (HTML) / In-game scans / Log / Downloads |
| Clics | 2–4 |
| Fricciones | 6 subpáginas en Data & health; el diagnóstico está en HTML no accionable salvo enlaces; textos del addon apuntan a rutas inexistentes ("Settings > Price Broker Forever", `Data.lua:36`, `SyncUI.lua:295`) |
| Ideal | Sync & health como primera subpágina con "Fix" por problema |
| Tipo | NAV |

### J26 — Cambiar mercado/personaje/contexto
| Campo | Contenido |
|---|---|
| Secuencia | Mercado: Settings (Ctrl+7) → Advanced → pestaña Window → "Auction house shown now" (el combo fue sacado de la barra superior, `main_window.py:308-326`, `page_settings.py:298-301`). Personaje: filtros por página (Bags, Gold, Crafting), no globales |
| Clics | 4–5 para mercado |
| Fricciones | Contexto escondido; el pie del sidebar solo informa |
| Ideal | Selector en la barra superior (mercado) + filtro global de personaje |
| Reducción | 4→1 clic |
| Tipo | NAV (B-11) |

### J27 — Recuperarse de datos ausentes/viejos
| Campo | Contenido |
|---|---|
| Secuencia | Notice de Today ("Download now (Ctrl+D)") si >90 min; empty states por tabla |
| Fricciones | Las recomendaciones siguen visibles y accionables con datos viejos (no se atenúan); el botón "Add the Sell rows…" sigue activo |
| Ideal | Con datos viejos: banner + acciones de compra/venta deshabilitadas o con confirmación |
| Tipo | NAV + prevención de errores |

### J28 — Significado de una métrica desconocida
| Campo | Contenido |
|---|---|
| Secuencia | Tooltip de cabecera de columna → "Formulas & methodology, section N" → Help (página HTML sin buscador ni índice clicable desde el tooltip) ; glosario en App accuracy > pestaña de aprendizaje (`page_checks.py:303`) |
| Clics | 3–6 + scroll |
| Fricciones | Glosario escondido; sin enlace profundo |
| Ideal | "?" en cabecera → popover con definición + "Open in methodology" con ancla |
| Tipo | NAV (B-21) |

---

## 3. Auditoría pantalla por pantalla

Formato por pantalla: respuestas breves al checklist (P = propósito evidente; F = qué
mirar primero; N = siguiente acción; I = info de más/de menos; R = acciones
redundantes/mover/fusionar; L = controles parecidos con distinto comportamiento;
Res = se entiende el resultado; Ctx = contexto al navegar/refrescar; Vol = muchos
registros; Vac = vacío; Op = operación en curso; Err = errores; Old = datos viejos;
Exp = mejora experto; Nov = dificultad novato). Puntuaciones en el orden
Claridad / Facilidad / Eficiencia / Jerarquía / Consistencia / Decisión / Prevención /
Accesibilidad / Descubrimiento.

**Contexto común a todas las tablas [Verificado en código]:** las páginas son widgets
persistentes, así que filtros y orden sobreviven a `go()` en la sesión (`main_window.py:433-468`);
pero `data_changed` (cada descarga) refresca la página visible (`main_window.py:512-517`) y
`DataTable.set_rows` hace `beginResetModel` (`widgets.py:243-248`): se pierde el scroll y
la selección salvo que la página pase `keep` (solo Market lo hace, `page_market.py:138`).
Las casillas de la Buy list se reinician (`page_portfolio.py:318-319`). El orden se
mantiene en sesión pero no entre reinicios. Back: historial de 30 entradas, botón visible
solo en la ficha (`page_item.py:137-140`), Alt+Left global.

### 3.1 Today (`page_home.py`)
- P: sí ("What to do now"). F: tabla; pero la línea de push y el notice van primero (`:73-84`).
- N: doble clic por fila; botón primario "Add the Sell rows to the sell queue" arriba a la derecha.
- I: de menos — sin oro disponible, sin edad de datos visible, sin reposteos si no se visitó My auctions; de más — línea técnica de push.
- R: botón primario peligroso (B-03); "Add to sell queue" en filas Buy no tiene sentido (`:120-123`).
- L: doble clic va a My auctions, a la ficha o al asistente según tipo (`:150-156`), sin indicarlo.
- Res: "Sell queue sent…" en barra de estado, fácil de no ver.
- Ctx: se refresca solo al volver si está sucia; selección no conservada.
- Vol: hasta 30 Sell + 10 Buy + reposteos + 50 alertas, una sola lista.
- Vac: buen empty state. Op: luz + "Loading…". Err: notice de Settings. Old: notice >90 min, acciones siguen activas.
- Exp: filtrar por tipo, "Expected gold" comparable. Nov: no sabe por qué faltan subastas.
- **Puntuación:** 6 / 6 / 5 / 5 / 4 / 4 / 2 / 5 / 5. Claridad aceptable; consistencia baja por cifras que no casan; prevención muy baja por la acción en bloque.

### 3.2 Sell > My auctions (`page_myauctions.py`)
- P: sí. F: tarjeta "Need attention" y filas rojas. N: no hay acción primaria aparte de "Analyse again"; acciones en clic derecho.
- I: 23 columnas (muchas Pro); "why" abajo en texto. Res: análisis como tarea en barra.
- Ctx: refresco pierde selección y "why" (`:356, :363`). Vac: tablas sin `set_empty`. Old: depende de la última captura in-game (nota).
- R: "Ended lately", "My results (30 days)", "Selling results" se solapan con Results.
- Exp: filtro "needs attention", lista de cancelación. Nov: no sabe que debe escanear tras publicar.
- **Puntuación:** 6 / 5 / 5 / 6 / 6 / 7 / 5 / 5 / 5.

### 3.3 Sell > In your bags (Portfolio "Holdings")
- P: sí. F: tabla, pero 5 tarjetas de Portfolio (Profit made, Cash flow, Paper trades) y "Period" sin relación (`page_portfolio.py:92-117`).
- N: clic derecho "Add to sell queue"/"Sell (posting assistant)": solo en menú.
- I: falta *advice*, *in queue*, *listed*, *age*. Ctx: personaje persistido (`:235-238`). Vac: buen texto.
- **Puntuación:** 6 / 5 / 4 / 4 / 5 / 3 / 6 / 5 / 4.

### 3.4 Sell > Sell queue (`page_sellqueue.py`)
- P: sí. F: tabla. N: "Send to Price Broker now" (primario) — correcto.
- I: falta valor esperado, si está en bolsa, origen del precio. R/L: "Clear the queue" sin confirmación frente a "Clear buy list..." con confirmación.
- Columna "#" sugiere orden editable que no existe. Doble clic abre el asistente: bien.
- **Puntuación:** 7 / 6 / 5 / 7 / 5 / 3 / 3 / 6 / 6.

### 3.5 Buy > Flips / Vendor / Between auction houses (`page_lists.py`)
- P: sí. F: Net profit. N: clic derecho (descubrimiento bajo); Budget picker abajo.
- I: muchas columnas; riesgo en Pro. Grades A/B/C sin texto "Confidence" en Simple.
- L: badge vs recuento de página vs Today (B-07). Menú "Follow (watchlist)" sin feedback (`:350-351`).
- Ctx: grados no persistidos entre reinicios; near misses sí (`:51`); budget sí.
- Vol: límite 300 sin aviso. Vac: buen texto. Old: sin atenuación.
- Exp: filtros numéricos, búsqueda. Nov: z/CVaR/Kelly.
- **Puntuación:** 6 / 6 / 6 / 5 / 5 / 7 / 4 / 5 / 4.

### 3.6 Buy > Buy list / Purchases (Portfolio)
- P: Buy list sí, pero no muestra lo que realmente llegará al juego (B-01).
- N: no hay "Send now"; texto "with the next export". Botones de selección: bien; "Remove selected" sin confirmación; "Remove not for sale" y "Clear" con confirmación (inconsistente).
- Purchases: "Record a purchase..." no funciona en este destino (B-12); "Delete" sin confirmación.
- Tarjetas y Period de Portfolio presentes sin sentido.
- **Puntuación:** 5 / 4 / 5 / 4 / 4 / 3 / 3 / 5 / 4.

### 3.7 Buy > Crafting (`page_crafting.py`)
- P: sí. F: tabla de recetas coloreada. N: "Add to craft list" → "Send to addon". Filtros completos y en vivo (bien).
- I: subtítulo enorme; filas verde/naranja solo por color. L: "Refresh" manual mientras otras páginas se refrescan solas.
- **Puntuación:** 6 / 6 / 6 / 6 / 5 / 7 / 5 / 4 / 6.

### 3.8 Buy > Crafting Shuffle (`page_shuffle.py`)
- P: sí. N: no puede añadir a la craft list; "Open on the Crafting page" solo rellena búsqueda (`:310-317`).
- Terminología distinta ("Margin" vs "Profit at 80 %").
- **Puntuación:** 6 / 5 / 4 / 6 / 4 / 6 / 6 / 4 / 5.

### 3.9 Buy > Watchlist (`page_lists.py:442-523`)
- P: sí. F: filas verdes = alerta alcanzada (solo color). N: botones arriba (bien, sin menú obligatorio).
- "Stop following" sin confirmación ni undo. Badge = alertas acumuladas en sesión, no las de la tabla.
- Alertas por artículo, no por mercado, comprobadas en el mercado mostrado.
- **Puntuación:** 7 / 7 / 6 / 6 / 5 / 5 / 4 / 4 / 6.

### 3.10 Results > Profit (Profit by item / by day / Paper trades)
- P: medio — "Profit made", "Cash flow", "Not yet made" sin explicación inline.
- Profit by item solo para artículos con compras (venta de farmeo invisible). Paper trades "Delete" sin confirmación.
- **Puntuación:** 5 / 6 / 6 / 5 / 3 / 4 / 5 / 5 / 4.

### 3.11 Results > Gold (`page_gold.py`)
- P: sí. F: tarjetas. Filtros ricos (periodo, fechas, personajes, reino, facción, fuente, barras) en una sola fila → densa.
- 7 pestañas. Buen empty state. Respuesta a J20 la más completa, pero distinta de Profit.
- **Puntuación:** 7 / 6 / 6 / 6 / 5 / 5 / 7 / 5 / 6.

### 3.12 Results > My flips
- P: sí. Tarjetas claras (tried/succeeded/failed/net/profitability). Color rojo/verde + columna "Result" textual (bien).
- Comparte página con Flips: el contador superior cambia de semántica según pestaña.
- **Puntuación:** 7 / 7 / 7 / 7 / 6 / 6 / 6 / 6 / 6.

### 3.13 Results > App accuracy (`page_checks.py`)
- P: sí para analista; para jugador no. F: franja de estado. 5 pestañas, "Model Lab" con "champion/challenger" y "Compute readiness" (duplicado en Validation Center).
- Botón "Reconfigure" lleva a ajustes (ventana aparte): bien enlazado.
- **Puntuación:** 5 / 4 / 5 / 6 / 6 / 6 / 8 / 5 / 4.

### 3.14 Explore > Market (`page_market.py`)
- P: sí. Filtro requiere Enter/"Filter" pero se refresca al vaciar (`:53-56`) — distinto de Crafting (en vivo).
- "Follow (watchlist)" emite `data_changed` (`:116-117`): recarga todas las páginas.
- Conserva selección (`keep="item_id"`): buen patrón a extender.
- **Puntuación:** 7 / 7 / 6 / 6 / 5 / 5 / 6 / 5 / 6.

### 3.15 Explore > Auction browser (`page_auctions.py`)
- Herramienta de analista: downloads → auctions → detalle. Tres filtros de texto separados (Auction ID, Item ID, name). Orden en servidor (bien para volumen).
- **Puntuación:** 6 / 5 / 6 / 5 / 6 / 3 / 7 / 5 / 5.

### 3.16 Data & health > Downloads (`page_downloads.py`)
- Título interno "Download status" sustituido por el label "Downloads" (`main_window.py:293`). Clara, refresco 1 s, colores + columna Stage.
- **Puntuación:** 8 / 8 / 8 / 7 / 7 / n.a.(5) / 7 / 6 / 7.

### 3.17 Data & health > Validation Center (`page_validation.py`)
- Contenido de proceso interno: "Record independent review", "Record acceptance — Your decision as Product Owner", "Build evidence package" (`:47-60`). Para un jugador es ruido y riesgo de confusión.
- **Puntuación:** 3 / 3 / 5 / 4 / 5 / 2 / 6 / 4 / 3.

### 3.18 Data & health > Sync & health (`page_synchealth.py`)
- HTML (QTextBrowser), un solo "Refresh". Explica la ausencia de tiempo real (bien). No accionable dentro.
- **Puntuación:** 6 / 5 / 5 / 5 / 6 / 5 / 6 / 5 / 4.

### 3.19 Data & health > In-game scans (`page_ingame.py`)
- Clara; símbolos ✓ ≈ – además de color (bien). "Copied files" ambiguo como etiqueta de botón.
- **Puntuación:** 7 / 7 / 7 / 7 / 7 / n.a.(5) / 7 / 6 / 6.

### 3.20 Data & health > Log (`page_log.py`)
- Seguir líneas, abrir fichero, profiling (herramienta de desarrollador visible).
- **Puntuación:** 7 / 7 / 7 / 6 / 6 / n.a.(3) / 6 / 5 / 6.

### 3.21 Data & health > Database (`page_tools.py`, título interno "Maintenance")
- Acciones destructivas con objectName "Danger" y "..." (confirman). Crawl de Wowhead mezclado con limpieza de BD.
- **Puntuación:** 6 / 6 / 6 / 5 / 5 / n.a.(3) / 7 / 5 / 5.

### 3.22 Settings (`page_settings.py`, `settings_simple.py`)
- 7 botones en cabecera (Simple, Advanced, First-time setup, Undo, Open config.json, Reload config.json, Save) (`:51-75`). Simple de 10 ajustes: buen acierto. Advanced con ~300 parámetros y búsqueda.
- Semántica de guardado mixta: algunos ajustes inmediatos (prefs), otros con Save (`settings_simple.py:1-8`); no hay aviso al salir con cambios sin guardar (no existe `hideEvent`/guard).
- Contiene el selector de mercado mostrado (B-11).
- **Puntuación:** 6 / 5 / 5 / 5 / 4 / 6 / 4 / 5 / 5.

### 3.23 Help > Formulas & methodology (`page_methodology.py`)
- HTML largo, conserva scroll al refrescar (bien), sin índice ni búsqueda; botón "Open settings".
- **Puntuación:** 6 / 4 / 3 / 5 / 6 / 5 / n.a.(7) / 5 / 3.

### 3.24 Ficha de artículo (`page_item.py`) y pestañas
- P: sí; línea de decisión grande (`:183-186`) es el mejor patrón de la app. Tarjetas ocultas en vista Simple por "Pro columns" (`:192-195`) — un interruptor de "columnas" que oculta tarjetas.
- Cabecera con 6 controles; "Add to sell queue" primario incluso si no tienes el artículo.
- Pestañas: **Sell** (qty=1 y arrastrada, B-05; sin acción), **Price chart** (siempre "all modifiers"), **Order book** (bandas de color + columna "Sells within" textual: bien), **Analysis** (scroll muy largo, segundo simulador "My price"), **Compare auction houses**, **All statistics**.
- La pestaña elegida persiste entre artículos (abrir desde Flips puede caer en Sell). Back explícito: bien.
- **Puntuación:** 7 / 6 / 5 / 7 / 5 / 7 / 4 / 5 / 6.

### 3.25 Diálogos TradeDialog / AlertDialog
- TradeDialog: "Price paid per unit" prellenado con Pay at most (B-14). AlertDialog: texto obsoleto (B-19).
- **Puntuación (conjunto):** 6 / 7 / 7 / 6 / 4 / 4 / 3 / 6 / 6.

### 3.26 Setup wizard (`setup_wizard.py`)
- Pasos numerados "1 of 4" (bien), validación del paso 1 y 3, polling en 2 y 4. Token GitHub; cierre = setup_done.
- **Puntuación:** 7 / 5 / 6 / 7 / 6 / n.a.(5) / 4 / 5 / 6.

### 3.27 Reconfigure window (`reconfigure_window.py`)
- Por cada cambio propuesto: "Show in Settings" / "Put in Settings"; "Put all in Settings"; "Save settings". Patrón claro de previsualizar antes de guardar (preservar). Ventana separada de la página Settings → dos sitios con "Save settings".
- **Puntuación:** 7 / 6 / 7 / 6 / 6 / 7 / 8 / 5 / 5.

### Matriz resumen (Cla/Fac/Efi/Jer/Con/Dec/Pre/Acc/Des)
| Pantalla | Puntuaciones |
|---|---|
| Today | 6 6 5 5 4 4 2 5 5 |
| My auctions | 6 5 5 6 6 7 5 5 5 |
| In your bags | 6 5 4 4 5 3 6 5 4 |
| Sell queue | 7 6 5 7 5 3 3 6 6 |
| Flips/Vendor/Between | 6 6 6 5 5 7 4 5 4 |
| Buy list/Purchases | 5 4 5 4 4 3 3 5 4 |
| Crafting | 6 6 6 6 5 7 5 4 6 |
| Shuffle | 6 5 4 6 4 6 6 4 5 |
| Watchlist | 7 7 6 6 5 5 4 4 6 |
| Profit | 5 6 6 5 3 4 5 5 4 |
| Gold | 7 6 6 6 5 5 7 5 6 |
| My flips | 7 7 7 7 6 6 6 6 6 |
| App accuracy | 5 4 5 6 6 6 8 5 4 |
| Market | 7 7 6 6 5 5 6 5 6 |
| Auction browser | 6 5 6 5 6 3 7 5 5 |
| Downloads | 8 8 8 7 7 5 7 6 7 |
| Validation Center | 3 3 5 4 5 2 6 4 3 |
| Sync & health | 6 5 5 5 6 5 6 5 4 |
| In-game scans | 7 7 7 7 7 5 7 6 6 |
| Log | 7 7 7 6 6 3 6 5 6 |
| Database | 6 6 6 5 5 3 7 5 5 |
| Settings | 6 5 5 5 4 6 4 5 5 |
| Methodology | 6 4 3 5 6 5 7 5 3 |
| Item sheet | 7 6 5 7 5 7 4 5 6 |
| Dialogs | 6 7 7 6 4 4 3 6 6 |
| Setup wizard | 7 5 6 7 6 5 4 5 6 |
| Reconfigure | 7 6 7 6 6 7 8 5 5 |

Accesibilidad global [Verificado en código]: sidebar y subnav con `Qt.NoFocus`
(`main_window.py:203, 260`) — solo accesibles por Ctrl+1..8; texto de 8 pt en tiles
(`theme.py:107`); varias tablas codifican estado solo por color (Buy list, Watchlist,
Crafting, Shuffle); la columna Decision usa icono + verbo (`widgets.py:40-54`), patrón
correcto a extender.

---

## 4. Inmersión en Today

### 4.1 ¿Funciona como punto de entrada operativo?
Parcialmente. Fortalezas [Verificado en código]: una sola lista priorizada con verbo de
decisión e icono, doble clic que lleva al sitio adecuado, empty state que explica
requisitos, notice de datos viejos y problemas de Settings, tarjetas clicables que
llevan a la subpágina. Debilidades: (a) depende de visitar My auctions (B-02);
(b) ordena por `-(gold)` cifras de naturaleza distinta (valor de stack para Sell,
beneficio neto para Buy, valor esperado al repostear) (`page_home.py:41-58`); (c) las
alertas son un historial de sesión, no un estado (`core.py:322`); (d) la acción primaria es
la más arriesgada de la pantalla (B-03); (e) no muestra oro disponible, capital invertido
ni tendencia; (f) la edad de los datos solo aparece si supera 90 min; (g) la tarjeta *In
game* muestra solo HH:MM (`page_home.py:246`) aunque el escaneo tenga días.

### 4.2 Qué mostrar y dónde
| Elemento | Inmediato | Bajo demanda | En otra parte |
|---|---|---|---|
| Oro disponible | ✔ (KPI) | desglose por personaje | Gold |
| Beneficio realizado | ✔ (hoy / 7 d, una definición) | | Results > Profit |
| Capital invertido | ✔ (en stock + en subastas) | | |
| Valor del inventario | ✔ (junto al capital) | por personaje | In your bags |
| Tendencia de patrimonio | sparkline 30 d en el KPI | | Gold |
| Ventas recientes | contador "+N sales since last visit" | lista | My auctions > Ended |
| Compras recientes | contador | lista | Purchases |
| Subastas que requieren atención | ✔ (bloque 1) | | My auctions filtrado |
| Oportunidades de compra | ✔ top 5 que caben en tu oro | resto | Flips |
| Oportunidades de venta | ✔ top 5 *Sell now* | resto | In your bags |
| Mercancía por publicar (cola) | ✔ contador + valor | | Sell queue |
| Mercancía estancada | ✔ contador | lista | (nueva vista Stuck) |
| Alertas de precio | ✔ solo las vigentes | historial | Watchlist |
| Riesgos relevantes | ✔ chips (auto buy list activa, datos viejos, concentración) | | |
| Estado de sync | ✔ barra de confianza única | detalle | Sync & health |
| Edad de datos | ✔ siempre visible | | |
| Tareas pendientes (setup, /reload pendiente) | ✔ si existen | | |
| Acciones recomendadas priorizadas | ✔ "Next best action" | | |

### 4.3 Prueba de los 10 segundos (criterio de diseño, no medido)
| Pregunta | Hoy | Por qué |
|---|---|---|
| Estado del negocio | No | Solo "Made in 7 days" (cash flow mal etiquetado) y "Worth selling" |
| Qué requiere atención | A medias | Solo si se visitó My auctions; alertas viejas mezcladas |
| Siguiente acción de más valor | A medias | Orden mezcla métricas incomparables |
| ¿Confiar en los datos? | No | Luz = procesamiento; edad oculta salvo >90 min |

### 4.4 Layout propuesto (suficiente para maquetar en HTML)

Ventana 1400×860; zona de contenido ≈ 1190×760. Rejilla de 12 columnas, gutter 16 px.

**Región A — Barra de confianza (alto 40 px, ancho completo, fondo `card`)**
- Izquierda: chip de estado agregado `● Data OK` (verde) / `● Data 2 h old` (naranja) /
  `● Prices not sent to game` (rojo). Lógica: rojo si API >90 min o export fallido;
  naranja si in-game >24 h o job en cola; verde en otro caso. El "recalculando" va como
  spinner pequeño, no como rojo.
- Centro (texto 9–10 pt): `API 14:05 (12 min ago) · In-game 13:40 · Sent to game 14:07 · Market: PvE Horde ▾`
  (el selector de mercado vuelve aquí).
- Derecha: botones `Download now` y `Send to game` (secundarios).
- Clic en el chip → Data & health > Sync & health.

**Región B — KPIs del negocio (fila de 5 tarjetas, 110 px)**
| Tarjeta | Valor ejemplo | Sub-línea | Drill-down |
|---|---|---|---|
| Gold on characters | `48,250g` | sparkline 30 d, `+3,120g vs 7 d ago` | Results > Gold (period 30 d) |
| Profit today / 7 d | `1,840g / 9,410g` | `realised (FIFO) · cash flow −2,100g` | Results > Profit (period 7 d) |
| Capital at work | `22,600g` | `stock 15,900g · on AH 6,700g` | In your bags (sort Worth desc) |
| Waiting to post | `7 items · 3,450g` | `in sell queue 4 · Sell now 3` | Sell queue |
| Stuck | `5 items · 2,900g` | `unsold ≥3 times or held >7 d` | Vista Stuck (nueva) |

**Región C — Next best action (banda de 64 px, acento)**
`Fix 3 undercut auctions — up to +1,250g expected` · botón primario `Review (3)` →
My auctions filtrado "Needs attention". Regla: primera acción por ganancia incremental
esperada comparable (oro extra frente a no hacer nada).

**Región D — Bandeja de acciones (2 columnas de 6+6, scroll interno, alto restante)**
- D1 **Fix now** (izq., arriba): tabla de 5 filas máx. Columnas: Decision (icono+verbo),
  Item, Character, Units, `Your price → Suggested`, `Gain`. Ej.: `! Repost lower · Arcanite Bar · Thrall · 20 · 92s → 86s · +110g`.
  Pie: `View all 8 in My auctions ▸` (filtro attention). Botón por fila `Add to cancel list` (CF).
- D2 **Sell now** (izq., abajo): `$ Sell · Large Brilliant Shard · 14 · 2h 10s · 8 h · 31g`.
  Solo filas con advice *Sell now*, que estén en bolsas (banco/correo con icono). Acción
  por fila `Queue` (precio = recomendado de Broker, mostrado). Botón de bloque
  `Queue selected…` → diálogo de vista previa con totales y confirmación.
- D3 **Buy** (der., arriba): top 5 flips que caben en el oro disponible.
  `+ Buy · Earthroot · 400 ≤ 39c · resell 52c · +28g · Support: supported · Risk Low`.
  Pie: `Automatic buy list: 23 flips · 41,000g max · Review ▸` (→ Buy list sección Automatic).
- D4 **Watch** (der., abajo): alertas vigentes (revalidadas tras la última descarga),
  `★ Black Lotus · 4,200 at 38g (alert ≤40g) · 15 min ago`, con `Dismiss`. Pie: `Watchlist ▸`.

**Región E — Pie (24 px, muted)**: `Recommendations last 30 d: sell chance promised 80 %, achieved 76 % · flips 11/14 profitable · App accuracy ▸`.

Estados: sin setup → Región B sustituida por checklist de setup; datos viejos → bandeja
D atenuada con banner "Data is 3 h old — download before acting" y acciones de compra
con confirmación; sin addons → D2/D1 muestran "Install Price Broker Forever to see your
bags" con botón.

---

## 5. Hallazgos (B-xx)

Agrupados por causa raíz. Severidad P0–P3; esfuerzo S/M/L; riesgo de regresión
Bajo/Medio/Alto.

### Grupo 1 — Acciones automáticas o en bloque que mueven oro sin control visible

**B-01 · P0 · Lista de compra automática invisible e incontrolada desde la app**
- Evidencia [Verificado en código]: `flipping.py:50` (`AUTO_BUY_LIST = True`),
  `tuning.py:590-593` ("Send every clear flip to the Buy tab", por defecto True),
  `broker_export.py:262-271` (todos los mercados, sin filtro de grado, unidades completas);
  `page_portfolio.py:195-200, 388-389` (la Buy list no las muestra); grados A/B por
  defecto en Flips (`market.py:310`, `page_lists.py:45`). Caso real: doc 44 §1-2.
- Impacto: el jugador compra en el juego lo que la app nunca le enseñó a revisar, sin
  límite de presupuesto; erosiona la confianza tras incidentes como Earthroot.
- Propuesta: Buy list con secciones `Added by you` / `Automatic flips` / `For crafting`,
  total de oro máximo y botón `Exclude`; tope por presupuesto (Budget picker) y por
  grados elegidos; mostrar en Today "Automatic buy list: N flips · Xg max · Review".
  Cuestionar el valor por defecto True (decisión previa de producto): proponer
  `Off` o `Budget-capped` por defecto.
- Esfuerzo M · Riesgo Medio (formato del export y addon).

**B-03 · P0 · "Add the Sell rows to the sell queue" sin vista previa y con precio forzado**
- Evidencia [Verificado en código]: `page_home.py:132-137, 158-170`; precio de las filas
  Sell = `price_24h_80` (`page_home.py:50`, `portfolio.py:161`); incluye
  "Let it expire, then repost" y Repost (subasta aún publicada); `held[:30]` incluye
  banco/correo (`page_home.py:50, 252`); no considera `sell_when`.
- Impacto: publicaciones a precio no recomendado, cola llena de artículos no publicables,
  posible venta por debajo del recomendado o por encima (expira y pierde depósito) [Hipótesis].
- Propuesta: diálogo `Queue 12 items?` con lista, precio = recomendado de Broker
  (o vacío = sugerencia del addon), excluir Wait/listados/banco por defecto, total esperado,
  confirmar. Renombrar a `Queue sell-now items…` y no hacerlo botón primario.
- Esfuerzo S/M · Riesgo Bajo.

**B-13 · P1 · Acciones destructivas sin confirmación ni deshacer, de forma inconsistente**
- Evidencia: Sell queue "Clear the queue"/"Remove selected" (`page_sellqueue.py:43-47, 75-77`);
  Buy list "Remove selected" (`page_portfolio.py:373-374`) frente a "Clear buy list..." y
  "Remove not for sale" que sí confirman (`:376-390`); Purchases/Paper "Delete"
  (`page_portfolio.py:156, 177, 328-330`); Watchlist "Stop following" (`page_lists.py:514-518`).
- Impacto: pérdida de compras registradas → coste base y beneficio erróneos.
- Propuesta: toast con `Undo` (5 s) para quitar; confirmación para borrar compras.
- Esfuerzo S · Riesgo Bajo.

**B-14 · P1 · Registro de compra prellenado con el precio máximo, no el pagado**
- Evidencia: `page_portfolio.py:66-68` (price = `flip_max_buy` o `min_price_now`); etiqueta
  "Price paid per unit" (`:42-43`).
- Impacto: aceptar con OK registra un coste falso → Profit y My flips falsos.
- Propuesta: campo vacío y obligatorio, mostrar "Pay at most was X" como ayuda. S · Bajo.

### Grupo 2 — Today no es fiable como fuente única

**B-02 · P0 · Today, badge y "To fix" dependen de haber visitado My auctions**
- Evidencia: `page_myauctions.py:204-215, 323-331`; `page_home.py:187-198`;
  `main_window.py:866`; ningún otro disparador (grep `my_summary`).
- Impacto: subastas socavadas sin atender; badge de Sell a 0 engañoso.
- Propuesta: análisis de My auctions en segundo plano tras descarga e import (job ya
  existente como tarea), con hora "analysed 14:06" en la tarjeta. M · Medio (carga CPU).

**B-06 · P1 · Ranking de Today con métricas no comparables**
- Evidencia: `page_home.py:41-59` (Sell `gold` = valor de stack; Buy = beneficio neto;
  Repost = `repost_net`), orden `-(gold)`.
- Impacto: vender stock (que ya es tuyo) aparece como "más valioso" que un flip; prioridades
  distorsionadas.
- Propuesta: bloques separados (layout §4.4) o métrica común "Gain vs doing nothing". M · Bajo.

**B-07 · P1 · Recuentos de flips contradictorios**
- Evidencia: badge `flip_count` sin filtro de grado (`market.py:371-375`); tarjeta Today
  sobre `limit=10` A/B (`page_home.py:217, 236-240`); página con checkboxes A/B
  (`page_lists.py:40-48`); export automático todos los grados y mercados (B-01).
- Propuesta: una definición ("flips you would be offered in game") usada en los 4 sitios. S · Bajo.

**B-17 · P2 · Alertas como historial de sesión**
- Evidencia: `core.py:312-324` (`alerts = (new + alerts)[:50]`, nunca se vacía ni revalida);
  `main_window.py:868` (badge = len); se pierden al reiniciar; clic en notificación de
  flips abre Watchlist (`app.py:657`).
- Propuesta: bandeja con estado, revalidación tras cada descarga, `Dismiss`; notificación
  de flips → Buy > Flips. M · Bajo.

### Grupo 3 — Señales de frescura/confianza contradictorias

**B-09 · P1 · La luz de estado no indica antigüedad y usa rojo para "trabajando"**
- Evidencia: `freshness.py:15-25, 230-240` (verde = nada procesándose; edad solo en
  tooltip); umbrales distintos: 90 min (`alerts.py:3`), 2 intervalos/2 h/24 h
  (`syncstate.py:25-27`), 6 h (`page_home.py:247`).
- Impacto: confianza mal calibrada (J03, J24, J27).
- Propuesta: barra de confianza única (§4.4 Región A); spinner para recálculo; tabla de
  umbrales única en `freshness.py`. M · Medio.

**B-28 · P2 · Acciones activas con datos viejos**
- Evidencia: notice en Today (`page_home.py:262-264`) pero ninguna acción se deshabilita.
- Propuesta: confirmación en acciones de compra/cola cuando `is_stale`. S · Bajo.

### Grupo 4 — Precio de venta con varias fuentes y simulación sin acción

**B-04 · P1 · Cuatro "precios de venta" distintos para el mismo artículo**
- Evidencia: Today/Bags `price_24h_80` (`portfolio.py:161`); ficha "Recommended"
  `rec_price` (`page_item.py:453-458`); asistente por cantidad (`page_item.py:619-660`);
  cola vacía = sugerencia de Broker (`page_sellqueue.py:20-21`); My auctions "Suggested".
- Impacto: el jugador no sabe cuál usar; la cola puede fijar uno distinto del que vio.
- Propuesta: un único "Post at" (fuente = la que usa Broker) con etiqueta de origen en
  todas las pantallas; el resto en Pro. M · Medio.

**B-05 · P1 · Pestaña Sell: cantidad 1 y heredada; sin acción desde la simulación**
- Evidencia: `QSpinBox(... value=1)` (`page_item.py:274`), `show_item` no la reinicia
  (`:342-367`); no hay botón en la pestaña; cabecera "Add to sell queue" usa Broker (`:161-165`).
- Propuesta: qty = unidades en bolsa (o stack habitual) al abrir cada artículo; botón
  `Queue N at X (Y h)` en la fila elegida. S · Bajo.

### Grupo 5 — Navegación, contexto y páginas partidas

**B-10 · P1 · Refresco automático borra selección y scroll**
- Evidencia: `main_window.py:512-517` + `widgets.py:243-248, 531-538`; solo Market usa
  `keep`; My auctions pierde el "why" (`page_myauctions.py:356, 363`).
- Propuesta: `keep` por clave en todas las tablas + restaurar scroll; si el usuario
  interactuó en los últimos N s, banner "New data · Refresh" en vez de refrescar. M · Medio.

**B-11 · P1 · Cambio de mercado escondido en Settings > Advanced > Window**
- Evidencia: combo creado pero no añadido a la barra (`main_window.py:311-326`) y
  re-ubicado en Settings (`page_settings.py:298-301`); alertas comprobadas en el mercado
  mostrado (`market.py:562-583`, `page_item.py:72-73`).
- Propuesta: selector en la barra superior; badges por mercado; alertas siempre en el
  mercado propio. S · Bajo.

**B-12 · P1 · Página Portfolio partida entre destinos con controles fuera de lugar**
- Evidencia: tabs ocultas por destino (`main_window.py:48, 52, 57`, `:290-302`); tarjetas y
  Period comunes (`page_portfolio.py:92-117`); "Record a purchase..." depende de tablas
  ocultas (`:392-397`).
- Propuesta: separar en páginas propias (Holdings, Buy list, Purchases, Profit) con
  cabeceras específicas. M · Medio.

**B-24 · P2 · Controles parecidos con comportamiento distinto**
- Evidencia: dos simuladores (Sell "Try a price", Analysis "My price", `item_analysis.py:105-113`);
  filtros en vivo (Crafting `:101-102`) vs con Enter (Market `:53-56`); "Analyse again" /
  "Refresh" / F5 / auto; "Follow" en Market emite `data_changed` global (`page_market.py:116-117`);
  la pestaña de la ficha persiste entre artículos.
- Propuesta: un simulador; filtros en vivo con debounce en todas partes; Follow local. S · Bajo.

**B-18 · P2 · Envío al addon con cuatro nombres y feedback distinto**
- Evidencia: "Send to Price Broker now" (`page_sellqueue.py:48`), "Send to addon"
  (`page_crafting.py:104`), "Send prices now" (Settings `:465`), envío implícito al
  encolar (`core.py:253-258`), "with the next export" (Buy list).
- Propuesta: un único `Send to game` + estado en la barra de confianza. S · Bajo.

### Grupo 6 — Carencias funcionales

**B-15 · P1 · CF: no hay flujo de cancelar/repostear** (J14). Evidencia: My auctions aconseja
"Repost lower" (`page_myauctions.py:61-62`); addon sin lista de cancelación (grep). Propuesta:
`Cancel list` enviada al addon + reencolado. L · Medio.

**B-16 · P1 · CF: no hay vista de mercancía estancada** (J23). Evidencia: datos dispersos
(`unsold_streak` Pro, My flips `unsold`, `sell_when == "stuck"` en `page_item.py:495`);
Holdings sin edad (`page_portfolio.py:119-129`). Propuesta: filtro/vista `Stuck` con edad,
intentos, valor, y acción (bajar precio / vendor / desencantar). M · Bajo.

**B-08 · P1 · Siete cifras de "ganancia" sin definición común** (J20/J21). Evidencia:
`page_home.py:93-94, 230-235` ("Made in 7 days" = cash flow); `page_portfolio.py:107-115`;
`page_myauctions.py:47-48`; `:159`; `page_lists.py:171-174`; `page_gold.py:121-128`. Sin
desglose por estrategia (CF). Propuesta: Results > Overview con definiciones fijas y
enlaces; renombrar la tarjeta de Today a "Cash flow, 7 days" o cambiarla por profit
realizado. M · Bajo.

**B-29 · P2 · Flips sin filtros de trabajo** (J06). Sin búsqueda, beneficio mínimo, coste
máximo, "fits my gold"; límite 300 silencioso (`market.py:309`). S · Bajo.

### Grupo 7 — Comprensión, ayuda y vocabulario

**B-21 · P2 · Métricas expertas sin glosario accesible** (J28). Glosario dentro de App
accuracy (`page_checks.py:303`); tooltips remiten a "section N" sin enlace; Methodology sin
índice/búsqueda; subtítulos de Crafting/Shuffle de ~20 líneas. Propuesta: popover "?" en
cabecera con ancla a methodology; índice lateral. M · Bajo.

**B-19 · P2 · Textos obsoletos entre app y addon.** `page_item.py:72-73` ("chosen at the top",
"on Home"); addon: `BuyUI.lua:750` ("Opportunities, right-click"), `Data.lua:36` y
`SyncUI.lua:295` ("Settings > Price Broker Forever"), `Buy.lua:270` ("Portfolio, Buy list").
Propuesta: pasada de copy + test que compruebe que las rutas citadas existen en
`DESTINATIONS`. S · Bajo.

**B-23 · P2 · "Pro columns" oculta las tarjetas de la ficha** (`page_item.py:192-195`,
`widgets.py:57-75`). El nombre no describe el efecto. Propuesta: renombrar a `Analyst view`
o mostrar siempre la tarjeta Recommended. S · Bajo.

### Grupo 8 — Herramientas internas, setup y accesibilidad

**B-20 · P2 · Herramientas de QA/PO en la navegación del jugador.** Validation Center
(`page_validation.py:47-60`: "Record acceptance… as Product Owner"), Model Lab y "Compute
readiness" duplicado (`page_checks.py:225-231`), profiling en Log. Propuesta: `Developer mode`
en Settings que muestre estas páginas. S · Bajo.

**B-22 · P2 · Setup wizard con barrera de GitHub y cierre que da el setup por hecho.**
`setup_wizard.py:95-110` (token), `:268-276` (`setup_done = True` al cerrar), paso 2 sin
`isComplete`. Propuesta: instalar sin token; estado de setup persistente en Today. M · Medio.

**B-25 · P2 · Accesibilidad.** Sidebar/subnav sin foco de teclado (`main_window.py:203, 260`);
color como único significado en Buy list, Watchlist, Crafting, Shuffle; 8 pt en tiles
(`theme.py:107`); My auctions sin empty states. Propuesta: foco tabulable, columna de
estado textual, mínimo 9 pt. S/M · Bajo.

**B-26 · P3 · Detalles.** Tarjeta *In game* con solo HH:MM (`page_home.py:246`); "Copied files"
ambiguo; "Add to sell queue" sobre filas Buy de Today (`page_home.py:120-123`); "Follow
(watchlist)" sin feedback en Flips (`page_lists.py:350-351`). S · Bajo.

### Qué funciona y hay que preservar
- Búsqueda global Ctrl+F con autocompletado y Enter al primer resultado (`main_window.py:395-423`).
- Tiles de sync siempre visibles con hora, estado y progreso (`syncstate.py`).
- Columna Decision con icono + verbo, no solo color (`widgets.py:40-54`).
- Línea de decisión de la ficha ("Sell at X · 82 % within 8 h · post for 12 h") (`page_item.py:87-120`).
- Empty states explicativos en la mayoría de tablas; Settings Simple de 10 ajustes.
- My flips: separación "Profit / loss" real vs "If stock sells"; Order book con "Sells within".
- Reconfigure window: previsualizar y aplicar cambios antes de guardar.
- Carga asíncrona por canales con "Loading…" (`page.py:91-123`).

### Posibles problemas económicos (fuera de alcance; solo evidencia)
- **Lista automática con grados C y unidades completas** (B-01; doc 44).
- **FIFO con sufijos desalineados:** compras por `(item_id, suffix)` y ventas por
  `(item_id, "")` (`portfolio.py:108-117`) → coste base de artículos con modificador no se
  empareja [Verificado en código; impacto Hipótesis].
- **"Made in 7 days" = ventas − depósitos − compras** (`portfolio.py` days/cash,
  `page_home.py:230-235`): invertir aparece como pérdida.
- **Valor de holdings** = valor de liquidación del stack, pero precio de Today por unidad =
  `price_24h_80` sin ajuste por cantidad (`portfolio.py:161-167`, `page_home.py:50`).
- **Between auction houses** compara `buy_vwap` aquí con `price_24h_80` allí
  (`market.py:346-361`), sin volumen de salida.
