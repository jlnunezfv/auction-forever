# Tercera revisión independiente (final) de B2a: PR #165, rama `claude/integrity-b2a-intent-counters`, cabeza `5c82a5d`

**Veredicto: APPROVE WITH REMARKS.**

- **P0: 0.**
- **P1: 3.**
  - Dos son límites de la arquitectura que hay que documentar y mitigar (P1-A y P1-C).
  - Uno es un error de código pequeño (P1-B).
- **P2: 9.**

Ninguno obliga a bloquear la fusión, porque los flips automáticos siguen **bloqueados**:
- En el addon, `Buy.AUTO_FLIPS_LOCKED = true` (Buy.lua:55).
- En la app, `autoflip_lock.LOCKED = True` (autoflip_lock.py:33).

B2a no levanta el bloqueo. Recomiendo corregir **P1-B** y la redacción de **P1-C** en este mismo PR. P1-A debe tener sus mitigaciones (o la aceptación expresa del PO) **antes** de levantar el bloqueo.

He revisado sin modificar nada. No he tocado `/home/user/wt/b2a`: todo se ejecutó en la copia `/tmp/b2a-review`. Las reproducciones están en `/tmp/b2a-review3/`:
- `test_review3.py`, del addon: se copia a `addon/tests`.
- `test_review3_app.py`, de la app: se copia a `downloader/tests`.

**Respuesta directa a la pregunta del PO.** Ningún límite económico de B2a puede declararse garantizado sin condiciones:
- El límite del periodo **se puede superar técnicamente** en tres casos:
  - Un cuelgue del juego antes de guardar, si en la misma sesión entra oro.
  - Restaurar SavedVariables con compras que la app aún no había importado.
  - Dos apps con bases de datos distintas.
- La regla de transición de 7 d a 24 h también se puede saltar (P1-B).

El diseño (§12) declara que el límite es estricto en la instalación autorizada, «salvo una compra perdida por un cuelgue antes de escribir (se bloquea al detectarlo)». En la práctica, la detección no es fiable (P1-A). La metodología dice «nothing starts it again», y eso no es cierto tras una restauración. Hay que corregir ambas formulaciones (P1-C).

---

## 0. Comprobación de las correcciones anteriores (revisiones 1 y 2)

| Hallazgo | Estado en `5c82a5d` | Evidencia |
|---|---|---|
| P0-1 (id reutilizado tras restaurar) | Se mantiene corregido | `Intent.SeqFloor` (Intent.lua:127) y clave `id@at` en `AutoSpent` (Intent.lua:504-515). Pasa `test_a_restored_file_never_reuses_an_id_nor_hides_a_purchase`. **Pero** ver P1-A: cuando la app **no** había importado la compra, el id no se reutiliza, pero la compra desaparece. |
| P0-2 (umbral del incidente) | Se mantiene corregido | `GAP_MIN` es absoluto (Intent.lua:43, 459). |
| N1 (la segunda bajada de oro caducaba con la primera) | **Corregido en la lógica** | `IncidentOver` usa `inc.last` (Intent.lua:482) y la app usa `last_at` (autospend.py:332). Resto: el **texto** sigue calculando «Resumes on» desde `inc.at` (P2-1). |
| N2 (`my_buys.total` en bases migradas por una versión temprana) | Corregido | `ensure_schema` añade la columna (autospend.py:121-122) y lo comprueba un test de migración. |
| N3 (contador migrado sin fecha) | Corregido | Intent.lua:386-390. Pasa `test_a_migrated_count_without_dates_is_carried`. |
| N4 (conflicto sobre un id ya revisado) | Corregido | Firmas por contenido. Un contenido nuevo vuelve a abrir el id (autospend.py:254-271). |
| N5 (acortar la ventana sin confirmación) | Corregido en la app | `needs_confirmation` (autospend.py:225-230). La protección del addon se puede perder: ver P1-B. |
| N6 (reserva por encima del precio real) | Aceptado | Es conservador. |
| P2-4 `CARRY_DAYS`, P2-10 regiones, P2-11 bajar de versión | Siguen abiertos | Están documentados en §18 del diseño. Los repito en Riesgos residuales. |

---

## 1. Escenarios adversos

Leyenda: **[R]** = reproducido con un test en la copia; **[L]** = verificado leyendo el código.

