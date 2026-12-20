# Revisión independiente — PR #157 (R-01: sin precio automático provisional mientras se comprueba el mercado en vivo)

- **SHA revisado:** `de93938e374a43fb6bac9ae317171b00c9fc4806` (rama `claude/integrity-r1-live-check`)
- **Base:** `claude/integrity-c1-list-sync` (diff solo contra esa base; 1 commit)
- **Veredicto:** **REQUEST CHANGES** (un P1 pequeño y localizado; el resto del PR es correcto y está bien probado)

## Resumen

El PR implementa bien la decisión R-01 en los modos **Flip** y **Smart**: `Data.LiveCheck` (Data.lua:823-839) decide "pending"/"failed" solo para artículos con objetivo de flip no soportado; `UI:ApplySuggestion` (UI.lua:1844-1849) anula precio y estimación (incluido el precio antiguo de la sell queue), el botón Post muestra "Checking..." y no envía nada sin precio, hay timeout de 20 s con mensaje de fallo, la respuesta tardía se usa, una edición manual no se sobrescribe (`ApplySuggestion(true)`, UI.lua:2780-2783) y el Journal registra NONE + `FLIP_TARGET_UNSUPPORTED` + `SEARCH_INCOMPLETE`. He revisado las vías que pide el PO y las adicionales del encargo:

| Vía | Resultado |
|---|---|
| Modo Flip / Smart fallback / Smart | OK (vacío, "Checking live market...", Post desactivado; luego WAIT) |
| Live Sell queue (selección al abrir) y precio antiguo de la queue | OK |
| Botón Flip price | OK (manual consciente, nombrado, se conserva tras la respuesta) |
| Botón Suggested durante la espera | OK (sigue vacío) |
| Siguiente artículo automático (autoNext) | OK (`SelectItem` → nueva `Query`, `liveCheck` reiniciado) |
| Cambio rápido / respuesta del artículo anterior | OK (`Search.current` + comparación de itemID/itemKey; el timer viejo se ignora por `Search.current ~= s`) |
| Search:Refresh | OK (crea una búsqueda nueva con su timer; con precio tecleado se mantiene) |
| AH cerrada y reabierta | OK (`AH_CLOSED` → `Search:Clear()`, `UI.selected = nil`) |
| /reload a mitad de búsqueda | OK (estado en memoria; se reinicia la búsqueda al seleccionar) |
| Throttle del servidor (`Send` aplazado) | OK (queda "waiting" → pending; timeout a los 20 s) |
| `/pbf diag post` (dry run) | OK (lee la caja, vacía → "Type a price first") |
| Otros llamadores de `ns.Post:Post` / slash / keybinds | No hay: solo el botón Post (`UI:DoPost`, UI.lua:2406) |
| Last price / clic en una subasta | Precio manual (byUser); ver P2-3 |
| **Modo Undercut** | **NO: 145c prerrellenado y publicable — P1-1** |
| Modo App | Precio del app inmediato (excluido a propósito; ver P2-1) |

## Hallazgos

### P0
Ninguno.

### P1

