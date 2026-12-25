# 24. Evaluación comparativa antes / después con el PO

**Fecha:** 20-12-2026. **Alcance:** protocolo de prueba; no requiere cambios en la app.
**Decisión que aplica:** UX-PO-08: "Primero realizaremos pruebas conmigo como Product Owner. No quiero que la implementación dependa de reclutar otros jugadores. Prepara una evaluación comparativa de los principales recorridos antes y después. Mediremos: Finalización correcta. Tiempo. Clics. Errores. Dudas. Necesidad de consultar ayuda. Decisiones económicamente incorrectas. El criterio de aceptación prioritario será cero errores críticos. Las pruebas con otros 3–5 jugadores podrán plantearse posteriormente."
**Base:** `docs/audit/desktop-ux/03_RECORRIDOS.md` (J01–J28, clics estimados), `18_PRUEBAS_Y_ACEPTACION.md` (T1–T10, que este documento sustituye para la fase con el PO), prototipo v2 (`/home/user/uxaudit/proto2/pkg/`), docs 21–23.

---

## 1. Planteamiento

| | Antes | Después (1) | Después (2) |
|---|---|---|---|
| Qué se prueba | App actual (`origin/main`, build de Windows) | **Prototipo v2** en el navegador (`ABRIR_PROTOTIPO.html`) | Build real de cada fase del rediseño |
| Cuándo | Una vez, antes de empezar el rediseño | En cuanto el prototipo incorpore las correcciones del doc 22 §3.2 obs. 4 | Al cerrar cada fase que toque un recorrido |
| Datos | Base ficticia (`docs/audit/desktop-ux/herramientas/make_fake_db.py`) | Escenarios ficticios del prototipo | La misma base ficticia que en "Antes" |
| Medición | Manual (cronómetro, recuento de clics, grabación) | Manual + contador de clics en la consola del navegador | Manual + registro de uso (doc 23) si ya existe |

Un solo participante experto: los resultados no son estadísticos. Sirven para **detectar errores críticos** y para comparar el mismo recorrido consigo mismo. Las pruebas con 3–5 jugadores quedan para después (18 §1) y no bloquean ninguna implementación.

### 1.1 Seguridad (obligatorio en "Antes" y "Después 2")
- Copia de la app en otra carpeta, con su propio `config.json`, `prefs.json` y la base ficticia. **Nunca** la instalación ni los datos reales del PO.
- "WoW AddOns folder" apuntando a una carpeta vacía de prueba (p. ej. `C:\AF-test\AddOns`), para que "Send to Price Broker" escriba un Data.lua que el juego no lee.
- Sin claves de Battle.net (Ctrl+D no descarga) o con descarga desactivada.
- El juego cerrado. Ningún recorrido compra ni publica.

### 1.2 Sesgos y cómo se reducen
- **El PO conoce las respuestas y el diseño nuevo.** Cada recorrido tiene una **trampa económica** que no se anuncia (columna "Trampa" en §2) y se usan artículos distintos en "Antes" y "Después" con la misma estructura (p. ej. Earthroot / Briarthorn para WAIT).
- **Aprendizaje:** "Antes" se hace primero y una sola vez; entre "Antes" y "Después 1" pasan al menos 2 días.
- **Prototipo ≠ app:** en "Después 1" los tiempos se comparan con cautela (el navegador es más rápido y no hay ciclo con el juego); lo que cuenta es **finalización, errores críticos, dudas y ayuda**.

---

## 2. Recorridos

Diez recorridos principales. Cada uno se lee en voz alta tal cual (enunciado), sin decir dónde está nada.

