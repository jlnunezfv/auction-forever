# Guía de navegación · Auction Forever · prototipo UX v2

**Todos los datos son ficticios.** Esto es un prototipo de diseño: muestra jerarquía, textos, estados y cifras, no el píxel final de la app Qt. No es código de producción y no se ha probado en Windows con PySide6.

## 1. Abrir

1. Descomprimir `prototipo_v2.zip` en cualquier carpeta.
2. Doble clic en **`ABRIR_PROTOTIPO.html`** (o en `index.html` o `prototipo.html`).
3. Funciona sin conexión en cualquier navegador moderno (Edge, Chrome, Firefox). No usa red, CDN ni fuentes externas: solo las fuentes del sistema.

La primera pantalla es la portada. «Guía de navegación (ES)», en la columna izquierda, abre esta misma guía dentro del prototipo.

## 2. Controles de la columna izquierda

| Control | Qué hace |
|---|---|
| Lista de pantallas | 49 pantallas agrupadas según la arquitectura objetivo (Today, Sell, Buy, Craft, Results, Market, Data, Settings, Help, Lab), más «States & dialogs» y «Current app» (capturas reales de main `e010d83`) |
| **Scenario** | 15 escenarios sobre el mismo conjunto de datos. Cada uno cambia las entradas (precios, antigüedad, compras, ventas…) y **todas** las pantallas se recalculan |
| **Resolution · Windows scale** | 1366×768, 1920×1080, 2560×1440 y 3840×2160, a 100 %, 125 % o 150 %. Ventana lógica = resolución ÷ escala − barra de tareas (48 px). Ejemplo: 1920×1080 a 125 % → 1536×816. Es una **SIMULACIÓN EN NAVEGADOR**, no una prueba de PySide6 en Windows, y así se indica en cada pantalla |
| Fit / 1:1 | Fit encoge la ventana para que quepa; 1:1 la muestra a su tamaño lógico (con barras de desplazamiento) |
| Dark / Light | Tema oscuro o claro (tokens del doc 10) |
| Compare with current | Pone al lado la captura de la pantalla equivalente de la app actual |
| Developer tools | Muestra u oculta **Lab** en la barra lateral (UX-PO-04) |

Dentro de la ventana se puede hacer clic: barra lateral, pestañas, filas (abren el panel de detalle a la derecha), filtros de Flips, presets, botones. Atajos (esquema nuevo): Ctrl+1…8 destinos, **F1** ayuda de la página, **Ctrl+K** paleta, Alt+← atrás, Esc cierra diálogos. En Help › Shortcuts se cambia a los atajos clásicos.

Se puede enlazar una pantalla: `prototipo.html#s=positions&sc=losingPos&r=1920x1080&z=125`. Con `?bare=1` se oculta la columna izquierda.

## 3. Recorrido recomendado (10 minutos)

1. **Today**: 1 situación económica · 2 acciones prioritarias · 3 riesgos · 4 compra (solo resumen, Flips no se duplica) · 5 venta · 6 inversiones · 7 sincronización. La acción de Mageweave muestra bruto 2g 36s 00c, comisión 5 % −11s 80c y neto 2g 24s 20c.
2. **Buy › Flips**: la probabilidad se calcula por artículo; el panel derecho enseña las entradas y la fórmula. Cambiar a «Held back» (sin ganancia) y «Excluded by you» (motivo, fecha, Re-enable).
3. **Sell › Positions**: seleccionar Earthroot. El panel concilia coste, depósitos perdidos, recuperado, pendiente, equilibrio y liquidación.
4. **Sell › Sell queue**: con WAIT la caja de precio queda vacía; abajo, qué publicaciones consumen cada entrada y cuáles no.
5. **Market › ficha de Earthroot**: WAIT sin acción principal de venta. Cambiar a Khadgar's Whisker para ver SELL.
6. **Settings › Essentials**: elegir Careful → diferencias y efecto antes de guardar.
7. **Data › Maintenance**: «Delete history of other markets…» con vista previa completa.
8. **Help › Shortcuts** y **Lab gate**.
9. Cambiar el escenario a «Invalidated resale targets», «Partial buys», «Old data»… y volver a Today.

## 4. Escenarios

| Escenario | Qué cambia | Dónde mirar |
|---|---|---|
| Recent data | Estado por defecto: datos de hace 8 min | Today |
| Old data | Datos de hace 7 h 40 min: valores atenuados, ningún flip ofrecido | Flips, Today |
| Unknown data age | La descarga no tiene hora: sin probabilidades ni flips | Flips, Positions |
| Sync pending | 3 cambios escritos en Data.lua 14:07: falta /reload | Today, Sell queue, Addon sync |
| Sync error | Data.lua no se pudo escribir | Today, Addon sync |
| Empty inventory | Nada en bolsas, subastas ni cola | Today, Inventory |
| Large inventory | 1.200+ filas en 6 personajes y 40 posiciones más | Inventory, Positions |
| Profitable positions | Precios recuperados: liquidación por encima del equilibrio | Positions |
| Losing positions | Precios más bajos: liquidación por debajo del equilibrio | Positions |
| Blocked recommendations | Todos los flips retenidos; varias decisiones WAIT | Flips › Held back |
| Invalidated resale targets | Arthas' Tears y Earthroot: «Checking live market…», sin precio provisional | Sell queue, Positions, Today |
| Manual entries | Más entradas manuales; precios manuales de 72 h y 16 días | Shopping list, Sell queue |
| Accepted opportunities | Arthas' Tears y Stranglekelp aceptados desde Flips | Shopping list, Flips |
| Partial buys | Flip aceptado: 140 de 220 comprados; nuevo lote en la posición | Positions, Shopping list › Purchases |
| Partial sales | Entrada de cola parcialmente publicada; ventas sin confirmar | Sell queue, Positions |

## 5. Las cifras

- Todas salen de `assets/data.js`: un único conjunto de datos ficticio (artículos, ventas de 24 h, anuncios de otros, lotes, publicaciones, cola, lista de compra) y el modelo que deriva cada número. Ningún total está escrito a mano.
- `node check.js` (Node 18 o superior) recalcula y comprueba más de 8.000 relaciones en los 15 escenarios y las 49 pantallas: bruto y neto tras la comisión, equilibrio, posiciones = suma de lotes, realizado solo con ventas confirmadas, conciliación de la liquidación, compras y ventas parciales, consumo de la cola, probabilidades recalculadas desde sus entradas, «WAIT nunca junto a una acción principal de venta». Termina con código 1 si algo no cuadra.
- Fórmulas: Help › Formulas & methodology (con ejemplos de los propios datos).

## 6. Qué no es

- No es la app ni un diseño píxel a píxel; las fuentes y los tamaños se aproximan a Segoe UI.
- No se ha probado en Windows con PySide6: el selector de resolución y escala es una simulación en navegador.
- El modelo de probabilidad es deliberadamente sencillo y está explicado; no es el modelo de producción.
- Las pestañas Vendor y Between auction houses de Flips no tienen datos.
