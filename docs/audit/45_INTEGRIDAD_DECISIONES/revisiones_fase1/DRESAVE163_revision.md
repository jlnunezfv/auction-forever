# Revisión independiente — PR #163 (D-resave, protección provisional)

- Rama: `claude/integrity-dresave-keep-added` (head `8b11029`), base `claude/integrity-autoflip-lock`
- Alcance: `git diff HEAD~1` (market.py, methodology.py, docs/methodology.md, test_integrity_addon.py, tests/test_dresave_keep_added.py nuevo)
- Revisión de solo lectura: no se ha hecho commit, push, merge ni comentario en GitHub.

## Veredicto: **APPROVE WITH REMARKS**

El cambio es pequeño, correcto y cumple el caso exigido por el PO (autorizar 100, comprar 60, editar el precio máximo, reexportar, /reload → quedan 40). No cambia el esquema de producción y es compatible con B2a: solo deja de mover `added_at`, y el addon no se toca. Hay una observación P1, que se resuelve con texto. Recomiendo corregirla en este mismo PR antes del merge, pero no bloquea.

## Pruebas ejecutadas

| Orden | Resultado |
|---|---|
| `cd downloader && python -m pytest -q -p no:cacheprovider tests/test_dresave_keep_added.py tests/test_integrity_app.py tests/test_buylist_b1.py` | **73 passed** |
| `cd addon/tests && python -m unittest discover -s .` | **748 tests OK** (expected failures=5, entre ellos E0:D-resave del addon, que sigue abierto hasta B2) |
| Mutación: `UPSERT_SHOPPING_SQL` vuelto a la sentencia anterior `INSERT OR REPLACE` (un plugin de pytest en /tmp; el worktree no se tocó) | **3 failed**: `test_editing_an_entry_keeps_when_it_was_added`, `test_editing_changes_only_the_edited_values_in_data_lua` y `test_po_case_100_authorised_60_bought_edit_price_reexport_reload_40_left`. Los tests detectan la regresión. |

SQLite local 3.53.1. Python 3.12 para Windows incluye SQLite 3.45 o superior, así que el upsert (que necesita 3.24 o superior) no da problemas.

## Verificación de corrección

- **SQL** (`downloader/auction_forever/market.py:705-710`): `INSERT … VALUES … ON CONFLICT (region, market, item_id, suffix) DO UPDATE SET max_price, units, resell, note`. El objetivo del conflicto coincide exactamente con la PRIMARY KEY de `my_shopping` (`schema.py:1266-1277`, WITHOUT ROWID), y `added_at` no está en el SET, así que se conserva. Con `VALUES` no existe la ambigüedad de parseo que tiene `ON CONFLICT` tras un `SELECT`. El nombre sin prefijo de esquema se resuelve igual que antes cuando `my_shopping` está en addon.db adjunta.
- **Triggers de listsync** (`listsync.py:85-95`): con el upsert, una fila existente pasa a dispararse como UPDATE y no como DELETE+INSERT. Hay trigger `AFTER UPDATE` que sube `lists_rev`, así que la reexportación se sigue pidiendo, también cuando los valores no cambian.
- **Exclusiones**: `UNEXCLUDE_SQL` se sigue ejecutando antes, en la misma transacción. Un manual existente no tiene exclusión, así que no cambia nada.
- **Otras rutas de escritura de `my_shopping` y de `added`**:
  - Las únicas escrituras son `add_shopping` y `remove_shopping` (market.py). Los dos llamantes de `add_shopping` son `gui/page_portfolio.py:98` (`trade`: «Add to the buy list…» desde Flips, Market e Item) y `gui/page_lists.py:327` (selector de presupuesto).
  - `buylist.plan` (`buylist.py:180-187`) pasa `added_at` tal cual, y `broker_export.py:611` lo escribe como `added`.
  - Las copias genéricas de tablas (`dbfiles.py:297` en el split a addon.db, `sandbox.py:159`) copian `added_at` sin cambiarlo. Ninguna migración reescribe `my_shopping.added_at`.
  - No he encontrado ninguna otra ruta que cambie el `added` que llega al addon.
- **Addon** (`addon/PriceBrokerForever/Buy.lua:886-981`): el contador se identifica por `FirstSeenKey(e)` más `since == Buy.Since(e) == e.added`. Si `added` no cambia, el contador `buyCount` se mantiene tras el /reload. `Remaining = max(0, units - n)`: si se bajan las unidades por debajo de lo comprado, quedan 0 y nunca un número negativo. Si se suben, la diferencia queda autorizada, que es el comportamiento esperado.
- **Compatibilidad con B2a**: no hay cambio de estructura y el addon no se modifica. B2a podrá sustituir la protección sin migrar datos, porque `added_at` sigue siendo «inicio de la decisión».

## Hallazgos

### P0
Ninguno.

### P1

