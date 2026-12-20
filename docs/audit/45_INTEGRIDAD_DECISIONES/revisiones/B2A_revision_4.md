# Cuarta revisión independiente de B2a (SHA final): PR #165, rama `claude/integrity-b2a-intent-counters`, cabeza `846198c`

**Veredicto: APPROVE WITH REMARKS.**

| Gravedad | Número |
|---|---|
| **P0** | **0** |
| **P1** | **2** (P1-1 y P1-2) |
| **P2** | **11** |

**El bloqueo sigue puesto, y B2a no lo levanta:**
- Addon: `Buy.AUTO_FLIPS_LOCKED = true` (Buy.lua:55).
- App: `autoflip_lock.LOCKED = True` (autoflip_lock.py:33).
- Entre `beec461` y `846198c`, `autoflip_lock.py` no cambia. `test_autoflip_lock.py` solo añade una línea, que levanta el bloqueo de forma explícita dentro del propio test. `Buy.AutoBlocked` sigue mirando primero el bloqueo, después la antigüedad (R-02) y en último lugar el límite de gasto.
- Por tanto, nada de lo que sigue puede gastar oro hoy.

**Condiciones de la aprobación:**
- **P1-1** cambia lo que la metodología promete sobre la decisión 3. Recomiendo corregirlo en este PR, o como mínimo corregir el texto.
- **P1-1 y P1-2** tienen que estar resueltos antes de levantar el bloqueo.

**Cómo se hizo la revisión:**
- Copia en `/tmp/b2a-final`. No se modificó, ni se hizo commit ni push en `/home/user/wt/b2a`: sigue en `846198c` y sin cambios.
- Reproducciones en `/tmp/b2a-review4/`:
  - `test_review4.py` (addon): copiarlo a `addon/tests` y ejecutar `python -m unittest test_review4 -v`.
  - `test_review4_app.py` (app): copiarlo a `downloader/tests` y ejecutar `pytest -k review4 -s`.
- Las aserciones de esos tests **demuestran** los fallos: pasan porque el fallo existe.

---

## 0. Las correcciones anteriores siguen en pie

| Hallazgo (revisión) | Estado en `846198c` | Evidencia |
|---|---|---|
| P0-1, rev. 1 (id reutilizado) | Corregido | `Intent.SeqFloor` (Intent.lua:126) y la clave `id@at` en `AutoSpent` (Intent.lua:560). |
| P0-2, rev. 1 (umbral del incidente) | Corregido | `GAP_MIN` absoluto (Intent.lua:42 y 501). |
| N1 a N5, rev. 2 | Corregidos | Siguen pasando los tests de rev. 2 (suite completa en verde). |
| **P1-A**, rev. 3 (restauración o cuelgue con ingresos) | **Mitigado en parte**, como se declara | La app reenvía el incidente (`autospend.for_game`, autospend.py:501-506; el addon lo lee en `Intent.OpenIncident`, Intent.lua:533-539). Pero ver **P1-2**: si después se abre un incidente local nuevo, se ignora el reenviado. El resto de P1-A sigue sin solución completa y está declarado. |
| **P1-B**, rev. 3 (ventana 7 d → 24 h) | **Corregido** | Un Data.lua sin `windowH` ya no registra ningún cambio (Intent.lua:457-462). `holdH`/`holdUntil` llegan de la app (Intent.lua:452-455; autospend.py:260-267 y 510-523). Verificado con `test_a_data_file_without_autospend_never_looks_like_a_shorter_window` y `test_the_app_keeps_a_shortened_window_after_a_restored_file`. Resto menor: P2-7. |
| P1-C, rev. 3 (redacción) | Corregido en tuning.py, methodology.md y §12 del diseño | Pero hay **una frase nueva demasiado fuerte** (P1-1) y el diseño está desfasado respecto a la decisión 3 (P2-5). |
| P2-1, rev. 3 (fecha de desbloqueo) | Corregido en el juego (Intent.lua:646) y en la app (autospend.py:541) | La app no tiene en cuenta la ventana retenida (P2-4). |
| P2-2, rev. 3 («failed» automático) | Corregido | `Buy.ResolveImpact` muestra el antes y el después. `/pbf buy failed confirm` se exige. La pestaña Buy y Diagnóstico lo muestran en su paso 2 y pasan `confirmed=true`. Se guarda en `buyAudit` y se importa sin duplicar (`import_audit`, autospend.py:177-191). |
| P2-4, rev. 3 (adopción) | Corregido | Ver P2-3 (la adopción no compara `source` ni `paper`). |
| P2-5, rev. 3 (auditoría al arrancar) | Corregido en la GUI (gui/app.py:973) | No se llama antes de una exportación (P2-7). |

