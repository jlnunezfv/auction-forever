# Cierre de la fase 1 de integridad económica (20-12-2026, revisión 3, definitiva)

Revisión 3 (tras tu mensaje de las 15:18): rama de integración temporal con todo lo que entra, CI y compilación de Windows en esa rama, archivado automático en vez de borrado (#162), protección provisional D-resave (#163), estrategia de merge sin builds intermedias en main.

Estado: **todo en Draft, nada fusionado en main, nada publicado, nada instalado.** Ningún dato real, SavedVariables ni configuración tocados. Ningún archivo real archivado.

## 1. Rama de integración

- **Rama:** `claude/integration-phase1` — **SHA exacto: `5163cf042260377a1fe50abe000310d11bccfb12`** — PR Draft **#164** (base `main` `e010d83`), sólo para CI; no fusionar sin tu autorización de ese SHA.
- Construida desde main actual; cada PR entra con un **merge commit normal a su SHA revisado** ("Integrate PR #N at <sha>"): la trazabilidad de cada PR se conserva en la historia.

| Orden | PR | Contenido | SHA integrado | CI propio | Revisión independiente |
|---|---|---|---|---|---|
| 1 | #150 | E0 arnés de regresión | `8a27d0e` | verde | E0_revision.md, P1 cerrados |
| 2 | #154 | A1 cola de venta sin precio (migr. 32) | `923133f` | verde | A1_revision.md, P1 cerrado |
| 3 | #152 | B1 lista automática apagada | `fdcecca` | verde | B1_revision.md, P1 cerrado |
| 4 | #151 | A0 antigüedad real (migr. 33) | `a43a79b` | verde | A0_revision.md, P1 cerrado |
| 5 | #153 | A2a reventa de flips segura | `4786271` | verde | A2a_revision.md, aprobado c/ obs. |
| 6 | #155 | C1 sincronización de listas (migr. 34) | `551d1fc` | verde | C1_revision.md, P1 cerrados |
| 7 | #157 | R-01 sin precio provisional | `5ded2ac` | verde | R1_revision.md, aprobado c/ obs. |
| 8 | #158 | R-02 caducidad 6 h en Ask/Confirm | `e64b9a1` | verde | R2_revision.md, aprobado c/ obs. |
| 9 | #159 | Bloqueo total de flips automáticos | `35ff2cc` | verde | LOCK159_revision.md, aprobado c/ obs. |
| 10 | **#163** | **D-resave provisional** | `0af921c` | verde | DRESAVE163_revision.md: aprobado c/ obs.; P1-1, P2-1, P2-3 corregidos |
| 11 | #156 | only_my_house: conserva todos los .json.gz | `cdfc9c9` (9b06858 + 2 arreglos de test para Windows) | verde | OMH156_ARCHIVE160_revision.md, aprobado c/ obs. |
| 12 | #160 | Archivo con manifiesto, restaurar, verificar | `0256b02` (e52c440 + arreglo de test para Windows + los de #156) | verde | ídem, P0-1 corregido, aprobado c/ obs. |
| 13 | **#162** | **Archivar en vez de borrar** (retención y "Delete selected") | `f1dd9aa` (e3d2b31 + los arreglos anteriores) | verde | PRUNE162_revision.md: aprobado c/ obs.; P1-1, P2-1..4, P2-6, P2-8, parte de P2-5 corregidos |
| 14 | — | Versión: **Price Broker Forever 2.13.0** (Scanner sigue 1.10.0) | `cc03679` | — | — |

El orden de la tabla es el de integración; #156/#160/#162 se volvieron a integrar a su SHA nuevo (último en `5163cf0`).

**Excluidos:** #149 (documentación, nunca se fusiona), #161 (ECO-01a), el resto de ECO-01, B2a, cualquier reestructuración UX.

**Conflictos resueltos:** uno solo, `downloader/pyproject.toml` (lista de archivos de mypy: se conservan `archive.py` de #160 y `buylist.py` de #152). `gui/app.py`, `page_settings.py`, `methodology.py`, `config.py` y `docs/methodology.md` se combinaron solos; `docs/methodology.md` regenerado desde `methodology.py` sale idéntico al combinado. Migraciones 32-34, sin huecos (`migrations.gaps() == []`).

## 2. Pruebas y CI integrados

- **Local en `5163cf0`:** app **1685 passed**; addon **748 OK, 5 expected failures**; ruff y mypy (60 archivos) limpios.
- **CI de la PR #164 y ejecución manual (workflow_dispatch) en la rama:** todo verde, también Windows (§2.1).
- **Expected failures restantes (estrictos):** E0:A-addon, E0:A-journal (→ A2b), E0:D-source, E0:D-flipback (→ B2), E0:D-resave lado addon (→ B2a; el lado app ya protegido por #163). Detalle en §5.3.
- Los artefactos de prueba de esta rama **no pueden ser elegidos por el actualizador**: `Update-AuctionForever.ps1` (`-Branch main` por defecto) y la app (`addon_install.BRANCH = "main"`) sólo toman builds cuya rama es `main`. No se instalan ni se distribuyen.

### 2.1 CI integrada en `5163cf0` (todo verde)
| Ejecución | Evento | Resultado |
|---|---|---|
| Build downloader [run 50653462625](https://github.com/jlnunezfv/auction-forever/actions/runs/50653462625) | pull_request (#164) | test (Linux: ruff, mypy, 1685 tests) **verde**; windows-exe omitido (regla de PR) |
| Build addon [run 50653462627](https://github.com/jlnunezfv/auction-forever/actions/runs/50653462627) | pull_request (#164) | **verde** |
| **Build downloader [run 50653455550](https://github.com/jlnunezfv/auction-forever/actions/runs/50653455550)** (#615) | **workflow_dispatch** | test Linux **verde**; **windows-exe verde: 1685 tests en Windows**, exe compilado y sellado como **2.0.615**, artefacto `AuctionForever-windows` id 17377567585 (44 MB, caduca 03-01-2027), **exe SHA-256 `c5e688dc0878532e1521124ba957a3febe2acd526d39cc9c4f7efc54df49f08c`** |
| **Build addon [run 50653457290](https://github.com/jlnunezfv/auction-forever/actions/runs/50653457290)** (#300) | **workflow_dispatch** | **verde**: tests del addon, X-Build `5163cf0` escrito, paquetes `PriceBrokerForever` (id 17376109175) y `AuctionForeverScanner` (id 17376169071) subidos, descargados de nuevo y comprobados por el propio workflow |

**La compilación manual de Windows encontró fallos reales que la CI de PR no ve:** la primera ejecución (en `cc03679`) falló con 2 tests y la segunda (en `f97b735`) con 1. Los tres eran tests que suponían rutas con `/` (no código de producto): `test_homehouse.py` (dos aserciones de nombres de archivo, #156) y `test_archive.py` (`/x/y` no es absoluta en Windows, #160). Corregidos en su PR de origen y propagados hacia arriba con merges normales. La tercera ejecución pasó entera.

**Obstáculos:** ninguno para workflow_dispatch. Desde este entorno no puedo descargar los artefactos (el almacenamiento de GitHub no está permitido en la red de la sesión), así que el exe y los zips se comprueban con los pasos del propio workflow (checksum, X-Build y redescarga), no a mano. La build de prueba lleva el número 2.0.615 sólo porque es el contador de ejecuciones; la versión publicada la dará la build de main.


## 3. Archivado automático en vez de borrado (#162, tu decisión de las 15:14)
- La retención de `keep_snapshots_days` (3 días por defecto) ya no borra: **archiva cada archivo por separado** (todas las casas, también la tuya) en la carpeta de archivo (por defecto `<datos>/archive/market-data`, misma unidad), con copia a temporal + fsync + sha256 + renombrado + manifiesto, y sólo entonces quita el original. Nunca `rmtree`: sólo se quitan carpetas vacías. `keep_snapshots_days = 0` lo desactiva. Textos de Settings actualizados. No toca filas de SQLite.
- Máximo 500 archivos / 60 s por ejecución; bloqueo del archivo; reintento a las 24 h de los que fallan; los restaurados tienen 7 días de gracia (no desaparecen al momento).
- **"Delete selected"**: vista previa (disponible / ya archivado / falta / dañado / sin terminar / enlace), archiva y verifica cada descarga **antes** de borrar sus filas; si falla, las filas se quedan. Reanudable (`delete-downloads-pending.json`), registro `deleted-downloads.jsonl`. Restaurar archivos ≠ reconstruir filas (se explica en la pantalla).
- **Unidad desconectada:** carpetas de archivo conocidas en `archive-known.json` (sólo se añade) + `.archive-id`; si la carpeta conocida no está, se niega (falla cerrado).
- Pruebas: disco lleno, permisos, destino no disponible, archivo corrupto, modificado durante la operación, interrupción tras copia y tras manifiesto, multiselección con fallo intermedio, ya archivado, colisiones de nombre, restaurar y luego retención, misma y otra unidad, reinicio de la app (62 tests nuevos).
- **Ningún otro mecanismo borra originales automáticamente:** `history.delete_raw_files` eliminado; test de guarda.
- **Pendiente (no bloquea):** P2-7 acción "usar esta carpeta como archivo nuevo"; lectura del manifiesto en streaming para archivos enormes. El borrado definitivo automático **no** está implementado.
- Estimación de crecimiento y propuesta de pantalla Maintenance: informe 48 (`48_CRECIMIENTO_ARCHIVO.md`): una casa ≈ 10,5 GB/año, Horda + Alianza ≈ 25 GB/año.

## 4. D-resave provisional (#163)
- Causa: `add_shopping` hacía `INSERT OR REPLACE` con `added_at` nuevo; el addon cuenta desde `added`.
- Corrección: upsert que **conserva `added_at`** (y la nota si la nueva está vacía) cuando la entrada ya existe. Sin cambio de esquema, sin migración, sin cambio de addon. Compatible con B2a (que lo sustituye).
- Tu prueba, de extremo a extremo con la exportación real y el Lua real del addon: autorizo 100 → compro 60 → edito el precio máximo → reexporto → /reload → **quedan 40**. Control: con el comportamiento antiguo quedarían 100.
- Como la app no tiene botón "Editar", **volver a añadir el mismo objeto es la edición**: si ya compraste las 100, volver a añadir 100 deja 0. Para empezar una cuenta nueva hay que quitarla primero (coincide con la propuesta de Q1). Explicado en Metodología.

## 5. Detalle heredado de la revisión 2

## 5.1 R-01 (Earthroot y Smart fallback) — corregido en #157
- Para un objeto con objetivo de reventa no soportado (sin ventas recientes o no comprobable), en los modos Flip, Smart y Undercut: mientras la búsqueda en vivo no responde, **no hay precio automático**: caja vacía, "Checking live market...", Post muestra "Checking..." y no se puede pulsar sin precio.
- Respuesta → recomendación definitiva (Earthroot: WAIT). Sin respuesta en 20 s → "Could not check the live market"; una respuesta tardía se sigue usando.
- Precio manual siempre posible; una respuesta tardía nunca lo sobrescribe. Journal: NONE con FLIP_TARGET_UNSUPPORTED + SEARCH_INCOMPLETE (códigos existentes, sin cambio en la importación).
- Vías comprobadas con test: modo Flip, Smart, Undercut, Live Sell queue, precio de cola antiguo, botón Flip price, Suggested, siguiente artículo automático, cambio rápido y respuesta del objeto anterior, timeout.
- No se amplía a todos los objetos: sólo objetos con objetivo de flip no soportado; el modo App (elección explícita del precio de la app sin leer la subasta) queda igual.
- Test Earthroot 1-7 y prueba de que no se puede publicar a 145c durante el intervalo: `test_live_check_r01.py`.

## 5.2 R-02 (caducidad en ejecución) — confirmado y corregido en #158
- **Confirmado:** B1 comprobaba las 6 h sólo al escribir Data.lua. Ask price y Confirm sólo miraban la cotización (30 s), el límite y las unidades. Un flip automático exportado con datos de 5 h 59 min podía comprarse horas o días después, hasta el siguiente /reload con un Data.lua nuevo.
- **Corrección:** el addon recibe el límite (`autoFlip.maxAgeH`) y comprueba la edad del escaneo del mercado al pulsar **Ask price** y otra vez al pulsar **Confirm** (puede cruzar el límite entre ambos). Edad desconocida = demasiado antigua. Mensaje y causa distintos del límite de 30 s de la cotización.
- **Alcance:** sólo recomendaciones automáticas (`source = flip`). Compras manuales (tu lista) y materiales de crafting: no se bloquean, siguen mostrando la edad.

## 5.3 R-03 — protecciones reales de B1 y límites que quedan para B2

#### 5.3.1 Qué garantiza B1 (con R-02)
1. Flips automáticos **desactivados por defecto**, también en instalaciones existentes (aviso único).
2. Con presupuesto 0 no se envía ningún flip automático.
3. Sólo mercado propio, sólo confianza A, flip_ok, soporte reciente confirmado, unidades conocidas.
4. Datos de mercado ≤ 6 h **al exportar y, con R-02, al pedir precio y al confirmar en el juego**.
5. Un flip automático nunca amplía un límite manual mientras exista tu entrada (decisión 10, lado app).
6. Exclusión al eliminar una entrada: hasta que la vuelvas a añadir (I-01), por mercado + objeto + sufijo + intención; no afecta a materiales de crafting.

#### 5.3.2 Qué NO garantiza (no se presenta como resuelto)
- **El presupuesto es por exportación**: limita el coste máximo (precio máximo × unidades) de los flips automáticos presentes en la lista **en un momento dado**. No es un límite de gasto acumulado ni de capital comprometido.
- **Ejemplo obligatorio (presupuesto 20g, compras 15g, nueva descarga + cálculo + exportación):** la app vuelve a calcular el presupuesto desde cero y **vuelve a ofrecer hasta 20g** de flips automáticos. No limita a 5g. Si el flip comprado sigue en la lista, el addon recuerda las unidades compradas de esa entrada, pero la app sigue contando su coste completo; si el flip salió de la lista y vuelve, su contador empieza de nuevo (E0:D-flipback) y puede comprarse otra vez entero. Gasto acumulado posible: 15g + 20g y así sucesivamente.
- El "Budget left today" de AF-Buy es el selector de presupuesto de Flips (otro concepto, informativo, diario) y no bloquea compras.

#### 5.3.3 Los 5 expected failures restantes
| Test | Qué falla hoy | ¿Invalida una garantía de la fase 1? |
|---|---|---|
| E0:A-addon | Un precio de cola recibido de una app anterior a A1 oculta el WAIT y se prerrellena | No, si la app se actualiza antes o a la vez que el addon: la app nueva nunca envía precio de cola (A1). Riesgo sólo con un Data.lua antiguo cargado. Mientras dura la comprobación en vivo (R-01), tampoco se ofrece. → A2b |
| E0:A-journal | El journal registra ese precio de cola como recomendación seguida | Igual que el anterior → A2b |
| E0:D-source | El contador de unidades se reinicia si el mismo objeto llega con otra fuente (manual → flip) | No con los valores por defecto: B1 no envía el flip mientras tu entrada existe, y si la eliminas queda excluido hasta que la vuelvas a añadir. Sí con "exclusión N días" > 0 → B2 |
| E0:D-resave | En el addon: un `added` nuevo reinicia el contador | **Protección provisional en la app (#163)**: editar una entrada (volver a añadirla) conserva su `added`; el caso 100/60/editar/reexportar//reload deja 40. El test del addon sigue como xfail hasta B2a |
| E0:D-flipback | Un flip que sale de la lista y vuelve empieza su contador de nuevo | **Sí afecta a los flips automáticos**: con ellos activados, el mismo flip puede comprarse varias veces → B2 |

**Conclusión R-03:** los flips automáticos dependen de protecciones esenciales todavía pendientes. Por tu decisión de las 12:41 quedan **bloqueados** (§5.3.4), no sólo apagados.

**D-source y D-resave con el bloqueo activo (pedido en tu mensaje):**
- **D-resave (entradas manuales): corregido de forma provisional en #163.** La app ya no escribe un `added` nuevo al editar (volver a añadir) una entrada existente; sólo quitarla y añadirla de nuevo empieza otra cuenta. Sin cambio de estructura de datos ni del addon. B2a lo sustituye por el contador por intención.
- **D-source** con el bloqueo activo ya no permite compras automáticas nuevas. Queda un caso manual: si añades tu entrada de un objeto que antes compró un flip automático, tu entrada no descuenta esas unidades (es tu nuevo límite, no se amplía nada automático).
- **D-flipback** sólo afecta a flips automáticos: neutralizado por el bloqueo.

#### 5.3.4 Bloqueo total de flips automáticos (#159)
- **Un único punto central** `autoflip_lock.py`: `LOCKED = True` es una constante del código, no un ajuste. Ningún ajuste Simple o Advanced, configuración importada o restaurada, configuración antigua, edición de config.json, preset ni ejecución en segundo plano o sin interfaz puede levantarlo.
- **App:** `buylist.plan` (el único productor de entradas automáticas: exportación manual, Send to addon, cambios de lista o ajustes, exportación tras descarga) comprueba el bloqueo primero; cada candidato aparece retenido con el motivo en "Prepared for addon". Segunda barrera: el escritor de Data.lua descarta cualquier entrada automática. Data.lua lleva `autoFlip.locked = true`.
- **Settings:** la opción (y su presupuesto y antigüedad) siguen visibles, deshabilitadas, con la explicación; los valores guardados se conservan.
- **Addon:** `Buy.AUTO_FLIPS_LOCKED = true`, constante del addon: una entrada automática de un Data.lua antiguo todavía cargado muestra LOCKED y no puede hacer Ask price ni Confirm (también subastas de objeto). Ningún Data.lua puede levantarlo. Nunca se convierte en entrada manual.
- **Siguen funcionando:** Flips como análisis, compras manuales, aceptar oportunidades a mano, crafting, selector de presupuesto, watchlist.
- **Pruebas:** 13 + 2 de app y 11 de addon, cada vía con un control que levanta el bloqueo y demuestra que la misma situación sí enviaría el flip. Las pruebas de R-02 y de la lógica futura se conservan (levantan el bloqueo sólo dentro del test).
- **Reactivación:** sólo con tu decisión explícita y un cambio de código revisado; fusionar B2 no lo levanta.

#### 5.3.5 Histórico de mercado (#156 y #160)
- **#156:** ningún borrado al arrancar ni por una detección errónea (prueba que lo vigila). "Download only my house" sigue filtrando descargas. La limpieza manual (C) ahora sólo quita filas de la base de datos, con vista previa exacta, **una** confirmación y copia verificada (estado "ok") que nunca se rota; **todos los .json.gz se conservan**. Los datos del juego (addon_sellers) se conservan.
- **#160:** acción B "Archive historical market data" con vista previa, una confirmación, sha256 antes de retirar el original, copia a temporal + fsync + verificación + renombrado sin sobrescribir + manifiesto `manifest.jsonl` (región, mercado, casa, fecha, origen, fecha de archivo, tamaño, sha256) + README de recuperación; restaurar y verificar desde Maintenance. La acción D (borrado definitivo del archivo) no está implementada.

## 6. Compatibilidad app ↔ addons
| Combinación | Resultado |
|---|---|
| App nueva + addon nuevo (2.13.0) | Comportamiento completo |
| App nueva + addon antiguo | Seguro en precios de cola (A1) y D-resave (lado app). Pero el addon antiguo publica al objetivo original en modo Flip (A2a), rellena el precio provisional (R-01), no recomprueba la edad (R-02) y no conoce el bloqueo (sólo lo protege que la app no envía flips). **No publicar la app sin el addon.** |
| App antigua + addon nuevo | Entradas automáticas: LOCKED en el addon (seguro). Objetivos de flip no comprobables → comprobación en vivo. Precio de cola antiguo posible (E0:A). D-resave sigue (lo corrige la app) |

## 7. Riesgos residuales
1. Gasto acumulado y capital comprometido sin control (presupuesto sólo por exportación) → B2a. Neutralizado mientras dure el bloqueo.
2. Precio de cola antiguo con un Data.lua anterior a A1 (E0:A) → A2b. Mitigado publicando app y addon juntos.
3. Undercut para objetos sin objetivo de flip muestra el precio de la app antes de leer la subasta (comportamiento previo).
4. Cambiar un ajuste durante la comprobación en vivo borra un precio escrito a mano (comportamiento previo).
5. Ningún PR de la fase 1 probado aún en el juego.
6. D-resave en el addon (un `added` nuevo de otra vía reinicia) → B2a; la única vía de la app ya está protegida.
7. Primera ejecución tras instalar: la retención empezará a **archivar** (no borrar) las descargas de más de 3 días de tu carpeta real, 500 por ejecución. Si prefieres revisarlo antes, pon `keep_snapshots_days = 0` antes de instalar.
8. Compras hechas en el juego aún no importadas: resuelto en el diseño de B2a (buyId + buyAck), no en código.
9. La compilación de Windows de la rama no es la que se publicará: el número de versión de la app lo da el build de main tras el merge (§8).

## 8. Estrategia de merge (sin builds intermedias en main)
**Problema:** cada push a main compila la app y los addons, y el actualizador elige el build más reciente de main. Fusionar los 13 PR uno a uno dejaría builds intermedias seleccionables (por ejemplo B1 sin #159).

**Propuesta (no cambia workflows, actualizador ni política de publicación):**
1. Revisas y autorizas **un único SHA**: el de la rama de integración (#164, `5163cf0` o el que resulte si hay que corregir algo).
2. Se fusiona **#164 en main con un merge commit** (no squash): un único push a main → **una sola build de app y una sola de addons**, ambas con todo, incluido #159. Ningún main intermedio existe.
3. La trazabilidad se conserva: la historia de main contiene los commits originales de cada PR y los merge commits "Integrate PR #N at <sha>". #150 y #156 (base main) aparecerán como fusionados automáticamente; los demás se cierran con un comentario que enlaza #164 y su merge commit (no se fusionan por separado).
4. Si algo falla en la CI de main tras el merge: no se instala nada; se corrige en una rama nueva y se repite el mismo procedimiento (una PR, un push).

Alternativa descartada: fusionar PR a PR en main (builds intermedias seleccionables) o cambiar el actualizador para elegir builds etiquetadas (cambia la política de publicación; requeriría tu aprobación previa).

## 9. Versiones propuestas
- **App:** serie 2.0, número de build de main tras el merge (será > 2.0.572; el número exacto lo asigna GitHub, la build de prueba de esta rama tiene su propio número y no cuenta).
- **Price Broker Forever 2.13.0** (cambia compra, venta, bloqueo y antigüedad de datos). **Scanner 1.10.0** sin cambios de código (sólo nuevo X-Build). OribosExchange sin cambios.

## 10. Publicación conjunta (cuando la autorices)
1. Copia de seguridad: guarda el exe actual 2.0.572 y el zip de PB 2.12.0 (build 658b924); el limpiador de artefactos sólo conserva los 3 builds más recientes de main.
2. Merge de #164 (§8) → CI de main verde, incluido `windows-exe` y los paquetes de addons; anotar versión de app, X-Build y sha256 del exe.
3. Instalar la app y dejar que escriba un Data.lua nuevo; después Price Broker Forever 2.13.0 (Settings → "Install / update Price Broker Forever") y /reload.
4. Comprobación en el juego: Earthroot (caja vacía → WAIT), entrada manual con datos antiguos (se puede comprar), entrada automática de un Data.lua antiguo (LOCKED), aviso único de B1, "Prepared for addon" (retenidos por el bloqueo), Settings (opción deshabilitada), editar una entrada manual comprada en parte (las unidades no vuelven), Maintenance (primer archivado: número de archivos, manifiesto, espacio).

## 11. Plan de reversión
- **Rápida (tu PC):** reinstalar el exe 2.0.572 y el zip de PB 2.12.0 guardados. Las migraciones 32-34 son aditivas: la app anterior las ignora. SavedVariables sin cambio de formato.
- **Archivos archivados:** siguen en la carpeta de archivo con manifiesto y README; "Restore" de la app nueva o copia manual siguiendo el README; la app anterior los vería como descargas que faltan (no pierde datos).
- **Código:** `git revert -m 1 <merge de #164>` en una PR → una sola build nueva de main con el comportamiento anterior.

## 12. Recomendación
**Merge recomendado de #164 a su SHA final**, como único merge en main, (la CI de la rama, incluida la compilación de Windows y los paquetes de addons, ya está verde), y publicación conjunta de app + PB 2.13.0 según §10. No levantar el bloqueo de flips automáticos ni presentar el presupuesto como límite de gasto.

## 13. Las 7 preguntas abiertas de B2a
- **Q1:** ¿quitar una entrada y volver a añadirla abre una intención nueva? Propuesta: sí (es la única "nueva intención explícita"; #163 ya se comporta así).
- **Q2:** ¿cuántos días se mantiene abierta la intención de un flip automático que deja de aparecer? Propuesta: 7. Si vuelve después, ¿intención nueva?
- **Q3:** ¿crafting también deja de reiniciar cuando cambia la lista de crafteo? En B2a se mantiene como hoy.
- **Q4:** ventana y valor por defecto de "Automatic flips: spend per period" (24 h o 7 días); ¿por cuenta o por personaje? Propuesta: por región y todos los personajes.
- **Q5:** ¿bloquear los flips automáticos durante la ventana tras una bajada de oro sin explicar (cuelgue del juego)?
- **Q6:** ¿las compras manuales de reventa cuentan contra el límite de los flips automáticos? Propuesta: no, sólo se muestran.
- **Q7:** "Set already bought: N" e "Include them" ¿requieren confirmación doble o basta un registro de auditoría?
