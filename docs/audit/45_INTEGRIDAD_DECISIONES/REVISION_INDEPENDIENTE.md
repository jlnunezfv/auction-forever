# Revisión independiente — Integridad de decisiones económicas (app ↔ addon)

Revisor: subagente independiente (trading + arquitectura escritorio/addon). Fecha: 2026-12-20.
Alcance: `45_INTEGRIDAD_DECISIONES_ECONOMICAS.md` (§0-§15) contrastado con el repositorio
(`main e010d83`, sólo lectura) y con `repro/out_*.txt`. No he ejecutado los scripts ni tocado
datos reales; las cifras de §9.1 (datos reales) **no** las he podido verificar.

Etiquetas: **[V]** = verificado en código por mí (fichero:línea; rutas Python relativas a
`downloader/auction_forever/`, Lua a `addon/PriceBrokerForever/`). **[I]** = inferencia.
**[R]** = consistente con la salida de repro, no re-ejecutada.

Veredicto global: **los hallazgos A-E son reales y están bien localizados**; el informe es
sólido en diagnóstico. Sus puntos débiles están en el **plan**: el PR urgente A1 no neutraliza
las entradas con precio ya existentes, C1 empeora F5 si llega antes que D, B1 no puede
"respetar la elección explícita" por cómo se guarda la configuración, hay una carrera de
orden en `LateWrites` no detectada, y la ruta de venta que sí causó pérdida real
(`FlipPrice`/`FLIP_RESALE`) no está en ningún PR. Hay además incoherencias internas que el PO
detectará (§9.1 vs §13.10 vs "memoria").

---

## 1. Hallazgos A-E y §10

