# Revisión independiente — PR #153 (A2a: precio de reventa de flip seguro, decisión 12 + F10)

- **Rama:** `origin/claude/integrity-a2a-flip-resale`
- **SHA revisado:** `b00d517ffb6c945ee6c36e4a009009a0019406d7`
- **Base del diff:** `origin/claude/integrity-a0-freshness` (`1de3d93`). Solo se revisa el alcance de A2a (commit `ff43fbf` + merge de A0).
- **Referencia:** informe 45, §16.1 decisión 12 (y 5 en parte), §16.2 F10, §16.3 (A2a), §9.4 (Earthroot)
- **Worktree propio:** `/home/user/wt/rev-a2a` (detached en el SHA revisado). No se ha modificado nada del repositorio.

## Veredicto: **APPROVE WITH REMARKS**

A2a hace lo que la decisión 12 y F10 piden, y no se sale de ese alcance:

- **Un único punto de validación.** `Data:FlipPrice` (`Data.lua:405-436`) devuelve ahora `(precio, origen, check)`, y todas las rutas de F10 leen ese mismo `check` (`Data:FlipCheck`, `Data.lua:459-481`): el modo de precio Flip (`Data.Suggest`, `Data.lua:789-807`), el botón "Flip price" (`UI.lua:1327-1338`), la línea verde (`UI.lua:2126-2131`, `UI.FlipTargetLine`), My history (`UI.lua:2106/2116`, `UI.HistoryBlocks`), `UI:ApplySuggestion` (`UI.lua:1820-1823`), lista de compra (`app.shopping`), `buyLog` y Journal. No queda ningún otro consumidor: he buscado `FlipPrice`, `Data.Suggest`, `resell` y `priceMode` en todo el addon. `Buy.lua` y `BuyUI.lua` solo usan `resell` en la decisión de compra, que queda fuera del alcance.
- **Regla.** El objetivo solo es la recomendación si se cumplen las tres condiciones: `fs = supported`, `fsR ≥ objetivo` y `now − fsAt ≤ maxAgeH`. Por defecto `maxAgeH` es 6 h y se configura en la app. Si falta cualquiera de ellas, el addon da la recomendación Smart con suelo, Wait, muro, gear y coste de crafteo, y añade al motivo "original target of the flip (X) not used: …". En Lua no se calcula ninguna estadística.
- **`fsAt`.** Es el `t_end` del propio check (`flipsupport.evaluate`, `flipsupport.py:154-155`), es decir, el escaneo más reciente que leyó. `item_kpis` se reescribe entero en cada ejecución (`kpis.py:1320-1321`), así que una reexportación no rejuvenece la evidencia. Es coherente con F9.
- **`fsR`.** Es exactamente el precio que se comprobó: `flipsupport.check(..., f.resell)` y `apply()` no modifican `f.resell` (`analysis.py:809-814`).
- **Export.** La evidencia se envía completa o no se envía (`broker_export._flip_evidence`) y va en las últimas posiciones. El addon la lee por nombre (`app.fields`), así que un addon antiguo la ignora.
- **Data.lua antiguo o sin evidencia.** Da `status = "unknown"` y el texto "cannot be checked". El modo Flip devuelve entonces Smart y el botón sigue funcionando.
- **Uso manual.** Queda registrado con `USER_FLIP_TARGET` (`Journal.lua:1853-1856`), siempre en segunda posición después de `USER_PRICE`, de modo que el límite de 3 códigos no lo descarta. `UI.flipTargetChosen` se limpia en `SetPrice`, al teclear y al cambiar de artículo (`SelectItem` → `ApplySuggestion` → `SetPrice`).
- **Importación en la app.** `decisionjournal.CODES` acepta `FLIP_TARGET_UNSUPPORTED` y `USER_FLIP_TARGET` (`decisionjournal.py:120-123`). He comprobado lo que dice el PR sobre una app antigua: el registro se rechaza como `Malformed`, `ack_ranges` solo confirma ids almacenados (`decisionjournal.py:953-980`) y por tanto el addon lo conserva en su anillo.
- **Caso Earthroot.** Objetivo 1s46c con `low_volume`. Lo he reproducido en Lua con las cifras del §9.4: `floor` 82c, app 145c, subasta más barata 50c. Resultado: Wait, con el motivo "…The original target of the flip (1s46c) not used: not selling recently". Con "Never below floor" desactivado el addon recomienda 49c. **El modo Flip ya no publica a 1s46c de forma automática.**
- **Objetivo soportado pero bajo el suelo.** También da Wait, porque el suelo y el Wait se aplican después del objetivo.
- **Migraciones.** No hay paso nuevo. `flip_support_at` es una columna aditiva de `kpis.V2_TYPES` que `HistoryDB` añade al abrir la base (`history.py:360-361`). La numeración 32/33 de A1/A0 queda intacta y C1 empieza en 34.
- **Metodología.** Se actualizan §8 (con la regla escrita como fórmula) y §28 (los tres códigos), y se regenera `docs/methodology.md`. El nuevo ajuste "Original flip target: evidence valid for" (`tuning.py:696-702`) aparece en la metodología.
- **Textos de UI.** Todos en inglés.
- **Rollback.** Es razonable: la columna es aditiva y el addon, ante la duda, recae en Smart.