---

## 1. Verificación de R-01 a R-07 y de la decisión 3

### R-01. Datos de Price Broker 2.13 con una compra pendiente — **OK**, con un caso límite (P2-1)

- **Escenario:** `buyCount` de lista con n=80 desde S, `buyOpen` de 20 unidades sin `ik` y entrada de 100 unidades.
  - `Intent.Migrate` deja base = 80 y `migratedAt = time()`, así que quedan **20**.
  - Si después se responde «failed»: `c.since == o.since`, de modo que `buyCount` baja a 60. Además, `GiveBackLegacy` resta 20 a la base, y quedan **40**.
  - Si se responde «bought»: se escribe una fila sin id (legado), la intención no cambia y quedan **20**.
- Lo comprueban `test_r01_*` (verificados también leyendo Buy.lua:814-825 e Intent.lua:327-343).
- **Guarda `migratedAt`:**
  - Una compra confirmada con un addon antiguo **después** de la migración (`o.at > migratedAt`) no se descuenta de la base. Es correcto, porque esa compra nunca entró en ella (`test_r01_a_purchase_confirmed_after_the_migration…`).
  - Responder dos veces es imposible, porque `Settled` borra `buyOpen`.
  - Si la intención se cierra (se vuelve a añadir) y se crea otra sin `migratedAt`, no se devuelve nada. Es conservador.
- **Caso límite (P2-1):** `GiveBackLegacy` no comprueba que la compra abierta formase parte de la base, es decir, que `o.since` coincida con el contador migrado.

### R-02. Días sin datos válidos — **OK**

- Lógica en `Intent.Seen` (Intent.lua:376-395): `absentFor` solo suma `now - prev` cuando se cumplen las tres condiciones:
  - las dos cargas son válidas (`ValidLoad`: datos de 24 h o menos y reloj coherente);
  - `prev >= absentFrom`;
  - `now - prev <= 24 h`.
- `db.intentValidAt` solo avanza con cargas válidas.
- El escenario que se pidió (ausencia válida, 8 días con Data.lua viejo y ausencia válida otra vez) no caduca. Caduca tras 7 días de cargas válidas: `test_r02_days_without_valid_data_are_not_absence`.
- Pruebas propias:
  - **Un único Data.lua recargado cada 20 min** suma como mucho su propia antigüedad (13,3 h con 13,5 h de antigüedad): `Review4R02.test_one_export_reloaded_counts_at_most_its_24h`. Los días sin datos no cuentan por ninguna vía.
  - **Cargas separadas por más de 24 h nunca caducan** (30 cargas cada 25 h): `test_loads_more_than_24h_apart_never_expire`. Es conservador, porque sin caducar la autorización solo puede bajar, pero hay que documentarlo (Riesgos residuales).
  - Un reloj que retrocede (`now > prev`) y un `lastSeen` en el futuro no suman nada.
- **Matiz (P2-8):** «válido» solo significa «reciente». No se comprueba que la exportación calculase flips, que es lo que exige Q2 en el diseño.

### Decisión 3. Sin reautorización por tiempo — **OK en el camino directo; falla en un camino (P1-1)**

- `CARRY_DAYS` ya no existe. `Intent.For` (Intent.lua:260-272) arrastra `intentPast[ik].n` sin condición de fecha. Y `Close` guarda `n = base + n` (Intent.lua:208), así que el arrastre sobrevive a varias caducidades.
- Con 30, 31, 60, 90 y 180 días quedan 0 unidades (`test_carry_*` y mi control `test_control_flip_after_expiry_carries_30`).
- `Trim`/`KEEP_DAYS` no influyen, porque las intenciones no se calculan desde `buyLog`. Nada poda `intentPast`.
- Las entradas propias no quedan limitadas por una intención automática caducada (`test_a_manual_entry_is_never_limited…`).
- **Nota:** en `check_carried_after`, los casos «parcialmente vendido» e «inventario desconocido» escriben `sellLog`/`inventory`, que el código no lee nunca. Solo demuestran que esos datos no influyen (P2-11).
- **Fallo: P1-1** (abajo).

### R-04. Versión 2.14.0 — **OK**

