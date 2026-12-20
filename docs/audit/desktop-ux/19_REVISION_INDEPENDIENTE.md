# 19. Revisión independiente (revisor F)

**Fecha:** 20-12-2026. **Revisor:** F, revisor sénior de producto y UX que no participó en la auditoría.
**Alcance:** docs 01–18, especialistas A–E, capturas actuales, prototipo y maquetas PNG, e
[informe 45](../45_INTEGRIDAD_DECISIONES/45_INTEGRIDAD_DECISIONES_ECONOMICAS.md) §16 (decisiones
del PO; la fase 1 ya está en los PR borrador #150–#155).
**Método:** lectura crítica, comprobación aritmética de la rúbrica, revisión de 7 maquetas y de la
captura de Today, y comprobación puntual de código en el árbol de trabajo (`main`).
**Etiquetas:** [Doc X], [Captura], [Maqueta], [Código archivo:línea], [Cálculo] (lo he rehecho yo).

---

## 1. Veredicto

**B por fases es una dirección razonable, pero hoy no está lista para aprobarse.** Doy el
diagnóstico por bueno: el ciclo está repartido, no hay posiciones, las cifras son ambiguas y el
laboratorio queda a la vista del jugador. También acierto en descartar C y en considerar que A sola
se queda corta. Lo que no puedo dar por bueno es el paquete tal como está:

1. **La rúbrica que justifica B tiene errores de suma.** B sigue ganando, pero con menos margen
   (§2.1).
2. **Varios documentos, y sobre todo las maquetas, contradicen decisiones del PO** que en el
   informe 45 §16 tienen prioridad: caducidades, mercado por fila, "Add anyway", "Prepared for
   addon" frente a "Sent", Repost dentro de la cola y bandeja única (§3).
3. **La hoja de ruta no refleja que la fase 1 del informe 45 ya está implementada** (#150–#155),
   y su fase 0 describe un A0 que el PO corrigió (F9) [Doc 17 §Fase 0] frente a [Informe 45 §16.2].
4. **Las piezas más valiosas de B (Positions, Capital at work, Realised profit canónico) se apoyan
   en un FIFO con un error conocido** (ECO-04) que la hoja de ruta deja fuera de alcance
   [Doc 14 ECO-04], [Doc 17 último párrafo].

**Recomendación:** aprobar ahora solo el diagnóstico y la *dirección* de B. Aprobar la fase 1 de
quick wins cuando se hayan corregido las contradicciones del §5 (P0). Las fases 3–4 deberían
esperar a medidas reales (§4) y a que ECO-04 esté resuelto.

---

## 2. Objeciones a las puntuaciones, a la evidencia y a las prioridades

### 2.1 La rúbrica

- **La suma está mal.** Con los pesos y las notas de la propia tabla [Doc 12 §Comparación],
  el total ponderado sale **Actual 55, A 66, B 76 y C 60**, no 52/67/80/58 [Cálculo]. El mismo
  error se copia en [Doc 15, tabla "Por qué B"]. B sigue primera, pero su ventaja sobre A baja de
  13 a 10 puntos, y C queda por encima de lo publicado.
- **Doble conteo del coste.** "Esfuerzo", "Riesgo de regresión", "Viabilidad incremental" y
  "Coste de cambio de hábitos" miden casi lo mismo (lo grande que es el cambio) y suman 6 de los
  19 puntos de peso. Eso castiga a C cuatro veces. Aunque C no me parece recomendable, la rúbrica
  no sirve para demostrarlo.
- **El criterio de riesgo económico está mal planteado.** Dice "con suelo común", pero el suelo es
  idéntico para A, B y C, y además ya está en PR (#150–#155). Las notas 4/5/4 no tienen ninguna
  justificación escrita. Es el criterio con más peso (3) y el que más inclina la balanza hacia B.
  Debería puntuarse *después* del suelo común o quitarse.
- **Falta un criterio clave: el encaje con las decisiones del PO** (bandeja única, modos de cola,
  procedencia). Si existiera, B perdería puntos por "Deals" + "Today Buy" + "Held back" (§3.1).
- **No hay análisis de sensibilidad.** Basta con mover 1 punto en 3 criterios (por ejemplo,
  "Modelo mental" de A de 2 a 3, ya que A también separa Purchases, y "Usuario nuevo" de B de 4 a
  3, ya que B cambia 5 atajos) para que la ventaja se quede en unos 6 puntos. Las notas son del
  mismo equipo que diseñó B. El documento lo reconoce ("juicio razonado"), pero luego presenta
  "B 80" como argumento principal [Doc 15].

### 2.2 Calidad de la evidencia

- **Los clics son estimaciones y se reconoce** [Doc 03 §Cómo leer], [Doc 18 intro]. El problema es
  que [Doc 12] y [Doc 15] los usan como resultados ("pasa de 3–4 pantallas a 1", "de 4–5 clics a
  2") sin repetir que son estimaciones. Además, las cifras objetivo de B se estiman sobre maquetas
  HTML, no sobre Qt.
- **Las capturas se hicieron en Linux offscreen, con fuentes de Linux y una BD ficticia sin addons
  configurados** [Doc 08 §1], [Captura today_today: "Download API never", "Import in-game set up",
  "choose the AddOns folder"]. Por eso varios hallazgos "[Captura]" pueden deberse al entorno:
  - **UX-009:** la contradicción "never" frente a "Data 06:46" viene en parte de no tener
    descargador [Doc 14 UX-009].
  - **UX-026:** la excepción `NoneType / int` se atribuye "probablemente" a los datos ficticios
    [Doc 14 UX-026]. O es un error real, y entonces es un bug que corregir, o es un artefacto, y
    entonces sobra como evidencia.
  - **UX-016:** el tamaño mínimo de unos 1413×891 está medido con fuentes de Linux. Es la base de
    un hallazgo P1 y de un criterio de salida de la fase 2, y nadie lo ha comprobado en Windows,
    que es la plataforma real del jugador.
- **Hay inferencias presentadas como hechos.** Que My auctions diga "Keep" para Earthroot está
  marcado como [Hipótesis] en UX-005, pero se usa como hecho en el caso Earthroot de las maquetas.
  La afirmación de que "Make text bigger de Windows probablemente no surte efecto" [Doc 08 §117]
  alimenta UX-029 sin haberse comprobado.
- **El código citado sí se sostiene.** He comprobado que `_queue_all` añade Sell, Repost lower,
  Priced low y "Let it expire, then repost" con `ctx.market` y `r.get("price")`
  [Código downloader/auction_forever/gui/page_home.py:159-170], y que la GUI suma 13.805 líneas,
  coherente con las "≈14k".
- **El hilo de referencias está roto.** [Doc 15], [Doc 17] y [Doc 18] enlazan a
  `00_RESUMEN_EJECUTIVO.md`, que no existe en `desktop-ux/`. UX-002 cita "doc 00 §11", que tampoco
  existe. [Doc 12] enlaza a `13_MAQUETAS.md`, cuando el archivo es `13_MAQUETAS_Y_PROTOTIPO.md`. Los
  criterios de salida de las fases 1 y 3 dependen de ese "00 §2", así que hoy no se pueden
  verificar.

### 2.3 Prioridades del backlog

- **UX-001 a UX-006 (P0) repiten el trabajo ya decidido e implementado en A1, B1, A0, A2a y C1, y
  en tres casos lo contradicen** (§3.2). El backlog debería marcarlos como "cubierto por el PR #…;
  la UX verifica" en vez de proponer otras soluciones.
- **Hay un riesgo de pérdida de datos escondido en un P1.** `only_my_house` borra datos de otras
  casas y está activo por defecto [Doc 14 UX-017, ECO-06]. Si la casa se detecta mal, se borran
  datos sin aviso. Encaja exactamente en la definición de P0 del propio backlog.
- **UX-015** (los cambios de Settings sin guardar se sobrescriben en silencio) también puede
  provocar acciones equivocadas, por ejemplo guardar umbrales que el usuario no ha elegido. Debería
  ser P0 o P1 alto.
- **UX-019 y UX-045 (Positions) son L, dependen de ECO-04 y el PO no los ha autorizado**
  [Informe 45 §16.3], pero son el argumento central para elegir B. Si Positions se retrasa, buena
  parte de la ventaja de B sobre A desaparece.

---

## 3. Contradicciones con las decisiones del PO (informe 45 §16)

### 3.1 La bandeja única (decisión 2)

La decisión 2 dice que **Flips es la bandeja principal y que no hay una segunda**. B, en cambio:

- **Cambia el nombre de Flips a "Deals"** y mete en ella Vendor, Between AH y Held back
  [Doc 11 n.º 10], [Doc 16 l.94]. El concepto que el PO nombró desaparece. Propongo conservar
  "Flips" como pestaña principal o pedir al PO que apruebe el cambio de nombre de forma explícita.
- **Today › Buy enseña filas BUY con "Gain after cut" y un botón "Details"** [Maqueta B_main].
  Si solo enlaza a Flips es un resumen aceptable. Si permite aceptar, es una segunda bandeja. Ningún
  documento dice cuál de las dos cosas es.
- **Silk Cloth (WAIT, C) aparece a la vez en Deals y en Held back**, con +50s 10c en verde en las
  dos [Maqueta B_buy, B_blocked]. Eso son dos bandejas con la misma fila, y además rompe la regla 2
  ("Lo bloqueado no enseña beneficio") [Doc 15].
- **Los recuentos no cuadran:** el aviso dice "2 deals held back", pero la pestaña lista 3 filas
  [Maqueta B_buy frente a B_blocked]. Es justo el defecto que UX-012 quiere eliminar.
- **Tres documentos describen secciones distintas para la Shopping list.** [Doc 12] y [Doc 14
  UX-002] dicen "Automatic · Added by you · For crafting". [Doc 15] dice "Added by you · Deals you
  accepted · For crafting · Purchases". [Doc 16 l.113] reconoce la discrepancia y se queda con la
  versión de 12, que es la que contradice la decisión 2.

### 3.2 La lista automática y la Shopping list (decisiones 2, 5, 7, 10, 14)

- **UX-002** propone una sección "Automatic (from flips)" y un interruptor "Send passing flips
  automatically" [Doc 14]. La decisión 2 dice: desactivada por defecto también en instalaciones
  existentes, y si se reactiva, solo con 7 condiciones a la vez. En [Doc 07] y [Maqueta
  B_settings], "Confidence A automatically" resume esas siete condiciones en una sola. Hay que
  nombrarlas o enlazarlas.
- **Caducidades inventadas.** La maqueta pone "Expires in 2 d" en una entrada *Added by you* y
  "Expires in 5 h" en un deal aceptado [Maqueta B_shopping]. La decisión 5 dice que los límites
  manuales **se conservan** y que un flip aceptado se revalida en cada exportación, con aviso a las
  12 h, **sin caducar**. UX-003 añade un "aviso a 7 días" que no aparece en ninguna decisión.
- **Mercado por fila (decisión 14).** UX-006 propone que la cola "siempre se guarda para **tu**
  casa (homehouse)" [Doc 14]. La decisión 14 dice que cada operación pertenece al mercado **de la
  fila**. Además, ninguna maqueta de cola o de lista tiene columna de mercado.
- **"Add anyway" (decisión 7).** En Held back el botón "Add to shopping list" aparece deshabilitado
  y no hay ninguna alternativa [Maqueta B_blocked]. El PO pidió "Add anyway" como decisión manual
  diferenciada, que conserve el motivo del bloqueo en la app y en el addon.
- **Contadores por intención (decisión 10).** La maqueta solo enseña Units y Bought. Falta
  distinguir cantidad recomendada, autorizada, comprada, restante y adicional. "Remove" debería
  significar "ya no quiero esta operación", con su política de exclusión.

### 3.3 La Sell queue (decisiones 3, 4, 9, 11, 12)

- **Los tres modos (Live, Minimum y Manual) aparecen bien en la maqueta** [Maqueta B_queue].
  Pero Settings › Essentials solo ofrece "Live / Minimum" como modo por defecto [Doc 07 l.74]. Hay
  que decir de forma explícita que Manual nunca es un modo por defecto.
- **La decisión 4 no está diseñada.** Con WAIT, la caja debe quedar vacía y hay que mostrar el
  motivo, el precio manual, su edad, la diferencia con el mercado y el riesgo, y "Use my price"
  debe quedar **registrado**. La maqueta enseña "Advice now: WAIT" junto a "Loaded in game", sin
  ninguna acción y sin rastro en el Journal.
- **Decisión 11.** La maqueta de Today ofrece "Add to queue (live price)" en una fila **REPOST**
  [Maqueta B_main]. El PO excluyó Repost lower y "Let it expire, then repost" del alta en cola: lo
  que tenga que ver con subastas publicadas debe llevar a My auctions con su contexto.
- **Decisión 12 (F10).** UX-001 afirma que "no hay que cambiar el addon" y que basta con que la
  entrada llegue sin `price` [Doc 14]. F10 demuestra lo contrario: una entrada sin precio con el
  modo "flip" del addon sigue publicando al objetivo de reventa. Eso solo lo resuelve A2a
  [Informe 45 §16.2].

### 3.4 Lo que se dice sobre el juego (decisión 1, C1 y B1)

- **El PO eligió "Prepared for addon" (no "Sent")** para B1, y C1 prohíbe decir
  Saved/Exported/Loaded sin evidencia. Sin embargo, la auditoría generaliza "Sent to game" y
  "Loaded in game ✓":
  - en la barra superior [Doc 09 §4], [Doc 11 n.º 65], [Doc 15 regla 4];
  - en la fase 0 de la hoja de ruta, que llama a la vista de B1 "Sent to the addon" [Doc 17];
  - en el criterio de éxito de T6 ("Ve Sent") [Doc 18];
  - y en todas las maquetas.
  "Loaded in game" depende de `loadedAt` y del PR D, que **no está autorizado** [Informe 45 §16.3].
- **Las maquetas muestran mensajes distintos en la misma pantalla.** La barra superior dice
  "Saved · waiting for /reload…" y el banner dice "Saved and sent 14:07" [Maqueta B_queue]. Hay
  que fijar un único vocabulario: Saved in app → Prepared for addon → Loaded in game (solo con
  evidencia) → Unknown.

### 3.5 Frescura (decisión 5 y F9)

- La fase 0 de [Doc 17] describe A0 como "`dataAt` en lugar de `generatedAt`". El PO lo corrigió en
  F9: hay que distinguir `marketSnapshotAt`, `computedAt`, `publishedAt`, `generatedAt` y
  `loadedAt`, y mostrar la antigüedad como **desconocida** si no se conoce. El indicador "Data 12
  min" de la barra debe decir de qué marca de tiempo sale y cómo se muestra lo desconocido.
- Falta además el arnés E0 y el PR A2a en la fase 0.

---

## 4. Riesgos de la hoja de ruta, lo que falta y lo que sobra

### 4.1 Riesgos

- **Desfase con lo implementado.** La fase 0 [Doc 17] no menciona los PR #150–#155. Sin
  reconciliar, la fase 1 de UX podría reescribir pantallas que esos PR acaban de tocar (la Sell
  queue, la vista B1). La fase 0 de UX debería ser "verificar #150–#155 contra los criterios de
  UX", no reimplementarlos.
- **La fase 2 depende del PR D, que no está autorizado** [Doc 17 §Dependencias]. Toda la barra de
  contexto y el estado por lista quedan bloqueados. El riesgo es lanzar una barra con estados que no
  se pueden demostrar.
- **Las cifras canónicas se apoyan sobre un FIFO defectuoso.** UX-011 y UX-019 venden "una cifra
  canónica" (Realised profit, Capital at work) que se calcula con un FIFO que agrupa compras y
  ventas con sufijos distintos (ECO-04). Una cifra única y equivocada es peor que siete cifras
  dudosas. ECO-04 debe ser requisito previo de la fase 3.
- **El esfuerzo está infraestimado.** La fase 3 suma 10–12 PR M/L y B en total 22–28. No hay
  estimación de las pruebas de migración de `prefs.page`, ni de cambios en el addon (AF-Buy/AF-Sell
  tienen que usar los mismos términos [Doc 11 n.º 20]), ni de la retrocompatibilidad con addons
  antiguos.
- **No hay plan de reversión.** No se menciona ningún interruptor para volver a la navegación
  anterior durante la transición.

### 4.2 Lo que falta

- **Datos de uso.** No hay ni una palabra sobre telemetría [búsqueda sin resultados en todos los
  documentos]. Para una app local de un solo usuario principal, propongo un registro **local y
  opcional** de navegación (página, subpágina, duración, acción) durante 2–4 semanas antes de la
  fase 3. Serviría para validar las frecuencias "estimadas" del backlog y los clics de [Doc 03].
- **Pruebas en Windows antes de decidir, no después.** UX-016 y UX-029 y el criterio de la fase 2
  dependen de métricas de fuente de Windows. La campaña de [Doc 08 §9] debería ir **antes** de la
  fase 1.
- **Accesibilidad.** Lo único que hay es NVDA en la fase 4 [Doc 18 §5]. Faltan pruebas de teclado y
  de "texto solo en tooltip" desde la fase 1. El contraste del tema claro (UX-030) está bien
  medido.
- **Un plan de pruebas realista.** Proponer 3–5 jugadores que no conocen la app y un SUS como
  criterio de salida [Doc 18 §5] no tiene peso estadístico con n=5. Además, el PO es a la vez
  participante y quien aprueba. Para un producto con un usuario experto principal, sería mejor
  medir errores críticos y tiempos del PO antes y después, sobre una lista cerrada de tareas.
- **Las decisiones del PO no están en la trazabilidad.** [Doc 16] traza funciones, pero no
  decisiones: no hay una tabla "decisión 1–14 → pantalla y maqueta que la cumple".

### 4.3 Lo que sobra o se adelanta

- **La paleta Ctrl+K, Release notes en Help, el toast de atajos durante dos semanas y "What moved"**
  son razonables, pero no aportan nada para decidir ahora.
- **El preset Risk (Careful / Normal / Bold) en Essentials** [Doc 07] cambia parámetros económicos.
  No es una decisión de UX y debería pasar por el PO como ECO.
- **El panel L2 en tres destinos a la vez.** Conviene probarlo primero solo en Flips, que es donde
  [Doc 03] estima la mayor ganancia (J06 y J07).
- **Settings en 5 niveles con diff antes de guardar** (UX-017) es una pieza grande. Con 351 ajustes
  tiene sentido, pero la parte urgente (confirmar `only_my_house`) es S y debe ir antes.

---

## 5. Cambios que pido a la auditoría

### P0: obligatorios antes de que el PO apruebe nada

1. **Corregir la rúbrica** (55/66/76/60) en [Doc 12] y [Doc 15], quitar o rehacer el criterio
   "riesgo económico con suelo común", añadir el criterio "encaje con las decisiones del PO" y una
   línea de sensibilidad.
2. **Reconciliar la fase 0 de [Doc 17] con los PR #150–#155:**
   - A0 según F9;
   - añadir E0 y A2a;
   - B1 = "Prepared for addon";
   - la fase 0 de UX consiste en verificar esos PR, no en reimplementarlos.
3. **Alinear el vocabulario del juego con C1 y B1:** sustituir "Sent to game" y "Loaded in game ✓"
   por estados con evidencia o "Unknown" en 09, 11, 15, 16, 18 (T6) y en todas las maquetas.
4. **Cumplir la decisión 2.** Mantener Flips como bandeja principal (o pedir al PO que apruebe el
   nombre "Deals"). Definir Today › Buy como un resumen que solo enlaza. Quitar la sección
   "Automatic" y el interruptor de UX-002, y unificar las secciones de la Shopping list.
5. **Corregir en backlog y maquetas lo que contradice al PO:**
   - UX-006: el mercado es el de la fila, no homehouse; añadir columna de mercado.
   - UX-001: el addon sí cambia (F10/A2a).
   - B_shopping: quitar las caducidades de entradas manuales y aceptadas.
   - UX-003: quitar el aviso de 7 días.
   - B_blocked: añadir "Add anyway".
   - B_main: quitar el alta en cola de las filas REPOST.
   - B_buy/B_blocked: sin beneficio verde en filas WAIT o Held back, y recuentos que cuadren.
6. **Arreglar los enlaces rotos** (`00_RESUMEN_EJECUTIVO.md`, `13_MAQUETAS.md`, "doc 00 §11") o
   escribir ese documento 00. Hoy los criterios de salida de las fases 1 y 3 no se pueden
   verificar.

### P1: antes de empezar la fase 1 de UX

7. Subir `only_my_house` (borrado de datos) y la sobrescritura silenciosa de Settings (UX-015) a
   P0, con un PR S de confirmación.
8. Hacer la campaña de capturas en Windows (1366/125 %, 1920/150 %) antes de dimensionar UX-016.
9. Volver a etiquetar como [Hipótesis] o [Artefacto del entorno] los hallazgos de captura que
   dependen de la BD ficticia o de no tener addons (UX-009 en parte, UX-026).
10. Añadir a [Doc 16] una tabla de trazabilidad de las decisiones 1–14 del PO.
11. Diseñar el flujo de la decisión 4 (WAIT con precio manual, "Use my price" registrado) y los
    contadores por intención de la decisión 10.

### P2: antes de la fase 3

12. Poner ECO-04 (FIFO con sufijos) como requisito previo explícito de UX-011 y UX-019.
13. Recoger datos locales y opcionales de uso durante 2–4 semanas y recalcular J02, J06–J08 y J20
    con datos reales.
14. Sustituir el SUS con n=5 por una medición antes/después de las tareas del PO con 0 errores
    críticos; adelantar las pruebas de teclado a la fase 1.
15. Añadir un plan de reversión (interruptor de navegación anterior) y una estimación de los
    cambios en el addon.
16. Sacar el preset Risk de la propuesta de UX y llevarlo como decisión ECO.

**Resumen para el PO:** aprobar el diagnóstico y la dirección de B, sí. Aprobar la hoja de ruta,
las maquetas o el backlog tal como están, no, hasta que se cumplan los puntos 1–6.

---

## Respuesta del equipo (20-12-2026)

Aplicado antes de entregar al PO:

- **Rúbrica:** corregido el error de suma (55/66/76/60) y revisada la tabla con el criterio "Fits the PO decisions" y el riesgo económico puntuado tras el suelo común: 64 / 71 / **81** / 61 sobre 105, con análisis de sensibilidad (doc 12). La recomendación se rebaja a "dirección B, margen moderado; fases 3–4 condicionadas a ECO-04 y a datos de uso".
- **Fase 0 = PR #150–#155** (E0 → A1 → B1 → A0 según F9 → A2a → C1), más UX-Q1 y UX-Q2 (doc 17).
- **Vocabulario honesto:** "Saved", "Written to Data.lua HH:MM — type /reload", "Prepared for addon"; "Loaded in game" solo como futuro PR D (docs 09, 11, 13, 15, 17, 18 y maquetas).
- **Bandeja única:** Flips vuelve a ser la bandeja de oportunidades; Held back es un filtro sin beneficio; Today solo resume.
- **Backlog:** UX-001, 002, 003 y 006 alineados con las decisiones 2–14 y con el PR que los cubre; `only_my_house` (ECO-06) a P0; ECO-04 como requisito de Positions, Overview y UX-045; UX-009, 026 y 016 marcados como posibles artefactos del entorno de prueba.
- **Maquetas** corregidas y re-renderizadas (Sell queue con Live/Minimum/Manual y decisión 4, "Add anyway…", Shopping list sin caducidad de entradas manuales).
- **Enlaces rotos** corregidos; [00](00_RESUMEN_EJECUTIVO.md) escrito.

No aplicado: sustituir el SUS con 5 personas por tareas antes/después del PO (doc 18 necesita una reescritura completa), el flujo completo de contadores por intención (depende de B2, no autorizado) y volver a medir en Windows (requiere un equipo Windows).
