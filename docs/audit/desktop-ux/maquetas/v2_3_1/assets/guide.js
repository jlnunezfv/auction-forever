/* Landing + guía de navegación (español). La interfaz del producto está en inglés. */
(function (root) {
"use strict";
const UI = root.AFUI;
UI.landing = () => `<div class="doc">
<h1>Auction Forever · prototipo UX v2.3.1</h1>
<p><b>Todos los datos son ficticios.</b> Es un prototipo de diseño, no la aplicación. Funciona sin red y sin instalar nada. La v2.2 y la v2.3 se conservan aparte para comparar.</p>
<p><b>Novedades de la v2.3.1</b> (5 correcciones del 21-12, ver <code>CAMBIOS_V2_3_1.md</code>): en ventanas de menos de 1440 px lógicos, <b>Sell opportunities</b> va justo después de Breakdown (mismo orden visual, de teclado y de lectura); el formulario <b>Change limit</b> conserva lo que escribes durante los renderizados, empieza en el límite real (0 si es 0), muestra antes/después y rechaza vacío, negativos y más precisión que 1c sin redondear; con la sincronización pendiente o fallida Today <b>pospone</b> las recomendaciones de publicar (la cola sigue accesible como información), seis etapas de sincronización y contador real de cambios; recargar el navegador durante la escritura la reanuda sin duplicar; el detalle de compra aparece dentro del área visible y Esc devuelve fila, foco y desplazamiento; el riesgo principal es siempre accionable (los depósitos perdidos pasan a Breakdown y Results).</p>
<p><b>Base v2.3</b> (petición del PO del 21-12, ver <code>CAMBIOS_V2_3.md</code>): Today muestra sin desplazamiento el estado de sincronización, el riesgo prioritario y la siguiente acción segura; aceptar un flip o añadir a la Sell queue <b>cambia de verdad</b> la lista (una sola entrada, persiste al navegar) y recorre las etapas guardado → escrito → /reload → cargado (solo con recibo); Retry y ensayo de fallo; teclado completo (Tab, flechas, Enter, foco visible), Ctrl+K con Enter, Esc vuelve al origen; un único componente LOCKED; instalación y límite como decisiones separadas; WAIT de Earthroot en todas las vistas; Positions/FIFO como demostración; Maintenance con conservar, archivar, restaurar y eliminar; botones sin efecto marcados <b>SIM</b>.</p>
<p><b>Acciones simuladas</b>: aceptar, añadir a la cola, escribir Data.lua, el recibo del addon, Retry, elegir instalación y cambiar el límite solo cambian el estado del prototipo en esta pestaña (se reinicia al cambiar de escenario). Los botones con borde discontinuo y la marca <b>SIM</b> no hacen nada real.</p>
<a class="big" data-nav="today">Empezar en Today ›</a><a class="big" data-nav="guide" style="background:#2a2f39;color:#fff">Guía y guion de 10 minutos</a>
<h2>Disponibilidad de lo que se ve</h2>
<table><tr><th>Etiqueta</th><th>Significado</th></tr>
<tr><td><span class="avail av-app">Available in 2.0.619</span></td><td>Existe en la versión instalable verificada (main beec461), aunque con otro diseño.</td></tr>
<tr><td><span class="avail av-b2a">Proposed in B2a (#165, not merged)</span></td><td>Contadores de intención, gasto automático por periodo, instalación autorizada, auditoría. Diseñado y revisado, sin merge.</td></tr>
<tr><td><span class="avail av-b2b">Depends on B2b (not built)</span></td><td>Exposición abierta y desbloqueo de flips automáticos.</td></tr>
<tr><td><span class="avail av-fifo">Depends on FIFO fix ECO-04 (demonstration)</span></td><td>Positions, equilibrio por lotes y resultados por posición (informe 46).</td></tr>
<tr><td><span class="avail av-ux">Proposed UX (prototype only)</span></td><td>Solo diseño: menús por tareas, Today nuevo, Ctrl+K, restaurar desde el archivo…</td></tr></table>
</div>`;
UI.guide = () => `<div class="doc">
<h1>Guía de navegación v2.3.1 (GUIA)</h1>
<p>Esta guía está también en <code>GUIA.md</code>, dentro del ZIP.</p>
<h2>1. Abrir</h2>
<p>Descomprimir el ZIP y hacer doble clic en <b>ABRIR_PROTOTIPO.html</b> (o en <code>prototipo.html</code>). Cualquier navegador moderno sirve (Edge, Chrome, Firefox). No usa red, CDN ni fuentes externas.</p>
<h2>2. Controles del panel izquierdo</h2>
<table><tr><th>Control</th><th>Qué hace</th></tr>
<tr><td>Scenario</td><td>16 escenarios sobre el mismo conjunto de datos. Cada uno modifica las entradas (precios, antigüedad, compras, ventas) y la app lo recalcula todo.</td></tr>
<tr><td>Resolution + Windows scale</td><td>Tamaño lógico de la ventana maximizada = resolución ÷ escala − barra de tareas (48 px). Ejemplo: 1920×1080 a 125 % → 1536×816. <b>Simulación en navegador</b>.</td></tr>
<tr><td>Fit / 1:1</td><td>Fit encoge la ventana para que quepa; 1:1 la muestra a tamaño lógico real (con barras de desplazamiento).</td></tr>
<tr><td>Theme</td><td>Oscuro / claro (tokens del sistema visual, doc 10).</td></tr>
<tr><td>Compare with current</td><td>Muestra al lado una <b>captura HISTÓRICA</b> de main e010d83 (19-12, antes de la fase 1). <b>No es la base verificada 2.0.619 (beec461)</b>: desde entonces cambiaron Shopping list, Sell queue y la sincronización. Sirve para ver el cambio de diseño, no el estado actual.</td></tr>
<tr><td>Developer tools</td><td>Muestra u oculta Lab en la barra lateral (UX-PO-04).</td></tr></table>
<h2>3. Guion de prueba de 10 minutos (también en GUION_PRUEBA_10MIN.md)</h2>
<ol>
<li><b>Today a 1366×768 al 150 %</b> (panel izquierdo: Resolution 1366×768, scale 150 %). Sin desplazar: Sync, Top risk y Next safe action; tres cifras (REALISED, CASH FLOW, AT COST) y el desglose cerrado.</li>
<li>Escenario <b>Sync error</b>: la siguiente acción es «Recover: write Data.lua again». Pulsa Retry: guardado → escrito, pendiente de /reload. Escenario <b>Old data</b>: la siguiente acción es «Update market data».</li>
<li>Escenario <b>Recent data</b>. Barra «Flips» → fila Arthas' Tears → «Accept → Shopping list» (pulsa dos veces). Ve a Today y vuelve a Shopping list: una sola fila (NEW), «To buy» sube en 1 y «Max cost of this list» cambia. Etapas: Saved → Written → Type /reload. «Simulate: addon receipt arrives» pasa a Loaded (receipt).</li>
<li>En Shopping list pulsa «Rehearse: next write fails», acepta Stranglekelp en Flips y vuelve a Today: aparece la recuperación; Retry la resuelve.</li>
<li>Today → «Queue» en Khadgar's Whisker → Sell queue: una entrada NEW; ya no aparece en oportunidades de venta.</li>
<li>Escenario <b>Partial buys</b> → Shopping list: «140 of 220 bought · 80 left». A 1280×720 y 1366×768: Wild Steelbloom dice «60 bought before» en la propia fila. Enter sobre la fila abre el detalle; Esc lo cierra.</li>
<li>Shopping list, tarjeta «Automatic purchases»: «Choose installation…» → Confirm: el límite sigue en 0g. «Change limit…» → prueba Cancel, ✕ y Esc (no guardan), luego Confirm con 20: cambia y hay una entrada de auditoría SIMULATED. LOCKED sigue igual.</li>
<li>Ctrl+K, escribe «earthroot», Enter: ficha con WAIT. Barra «Sell queue»: WAIT. Escenario <b>Invalidated resale targets</b>: «WAIT · checking live market…», sin precio.</li>
<li>Flips: lente «All», elige una fila, baja la lista, ve a Shopping list y pulsa <b>Esc</b>: vuelves a Flips con la misma lente, fila y posición.</li>
<li>Teclado: Tab hasta el menú lateral, flechas arriba/abajo, Enter. Data › Maintenance: conservar / archivar / restaurar / eliminar y retención 0 o 3 días. Sell › Positions: aviso de demostración.</li>
</ol>
<h2>4. Escenarios</h2>
<table>${root.AF.SCENARIOS.map(s => `<tr><td><b>${s[1]}</b></td><td>${s[2]}</td></tr>`).join("")}</table>
<h2>5. Qué no es</h2>
<ul><li>No es la app ni código de producción; no se ha probado en Windows con PySide6.</li><li>Las cifras son ficticias pero coherentes entre sí: el modelo está en <code>assets/data.js</code> y se comprueba con <code>node check.js</code>.</li><li>La probabilidad de Poisson y la precisión de la app son simulaciones del prototipo, no el modelo de producción. El tamaño de texto se simula con zoom.</li></ul>
</div>`;
})(typeof window !== "undefined" ? window : globalThis);
