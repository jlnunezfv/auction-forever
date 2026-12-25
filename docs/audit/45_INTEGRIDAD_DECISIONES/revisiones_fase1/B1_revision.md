# Revisión independiente — PR #152 (B1: seguridad de la Buy list)

- **Veredicto: APPROVE WITH REMARKS** (sin P0; un P1 de política que el PO debe confirmar o que se corrige con un cambio de una línea)
- **SHA revisado:** `6767342352acc5d6369f48ecaa03895feb470dbe` (rama `claude/integrity-b1-buy-list`)
- **Base del diff:** `origin/claude/integrity-a1-sell-queue` (`ede4cc52`). Solo se revisa el alcance de B1 (17 archivos, +1008/−92).
- **Decisiones del PO:** 2, 7 (parte), 10 (parte, a nivel de exportación), 13 (§16 del informe 45).
- Revisión de solo lectura en un worktree propio (`/home/user/wt/rev-b1`, eliminado al terminar).

## Resultados de los tests (ejecutados por mí)

| Suite | Resultado | PR dice |
|---|---|---|
| App `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` | **1481 passed, 12 xfailed** (154 s) | 1481 / 12 (tabla de la pila) ✔ |
| Addon `python -m unittest discover -s addon/tests` | **668 OK, 14 expected failures** | igual ✔ (no cambia ningún archivo del addon) |
| `ruff check auction_forever tests run.py` | All checks passed | ✔ |
| `mypy` (lista de `pyproject.toml`) | no issues, 57 archivos | ✔ (pero `buylist.py` no está en la lista, ver P2-6) |

Nota: la sección "Tests" del cuerpo dice "1453 passed, 22 xfailed (base E0: 1425/26)", que son cifras de antes de apilarse sobre A1; la tabla "Local test counts per layer" (1481/12) es la correcta. Corregir la frase para evitar confusión.

## Comprobación de lo pedido

