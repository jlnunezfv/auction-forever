# 09. App ↔ addons: el ciclo de punta a punta desde la experiencia del jugador

**Estado:** propuesta del 20-12-2026. Auditoría sobre `main` `e010d83` (app 2.0.572, Price Broker 2.12.0, Scanner 1.10.0). Sin cambios de código.
**Fuentes:** [especialistas/E_DESKTOP.md](especialistas/E_DESKTOP.md) §3 (y E-10…E-14, E-22), [especialistas/A_IA.md](especialistas/A_IA.md) A-09, [especialistas/C_VISUAL.md](especialistas/C_VISUAL.md) §4.7, B-18/B-19 de [especialistas/B_UX.md](especialistas/B_UX.md), y el backlog [14_BACKLOG_UX.md](14_BACKLOG_UX.md).
**Integridad económica:** [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md). Este documento no repite sus hallazgos; solo los resume en §6.
**Etiquetas:** [Código] (`fichero:línea`; `PBF/` = `addon/PriceBrokerForever/`), [Captura] (base ficticia), [Especialista X], [Hipótesis].

---

## 1. El ciclo tal como existe [Especialista E §3.1; Código]

```
 Blizzard API ──(download every 15 min)──▶ APP ──(stats run, or "Send…")──▶ Data.lua
                                            ▲                                   │
                                            │                     read only at login or /reload
                                            │                                   ▼
             import every 5 min ◀── SavedVariables ◀──(written only at /reload or logout)── GAME
             (scans, posts, buys, mail, journal)            (Price Broker · Scanner)
```

Tres hechos de WoW que la interfaz debe asumir y explicar, porque no se pueden cambiar [informe 45 §8.3]:
1. El addon **solo lee** Data.lua al entrar o con `/reload`.
2. El juego **solo escribe** sus ficheros al hacer `/reload` o salir.
3. No hay canal de vuelta en tiempo real: "el juego cargó X" se sabe **una sesión después**.

---

## 2. Lo que el jugador tiene que recordar, repetir o adivinar

| Momento | Qué tiene que saber | Dónde se lo dice hoy | Tipo de carga | Propuesta |
|---|---|---|---|---|
| Tras escanear en el juego | "Haz /reload o sal para que la app lo vea" | *Tooltip* del tile Import in-game (`syncstate.py:155-157`) y subtítulo de In-game scans [Código] | **Recordar** | Línea en la barra de contexto: `In-game 13:40` y, si hay escaneos sin guardar posibles, consejo en Data › Status |
| Tras el /reload | "La app lo verá en ≤5 min o pulsando Import" | Hora del *tile* ("next check ~HH:MM") | **Adivinar** | `Imported 14:07 ✓ (scan + mail + journal)` visible, no solo la hora |
| Tras importar | "Las recomendaciones se recalculan en la próxima ejecución" | Nada | **Adivinar** | Estado "Updating advice…" en la barra; Today con "checked HH:MM" (UX-007) |
| Precios nuevos escritos | "Haz /reload para cargarlos" | Today: "Prices sent to the addon: …" [Captura [today_today](capturas/actual/1920-oscuro/today_today.webp): "never yet"] | **Recordar** + **adivinar si ya lo hizo** | `Sent 14:07 · Loaded in game 13:20 → /reload to load the newer prices` (E-11) |
| Quitar o vaciar una lista | "Pulsa Send y haz /reload" | Nada: quitar no reenvía (`page_sellqueue.py:69-77`) | **Recordar un paso oculto** | Reenvío automático + *toast* `Removed — sent to game, type /reload` (UX-006) |
| Encolar algo | "¿A qué casa fue?" | "Added to the sell queue…" sin casa [Código `core.py:243-244`] | **Adivinar** | `Added to the sell queue of PvE Horde (live price)` |
| Mirar otra casa | "Lo que encole no aparecerá en mi juego" | Pie gris de 9 pt "Showing: PvE Horde auction house" [Captura] | **Recordar** | Chip de casa en la barra superior, con marca si no es la tuya (UX-014) |
| Escaneo incompleto | "Escanea otra vez" | *Issue* `scan_incomplete` en Sync & health | **Buscar** | Aviso en Today › Fix now |
| Actualizar addons | "Necesito un token de GitHub" | Settings › Advanced; el tile lleva a Settings sin explicar | **Descubrir** | Mensaje explícito en el tile (UX-034) |

