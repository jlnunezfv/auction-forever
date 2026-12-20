# Actualización conjunta de la fase 1: app + Price Broker Forever 2.13.0 + Scanner 1.10.0

Fecha: 20-12-2026. Merge autorizado de #164 a `5163cf0` → main **`beec461`**. Este procedimiento lo ejecutas tú; yo no instalo nada ni toco tus datos.

## 0. Qué vas a instalar

| Pieza | Versión | Build | Artefacto (main `beec461`) |
|---|---|---|---|
| App Auction Forever | **2.0.619** | main beec461 | `AuctionForever-windows` 17378573399 (run [50655790866](https://github.com/jlnunezfv/auction-forever/actions/runs/50655790866), exe SHA-256 `0fa81d267a2cbd7c86d4612c5fea797ad2b07e2c21de548e84a4dcbf47a95188`, caduca 03-01-2027) |
| Price Broker Forever (+ OribosExchange) | **2.13.0** | X-Build `beec461` | `PriceBrokerForever` 17377258549 (run [50655790968](https://github.com/jlnunezfv/auction-forever/actions/runs/50655790968), caduca 20-03-2027) |
| Auction Forever Scanner | **1.10.0** (sin cambios de código) | X-Build `beec461` | `AuctionForeverScanner` 17377233603 (mismo run) |

**App y addon van juntos.** Una app nueva con el addon antiguo publica al objetivo de flip original, rellena el precio provisional y no comprueba la caducidad de 6 h. Un addon nuevo con la app antigua sigue siendo seguro para compras automáticas (LOCKED) pero puede recibir precios de cola antiguos.

## 1. Comprobaciones previas (sin instalar nada)
1. El juego y la app están **cerrados**.
2. Espacio libre: al menos **5 GB** en la unidad de la carpeta de datos de la app (el archivo crecerá; ver §6).
3. Anota en un papel la versión actual de la app (título de la ventana, esperado 2.0.572) y la línea de carga de Price Broker en el chat (esperado `v2.12.0 (build 658b924)`).
4. Decide el primer archivado automático (§6) **antes** de abrir la app nueva: si quieres revisarlo primero, abre la app actual, Settings > Downloads > "Archive raw downloads after" = **never** (0), guarda y ciérrala.

## 2. Copia de seguridad (obligatoria)
1. App, **antes de actualizar**: Settings > **Back up now** (copia verificada de la base de datos).
2. Copia a otra carpeta (por ejemplo `D:\AF-vuelta-atras-2.0.572\`):
   - `AuctionForever.exe` (la 2.0.572; el actualizador también la deja como `AuctionForever.exe.old`, pero la siguiente actualización la sobrescribe).
   - `config.json`.
3. Juego, carpetas `Interface\AddOns\PriceBrokerForever`, `PriceBrokerForever_Data`, `OribosExchange`, `AuctionForeverScanner`, y `WTF\Account\<cuenta>\SavedVariables\PriceBrokerForever.lua` y `AuctionForeverScanner.lua`.
4. Comprueba que la copia del paso 1 dice "ok" en Maintenance.

Los artefactos de la versión anterior en GitHub (exe 2.0.572 `17310235320` hasta el 02-01-2027; PB `17252987614` y Scanner `17252259249` de 658b924 hasta el 18-03-2027) son un respaldo, pero el limpiador de artefactos de main solo conserva los 3 exe más recientes: **tu copia local es la buena**.

## 3. Orden de instalación
1. **App:** doble clic en `Update-AuctionForever.bat`. Debe decir "Newest build … (branch main, commit beec461)" y comprobar el SHA-256. Abre la app: el título debe decir **2.0.619**.
   - La primera apertura aplica las migraciones **32, 33 y 34** (aditivas: cola de venta sin precio, antigüedad real de los datos, sincronización de listas). Si algo falla al migrar, la app lo dice y no sigue: vuelve a §8.
   - Verás una vez el aviso de B1 (lista automática apagada) y, en Settings > Flipping, las opciones de flips automáticos **deshabilitadas con el texto LOCKED**.
2. **Data.lua:** espera a que termine "Preparing the database"/estadísticas o pulsa Settings > **Send to addon**. Comprueba en Settings que "Data for the addon" muestra una hora de ahora. Este Data.lua ya no lleva precios de cola, lleva la antigüedad real de los mercados y `autoFlip.locked = true`.
3. **Addons:** Settings > **Install / update Price Broker Forever** y, en el bloque del Scanner, **Install / update addon**. Deben instalar la build `beec461`.
4. **Juego:** entra. Línea de carga esperada:
   - `Price Broker Forever v2.13.0 (build beec461) loaded - …`
   - `Auction Forever Scanner v1.10.0 (build beec461) loaded - …`
   Si sale otra build o `dev`, repite el paso 3. `/pbf status` repite la línea.

## 4. Verificación en el juego (por este orden)
| # | Dónde | Qué hacer | Esperado |
|---|---|---|---|
| 1 | AF-Sell | Selecciona Earthroot (u otro objeto con objetivo de flip sin ventas recientes) | Caja de precio vacía y "Checking live market..." hasta que responde la búsqueda; después WAIT. Nunca 145c/146c rellenado antes |
| 2 | AF-Sell | Cola de venta (Sell queue) | Las entradas no traen precio de la app; el precio sale del análisis en vivo |
| 3 | AF-Buy | Una entrada manual tuya | Se puede pedir precio y comprar aunque los datos tengan más de 6 h (solo muestra la edad) |
| 4 | AF-Buy | Si aún aparece una entrada automática (Data.lua antiguo) | Muestra **LOCKED**; Ask price y Confirm no funcionan |
| 5 | App > Buy list | Edita una entrada comprada en parte (vuelve a añadirla con otro precio máximo) → Send → `/reload` | Las unidades que quedan no vuelven a subir (100 autorizadas, 60 compradas → 40) |
| 6 | App > Prepared for addon | — | "Automatic flips: locked"; los candidatos aparecen retenidos con ese motivo |
| 7 | App > Maintenance | Tras la primera descarga | Ver §6: estado del archivado, nº de ficheros movidos, sin errores |

Anota cualquier diferencia; no hace falta comprar ni publicar nada para 1, 2, 4 y 6.

## 5. Flips automáticos
Siguen **bloqueados** en la app (`autoflip_lock.LOCKED = True`) y en el addon (`Buy.AUTO_FLIPS_LOCKED = true`). Ningún ajuste, configuración importada ni Data.lua puede levantarlo. Solo se desbloquearán con B2a y B2b terminados, revisados y tu autorización expresa.

## 6. Primer archivado automático: cómo controlarlo y cuánto espacio
**Qué hace:** después de cada descarga, los `.json.gz` de **todas** las casas con más de `keep_snapshots_days` días (por defecto **3**) se **mueven** uno a uno a la carpeta de archivo (por defecto `<datos>\archive\market-data`, misma unidad): copia + sha256 + manifiesto, y solo entonces se quita el original. Como mucho 500 ficheros o 60 s por descarga. No toca la base de datos. Nunca borra.

**Cuánto moverá la primera vez:** hasta hoy la app **borraba** cada descarga de más de 3 días, así que en tu carpeta solo debería haber ≈ 3-4 días de ficheros. La primera ejecución moverá solo los que cruzan los 3 días (del orden de 24 ficheros por casa y día). Es una operación pequeña y en la misma unidad (no ocupa espacio extra salvo un fichero temporal cada vez).

**Lo que cambia de verdad es el crecimiento:** antes se perdían; ahora se conservan. Estimación (informe 48, sin leer tus datos):
| Casas descargadas | Crecimiento del archivo |
|---|---|
| Solo tu casa de Horda (114) | ≈ 1 GB/mes, **≈ 10,5 GB/año** |
| Horda + Alianza | ≈ 25 GB/año |
| Ajustes por defecto con Alianza y Neutral activas sin casa elegida (descarga sus 5 casas cada una) | puede llegar a **≈ 100-145 GB/año** |

**Cómo controlarlo:**
1. **Antes de instalar**, si quieres revisarlo: "Archive raw downloads after" = never (0) en la app actual (§1.4). Con 0 no se mueve nada y los ficheros se quedan en la carpeta de datos (y ya no se borran).
2. Comprueba qué facciones descargas: Settings > Downloads (Alianza/Horda/Neutral) y Settings > Your auction houses. Si solo juegas Horda, elige tu casa y desactiva las facciones que no uses: es lo que más reduce el crecimiento.
3. Si la previsión pasa de 20 GB/año, elige una carpeta de archivo en otro disco (Settings > Archive folder) **antes** de activar el archivado.
4. Tras la primera descarga, Maintenance muestra el resultado (movidos, pendientes, errores) y la carpeta de archivo contiene `manifest.jsonl` y `README.txt`. "Verify" comprueba los sha256.
5. Reserva mínima: el archivado no escribe si dejaría menos de 64 MB libres en el destino; en ese caso no mueve nada y lo reintenta.

## 7. Qué no cambia
Ningún algoritmo de precio ni estadística; tu configuración (salvo lo que elijas en §6); el formato de SavedVariables.

## 8. Reversión
1. **Si falla la app:** cierra la app, copia de vuelta `AuctionForever.exe` 2.0.572 (§2.2) y `config.json`. Las migraciones 32-34 son aditivas: la 2.0.572 ignora las columnas y tablas nuevas. Si la base de datos diera problemas, restaura la copia verificada de §2.1 (Maintenance > Restore o copiando el fichero, con la app cerrada).
2. **Si falla el addon:** cierra el juego y restaura las carpetas y los dos ficheros de SavedVariables de §2.3. No hay cambio de formato de SavedVariables.
3. **Los ficheros ya archivados** siguen en la carpeta de archivo con su manifiesto y README; no se pierden. La app 2.0.572 no los ve (los mostraría como descargas que faltan); se pueden devolver con "Restore" de la app nueva o copiándolos según el README.
4. **No uses `Update-AuctionForever.bat` para volver atrás:** instala siempre el más nuevo de main. Para una versión concreta hace falta su exe guardado.
5. **Código:** si hubiera que revertir main, sería `git revert -m 1 beec461` en una PR (una sola build nueva). Solo con tu autorización.