| # | Escenario | Resultado | Clasificación |
|---|---|---|---|
| 1 | SavedVariables restauradas con compras ya importadas | Correcto [R, test existente]. El contador no retrocede y la compra cuenta. | OK |
| 2 | SavedVariables restauradas (o cuelgue) con compras **no** importadas e ingresos en la sesión perdida | **Se supera el límite** [R]: 15g perdidos + 20g nuevos = 35g en 24 h con un límite de 20g. No se abre incidente. | **P1-A** |
| 3 | Restauración que borra un incidente abierto | La reserva desaparece [R]. | Parte de P1-A |
| 4 | Reloj atrasado | Se pausa con `autoClock` [R]. | OK |
| 5 | Reloj adelantado | La ventana se desliza y libera presupuesto [R]. Está documentado. | P2-6 |
| 6 | Cuelgue entre Confirm y la respuesta con `buyOpen` guardado | Reserva [R, test existente]. | OK |
| 7 | Cuelgue entre Confirm y la respuesta **sin** guardar | Igual que el escenario 2. | P1-A |
| 8 | Importaciones duplicadas o desordenadas | Una fila por id, el gasto se cuenta una vez y no hay conflicto [R, app]. | OK |
| 9 | Mismo id con otro contenido y otra hora | Conflicto y pausa [R, test existente]. | OK |
| 10 | Mismo id con otro contenido y la **misma hora** (mismo segundo) | Cuenta una vez (el total mayor) [R]. Es casi imposible: restauración más el mismo segundo. | P2-9 |
| 11 | Dos instalaciones con una sola app | Solo compra la autorizada. Si las dos compran en la misma ventana, pausa [test existente]. | OK |
| 12 | Dos PCs, **cada uno con su app y su base de datos** | Nadie lo detecta: cada app solo ve sus compras [L, R]. No está documentado de forma explícita. | P1-C |
| 13 | Carpeta WTF copiada | Mismo id de instalación. Está documentado. | P1-C (redacción) |
| 14 | Reexportar tras un gasto parcial (20g / 15g) | Quedan 5g [test existente]. | OK |
| 15 | Ventana de 24 h a 7 d | Se aplica al momento [test existente]. | OK |
| 16 | Ventana de 7 d a 24 h | Correcto en el caso normal (control [R]). **Se libera al momento** si entre medias hubo un Data.lua sin `autoSpend` [R], o si las SavedVariables son nuevas o restauradas [R]. | **P1-B** |
| 17 | Límite rebajado por debajo de lo gastado | Restante 0, nunca negativo [R]. | OK |
| 18 | Nuevo precio por encima del coste de la búsqueda en estado `buying` | Si el juego completa la compra: 20,999g gastados con un límite de 20g [R]. Depende del juego. | P2-3 |
| 19 | Cambio de personaje o de mercado | El gasto se comparte [test existente]. | OK |
| 20 | Intención vuelta a añadir | Es una intención nueva. El gasto del periodo no cambia, porque se calcula por compra, no por intención [L]. | OK |
| 21 | Migración desde `buyCount` de 2.13 | Base y `lastBuy` correctos. Sin fecha, se arrastra [tests existentes]. | OK |
| 22 | `/pbf buy failed` sobre una compra automática UNKNOWN | Libera la reserva sin confirmación de antes y después y sin auditoría [R]. | P2-2 |
| 23 | Doble cuenta en Confirm (análisis obligatorio a) | 20g / 10g / 10g: se confirma una vez y queda 0g. Un segundo clic se rechaza. Tras UNKNOWN y luego «bought», sigue en 0g [test existente, revisado]. | OK |

### P1-A. Una compra automática que nunca llegó a la app (cuelgue o restauración) no cuenta, y el incidente de oro no lo detecta si entró oro en esa sesión **[R]**

**Dónde:**
- `Intent.MoneyGap` (Intent.lua:442-470), llamado desde `Ledger.OnEnterWorld` (Ledger.lua:433-438).
- `Intent.AutoSpent` (Intent.lua:497-542).

**Por qué falla:** el incidente compara el oro **neto** (`now - known`). Si en la sesión que se perdió se compraron 15g y se cobraron 30g del correo, la diferencia es +15g y no se abre incidente. La compra no está en `buyLog`, porque el archivo no se guardó o se restauró uno anterior. Tampoco está en `autoSpend.buys`, porque la app nunca la importó. Tampoco hay `buyOpen`.