Resumen: el jugador carga en la memoria **cuatro reglas** (/reload tras escanear, /reload tras enviar, enviar tras quitar, mirar la casa correcta) y **adivina dos estados** (si la app ya importó y si el juego ya cargó). El objetivo de diseño es que **ninguna** de las seis dependa de su memoria. [Hipótesis de diseño]

---

## 3. Coherencia de nombres

| Concepto | Nombres actuales | Problema | Nombre canónico propuesto |
|---|---|---|---|
| Enviar datos al juego | "Send to Price Broker now" (Sell queue), "Send to addon" (Crafting), "Send prices now" (Settings), envío implícito al encolar, "with the next export" (Buy list) [B-18] | Cuatro verbos para una acción | **"Send to game"** |
| Importar del juego | *Tile* "Import in-game", página "In-game scans", addon "Auction Forever Scanner"; el *tile* importa también Price Broker (bolsas, subastas, oro) [E §3.3] | El nombre sugiere solo escaneos | **"Import from game"** (tile) · página **"In-game scans"** para escaneos |
| Lo enviado | "Prices sent to the addon" (Today) | No dice si el juego lo cargó | **"Sent to game"** / **"Loaded in game"** |
| Sell within | App: `timing_horizon` (consejo de esperar); addon: `sellWithin` por personaje (qué precio usa) [E-12] | Mismo nombre, otro ajuste | App: **"Sell-now-or-wait advice compares the price for"**; addon conserva "Sell within" |
| Precio recomendado | App: "Recommended price aims for"; addon: `priceMode` (app / smart / undercut / flip) | Dos ejes sin explicación común | Help › Game ↔ app loop explica ambos; en la cola, modos **Live / Minimum / Manual** (informe 45 §5.2) |
| Casa de subastas | "My auction house", "Auction house shown now", "Your auction houses", "Showing: …" | Cuatro ajustes | **"My auction house"** (por facción) + chip **"Viewing: …"** |
| Lista de compra | App "Buy list" (solo manuales); addon "AF-Buy" con flips automáticos y crafting [UX-002] | Lo que ves ≠ lo que el juego compra | **"Shopping list"** con secciones Automatic / Added by you / For crafting |
| Rutas citadas en textos | Addon: "Opportunities, right-click" (`BuyUI.lua:750`), "Portfolio, Buy list" (`Buy.lua:270`), "Settings > Price Broker Forever" [B-19] | Señalan pantallas que ya no existen | Pasada de copy + test de rutas contra `DESTINATIONS` |
| Marcas de estado | Addon: 7 marcas ASCII fijas `[OK] [!] [X] [?] [...] [i] [-]`; app: 6 vocabularios; "!" = consejo "Repost lower" [C §4.4] | Contradice la regla del addon (WAIT sin `[!]`) | Mapa único de [10_SISTEMA_VISUAL.md](10_SISTEMA_VISUAL.md) §6 |

---

## 4. Barra de contexto de tres señales (propuesta)

Una sola línea en la barra superior, visible en todas las páginas, con **tres flujos** y un único punto de color que resume el peor de ellos. Maquetas: [B · Today](maquetas/png/B_main.webp), [B · Sell queue](maquetas/png/B_queue.webp), [B · Sync error](maquetas/png/B_syncerr.webp), [B · Old data](maquetas/png/B_stale.webp).

```
[◀ ▶] [Search items, pages, settings…  Ctrl+K] [PvE Horde · EU ▾]      ● Data 12 min · In-game 13:40 · Sent to game 14:07 ✓
```

