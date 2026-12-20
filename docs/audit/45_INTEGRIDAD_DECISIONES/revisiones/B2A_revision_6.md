# Sexta revisión independiente de B2a (SHA final): PR #165, rama `claude/integrity-b2a-intent-counters`, cabeza `b0cb83d`

**Veredicto: APPROVE WITH REMARKS.**

| Gravedad | Número |
|---|---|
| **P0** | **0** |
| **P1** | **0** |
| **P2** | **3** (P2-1 a P2-3) |

**El bloqueo sigue puesto, y B2a no lo levanta:**
- Addon: `Buy.AUTO_FLIPS_LOCKED = true` (Buy.lua:55). Buy.lua:610 sigue rechazando los flips automáticos (`Buy.LOCKED_TEXT`).
- App: `autoflip_lock.LOCKED = True` (autoflip_lock.py). `git diff beec461 b0cb83d` no toca `autoflip_lock.py` ni `test_autoflip_lock.py`, y ninguna línea añadida o quitada cambia un `LOCKED` (solo comentarios y la aserción `assert autoflip_lock.LOCKED is True`).
- `b0cb83d` solo cambia Intent.lua, autospend.py, methodology.py/.md y tests. Buy.lua no cambia.
- Mientras siga el bloqueo, el camino `Intent.For` de `source == "flip"` no se ejecuta en el juego. Todos los hallazgos sobre intenciones son latentes.

**Qué hacen los hallazgos:**
- Ninguno permite gastar más que el límite ni reautorizar unidades compradas.
- P2-1 reserva **de más** (conservador) y contradice un texto.
- P2-2 puede reservar **de menos**, pero solo con un Data.lua dañado o editado a mano (la app siempre escribe enteros).
- P2-3 son textos.

**Cómo se hizo la revisión:**
- Copia en `/tmp/b2a-r6` (`git worktree add --detach /tmp/b2a-r6 b0cb83d`). No se ha modificado `/home/user/wt/b2a`: sigue en `b0cb83d` y sin cambios. No se ha hecho push ni comentado en GitHub.
- Reproducciones en `/tmp/b2a-review6/`:
  - `test_review6.py` (addon): copiarlo a `addon/tests` y ejecutar `python -m unittest test_review6 -v`. **17 de 17 pasan.**
  - `test_review6_app.py` (app): copiarlo a `downloader/tests` y ejecutar `python -m pytest -q -p no:cacheprovider tests/test_review6_app.py -s`. **5 de 5 pasan.**
- Las aserciones marcadas con `# demonstrates` **demuestran** un comportamiento: pasan porque ese comportamiento existe.

---

## 1. Suites

Ejecutadas en `/tmp/b2a-r6`, sin mis ficheros de test:

| Suite | Resultado |
|---|---|
| Addon: `cd addon/tests && python -m unittest discover -s .` | **831 tests OK** (2 expected failures), 24,3 s. Son 5 más que en la revisión 5: `FifthReviewTest`. |
| App: `cd downloader && python -m pytest -q -p no:cacheprovider tests` | **1725 passed**, 0 fallos, 2 min 42 s. Son 2 más: `test_p2_d_…` y `test_p2_e_…`. |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` (desde `downloader/`) | Success: no issues found in 61 source files |
| `docs/methodology.md` frente a `methodology.markdown()` | Idénticos |
| Evidencia R-07 | rc=0 en los 4 pasos (ver abajo) |
| Reproducciones de la revisión 5 (`/tmp/b2a-review5/test_review5.py`) | Los 5 tests que demostraban P2-A, P2-B, P2-F y la adopción de P2-G **ahora fallan**, como se esperaba: quedan 100 (antes 0), 60 (antes 30), 100 (antes 70) y la base es 30 (antes 10). El control `test_continue_sent_then_ack_unlocks` también falla, pero por diseño: `MoneyGap` ya no continúa el incidente reenviado, sino que abre uno local al lado. En `test_review6.py` está adaptado y pasa (`test_p2c_new_gap_beside_sent_then_ack_unlocks`). `test_local_part_counted_twice…` sigue «pasando» porque simula una app sin `parts`, que solo es la de `1d947a0` (no publicada). Ver §3. |

**Evidencia R-07:**
- Comandos:
  - `mkdir -p /tmp/old6 && git -C /home/user/wt/b2a archive beec461 downloader | tar -x -C /tmp/old6`
  - `python docs/audit/evidence/45_b2a/r07_downgrade.py /tmp/old6/downloader /tmp/r07-6`. El script está en `docs/` de la raíz del repositorio, no en `downloader/docs/`.
- Resultado:
  1. Esquema 34 con 1 fila.
  2. B2a: esquema 35, 4 filas, gasto 300000 (30g). A:2 y A:3 quedan en `…000` y `…001`.
  3. Vuelta a la app antigua: abre la base, `indexes addon ['ix_my_buys_key', 'ix_my_buys_uid']`, 4 filas, `integrity ok`.
  4. B2a otra vez: 4 filas, 30g, `integrity ok`.
- Coincide con la revisión 5.

---

## 2. Verificación de cada punto de la revisión 5

| Punto | Estado en `b0cb83d` | Evidencia |
|---|---|---|
| **P2-A** (una entrada nueva tras un flip queda limitada por la borrada) | **Corregido** | Intent.lua:305-308 guarda `fromList = rec.id` al cerrar una intención de lista desde un flip. Intent.lua:266-270: si la automática tiene `fromList ~= id`, se cierra y se abre una de lista con `base = intentClosed[id] or 0`. Repro: L2 = **100** (antes 0). El flip sigue en **0** y `Used = 100` (`test_p2a_readded_entry_after_flip_is_new`). |
| **P2-B** (la misma entrada que vuelve tras un flip queda limitada por compras automáticas antiguas) | **Corregido** | Intent.lua:271-279: `fromList == id` o `nil` → adopción con `base = intentClosed[id]`. Repro: quedan **60** (antes 30). |
| **P2-G, adopción** (una entrada que adopta una automática viva hereda lo arrastrado) | **Corregido** | La misma rama: la base pasa a `intentClosed[id]` (0 para una entrada nueva), y `rec.n` (lo que compró esa misma automática) se conserva. Repro: L1 = **100** (antes 70). |
| **P2-C** (el incidente se cuenta dos veces) | **Corregido con la app nueva** | App: `incident()` devuelve `parts` (autospend.py:431-433), `for_game` las envía (:569) y `to_lua` las escribe (:630-634). Comprobé que el texto Lua está equilibrado y es válido. Addon: `OpenIncident` (Intent.lua:618-642) une por inicio con `max` y suma una vez. `MoneyGap` ya no siembra desde el incidente reenviado (:582-584). Repro: con `parts` {T1:10g, T2:5g} y la parte local T2 de 5g quedan 15g (antes 20g). En la app, continuar la parte propia da 18g (antes 23g), estable al reimportar 3 veces (`test_r6_p2c_app_parts_and_continuation`). **Con una app sin `parts`** (solo la de `1d947a0`, no publicada) se sigue contando dos veces (20g). Con la app de `main`, que no envía incidente, no hay problema. |
| **P2-D** (un incidente confirmado vuelve a reservar al reimportarlo) | **Corregido para ese caso** | autospend.py:403-404: `if last <= incident_ack: return`. Repro: 2g (antes 12g). Pero hay otra vía por la que una parte confirmada vuelve a reservar: **P2-1**. |
| **P2-E** (un `incident_parts` malformado interrumpe la importación) | **Corregido** | autospend.py:367-375: valida cada valor (`int(v[0])`, `int(v[1])`, `str(v[2])`) y captura `ValueError`, `TypeError`, `AttributeError`, `IndexError` y `KeyError`. Si falla, vuelve a la fila `incident` con un aviso. Probé `{"x":5}`, `[1,2]`, `{"x":[1,2,"a"]}`, `{"1":[1]}`, `{"1":["a",2,"c"]}` y `not json`: ninguno interrumpe `import_broker`. |
| **P2-F** (`GiveBackLegacy` sin `legacySince`) | **Corregido** | Intent.lua:402: `if since == nil or tonumber(o.since) ~= since then return false`. Repro: la base se queda en **30** (antes 10). Efecto secundario conservador: un fichero migrado por una build temprana de B2a sin `legacySince` ya no devuelve unidades legacy. Cuenta de más, nunca de menos. |
| **P2-G, textos** | **Corregido en su mayor parte** | methodology.py:418-419 ya cita «failed in the game». La excepción de la adopción está en methodology.py:425-427, en la conciliación (línea 88) y en B2A_DISENO.md:385. Línea 243 del diseño: «el código **no** comprueba que esa exportación calculara flips». La etapa 10, paso 0, de SESION_ACTUALIZACION_GUIADA.md recoge «resolver cualquier compra abierta antes de bajar de versión». Quedan los restos de P2-3. |

---

## 3. Búsqueda adversarial de regresiones de `b0cb83d`

### 3.1 La regla de adopción (`base = intentClosed[id]`)

**¿Puede una entrada que adopta una automática viva hacer que los flips automáticos reautoricen unidades compradas? No.** El motivo es estructural:
- La adopción solo cambia `rec.base`. No toca `db.intentUsed`, que solo suben `Count` y solo bajan `GiveBack`/`GiveBackLegacy` con compras fallidas.
- Cuando la entrada desaparece y vuelve el flip, la intención (ya `origin = "list"`) se cierra. La automática nueva toma `base = max(Used, past.n)` (Intent.lua:316). Aunque el cierre haya grabado un `intentPast.n` más bajo, `Used` lo cubre.

Reproducciones, todas pasan:

| Test | Qué comprueba |
|---|---|
| `test_adopt_live_auto_then_remove_flip_still_carries_used` | La automática compra 10 de 30 → L1(100) la adopta (base 0, quedan 90) → se borra L1 → al flip le quedan **20**, igual que antes de la adopción. `Used = 10`. |
| `test_adopt_reset_base_with_old_carry_then_flip_again` | A compra 30 y caduca. B vive con base 30. L1 la adopta (base 0, quedan 100). Al borrar L1, al flip le quedan **0**. `Used = 30`, aunque `intentPast.n = 0`. |
| `test_alternating_list_and_flip_never_widens` | 5 alternancias lista ↔ flip: el flip se queda en 20 y `Used = 10`. |
| `test_fromList_same_entry_back_counts_auto_bought_after_removal` | Decisión 10 y P2-B combinadas: correcto. |

**Compras abiertas tras una adopción.** `rec.id` cambia de `auto:…` a `L1`, así que un `GiveBack` de una compra automática abierta ya no coincide y no devuelve nada. Es conservador. El caso inverso (compra de L1 abierta, flip y vuelta de L1) devuelve las unidades a `Used`, que es correcto porque la compra falló. La base de lista conserva esas unidades, también de forma conservadora, como ya señaló la revisión 5.

### 3.2 `fromList` y las cadenas de caducidad

`fromList` **no sobrevive** a una caducidad. Si la automática A1 (`fromList = L1`) caduca, la siguiente A2 nace con `fromList = nil`, porque Intent.lua:308 solo la pone cuando la intención sustituida es de lista. Es correcto y no amplía nada: A2 arrastra `Used` igualmente.

Consecuencia (`test_fromList_lost_after_expiry_then_new_entry_adopts`, pasa):
- L1 vuelve y adopta A2 con su propia cuenta: quedan 60. Bien.
- Una entrada nueva L2 adopta A2 y cuenta las compras **de A2**. En cambio, si hubiera llegado mientras vivía A1, la habría cerrado y empezado de 0.
- Es una asimetría menor y conservadora. Coincide con el texto («when a flip becomes yours, what that same flip bought»). No la cuento como hallazgo.

**Observación para el PO (no es hallazgo, ya existía en `1d947a0`).**
- Escenario: la automática A tiene `authorised = 30` y «never widened by a later, larger recommendation». Añades una entrada tuya de 100 que la adopta, y después la borras.
- La automática nueva tiene `authorised = min(100, recomendación actual)`. Si la recomendación subió a 50, el techo automático pasa de 30 a 50 por un acto explícito tuyo.
- Las unidades compradas siguen descontadas (`Used`).
- Encaja con «never authorises more than the one it replaces», porque la sustituida es tu entrada. Conviene que el PO sepa que añadir y borrar una entrada puede subir el techo del flip hasta la recomendación actual.

### 3.3 Unión de partes en `OpenIncident`

| Comprobación | Resultado | Test |
|---|---|---|
| Partes {T-3h:10g, T-2h:5g} con `last` T-2h, más una parte local T-1h de 3g | Reserva 18g | `test_union_window_and_ack` |
| Ventana: a T+22h el reenviado termina (T-2h + 24h) y el local no | Reserva 3g | `test_union_window_and_ack` |
| Ventana: a T+23h | Reserva 0 | `test_union_window_and_ack` |
| `incidentAck` igual al `last` del reenviado | Termina el reenviado y el local sigue (3g) | `test_union_ack_sent_only` |
| `incidentAck` igual al `last` del local | Todo termina | `test_p2c_new_gap_beside_sent_then_ack_unlocks` |
| App antigua sin `parts`, con un inicio distinto del local | Suma correcta (10g + 3g) | `test_older_app_total_without_parts_distinct_start` |
| App de `1d947a0` cuyo total ya incluye la parte local | Cuenta dos veces (20g en lugar de 15g) | `test_older_b2a_app_total_including_mine_still_doubles` |

El último caso no es un hallazgo: esa app no se publicó, y la de `main` no envía incidente.

- **Desbloqueo:** el reenviado y el local se evalúan por separado con `IncidentOver` (su `last` contra `incidentAck` y contra la ventana), antes de unirlos. Es correcto.
- **Pérdida de detalle:** las partes no llevan su propio `last`. Una parte antigua, cuyo `last` ya pasó la ventana, sigue reservando mientras haya otra parte abierta. Es conservador y coincide con «a later gap … reserves for a whole window from that gap».
- **Robustez:** ver P2-2.

### 3.4 `note_incident`: idempotencia y el salto por `incident_ack` (P2-D)

- **Idempotente:** reimportar la misma parte deja `max(amount)` y `max(last)`. Tres reimportaciones no cambian nada (`test_r6_p2c_app_parts_and_continuation`).

**¿Puede el salto `last <= ack` ocultar un hueco nuevo de verdad?** Sí, pero solo si el hueco viene de una rama paralela de SavedVariables, es decir, de otro PC o de una copia de WTF (`test_r6_ack_skip_hides_older_unimported_gap`).
- `incident_ack` vale el `last` del incidente confirmado.
- Un hueco con `last <= ack` que la app no importó solo puede existir en un fichero que **no** es antecesor de la sesión que produjo el incidente confirmado. Si lo fuera, ese hueco estaría continuado en el mismo incidente (mismo `at`) o ya incluido en la bajada medida desde su dinero de referencia.
- El addon tampoco lo reservaría: su `IncidentOver` aplica la misma regla `incidentAck >= last`.
- Por tanto entra en el riesgo declarado de «dos PCs o carpeta WTF copiada». Es un riesgo residual, no un hallazgo nuevo.

- **Lo que no cubre P2-D:** una parte confirmada puede volver a reservar si **otra** parte del mismo incidente confirmado se continúa. Ver P2-1.

---

## 4. Hallazgos nuevos

### P2-1. Tras confirmar un incidente de varias partes, continuar una de ellas hace que las demás, ya confirmadas, vuelvan a reservar (app y, por reenvío, juego). Siempre de más **[R]**

**Dónde:** autospend.py:405-413 (`note_incident`). Las partes solo se vacían si `at not in parts`. Si el `at` importado ya es una parte (el addon continúa su incidente local), se conservan **todas** las partes, también las que ya cubría `incident_ack`.

**Reproducción:** `test_review6_app.py::test_r6_ack_then_continuation_revives_other_acked_part`.
1. Partes A (T-3h, 10g) y C (T-2h, 5g; tras una restauración).
2. Confirmas: `incident_ack = T-2h`.
3. El addon continúa su C con 1g más (`last` T-1h, 6g).
4. La app guarda **16g** y los reenvía al juego. Lo abierto de verdad son 6g, porque el addon local también reserva el C completo, por diseño.
5. Los 10g de A, ya confirmados, vuelven a reservar hasta que confirmes otra vez o pase la ventana.

**Impacto:**
- Solo reserva de más. No amplía nada.
- Contradice «one already confirmed never reserves again» (methodology.py:462) y «un incidente ya confirmado no vuelve a reservar» (conciliación, línea 167).

**Corrección:** en `note_incident`, si `cur` está confirmado o terminado, quedarse solo con la parte del mismo `at`:

```python
if cur and (cur["acknowledged"] or cur["over"]):
    parts = {at: parts[at]} if at in parts else {}
