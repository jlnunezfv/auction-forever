# Sesión de actualización guiada: app 2.0.619 + Price Broker Forever 2.13.0 + Scanner 1.10.0

Fecha de preparación: 20-12-2026. Main `beec461` (merge de #164). Horas en hora de España (UTC+1).

Este guion se ejecuta **juntos y solo cuando tú digas "empezamos"**. Hasta entonces no instalo nada ni cambio nada en tus datos o tu configuración. Cada etapa termina con una **comprobación**: si no sale lo esperado, paramos ahí y no seguimos.

---

## A. Lo que ya he visto en tus datos (solo lectura, 20-12 ~19:50)

Para preparar la sesión he leído, **sin modificar nada**, metadatos de la carpeta `D:\World of Warcraft\ADDON JLN AUCTION FOREVER` (tamaños, nombres de ficheros, la versión del esquema de la base de datos en modo inmutable y cuatro claves de la copia de ajustes de las 16:05). No he leído `config.json` ni ningún secreto.

### A.1 Parece que la actualización **ya ha empezado** en tu ordenador
| Señal | Qué significa |
|---|---|
| `history.db` está en el esquema **34**. La copia verificada de las **16:05** (`backups\history-20261220-160533.db`) está en el **31**. | Entre las 16:05 y las 19:50 se abrió una app que aplicó las migraciones 32-34, es decir, una app de la fase 1 (2.0.619 es la única build de main que las tiene). |
| En el registro de escrituras de `addon.db` aparecen la columna `armed_at` (migración 32) y los disparadores `lists_rev` (migración 34). | Lo mismo, confirmado en la segunda base de datos. |
| `addon-backup\PriceBrokerForever-20261220-191501` contiene Price Broker **2.12.0**. | A las **19:15** el botón "Install / update Price Broker Forever" de la app sustituyó la 2.12.0 y guardó una copia de la anterior. |
| No hay copia del Scanner de hoy. | El Scanner no se ha reinstalado (normal: 1.10.0 no cambia de código). |
| Último envío al addon a las 19:21: 1 mercado, 54.807 objetos, sin error. | Data.lua se generó con la app nueva. |

**Antes de empezar necesito que me confirmes si lo hiciste tú** (o tu segundo asesor). Si fue así, la sesión no instala nada otra vez: las etapas 5-7 pasan a ser **comprobaciones** de lo que ya está instalado, y la etapa 2 se centra en guardar la única copia anterior a las migraciones (ver A.3).

### A.2 Mercados que descargas
De la copia de ajustes de las 16:05: **solo Horda** (Alianza y Neutral desactivadas), reglas **PvE** (+ "other", que solo actúa si Blizzard crea un tipo nuevo de servidor), "Only my house" activado, intervalo 30 min. En `snapshots` solo hay descargas de tu casa **114** (461 ficheros desde el 01-12; 7 restos `.tmp` de 02-12 de las casas 113/115/120/124, 49 MB).

**No tienes mercados adicionales activados**, así que no hay nada que desactivar. Detalle y recomendación en la §C.

### A.3 Copias de seguridad que existen hoy
- `backups\history|addon|stats|settings-20261220-160533.*`: copia **verificada** ("check ok") de las 16:05, **anterior a las migraciones** (esquema 31). Es tu punto de vuelta atrás.
- **Ojo:** la app guarda solo las **3** copias verificadas más recientes (una al día). Esta copia se borrará sola hacia el **23-12**. La etapa 2 la saca a otra carpeta.
- `addon-backup\PriceBrokerForever-20261220-191501` y `OribosExchange-20261220-191501`: el addon 2.12.0 anterior.

### A.4 Archivado: tu política actual **no** es de tres días
En la copia de ajustes, `keep_snapshots_days` vale **0** ("never"). Por eso tienes 20 días de descargas en `snapshots` (con la app antigua y 3 días se habrían borrado). Hoy **no se archiva nada**.
Para aplicar "tres días" como quieres, hay que poner **3** en la etapa 8. Entonces el primer archivado moverá, con los datos de hoy, **372 ficheros, unos 1,12 GB** (más ~24 ficheros y ~65 MB por cada día que pase hasta la sesión).

---

## B. Guion de la sesión (10 etapas)

Material: el juego **cerrado**, la app abierta solo cuando se indica, un disco con al menos **20 GB libres** para las copias (≈ 9 GB la copia de las 16:05 + ≈ 8 GB las bases actuales) (tienes 296 GB libres en D:).

### Etapa 1. Identificar lo instalado
1. Abre la app. Mira el **título de la ventana**: anota la versión (esperado **2.0.619**; si pone 2.0.572 no se ha actualizado).
2. Settings > bloque de Price Broker Forever: anota la versión instalada y la "build" (esperado **2.13.0, build beec461**).
3. Settings > bloque del Scanner: anota versión y build (esperado **1.10.0**; build 658b924 o beec461, ambas valen: mismo código).
4. Settings > Files: anota la **carpeta de datos** y la **carpeta de copias**.
5. Cierra la app.

**Comprobación:** tengo las tres versiones y las dos carpetas. Con eso decido si las etapas 5-7 son instalación o comprobación.

### Etapa 2. Copia de seguridad completa
Crea `D:\AF-vuelta-atras-fase1\` y copia dentro (app y juego **cerrados**):
1. **Base de datos anterior a las migraciones:** los cuatro ficheros `backups\*-20261220-160533.*` (history, addon, stats, settings + `check-…json`). Unos 9 GB.
2. **Base de datos actual:** con la app cerrada, `history.db`, `addon.db`, `stats.db` (si existen ficheros `-wal`/`-shm`, cópialos también; con la app cerrada normalmente desaparecen).
3. **App:** la carpeta donde está `AuctionForever.exe`: el exe, `config.json`, `prefs.json` y, si existe, `AuctionForever.exe.old` (la versión anterior que deja el actualizador).
4. **Addons:** `Interface\AddOns\PriceBrokerForever`, `PriceBrokerForever_Data`, `OribosExchange`, `AuctionForeverScanner`, y la copia `addon-backup\PriceBrokerForever-20261220-191501` + `OribosExchange-20261220-191501`.
5. **SavedVariables:** `WTF\Account\<cuenta>\SavedVariables\PriceBrokerForever.lua` y `AuctionForeverScanner.lua` (y sus `.bak`).

**Comprobación:** compara tamaños: cada fichero copiado mide lo mismo que el original. Me dices el tamaño total de la carpeta.

### Etapa 3. Conservar lo necesario para volver atrás
1. **Exe 2.0.572:** si en la etapa 2 había `AuctionForever.exe.old`, renómbralo en la copia a `AuctionForever-2.0.572.exe`. Si no lo hay, descárgalo de GitHub (Actions, run del commit `e010d83`, artefacto `AuctionForever-windows` 17310235320): **caduca el 02-01-2027** y el actualizador nunca instala versiones antiguas.
2. **Price Broker 2.12.0:** ya está en la copia (`PriceBrokerForever-20261220-191501`).
3. **Scanner 1.10.0:** el mismo que tienes; no hace falta otra copia.

**Comprobación:** en `D:\AF-vuelta-atras-fase1\` hay un exe 2.0.572 que abre (no lo abras sobre tus datos; basta con ver sus "Propiedades > Detalles").

### Etapa 4. Espacio y volumen pendiente de archivar
| Qué | Hoy |
|---|---|
| Libre en D: | 296 GB de 932 GB |
| `history.db` / `addon.db` / `stats.db` | 4,6 / 2,5 / 0,75 GB |
| `snapshots` (descargas en bruto) | 1,4 GB, 20 días, ~65 MB/día |
| Pendiente de archivar con 3 días | 372 ficheros, 1,12 GB |
| `backups` | 34 GB (28 ficheros) |
| `work` (pruebas antiguas mías de sesiones anteriores) | 9,9 GB; se puede limpiar más adelante, no en esta sesión |

**Crecimiento real del archivo con solo tu casa:** ~65 MB/día ≈ **2 GB/mes ≈ 24 GB/año** (el informe 48 estimaba 10,5 GB/año; se queda corto porque cada descarga de tu casa pesa ~2,8 MB, no ~1,2 MB).

**Comprobación:** abre Propiedades de `snapshots` y dime el tamaño y nº de ficheros (debe ser parecido a 1,4 GB + lo descargado hasta ese día).

### Etapa 5. Actualización coordinada de app y addons
*Solo si la etapa 1 no dio ya 2.0.619 / 2.13.0.*
1. App: doble clic en `Update-AuctionForever.bat`. Debe decir "Newest build … (branch main, commit beec461)" y el SHA-256 `0fa81d267a2cbd7c86d4612c5fea797ad2b07e2c21de548e84a4dcbf47a95188`.
2. Abre la app y **no toques nada** hasta que termine "Preparing the database".
3. Settings > **Install / update Price Broker Forever**, y en el bloque del Scanner **Install / update addon**.

**Comprobación:** título 2.0.619; Settings muestra PB 2.13.0 build beec461; aparece una sola vez el aviso de la lista automática apagada; Settings > Flipping muestra las opciones de flips automáticos deshabilitadas con **LOCKED**.

### Etapa 6. Regenerar y comprobar Data.lua
1. Settings > **Send prices now**.
2. Espera el mensaje "Prices sent at HH:MM: … item(s) in 1 market(s)".

**Comprobación:** hora de ahora; **1 mercado** (PvE Horda); sin error. En la carpeta `PriceBrokerForever_Data`, `Data.lua` tiene fecha de ahora. (Yo puedo comprobar, si me lo autorizas en ese momento, que contiene `locked = true` y `marketSnapshotAt` sin abrirlo tú.)

### Etapa 7. Validar las migraciones de SQLite
1. Settings > Files > **Back up now**. Espera a que diga "check ok".
2. Maintenance > **Open log** y busca "Database updated to version 32", "33" y "34" (si la app ya se actualizó antes, estarán en el log de ese día).

**Comprobación:** la copia nueva dice "ok" (integridad completa de SQLite); las tres migraciones aparecen una vez cada una; no hay líneas "refused"/"failed". Las tres son aditivas: no cambian ni borran filas (comprueban el número de filas antes y después).

### Etapa 8. Primer archivado (política de 3 días)
1. Settings > Downloads > "Archive raw downloads after" = **3 days**. Deja "Archive folder" vacío (irá a `<datos>\archive\market-data`, misma unidad). **Save settings.**
2. Espera a la siguiente descarga (máximo 30 min) o pulsa la descarga manual.
3. Maintenance: mira el resultado del archivado.

**Comprobación:**
- Maintenance dice cuántos ficheros movió (esperado ~372 + los días transcurridos; si pasa de 500 o de ~60 s, el resto se mueve en la descarga siguiente).
- Existe `archive\market-data\manifest.jsonl` y `README.txt`.
- **Verify archive** termina sin errores (comprueba el SHA-256 de cada fichero).
- `snapshots` solo conserva los últimos 3 días; los 7 `.tmp` de 02-12 se quedan (solo se informan, nunca se borran).
- El tamaño libre de D: baja muy poco (es un traslado en la misma unidad).

### Etapa 9. Pruebas en el juego de la fase 1
Entra en el juego. Línea de carga esperada: `Price Broker Forever v2.13.0 (build beec461) loaded …`.

| # | Dónde | Qué hacer | Esperado | Cambio que comprueba |
|---|---|---|---|---|
| 1 | AF-Sell | Selecciona Earthroot (u otro objeto con objetivo de flip y sin ventas recientes) | Caja de precio **vacía** y "Checking live market..." hasta que responde la búsqueda; después WAIT. Nunca 145c/146c rellenado antes | R-01 / A2a |
| 2 | AF-Sell | Abre la cola de venta | Las entradas no traen precio de la app; el precio sale del análisis en vivo | A1 |
| 3 | AF-Buy | Una entrada manual tuya | Se puede pedir precio y comprar aunque los datos tengan más de 6 h (solo muestra la edad) | R-02 / A0 |
| 4 | AF-Buy | Si aparece una entrada automática antigua | **LOCKED**: Ask price y Confirm no hacen nada | Bloqueo #159 |
| 5 | App > Buy list | Vuelve a añadir una entrada comprada en parte con otro precio → Send → `/reload` | Las unidades que quedan no suben (100 autorizadas, 60 compradas → 40) | C1 / D-resave |
| 6 | App > Prepared for addon | — | "Automatic flips: locked"; candidatos retenidos con ese motivo | B1 + bloqueo |
| 7 | `/pbf status` | — | Repite la línea de carga con la build beec461 | Versión instalada |

No hace falta comprar ni publicar para 1, 2, 4, 6 y 7. Para 3 y 5 basta con llegar a la pantalla de confirmación y cancelar.

**Comprobación:** me pasas el resultado de cada fila (OK / diferente + captura). Con eso cierro la validación operativa de la fase 1.

### Etapa 10. Procedimiento de reversión
Solo si algo falla y tú lo decides.
0. **Antes de bajar de versión, resuelve cualquier compra abierta** en la pestaña Buy ("It arrived" / "It did not arrive"), con la versión que la abrió. Una compra abierta con una versión y respondida con otra puede descontar unidades que la otra nunca sumó (revisión 4 de B2a, P2-9). Después, abre la app y deja que importe.
1. **App:** cierra la app. Sustituye `AuctionForever.exe` por `AuctionForever-2.0.572.exe` (renombrado) y repón `config.json` de la etapa 2.
2. **Base de datos:**
   - Opción ligera: la 2.0.572 abre una base en esquema 34 (las migraciones solo añaden columnas/tablas que ignora). Úsala si el problema es solo de la app.
   - Opción completa: con la app cerrada, sustituye `history.db`, `addon.db`, `stats.db` por los de `backups\*-20261220-160533` copiados en la etapa 2 (esquema 31). **Pierdes lo importado después de las 16:05 del 20-12**; las descargas en bruto siguen en `snapshots`/archivo y el siguiente import del juego recupera lo que siga en SavedVariables.
3. **Addon:** con el juego cerrado, sustituye `Interface\AddOns\PriceBrokerForever` y `OribosExchange` por las copias `-20261220-191501`, y repón los SavedVariables de la etapa 2 (el formato no cambió).
4. **Archivado:** pon "Archive raw downloads after" en **never**. Lo ya archivado sigue en `archive\market-data` con su manifiesto; la 2.0.572 no lo ve. Para devolverlo, "Restore from archive" de la 2.0.619 o copiar según el README antes de bajar de versión.
5. **No uses `Update-AuctionForever.bat` para volver atrás:** siempre instala lo más nuevo de main.
6. **Código:** revertir main sería un `git revert -m 1 beec461` en una PR, solo con tu autorización.

---

## C. Mercados adicionales: utilidad y recomendación

**Situación:** solo descargas Horda PvE y solo tu casa (114). Alianza, Neutral y PvP están desactivados.

**Para qué servirían otros mercados en los algoritmos actuales:**
1. **Contracción hacia la región** (`shrink_kpis`): en objetos con pocas ventas, percentiles, suelo y probabilidades de venta se acercan a la estadística de la región, que es la **suma de todos los mercados descargados**. Con un solo mercado la región es tu mercado: no hay contracción hacia datos ajenos.
2. **Pestaña Spreads:** comprar aquí y vender en otra facción del mismo tipo de servidor. Sin otros mercados está vacía.
3. **Vistas de mercado** (Market, Data) de otras facciones.
Ni precios de venta, ni flips, ni crafting, ni compras usan otros mercados de otra forma.

**Qué pasaría si los activaras:**
- Cambiarían los precios de objetos con pocas ventas (contracción hacia una región con Alianza/Neutral): un cambio de algoritmo de hecho, que estropearía la comparación de la validación en curso (lectura del día 7, 25-12).
- Sin casa elegida para Alianza/Neutral se descargan **las 5 casas de cada facción**: hasta ×10 de disco y tiempo de estadísticas (≈ 100-145 GB/año de archivo).
- Data.lua crecería (más mercados) y tendría menos margen de constantes Lua.

**Recomendación:** **dejarlo como está** (solo Horda PvE, solo tu casa). No hay nada que desactivar. Solo tendría sentido activar otra facción si juegas allí, y entonces eligiendo tu casa en "Your auction houses" antes de la primera descarga.

**Hallazgo menor (no afecta a los algoritmos):** `latest\AuctionForeverData.lua` y `latest\eu_prices.json` conservan para siempre las casas de Alianza/Neutral y otras casas de Horda descargadas hasta el 02-12 ("keep houses from earlier runs"). La app no lee esos ficheros; solo se usan si se configura `addon_export_path` (está vacío). Queda anotado en el backlog de almacenamiento.
