"""Report 45 B2a, PO R-07: full reversion of migration 35 on fictitious data,
with the real code of both versions (evidence, not part of the test suite).

    git archive beec461 downloader | tar -x -C /tmp/old
    python r07_downgrade.py /tmp/old/downloader /tmp/r07

1. the app before B2a (beec461, schema 34) stores a 2.13 purchase;
2. B2a migrates (35) and imports purchases made after it, two of them identical
   in the same second, twice;
3. the app before B2a opens the database again and imports the same file twice;
4. B2a opens it again and imports once more.
Expected: every step opens, 4 rows, nothing doubled, integrity ok."""
import importlib, json, shutil, sqlite3, subprocess, sys, textwrap
from pathlib import Path

NEW = str(Path(__file__).resolve().parents[4] / "downloader")
OLD = sys.argv[1]
work = Path(sys.argv[2]) / "w"; shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
NOW = 1_767_225_600; G = 10000

def run(code_dir, script):
    r = subprocess.run([sys.executable, "-c", textwrap.dedent(script)], cwd=code_dir,
                       capture_output=True, text=True, env={"PYTHONPATH": code_dir, "PATH": "/usr/bin:/bin"})
    print(f"--- {code_dir} rc={r.returncode}\n{r.stdout.strip()}\n{r.stderr.strip()[-1500:]}")
    return r

DB = str(work / "history.db")
buy = lambda uid, at, qty=10, auto=True: {"at": at, "itemID": 2589, "quantity": qty, "unitPrice": G,
    "source": "flip", "market": "pve_horde", "character": "Tester", "id": uid, "resolvedAt": at + 5,
    "auto": auto, "total": qty * G, "intentId": "auto:x"}
log = [buy("A:1", NOW - 7200), buy("A:2", NOW - 3600), buy("A:3", NOW - 3600),  # A:2/A:3 identical, same second
       {"at": NOW - 9000, "itemID": 2592, "quantity": 1, "unitPrice": 50 * G, "source": "list",
        "market": "pve_horde", "character": "Tester"}]                         # a 2.13 row without id
(work / "log.json").write_text(json.dumps(log))

# 1. a database made by the app before B2a (schema 34), with one purchase
run(OLD, f"""
from auction_forever.history import HistoryDB
from auction_forever import ownresults, migrations
import json
from pathlib import Path; db = HistoryDB(Path({DB!r})); log = json.load(open('{work}/log.json'))
ownresults.import_broker(db.conn, {{'buyLog': [log[3]]}}, 'eu', now={NOW}); db.conn.commit()
print('old schema', migrations.version(db.conn), 'rows', db.conn.execute('select count(*) from my_buys').fetchone()[0])
""")
# 2. B2a opens it (migration 35) and imports purchases made after the migration
run(NEW, f"""
from auction_forever.history import HistoryDB
from auction_forever import ownresults, migrations, autospend
import json
from pathlib import Path; db = HistoryDB(Path({DB!r})); log = json.load(open('{work}/log.json'))
ownresults.import_broker(db.conn, {{'buyLog': log}}, 'eu', now={NOW}); db.conn.commit()
ownresults.import_broker(db.conn, {{'buyLog': log}}, 'eu', now={NOW}); db.conn.commit()   # re-import
print('B2a schema', migrations.version(db.conn), 'rows', db.conn.execute('select count(*) from my_buys').fetchone()[0],
      'spent', autospend.spent(db.conn, 'eu', {NOW}))
print(db.conn.execute('select buy_uid, bought_at, quantity from my_buys order by bought_at, buy_uid').fetchall())
""")
# fourth review P2-6: my_buys lives in addon.db: keep both files
shutil.copy(DB, work / "after_b2a.db")
if (work / "addon.db").exists():
    shutil.copy(work / "addon.db", work / "after_b2a_addon.db")
# 3. back to the app before B2a, same SavedVariables re-imported twice
run(OLD, f"""
from auction_forever.history import HistoryDB
from auction_forever import ownresults, migrations
import json
from pathlib import Path; db = HistoryDB(Path({DB!r})); log = json.load(open('{work}/log.json'))
print('downgraded opens, schema', migrations.version(db.conn))
from auction_forever.dbfiles import schema_of
w = schema_of(db.conn, 'my_buys')
print('indexes', w, sorted(r[0] for r in db.conn.execute(f"select name from {{w}}.sqlite_master where type='index' and tbl_name='my_buys'")))
ownresults.import_broker(db.conn, {{'buyLog': log}}, 'eu', now={NOW}); db.conn.commit()
ownresults.import_broker(db.conn, {{'buyLog': log}}, 'eu', now={NOW}); db.conn.commit()
print('rows', db.conn.execute('select count(*) from my_buys').fetchone()[0],
      db.conn.execute('select coalesce(buy_uid, "-"), bought_at, quantity from my_buys order by bought_at').fetchall())
print('integrity', db.conn.execute('pragma integrity_check').fetchone()[0])
""")
# 4. forward again to B2a
run(NEW, f"""
from auction_forever.history import HistoryDB
from auction_forever import ownresults, migrations, autospend
import json
from pathlib import Path; db = HistoryDB(Path({DB!r})); log = json.load(open('{work}/log.json'))
ownresults.import_broker(db.conn, {{'buyLog': log}}, 'eu', now={NOW}); db.conn.commit()
print('B2a again schema', migrations.version(db.conn), 'rows', db.conn.execute('select count(*) from my_buys').fetchone()[0],
      'spent', autospend.spent(db.conn, 'eu', {NOW}))
print(db.conn.execute('select coalesce(buy_uid, "-"), bought_at, quantity from my_buys order by bought_at').fetchall())
print('integrity', db.conn.execute('pragma integrity_check').fetchone()[0])
""")
