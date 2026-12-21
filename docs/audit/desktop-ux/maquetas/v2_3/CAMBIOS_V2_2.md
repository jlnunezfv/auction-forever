# Prototipo UX v2.2: cambios respecto a la v2.1

**Fecha:** 20-12-2026. **Alcance:** solo diseño (HTML/JS, datos ficticios); no cambia la app ni la estructura de menús (no autorizada todavía). Refleja los **cambios funcionales aprobados y ya en producción** (fase 1, main `beec461`, app 2.0.619, Price Broker 2.13.0) y los de **B2a** (Draft PR #165, sin fusionar).

| Pantalla | Cambio | Origen |
|---|---|---|
| Buy › Shopping list | "Automatic flips: **LOCKED**" en vez de "Off": ningún ajuste, configuración importada ni Data.lua los activa; solo una decisión del PO tras B2a + B2b | #159 (producción) |
| Buy › Shopping list | Nuevo bloque **Automatic spending** con los tres conceptos separados: límite de la exportación, gasto del periodo (24 h móvil, por cuenta + región, nunca se reinicia), exposición abierta (B2b); instalación autorizada; pausas (bajada de oro, conflicto, dos instalaciones); frase de lo que **no** está garantizado | B2a Q4-Q6, 3.ª revisión P1-C |
| Buy › Shopping list | Banner "Budget per export" renombrado **Export limit** y aclarado que no es el gasto del periodo | B2a Q4 |
| Buy › Shopping list | Columna **Bought before** (compras del mismo objeto en los 30 días antes de añadir la entrada; quitar y volver a añadir = intención nueva) | B2a Q1 |
| States & dialogs (nueva) | **Confirm: more automatic buying (before / after)**: confirmación específica con antes y después cuando aumenta la capacidad de compra, con registro en la auditoría | B2a Q7 |
| Data › Maintenance | Tarjeta **Archive of raw downloads** (3 días, se mueven, nunca se borran; resultado del último archivado; Verify / Restore) | #160/#162 (producción) |
| Data › Maintenance | Tarjeta **Storage** marcada "proposal UX-046, not built" | Backlog UX-046 |
| Barra lateral | Price Broker 2.13.0 | producción |

Comprobaciones: `node check.js` → **19.304 comprobaciones, 0 fallos**, 16 escenarios × 52 pantallas. `tools/layout_check.js --quick` → 0 fallos (1366×768 a 100/125/150 % y 1280×720), letra mínima 10 px.