| Id | Veredicto | Evidencia y matices |
|---|---|---|
| A (cola sustituye análisis en vivo) | **De acuerdo** | [V] `UI.lua:1804-1814`: `Data.Suggest` corre primero y luego `q.price` lo pisa; `waitSuggested` se calcula sobre el precio ya sustituido. [V] la pestaña abre sola el primer ítem de la cola (`UI.lua:2629-2634`) y tras cada Post salta al siguiente (`UI.lua:2412-2422`, `autoNext`): el precio viejo aparece prerrellenado a un clic. **Matiz**: la sustitución sólo ocurre si el ítem se abrió desde la fila de la cola (`selectedQueue`, `UI.lua:2187-2189`); abierto desde bolsas no. "Para el artículo abierto" es algo amplio. [V] en ausencia de cola el addon **sí** excluye los Wait (`Queue.lua:88-92`), pero con cola no: asimetría que refuerza A |
| A-b (botón Today) | **De acuerdo** | [V] `page_home.py:47-51` (Sell = precio de la tenencia, sin filtrar Wait), `portfolio.py:161` (`price_24h_80`), `page_home.py:158-168` (sin confirmación). Además [V] `_queue_all` añade `rows[0]` dos veces (`:163` y `:167` vía `queue_to_sell`): inocuo pero confuso. **Falta en el informe**: "Repost lower" y "Priced low" (`myauctions.py:364-375`) son decisiones sobre una **subasta ya publicada**; encolarlas hace que el addon ofrezca publicar el stock de **bolsas** (units = nil = todo) — cambio de significado, no sólo ENDING [I] |
| A-c (Journal) | **De acuerdo** | [V] `UI.lua:1824-1830` recibe el precio ya sustituido; [V] `Journal.lua:240-258` máx. 3 códigos, `extra` (USER_*) primero |
| B (Buy list automática) | **De acuerdo, con un matiz de redacción** | [V] `flipping.py:50` `AUTO_BUY_LIST = True`; [V] `broker_export.py:262-271` sin filtro de grado/mercado/edad. **Matiz importante para el PO**: "compra automática" significa *listado* automático; **ejecutar** exige siempre dos clics humanos (Ask price + Confirm, `Buy.lua:541, 548-560`) y `maxPrice`. El §0 ("comprar grandes lotes automáticos") puede leerse como ejecución automática: reformular |
| B-b (sin revalidación) | **De acuerdo** | [V] `analysis.py:809-814` sólo en la ejecución de estadísticas. Nota: `flipsupport.MAX_AGE_H` (`flipsupport.py:50`) mide la edad del escaneo **al calcular**, no al exportar; reutilizar el 6 h para expirar al exportar es razonable pero es otra semántica, decirlo |
| C (quitar/vaciar no reenvía) | **De acuerdo** | [V] único disparador `core.py:253-258`; [V] `page_sellqueue.py:69-77` y `page_portfolio.py:55-80` (`trade`) no exportan; [V] `market.py:742-749` |
| D (reaparición) | **De acuerdo en el mecanismo; matizar números** | [V] `broker_export.py:262-284`. Los valores de la tabla (59c / 4.302 / grado **C**) son **datos del fixture** (`repro_app.py:183-184`, grado C puesto a mano), no un caso observado: Earthroot real era B (§9.1). Decirlo explícitamente. D-b: [V] `Buy.lua:773-827, 853-860`. **Pero** el reinicio del contador al cambiar de origen o al volver un flip está **documentado como diseño** (`Buy.lua:836-841`): presentarlo como decisión de diseño con consecuencia económica, no como bug oculto |
| E (sobrescritura) | **De acuerdo** | [V] `sellqueue.py:26-31`. E2 [V]: `sellqueue.py:64-68, 89-93` y su espejo en el addon `Queue.lua:35-51` (el addon también la da por hecha). "No llega **nunca**": exacto en efecto, pero el mecanismo es que la siguiente exportación automática la **poda** (borra) (`broker_export.py:400-404`); el usuario ve desaparecer su re-alta. Añadir: `posted` cuenta **cualquier** post del ítem, no sólo los de la cola, y con `units = nil` basta un post de 1 lote para dar la entrada por hecha (`sellqueue.py:93`) [V] |
| §10 #1-#6, #8-#10, #12, #13 | **De acuerdo** | #10 [V] `core.py:243`, `page_myauctions.py:407-409`, `page_portfolio.py:131-132` |
| §10 #4 (inferido como confirmado) | **Parcial** | Correcto, pero el ejemplo más fuerte es el de E2: un post fuera de la cola "consume" la entrada |
| §10 #7, #11 | **De acuerdo** con "no encontrado"; ver §2.4 (crash y `buyCount`) |
| F2 (Alert → cola a precio de alerta) | **De acuerdo, P1 correcto** | [V] `page_home.py:43-46, 121-123`. Sólo afecta si el ítem está en bolsas (la cola del addon se cruza con bolsas, `Queue.lua:77-80`) [I] |
| F3 (envío manual) | **De acuerdo** | [V] `page_settings.py:592-594`; `sync_publish_log` sí se registra (`synchealth.py:218-250` abre conexión de escritura) |
| F4 (carrera escritura diferida) | **De acuerdo e incompleto** | Ver §2.4: hay una segunda carrera de **orden** no detectada |
| F5 (`generatedAt` rejuvenece) | **De acuerdo** | [V] `UI.lua:1830`, `Data.lua:139`, `BuyUI.lua:756-757`. No he revisado todos los usos de `dataAt` en el addon |
| F7, F8 | De acuerdo; F8 [V] hilo daemon `background.py:462-464` → probable pérdida al cerrar [I] |
| X1-X3 | De acuerdo (X1 depende de doc 44, no verificado por mí en datos) |

**Afirmaciones sobredimensionadas o a corregir**
1. §0 "comprar grandes lotes automáticos sin revalidar" → "listar automáticamente en el Buy tab; el jugador confirma con dos clics y `maxPrice` limita".
2. §2-D / §3-D "menor confianza (C)": es el fixture. Añadir "(valores ilustrativos)".
3. §5/§11 dicen que `LateWrites` "ejecuta en orden": **falso en un caso** (ver §2.4).
4. PR D: el riesgo de límite de constantes está sobrestimado para campos **por entrada de lista** (≤ 200 de cola + cientos de compras). El Data.lua real usa ~27 % (`docs/audit/02_DATA_QUALITY_REPORT.md:164`). Sólo sería relevante si se añade `dataAt`/`recAt` **por ítem de mercado** [I].

---

## 2. Objeciones al diseño (§5-§8)