No encuentro ningún camino por el que el addon proponga o rellene automáticamente un objetivo no validado.

## P0
Ninguno.

## P1
Ninguno.

## P2

### P2-1 — Con app nueva y addon antiguo la pérdida de Earthroot sigue siendo posible, y nada lo avisa
- El PR lo documenta: el addon antiguo ignora `fs/fsR/fsAt` y en modo Flip sigue publicando al objetivo. Es la única ruta con una pérdida demostrada (§9.4), y la app no tiene forma de enterarse de que el addon instalado no trae la corrección. El TOC no se ha subido de versión, y es decisión del PO.
- **Arreglo propuesto (cuando el PO decida la publicación):** subir la versión del TOC. La app ya recibe la versión del addon en cada registro del Journal (`c.av`, `Journal.lua:1878`), así que puede mostrar un aviso del tipo "your Price Broker Forever is older than X: Price mode Flip may post at an unchecked resale target" cuando la versión importada sea menor que la mínima. Como mínimo, debería figurar en las notas de la versión.

### P2-2 — Riesgo residual: Earthroot puede salir a 1s45c por la vía Smart mientras se leen las subastas
- Lo he reproducido. Con `low_volume`, sin subastas leídas todavía y un precio de app de 145c (el `price_24h_80` del §9.4), el respaldo Smart propone **145c** ("app price for selling within 8 h; … not used"), igual que haría en modo Smart. Cuando termina la búsqueda pasa a Wait. No es una regresión de A2a ni entra en su alcance (es el riesgo de modelo que el §9.4 trata aparte, y corresponde a B2 o fase 2). Pero responde con precisión a la pregunta "¿Earthroot ya no se publicaría a 1s46?": a 1s46 no, aunque la recomendación inicial puede ser casi la misma mientras dure la búsqueda.
- **Arreglo propuesto:** documentarlo en "Out of scope / risks" del PR. En fase 2, valorar que, cuando `FLIP_TARGET_UNSUPPORTED` y la búsqueda está incompleta, no se proponga ningún precio.

### P2-3 — La afirmación de que "la app distingue objetivo original y recomendación de salida actual" es solo parcial
- El cuerpo del PR dice: "The app and the journal tell the original target apart from the current exit recommendation". En la app, A2a solo cambia la metodología y los códigos del Journal. My flips muestra "Planned resale" (`gui/page_lists.py:135`), que ya es una etiqueta histórica, pero no enseña ni el estado del check de soporte ni la recomendación de salida actual del lote que se tiene. Lo que exige la decisión 12 se cumple en el addon y en el Journal. En la app se cumple de forma indirecta: la fila Sell de Today da el precio actual.
- **Arreglo propuesto:** o bien precisar el texto del PR, o bien añadir a My flips una columna "Recent support" (`flip_support` de `item_kpis`) junto a "Planned resale". Lo segundo es barato porque el dato ya está en la base.

