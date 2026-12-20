# Revisión independiente — PR #151 (A0: antigüedad real de los datos, F9)

- **Rama:** `origin/claude/integrity-a0-freshness`
- **SHA revisado:** `1de3d93e4ce850e673f03875b3e27bc7f5fc4d6c`
- **Base del diff:** `origin/claude/integrity-b1-buy-list` (`6767342`) — solo se revisa el alcance de A0
- **Referencia:** informe 45, §16.2 F9, §16.3 (A0, decisión 5 parte, principio 1)

## Veredicto: **REQUEST CHANGES**

El núcleo es correcto y está bien hecho: `snapshot_at` lo escribe la propia ejecución (`pool.t_end` = máximo `taken_at` de las casas que leyó, dentro de la transacción de lectura única del sandbox), por mercado, nunca se busca después en la BD; NULL → desconocido; el export no envía hora si una sola fila es desconocida; el addon lo usa en barra, línea de carga, `/pbf`, Sell, `STALE_DATA`, Buy y diagnósticos; los cinco tests obligatorios existen y ejecutan `kpis.compute_kpis` real. La migración 33 es aditiva, idempotente y comprueba el número de filas.

Pero A0 deja **en la app** un segundo cálculo de "antigüedad de datos" que contradice F9 exactamente en los casos que F9 obliga a cubrir, y es el que gobierna la lista automática de flips (límite de 6 h, decisión 5). Ver P1-1.

## P0
Ninguno.

## P1

### P1-1 — La lista automática de flips sigue midiendo la antigüedad buscando escaneos en la BD (viola F9: "descargar sin recalcular" y "procedencia desconocida")
- `downloader/auction_forever/buylist.py:91-103` (`market_data_at`) y su uso en `buylist.py:188-193` → `auto_checks` (`buylist.py:132-137`, `AUTO_MAX_AGE_H = 6.0`, l. 45).
- `market_data_at` toma `MAX(snapshots.taken_at) WHERE taken_at <= computed_at`. `taken_at` es el `Last-Modified` de Blizzard (`downloader.py:556-559`), no la hora de descarga, así que un escaneo descargado **después** de que la ejecución leyera la BD tiene normalmente `taken_at < computed_at` y se cuenta como si la ejecución lo hubiera usado. Además, con filas previas a A0 (`snapshot_at` NULL) devuelve una hora "adivinada" en vez de desconocido.
- **Reproducido** en worktree propio (helpers de `tests/test_data_age_a0.py`): escaneos hasta T+9 h, ejecución en T+30 h, después se registra un escaneo de Alliance con `taken_at` T+29 h:
  - `item_kpis.snapshot_at` = T+9 h y `marketSnapshotAt` exportado = T+9 h (correcto);
  - `buylist.market_data_at` = **T+29 h** → la lista automática ve datos de 1 h cuando las cifras son de 21 h; un flip automático pasa el límite de 6 h.
  - Con `snapshot_at = NULL`: el export dice desconocido, `market_data_at` sigue dando T+29 h.
- Impacto económico: si el usuario reactiva la lista automática (desactivada por defecto por B1, lo que lo mantiene en P1 y no P0), se pueden exportar compras automáticas con `maxPrice` calculado sobre datos más viejos que el límite. También es la "vista veraz" de B1 la que muestra esa edad. Hay dos verdades distintas sobre la misma magnitud en app y addon.
- **Arreglo:** en A0, sustituir `market_data_at` por el `snapshot_at` de la fila (añadir `snapshot_at` al SELECT de `_flip_candidates`, `buylist.py:146-148`, y pasarlo por `broker_export._scan_of(snapshot_at, computed_at)`); `None` → retener con "Market data of unknown age". Eliminar la búsqueda en `snapshots`. Test: el escenario anterior (escaneo con `taken_at < computed_at` registrado tras la ejecución) y filas NULL deben dejar el flip retenido.

## P2

### P2-1 — Línea del informe de diagnóstico con texto erróneo (argumento extra)
- `addon/PriceBrokerForever/DiagUI.lua:592`: `ns.Data.AgeWords(ns.Data:MarketAge(nil, now))` expande `age, kind, at`; `at` cae en el parámetro `short`, así que para `scan`/`file` imprime "prices of PvE Horde data 3 days old" / "file 2.0 h old". **Arreglo:** `ns.Data.AgeWords((function(a, k) return a, k end)(ns.Data:MarketAge(nil, now)))` o capturar `local a, k = ...` antes; test sobre `DiagUI.Report`.

### P2-2 — Quedan comprobaciones de antigüedad basadas en `generatedAt` que afectan a trading/tests
- `addon/PriceBrokerForever/SyncUI.lua:326-331` (`data_old`, `affects = { "trading", "testing" }`, "prices … are only as new as this data"): tras reexportar datos viejos dice que están al día, en contradicción con la barra. 
- `addon/PriceBrokerForever/TestCenter.lua:718-723` (`app_data_age_max_h`): una precondición de prueba "datos de como mucho N h" pasa con precios viejos reexportados.
- El PR dice que solo quedan usos que "identifican el archivo"; estos dos miden edad de precios. **Arreglo:** usar `ns.Data:MarketAge()` (desconocido → falla/aviso) o reformular explícitamente como "file written".