Además, una restauración de SavedVariables borra `db.autoIncident`, así que un incidente abierto deja de reservar (escenario 3).

**Reproducción:** `Review3.test_restore_before_import_with_income_exceeds_cap` y `test_restored_file_loses_incident` en `/tmp/b2a-review3/test_review3.py`:
1. `bought(15)` con un límite de 20g.
2. Se vacían `buyLog`, `buyOpenSeq`, `intents` y `buyOpen`, como en una restauración o un cuelgue.
3. `MoneyGap("Tester", +15g)`: no hay incidente.
4. `bought(20)` se acepta: 35g en 24 h.

**Relevancia práctica:** el procedimiento de reversión de la sesión de actualización restaura SavedVariables. Cuando se levante el bloqueo, eso puede perder compras automáticas que la app aún no había importado.

**Exceso máximo:** lo comprado en la sesión perdida, que como mucho es un límite completo. Es decir, hasta 2 veces el límite por cada suceso.

**Mitigaciones propuestas** (no hay solución completa con SavedVariables):
1. **Detectar la restauración en la app.**
   - En cada importación, guardar el `buyOpenSeq` más alto visto para cada instalación.
   - Si una importación trae un `buyOpenSeq` menor, el archivo se ha restaurado: exportar `blocked` durante una ventana, o hasta una confirmación auditada.
2. **Detectar la restauración en el addon.** En `Load`, si `MaxAcked` es mayor que el `buyOpenSeq` local antes de `SeqFloor`, abrir un incidente de tipo «restored file» que dure una ventana.
3. **La app reenvía el incidente.** La app ya importa `autoIncident` (`note_incident`). Debería devolverlo en `autoSpend` (`incident = {at, last, amount}`) para que una restauración no lo borre.
4. **Documentarlo en la guía de actualización y reversión:** antes de restaurar SavedVariables, abrir la app y dejar que importe. Después, no comprar automáticamente durante una ventana.
5. **En B2b:** conciliar el inventario de los objetos de flip (aumentos de unidades que no tienen compra registrada).

### P1-B. La regla «7 d → 24 h no libera nada durante 7 días» se pierde con un Data.lua sin `autoSpend` o con SavedVariables nuevas **[R]**

**Dónde:** `Intent.WindowSeconds` (Intent.lua:416-436). El addon guarda el historial de la ventana en `db.autoWindow` y lo actualiza con **cualquier** Data.lua:
- Si falta `autoSpend` (una app antigua, o `_spend_part` que devuelve `{}` tras un error de SQLite en broker_export.py), `h = 24` por defecto. Queda grabado como un cambio de 168 a 24 en ese momento.
- Si el PO acorta de verdad la ventana más de 7 días después, el addon ve `h == w.h` y no registra ningún cambio. La ventana corta se aplica al instante.
- Con unas SavedVariables nuevas o restauradas (`autoWindow = nil`) pasa lo mismo.

**Reproducción:**
- `Review3Window.test_export_without_autospend_then_real_shortening_is_not_protected`: 20g gastados hace 2 días con ventana de 7 d. Tras un Data.lua sin `autoSpend` y un cambio real a 24 h 8 días después, quedan **20g**. El control `Review3WindowControl`, sin ese Data.lua intermedio, da 0g.
- `test_shorter_window_with_fresh_saved_variables_frees_at_once` muestra el caso de unas SavedVariables nuevas.

**Alcance:** la app pide confirmación al acortar la ventana (N5), así que el PO autoriza el cambio. Lo que se pierde es la garantía de transición que se declara en methodology («A shorter window set in the app frees nothing at once»). El exceso respecto a la regla de transición es de hasta 6 límites diarios.

**Corrección:**
- En `WindowSeconds`, no registrar nada si `cfg == nil` o falta `cfg.windowH`.
- Mejor aún, que la fuente de verdad sea la app. `note_settings` ya conoce el valor anterior y el nuevo con su hora. La app puede exportar `windowH = max(nueva, anterior)` hasta `cambio + anterior`, o bien `prevWindowH` y `windowChangedAt`. El addon aplicaría el mayor de su propio cálculo y el de la app.

### P1-C. Las garantías declaradas son más fuertes que lo implementado (documentación)