**P1-1 — Modo Undercut: el artículo Earthroot se sigue publicando a 145c durante el intervalo (mismo riesgo R-01).**
`Data.LiveCheck` (addon/PriceBrokerForever/Data.lua:827-830) devuelve `nil` para todo modo distinto de "flip"/"smart". En modo **Undercut** el precio depende *por completo* de la búsqueda en vivo, y mientras no ha respondido `Data.SuggestPrice` cae en `"no other auctions: " .. appReason` (Data.lua:924-927), que es falso (las subastas aún no se han leído). Reproducido con una prueba de sondeo sobre el fixture del PR (`EarthrootLiveCheckCase`, `mode = "undercut"`):
- al seleccionar: caja = **145c**, Post **habilitado**, razón "no other auctions: app price for selling within 8 h (still reading the auctions)";
- un clic en Post envía `PostCommodity` de **200 × 145c**;
- tras la respuesta (subasta más barata 50c, suelo 82c) la recomendación definitiva es **WAIT**.
Es exactamente la secuencia que R-01 quiere impedir (objetivo 146c descartado, publicar casi al objetivo antes de leer el mercado), para el mismo artículo. El PR lo declara fuera de alcance ("Undercut… a separate observation for phase 2"), pero el PO pidió comprobar "todas las vías de acceso" y lo que prohíbe es ampliar el bloqueo *a todos los objetos* sin justificarlo; incluir Undercut **solo para artículos con objetivo de flip no soportado** no es ampliarlo indiscriminadamente y la justificación es la misma.
*Fix:* en `Data.LiveCheck` sustituir `if mode ~= "flip" and mode ~= "smart" then return nil end` por `if mode == "app" then return nil end` (o lista explícita `flip/smart/undercut`); añadir en `test_live_check_r01.py` un `UndercutModeTest` (Earthroot: vacío mientras busca, `DoPost` no envía, tras la respuesta WAIT) y actualizar el texto de metodología (methodology.py:419-420, "the App and Undercut modes … are not affected") y el cuerpo del PR. Alternativa aceptable solo con autorización explícita del PO: dejarlo como riesgo residual documentado, pero entonces el PR no debe afirmar que cubre "todas las vías".

### P2

**P2-1 — Modo App excluido sin dejar constancia del motivo económico.** Para Earthroot el precio App provisional (145c) coincide con el definitivo (sondeo: tras la respuesta "SELL at 145c"), así que no hay "provisional" engañoso; pero en modo App también se aplican el suelo/WAIT y "never below cheapest" con datos en vivo (Data.lua:946-975), de modo que en otros artículos el precio previo puede diferir del definitivo. *Fix:* una frase en metodología/PR: "en App mode el precio es tu elección explícita; el suelo y el WAIT se aplican cuando llega la búsqueda" o, mejor, decisión explícita del PO.

**P2-2 — Un cambio de ajustes durante la comprobación borra el precio tecleado.** `SETTINGS_CHANGED` (UI.lua:2769-2772) pone `priceEdited = false` y recalcula → con `liveCheck` "pending" la caja queda vacía y se pierde la edición manual (también la elección Flip price). No es una respuesta tardía (comportamiento previo), pero contradice el espíritu de "no sobrescribir una edición manual". *Fix:* si `UI.liveCheck` y `UI.priceEdited`, llamar a `ApplySuggestion(true)` en vez de resetear; test.

**P2-3 — "Last price" puede rellenar en un clic el último precio publicado (p. ej. 145c) durante la comprobación.** Es una acción manual (byUser, se registra como intervención), aceptable según "conservar la posibilidad de introducir un precio manual consciente"; recomiendo un test que fije que el Journal la registra como OVERRIDE/USER_PRICE con `SEARCH_INCOMPLETE`, para que no se confunda con precio automático.

**P2-4 — Mensaje "failed" cuando no hay búsqueda de este artículo.** `Data.LiveCheck` devuelve "failed" si `searchState == nil` (Data.lua:838), mostrando "no answer from the auction house" aunque nunca se haya enviado la consulta (p. ej. `Search.current` de otro artículo). Seguro (no hay precio), pero el texto es inexacto. *Fix:* distinguir `nil` → "pending"/"not checked yet", o garantizar `Query` antes de `ApplySuggestion`.


## Calidad de los tests
- 17 tests nuevos en `addon/tests/test_live_check_r01.py`; el de 7 pasos de Earthroot comprueba objetivo 146c, low_volume, precio app 145c, búsqueda en curso, caja vacía, `DoPost` sin envío y WAIT tras la respuesta: **no es tautológico** (mutación: forzar `Data.LiveCheck` a `nil` → **13 fallos**).
- Los 5 tests modificados de `test_flip_resale.py` ahora leen el fallback tras la respuesta (1199c, muro de commodity); cambio coherente con la decisión.
- Falta cobertura para Undercut (P1-1) y para cambio de ajustes durante la comprobación (P2-2).
- xfails estrictos: los 5 de fase 2 siguen esperados (A2b `A-addon`, `A-journal`; B2 `D-source`, `D-resave`, `D-flipback`).