| Punto | Estado | Evidencia |
|---|---|---|
| OFF también en instalaciones existentes, con indicador único y sin inferencia | ✔ | `flipping.py:50` `AUTO_BUY_LIST = False`; `tuning.py:591` default `False`; `buylist.migrate` (`buylist.py:290`) quita cualquier `flip_auto_buy_list` guardado; `main_window.py:185-214` lo ejecuta una vez, guiado por `prefs["auto_buy_list_b1"]`; si guardar falla, no marca el indicador y lo reintenta. No intenta deducir un ON explícito (decisión 2). Un ON posterior se guarda (difiere del nuevo default) y persiste: `test_migrate_turns_it_off_once_and_a_later_on_sticks`. |
| Aviso (decisión 13) | ✔ | `buylist.NOTICE_TEXT`: qué, por qué, dónde (Settings › Flipping + presupuesto), cómo actualizar el addon (Send to addon + /reload), manual y crafting sin cambios, dónde ver lo que se envía. No modal (`box.open()`), una sola vez, solo si no hace falta el First-time setup. Explicación junto a la opción en Settings (help de `flip_auto_buy_list`). Tests: aviso una vez en instalación existente, ninguno en una nueva. |
| Las 7 condiciones de admisión realmente aplicadas con ON | ✔ | `buylist.auto_checks` (`buylist.py:~118-142`) + `plan` (`:185-220`): mercado propio, grado A (`AUTO_GRADES` fijo), `flip_ok=1` (SQL), `flip_support == SUPPORTED` y `flipsupport.ENABLED` (si está apagado no sale ningún flip), datos ≤ `AUTO_MAX_AGE_H` (escaneo más nuevo **≤ `computed_at`**, desconocido → retenido; respeta F9), unidades conocidas, presupuesto (0 = ninguno, mejores beneficios primero), sin entrada manual de la clave, sin exclusión vigente. Cada una tiene un test que retiene el flip con su motivo (parametrizado), incluido "escaneo posterior a la ejecución ignorado". |
| Política de exclusión | ✔ con P1 | Clave mercado+ítem+sufijo+intención (`resale`); la crea **cualquier** `remove_shopping` (`market.py:770`); la levanta cualquier `add_shopping` (`market.py:759`); un nuevo cálculo de estadísticas no la levanta (test). Caduca a los 7 días por defecto → ver P1-1. |
| "Prepared for addon" = exportación | ✔ | `broker_export.shopping()` delega en `buylist.plan()`; la vista usa `buylist.prepared()` sobre el mismo `plan()` con el mismo `home` (`prefs["home_market"]` en GUI; `settings.home_market(base)` lee el mismo prefs.json en `export_after_download`). Test `test_prepared_view_matches_the_export_exactly` compara vista == `collect()['shopping']` == `shopping()` y cuenta las entradas en el Lua generado (no es tautológico: compara tres caminos y el texto Lua). Diferencias residuales documentadas: reloj de carga vs reloj de exportación (segundos en el borde de 6 h). |
| Crafting nunca bloqueado | ✔ | Las entradas de crafteo se añaden después, con clave `(market, item, "craft")`, sin pasar por `auto_checks` ni por exclusiones; `remove_shopping` solo excluye la intención `resale`. Test guardián `test_craft_reagent_not_blocked_by_flip_checks_or_resale_exclusion`. Las entradas manuales tampoco pasan por ningún control de flip. |
| "Add anyway" registrado | ✔ parcial (por diseño, B2 lo lleva al addon) | `page_portfolio.trade` → `skip_reason` → diálogo con el motivo y botón "Add anyway" → `my_shopping.note = "Manual exception (added anyway): <flip_why>"`; nueva columna Note. El `note` no viaja a Data.lua (B2). Ver P2-1 (solo funciona desde la fila Skip de Flips). |
| Presupuesto default 0 | ✔ | `flip_auto_budget` default 0 = "no se envía ningún flip automático"; al activar sin presupuesto, todos quedan retenidos con el motivo "No budget for automatic flips (Settings, …)". Aviso y ayuda lo dicen. Coste = `maxPrice × units`, orden por `flip_profit`. Ver P2-3 sobre su semántica temporal. |
| Decisión 10 (parte) | ✔ | Con una entrada manual de la misma clave, se exporta la manual y el flip aparece como retenido ("never widens a limit you set"). El desglose por intención y el contador compartido (40 compradas → quedan 60) son B2 / decisión 8, fuera de alcance. |
| Migraciones | ✔ | Solo `CREATE TABLE IF NOT EXISTS buy_exclusions` (aditiva, en `dbfiles.ADDON_TABLES` → addon.db). No necesita número de migración (no altera tablas existentes). El indicador de prefs es idempotente. |
| Compatibilidad app ↔ addon | ✔ | Formato de Data.lua sin cambios; el addon solo recibe menos (o ninguna) entrada `source="flip"`. App antigua tras downgrade: ignora tabla y pref, vuelve a ON (documentado en Rollback). |
| Metodología | ✔ | `methodology.py` y `docs/methodology.md` regenerado (lo comprueba `test_flipping`); describe default OFF, garantías, exclusión, Add anyway y Prepared for addon. |
| xfail estrictos | ✔ | `E0:B-default`, `E0:B-filter`, `E0:D`, `E0:B1-notice` pasan a tests normales; el fixture de D usa ahora un flip de grado A, de modo que **solo** la exclusión lo mantiene fuera (más estricto que antes, bien). |
| Texto de UI en inglés | ✔ | Todo el texto nuevo en inglés. |

## Hallazgos

### P0
Ninguno.

### P1

**P1-1 — La exclusión caduca sola a los 7 días: un flip retirado por el usuario vuelve automáticamente.** `tuning.py:615` (`flip_exclude_days`, default 7), `buylist.py:48` (`EXCLUDE_DAYS = 7`), `buylist.py:73-87`.
La decisión 10 dice "Borrar una entrada = 'ya no quiero esta operación': política de exclusión que **evite la reaparición automática** sin bloquear decisiones futuras", y la 7 dice que lo rechazado no reaparece por sí solo. Un temporizador de 7 días es exactamente una reaparición automática sin acto del usuario. El caso Earthroot (D) se reproduce a los 7 días con ON: se borra la entrada manual 40c×100 y el flip 59c×4.302 vuelve el día 8 (con contador nuevo, porque el contador compartido es B2). El periodo de 7 días es una elección del PR, no del PO (§16 no la fija). Mitigantes: la lista automática está OFF por defecto y limitada por presupuesto (default 0).
**Corrección:** default `flip_exclude_days = 0` (solo termina al volver a añadir el artículo, lo que ya cumple "sin bloquear decisiones futuras") y dejar el plazo como opción; o bien obtener la confirmación expresa del PO de los 7 días y anotarla en el cuerpo del PR y en la metodología. Ajustar `ADDED_KEYS` en `test_reconfigure.py` y el test de ciclo de vida.

### P2