**Dónde:**
- B2A_DISENO.md §12 («Garantía real que se declara… se bloquea al detectarlo»).
- downloader/docs/methodology.md (bloque B2a: «nothing starts it again», «A shorter window… frees nothing at once»).
- La ayuda de `flip_auto_spend_cap` (tuning.py:622-635).

**Problema:** el texto no menciona cuatro casos:
- Un cuelgue con ingresos en la misma sesión no se detecta (P1-A).
- Restaurar SavedVariables pierde compras no importadas y el incidente abierto (P1-A).
- Dos PCs con **dos apps** (dos bases de datos) nunca se ven: la pausa por «dos instalaciones en la misma ventana» solo funciona dentro de una misma base de datos.
- Adelantar el reloj del sistema desliza la ventana (P2-6).

**Corrección:** usar una redacción del tipo: «estricto en la instalación autorizada, con una sola app, mientras la app importe cada sesión antes de cualquier restauración. Un cierre del juego sin guardar puede ocultar hasta un límite de gasto si en esa sesión también entró oro». Copiar esa misma frase en la guía de reversión.

---

## 2. Regresión

Ejecutado en `/tmp/b2a-review` (copia de `5c82a5d`):

| Suite | Resultado |
|---|---|
| Addon: `cd addon/tests && python -m unittest discover -s .` | **801 tests OK** (2 fallos esperados, `expected failures`), 19,9 s |
| App: `cd downloader && python -m pytest -q -p no:cacheprovider tests` | **1710 passed**, 0 fallidos, 2 min 43 s |
| `ruff check auction_forever tests run.py` | All checks passed |
| `mypy` | Sin incidencias (61 ficheros) |
| Reproducciones de esta revisión | Addon: 11 de 11 pasan, y las aserciones **demuestran** los fallos descritos. App: 2 de 2. |

**Comportamiento fuera de B2a, comprobado:**
- **Bloqueo:** sin cambios en las dos constantes. `Buy.AutoBlocked` sigue comprobando primero el bloqueo y después la antigüedad (R-02); el límite de gasto solo se evalúa después (Buy.lua:619-632). `test_autoflip_lock.py` solo añade `allow_auto_spend()` en el test que levanta el bloqueo de forma explícita.
- **Compras manuales:** `AutoSpendBlocked` devuelve nil si `source ~= "flip"` (Intent.lua:559). La pausa por registro lleno, el incidente y el conflicto solo afectan a las automáticas. Cambio funcional aprobado (Q1): las entradas `list` cuentan por intención en lugar de por `added`, y el test `test_remaining_counts_purchases_since_added…` pasa a `craft` por esa razón.
- **Crafting (Q3):** `Intent.Key` devuelve nil para `craft`, que sigue con `Buy.Counter` (Buy.lua:1008-1035). Sin cambios.
- **Cola de venta:** `test_sell_queue.py` cambia solo en los fixtures (ids de compra). No hay cambios en la lógica de venta.
- **Recorte de `buyLog`:** las filas con id no importadas ya no se recortan al llegar a 500. Las compras manuales también tienen id, así que si la app no importa nunca, `buyLog` crece sin límite. Las manuales no se pausan; con 2000 filas se pausan solo las automáticas. Ver Riesgos residuales.

---

## 3. Compatibilidad con datos anteriores