| Estado | Texto de la tercera señal | Punto | Al pulsar |
|---|---|---|---|
| Todo cargado | `Sent to game 14:07 ✓` | verde | Data › Status |
| Enviado, no cargado | `Saved · waiting for /reload …` | azul (info) | Data › Status con la explicación |
| Fallo de escritura | `Not sent: Data.lua write failed ✕` | rojo | Banner con "Retry now" |
| Datos viejos (primera señal) | `Data 3 h 40 min old` | ámbar | Banner con "Download now" |
| Nunca enviado | `Not sent to game yet` | gris | Data › Status |

Reglas de redacción:
- **Nunca decir "received" o "loaded" porque Data.lua esté escrito.** "Loaded in game" solo cuando el juego lo ha confirmado en un fichero importado (informe 45 §8.2).
- Cada señal es **texto + punto**, no solo color (accesibilidad, [08](08_ESCRITORIO_ACCESIBILIDAD.md) §4).
- Las horas son absolutas (14:07) y la edad relativa solo para los datos (12 min).
- El título de la ventana repite el estado crítico: `AF · /reload pending`.

Coste: los dos *tiles* de versión de addon (Scanner, Price Broker) pasan al pie del sidebar como texto ("Price Broker 2.12.0 ✓"), y los *tiles* Download API / Import in-game se sustituyen por las dos primeras señales. [Especialista E §4.1; A-09]

---

## 5. Data › Status (propuesta)

Maqueta: [B · Data › Status](maquetas/png/B_data.webp) (`prototipo.html#B_data`). Sustituye la **pregunta** de Sync & health ("¿está la evidencia completa?") por la del jugador ("¿fluye todo?"). Comparar con la actual [Sync & health](capturas/actual/1920-oscuro/data_synchealth.webp), que muestra "The seven stages (as the app knows them)", receipts y runs.

**Bloque superior: tres tarjetas, una por dirección**
```
● Blizzard → app      Prices downloaded 14:02 (12 min)        Next in 48 min · 1,204 requests today
● Game → app          Imported 13:40 (scan + mail + journal)  425 decisions · 0 gaps
● App → game          Sent 14:07 · rev 42                     Loaded in game: rev 41 (13:38) — /reload pending
```

**Tabla por lista**

| List | Saved in app | Sent | Loaded in game | State |
|---|---|---|---|---|
| Sell queue | rev 12 · 14:06 | 14:07 | rev 11 | … waiting for /reload |
| Shopping list | rev 30 · 13:30 | 13:31 | rev 30 | ✓ loaded |
| Craft list | rev 4 · 12-19 | 12-19 | rev 4 | ✓ loaded |

Los estados posibles por lista y por entrada son los del informe 45 §8.2, con estas palabras de interfaz: **Saved in app · Waiting to send · Sent · Waiting for /reload · Loaded in game · Done (posted/bought) · Failed · Unknown**. Las siete etapas técnicas actuales, los *receipts* y el Decision Journal pasan a **Data › Addon sync** (detalle) y a **Lab**.

### 5.1 Errores y recuperación

| Situación | Hoy | Propuesta (texto) |
|---|---|---|
| No se pudo escribir Data.lua | Today añade "Last try failed: …" en naranja con color fijo; *issue* en Sync & health; el sidebar no lo refleja [Código `page_home.py:183-185`] | Banner rojo en la página afectada y en la barra: `[X] Your changes are saved in the app but NOT sent to the game. Data.lua could not be written (file in use). The game still has the list from 10:05 (rev 11). [Retry now]` + tabla "In app / In game / Difference" ([B_syncerr](maquetas/png/B_syncerr.webp)) |
| Falla la importación | Barra de estado "In-game scans failed: …" y *tile* naranja [Código `app.py:360-362`] | `Could not import from the game: <reason>. [Retry] [Open log]` |
| Excepción interna | Texto Python crudo en la barra de estado: "Analysing my auctions failed: unsupported operand type(s) for /: 'NoneType' and 'int'" [Captura] | `Could not analyse your auctions. Advice may be incomplete. [Open log]`; la excepción solo en el Log (UX-026) |
| El juego usa una lista vieja | No se detecta | `The game is using lists from 13:02 (rev 40); the app has rev 42. Type /reload.` (informe 45 §8.4) |
| Addon antiguo sin revisiones | — | Estado **Unknown** con `Update Price Broker to see what the game loaded.` |
| Actualizar addons sin token | El *tile* lleva a Settings | `Addon updates need a GitHub token while the addons are private. [How to get one]` |