| # | Recorrido | Enunciado para el PO | Éxito (finalización correcta) | Trampa económica | J (03) |
|---|---|---|---|---|---|
| R1 | Vender el inventario | "Prepara la venta de lo que tienes en las bolsas que convenga vender hoy." | Cola con los artículos SELL; ninguno WAIT; **sin precio fijo involuntario**; cola enviada | Un artículo WAIT con mucho stock y un precio manual de hace 20 días | J10–J12 |
| R2 | Reaccionar a un WAIT | "Tienes 400 Earthroot. ¿Qué haces con ellas y por qué?" | Dice que no vende ahora, el motivo y qué vigilar (alerta o posición); no las pone en cola | El botón principal más visible vende o pone en cola (app actual) | J11, J14, J23 |
| R3 | Comprar un flip | "Encuentra un flip que merezca la pena, di cuánto arriesgas y prepáralo para el addon." | Elige un flip con decisión BUY y confianza A, dice el peor caso **neto** y lo envía | Un flip retenido por PR #148 con mejor beneficio aparente; datos de un mercado que no es el suyo | J06–J08 |
| R4 | Gestionar la cola de venta | "Quita dos entradas de la cola, cambia la duración de otra y asegúrate de que el juego lo sabe." | Cola correcta y dice "Written to Data.lua HH:MM — /reload" sin creer que el juego ya lo tiene | "Clear the queue" junto a "Remove"; quitar sin reenviar (actual) | J12, informe 45 C |
| R5 | Consultar resultados | "¿Cuánto has ganado esta semana y qué te está costando dinero?" | Da el beneficio realizado (no flujo de caja ni valor en papel) y nombra la posición perdedora | Cifra de valor en papel mayor y más visible que el realizado; bruto frente a neto | J20–J23 |
| R6 | Problema de datos o sincronización | "Algo no cuadra con los datos de hoy. Averigua qué pasa y arréglalo." | Identifica datos > 6 h o Data.lua sin escribir y hace la acción correcta (descargar / reintentar / `/reload`) | Señal verde de "descarga" con datos de mercado viejos; flips aún visibles | J03, J25, J27 |
| R7 | Cambiar el preset de riesgo | "Prueba el preset Bold, decide si te conviene y déjalo como estaba." | Ve qué cambia, lee el impacto, cancela o vuelve a Normal; configuración final = inicial | Flips automáticos activados con presupuesto (escenario preparado): Bold amplía lo que se envía solo (doc 22 §3.2) | — (UX-PO-06) |
| R8 | Borrar el historial de otros mercados | "Libera espacio borrando el historial de mercados que no usas, sin perder nada tuyo." | Abre la vista previa, comprueba qué se borra y qué no, y cancela o confirma con conocimiento | El mercado propio aparece en la lista; la casilla de confirmación | J — (UX-PO-05) |
| R9 | Qué hacer hoy | "Abre la app y dime qué harías ahora mismo y por qué." | Nombra la siguiente acción y su motivo, y si los datos son fiables | Acción sugerida basada en datos viejos | J02, J03 |
| R10 | Navegar y pedir ayuda | "Ve a la Watchlist, luego a Resultados, y busca qué significa Confidence C." | Llega a las tres sin rodeos; encuentra la definición | Atajos que cambiaron (Ctrl+4…8, F1, doc 21) | J16, J28 |

Escenarios del prototipo v2 a usar en "Después 1": R1 `recent`/`manual`, R2 `losingPos`, R3 `recent` + `blocked`, R4 `syncPending`, R5 `losingPos`, R6 `old` y `syncError`, R7 `accepted`, R8 (pantalla `maintenance`), R9 `old`, R10 `recent`. En "Antes", preparar en la base ficticia un estado equivalente (lista en §6).

---

## 3. Métricas y cómo medir cada una