| Caso | Resultado |
|---|---|
| **Migración 35 sobre una base en versión 34** | Es aditiva. Hace `ALTER TABLE ADD COLUMN` de `buy_uid`, `intent_id`, `auto`, `sent_at` y `total` en `my_buys`, y de `intent_id` en `my_shopping`. Compara el número de filas antes y después y aborta si cambia (migrations.py:547-576). Todo ocurre dentro de la transacción del paso (`write_tx`). El índice antiguo `ix_my_buys_key` se sustituye por `ix_my_buys_key_noid` (mismas columnas, `WHERE buy_uid IS NULL`). Como el índice antiguo ya era único, el nuevo no puede fallar con las filas existentes. Primero se crea el nuevo y después se borra el antiguo (autospend.py:123-125). Lo cubre `test_migration_35_adds_the_columns_and_changes_no_row`. |
| Base migrada por una versión temprana de B2a (sin `total`) | `ensure_schema` añade la columna en cada arranque (N2, con test). |
| **SavedVariables antiguas sin los campos nuevos** | `Intent.Migrate` convierte `buyCount` en la `base` de las intenciones. `buyCount` se conserva para poder volver atrás. Las filas de 2.13 sin id cuentan con `LegacyId`, que es el mismo texto en la app y en el addon. |
| **Data.lua antiguo con el addon nuevo** | Sin `autoSpend` se rechaza todo flip automático (`autoNoLimit`). Lo manual sigue igual. Las entradas sin `intentId` cuentan como una intención por clave. Efecto secundario: P1-B. |
| **Data.lua nuevo con el addon antiguo (2.13.0)** | Los campos `autoSpend`, `buyAck` e `intentId` se ignoran. El addon antiguo tiene el bloqueo #159, así que no hace compras automáticas. |
| **Addon nuevo con la app antigua (2.0.619)**, por ejemplo con una actualización a medias | **P2-4 [R]:** la app antigua guarda la fila sin id con `bought_at = at`. La app nueva la vuelve a importar con id y `bought_at = resolvedAt`: **dos filas** en `my_buys` para la misma compra, y el gasto contado dos veces. Para el límite es conservador, pero duplica las estadísticas de compras y beneficio. Prueba: `test_review3_old_app_then_new_app_imports_one_purchase_twice`. |
| **Volver a la app anterior** | La app de `beec461` no se niega a abrir una base en versión 35. Ningún paso se ejecuta. `schema.py` vuelve a crear `ix_my_buys_key` (puede fallar si hay dos compras con id en el mismo segundo y con la misma clave, algo muy improbable). Al importar, la app antigua duplica las filas con id (igual que P2-4). Al volver a B2a, `ensure_schema` borra otra vez el índice completo, pero los duplicados se quedan. Es el P2-11 de las revisiones anteriores, documentado en §18 sin solución. |
| **Volver al addon anterior y luego actualizar de nuevo** | El addon antiguo cuenta en `buyCount`. Al volver a B2a, `db.intents` ya existe y `Migrate` no se ejecuta otra vez: las compras manuales hechas con el addon antiguo no cuentan en sus intenciones (P2-8). |

**Recomendación para la sesión de actualización en la que se publique B2a:** actualizar **primero la app**, o las dos a la vez con el juego cerrado. No mezclar el addon B2a con la app 2.0.619.

---

## 4. Hallazgos P2

| # | Dónde | Problema y reproducción | Corrección |
|---|---|---|---|
| P2-1 | Intent.lua:593-596 | El texto «Resumes on» usa `inc.at + ventana`. Tras una segunda bajada de oro, el desbloqueo real es `inc.last + ventana`. Q5 pide mostrar la fecha de desbloqueo. [R] `test_incident_text_unlock_date`: muestra «02-01 00:00», pero sigue en pausa a las 01:00. La app (`summary`) muestra solo `at`. | Usar `inc.last or inc.at` en el texto y en la app. |
| P2-2 | Buy.lua:774-780 (`Resolve("failed")`) | Responder «failed» a una compra automática UNKNOWN libera la reserva sin confirmación de antes y después y sin auditoría. Solo queda en `buyTrace`, que se recorta. Q7 exige confirmación cuando una corrección aumenta la capacidad. [R] `test_manual_failed_answer_frees_limit`. Como mucho, una compra. | Para `o.auto`, pedir confirmación en la pestaña Buy y registrar una fila de auditoría (en SavedVariables, importada a `buy_audit`). |
| P2-3 | Buy.lua:1339-1360 | Si llega un nuevo precio por encima del de la búsqueda en estado `buying`, solo se llama a `Cancel()`. Si el juego completa la compra de todos modos, se gastan 20,999g con un límite de 20g [R]. | Comprobarlo en el juego. Si puede pasar, reservar `maxPrice × quantity` en lugar de `expected` en Confirm. |
| P2-4 | ownresults.py:489-520 | Con versiones mezcladas o tras volver a la app anterior, la misma compra se guarda dos veces (sección 3). | Al importar una fila con id, adoptar una fila sin id que tenga la misma clave (`bought_at = at`) con un `UPDATE … SET buy_uid`, en lugar de insertar otra. |
| P2-5 | gui/app.py:130, market.py:866 | Si se edita `config.toml` a mano, el límite sube sin confirmación, y la auditoría solo llega con el siguiente guardado desde la interfaz. | Llamar a `note_settings` al arrancar y antes de cada exportación. |
| P2-6 | Intent.lua (`time()`) | El reloj del sistema adelantado desliza la ventana [R]. R-02 probablemente lo frena con saltos de más de 6 h si `marketSnapshotAt` viene del servidor (hay que comprobarlo). | Usar `GetServerTime()` para las horas de compra y de la ventana. |
| P2-7 | Intent.lua (intenciones locales) | Las intenciones solo viven en las SavedVariables. Tras una restauración, o con compras manuales en otra cuenta, un flip automático puede volver a comprar unidades ya compradas (Q6 se cumple solo en parte). El límite de gasto lo acota. | Que la app exporte lo consumido por intención (`my_buys.intent_id`), y que el addon tome el máximo. |
| P2-8 | Intent.lua:372-377 | Si se vuelve al addon anterior y luego se actualiza otra vez, las compras de ese periodo no cuentan en las intenciones. | Al cargar, sumar a la intención lo que haya en `buyCount` con fecha posterior a la última migración. |
| P2-9 | Intent.lua:511 | El mismo id, en el mismo segundo y con otro contenido cuenta una vez. Casi imposible. | Incluir el contenido en la clave, o dejarlo aceptado. |