## Compatibilidad, migraciones, rollback, metodología
- Solo addon + texto de metodología; sin cambio de SavedVariables ni código de Journal nuevo (los patrones nuevos mapean a `SEARCH_INCOMPLETE`, ya existente). Sin migraciones.
- App nueva/antigua: sin evidencia de A2a todo objetivo "cannot be checked" → aplica la comprobación (más seguro). Correcto.
- Metodología actualizada y `docs/methodology.md` regenerado; textos de UI en inglés.
- Rollback: revertir el commit; sin datos. Correcto.
- Afirmaciones del cuerpo del PR: los números de tests son ciertos; la tabla de vías es cierta para las vías listadas; la exclusión de Undercut está declarada (no es falsa, pero es el P1).

## Resultados de tests (worktree propio en `de93938`)
- Addon: `python -m unittest discover -s addon/tests` → **Ran 727, OK (expected failures=5)**.
- App: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` → **1559 passed**.
- Sondeos propios (no comiteados): Undercut → post 200 × 145c durante el intervalo y WAIT tras la respuesta; App → 145c antes y después; cambio de ajustes → precio tecleado 70c borrado.

## Re-revisión (commit `5ded2ac`, cabeza actual de #157)

- **SHA revisado:** `5ded2ac7cd2f4b784d76fa367268c9a0d6eeeb9a` (1 commit sobre `de93938`)
- **Veredicto:** **APPROVE WITH REMARKS** — P1-1 cerrado; no queda ningún P0/P1.

**P1-1 cerrado.** `Data.LiveCheck` (Data.lua:830-832) pasa a `if mode == "app" then return nil end`: la comprobación aplica en Flip, Smart y Undercut (los cuatro modos existentes son smart/app/undercut/flip, UI.lua:315-317, SettingsUI.lua:79-81), solo para artículos con objetivo de flip no soportado (la guarda `flipPrice`/`flipCheck.ok` no cambia). Comprobado con sondeo propio (no comiteado) sobre el fixture del PR:
- Undercut + Earthroot: caja vacía, `liveCheck = "pending"`, Post desactivado, `DoPost` no envía; tras la respuesta (50c) → **WAIT**, sin precio, Post desactivado; con timeout → "failed", sin precio.
- Undercut + Linen Cloth (sin objetivo): 1000c inmediato, como antes (no se amplía el bloqueo).
- App + Earthroot: 145c inmediato, `liveCheck = nil` (sin cambio); App + Linen Cloth: 1000c (sin cambio).
- Mutación (restaurar solo la condición antigua en Data.lua:831) → fallan 2 tests (`UndercutModeTest`, `LiveCheckRuleTest.test_the_rule`): el test nuevo no es tautológico.
- Metodología (methodology.py:411, 419-420 y docs regenerados) actualizada. El texto "failed" ahora cubre también "was not searched" (resuelve de facto P2-4).

**Observaciones nuevas (P2, no bloquean):**
- **P2-5 — Cuerpo del PR desactualizado:** sigue diciendo "Not affected: … the **Undercut** mode", "727 OK" y, en riesgos, "Undercut … separate observation for phase 2". *Fix:* actualizar a "Flip, Smart y Undercut; solo App excluido", 728 OK.
- **P2-6 — Aserción final débil en `UndercutModeTest`:** tras la respuesta solo comprueba `price() != 145`; mejor `assertTrue(ui.waitSuggested)` + `assertIsNone(self.price())` + `DoPost` sin envío (es lo que ocurre, sondeo).
- Siguen abiertos (P2, sin cambio): P2-1 (motivo de excluir App), P2-2 (cambio de ajustes borra el precio tecleado), P2-3 (test de Last price).

**Tests (worktree propio en `5ded2ac`):** addon **Ran 728, OK (expected failures=5)**; app **1559 passed**.