- `PriceBrokerForever.toc` dice `## Version: 2.14.0`.
- `version_check_text("PriceBrokerForever", "2.13.0", "2.14.0")` devuelve «UPDATE NEEDED», porque `_version_key` compara números.
- El test nuevo usa los `toc_version`/`zip_version` reales con el .toc del repositorio.
- La comprobación real compara con la build de `main` en GitHub, así que solo se ofrecerá tras la fusión.

### R-06. Incidente de oro — **OK**, con dos matices

- **En el juego:** «Resumes on» usa `(inc.last or inc.at) + ventana` (Intent.lua:646). Lo verifica `test_the_unlock_shown_counts_from_the_last_gap`.
- **En la app:** `summary` muestra `last + window_h()` y «again …» si hubo una segunda bajada.
- **Reenvío:** `for_game` incluye `incident` mientras no esté confirmado ni vencido. `to_lua` lo serializa, escapando `char`.
- **Confirmación:** `incident_ack = last`. El addon da el incidente por terminado si `incidentAck >= last`, tanto para el suyo como para el reenviado.
- **Matices:**
  - P1-2: un incidente local nuevo oculta el reenviado.
  - P2-4: la app calcula «over» y la fecha sin la ventana retenida.

### R-07. Reversión de la migración 35 — **OK en los caminos realistas**; un caso de base «temprana» impide abrir la app (P2-2)

- `ensure_schema` mantiene `ix_my_buys_key` en todas las filas.
- `bought_at` es siempre el momento de Confirm (`ownresults.py:493`).
- Dos compras con id con la misma clave: la segunda pasa al siguiente segundo libre (`free_second`).
- **Evidencia real ejecutada:**
  1. `git archive beec461 downloader | tar -x -C /tmp/oldr`.
  2. `python docs/audit/evidence/45_b2a/r07_downgrade.py /tmp/oldr/downloader /tmp/r07r` termina con rc=0 en los 4 pasos.
  3. **4 filas** tras cada paso (A:2 y A:3, idénticas, quedan en `…000` y `…001`).
  4. Gasto de 30g tras volver a B2a.
  5. `integrity ok`.
  6. La salida coincide con `r07_output.txt`, salvo las rutas.
  - La línea `indexes []` engaña: consulta `sqlite_master` de `main`, y `my_buys` vive en `addon.db`. Lo comprobé aparte: `addon.db` tiene `ix_my_buys_key` y `ix_my_buys_uid` (P2-6).
- **Otros caminos que pensé:**
  - **App antigua → B2a:** la fila sin id se **adopta** y no se duplica (test existente). Matiz: la adopción no compara `source` ni `paper` (P2-3).
  - **B2a → app antigua → B2a:** sin duplicados (evidencia).
  - **Base migrada por una build temprana de B2a con `ix_my_buys_key_noid` y gemelas con id:** se mueve la gemela posterior y se recrea el índice (test de migración existente).
  - **Pero** si la fila **con id es la más antigua** y existe una fila **sin id posterior** con la misma clave, la consulta `twins` no mueve nada. `CREATE UNIQUE INDEX` falla con `IntegrityError`, y `HistoryDB.__init__` (history.py:317) no abre la base. Lo reproduce `test_review4_early_build_id_row_first_then_idless_twin`. Ver P2-2.
- La docstring de `_v35` dice «No row is changed or deleted», pero `ensure_schema` puede cambiar `bought_at` de gemelas en bases tempranas. Es menor y va en P2-2.

### Puntos de la 3.ª revisión

- **P1-B (ventana retenida):** OK (sección 0).
- **P2-2 («failed» automático):** OK. La respuesta «bought» no pide confirmación ni se audita (`test_bought_answer_needs_no_extra_confirmation`).
- **P2-4 (adopción):** OK, salvo P2-3.
- **P2-5 (auditoría al arrancar):** OK en la GUI (P2-7).

---

## 2. Hallazgos P1

### P1-1. Un flip automático reutiliza la autorización de una entrada propia (incluso ya borrada) e ignora lo que compraron sus intenciones automáticas anteriores **[R]**

**Dónde:**
- `Intent.For` (Intent.lua:255-276): para `source == "flip"`, si existe un registro **no caducado**, lo usa tal cual, aunque su `origin` sea `"list"`.
- `Intent.Remaining` (Intent.lua:297-298): usa `rec.authorised`, la autorización de tu entrada.
- Los registros de lista nunca caducan (`Seen` solo caduca `origin == "flip"`, Intent.lua:383) y nada los cierra cuando borras la entrada en la app.
- `Close` de un registro de lista **sobrescribe** `intentPast[ik]` con la `n` de la lista (Intent.lua:209), así que se pierde el arrastre automático.

