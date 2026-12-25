# B2a – Revisión 7 (solo el delta `b0cb83d..ae55f7f`)

**Veredicto: APROBADO CON OBSERVACIONES.** Las dos correcciones (P2-1 y P2-2 de la sexta revisión) son correctas. No encontré ningún caso en que se pierda una parte abierta y sin confirmar, ni un exceso que bloquee para siempre. Queda una observación P3 que ya existía antes del delta.

## Cómo se revisó
- Copia: `git worktree add --detach /tmp/b2a-r7 ae55f7f`. No modifiqué `/home/user/wt/b2a`. No hice push ni comenté en GitHub.
- `addon/tests`: `python -m unittest test_intent_b2a` da **84 tests OK**.
- `downloader`: `python -m pytest -q -p no:cacheprovider tests/test_autospend_b2a.py` da **40 passed**.

## (1) `note_incident`: `parts = {at: parts[at]} if at in parts else {}`
**Correcto.** El estado agregado se calcula sobre el `last` más reciente de todas las partes (`incident` = `first|total|char|newest`):
- **`acknowledged`** es `ack >= newest`. Implica `ack >= last` de **cada** parte, así que todas están confirmadas.
- **`over`** es `now >= newest + ventana`. Implica que la ventana de **cada** parte ha pasado.
- Por tanto, un agregado «confirmado» o «terminado» nunca contiene una parte abierta. La pregunta «agregado *over* por ventana con una parte aún dentro de su ventana» no puede darse, porque la parte más nueva es la que define `newest`.
- Una parte más nueva con `last > ack` haría que el agregado no estuviera confirmado, y entonces no se borra nada.
- La parte entrante ya pasó el filtro `last <= incident_ack → return`, así que trae un hueco nuevo de verdad. Se conserva con `max(amount)`, igual que hace el addon, que reserva su incidente local completo. Lo comprueba el test nuevo (6g, sin confirmar).

## (2) `OpenIncident`: `amount = math.max(amount, sent.amount)`
**Correcto. Con datos bien formados no tiene efecto:** la app escribe `amount = suma de las partes`, y la unión (con `max` por `at`) suma al menos eso.
- **Exceso posible:** solo si `sent.amount` es mayor que la suma de las partes, es decir, con un Data.lua dañado. Ese exceso es conservador.
- **No bloquea para siempre:** `sent` se descarta por `IncidentOver(sent)` (confirmación o ventana), que no depende de `amount`. La app solo reenvía el incidente si no está confirmado ni terminado.
- El test nuevo (`parts = {{}}`, 15g reenviados y 5g locales) da `left <= 15g`.

## Hallazgos
- **P3 (anterior al delta; el delta lo extiende al caso «mismo `at`»):** «over» se evalúa con la ventana vigente al importar. Supongamos que una parte se descarta por estar fuera de una ventana de 24 h y después se alarga la ventana a 168 h. Esa parte ya no vuelve a reservar en la app. En el addon solo reserva si es su incidente local. Es un caso muy estrecho, necesita además un fichero restaurado, y antes ya pasaba con un `at` nuevo. Basta con documentarlo como riesgo residual.
- **P3 (test):** `test_r6_p2_2` solo comprueba `<= 15g`. Añadir que con partes bien formadas el total no cambia (por ejemplo 10g + 3g = 13g) dejaría fijado que `max` no altera el caso normal. Hoy lo cubren los tests anteriores de P2-C.