```

Añadir un test con dos partes, confirmación y continuación de una de ellas.

### P2-2. Un `incident.parts` malformado en Data.lua hace que el addon ignore el importe reenviado **[R]**

**Dónde:** Intent.lua:625-633. Si `sent.parts` es una tabla no vacía pero ninguna entrada tiene un `at` numérico (por ejemplo `parts = { {} }`), no se añade nada del reenviado. Entonces el total solo cuenta la parte local, y `sent.amount` se pierde. Si no hay parte local, `OpenIncident` devuelve `sent` entero y sí cuenta.

**Reproducción:** `test_review6.py::IncidentAdversarial.test_malformed_parts_drop_the_sent_amount`. Con 10g reenviados y 3g locales reserva **3g**. Sin parte local reserva 10g.

**Alcance:**
- La app siempre escribe enteros (`to_lua`), así que solo ocurre con un Data.lua dañado o editado a mano.
- Es la única dirección **de menos** que encontré, y por eso lo marco P2 aunque sea improbable.

**Corrección (una línea, sin riesgo de doble conteo):** después de sumar, `amount = math.max(amount, tonumber(sent.amount) or 0)`. Con datos bien formados, la suma de la unión ya es mayor o igual que `sent.amount`. Otra opción: si `sent.parts` no aporta ninguna parte válida, usar `add(sent.at, sent.amount)`.

### P2-3. Textos que prometen más de lo que hace el código

Detalle en §5.

---

## 5. ¿Algún texto promete más de lo que el código cumple?

**Sí, en tres puntos. Ninguno toca el gasto ni las unidades.**

1. **methodology.py:462 y docs/methodology.md** («one already confirmed never reserves again») y **B2A_CONCILIACION_R01_R07.md:167** («un incidente ya confirmado no vuelve a reservar»).
   - Falso en el caso de P2-1, aunque siempre de más.
   - Corregir el código (P2-1) o añadir «unless a part of it is continued, which reserves the whole incident again until confirmed».
2. **B2A_CONCILIACION_R01_R07.md:83** («solo lo baja una compra respondida «failed»»).
   - La metodología ya está corregida, pero la conciliación no.
   - `AUCTION_HOUSE_SHOW_ERROR` y `COMMODITY_PURCHASE_FAILED` también devuelven unidades con `GiveBack`.
   - Cambiar a «una compra que no llegó a hacerse: respondida «failed» o rechazada por el juego».
3. **B2A_DISENO.md:381** (cuarta revisión, P1-2): «un hueco nuevo después de restaurar SavedVariables **continúa** el incidente que la app reenvía».
   - Desde `b0cb83d` ya no lo continúa: reserva **junto a** él (línea 386 y methodology.py:460).
   - Es una línea histórica, pero describe un mecanismo que ya no existe. Añadir «(desde la revisión 5: reserva junto a él)».

**Textos correctos:**
- La excepción de la adopción («an entry of yours counts only its own purchases and, when a flip becomes yours, what that same flip bought; an entry added again after a flip is a new intent») coincide con §3.1 y §3.2.
- «Each incident counts once» es cierto con la app de este PR.
- B2A_DISENO.md:243 ya no promete la comprobación de `computedAt`.
- R-05, «What the limit does not guarantee» y las condiciones del límite siguen sin presentarlo como garantizado sin condiciones.

---

## 6. Riesgos residuales (con el bloqueo levantado)

| Riesgo | ¿Se puede superar el límite o reautorizar unidades? | Estado |
|---|---|---|
| Cuelgue sin guardar; restaurar SavedVariables antes de que la app importe (R-05, condición 4) | Sí, hasta un límite por suceso | Declarado |
| Dos PCs o carpeta WTF copiada (incluye un hueco de otra rama con `last <= ack`, §3.4) | Sí, hasta 2 veces | Solo se puede documentar |
| Reloj adelantado (`GetServerTime()` pendiente) | Sí (la ventana se desliza) | Declarado |
| Precio nuevo en estado `buying` (rev. 3, P2-3) | Como mucho `maxPrice × uds − expected` | Pendiente de prueba en el juego |
| Bajar de versión con una compra abierta | Unidades sí (no el gasto) | Documentado (etapa 10, paso 0) |
| P2-2 (`parts` malformado) | Gasto, acotado por el importe del incidente | Solo con Data.lua dañado; una línea |
| P2-1 (parte confirmada que revive) | No (reserva de más) | Corregir antes de levantar el bloqueo |
| Añadir y borrar una entrada sube el techo del flip hasta la recomendación actual (§3.2) | No para unidades compradas | Decisión de producto; ya existía |
| App de `1d947a0` sin `parts` | No (cuenta de más) | No publicada; sin acción |

---

## 7. Resumen de condiciones

1. **En este PR (recomendado, todo pequeño):**
   - P2-1: dos líneas y un test.
   - P2-2: una línea.
   - P2-3: tres frases (conciliación :83 y :167, diseño :381, metodología :462 si no se corrige P2-1).
2. **Antes de levantar el bloqueo:** lo ya pendiente (B2b, R-05 aceptado, precio en `buying`, `GetServerTime()`), más P2-1 y P2-2 si no entran aquí.

**El bloqueo de flips automáticos sigue puesto en el addon (`Buy.AUTO_FLIPS_LOCKED = true`) y en la app (`autoflip_lock.LOCKED = True`), y `b0cb83d` no lo levanta.**
