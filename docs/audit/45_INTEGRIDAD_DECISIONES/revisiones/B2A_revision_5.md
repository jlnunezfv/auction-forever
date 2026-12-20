# Quinta revisión independiente de B2a (SHA final): PR #165, rama `claude/integrity-b2a-intent-counters`, cabeza `1d947a0`

**Veredicto: APPROVE WITH REMARKS.**

| Gravedad | Número |
|---|---|
| **P0** | **0** |
| **P1** | **0** |
| **P2** | **7** (P2-A a P2-G) |

**El bloqueo sigue puesto, y B2a no lo levanta:**
- Addon: `Buy.AUTO_FLIPS_LOCKED = true` (Buy.lua:55). `Buy.lua:610` sigue rechazando los flips automáticos.
- App: `autoflip_lock.LOCKED = True` (autoflip_lock.py:33).
- `git diff beec461 1d947a0 -- autoflip_lock.py test_autoflip_lock.py` sale vacío. El commit `1d947a0` no toca ninguna línea con `LOCKED`.
- La app no exporta ningún flip mientras siga bloqueado (buylist.py:198 y 247; broker_export.py:628). Por eso el camino `Intent.For` de `source == "flip"`, donde están P2-A y P2-B, **hoy no se ejecuta**. Todos los hallazgos son latentes hasta que se levante el bloqueo.

**Qué hacen los hallazgos:**
- Ninguno permite gastar más que el límite ni reautorizar unidades.
- Todos son **restricciones de más** (conservadoras), o problemas de robustez o de redacción.
- Dos son **regresiones nuevas de `1d947a0`** (P2-A y P2-B). Restringen de más una entrada tuya que adopta una intención automática, en contra de Q1 y de la decisión 3 («la compra manual explícita sigue disponible»).

**Cómo se hizo la revisión:**
- Copia en `/tmp/b2a-r5`, creada con `git worktree add --detach … 1d947a0`. No se modificó, ni se hizo commit ni push en `/home/user/wt/b2a`: sigue en `1d947a0` y sin cambios.
- Para comparar con la cabeza anterior se usó `git archive 846198c addon` en `/tmp/b2a-r5-old`.
- Reproducciones en `/tmp/b2a-review5/`:
  - `test_review5.py` (addon): copiarlo a `addon/tests` y ejecutar `python -m unittest test_review5 -v`.
  - `test_review5_app.py` (app): copiarlo a `downloader/tests` y ejecutar `python -m pytest -q -p no:cacheprovider tests/test_review5_app.py -s`.
- Las aserciones marcadas con `# demonstrates` **demuestran** un fallo: pasan porque el fallo existe.

---

## 1. Suites

Ejecutadas en `/tmp/b2a-r5`, antes de añadir mis tests:

| Suite | Resultado |
|---|---|
| Addon: `cd addon/tests && python -m unittest discover -s .` | **826 tests OK** (2 expected failures), 23,6 s |
| App: `cd downloader && python -m pytest -q -p no:cacheprovider tests` | **1723 passed**, 0 fallos, 2 min 48 s |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` (desde `downloader/`) | Success: no issues found in 61 source files |
| `docs/methodology.md` frente a `methodology.markdown()` | Idénticos (además lo comprueba `test_flipping.py:148`) |
| Evidencia R-07 (ver abajo) | rc=0 en los 4 pasos, 4 filas, gasto 30g, `integrity ok` |
| Reproducciones de la revisión 4 (`/tmp/b2a-review4/test_review4.py`) | Las 3 que demostraban P1-1, P1-2 y P2-1 **ahora fallan**, que es lo esperado porque ya no existe el fallo: quedan 0 unidades (antes 30), 5g (antes 15g) y una base de 30 (antes 10). Los 4 controles pasan. |
| Reproducciones de esta revisión | Addon: 10 de 10 pasan (5 demuestran hallazgos y 5 son controles de que algo funciona). App: 5 de 5 pasan (3 demuestran hallazgos). |

**Evidencia R-07:**
- Comandos:
  - `mkdir /tmp/old5 && git archive beec461 downloader | tar -x -C /tmp/old5`
  - `python docs/audit/evidence/45_b2a/r07_downgrade.py /tmp/old5/downloader /tmp/r07-5`
- Resultado: rc=0 en los 4 pasos.
  1. Esquema 34 con 1 fila.
  2. B2a: esquema 35, 4 filas, gasto 300000 (30g). A:2 y A:3 quedan en `…000` y `…001`.
  3. Vuelta a la app antigua: abre la base, `indexes addon ['ix_my_buys_key', 'ix_my_buys_uid']`, 4 filas, `integrity ok`.
  4. B2a otra vez: 4 filas, 30g, `integrity ok`.
- La salida coincide línea a línea con `r07_output.txt`, salvo las rutas. Además, P2-6 queda corregido: ahora se leen los índices de `addon.db`.

---

## 2. Verificación de cada punto de la revisión 4

| Punto | Estado en `1d947a0` | Evidencia |
|---|---|---|
| **P1-1** (una entrada borrada autoriza flips; cerrar entradas baja el arrastre) | **Corregido.** Pero introduce restricciones de más: ver P2-A y P2-B | `Intent.For` (Intent.lua:291-307): un flip que encuentra una intención de lista la cierra, abre una automática con `base = max(Used, past.n)` y `authorised = min(cap, e.units)`. `db.intentUsed` solo sube con `Count` y solo baja con `GiveBack`/`GiveBackLegacy`. Repro de rev. 4: quedan **0** (antes 30). Decisión 10 (100 de 100 compradas → 0 para el flip): `Review5Lists.test_decision10_entry_bought_then_flip_gets_zero` OK. |
| **P1-2** (incidente local nuevo oculta el reenviado) | **Corregido.** Pero el importe a veces se cuenta dos veces, siempre de más: P2-C y P2-D | `MoneyGap` continúa el incidente reenviado (Intent.lua:566-572). `OpenIncident` combina los dos (Intent.lua:590-616). La app guarda `incident_parts` por inicio (autospend.py:363-412). Repro de rev. 4: quedan **5g** (antes 15g). Comprobado también: (a) el combinado termina con `incidentAck = last` (`test_merged_incident_ends_with_the_ack_of_its_last`); (b) termina al pasar la ventana desde su `last`, parte a parte (`…ends_with_the_window_of_its_last`); (c) continuar y confirmar lo desbloquea (`test_continue_sent_then_ack_unlocks`). |
| P2-1 (`GiveBackLegacy` sin comprobar el inicio) | **Corregido en parte**: ver P2-F | `legacySince[source]` (Intent.lua:385-388). Si no se migró ningún contador de esa fuente, la comprobación no se hace. |
| P2-2 (la base temprana no abre) | Corregido | La consulta `twins` mueve la fila con id también si la gemela sin id es posterior. `IntegrityError` → aviso y la base abre. Lo comprueba `test_p2_2_…` en verde. |
| P2-3 (adopción sin `source`/`paper`) | Corregido | ownresults.py:527 añade `source=? AND paper=0`. Lo comprueba `test_p2_3_…`. |
| P2-4 (incidente sin ventana retenida) | Corregido | `effective_window_h` en `incident()` y `summary()`. Lo comprueba `test_p2_4_…`. |
| P2-5 (el diseño desfasado) | Corregido en §10, §18 y §18.4 | Pero B2A_DISENO.md:243 promete algo que el código no hace (ver §4). |
| P2-6 (script R-07) | Corregido | `indexes addon [...]` en la salida. |
| P2-7 (exportar sin la GUI) | Corregido | `_note_spend_settings` en `export` (broker_export.py:490-501 y 779). Lo comprueba `test_p2_7_…`. |
| P2-8 (exportación sin flips cuenta como ausencia) | **Mitigado de otra forma** | No se exporta `computedAt`. En su lugar, la intención nueva nunca autoriza más que la que sustituye (`cap`) y arrastra `Used`. Así la ausencia falsa ya no amplía nada (`test_p2_8_…`). Basta para las unidades. |
| P2-9 (bajar de versión con una compra abierta) | **Solo en la conciliación** | La «guía de reversión» que cita la conciliación no aparece en SESION_ACTUALIZACION_GUIADA.md (Etapa 10). Conviene añadir allí una línea. |
| P2-10 (comentario fuera de sitio) | Corregido | Buy.lua:785-791 |
| P2-11 (nombres de los tests) | Corregido | Comentario en test_intent_b2a.py:821-823 |

### Comprobaciones pedidas sin hallazgo

**`intentUsed` no cuenta dos veces:**
- Solo suben `Count`, que se llama una vez en Confirm (Buy.lua:666) y con unidades negativas solo en los caminos sin `ik` (Buy.lua:1356 y 1461).
- `AUCTION_HOUSE_SHOW_ERROR` y `COMMODITY_PURCHASE_FAILED` llaman a `GiveBack`, que solo resta si coincide `rec.id == o.intentId`. Así que el caso de que se resten las dos cosas no existe.
- `Resolve("failed")` usa `GiveBack` o, para compras de 2.13, `GiveBackLegacy`, nunca los dos.
- `Migrate` suma `c.n` una vez por contador.
- La inicialización para ficheros sin `intentUsed` toma el máximo, no la suma.
- **Caso límite (conservador):** si una entrada que vuelve adopta otra vez la intención con el mismo id, `GiveBack` puede bajar `Used` en Q mientras `rec.n` se queda en 0 y la base sigue con Q (`test_used_never_double_counts_count_and_giveback`). El resultado cuenta de más, nunca de menos, y no amplía nada: el arrastre siguiente usa `max(Used, past.n)`.

**Lista y flip alternados:**
- No se ha encontrado ninguna ampliación.
- Cada alternancia flip → lista con el mismo id conserva la base, y lista → flip la limita con `cap`.
- Lo que sí aparece es la restricción de más de P2-A y P2-B.

**Edición frente a volver a añadir, en el camino de lista sin flip intermedio:** sin cambios respecto a `846198c`. Es correcto.

**Formato antiguo de la app** (`incident` = `at|amount|char|last`, o con 3 campos y sin `incident_parts`):
- Se lee como una parte y se conserva al importar otro inicio (`test_review5_old_format_row_survives` y `…three_field_row_survives`).
- Reimportar no cambia nada: es idempotente (`test_review5_continued_incident…`, bucle final).

---

## 3. Hallazgos nuevos

### P2-A. Una entrada nueva que adopta la intención automática creada al cerrar la anterior queda limitada por lo comprado con esa anterior (regresión de `1d947a0`) **[R]**

**Dónde:**
- Intent.lua:291-307: el flip cierra la intención de lista L1 y abre una automática con `base = Used`, que incluye las compras manuales de L1.
- Intent.lua:263-268: la entrada nueva L2 encuentra una intención `origin = "flip"` no caducada y la **adopta** (`rec.id = id`), base incluida.

**Reproducción:** `Review5Lists.test_readded_entry_after_a_flip_is_limited_by_the_removed_entry`.
1. L1 de 100 unidades, compradas 100 a mano.
2. L1 se borra y el flip vuelve: le quedan 0 unidades, que es correcto (decisión 10).
3. Añades el objeto otra vez como L2, de 100 unidades. **Le quedan 0.**
4. En `846198c` le quedaban 100. Lo comprobé con el mismo test sobre `846198c`.

**Por qué es un problema:**
- Contradice Q1 (borrar y volver a añadir es una intención nueva).
- Contradice la decisión 3 («la compra manual explícita sigue disponible»).
- La intención adoptada es de lista, así que nunca caduca. La única salida es volver a borrar y añadir el objeto (L3).

**Condiciones para que ocurra:**
- El bloqueo levantado.
- Y además `EXCLUDE_DAYS > 0`, una tabla `buy_exclusions` sin la fila, o un Data.lua anterior. Con `EXCLUDE_DAYS = 0`, el valor por defecto, una entrada borrada excluye su flip hasta que la vuelvas a añadir (buylist.py:53 y 205-211).

**Corrección:**
- Cuando un flip cierra una intención de lista, guardar en la automática el id de la entrada que sustituye (`rec.fromList = L1`).
- En el camino de lista, si `rec.origin == "flip"` y `rec.fromList` existe y es distinto de `id`, cerrarla y abrir una intención de lista nueva con `base = intentClosed[id] or 0`.
- Si `fromList == id` (edición, ver P2-B), usar `base = intentClosed[id] + rec.n`.

### P2-B. La misma entrada (edición, mismo `intentId`) que vuelve tras un flip intermedio queda limitada por compras automáticas antiguas (regresión de `1d947a0`) **[R]**

**Dónde:** el mismo código que P2-A.

**Reproducción:** `Review5Lists.test_edited_entry_limited_by_older_history_after_a_flip`.
1. Una intención automática compra 30 y caduca.
2. L1 (100) no queda limitada por ella (decisión 3). Compras 40, así que quedan 60.
3. En una exportación aparece el flip y después vuelve L1 con el mismo id. **Quedan 30.**
4. En `846198c` quedaban 60.

**Alcance:** necesita que L1 falte de una exportación en la que sí va el flip. La app no lo hace mientras la entrada exista, así que hace falta un Data.lua desfasado o una restauración. Es improbable.

**Corrección:** la de P2-A.

### P2-C. El importe del incidente se cuenta dos veces cuando se combinan el reenviado y la parte local (en el addon y en la app). Siempre de más **[R]**

**Dónde:**
- **Addon,** `OpenIncident` (Intent.lua:607-612): si los inicios difieren, suma `mine.amount + sent.amount`. Pero desde `1d947a0`, `sent.amount` es el **total de las partes** que guarda la app, y ya incluye la parte local.
- **App,** `note_incident` (autospend.py:403-406): si el addon continúa el incidente reenviado (con `at` = la primera parte y `amount` = el total reenviado más la bajada nueva), la parte primera pasa a contener el total, y la segunda parte se vuelve a sumar.

**Reproducción:**
- **Addon,** `Review5Incident.test_local_part_counted_twice_with_the_merged_sent_incident`. Las bajadas reales son 10g + 5g. La app envía `{at=T1, amount=15g}` y el addon mantiene su parte T2 de 5g. Reserva **20g** en lugar de 15g.
- **App,** `test_review5_continued_incident_counts_the_second_part_twice`. Las bajadas reales son 18g, y la app guarda **23g**. Es estable al reimportar.
- El test del autor `test_autospend_b2a.py:570` **fija este doble conteo**: espera 20g, cuando las bajadas reales suman 15g.

**Impacto:**
- Solo reserva de más, hasta que confirmas el incidente o pasa la ventana. No amplía nada.
- Pero la cifra que muestran el juego y la app no es la real.
- Además, la conciliación dice «no lo cuenta dos veces», lo cual solo es cierto al reimportar.

**Corrección:**
- Que la app envíe las partes (`incident.parts = {[at] = amount}`).
- Que el addon sume solo las partes cuyo `at` no coincida con el de su incidente local.
- Que `note_incident` trate un `amount` importado para el `at` de la primera parte que sea mayor o igual que el total guardado como continuación del total: sustituir todas las partes por esa sola.
- Corregir el test de la línea 570.

### P2-D. Un incidente ya confirmado vuelve a reservar si se reimporta tras un incidente nuevo **[R]**

**Dónde:** autospend.py:401-407. El reinicio solo ocurre si el incidente guardado terminó. Si hay uno nuevo abierto (C), una restauración que reexporta el incidente antiguo A, ya confirmado, lo añade como parte.

**Reproducción:** `test_review5_ack_then_stale_restored_incident_revives`.
1. Se confirma A (10g).
2. Se abre C (2g).
3. Se reimporta A desde un fichero restaurado.
4. Resultado: **12g** de reserva.

**Impacto:** reserva de más hasta que vuelves a confirmar. Es conservador.

**Corrección:** no añadir una parte cuyo `last` sea menor o igual que `incident_ack`.

### P2-E. Un `incident_parts` malformado interrumpe la importación **[R]**

**Dónde:** autospend.py:369. Solo se validan las claves.

**Reproducción:** con valores que no son listas (`{"<at>": 5}`), `note_incident` lanza `TypeError: 'int' object is not subscriptable`, y `import_broker` se interrumpe después de importar las compras (`test_review5_corrupt_parts_values`).

**Alcance:** solo con la base dañada o editada a mano.

**Corrección:** validar que cada valor sea una lista de 3 elementos. Si no lo es, volver a la fila `incident` o descartar esa parte con un aviso.

### P2-F. Resto de P2-1: `GiveBackLegacy` sigue devolviendo unidades si no se migró ningún contador de esa fuente **[R]**

**Dónde:** Intent.lua:385-386. La condición es `if since and …`. Si `legacySince[source]` es nil, no se comprueba nada.

**Reproducción:** `Review5R01.test_give_back_legacy_without_a_counter_of_that_source`.
1. Solo se migró un contador de flip, con n=30.
2. Hay una compra de lista abierta de 20 unidades, de un contador que 2.13 ya había podado.
3. Se responde «failed». **La base baja de 30 a 10.**

**Alcance:** es muy improbable, porque exige una compra abierta durante más de 30 días. Reautoriza unidades, acotadas por esa compra, y el límite de gasto sigue aplicándose.

**Corrección:** `if since == nil or tonumber(o.since) ~= since then return false end`.

### P2-G. Textos que prometen más de lo que hace el código

Detalle en §4.

---

## 4. ¿Algún texto promete más de lo que el código cumple?

**Sí, en cuatro puntos. Ninguno toca el gasto.**

1. **B2A_CONCILIACION_R01_R07.md, decisión 3:** dice «una entrada tuya nueva no queda limitada por intenciones automáticas antiguas».
   - No se cumple si hay una intención automática **viva** del mismo objeto. La entrada la adopta, con su base (todo lo comprado antes, también por intenciones automáticas ya caducadas).
   - `Review5Adopt.test_new_entry_adopting_a_live_auto_intent_is_limited_by_an_old_expired_one`: con L1 de 100, **quedan 70**.
   - Este comportamiento ya existía en `846198c`. Lo nuevo de `1d947a0` son P2-A y P2-B.
   - **methodology.py:424-425** («Your own entries and manual purchases are not limited by it») tiene el mismo matiz.
   - Corrección: añadir la excepción («salvo si adoptas una intención automática en curso, que conserva lo que ya se compró») o aplicar la corrección de P2-A también a este caso.
2. **Conciliación R-06:** dice «no lo cuenta dos veces al reimportar». Es cierto al reimportar, pero no al continuar ni al combinar (P2-C). La metodología («a new gap after such a restore adds to it») es correcta: sumar de más no es prometer de más.
3. **methodology.py:418-419 y la conciliación:** dicen «only a purchase answered "It did not arrive" gives units back». No es exacto: los avisos de fallo del juego (`AUCTION_HOUSE_SHOW_ERROR`, `COMMODITY_PURCHASE_FAILED`) también devuelven unidades con `GiveBack`. Es correcto que lo hagan, pero el texto es incompleto.
4. **B2A_DISENO.md:243** (§10, Q2): dice que `last_valid_at` solo avanza «en exportaciones … en las que el cálculo de flips se ejecutó». El código no lo comprueba: `ValidLoad` solo mira la antigüedad, y la mitigación real es el `cap` (P2-8). Hay que ajustar la frase.

**Otros textos:**
- **Conciliación, «Otros puntos», P2-9:** remite a una «guía de reversión» que no recoge la condición. SESION_ACTUALIZACION_GUIADA.md, Etapa 10, no dice que haya que resolver las compras abiertas antes de bajar de versión.
- **Textos correctos:**
  - Metodología del incidente: «An incident the app never imported … is lost with that file».
  - Arrastre «over any number of expiries», `cap` y «never authorises a purchase again».
  - Condiciones de R-05.
  - Ningún texto presenta el límite como garantizado sin condiciones.

---

## 5. Riesgos residuales (con el bloqueo levantado)

| Riesgo | ¿Se puede superar el límite o reautorizar unidades? | Estado |
|---|---|---|
| Cuelgue sin guardar con ingresos; restaurar SavedVariables antes de que la app importe (R-05, condición 4) | Sí, hasta un límite por suceso | Declarado |
| Dos PCs o carpeta WTF copiada | Sí, hasta 2 veces | Solo se puede documentar |
| Reloj adelantado (`GetServerTime()` pendiente) | Sí (la ventana se desliza) | Declarado |
| Precio nuevo en estado `buying` (rev. 3, P2-3) | Como mucho `maxPrice × uds − expected` | Pendiente de prueba en el juego |
| Bajar de versión y volver (rev. 3, P2-8; rev. 4, P2-9) | Unidades sí (no el gasto) | Documentado en parte (P2-9 no está en la guía) |
| P2-F (`GiveBackLegacy` sin `legacySince`) | Unidades, acotadas por la compra abierta | Muy improbable. Una línea |
| P2-A y P2-B (entrada que adopta una automática) | No (restringe de más) | Corregir antes de levantar el bloqueo |
| P2-C y P2-D (incidente contado de más) | No (reserva de más) | Corregir antes de levantar el bloqueo, por exactitud de lo que se muestra |
| Cargas siempre separadas por más de 24 h | No (la intención no caduca) | Documentado |

---

## 6. Resumen de condiciones

1. **En este PR (recomendado, todo pequeño):**
   - P2-F: una línea.
   - P2-G: textos de la conciliación, de la metodología (excepción de la adopción y fallos del juego) y de B2A_DISENO.md:243.
   - P2-E: validación.
   - Corregir el test que fija el doble conteo (test_autospend_b2a.py:570), o documentarlo.
2. **Antes de levantar el bloqueo:**
   - P2-A y P2-B (Q1 y decisión 3 para las entradas propias).
   - P2-C y P2-D.
   - Lo ya pendiente: B2b, R-05 aceptado, precio en `buying` y `GetServerTime()`.
3. **Guía de actualización:** añadir a la Etapa 10 «resolver cualquier compra abierta antes de bajar de versión» (P2-9).

**El bloqueo de flips automáticos sigue puesto en el addon y en la app, y `1d947a0` no lo levanta.**
