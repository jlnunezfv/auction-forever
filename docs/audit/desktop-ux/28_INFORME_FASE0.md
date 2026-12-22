# Nueva UX · Informe de cierre de la fase 0 (22-12-2026)

Todo en PR **borrador**. Nada fusionado, publicado ni instalado. No se han tocado tus datos, tu configuración ni tus SavedVariables. El bloqueo de flips automáticos sigue intacto.

## 1. PR y SHA

| Id | PR | Rama | SHA | Revisiones independientes |
|---|---|---|---|---|
| N-00 Capturas Windows bajo demanda | #170 | claude/ux-n00-captures | cd2cdd8 | 2 · APPROVE |
| N-01 Tabla de rutas + inventario | #166 | claude/ux-n01-nav | 76958e4 | 2 · APPROVE |
| N-02 Tokens de diseño | #167 | claude/ux-n02-tokens | daee36f | 1 · APPROVE WITH REMARKS (P3 aplicados) |
| N-03 Componentes `gui/ui` | #169 (sobre #167) | claude/ux-n03-components | a9fcfef | 2 · APPROVE WITH REMARKS (P2 de la 2.ª corregidos) |
| N-04 Refresco seguro | #172 (sobre #169) | claude/ux-n04-refresh | 8eefffd | 3 · APPROVE WITH REMARKS |
| N-05 ⚠ Modo `--preview` | #171 | claude/ux-n05-preview | 25facb7 | 3 + económica · APPROVE |
| N-06 ⚠ Exportación como servicio | #168 | claude/ux-n06-export | e2376ed | 2 + económica · APPROVE |
| Integración | #173 | claude/ux-phase0-integration | b04d36c | — |

Revisiones: `/mnt/project-files/desktop-ux-audit/fase0/revisiones/`.

## 2. Pruebas

- Integración en Linux (Python 3.13): 2130 correctas, 4 omitidas.
- **Integración en Windows real** (ejecución 51051824523): **2134 correctas, 0 fallos**. La 1.ª ejecución encontró 2 fallos solo en Windows en `--preview` (carpeta personal y `..` tras un enlace). Se corrigieron en el código, no solo en la prueba.
- CI `test` verde en todos los PR.
- **N-06:** la referencia de comportamiento (25 casos: Data.lua byte a byte, estados, revisiones, errores y efectos secundarios) se grabó **sobre el código sin cambiar** y pasa igual antes y después de la extracción, también en Windows.
  - 27 mutaciones del código nuevo: todas detectadas, salvo 3 sin efecto en Data.lua.
  - La revisión económica comparó 42 escenarios contra `main`: **sin ninguna diferencia**.
- **N-05:** 27 familias de escritura inventariadas; las 27 están bloqueadas y probadas.
  - La revisión económica no encontró ninguna diferencia en uso normal.
  - En preview hace falta crear a mano el archivo `AF-PREVIEW-COPY.txt` en la copia.

## 3. Capturas de referencia (Windows, app clásica, datos ficticios)

Resumen en `BASELINE_WINDOWS_N00.md` (en esta carpeta). El artefacto de GitHub se borra en menos de 24 h.

- La ventana clásica no puede bajar de unos **1340×909**, así que **solo cabe en 1 de los 9 tamaños** (1920×1080 al 100 %). En 853×432 solo se ve el 62 %×43 %.
- Diálogos que caben: de 6/42 a 14/42 según el tamaño.
- Cambio de página: 42–54 ms de mediana. Arranque: 5–11 s.

Esto confirma la condición 1 del asesor. En la fase 1, N-13 ya hace que la **nueva** interfaz quepa en los 9 tamaños.

## 4. Riesgos residuales

- Nada de la interfaz se ha probado aún con tus resoluciones reales. Eso necesita tu autorización (D-07).
- En `--preview`, si se crea el archivo marcador dentro de la instalación real, el aviso es la única protección (documentado).
- N-04 encontró un fallo **anterior** a este trabajo, que no se ha corregido: «Add selected to the buy list» durante la recarga tras cambiar de mercado puede añadir las selecciones del mercado anterior. Escribe en la lista de compra, así que queda **fuera de la UX** y necesita un PR económico aparte con tu decisión.
- El artefacto `ui-captures` lo borra `clean-artifacts.yml` en menos de 24 h. Propuesta opcional: una regla para conservar los 2 últimos. Cambia otro workflow, así que no se ha aplicado.

## 5. Esfuerzo

- **Real:** unas 6,5 h de reloj (06:10–12:50 UTC), con agentes en paralelo. Incluye 7 PR, 15 revisiones (2 económicas) y 2 ejecuciones Windows (≈ 2 × 35 min de CI facturables).
- **Estimado en el plan:** 9–13 días.

## 6. Estimación revisada

- **Fase 1** (N-10, N-11, N-12, N-13): ya implementada en borrador (#174–#177). Faltan su revisión, la demostración y el guion de 15 minutos: unas 3–5 h.
- **Fases 2–5:** el ritmo real es varias veces más rápido que el del plan. Aun así, mantengo el orden del plan; lo que limita el ritmo son tus revisiones y las pruebas en tu PC, no el desarrollo.
- Estimo las fases 2–5 en 4–8 días de trabajo, más tus sesiones de aceptación.
