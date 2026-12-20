-- Investigación retrospectiva (sección 9 de INFORME_INTEGRIDAD.md).
-- SOLO LECTURA, sobre COPIAS de history.db + stats.db + addon.db (+ sus -wal) abiertas con
-- mode=ro (no immutable=1: immutable ignora el -wal y perdería escrituras recientes).
-- Esquema de main e010d83. :region = 'eu'. Precios en cobre. Fechas unix UTC.
-- Cada consulta tiene una etiqueta "-- name: Qx" que usa retro_readonly.py.

-- name: Q0_cobertura
-- Desde cuándo hay evidencia de cada fuente (los recuentos anteriores a esto no existen).
SELECT 'dj_decision' AS fuente, COUNT(*) AS filas, MIN(at) AS desde, MAX(at) AS hasta FROM dj_decision WHERE region = :region
UNION ALL SELECT 'rec_journal', COUNT(*), MIN(at), MAX(at) FROM rec_journal WHERE region = :region
UNION ALL SELECT 'my_posts', COUNT(*), MIN(posted_at), MAX(posted_at) FROM my_posts WHERE region = :region
UNION ALL SELECT 'my_buys(no paper)', COUNT(*), MIN(bought_at), MAX(bought_at) FROM my_buys WHERE region = :region AND paper = 0
UNION ALL SELECT 'my_buy_tries', COUNT(*), MIN(tried_at), MAX(tried_at) FROM my_buy_tries WHERE region = :region
UNION ALL SELECT 'kpi_snapshots', COUNT(*), MIN(computed_at), MAX(computed_at) FROM kpi_snapshots WHERE region = :region
UNION ALL SELECT 'sync_publish_log', COUNT(*), MIN(written_at), MAX(written_at) FROM sync_publish_log;

-- name: Q1_posts_precio_cola
-- Publicaciones cuyo precio vino de Sell queue (código APP_QUEUE_PRICE). COTA INFERIOR: el
-- addon guarda como mucho 3 códigos y pone primero USER_*/STALE_DATA (Journal.lua Codes).
SELECT COUNT(*) AS decisiones, SUM(action_qty) AS unidades,
       SUM(CAST(action_price AS INTEGER) * action_qty) AS valor_publicado_cobre,
       SUM(action = 'POST') AS registradas_como_seguidas, SUM(action = 'OVERRIDE') AS overrides,
       MIN(at) AS primera, MAX(at) AS ultima
FROM dj_decision WHERE region = :region AND reasons LIKE '%APP_QUEUE_PRICE%';

-- name: Q2_cola_vs_referencias
-- Cada publicación con precio de cola frente a (a) la recomendación de la app vigente en ese
-- momento (rec_journal, última fila <= at; ojo: rec_journal sólo se escribe en exportaciones
-- automáticas) y (b) el precio "base" en vivo (cheapest - step, si la búsqueda había terminado).
WITH q AS (
  SELECT d.decision_id, d.at, d.market, d.item_id, d.suffix, d.action_price, d.action_qty,
         d.baseline_price, d.units_below, d.data_age_s, d.data_generated_at,
         (SELECT MAX(r.at) FROM rec_journal r WHERE r.region = d.region AND r.market = d.market
            AND r.item_id = d.item_id AND r.suffix = d.suffix AND r.at <= d.at) AS rj_at
  FROM dj_decision d WHERE d.region = :region AND d.reasons LIKE '%APP_QUEUE_PRICE%')
SELECT q.*, r.rec_price, r.sell_floor, r.sell_when, r.min_now, r.p50,
       q.at - q.rj_at AS edad_rec_s,
       ROUND(1.0 * q.action_price / NULLIF(r.rec_price, 0), 3) AS ratio_vs_rec_app,
       ROUND(1.0 * q.action_price / NULLIF(q.baseline_price, 0), 3) AS ratio_vs_vivo,
       CASE WHEN r.sell_when IN ('later', 'days', 'queue') THEN 1 ELSE 0 END AS app_decia_wait,
       CASE WHEN q.baseline_price IS NOT NULL AND r.sell_floor IS NOT NULL
             AND q.baseline_price < r.sell_floor THEN 1 ELSE 0 END AS addon_habria_dicho_wait_suelo,
       CASE WHEN r.sell_floor IS NOT NULL AND q.action_price < r.sell_floor THEN 1 ELSE 0 END AS bajo_suelo
FROM q LEFT JOIN rec_journal r ON r.region = :region AND r.market = q.market
  AND r.item_id = q.item_id AND r.suffix = q.suffix AND r.at = q.rj_at
ORDER BY q.at;

-- name: Q3_resumen_cola
-- Agregados de Q2: cuántas difieren > 15 % de cada referencia y cuántas pudieron saltarse un Wait.
WITH q AS (
  SELECT d.*, (SELECT MAX(r.at) FROM rec_journal r WHERE r.region = d.region AND r.market = d.market
            AND r.item_id = d.item_id AND r.suffix = d.suffix AND r.at <= d.at) AS rj_at
  FROM dj_decision d WHERE d.region = :region AND d.reasons LIKE '%APP_QUEUE_PRICE%'),