**P2-1 — "Add anyway" solo detecta el Skip en la página Flips.** `page_portfolio.py:63-67` (`skip_reason` exige `row["decision"] == "Skip"`, que solo pone `page_lists.py:378`). Desde la ficha del artículo (`page_item.py:762-769`, rellena con `data.kpis()`, que trae `flip_ok`/`flip_why`) o desde Market (`page_market.py:111-116`) se puede añadir a la Buy list un flip con `flip_ok=0`, con `flip_max_buy` prerrellenado, sin aviso ni nota de excepción. La decisión 7 pide distinguir siempre la excepción manual frente a una recomendación negativa. **Corrección:** en `skip_reason` usar `row.get("decision") == "Skip" or (row.get("flip_ok") == 0 and row.get("flip_max_buy"))`, y un test con una fila de `kpis()`.

**P2-2 — "Mercado propio" inferido cuando el usuario no lo eligió.** `buylist.py:169` usa `broker_export.home_market`, que sin preferencia ni escaneo del addon devuelve `markets.DEFAULT_MARKET` (`broker_export.py:189`). Con ON, los flips de "PvE Horde" se tratarían como "My auction house" aunque el usuario nunca lo haya dicho. La decisión 2 pide mercado propio y, si faltan garantías, opción limitada con explicación. **Corrección:** en `plan`, si no hay `home` elegido ni escaneo del addon, retener todos los flips automáticos con el motivo "Choose My auction house in Settings"; test.

**P2-3 — El presupuesto es de exposición por exportación, no de gasto en el tiempo.** `buylist.py:185-210` y help de `flip_auto_budget` ("Most gold all automatic flips together may cost"). Es la suma de `maxPrice × units` de la lista actual; los contadores del addon para flips van por `buyFirstSeen` (`addon/PriceBrokerForever/Buy.lua:810-828`), que se poda; un flip que sale y vuelve a entrar renueva su cupo. §6.2 hablaba de "tope de gasto por día". Aceptable para B1, pero el texto debe decir lo que hace: "Most gold the automatic flips on the list at one time may cost (most to pay × units); it is not a daily limit". Anotar para B2.

**P2-4 — Solo el diálogo "Clear buy list" explica la exclusión.** `page_portfolio.py:411-412` (quitar una fila) y `:455-461` ("Remove not for sale") también crean exclusiones, sin decirlo. "Remove not for sale" quita entradas porque no había oferta, no necesariamente porque el usuario ya no quiera la operación. **Corrección:** misma frase en ambos casos o, para "Remove not for sale", no crear exclusión (pasar un indicador a `remove_shopping`).

**P2-5 — Cambiar `flip_exclude_days` es retroactivo y la tabla no se poda.** `buylist.py:77-86` calcula la caducidad con el valor actual: pasar a 0 resucita exclusiones ya vencidas (en dirección conservadora) y nunca se borran filas; con 0 la pestaña "Held back" las acumula para siempre. **Corrección:** guardar `ends_at` al crear la exclusión, o podar las vencidas al leer; mostrar en Held back solo las de items con flip actual o de los últimos N días.

**P2-6 — `buylist.py` no está en la lista de `mypy`.** `downloader/pyproject.toml` `[tool.mypy] files`. El cuerpo dice "mypy: no issues", lo que es cierto solo porque el módulo nuevo no se comprueba. **Corrección:** añadir `auction_forever/buylist.py` a la lista (y corregir lo que salga).

**P2-7 — La garantía "soporte reciente" apagada no deshabilita la opción en Settings.** Con `flip_support` off, el ON no envía nada y solo se explica en Prepared for addon › Held back (`buylist.py:~125`). La decisión 2 dice "la opción queda deshabilitada o limitada con explicación": se cumple "limitada", pero la explicación debería verse también junto a la opción en Settings (texto dinámico o deshabilitar el checkbox con tooltip).

**P2-8 — Aviso solo si "no hace falta el First-time setup".** `main_window.py:206`. Una instalación con datos pero sin claves de API (p. ej. solo addon) que nunca cerró el setup no ve el aviso, aunque tuviera la lista ON. Riesgo bajo (está documentado). **Corrección opcional:** considerar existente también si hay `my_shopping`, `item_kpis` o un `sync_publish_log` escrito.

**P2-9 — Cifras de tests contradictorias en el cuerpo del PR** (ver arriba): "1453 passed, 22 xfailed" frente a 1481/12 real.

## Fuera de alcance (bien excluido)
Contador compartido por intención y "quedan 60" (B2/decisión 8), aviso en el addon para excepciones (`warn`, B2), exportar en cada mutación (C1), `marketSnapshotAt` (A0, el PR usa un sustituto estricto y lo etiqueta como tal). No se añade arquitectura de navegación nueva: la vista es una pestaña dentro de la Buy list existente.

## Rollback
Revertir el PR es seguro: tabla y pref inertes para el código antiguo; el código antiguo vuelve a ON por defecto (documentado).