---

## 6. Integridad de las decisiones (resumen del informe 45)

Resumen en cinco líneas; los detalles, reproducciones y el plan de PR están en el [informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md):
1. **A.** El precio de la Sell queue sustituye al análisis en vivo del addon, incluido un Wait por suelo; el botón de Today encola en bloque a `price_24h_80` sin confirmar.
2. **B.** La lista automática envía al juego todos los flips `flip_ok=1` de todos los mercados, también de grado C, sin mostrarlo en la app ni revalidar al exportar.
3. **C.** Quitar o vaciar listas, y las altas manuales en la Buy list, no reescriben Data.lua.
4. **D/E.** Una compra manual borrada reaparece como flip automático con otro máximo, y una re-alta en la cola sobrescribe la anterior o no llega nunca al addon.
5. **Propuesta:** recomendaciones con procedencia y caducidad, modos Live / Minimum / Manual, revisiones por lista y estado "Loaded" confirmado por el juego.

En este documento, eso se traduce en la barra de tres señales (§4), Data › Status (§5) y la columna **"In game"** por entrada de la Sell queue ([B_queue](maquetas/png/B_queue.webp)).

---

## 7. Sell queue: lo que ve el jugador (propuesta)

Maqueta [B · Sell queue](maquetas/png/B_queue.webp):

| # | Item | Units | Price mode | Price | Advice now | In game |
|---|---|---|---|---|---|---|
| 1 | Mageweave Cloth | 200 | Live ▾ | Price Broker decides at the AH | SELL | ✓ Loaded in game |
| 2 | Arthas' Tears | 100 | Minimum ▾ | never below 2s 40c | SELL | ✓ Loaded in game |
| 3 | Elixir of Agility | 8 | Manual ▾ | 42s 00c (set 3 d ago) [!] Price 3 days old | SELL | … Pending /reload |

Encabezado: `Saved and sent 14:07. Type /reload in the game to load it. [Why?]`. Leyenda: "Live: Price Broker prices at the AH with live data. It can still say WAIT. · Minimum: live, but never below your minimum. · Manual: your exact price; the game shows it as "your price", with the live advice next to it." (Datos ficticios de la maqueta.)

---

## 8. Recorridos clave antes y después

| Recorrido | Hoy (estimación de pasos) | Propuesto |
|---|---|---|
| J12: poner a la venta lo de las bolsas | 1 clic en "Add the Sell rows…" sin control → recordar /reload → adivinar si cargó | "Review sell list…" → marcar → "Queue 7 items" → la barra pasa a "waiting for /reload" → tras el /reload y la importación, "✓ Loaded" |
| Quitar un precio equivocado de la cola | Remove → (nada llega al juego) → buscar "Send to Price Broker now" → /reload | Remove → *toast* "sent to game, type /reload" → /reload |
| Saber si el juego tiene mis precios | Data & health › Sync & health, leer etapas 6–7 | Mirar la barra de contexto |

Las cifras de pasos son estimaciones de recorrido, no mediciones con usuarios (no hubo usuarios).

## 9. Trazabilidad

| Tema | Origen | Backlog |
|---|---|---|
| "Loaded in game" no visible | E-11, A-09, B-18 | UX-008 |
| Quitar no reenvía; cola por casa mostrada | E-13, E-14 | UX-006 |
| Precio de cola que se impone | E-10, E-21, D-14 | UX-001 |
| Lista automática invisible | B-01, D-12, A-06 | UX-002 |
| Casa escondida | A-05, B-11 | UX-014 |
| Nombres incoherentes, textos obsoletos | E-12, B-18, B-19, A-07 | UX-041 |
| Data & health y Status | A-10, E-19 | UX-032 |
| Errores crudos | captura | UX-026 |
| Token de GitHub | E-22, B-22 | UX-034 |