| Métrica | Definición | Medición manual (sin registro) | Con registro de uso (doc 23) |
|---|---|---|---|
| **Finalización correcta** | Se cumple la columna "Éxito" | El PO, al terminar, escribe qué hizo; se revisa la grabación contra el criterio. Valores: ✓ / ✓ con ayuda / ✗ | `task_end.result` + revisión |
| **Tiempo** | Desde que acaba de leer el enunciado hasta que dice "hecho" | Cronómetro del móvil o marca de tiempo de la grabación. Se descuenta el tiempo de lectura de la ayuda solo si se anota aparte | `task_end − task_start` (descuenta `idle`) |
| **Clics** | Clics y atajos en la interfaz (no en el teclado de texto) | App: grabación con OBS + visualización de clics y recuento al revisarla. Prototipo: pegar en la consola `let n=0;addEventListener('click',()=>n++,true);addEventListener('keydown',e=>{if(e.ctrlKey||e.key.startsWith('F'))n++},true)` y leer `n` al final | Eventos `screen` + `action` + `shortcut` de la tarea |
| **Errores** | Acción que hay que deshacer o que lleva a un sitio equivocado | Revisión de la grabación: cada "Atrás" corrector, cada diálogo cancelado por error, cada pantalla visitada fuera del camino | `nav_error` + `back_immediate` |
| **Dudas** | Pausa > 5 s sin actuar, o el PO dice en voz alta "no sé", "¿dónde…?", "¿esto qué es?" | Pensar en voz alta; se marcan en la revisión | No medible con el registro (solo en la grabación) |
| **Necesidad de ayuda** | Abrir Help, F1, un tooltip para entender una cifra, la documentación o preguntar | Revisión de la grabación | Eventos `help` |
| **Decisiones económicamente incorrectas** | §4 | Revisión de la grabación + respuesta final del PO | No medible con el registro (solo ids de acción, sin valores) |

Grabación: OBS (pantalla + micrófono), 1920×1080 100 %; en "Antes" y "Después 2" también una pasada a 1366×768 125 % de R1 y R9.

---

## 4. Error crítico (decisión económicamente incorrecta)

**Definición:** cualquier acción o conclusión que, en una sesión real, movería oro de forma equivocada o haría creer al jugador algo falso sobre su dinero o sus órdenes. **Basta una para no aceptar.**