---

## 5. Riesgos residuales (después de B2a)

| Riesgo | Gravedad | ¿Se puede superar el límite? | Estado |
|---|---|---|---|
| Cuelgue antes de guardar con ingresos en la misma sesión, o restauración de SavedVariables con compras no importadas (P1-A) | Alta cuando se levante el bloqueo | **Sí**, hasta un límite por suceso | Mitigable en parte (ver P1-A). Hay que documentarlo. |
| Dos apps o bases de datos, o una carpeta WTF copiada | Media | **Sí**, hasta 2 veces | Solo se puede documentar (una única app y una única instalación). |
| Transición de 7 d a 24 h (P1-B) | Media | Sí, respecto a la regla de transición | Corregible en el código. |
| Reloj del sistema adelantado | Baja (requiere manipulación deliberada) | Sí, por deslizamiento | `GetServerTime()` (P2-6). |
| Nuevo precio en `buying` (P2-3) | Baja | Sí, como mucho `maxPrice × uds − expected` | Prueba en el juego. |
| `CARRY_DAYS = 30` | Baja | No (afecta a las unidades, no al gasto) | Pendiente de decisión del PO. |
| Filas de otra región sin acuse | Baja | No (provoca una pausa por registro lleno) | Abierto (P2-10). |
| `buyLog` crece sin límite si la app nunca importa | Baja | No | Documentar o poner un tope duro a las filas manuales. |
| Volver a una versión anterior (app o addon) | Baja | No (duplicados conservadores) | Documentado (P2-11, P2-4, P2-8). |

**Declaración honesta.** Con el bloqueo puesto, nada de esto puede gastar oro hoy. Cuando se levante, el límite del periodo es **estricto solo bajo estas condiciones**:
- una única app;
- una única instalación autorizada;
- ninguna restauración de SavedVariables sin importar antes;
- ningún cierre del juego sin guardar en el que, además, entre oro;
- el reloj del sistema correcto.

Fuera de esas condiciones se puede superar, en el peor caso hasta 2 veces el límite por cada suceso. No debe presentarse como «garantizado».

---

## 6. Condiciones recomendadas

1. **En este PR:**
   - P1-B: que `WindowSeconds` ignore los Data.lua sin `windowH`, y que la app envíe la transición.
   - P1-C: corregir la redacción en el diseño §12, en methodology y en la ayuda del ajuste.
   - P2-1: una línea.
2. **Antes de levantar el bloqueo (B2b o la decisión del PO):**
   - Las mitigaciones de P1-A (detectar la restauración, reenviar el incidente desde la app, guía de reversión).
   - P2-2 y P2-3.
3. **Sesión de actualización de B2a:** actualizar la app antes que el addon, o las dos a la vez (P2-4).

Reproducciones: `/tmp/b2a-review3/test_review3.py` (addon; se copia a `addon/tests` y se ejecuta con `python -m unittest test_review3 -v`) y `/tmp/b2a-review3/test_review3_app.py` (app; se copia a `downloader/tests` y se ejecuta con `-k review3`).
