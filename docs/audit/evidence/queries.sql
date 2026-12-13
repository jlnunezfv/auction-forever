-- Q1 reappeared auctions: ended but seen again later
SELECT region, house_id, COUNT(*) AS n, SUM(outcome='sold') AS as_sold FROM auctions WHERE ended_at IS NOT NULL AND last_seen >= ended_at GROUP BY 1,2;
-- Q2 outcome mix and unknown weight
SELECT region, house_id, outcome, COUNT(*) AS auctions, SUM(quantity) AS units, AVG(p_sold) AS mean_p_sold, SUM(p_sold IS NULL AND outcome='unknown') AS no_clock FROM auctions WHERE ended_at IS NOT NULL GROUP BY 1,2,3;
-- Q3 share of 'with_sale' auctions coming only from unknown weight
SELECT region, house_id, SUM(with_sale) AS with_sale, SUM(ended) AS ended, SUM(genuine) AS genuine, SUM(unk_sold) AS unk_sold FROM kpi_daily GROUP BY 1,2;
-- Q4 gap-excluded endings
SELECT region, house_id, COUNT(*) AS ended, SUM(ended_at - last_seen > 7200) AS gap_excluded, SUM(CASE WHEN ended_at - last_seen > 7200 AND outcome='sold' THEN sold_quantity ELSE 0 END) AS gap_sold_units FROM auctions WHERE ended_at IS NOT NULL GROUP BY 1,2;
-- Q5 snapshot gaps
SELECT s.region, s.house_id, s.taken_at, s.taken_at - (SELECT MAX(p.taken_at) FROM snapshots p WHERE p.region=s.region AND p.house_id=s.house_id AND p.taken_at < s.taken_at) AS gap_s, s.auctions, s.new_auctions, s.ended_auctions FROM snapshots s ORDER BY gap_s DESC LIMIT 50;
-- Q6 suspicious count drops
SELECT s.region, s.house_id, s.taken_at, s.auctions, (SELECT p.auctions FROM snapshots p WHERE p.region=s.region AND p.house_id=s.house_id AND p.taken_at < s.taken_at ORDER BY p.taken_at DESC LIMIT 1) AS prev_auctions, s.ended_auctions FROM snapshots s WHERE s.ended_auctions > 0.3 * s.auctions;
-- Q7 cancel-flagged units inside sales_hourly
SELECT a.region, a.house_id, SUM(a.sold_quantity) AS sold_units_flagged_cancel FROM auctions a WHERE a.outcome='sold' AND a.cancel_signal IN ('relist','undercut') GROUP BY 1,2;
;
SELECT kind, part, cases, value, value2, detail, computed_at FROM kpi_checks WHERE kind IN ('sale_check','hidden_flow','promised') ORDER BY kind, cases DESC;
SELECT COUNT(*) AS posts_with_id, SUM(a.auction_id IS NULL) AS never_in_api FROM my_posts p LEFT JOIN auctions a ON a.region = p.region AND a.auction_id = p.auction_id WHERE p.auction_id IS NOT NULL;
SELECT outcome, COUNT(*) AS n, SUM(auction_id IS NULL) AS no_api_auction, SUM(COALESCE(gross, 0) = 0) AS no_gross, SUM(item_id IS NULL) AS no_item, SUM(house_id IS NULL) AS no_house, SUM(suffix != '') AS with_suffix FROM my_auction_results GROUP BY outcome;
SELECT a.character, a.mail_key, b.mail_key, a.received_at - b.received_at AS dt FROM my_auction_results a JOIN my_auction_results b ON a.region = b.region AND a.character = b.character AND a.outcome = b.outcome AND a.item_name IS b.item_name AND a.quantity IS b.quantity AND a.gross IS b.gross AND a.mail_key < b.mail_key AND ABS(a.received_at - b.received_at) <= 600;
SELECT r.character, r.mail_key, r.auction_id, s.seller FROM my_auction_results r JOIN addon_sellers s ON s.region = r.region AND s.house_id = r.house_id AND s.auction_id = r.auction_id WHERE LOWER(s.seller) NOT LIKE LOWER(r.character) || '%';
SELECT p.character, p.posted_at, p.item_id, a.item_id AS api_item, p.unit_price, a.unit_price AS api_unit, p.quantity, a.start_quantity, a.first_seen - p.posted_at AS first_seen_lag_s FROM my_posts p JOIN auctions a ON a.region = p.region AND a.auction_id = p.auction_id WHERE a.item_id != p.item_id OR a.unit_price != p.unit_price OR a.start_quantity != p.quantity;
SELECT COUNT(*) AS n, AVG(r.received_at - a.last_seen) / 3600.0 AS mail_after_last_seen_h, AVG(a.ended_at - r.received_at) / 3600.0 AS api_end_after_mail_h, SUM(r.received_at > a.ended_at) AS mail_after_api_end FROM my_auction_results r JOIN auctions a ON a.region = r.region AND a.house_id = r.house_id AND a.auction_id = r.auction_id WHERE r.outcome = 'sold';
SELECT COUNT(*) AS n, AVG(r.received_at - p.posted_at) / 3600.0 AS h_post_to_mail, AVG(a.ended_at - p.posted_at) / 3600.0 AS h_post_to_api_end FROM my_posts p JOIN my_auction_results r ON r.region = p.region AND r.auction_id = p.auction_id AND r.outcome = 'sold' JOIN auctions a ON a.region = p.region AND a.auction_id = p.auction_id;
SELECT status, COUNT(*) AS scans, SUM(auction_count > 0 AND COALESCE(rows_stored, 0) = 0) AS rows_lost, SUM(api_final) AS final FROM addon_scans GROUP BY status;
SELECT match, COUNT(*) AS rows_, SUM(quantity) AS units, SUM(item_string IS NULL OR instr(substr(item_string, 6), ':') = 0) AS no_item_info, SUM(seller != '') AS with_seller FROM addon_auctions GROUP BY match;
SELECT COUNT(*) AS matched, SUM((CASE a.time_left WHEN 'SHORT' THEN 0 WHEN 'MEDIUM' THEN 1 WHEN 'LONG' THEN 2 WHEN 'VERY_LONG' THEN 3 END) != x.time_left) AS tl_disagree, SUM(a.first_seen > s.started_at + 3600) AS api_first_seen_after_scan, SUM(a.last_seen < s.started_at - 3600) AS api_last_seen_before_scan FROM addon_auctions x JOIN addon_scans s ON s.scan_id = x.scan_id JOIN auctions a ON a.region = s.region AND a.house_id = s.api_house_id AND a.auction_id = x.auction_id WHERE x.match = 'matched';
SELECT x.auction_id, COUNT(DISTINCT x.seller) AS sellers FROM addon_auctions x WHERE x.match = 'matched' AND x.seller != '' GROUP BY 1 HAVING COUNT(DISTINCT x.seller) > 1;
SELECT character, posted_at, COUNT(*) AS posts_same_second FROM my_posts GROUP BY 1, 2 HAVING COUNT(*) > 1;
SELECT COUNT(*) AS sold_mails_without_post FROM my_auction_results r WHERE r.outcome = 'sold' AND NOT EXISTS (SELECT 1 FROM my_posts p WHERE p.region = r.region AND LOWER(p.character) = LOWER(r.character) AND p.item_id = r.item_id AND p.posted_at BETWEEN r.received_at - 26 * 3600 AND r.received_at + 600);
SELECT date(posted_at, 'unixepoch') AS day, character, COUNT(*) AS posts FROM my_posts GROUP BY 1, 2 ORDER BY posts DESC LIMIT 20;
SELECT COUNT(*) AS posts_with_id_pruned FROM my_posts p WHERE p.auction_id IS NOT NULL AND p.posted_at >= strftime('%s', 'now') - 30 * 86400 AND NOT EXISTS (SELECT 1 FROM auctions a WHERE a.region = p.region AND a.auction_id = p.auction_id);
SELECT COUNT(*) AS unknown_n, SUM(p_sold >= 0.999) AS p_one, SUM(p_sold IS NULL) AS no_clock, AVG(COALESCE(p_sold, -1)) AS avg_p FROM auctions WHERE outcome = 'unknown';
SELECT region, house_id, SUM(CASE WHEN gap > 7200 THEN gap ELSE 0 END) / 3600.0 AS gap_hours, (MAX(taken_at) - MIN(taken_at)) / 3600.0 AS span_hours FROM (SELECT region, house_id, taken_at, taken_at - LAG(taken_at) OVER (PARTITION BY region, house_id ORDER BY taken_at) AS gap FROM snapshots WHERE taken_at >= (SELECT MAX(taken_at) FROM snapshots) - 14 * 86400) GROUP BY 1, 2;
SELECT time_left, outcome, COUNT(*) AS n, SUM(quantity) AS units FROM auctions WHERE ended_at IS NOT NULL AND ended_at - last_seen <= 7200 GROUP BY 1, 2;
SELECT COUNT(*) AS undercut_flags, SUM(r.start_quantity != a.start_quantity) AS other_stack_size, SUM(r.start_quantity = 1 AND a.start_quantity > 1) AS ref_single FROM auctions a JOIN auctions r ON r.region = a.region AND r.house_id = a.house_id AND r.auction_id = a.cancel_ref WHERE a.cancel_signal = 'undercut';
SELECT character, item_id, COUNT(DISTINCT suffix) AS suffixes FROM my_posts GROUP BY 1, 2 HAVING COUNT(DISTINCT suffix) > 1;
SELECT 'main' AS file, name FROM main.sqlite_master WHERE name IN ('rec_journal', 'kpi_own_offsets', 'auction_bounds') UNION ALL SELECT 'stats', name FROM stats.sqlite_master WHERE name IN ('rec_journal', 'kpi_own_offsets', 'auction_bounds') UNION ALL SELECT 'addon', name FROM addon.sqlite_master WHERE name IN ('rec_journal', 'kpi_own_offsets', 'auction_bounds');
SELECT COUNT(*) AS undercut_or_relist_sold_units FROM auctions WHERE outcome = 'sold' AND cancel_signal IN ('relist', 'undercut');
SELECT SUM(sold) AS sales_hourly_sold FROM sales_hourly WHERE hour >= strftime('%s', 'now') - 14 * 86400;
SELECT s.region, s.house_id, SUM(k.unit_hours) FROM kpi_listed k JOIN snapshots s ON s.region = k.region AND s.house_id = k.house_id GROUP BY 1, 2 LIMIT 1;
SELECT r.at, r.item_id, r.rec_price, p.posted_at FROM rec_journal r JOIN my_posts p ON p.region = r.region AND p.item_id = r.item_id AND p.suffix = r.suffix AND r.at <= p.posted_at AND r.at >= p.posted_at - 86400 LIMIT 5;
