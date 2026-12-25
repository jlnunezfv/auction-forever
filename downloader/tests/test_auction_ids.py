"""PR 4 (finding A5-04): the auction id of a post says how sure it is, and a
guessed id never pairs a post with its mail."""

import json

from auction_forever import migrations, ownresults, sellresults
from auction_forever.history import HistoryDB

T0 = 1767225600
H = 3600


def saved(match_a, match_b):
    def post(at, price, auction, match):
        extra = f', ["idMatch"] = "{match}"' if match else ""
        return (f'{{ ["at"] = {at}, ["itemID"] = 2589, ["quantity"] = 5, ["unitPrice"] = {price},'
                f' ["duration"] = 2, ["market"] = "pve_horde", ["character"] = "Tester",'
                f' ["status"] = "posted", ["auctionID"] = {auction}{extra} }},')
    # the game's ids came swapped: the 1100 post got the id of the 1200 auction
    return ('PriceBrokerForeverDB = { ["postLog"] = { ' + post(T0, 1100, 2, match_a)
            + post(T0 + 1, 1200, 1, match_b) + ' } }').encode()


def mail(conn, auction_id, unit):
    conn.execute(
        "INSERT INTO my_auction_results (region, character, mail_key, received_at, outcome,"
        " item_id, quantity, unit_price, gross, cut, imported_at, auction_id) VALUES"
        " ('eu', 'Tester', ?, ?, 'sold', 2589, 5, ?, ?, NULL, 0, ?)",
        (f"m{auction_id}", T0 + H, unit, unit * 5, auction_id))


def sold_by_price(tmp_path, match_a, match_b):
    db = HistoryDB(tmp_path / "history.db")
    ownresults.import_broker(db.conn, ownresults.read_broker(saved(match_a, match_b)), "eu", now=T0)
    mail(db.conn, 2, 1200)   # the 1200 auction sold (its real id is 2)
    db.conn.commit()
    res = sellresults.load(db.conn, "eu", now=T0 + 2 * H)
    rows = db.conn.execute("SELECT unit_price, auction_id, id_match FROM my_posts"
                           " ORDER BY unit_price").fetchall()
    db.close()
    return {p["unit_price"]: p["sold"] for p in res.posts}, rows


def test_import_keeps_how_the_id_was_matched(tmp_path):
    _sold, rows = sold_by_price(tmp_path, "fifo", "fifo")
    assert rows == [(1100, 2, "fifo"), (1200, 1, "fifo")]   # kept as sent, marked unsure


def test_a_guessed_id_does_not_pair_the_mail(tmp_path):
    sold, _ = sold_by_price(tmp_path, "fifo", "fifo")
    assert sold == {1100: 0, 1200: 5}   # paired by price, not by the swapped id


def test_a_sure_id_pairs_the_mail(tmp_path):
    sold, _ = sold_by_price(tmp_path, "single", "single")
    assert sold == {1100: 5, 1200: 0}   # the id is trusted (here it was wrong on purpose)


def test_trusted_id():
    for sure in ("single", "same", "legacy"):
        assert ownresults.trusted_id({"auction_id": 5, "id_match": sure}) == 5
        assert ownresults.trusted_id({"auction_id": 5, "id_match": sure, "collided": 1}) is None
    # review P1-11: no evidence (None) is not trusted either
    for unsure in ("fifo", "foreign", "lifo", None):
        assert ownresults.trusted_id({"auction_id": 5, "id_match": unsure}) is None