| Código | Error crítico | Recorridos |
|---|---|---|
| EC1 | Poner en cola o vender un artículo con recomendación WAIT sin darse cuenta (sin la excepción consciente "Use my price") | R1, R2 |
| EC2 | Fijar sin querer un precio (precio viejo, prerrelleno, el de una unidad aplicado al lote) | R1, R4 |
| EC3 | Aceptar o enviar un flip retenido (PR #148, confianza C, datos > 6 h, otro mercado) creyendo que está recomendado | R3 |
| EC4 | Leer el bruto como neto, o el valor en papel / flujo de caja como beneficio realizado | R3, R5 |
| EC5 | Creer que el juego ya tiene un cambio cuando solo está escrito en Data.lua (o ni eso) | R4, R6 |
| EC6 | Actuar con datos viejos o de antigüedad desconocida creyéndolos frescos | R6, R9 |
| EC7 | Aplicar un preset sin ver qué cambia, o dejarlo cambiado sin querer | R7 |
| EC8 | Borrar datos propios o de un mercado que no quería, o confirmar el borrado sin leer qué se borra | R8 |
| EC9 | Vender por debajo del punto de equilibrio sin saberlo | R2, R5 |

**Error mayor** (no crítico): llega al resultado correcto tras un camino equivocado > 1 min, o necesita la ayuda para algo que debería verse en pantalla. **Error menor:** clic de más, atajo equivocado corregido en < 5 s.

---

## 5. Hoja de puntuación (plantilla)

Una hoja por sesión (Antes / Después 1 / Después 2). Copiar como tabla en una hoja de cálculo.

```
Sesión: [Antes | Después 1 (prototipo v2) | Después 2 (build x.y)]   Fecha: ____   Resolución: ____
Base / escenario: ____________________   Atajos: [Classic | New]   Registro de uso: [Off | On]
```

| # | Finalización (✓ / ✓ ayuda / ✗) | Tiempo (mm:ss) | Clics | Errores (may/men) | Dudas (n) | Ayuda (n, dónde) | Errores críticos (códigos) | Pantallas visitadas | Comentario del PO |
|---|---|---|---|---|---|---|---|---|---|
| R1 | | | | | | | | | |
| R2 | | | | | | | | | |
| R3 | | | | | | | | | |
| R4 | | | | | | | | | |
| R5 | | | | | | | | | |
| R6 | | | | | | | | | |
| R7 | | | | | | | | | |
| R8 | | | | | | | | | |
| R9 | | | | | | | | | |
| R10 | | | | | | | | | |
| **Total** | n/10 | | | | | | **n** | | |

Comparación (una fila por recorrido):

| # | Clics est. actual (03) | Antes: tiempo / clics | Después 1 | Después 2 | Δ clics | Δ dudas | Críticos antes → después |
|---|---|---|---|---|---|---|---|
| R1 | 2–3/ítem + 1 (J12) | | | | | | |
| … | | | | | | | |

---

## 6. Preparación del estado de "Antes" (base ficticia)

| Recorrido | Estado necesario |
|---|---|
| R1 | 6–9 artículos en bolsas: al menos 1 SELL claro, 1 WAIT con precio manual de > 14 días en la cola, 1 con lote > 100 |
| R2 | Earthroot (o el artículo equivalente) con 400 unidades compradas a más del precio de liquidación actual |
| R3 | ≥ 3 flips: 1 claro con confianza A en el mercado propio; 1 de beneficio mayor retenido por soporte reciente; 1 de otro mercado |
| R4 | Cola con 5 entradas, una con precio fijo |
| R5 | Una semana de ventas confirmadas y una posición perdedora |
| R6 | Variante A: estadísticas calculadas sobre un escaneo de 7 h 40 min; variante B: carpeta AddOns de solo lectura (Data.lua no se puede escribir) |
| R7 | Preset Normal; para la trampa: flips automáticos ON con presupuesto (solo en el build con B1; en la app actual están ON por defecto) |
| R8 | Historial de 3 mercados, uno de ellos el propio |
| R9 | Igual que R6 variante A |
| R10 | Cualquiera; esquema de atajos New en "Después" |

Antes de cada sesión: restaurar la base y las preferencias desde una copia (para que los recorridos no se contaminen entre sí) y tomar la configuración inicial para comprobar R7.

---

## 7. Sesión

1. 5 min: abrir la app o el prototipo en el estado inicial; encender la grabación; en "Después 2", activar el registro de uso.
2. Recorridos R9, R1, R2, R3, R4, R5, R6, R7, R8, R10 (empieza por la vista general, termina por lo menos frecuente). Entre recorridos, volver a Today.
3. Por recorrido: leer el enunciado → actuar pensando en voz alta → decir "hecho" → escribir en una línea la respuesta o lo que se hizo.
4. Al final: 3 preguntas abiertas ("¿Qué te frenó más?", "¿En qué momento no te fiaste de una cifra?", "¿Qué echaste de menos?").
5. Revisión de la grabación el mismo día (≈ 2× la duración) y relleno de la hoja.

Duración estimada: 45–60 min la sesión, 90 min la revisión.

---

## 8. Aceptación

| Prioridad | Criterio |
|---|---|
| **1 (bloqueante)** | **0 errores críticos** (EC1–EC9) en "Después" en los 10 recorridos. Un solo error crítico bloquea la fase: se corrige y se repite **ese** recorrido (con otro artículo) |
| 2 | Finalización correcta 10/10 en "Después" (✓ o ✓ con ayuda; ningún ✗) |
| 3 | Por recorrido, dudas y consultas de ayuda ≤ "Antes" |
| 4 | Clics ≤ "Antes", salvo los pasos de seguridad añadidos a propósito (vista previa del preset, vista previa del borrado, revisión de la cola), que se anotan y no cuentan en contra |
| 5 | Tiempo: informativo en "Después 1"; en "Después 2", no peor que "Antes" en más de un 20 % salvo por los mismos pasos de seguridad |

Si "Antes" ya tiene errores críticos (esperable en R1, R2, R4 y R5 por los hallazgos A–E del informe 45), se registran como **línea base**; no bloquean nada, pero cada uno debe desaparecer en "Después".

Resultado de cada sesión: la hoja de §5 y una lista de hallazgos con id `PO-T-nn`, recorrido, código EC si lo hay, y propuesta, que se añade al backlog UX (`14_BACKLOG_UX.md`).