j AS (SELECT q.*, r.rec_price, r.sell_floor, r.sell_when FROM q LEFT JOIN rec_journal r
      ON r.region = :region AND r.market = q.market AND r.item_id = q.item_id
      AND r.suffix = q.suffix AND r.at = q.rj_at)
SELECT COUNT(*) AS total,
       SUM(rec_price IS NULL) AS sin_referencia_app,
       SUM(rec_price > 0 AND ABS(1.0 * action_price / rec_price - 1) > 0.15) AS difiere_15pct_app,
       SUM(baseline_price > 0 AND ABS(1.0 * action_price / baseline_price - 1) > 0.15) AS difiere_15pct_vivo,
       SUM(sell_when IN ('later', 'days', 'queue')) AS app_wait_tiempo,
       SUM(baseline_price < sell_floor) AS wait_suelo_probable,
       SUM(action_price < sell_floor) AS publicadas_bajo_suelo
FROM j;

-- name: Q4_compras_auto
-- Compras hechas desde la sección automática del Buy tab (buy_for = 'flip'). buy_for NULL =
-- importadas antes de que la app lo guardara: origen desconocido (no se cuentan como auto).
SELECT COALESCE(buy_for, 'desconocido') AS origen, COUNT(*) AS compras, SUM(quantity) AS unidades,
       SUM(quantity * unit_price) AS coste_cobre, MIN(bought_at) AS desde, MAX(bought_at) AS hasta
FROM my_buys WHERE region = :region AND paper = 0 GROUP BY 1;

-- name: Q5_compras_auto_grado
-- Grado (A/B/C) de la foto diaria del día de la compra (kpi_snapshots: UNA foto por día; es una
-- aproximación: la exportación que se usó pudo venir de otra ejecución del mismo día).
SELECT COALESCE(s.grade, 'sin foto') AS grado, COUNT(*) AS compras, SUM(b.quantity) AS unidades,
       SUM(b.quantity * b.unit_price) AS coste_cobre
FROM my_buys b LEFT JOIN kpi_snapshots s ON s.region = b.region AND s.scope = b.market
  AND s.item_id = b.item_id AND s.suffix = b.suffix AND s.day = b.bought_at / 86400
WHERE b.region = :region AND b.paper = 0 AND b.buy_for = 'flip' GROUP BY 1;

-- name: Q6_compras_edad_dato
-- Edad del dato de la app en cada intento de compra que acabó en compra (my_buy_tries.data_at:
-- hora del dato de mercado de la entrada). Tramos: <6 h, 6-24 h, >24 h.
SELECT kind, CASE WHEN data_at IS NULL THEN 'desconocida'
                  WHEN tried_at - data_at < 6 * 3600 THEN '<6h'
                  WHEN tried_at - data_at < 24 * 3600 THEN '6-24h' ELSE '>24h' END AS edad,
       COUNT(*) AS compras_ok
FROM my_buy_tries WHERE region = :region AND result = 'bought' GROUP BY 1, 2 ORDER BY 1, 2;

-- name: Q7_flip_compras_para_pr148
-- Lista de compras auto a re-evaluar con flipsupport.check en su momento (retro_readonly.py).
SELECT b.id, b.market, b.item_id, b.suffix, b.bought_at, b.quantity, b.unit_price, b.target_price
FROM my_buys b WHERE b.region = :region AND b.paper = 0 AND b.buy_for = 'flip'
  AND b.target_price > 0 ORDER BY b.bought_at;

-- name: Q8_depositos_cola
-- Depósitos perdidos (expirada/cancelada) de publicaciones con precio de cola, según dj_outcome
-- (última versión por decisión y horizonte mayor). Sólo cuenta lo que la reconciliación vio.
WITH o AS (SELECT region, decision_id, MAX(horizon_h) AS h FROM dj_outcome WHERE region = :region
           GROUP BY 1, 2),
last AS (SELECT x.* FROM dj_outcome x JOIN o ON o.region = x.region AND o.decision_id = x.decision_id
         AND o.h = x.horizon_h WHERE x.version = (SELECT MAX(version) FROM dj_outcome y
           WHERE y.region = x.region AND y.decision_id = x.decision_id AND y.horizon_h = x.horizon_h))
SELECT COUNT(*) AS decisiones_con_outcome, SUM(l.deposit_lost) AS deposito_perdido_cobre,
       SUM(l.sold_qty) AS vendidas, SUM(l.expired_qty) AS expiradas, SUM(l.held_qty) AS retenidas,
       SUM(l.state = 'provisional') AS provisionales
FROM dj_decision d JOIN last l ON l.region = d.region AND l.decision_id = d.decision_id
WHERE d.region = :region AND d.reasons LIKE '%APP_QUEUE_PRICE%';

-- name: Q9_publicaciones_data_lua
-- Exportaciones escritas / fallidas (la app sólo sabe que escribió el fichero, no que se cargó).
SELECT outcome, COUNT(*) AS n, MIN(written_at) AS desde, MAX(written_at) AS hasta
FROM sync_publish_log GROUP BY 1;
