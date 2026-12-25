# B2a: conciliación de los puntos R-01 a R-07 del segundo asesor

**PR:** #165 (borrador, **sin merge autorizado**). Rama `claude/integrity-b2a-intent-counters`.
**SHA de esta conciliación:** `b0cb83d218c5c60f8e0abebc49420c8e598facbb` (corto `b0cb83d`).
**Orden del PO:** mensaje del 20-12 a las 20:16 (decisión 3 y decisión 4).
**Bloqueo de flips automáticos:** sigue activo en la app (`autoflip_lock.LOCKED = True`) y en el addon (`Buy.AUTO_FLIPS_LOCKED = true`). B2a no lo levanta.

## Suites en b0cb83d (local)

| Suite | Resultado |
|---|---|
| Addon (`addon/tests`, unittest) | 831 tests OK, 2 fallos esperados (xfail de E0) |
| App (`downloader`, pytest) | 1725 passed |
| ruff | sin errores |
| mypy | sin errores (61 ficheros) |
| Evidencia R-07 (`docs/audit/evidence/45_b2a/r07_downgrade.py`) | rc=0 en los 4 pasos, 4 filas, `integrity ok`, índices `ix_my_buys_key` + `ix_my_buys_uid` en `addon.db` |

CI de GitHub: 1d947a0 en verde (Build addon y Build downloader). La de b0cb83d va en el mensaje de entrega y en el PR.

## Historial de revisiones independientes de B2a