**Reproducción:** `Review4Decision3.test_flip_rides_a_list_intent_opened_after_expiry_and_ignores_the_carry`, con un límite de 40g.
1. Una intención automática compra 30 unidades y caduca: el arrastre es 30.
2. Añades tu propia entrada de 50 unidades (L1), que no queda limitada, como pide la decisión 3, y compras 5 a mano.
3. La borras en la app. 60 días después el flip vuelve a recomendarse.
4. El registro sigue siendo `origin=list, id=L1, base=0, n=5, authorised=50`, mientras `intentPast.n = 30`.
5. **Unidades que quedan para el flip: 30.** El control sin entrada propia (`test_control_flip_after_expiry_carries_30`) da 0.
6. Con L1 vuelta a añadir como L2, `intentPast.n` pasa de 30 a 0 (`test_list_reopened_overwrites_intent_past`).

**Por qué es P1 y no P0:**
- Para que ocurra, tienes que haber abierto tu propia entrada para ese objeto después de la caducidad, y el exceso queda acotado por las unidades de esa entrada.
- El límite de gasto sigue aplicándose.

**Pero:**
- Contradice literalmente la decisión 3 («lo que compró una intención automática sigue consumido») y la metodología («Whatever it bought passes to the next automatic intent … never authorises a full purchase again»).
- Además, una entrada que **borraste** sigue autorizando compras automáticas indefinidamente.

**Corrección propuesta:**
- (a) Guardar el consumo automático aparte y de forma monótona (`db.intentAutoPast[ik]`, que `Close` de una lista no sobrescribe). En `Intent.Remaining`, para `source == "flip"`, restar `max(Consumed(rec), autoCarry)` también cuando `rec.origin == "list"`.
- (b) Que una entrada de lista ausente durante `AUTO_DAYS` de datos válidos deje de autorizar flips. Por ejemplo, que `For(flip)` cierre un registro de lista ausente y abra uno automático con `base = max(consumido, arrastre)`.
- Añadir el test anterior a la suite.

### P1-2. El incidente que reenvía la app se ignora en cuanto se abre un incidente local nuevo **[R]**

**Dónde:**
- `Intent.OpenIncident` (Intent.lua:527-541) devuelve el incidente local si existe, y solo si no existe, el reenviado.
- `MoneyGap` (Intent.lua:505-511) crea un incidente local nuevo sin tener en cuenta `cfg.incident`.
- En la app, `note_incident` (autospend.py:353-365) **sobrescribe** el incidente guardado con el que importa, así que el importe del primero también se pierde allí.

**Reproducción:** `Review4Incident.test_sent_back_incident_is_ignored_when_a_new_local_gap_opens`, con un límite de 20g.
1. Bajada de 10g e incidente A.
2. Se restaura el archivo: A desaparece del addon y la app lo reenvía. Quedan 10g: correcto.
3. Una hora después, una nueva bajada de 5g crea el incidente local B.
4. **Quedan 15g:** la reserva de 10g de A se ha perdido.

**Alcance:**
- Solo ocurre tras restaurar SavedVariables (el caso que la mitigación de P1-A quería cubrir) y si hay una segunda bajada.
- El exceso es como mucho el importe del incidente reenviado, que es inferior a un límite.

**Corrección:**
- En `MoneyGap`, si hay un `cfg.incident` abierto y no hay incidente local, partir de él: `at = sent.at`, `amount = sent.amount + drop`, `last = now`.
- O bien que `OpenIncident` sume los dos cuando sus `at` difieran.
- En la app, `note_incident` debería conservar el importe acumulado si el `at` importado es posterior al guardado y no está confirmado.

---

## 3. Hallazgos P2

