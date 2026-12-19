# Audit evidence scripts (Phase 0)

Throwaway scripts the specialist reviews used to demonstrate findings. They are
kept so every claim in `docs/audit/` can be re-run. They are not part of the
app, are not run by CI, and never write to a database.

* They assume the repository at `/home/user/auction-forever`; change the path
  at the top of a script to run it elsewhere.
* Run them with `python3 -I <script>` from any directory (the `-I` flag stops
  Python from importing files from the script's own folder).
* `demo_lua.py` needs `lupa` (`pip install lupa==2.8`), like the addon tests.
* `queries.sql` are the read-only SQL checks of `specialist/A2_*.md`; the ones
  that were run on the real backup are reproduced by
  `python -m auction_forever.dataquality <backups folder> <stamp>`.

| Script | Finding(s) |
|---|---|
| demo_py.py, demo_lua.py, demo_dur.py, demo_reserve.py, demo_rec.py, demo_export.py | A1-01..A1-28 (pricing chain) |
| reappear.py, salecheck.py, queries.sql | A2-01, A2-03 and the A2 data checks |
| power.py, hash.py, hash2.py, peek.py | A3 (A/B power, assignment, peeking) |
| sample_size.py | Phase 0 review: sample size per economic metric (04 §4.3) |
| examples.py, sim_hl.py, sim_sigma.py, sim_z.py, sess.py | A4 (selector, Kelly, flip signal, sessions) |
| exp_consts.py | A5-13 (Lua constant limit) |
| 44_flipsupport/ (claude-recon.py, claude-pit.py, claude-eval.py, claude-eval2.py, claude-fs-check.py, claude-e2e.py + JSON results, discarded register) | 44 (flip resale price without recent support, Earthroot) |