| Revisión | SHA | Veredicto | Estado |
|---|---|---|---|
| 1 | 5c82a5d | REQUEST CHANGES (2 P0, 6 P1) | Corregido en 3b0f664 |
| 2 | 3b0f664 | APROBADO con observaciones | Corregido en 14fe62f |
| 3 | 14fe62f | APROBADO con observaciones (0 P0, 3 P1, 9 P2) | Corregido en c6237ba |
| 4 | 846198c | APROBADO con observaciones (0 P0, 2 P1, 11 P2) | Corregido en 1d947a0 |
| 5 | 1d947a0 | APROBADO con observaciones (0 P0, 0 P1, 7 P2) | Corregido en b0cb83d (este documento) |
| 6 | b0cb83d | APROBADO con observaciones (0 P0, 0 P1, 3 P2) | Corregido en el SHA final (ver PR #165) |

---

## R-01. Migración de compras pendientes de 2.13.0

**Escenario del PO:** 100 autorizadas, 60 compradas, 20 pendientes. Si las 20 fallan → quedan 40. Si se confirman → quedan 20.

**Veredicto: CUMPLE.**

**Evidencia:**
- `Intent.Migrate` copia el contador de 2.13 (que ya sumó las 20 al pulsar Confirm) como base de la intención: 80 consumidas, quedan 20. Guarda la hora de la migración (`migratedAt`) y el inicio del contador (`legacySince`).
- Si después se responde «failed», `Intent.GiveBackLegacy` resta las 20 de la base: quedan 40. También baja el contador antiguo `buyCount`, para que una vuelta atrás a 2.13 vea lo mismo.
- Si se responde «bought», se escribe la fila de legado sin id y la intención no cambia: quedan 20.
- Una compra confirmada después de la migración no se resta de la base.
- Revisión 4, P2-1 y revisión 5, P2-F (corregidos): solo se resta si se migró un contador de esa fuente con el mismo inicio (`since`), igual que hacía 2.13.

**Pruebas:**
- `test_intent_b2a.SecondAdvisorTest.test_r01_a_pending_purchase_of_2_13_that_failed_gives_its_units_back` (100/60/20 → 40)
- `...test_r01_a_pending_purchase_of_2_13_that_arrived_leaves_20` (→ 20)
- `...test_r01_a_purchase_confirmed_after_the_migration_is_not_taken_from_the_base`
- `FourthReviewTest.test_p2_1_a_2_13_purchase_of_another_counter_start_is_not_given_back`
- `FifthReviewTest.test_p2_f_no_give_back_without_a_migrated_counter_of_that_source`

**Estado final: cerrado.**

---

## R-02. Ausencias en periodos sin datos válidos

**Escenario del PO:** primera ausencia válida, 8 días sin datos, otra ausencia válida.

**Veredicto: CUMPLE.**

**Evidencia:**
- Una carga es válida solo si el Data.lua tiene como mucho 24 h (`Intent.ValidLoad`).
- `Intent.Seen` solo suma ausencia entre **dos cargas válidas seguidas** separadas como mucho 24 h. Los 8 días sin datos válidos no cuentan por ninguna vía.
- En el escenario: tras la segunda ausencia válida, la ausencia acumulada es 0; la intención caduca solo después de 7 días de datos válidos sin el flip.
- Caso límite (revisión 4): si las cargas válidas están siempre a más de 24 h, la intención no caduca nunca. Es conservador: no libera unidades ni presupuesto.
- Revisión 4, P2-8 (corregido de otra forma): una exportación sin cálculo de flips cuenta como ausencia, pero ahora **una caducidad nunca amplía nada**. La intención nueva no autoriza más que la anterior, y arrastra todo lo comprado.

**Pruebas:**
- `SecondAdvisorTest.test_r02_days_without_valid_data_are_not_absence` (el escenario exacto)
- `FourthReviewTest.test_r02_loads_always_more_than_24_h_apart_never_expire_an_intent`
- `FourthReviewTest.test_p2_8_a_later_larger_recommendation_never_widens_an_expired_intent`

**Estado final: cerrado.**

---

## Decisión 3. CARRY_DAYS: el tiempo nunca vuelve a autorizar una compra automática completa

**Veredicto: CUMPLE** (con la corrección de la revisión 4, P1-1).

**Evidencia:**
- `CARRY_DAYS` eliminado. La intención automática nueva arrastra **todo lo comprado en ese objeto**, sin límite de tiempo.
- Ese total (`intentUsed`) cuenta las compras de intenciones automáticas y de tus entradas. Cerrar una intención nunca lo baja; solo lo baja una compra que no llegó a hacerse: respondida «failed» o fallida según el propio juego.
- La intención nueva nunca autoriza más que la que sustituye: una automática caducada o una entrada tuya borrada (decisión 10: 100 de 100 compradas → 0 para un flip de 4.302).
- Revisión 4, P1-1 (corregido): una entrada tuya borrada en la app ya no autoriza flips; al aparecer el flip, su intención se cierra y empieza una automática con todo lo comprado.
- Las compras manuales siguen disponibles: una entrada tuya cuenta solo sus propias compras. Si adopta un flip vivo, cuenta además lo que compró ese mismo flip, nunca lo arrastrado de intenciones anteriores. Una entrada añadida de nuevo después de un flip es una intención nueva (revisión 5, P2-A, P2-B y P2-G).
- **Posiciones parcialmente vendidas e inventario desconocido:** antes de B2b el addon no lee posiciones. Ventas posteriores o bolsas que no ve **no liberan nada**. Las pruebas meten esos datos a propósito para demostrar que no se usan.

**Pruebas:**
- `SecondAdvisorTest.test_carry_30_days`, `test_carry_31_days`, `test_carry_60_days_partly_sold`, `test_carry_90_days_inventory_unknown`, `test_carry_180_days` (todas: quedan 0)
- `SecondAdvisorTest.test_a_manual_entry_is_never_limited_by_an_old_automatic_intent`
- `FourthReviewTest.test_p1_1_a_removed_entry_of_yours_never_authorises_a_flip` (30 automáticas + 5 tuyas = 35 consumidas, quedan 0)
- `FourthReviewTest.test_p1_1_closing_entries_never_lowers_what_was_bought`
- `FourthReviewTest.test_p1_1_a_failed_purchase_still_gives_its_units_back`
- `FourthReviewTest.test_p1_1_an_early_b2a_file_without_the_total_starts_from_what_it_holds`
- `test_integrity_addon.BuyCounterTest.test_D_flip_of_the_same_item_does_not_widen_what_was_bought` (decisión 10)
- `FifthReviewTest.test_p2_a_an_entry_added_again_after_a_flip_is_a_new_intent` (L2 = 100, el flip sigue en 0)
- `FifthReviewTest.test_p2_b_the_same_entry_back_after_a_flip_keeps_its_own_count` (60)
- `FifthReviewTest.test_p2_g_an_entry_adopting_a_live_automatic_intent_counts_only_its_purchases` (100)

**Estado final: cerrado.** Liberar unidades queda para B2b (exposición abierta real).

---

## R-03. Estado de Q7

| Elemento de Q7 | Estado | Dónde |
|---|---|---|
| Registro de auditoría obligatorio (instalación, límite, ventana, incidente confirmado, conflicto revisado, «failed» de compra automática) | **Implementado** | `autospend.audit`, `buy_audit`; addon `db.buyAudit` importado una vez |
| Confirmación antes/después solo cuando la corrección aumenta la capacidad de compra | **Implementado** | `NeedsConfirmation` en la app; `/pbf buy failed confirm` y segundo paso en Buy y Diagnostics |
| Nunca borrar historia ni reducir el gasto del periodo | **Implementado** | Sin borrados; ninguna corrección baja el gasto salvo «failed» confirmado y auditado |
| Columna informativa «Bought before» | **Implementado** | Buy list |
| Migración con información insuficiente | **Implementado** (conservador) | Sin fecha: siempre se arrastra; sin `since`: no se devuelve nada |
| Botón «Set already bought» (corregir a mano lo ya comprado de una intención) | **Diferido a B2b** | Necesita un canal app → addon por intención |
| Botón «Include them» (sumar compras anteriores a una intención) | **Diferido a B2b** | Mismo canal |
| Bloqueo por `base_status` desconocido | **Diferido a B2b** | Depende de la exposición abierta |

Mientras sigan diferidos, el resultado es conservador: el addon cuenta de más, nunca de menos.

**Estado final: implementado lo que no necesita el canal por intención; el resto, diferido a B2b.**

---

## R-04. Versión 2.14.0 y detección de la actualización

**Veredicto: CUMPLE.**

**Evidencia:** TOC de Price Broker Forever en `## Version: 2.14.0`. La app ofrece 2.14.0 sobre una 2.13.0 instalada (comparación de versiones del instalador).

**Pruebas:**
- `downloader/tests/test_addon_install.py::test_b2a_release_2_14_0_is_offered_over_an_installed_2_13_0`
- Aserciones de versión de `test_price_broker.py` y `test_crafting.py` actualizadas.

**Estado final: cerrado.** No se publica nada: la versión solo llega a los usuarios con un merge autorizado.

---

## R-05. Límites entre instalaciones: condiciones de aceptación antes de levantar el bloqueo

**Veredicto: DOCUMENTADO** (no tiene solución técnica completa con SavedVariables).

El límite de gasto automático solo es estricto si se cumplen **todas** estas condiciones. Son requisito para levantar el bloqueo, junto con B2b y tu autorización expresa:

1. **Una sola instalación autorizada.** Se elige en Buy, Buy list, Prepared for addon (por defecto ninguna). Las demás instalaciones no compran automáticamente.
2. **Una sola app y una sola base de datos por cuenta y región.** Dos ordenadores con su propia app nunca ven las compras del otro y podrían gastar hasta 2 veces el límite.
3. **Carpeta WTF copiada a otro ordenador:** conserva el mismo id de instalación y no se puede distinguir. Solo uno de los dos puede comprar automáticamente.
4. **La app importa cada sesión antes de restaurar SavedVariables.** Un incidente o una compra que la app nunca importó se pierden con el fichero restaurado.
5. **Reloj del ordenador correcto.** Adelantarlo desliza la ventana. (`GetServerTime()` pendiente para B2b.)
6. **Cuelgue sin guardar con ingresos en la misma sesión:** puede superarse hasta un límite por suceso; queda declarado.

Si dos instalaciones compran automáticamente en la misma ventana, la app pausa las compras automáticas.

**Estado final: documentado como condiciones de aceptación** (aquí, en B2A_DISENO §12 y en la metodología).

---

## R-06. Correcciones del incidente de oro y fecha de desbloqueo

**Veredicto: CUMPLE** (tras la revisión 4).

**Evidencia:**
- Umbral fijo de 1g, solo en la instalación autorizada y con límite mayor que 0.
- Una segunda bajada se suma, necesita su propia confirmación y reserva una ventana entera desde esa bajada. La fecha de desbloqueo se calcula desde la última bajada, en el juego y en la app.
- La app reenvía el incidente abierto en cada exportación, así que restaurar SavedVariables no lo borra.
- Revisión 4, P1-2 y revisión 5, P2-C/D/E (corregidos): un hueco nuevo después de restaurar reserva **junto** al incidente que la app reenvió (límite 20g, 10g reenviados + 5g nuevos → quedan 5g). La app guarda cada incidente por su inicio y envía esas partes; el addon cuenta cada inicio una sola vez (con su importe mayor). Una importación menor no baja el importe, reimportar no lo cuenta dos veces, un incidente ya confirmado no vuelve a reservar y un valor dañado no detiene la importación.
- Revisión 4, P2-4 (corregido): la app aplica la ventana retenida (7 días tras acortar a 24 h) al estado del incidente y a la fecha de desbloqueo, igual que el juego.

**Pruebas:**
- `ThirdReviewTest.test_an_incident_sent_back_by_the_app_survives_a_restored_file`, `test_the_unlock_shown_counts_from_the_last_gap`
- `FourthReviewTest.test_p1_2_a_new_gap_after_a_restore_never_hides_the_incident_sent_back`, `test_p1_2_two_different_open_incidents_both_reserve`
- `FifthReviewTest.test_p2_c_the_incident_this_file_holds_is_counted_once`
- App: `test_p1_2_a_second_incident_after_a_restore_adds_to_the_stored_one`, `test_p2_d_a_confirmed_incident_imported_again_never_reserves_again`, `test_p2_e_damaged_incident_parts_never_stop_an_import`, `test_p1_2_a_later_smaller_import_never_lowers_the_amount`, `test_p1_2_an_incident_after_the_stored_one_ended_starts_again`, `test_p2_4_the_held_window_keeps_the_incident_and_its_unlock_date`, `test_a_gold_incident_is_imported_and_ends_only_when_confirmed`

**Estado final: cerrado.** Límite declarado: un incidente que la app nunca importó se pierde si se restaura el fichero antes (condición 4 de R-05).

---

## R-07. Reversión de la migración 35 con datos ficticios

**Veredicto: CUMPLE.**

**Evidencia** (`docs/audit/evidence/45_b2a/r07_downgrade.py`, salida en `r07_output.txt`):
1. App anterior (beec461), esquema 34: 1 fila de legado.
2. B2a: esquema 35, compras posteriores a la migración con id, dos compras idénticas en el mismo segundo (A:2 y A:3), SavedVariables importadas dos veces: 4 filas, gasto 30g.
3. Vuelta a la app anterior: abre la base, reimporta dos veces, siguen 4 filas, `integrity ok`. Índices en `addon.db`: `ix_my_buys_key` y `ix_my_buys_uid` (revisión 4, P2-6: el script ahora mira `addon.db`).
4. Otra vez B2a: 4 filas, gasto 30g, `integrity ok`.

- La clave antigua `ix_my_buys_key` se mantiene en todas las filas. La segunda compra con id idéntica pasa al segundo libre siguiente. `bought_at` es siempre la hora de Confirm.
- Revisión 4, P2-2 (corregido): una base tocada por una build temprana de B2a con la fila con id antes que una gemela sin id ya abre (se mueve la fila con id). Si aun así la clave antigua no se pudiera crear, la app registra el aviso y abre la base igualmente.
- Revisión 4, P2-3 (corregido): la adopción de una fila sin id solo toma filas de la pestaña Buy (`source = 'buy tab'`, `paper = 0`).

**Pruebas:**
- `test_autospend_b2a.py::test_r07_going_back_to_the_app_before_b2a_and_forward_again`
- `test_p2_2_an_early_build_database_with_the_id_row_first_still_opens`
- `test_p2_3_a_row_of_another_source_is_never_adopted`
- `test_a_purchase_stored_without_its_id_by_an_older_app_is_adopted_not_doubled`
- `test_migration_35_adds_the_columns_and_changes_no_row`

**Estado final: cerrado.** Para la guía de reversión (revisión 4, P2-9): resolver cualquier compra abierta antes de bajar de versión.

---

## Otros puntos de la revisión 4

| Punto | Estado |
|---|---|
| P2-5 B2A_DISENO decía CARRY_DAYS = 30 | Actualizado (§10, §18 y §18.4) |
| P2-7 exportar sin la GUI no registraba el cambio de ventana | La exportación lo registra antes de escribir Data.lua |
| P2-9 bajar de versión con una compra abierta de B2a | Paso 0 de la etapa 10 de `SESION_ACTUALIZACION_GUIADA.md` |
| P2-10 comentario fuera de sitio en Buy.lua | Movido |
| P2-11 tests de «parcialmente vendido» e «inventario desconocido» | Comentados: demuestran que esos datos no liberan nada |

## Antes de levantar el bloqueo (no forma parte de B2a)

- B2b terminado, revisado y autorizado por el PO.
- Las 6 condiciones de R-05 aceptadas por el PO.
- Pendientes heredados: prueba en el juego de un precio nuevo en estado `buying` (revisión 3, P2-3) y `GetServerTime()` (revisión 3, P2-6).
- Autorización expresa del PO.