### P2-4 — El cuerpo del PR trae dos juegos de cifras de tests contradictorios
- La sección *Tests* dice: addon "691 tests OK, 9 expected failures" y app "1430 passed, 26 xfailed". La tabla de capas dice 704/5 y 1499/8. Lo que he medido coincide con la tabla (ver abajo). **Arreglo:** actualizar la sección *Tests*.

### P2-5 — `test_F10_buy_list_resale_price_expires_with_old_data` ya no prueba lo que dice su nombre
- `addon/tests/test_integrity_addon.py:302`. La prueba pasa porque el Data.lua de prueba no trae evidencia (`fs` nil → unknown), no porque los datos tengan tres días. Pasaría igual con `dataAt` reciente. La caducidad real sí está cubierta en `test_flip_resale.py` (`test_old_evidence_cannot_be_checked`, `test_buy_list_price_gets_the_same_check`).
- **Arreglo propuesto:** añadir a esta prueba una evidencia `supported` con `fsAt` de tres días, o cambiarle el nombre.

### P2-6 — No hay test de regresión con las cifras de Earthroot
- Los tests usan Linen Cloth (objetivo 1350, suelo 800). El PO pidió de forma explícita el caso Earthroot. **Arreglo propuesto:** añadir a `test_flip_resale.py` un caso con objetivo 146, `fs = low_volume`, `fsR = 145`, `floor = 82` y subasta más barata 50, que afirme Wait, `FLIP_TARGET_UNSUPPORTED` en el registro y que el dinero ≠ 146. Es el mismo caso que yo he reproducido.

### P2-7 — El respaldo en modo Flip también cambia el precio de artículos que no son flip
- `Data.lua:797`. Antes, en modo Flip, un artículo sin objetivo usaba Smart sin el muro ni el plan de gear (`mode0 = "flip"`). Ahora pasa por `priceMode = "smart"` y se le aplican las dos reglas. El PR lo declara y es coherente con el README ("other items get the Smart price"), pero es un cambio de comportamiento fuera de F10. Que el PO lo sepa. No hace falta arreglarlo.

### P2-8 — Detalles menores de texto
- `SettingsUI.lua:146`: el ajuste se sigue llamando "Flip resale price offered for". Debería ser "Original flip target kept for" para cuadrar con el resto de la UI.
- `Data.lua:478`: `low_activity` se muestra como "not selling recently". Sería más exacto "too little activity to check". Ambas variantes son conservadoras.
- `correctionimpact.py:541`: el comentario dice "as Data.lua does", pero Data.lua quita *todos* los nil del final y el código solo recorta los campos de evidencia. El efecto buscado (que el digest dorado no cambie) es correcto.
- `Journal.Codes` deja un máximo de 3 códigos (`Journal.lua:250`). En modo Flip, con override de duración y datos viejos, `FLIP_TARGET_UNSUPPORTED` puede quedarse fuera. No se pierde información económica, porque `rm = flip` y `rp` se guardan.

## Resultados de los tests (worktree en `b00d517`)

| Suite | Resultado |
|---|---|
| Addon: `python -m unittest discover -s addon/tests` | **704 tests OK, 5 expected failures** |
| App: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` | **1499 passed, 8 xfailed** (161 s) |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` (config de `pyproject.toml`) | Success: no issues found in 57 source files |

- Las cinco xfail de E0:F10 (`mode`, `button`, `text`, `list`, `queue`) han pasado a ser tests normales. Sus aserciones siguen probando el comportamiento: el dinero ≠ objetivo, "original" en el ticket y en la línea, y la cola Live sin precio. La de `list` es la excepción señalada en P2-5.
- Las 5 xfail estrictas que quedan en el addon corresponden a fase 2 (A2, B2), y las 8 de la app a C1, como dice el PR.
- **Sonda propia** (`/tmp/probe/probe_a2a.py`, fuera del repo), en modo Flip:
  - Earthroot con `low_volume` y subasta a 50c: Wait.
  - Sin subastas leídas: 145 (P2-2).
  - Sin check: 145, con el motivo "cannot be checked".
  - Objetivo soportado pero bajo el suelo: Wait.
