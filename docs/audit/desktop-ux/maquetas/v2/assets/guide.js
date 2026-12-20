/* Landing + guía de navegación (español). La interfaz del producto está en inglés. */
(function (root) {
"use strict";
const UI = root.AFUI;
UI.landing = () => `<div class="doc">
<h1>Auction Forever · prototipo UX v2</h1>
<p><b>Todos los datos son ficticios.</b> Es un prototipo de diseño, no la aplicación: muestra jerarquía, textos, estados y cifras, no el píxel final de Qt. Funciona sin red y sin instalar nada.</p>
<p>Novedad de la v2: <b>un único conjunto de datos</b> (<code>assets/data.js</code>) del que salen <b>todas</b> las cifras de todas las pantallas. Ninguna cifra está escrita a mano, y <code>node check.js</code> comprueba que cuadran.</p>
<a class="big" data-nav="today">Empezar en Today ›</a><a class="big" data-nav="guide" style="background:#2a2f39;color:#fff">Guía de navegación</a>
<h2>Cómo se usa en 30 segundos</h2>
<ul>
<li><b>Columna izquierda</b>: todas las pantallas, agrupadas como la arquitectura objetivo (Today, Sell, Buy, Craft, Results, Market, Data, Settings, Help, Lab) más «States &amp; dialogs» y «Current app» (capturas reales).</li>
<li><b>Scenario</b>: cambia el estado de los datos (datos viejos, error de sincronización, compras parciales…). Todas las pantallas se recalculan.</li>
<li><b>Resolution / Windows scale</b>: simula 1366×768, 1920×1080, 2560×1440 y 3840×2160 a 100 %, 125 % y 150 %. Es una <b>SIMULACIÓN EN NAVEGADOR</b>, no una prueba de PySide6 en Windows.</li>
<li><b>Compare with current</b>: pone al lado la captura de la app actual equivalente.</li>
<li>Dentro de la ventana se puede hacer clic: barra lateral, pestañas, filas (abren el panel de detalle), botones. Atajos: Ctrl+1…8, F1, Ctrl+K, Esc.</li>
</ul></div>`;
UI.guide = () => `<div class="doc">
<h1>Guía de navegación (GUIA)</h1>
<p>Esta guía está también en <code>GUIA.md</code>, dentro del ZIP.</p>
<h2>1. Abrir</h2>
<p>Descomprimir el ZIP y hacer doble clic en <b>ABRIR_PROTOTIPO.html</b> (o en <code>prototipo.html</code>). Cualquier navegador moderno sirve (Edge, Chrome, Firefox). No usa red, CDN ni fuentes externas.</p>
<h2>2. Controles del panel izquierdo</h2>
<table><tr><th>Control</th><th>Qué hace</th></tr>
<tr><td>Scenario</td><td>15 escenarios sobre el mismo conjunto de datos. Cada uno modifica las entradas (precios, antigüedad, compras, ventas) y la app lo recalcula todo.</td></tr>
<tr><td>Resolution + Windows scale</td><td>Tamaño lógico de la ventana maximizada = resolución ÷ escala − barra de tareas (48 px). Ejemplo: 1920×1080 a 125 % → 1536×816. <b>Simulación en navegador</b>.</td></tr>
<tr><td>Fit / 1:1</td><td>Fit encoge la ventana para que quepa; 1:1 la muestra a tamaño lógico real (con barras de desplazamiento).</td></tr>
<tr><td>Theme</td><td>Oscuro / claro (tokens del sistema visual, doc 10).</td></tr>
<tr><td>Compare with current</td><td>Muestra la captura de la app actual (main e010d83) al lado.</td></tr>
<tr><td>Developer tools</td><td>Muestra u oculta Lab en la barra lateral (UX-PO-04).</td></tr></table>
<h2>3. Recorrido recomendado (10 min)</h2>
<ol>
<li><a data-nav="today">Today</a>: 1 situación económica · 2 acciones prioritarias · 3 riesgos · 4 compra (solo resumen) · 5 venta · 6 inversiones · 7 sincronización. Mageweave muestra bruto, comisión y neto.</li>
<li><a data-nav="flips">Flips</a>: probabilidad calculada por artículo (panel derecho con la fórmula y sus entradas). Cambiar a «Held back» y «Excluded by you».</li>
<li><a data-nav="positions">Positions</a>: elegir Earthroot; el panel concilia coste, recuperado, pendiente, equilibrio y liquidación.</li>
<li><a data-nav="queue">Sell queue</a>: WAIT deja la caja de precio vacía; las entradas solo se consumen con publicaciones hechas desde ellas.</li>
<li><a data-nav="item">Ficha de Earthroot</a>: WAIT sin acción principal de venta. Cambiar a Khadgar's Whisker para ver SELL.</li>
<li><a data-nav="preset_diff">Cambio de preset</a>, <a data-nav="maintenance_preview">Delete other markets</a>, <a data-nav="shortcuts">Shortcuts</a>, <a data-nav="lab_gate">Lab gate</a>.</li>
<li>Cambiar el escenario a «Invalidated resale targets», «Partial buys», «Old data»… y volver a Today.</li>
</ol>
<h2>4. Escenarios</h2>
<table>${root.AF.SCENARIOS.map(s => `<tr><td><b>${s[1]}</b></td><td>${s[2]}</td></tr>`).join("")}</table>
<h2>5. Qué no es</h2>
<ul><li>No es la app ni código de producción; no se ha probado en Windows con PySide6.</li><li>Las cifras son ficticias pero coherentes entre sí: el modelo está en <code>assets/data.js</code> y se comprueba con <code>node check.js</code>.</li><li>Las pestañas Vendor y Between auction houses de Flips no tienen datos en este prototipo.</li></ul>
</div>`;
})(typeof window !== "undefined" ? window : globalThis);