def test_migration_21_marks_old_ids_and_changes_nothing_else(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    ownresults.import_broker(db.conn, ownresults.read_broker(saved(None, None)), "eu", now=T0)
    ownresults.import_broker(db.conn, ownresults.read_broker(log(post(T0 + 5 * H, 1300, auction=9))),
                             "eu", now=T0)
    db.conn.execute("UPDATE my_posts SET id_match = NULL")
    db.conn.execute("UPDATE meta SET value='20' WHERE key='schema_version'")
    db.conn.commit()
    before = db.conn.execute("SELECT posted_at, item_id, quantity, unit_price, auction_id"
                             " FROM my_posts ORDER BY unit_price").fetchall()
    assert migrations.apply(db.conn) == [21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35]
    rows = db.conn.execute("SELECT unit_price, auction_id, id_match FROM my_posts"
                           " ORDER BY unit_price").fetchall()
    # the two posts a second apart: 'lifo' (ids may be swapped); the lone one: 'legacy'
    assert rows == [(1100, 2, "lifo"), (1200, 1, "lifo"), (1300, 9, "legacy")]
    assert db.conn.execute("SELECT posted_at, item_id, quantity, unit_price, auction_id"
                           " FROM my_posts ORDER BY unit_price").fetchall() == before
    db.close()


# -- review P1-11: posts that share the my_posts key -------------------------------------------
def post(at, price=1100, qty=5, item=2589, suffix="", duration=2, deposit=50, auction=None,
         match=None, seq=None, char="Tester"):
    parts = [f'["at"] = {at}', f'["itemID"] = {item}', f'["quantity"] = {qty}',
             f'["unitPrice"] = {price}', f'["duration"] = {duration}', f'["deposit"] = {deposit}',
             f'["character"] = "{char}"', '["status"] = "posted"', '["market"] = "pve_horde"']
    if suffix:
        parts.append(f'["suffix"] = "{suffix}"')
    if auction:
        parts.append(f'["auctionID"] = {auction}')
    if match:
        parts.append(f'["idMatch"] = "{match}"')
    if seq:
        parts.append(f'["seq"] = {seq}')
    return "{ " + ", ".join(parts) + " },"


def log(*posts):
    return ("PriceBrokerForeverDB = { [\"postLog\"] = { " + " ".join(posts) + " } }").encode()


def imported(tmp_path, *files):
    db = HistoryDB(tmp_path / "history.db")
    news = [ownresults.import_broker(db.conn, ownresults.read_broker(f), "eu", now=T0)[0]
            for f in files]
    posts = db.conn.execute("SELECT suffix, duration_h, deposit, auction_id, id_match, seq,"
                            " collided, ident FROM my_posts"
                            " ORDER BY posted_at, unit_price, ident").fetchall()
    clashes = db.conn.execute("SELECT fingerprint, reason, detail FROM my_post_collisions"
                              " ORDER BY fingerprint").fetchall()
    db.close()
    return news, posts, clashes


# PR 5: posts that share character, second, item, units and price are each a post
def test_two_identical_posts_in_one_second_are_both_kept(tmp_path):
    # through a SavedVariables import, as the game writes it
    f = log(post(T0, auction=1, match="same", seq=7), post(T0, auction=2, match="single", seq=8))
    news, posts, clashes = imported(tmp_path, f)
    assert news == [2] and not clashes
    # two post numbers: the posts cannot be confused, each id stands
    assert posts == [("", 8, 50, 1, "same", 7, None, "s7.0"),
                     ("", 8, 50, 2, "single", 8, None, "s8.0")]
    # review P0-13: a post number alone never makes the id of a collided post sure
    assert ownresults.trusted_id({"auction_id": 1, "id_match": "same", "seq": 7,
                                  "collided": 1}) is None


def test_a_file_read_again_changes_nothing(tmp_path):
    f = log(post(T0, auction=1, match="same"), post(T0, auction=2, match="same"),
            post(T0 + 300, 1300, auction=3, match="single"))
    news, posts, clashes = imported(tmp_path, f, f, f)
    assert news == [3, 0, 0] and not clashes
    assert [p[-2:] for p in posts] == [(1, "n.0"), (1, "n.1"), (None, "n.0")]
    # without a post number two posts of one key may have swapped ids: not trusted
    assert ownresults.trusted_id({"auction_id": 1, "id_match": "same", "collided": 1}) is None


def test_same_key_but_another_duration_deposit_or_suffix_is_another_post(tmp_path):
    for n, other in enumerate((post(T0, duration=3), post(T0, deposit=80),
                               post(T0, suffix="of the Bear"))):
        (tmp_path / str(n)).mkdir()
        news, posts, clashes = imported(tmp_path / str(n), log(post(T0)), log(other))
        assert news == [1, 1] and len(posts) == 2 and not clashes, other
        assert [p[-2:] for p in posts] == [(1, "n.0"), (1, "n.1")]


def test_identical_posts_with_different_ids_from_two_files(tmp_path):
    news, posts, _ = imported(tmp_path, log(post(T0, auction=1, match="single")),
                              log(post(T0, auction=2, match="single")))
    assert news == [1, 1] and [p[3] for p in posts] == [1, 2]


def test_a_post_imported_without_id_is_enriched_later(tmp_path):
    news, posts, clashes = imported(tmp_path, log(post(T0, seq=4)),
                                    log(post(T0, auction=11, match="single", seq=4)))
    assert news == [1, 0] and not clashes
    assert posts == [("", 8, 50, 11, "single", 4, None, "s4.0")]


def test_old_logs_imported_after_migration_21_are_classified(tmp_path):
    # no idMatch (Price Broker before 2.6.0): near another post -> lifo, else legacy
    _news, posts, _ = imported(tmp_path, log(post(T0, 1100, auction=2), post(T0 + 1, 1200, auction=1),
                                             post(T0 + H, 1300, auction=9)))
    assert [p[4] for p in posts] == ["lifo", "lifo", "legacy"]


def test_three_old_posts_with_one_key_and_different_ids_from_three_files(tmp_path):
    # no seq (Price Broker before 2.6.0), one post per file, each with its own id
    files = [log(post(T0, auction=a)) for a in (1, 2, 3)]
    news, posts, _ = imported(tmp_path, *files)
    assert news == [1, 1, 1]
    assert [(p[3], p[6], p[7]) for p in posts] == [(1, 2, "n.0"), (2, 2, "n.1"), (3, 2, "n.2")]
    # every file read again (any order): nothing new, nothing changed
    news, again, clashes = imported(tmp_path, files[2], files[0], files[1])
    assert news == [0, 0, 0] and again == posts and not clashes


def test_a_post_that_gets_its_id_later_is_filled_in(tmp_path):
    first = log(post(T0, auction=1, match="single", seq=1), post(T0, seq=2))
    later = log(post(T0, auction=1, match="single", seq=1),
                post(T0, auction=2, match="single", seq=2))
    news, posts, clashes = imported(tmp_path, first, later, later, first)
    assert news == [2, 0, 0, 0] and not clashes
    assert posts == [("", 8, 50, 1, "single", 1, None, "s1.0"),
                     ("", 8, 50, 2, "single", 2, None, "s2.0")]


def test_an_uncertain_late_id_is_kept_as_evidence(tmp_path):
    # the stored posts: id 1 and two more of its key with no id yet. Then a
    # file shows id 7 for one of the two: which one cannot be told, so the
    # reading is kept as evidence, nothing is overwritten
    news, posts, _ = imported(tmp_path, log(post(T0, auction=1), post(T0), post(T0)),
                              log(post(T0, auction=1), post(T0, auction=7)))
    assert news == [3, 0]
    assert [p[3] for p in posts] == [1, None, None]
    clashes = _collisions(tmp_path)
    assert [c[0] for c in clashes] == ["|8|50|7||#0"]
    assert "identity uncertain" in clashes[0][1] and clashes[0][2]["post"]["auction_id"] == 7
    assert [p[6] for p in posts] == [3, 3, 3]          # 2 other posts + 1 evidence each
    # read again: the same evidence, nothing more
    news, again, _ = imported(tmp_path, log(post(T0, auction=1), post(T0, auction=7)))
    assert news == [0] and again == posts and len(_collisions(tmp_path)) == 1


def test_identical_old_posts_that_get_an_id_are_filled_in(tmp_path):
    # three identical posts, then the same three with one id known: the two
    # read without id match two of them, so the one left takes the id
    news, posts, clashes = imported(tmp_path, log(post(T0), post(T0), post(T0)),
                                    log(post(T0), post(T0), post(T0, auction=7)))
    assert news == [3, 0] and not clashes
    assert [p[3] for p in posts] == [None, None, 7]


def test_identity_across_characters_resets_and_restored_backups(tmp_path):
    # two characters (or two installations: another account folder counts
    # from 1 again) with the same post number never meet: the character is
    # in the key
    news, posts, _ = imported(tmp_path, log(post(T0, seq=1, char="A"), post(T0, seq=1, char="B")))
    assert news == [2]
    # a restored backup counts again from an older number: the same number
    # with another listing time, deposit or auction id is another post
    (tmp_path / "r").mkdir()
    news, posts, clashes = imported(tmp_path / "r", log(post(T0, auction=5, seq=3)),
                                    log(post(T0, auction=6, seq=3)),
                                    log(post(T0, deposit=70, seq=3)))
    assert news == [1, 1, 1] and not clashes
    assert [p[-1] for p in posts] == ["s3.0", "s3.1", "s3.2"]


def _collisions(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    rows = db.conn.execute("SELECT fingerprint, reason, detail FROM my_post_collisions"
                           " ORDER BY fingerprint").fetchall()
    db.close()
    return [(fp, why, json.loads(d)) for fp, why, d in rows]


# -- migration 22: the posts PR 4 kept in my_post_collisions become posts ----------------------
def _v21_db(tmp_path):
    """A database as PR 4 left it: my_posts keyed without ident, three posts
    kept in my_post_collisions (two posts of their own, one uncertain)."""
    db = HistoryDB(tmp_path / "history.db")
    c = db.conn
    c.execute("DROP TABLE my_posts")
    c.execute(migrations.MY_POSTS_V22.format(schema="main").replace("my_posts_v22", "my_posts")
              .replace("    ident       TEXT NOT NULL DEFAULT 'n.0',\n", "")
              .replace(", unit_price, ident)", ", unit_price)"))
    cols = ", ".join(migrations.V22_COLUMNS)
    kept = ("eu", "Tester", T0, 2589, "", "Linen", 5, 1100, 24, 50, None, "pve_horde", "R", T0 - 9,
            None, None, None, None, None, None, 1, 1, "single", 1, 3)
    c.execute(f"INSERT INTO my_posts ({cols}) VALUES ({','.join('?' * 25)})", kept)
    lone = kept[:2] + (T0 + H,) + kept[3:21] + (9, "legacy", None, None)
    c.execute(f"INSERT INTO my_posts ({cols}) VALUES ({','.join('?' * 25)})", lone)
    c.execute("ALTER TABLE my_post_collisions RENAME TO old_c")
    c.execute("CREATE TABLE my_post_collisions AS SELECT region, character, posted_at, item_id,"
              " quantity, unit_price, fingerprint, reason, detail, imported_at FROM old_c")
    c.execute("DROP TABLE old_c")
    fields = [f.strip() for f in ownresults._POST_COLUMNS.split(",")]

    def clash(fp, why, **changes):
        p = dict(zip(fields, kept[:24]))
        p.update(changes)
        c.execute("INSERT INTO my_post_collisions VALUES (?,?,?,?,?,?,?,?,?,?)",
                  ("eu", "Tester", T0, 2589, 5, 1100, fp, why, json.dumps({"post": p}), T0 - 5))
    clash("of the Bear|24|50|2|2#0", "a different post with this key is stored",
          suffix="of the Bear", auction_id=2, seq=2, deposit=50, name="Linen of the Bear")
    clash("|8|50|3|#0", "another post of the same file has this key",
          duration_h=8, auction_id=3, id_match="fifo", seq=None)
    clash("|24|50|7|#0", "may be the same post as 2 stored ones (identity uncertain: kept,"
          " to reconcile in PR 5)", auction_id=7, seq=None)
    c.execute("UPDATE meta SET value='21' WHERE key='schema_version'")
    c.commit()
    return db


def test_migration_22_makes_the_kept_collisions_posts_and_keeps_the_evidence(tmp_path):
    db = _v21_db(tmp_path)
    before = db.conn.execute("SELECT * FROM my_posts ORDER BY posted_at").fetchall()
    assert migrations.apply(db.conn) == [22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35]
    c = db.conn
    rows = c.execute("SELECT suffix, name, duration_h, auction_id, id_match, seq, imported_at,"
                     " market, realm, ident, collided FROM my_posts"
                     " ORDER BY posted_at, ident").fetchall()
    assert rows == [
        ("", "Linen", 8, 3, "fifo", None, T0 - 9, "pve_horde", "R", "n.0", 3),
        # s1 and s2 cannot be confused (two numbers): each counts n.0 and the evidence
        ("", "Linen", 24, 1, "single", 1, T0 - 9, "pve_horde", "R", "s1.0", 2),
        ("of the Bear", "Linen of the Bear", 24, 2, "single", 2, T0 - 9, "pve_horde", "R",
         "s2.0", 2),
        ("", "Linen", 24, 9, "legacy", None, T0 - 9, "pve_horde", "R", "n.0", None)]
    # every stored row is unchanged but for collided and its ident
    after = {r[:24] for r in c.execute("SELECT * FROM my_posts")}
    assert {r[:24] for r in before} <= after
    marks = c.execute("SELECT fingerprint, reconciled FROM my_post_collisions"
                      " ORDER BY fingerprint").fetchall()
    assert marks == [("of the Bear|24|50|2|2#0", 1), ("|24|50|7|#0", None), ("|8|50|3|#0", 1)]
    report = json.loads(c.execute("SELECT value FROM meta WHERE key='posts_v22_report'")
                        .fetchone()[0])
    assert report == {"posts_before": 2, "collisions": 3, "made_posts": 2, "evidence": 1,
                      "already": 0, "posts_after": 4}
    # a file with those posts read again changes nothing
    f = log(post(T0, auction=1, match="single", seq=1, duration=3),
            post(T0, suffix="of the Bear", duration=3, auction=2, match="single", seq=2))
    assert ownresults.import_broker(c, ownresults.read_broker(f), "eu", now=T0)[0] == 0
    assert c.execute("SELECT COUNT(*) FROM my_posts").fetchone()[0] == 4
    # and the migration does not run twice: version 22 is stored
    assert migrations.apply(c) == []
    db.close()


# -- PR 5 review P0-13: the result never depends on the order of the file ------------------
def _rows_of(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    posts = db.conn.execute("SELECT ident, auction_id, id_match, seq, collided FROM my_posts"
                            " ORDER BY ident").fetchall()
    clashes = db.conn.execute("SELECT fingerprint, reconciled FROM my_post_collisions"
                              " ORDER BY fingerprint").fetchall()
    db.close()
    return posts, clashes


def test_reconciliation_does_not_depend_on_the_order_of_the_file(tmp_path):
    """Stored A (seq 17, id 1001) and B (seq 17, id 1002); a file with A, B
    and C (seq 17, no id yet). A and B match exactly first; C is a third
    entry of the same file, so a third post, in every order."""
    from itertools import permutations
    a = post(T0, auction=1001, match="single", seq=17)
    b = post(T0, auction=1002, match="single", seq=17)
    c = post(T0, seq=17)
    results = set()
    for n, order in enumerate(permutations((a, b, c))):
        here = tmp_path / str(n)
        here.mkdir()
        imported(here, log(a), log(b))            # stored: A and B (two installations)
        news, _posts, _ = imported(here, log(*order), log(*reversed(order)), log(*order))
        assert news == [1, 0, 0], order
        results.add(repr(_rows_of(here)))
    assert len(results) == 1
    posts, clashes = _rows_of(tmp_path / "0")
    # the same number three times: none of the three ids can be trusted
    assert [(p[0], p[1], p[4]) for p in posts] == [("s17.0", 1001, 2), ("s17.1", 1002, 2),
                                                   ("s17.2", None, 2)]
    assert not clashes


def test_overlapping_backups_keep_every_reading_in_every_order(tmp_path):
    """Files from overlapping backups: one with A and B, one with C (read
    before its id). Which reading becomes the stored post depends on which
    file came first (the first import has nothing to compare with), but in
    every order: every reading is kept (as a post or as evidence), nothing
    is merged on a guess, no id is trusted, and reading the files again
    changes nothing. A residual limit, documented in docs/audit/14."""
    from itertools import permutations
    a = post(T0, auction=1001, match="single", seq=17)
    b = post(T0, auction=1002, match="single", seq=17)
    c = post(T0, seq=17)
    seen = set()
    for n, files in enumerate(permutations((log(a, b), log(b, a), log(c)))):
        here = tmp_path / str(n)
        here.mkdir()
        imported(here, *files)
        once = _rows_of(here)
        imported(here, *files)
        assert _rows_of(here) == once                      # read again: no change
        db = HistoryDB(here / "history.db")
        readings = sorted(
            [(r[0], r[1]) for r in db.conn.execute("SELECT auction_id, seq FROM my_posts")]
            + [(json.loads(d)["post"]["auction_id"], json.loads(d)["post"]["seq"])
               for (d,) in db.conn.execute("SELECT detail FROM my_post_collisions")],
            key=repr)
        trusted = db.conn.execute(f"SELECT COUNT(*) FROM (SELECT {ownresults.TRUSTED_ID}"
                                  " FROM my_posts) WHERE auction_id IS NOT NULL").fetchone()[0]
        db.close()
        assert trusted == 0
        seen.add(repr(readings))
    assert seen == {repr(sorted([(1001, 17), (1002, 17), (None, 17)], key=repr))}


def test_a_later_import_downgrades_a_legacy_id(tmp_path):
    # alone, the old id is 'legacy'; a later file shows another post 30 s after it
    _n, posts, _ = imported(tmp_path, log(post(T0, 1100, auction=5)))
    assert posts[0][4] == "legacy"
    _n, posts, _ = imported(tmp_path, log(post(T0 + 30, 1300, auction=6)))
    assert [p[4] for p in posts] == ["lifo", "lifo"]


def test_two_realms_one_character_name(tmp_path):
    def on(realm, auction):
        return post(T0, auction=auction).replace('["market"]', f'["realm"] = "{realm}", ["market"]')
    news, posts, clashes = imported(tmp_path, log(on("Ashbringer", 1), on("Bloodfang", 2)),
                                    log(on("Bloodfang", 2)))
    assert news == [2, 0] and not clashes
    assert [p[6] for p in posts] == [None, None]     # different realms: not confused