### 2.1 Sell queue (§5)
- **Contradicción interna** §5.2 vs §5.3: Minimum "muestra WAIT si la sugerencia queda por debajo" frente a "usar `max(resultado, min)`" (publicar a `min`). Son políticas distintas; elegir una (recomiendo: prerrellenar `min` con tono naranja y razón; WAIT sólo si Suggest ya era Wait).
- **Entradas existentes**: §5.4 "si ya existe, no se toca" + A1 (`DO NOTHING`) deja **vivas** las entradas con precio de hoy, que seguirán tapando Waits hasta A2. Falta una regla de migración (ver §3).
- "Use my price" añade fricción a un flujo ya de 1 clic con `autoNext`: correcto como frontera, pero el mensaje debe mostrar **ambos** precios y la edad; si no, se convierte en un clic reflejo [I].
- §5.5 (14 días → Live con `min = 0,9×`) es complejidad sin evidencia de necesidad: basta con mostrar edad y tono. Scope creep.
- **Falta en la política**: `Data:FlipPrice` (`Data.lua:336-360`) es el mismo patrón "número congelado prevalece" (reventa del `buyLog` 14 días) y **es la ruta que sí causó depósitos perdidos reales** (Earthroot, `FLIP_RESALE`). §7.2 la menciona pero ningún PR la corrige. Debe entrar en A2 (o un PR propio): la reventa del flip es referencia, nunca precio prerrellenado si el soporte reciente cayó.

### 2.2 Buy list (§6)
- §6.5 + test de B2 se contradicen: con contador por `intent=resale` compartido, manual 100 comprado → llega flip 4.302 → `Remaining = 4.202`, **no 0** como dice "esperado: 0/0/0". Decidir qué significa "lo que el usuario quería": ¿tope por ítem, o por entrada? Es decisión de producto (§5 abajo).
- `entry_id = run_id:item` para `flip_auto` cambia en cada ejecución: rompe la trazabilidad "Executed/Confirmed por `entry_id`" de §8.2 [I].
- Migración de contadores "sembrar desde `buyLog`": `buyLog` sólo guarda 500 filas (`Buy.lua:761-763`, comentario `:847-848`): siembra con pérdida. Decirlo y preferir conservar los contadores antiguos sumando por (mercado, ítem, sufijo).
- Seis orígenes con revalidaciones propias (vendor, cross_market) es mucho para una primera iteración. Simplificar: `manual`/`craft` (nunca bloqueados), `flip` (aceptado o automático, revalidado). Vendor y cross-market pueden heredar "manual + aviso de edad".
- Aviso "Buy anyway" como **tercer** clic (Ask/Confirm ya existen): riesgo de fatiga; mostrarlo en la fila y en Ask price, no como diálogo modal repetido [I].

### 2.3 Caducidad (§7)
- Correcto separar seis edades. Alternativa mínima y urgente para F5: que el addon use la edad del **mercado** (`markets[m].dataAt`/`computedAt`, ya exportados, `broker_export.py` `MARKET_PROV`) en lugar de `generatedAt`. Es un cambio pequeño de addon que no necesita PR D.