### P2-3 — El Journal sigue guardando la hora de cálculo como `data_snapshot_at`
- `addon/PriceBrokerForever/Journal.lua:1797` (`r.ts = m.dataAt`) → `decisionjournal.py:326/353` columna `data_snapshot_at`. F9 cita explícitamente este punto. El PR lo difiere a D (declarado); aceptable, pero el nombre de columna miente hasta entonces. Sugerencia mínima: rellenar `r.ts` con `m.marketSnapshotAt` (nil si desconocido) ya en A0; `r.tc` ya guarda la hora de cálculo.

### P2-4 — Desfase de reloj convierte todo en "desconocido"
- `broker_export.py:265-277`: `_scan_of` descarta `snapshot_at > computed_at`. `taken_at` es hora del servidor de Blizzard y `computed_at` hora local; con el reloj del PC atrasado más que la latencia del `Last-Modified`, todos los mercados quedan "edad desconocida" (dirección segura, pero ruidosa y silenciosa). **Arreglo:** tolerancia pequeña (p. ej. 15 min) o `log.warning` cuando se descarta.

### P2-5 — Mercado con varias casas: la edad es la de la casa más reciente
- `kpis.py:262/271` (`t_end = max`). Conforme a F9 ("último escaneo usado"), pero si una casa del mercado lleva días sin descargar, el mercado parece fresco. Sugerencia: exportar también el escaneo más antiguo entre las casas usadas, o documentarlo en la sección 47 de la metodología.

### P2-6 — Guardas E0 de la app ahora casi tautológicas
- `downloader/tests/test_integrity_app.py:662-670`: `aged_market` escribe `snapshot_at=scan_at` y los tests F9 comprueban que se exporta ese mismo valor. La cobertura real está en `tests/test_data_age_a0.py` (ejecuta `compute_kpis`), así que no bloquea; pero `test_downloading_without_recomputing_does_not_rejuvenate` usa un escaneo con `taken_at` (T+40 h) posterior a la ejecución (T+30 h) y no cubre el caso realista `taken_at < computed_at` descargado después (el de P1-1). Añadirlo.

## Comprobaciones específicas pedidas
| Punto | Resultado |
|---|---|
| `snapshot_at` = escaneo usado por la ejecución, nunca uno posterior | Sí en `kpis.py:992-998, 1309-1310` (`Market.t_end` leído en la misma transacción del sandbox; HouseCache incluye `MAX(taken_at)` en la clave). **No** en `buylist.market_data_at` (P1-1). |
| Por mercado | Sí; `"all"` recibe `region_market.t_end` y no se exporta como mercado. |
| Desconocido → desconocido | Export y addon sí (`[?]`, tratado como stale, nunca fresco). Lista automática no (P1-1). |
| Addon: stale, `STALE_DATA`, Buy | Sí (`UI.lua:1838`, `UI.lua:2037-2041`, `Buy.lua:203-208`, `BuyUI.lua:756-760`, `DiagUI.lua:68-77`, `Core.lua:372-375`, `Data.lua:187-207`). Restos en P2-2. |
| Compatibilidad | App nueva + addon viejo: claves nuevas ignoradas, `formatVersion = 1`. App vieja + addon nuevo: `file`, etiquetado "exported … ago"; `dataAt = 0` → desconocido. App vieja sobre BD migrada: INSERT con nombres, columna NULL → desconocido con app nueva. Correcto. |
| Migración 33 | Aditiva, idempotente (comprueba columna), sin tabla → no hace nada, recuento de filas verificado, numeración 33 coherente con la pila (A1 = 32). Test desde BD v32 real. OK. |
| Metodología | Sección 47 en `methodology.py` y `docs/methodology.md`. OK (añadir P2-5 si se mantiene el máximo). |
| Texto UI en inglés | Sí. |
| Rollback | Plausible según el PR (columna nullable; 33 no reutilizable). |
| Cuerpo del PR | Cifras de tests coinciden. Falso/incompleto: "Not changed: … uses of generatedAt (they identify the file, not the data's age)" — `SyncUI data_old` y `TestCenter app_data_age_max_h` miden edad (P2-2); y "Never looked up afterwards among the DB scans" es cierto para el export pero no para la lista automática (P1-1). |

## Resultados de tests (worktree propio en `1de3d93`)
- App: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests` → **1494 passed, 8 xfailed** (coincide con el PR).
- Addon: `python -m unittest discover -s addon/tests` → **681 tests OK (expected failures=10)** (coincide).
- `ruff check auction_forever tests run.py` → limpio.
- Script de reproducción de P1-1 (fuera del repo): `market_data_at` = T+29 h frente a `snapshot_at`/`marketSnapshotAt` = T+9 h; con filas NULL, `market_data_at` = T+29 h frente a export desconocido.