| # | Dónde | Problema [R = reproducido] | Corrección |
|---|---|---|---|
| P2-1 | Intent.lua:327-343 | `GiveBackLegacy` no comprueba que la compra abierta esté en la base. [R] `Review4R01.test_give_back_legacy_with_a_flip_counter_and_a_reset_list_counter`: con un contador de flip (n=30, de versiones anteriores al bloqueo) y uno de lista reiniciado (n=0, `since` nuevo) para la misma `ik`, «failed» sobre una compra de lista con `since` antiguo baja la base de 30 a 10, aunque esas 20 unidades nunca estuvieron en ella. Hacen falta un contador de flip antiguo, una entrada borrada y vuelta a añadir con la compra abierta, y migrar en ese momento. | En `Migrate`, guardar `rec.migratedSince[key] = c.since` y exigir en `GiveBackLegacy` que `o.since` sea igual a `migratedSince[o.key]`. |
| P2-2 | autospend.py:138-147; history.py:317 | En una base tocada por una build temprana de B2a, si la fila con id es anterior (`rowid` menor) a una fila sin id con la misma clave, `twins` no la mueve, `CREATE UNIQUE INDEX ix_my_buys_key` falla y **la app no abre la base**. [R] `test_review4_early_build_id_row_first_then_idless_twin`. Es improbable (exige una build temprana no publicada y una colisión al segundo). La docstring de `_v35` dice «No row is changed». | Mover cualquier fila con id que tenga una gemela, sea anterior o posterior (`o.rowid <> b.rowid AND (o.rowid < b.rowid OR o.buy_uid IS NULL)`). Si aun así falla, registrar el error y seguir sin el índice en lugar de impedir el arranque. Ajustar la docstring. |
| P2-3 | ownresults.py:523-529 | La adopción no compara `source` ni `paper`. [R] `test_review4_adoption_ignores_source`: una fila «typed» con la misma clave al segundo se adopta como esa compra. Después, `auto_buys` (que filtra `source='buy tab'` y `paper=0`) no la cuenta en el gasto de la app. El addon la sigue contando durante 8 días. Improbable. | Añadir `AND source='buy tab' AND paper=0` al `SELECT` de la adopción. |
| P2-4 | autospend.py:378-379, 541 | `incident()["over"]` y la fecha «paused … until» usan `window_h()` sin la ventana retenida (`window_hold`). Si acortaste la ventana, la app muestra una fecha anterior a la del juego y **deja de reenviar** el incidente antes de que venza en el juego. | Usar `max(window_h(), hold)` en los dos sitios. |
| P2-5 | B2A_DISENO.md:243 y 347 | El diseño sigue diciendo «si esta tuvo compras en los últimos 30 días» y «CARRY_DAYS = 30 … Pendiente de decisión del PO» (modificado a las 19:07, antes de `846198c`, de las 20:25). No recoge la decisión 3, R-01, R-02 ni el cambio de índice de R-07. | Actualizar §10 (Q2), §18 y la sección del índice. |
| P2-6 | docs/audit/evidence/45_b2a/r07_downgrade.py | `indexes` consulta `main.sqlite_master` (devuelve `[]`). `after_b2a.db` copia solo `history.db`, no `addon.db`. Las conclusiones siguen siendo válidas por los recuentos y la integridad. | Consultar `addon.sqlite_master` y copiar `addon.db`. |
| P2-7 | market.py:856; broker_export | `note_settings` solo se ejecuta al guardar y al arrancar la GUI. Si `config.toml` se edita a mano y se exporta sin la GUI, no se registra `window_hold`. En el caso normal, `db.autoWindow` del addon sigue protegiendo; el hueco queda solo si además se restauran las SavedVariables. | Llamar a `note_settings` dentro de la exportación, antes de `for_game`. |
| P2-8 | Intent.lua:347-351 | `ValidLoad` solo comprueba que los datos sean recientes. Una exportación en la que no se calcularon flips (desactivados en Settings, error del cálculo, o el bloqueo actual, que no envía ninguno) cuenta como ausencia. Con la decisión 3, el efecto es que la nueva intención puede autorizar `nueva recomendación − arrastre`, en lugar de `min(autorización anterior, nueva) − consumido`. | Que la app exporte `autoFlip.computedAt` (o equivalente) y que `Seen` solo cuente las cargas que lo traigan. |
| P2-9 | Buy.lua:814-825 (en 2.13) | Al bajar de versión: una compra abierta con B2a (con `ik`) y respondida «failed» en 2.13 resta del `buyCount` de 2.13 unas unidades que B2a nunca le sumó. 2.13 permite más compras **manuales**. Al volver a B2a, la intención sigue contándolas, lo cual es conservador. | Documentarlo en la guía de reversión: resolver la compra abierta antes de bajar de versión. |
| P2-10 | Buy.lua:753-761 | El comentario de `Buy.Resolve` quedó encima de `ResolveImpact`. | Moverlo. |
| P2-11 | addon/tests/test_intent_b2a.py:812-829 | Los casos «partly sold» e «inventory unknown» escriben `sellLog`/`inventory`, que el código no lee. El nombre sugiere una cobertura que no existe; el resultado es correcto solo porque no se leen. | Renombrarlos o comentarlo: «el inventario no se consulta hasta B2b». |