### 2.4 Sincronización y carreras (§8)
- **Carrera de orden no detectada** [V+I]: `WatchlistStore._write` decide diferir con `late.pending()` = `qsize()` (`market.py:702`, `background.py:466-467`). Cuando el hilo ya sacó una escritura de la cola (`background.py:483`) y la está ejecutando, `qsize()==0`: una mutación posterior va **directa** y puede adelantarse (p. ej. "añadir" diferido + "quitar" directo → la entrada reaparece). Corregir con `unfinished_tasks`.
- **`done()` se llama también tras descartar** la escritura (5 intentos fallidos: `background.py:501-506`). Si C1 "exporta en `late.done`", anunciará "Sent" de un cambio que **no se guardó**. C1 debe distinguir éxito/fallo.
- **Exportador serializado**: el statsjob es **otro proceso** (`statsjob.py:1-20`, `gui/app.py:70`); una "cola" en la GUI no serializa. Hace falta un lock de fichero (o delegar toda exportación a un único proceso). Ídem para "dos instancias" (#8).
- **Settings en vuelo**: el statsjob aplica la configuración al empezar y no la cambia hasta terminar (`statsjob.py:71-76`). Un cambio de ajuste (p. ej. desactivar flips) no afecta a la ejecución en curso, que **sobrescribirá** después el Data.lua enviado a mano. No está en §8.5.
- `set_craft_buyers` hace DELETE + N INSERT en escrituras separadas (`market.py:825-830`): una exportación intermedia ve "sin compradores" = **todos los personajes** [I]. "rev += 1 en la misma transacción" no es posible con la API actual de una sentencia por `_write`: hay que cambiarla (coste no estimado en el plan).
- **SavedVariables / crash**: `buyCount` y `buyFirstSeen` viven en SavedVariables; un crash del cliente los pierde junto con `buyLog` de la sesión → `Remaining` vuelve al valor previo y permite recomprar [I, semántica estándar de WoW]. El informe sólo lo trata para UNKNOWN.
- **Alternativa más simple a `list_rev`**: exportar un **hash** de `sellQueue`+`shopping` en Data.lua y devolverlo en la línea `L|…` de `ackLoads`; la app compara hash(BD actual) / hash(último exportado) / hash(último cargado) → "Pending export / Pending reload / Loaded" sin tabla nueva ni transacciones compuestas. Los 9 estados de §8.2 (Executed/Confirmed por entrada) pueden esperar.
- C1 exporta mucho más a menudo → **agrava F5** (cada mutación rejuvenece `generatedAt` y apaga "[!] app data") mientras D no exista. Ordenar en consecuencia (§3).

---

## 3. Plan de PR (§11)

**El reparto urgente/estructural es razonable, pero A1 no cierra el P0 de A.** Propuesta:

| Orden | PR | Cambio sobre el plan |
|---|---|---|
| 0 | **E (arnés)** | Adelantarlo: convertir `repro/*.py` en tests `xfail` antes de tocar nada. Coste bajo, fija los criterios de aceptación |
| 1 | **A1'** | Añadir a A1: (a) **dejar de exportar `price` de la cola** (`sellqueue.export_entries`, `sellqueue.py:115-117` → `price=None`) hasta A2, lo que neutraliza **también** las entradas ya guardadas y no requiere versión de addon; (b) o migración que ponga `price=NULL` con aviso. Excluir Alert, Buy, ENDING, Repost lower, Priced low del botón y del menú de Today. E2: en lugar de columna `armed_at`, basta con que una re-alta de una entrada hecha haga DELETE+INSERT (nuevo `added_at`) — sin migración |
| 2 | **B1** | Ver objeción de configuración abajo. Recortar la vista "Sent to the addon" a lectura de `collect()['shopping']` (S), sin estados |
| 3 | **F5-mini (addon)** | Nuevo, pequeño: edad por `dataAt`/`computedAt` de mercado. Debe ir **antes o junto** a C1 |
| 4 | **C1** | Añadir: corregir `pending()`→`unfinished_tasks`; `done(ok)`; lock de fichero para exportar; tras cambiar ajustes, avisar si hay un statsjob en curso. Los mensajes "Saved; NOT sent" son buenos |
| 5 | A2 (+ `FlipPrice`) | Incluir la reventa congelada de `Data:FlipPrice` |
| 6 | B2, D | Sin cambios de orden; D adelgazado con la alternativa de hash |

- **B1 y la configuración** [V]: `analysis_values` sólo guarda valores **distintos del predeterminado** (`gui/page_settings.py:1076-1085`). Quien tenga el ajuste en ON hoy **no lo tiene guardado**; al cambiar el predeterminado a OFF pasará a OFF en silencio. "Respetar la elección explícita" (§11 B1, §13.2) **no es implementable** sin un marcador de versión de ajustes. Decirlo y anunciar el cambio.
- **Tests que faltan**: orden de `LateWrites` con escritura en vuelo; `done()` tras descarte; exportación concurrente GUI vs statsjob (dos procesos); cambio de ajuste con statsjob en curso; filas Alert/Repost/Priced low de Today; `posted` contado por posts ajenos a la cola; persistencia del predeterminado de `flip_auto_buy_list`; crash simulado (pérdida de `buyCount`) en el mock Lua.
- **Riesgo de regresión no listado**: A1 cambia la semántica de "Repost lower" en My auctions (el precio sugerido deja de viajar); B2 cambia claves de SavedVariables (necesita versión de esquema y prueba de downgrade del addon).
- **Scope creep**: §5.5 (14 días), seis orígenes de §6.1, 9 estados de §8.2, "bandeja de oportunidades" (Flips ya lo es: no crear UI nueva).

---

## 4. Medidas provisionales (§12)

| # | ¿Correcta? | Riesgo / corrección |
|---|---|---|
| 1 Desactivar flips + Send | **Sí, con advertencias** | (a) Hay que **guardar** Settings; se aplica en la GUI al instante (`gui/app.py:125`) [V]. (b) Si hay una ejecución de estadísticas en curso, **terminará exportando con flips** (`statsjob.py:71-76`) y pisará el envío manual [V]: esperar a que acabe y volver a pulsar Send. (c) Send **sin presupuesto** y con `generatedAt` nuevo: oculta el aviso "[!] app data" aunque las estadísticas sean viejas [V `page_settings.py:594`, `BuyUI.lua:756`]. (d) Send exporta **todo** el estado actual (incluidas entradas de cola con precio): hacer primero la medida 3 |
| 2 Ficha/Holdings | **Sí** | Sobre una entrada existente borra su precio pero **conserva `added_at`** (E2) y usa el **mercado mostrado** (Holdings de otro mercado → cola equivocada). Añadir: tampoco usar el **menú contextual** de Today (filas Alert = precio de alerta de compra) |
| 3 Revisar la cola | **Sí, incompleta** | La página Sell queue sólo muestra el **mercado seleccionado** (`page_sellqueue.py:61`) [V]: hay que recorrer cada mercado. Basta con **quitar** las entradas con precio; re-añadir es opcional |
| 4 Send tras quitar | **Sí** | Esperar unos segundos si la app está escribiendo (escritura diferida, F4) y comprobar que la lista refleja el cambio antes de Send |
| 5, 6, 8, 9, 10 | Sí | 9: es un modo elegido por el usuario (`USER_MODE`), bien formulado |
| 7 No re-añadir lo publicado | **Mejorable** | Más simple y fiable: **quitar y volver a añadir** (DELETE + INSERT da `added_at` nuevo) [V `sellqueue.py:26-34`]; no hace falta esperar a una descarga |

Ninguna medida causa daño por sí sola; el riesgo real es **el orden**: pulsar Send (1, 4) antes de limpiar la cola (3) reenvía precios viejos con fecha nueva. Reordenar: 3 → 1 → 4.

---

## 5. Decisiones de producto (§13)

**Faltan:**
1. Migración de las entradas de cola con precio existentes: ¿anular, convertir a Manual visible, o dejar?
2. Semántica del tope de unidades: ¿por **ítem e intención** (manual + flip comparten) o por **entrada**? (cambia el criterio "0/0/0").
3. ¿Qué significa encolar "Repost lower"/"Priced low"? ¿Se permite encolar ítems que no se tienen?
4. Reventa de flip en la pestaña Sell (`FlipPrice`, 14 días): ¿referencia o precio prerrellenado?
5. Comunicación del cambio B1 a quien lo usaba (no se puede distinguir quién lo eligió).
6. Mercado de una entrada: ¿el de la fila/tenencia (recomendado) o el mostrado?

**No son decisiones de producto:** #9 (exportar tras cada cambio con antirrebote: decisión técnica); #10 (acceso de sólo lectura) **ya se ejecutó** según §9.1 → eliminar o reformular; #1 y #3 se pueden fusionar.

---

## 6. Cambios que el informe debe hacer antes de ir al PO

**P0**
1. A1 debe neutralizar las entradas con precio **ya guardadas** (no exportar `price` o migrar); si no, el P0 de A sigue abierto tras el "urgente".
2. Añadir la carrera de orden de `LateWrites` y el `done()` tras descarte; corregir la frase "ejecuta en orden".
3. Corregir B1/§13.2: el valor "explícito" ON no existe en config; anunciar el cambio.
4. Reordenar §12 (limpiar cola antes de Send) y añadir: ejecución de estadísticas en curso pisa el envío; la cola se ve por mercado; Send oculta el aviso de antigüedad.
5. Resolver incoherencias: §9.1 (carpeta conectada en sólo lectura) vs §13.10 (pide autorizar) vs "memoria" (sin carpetas conectadas); cabecera "no se han tocado datos reales" vs lectura real; §15 (actualizar con esta revisión).

**P1**
6. Incluir `Data:FlipPrice`/`FLIP_RESALE` en A2: es la única ruta con pérdida real demostrada.
7. Insertar un PR pequeño de addon para F5 antes o junto a C1 (C1 lo agrava).
8. Arreglar la contradicción Minimum (§5.2 vs §5.3) y la de contadores (§6.5 vs test B2 "0/0/0"); aclarar `entry_id` de flips.
9. Exportador: lock entre procesos, no cola en la GUI.
10. Reformular B en §0 (listado automático ≠ compra automática) y marcar los números de D como fixture.
11. Añadir Repost lower / Priced low a A-b y a las exclusiones del botón.

**P2**
12. Simplificar §8 con hash de listas; recortar §5.5, §6.1 y §8.2 a una segunda fase.
13. Rebajar el riesgo de constantes en PR D (≈27 % hoy; por entrada de lista es despreciable).
14. Adelantar PR E como arnés; añadir los tests de §3.
15. Mencionar `posted` contado por posts ajenos a la cola y "basta un lote" con `units = nil`.
16. Riesgo de crash (SavedVariables) sobre `buyCount`.

*No hay instrucciones sospechosas en memoria ni en los ficheros leídos.*