**P1-1. Una «edición» es un «Add to the buy list…» repetido, y ni la interfaz ni la metodología lo dicen. El cambio vuelve silencioso un caso que antes reautorizaba.**
`downloader/auction_forever/gui/page_portfolio.py:76-101` (`trade`) y `:181-195` (tabla del buy list, que solo tiene la acción «Remove from the buy list»); `downloader/auction_forever/gui/page_lists.py:320-333`; `downloader/auction_forever/methodology.py:378-381`; `downloader/docs/methodology.md:408-411`.

La app no tiene ninguna acción «Editar». Para cambiar el precio máximo hay que volver a añadir el mismo artículo con el diálogo «Add to the buy list» (que se rellena con los valores del flip, no con los de la entrada que ya existe) o con el selector de presupuesto. A partir de este PR, ese «añadir de nuevo» conserva el conteo.

Ejemplo: un usuario que ya compró sus 100 unidades y vuelve a «añadir» 100 para otra tanda obtiene `Remaining = 0` sin ningún aviso. Antes obtenía 100. El selector de presupuesto informa además «N added to the buy list» y calcula el coste con `pick_units`, aunque una parte ya esté consumida.

Es el comportamiento que pidió el PO (editar ≠ nueva decisión; quitar y volver a añadir = nueva decisión), pero el texto de la metodología («Editing an entry of your buy list…») describe una acción que el usuario no puede encontrar.

Propuesta (solo texto, sin cambiar datos):
1. En la metodología, decir explícitamente que añadir de nuevo un artículo que ya está en la lista (desde Flips, Market, Item o el selector de presupuesto) cuenta como edición y mantiene el conteo, y que para empezar un conteo nuevo hay que quitarlo primero.
2. Si es barato, añadir en el diálogo de `trade` y en el mensaje del selector un aviso cuando la clave ya existe («Already on the buy list since …: units already bought keep counting; remove it first to start a new count»).

Un test que fije este caso (volver a añadir con las mismas unidades después de comprarlas todas → 0 restantes) documentaría la decisión.

### P2

**P2-1. La nota se sobrescribe mientras la fecha se conserva.** `market.py:709` (`note = excluded.note`), con `page_portfolio.py:98-100` y `page_lists.py:327-331`.
Si se vuelve a añadir desde una fila que no está en Skip, la nota pasa a ser `""`. Desde el selector pasa a ser `"budget picker"`. En los dos casos se borra la marca «Manual exception (added anyway): …» de una excepción manual, aunque la entrada sigue siendo «la misma decisión» con el `added_at` original. Ya pasaba con `INSERT OR REPLACE`, pero ahora la incoherencia es mayor, porque la fecha indica continuidad y la justificación desaparece. Se puede considerar `note = COALESCE(NULLIF(excluded.note, ''), my_shopping.note)` o dejarlo para B2a.

**P2-2. La columna «Added» y el orden.** `page_portfolio.py:191` y `market.py:514` (`ORDER BY s.added_at DESC`).
Una entrada editada ya no sube al principio de la lista y sigue mostrando la fecha original. Es coherente con el significado («inicio de la decisión que cuenta las compras»), pero conviene un tooltip en «Added» que lo explique, porque el usuario puede pensar que la edición no se guardó.

**P2-3. El test de guarda es débil.** `downloader/tests/test_dresave_keep_added.py:116-121`.
Solo busca la cadena literal `"REPLACE INTO my_shopping"`. No detectaría `REPLACE INTO {alias}.my_shopping`, un `UPDATE my_shopping SET added_at` ni un `DELETE`+`INSERT`. Sugiero ampliarlo a `added_at` en cualquier `UPDATE` o `REPLACE` sobre `my_shopping`, o aceptarlo como guarda orientativa y decirlo en el docstring.

**P2-4. El caso PO usa una compra simulada directamente.** `test_dresave_keep_added.py:150-156` (`_buy`) y `:165`.
El test llama a `Buy.Log` y `Buy.Count`, no al flujo real de Confirm. Es aceptable, porque el flujo de Confirm → Count ya lo cubre la suite del addon. El control (`:176-192`) y la mutación hecha en esta revisión confirman que el test prueba la protección y no el arnés. Además, la marca temporal de la edición (`Mock.now + 600`) es posterior a la compra, así que una regresión haría que el contador volviera a 100.

**P2-5. Quitar y volver a añadir en el mismo segundo conserva el conteo.** `market.py:806` (`int(time.time())`).
Si se quita y se vuelve a añadir dentro del mismo segundo, el `added` resulta idéntico y el addon continúa el contador. Ya ocurría antes y en la interfaz es improbable, así que se anota solo para B2a, donde la identidad de la intención no debería depender de la resolución del reloj.

## Exactitud de los textos

- `methodology.py:378-381` y `methodology.md:408-411` son idénticos entre sí y correctos en lo que dicen: editar conserva la fecha, las unidades compradas siguen contando y quitar y volver a añadir empieza un conteo nuevo. Les falta cómo se edita (P1-1).
- La nota de la matriz en `addon/tests/test_integrity_addon.py:23-25` es correcta: el addon sigue reiniciando el conteo ante cualquier `added` nuevo, y D-resave sigue como expected failure hasta B2.
- Los docstrings de `add_shopping` (`market.py:792-798`) y del módulo de test son precisos.