---

## 4. Regresión

Ejecutado en `/tmp/b2a-final` (copia de `846198c`, antes de añadir mis tests):

| Suite | Resultado |
|---|---|
| Addon: `cd addon/tests && python -m unittest discover -s .` | **817 tests OK** (2 expected failures), 21,6 s |
| App: `cd downloader && python -m pytest -q -p no:cacheprovider tests` | **1716 passed**, 0 fallos, 2 min 43 s |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` | Success: no issues found in 61 source files |
| Evidencia R-07 (`r07_downgrade.py` con `beec461` real) | rc=0 en los 4 pasos, 4 filas, gasto 30g, `integrity ok` |
| Reproducciones de esta revisión | Addon: 7 de 7 (incluidos 2 controles). App: 1 pasa (P2-3) y 1 falla con `IntegrityError`, que es el fallo descrito en P2-2 |

---

## 5. Riesgos residuales (tras B2a, con el bloqueo levantado)

| Riesgo | ¿Se puede superar el límite o reautorizar unidades? | Estado |
|---|---|---|
| Cuelgue sin guardar con ingresos en la misma sesión; restaurar SavedVariables con compras no importadas (P1-A, rev. 3) | Sí, hasta un límite por suceso | Declarado. Mitigado en parte (reenvío del incidente, que tiene el hueco P1-2). |
| Flip sobre una entrada propia, incluso borrada (P1-1) | Reautoriza unidades compradas (acotado por las unidades de tu entrada) | **Corregir antes de levantar el bloqueo.** |
| Dos PCs con dos apps, o la carpeta WTF copiada | Sí, hasta 2 veces | Solo se puede documentar. |
| Reloj del sistema adelantado | Sí (la ventana se desliza) | Declarado. `GetServerTime()` sigue pendiente. |
| Nuevo precio en estado `buying` (P2-3, rev. 3) | Como mucho `maxPrice × uds − expected` | Pendiente de prueba en el juego. |
| Intenciones guardadas solo en SavedVariables (P2-7, rev. 3); bajar de versión y volver a subir (P2-8, rev. 3; P2-9) | Unidades sí (no el gasto) | Abierto. Documentado como límite. |
| Cargas separadas siempre por más de 24 h: una intención automática no caduca nunca | No (es conservador) | Documentarlo. |
| Exportaciones sin cálculo de flips cuentan como ausencia (P2-8) | Unidades: puede subir la autorización hasta la nueva recomendación menos lo arrastrado | Abierto. |
| `buyLog` crece sin límite si la app no importa nunca | No | Abierto (documentado). |

---

## 6. ¿Algún texto promete más de lo que el código cumple?

**Sí, dos:**

1. **methodology.md (bloque B2a):** dice «Whatever it bought passes to the next automatic intent of the same item, over any number of expiries … an expiry or time passing never authorises a full purchase again». No se cumple si existe o existió una entrada propia del mismo objeto (P1-1). Hay que corregir el código, o añadir la excepción al texto.
2. **methodology.md:** dice «The app sends an open incident back with every export, so a restored SavedVariables file does not end it». Es cierto, pero no completo: una segunda bajada posterior a la restauración hace que se ignore (P1-2). Además, solo funciona si la app importó el incidente antes de la restauración. Conviene añadir esa condición.

**Además, el diseño (B2A_DISENO.md) contradice al código:** sigue declarando `CARRY_DAYS = 30` como pendiente (P2-5).

**Textos correctos:**
- La ayuda de `flip_auto_spend_cap` (tuning.py) y §12 del diseño («No está garantizado … hasta un límite por suceso») describen bien los cuatro casos conocidos.
- Ningún texto presenta el límite como garantizado sin condiciones.

---

## 7. Resumen de condiciones

1. **En este PR (recomendado):**
   - P1-1: código y test, o como mínimo corregir el texto de la metodología.
   - P2-4 y P2-5 (texto del diseño).
   - P2-3: una línea.
2. **Antes de levantar el bloqueo:**
   - P1-1 y P1-2 corregidos.
   - P2-1, P2-2 y P2-8.
   - Además, lo ya pendiente de rev. 3: P2-3 (nuevo precio en `buying`) y P2-6 (`GetServerTime`).
3. **Sesión de actualización:**
   - Actualizar primero la app, o las dos a la vez.
   - Resolver cualquier compra abierta antes de bajar de versión (P2-9).
