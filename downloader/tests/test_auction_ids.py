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
    assert migrations.apply(db.conn) == [21]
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
                            " collided FROM my_posts ORDER BY posted_at, unit_price").fetchall()
    clashes = db.conn.execute("SELECT fingerprint, reason, detail FROM my_post_collisions"
                              " ORDER BY fingerprint").fetchall()
    db.close()
    return news, posts, clashes


def test_two_identical_posts_in_one_second_are_both_kept(tmp_path):
    # through a SavedVariables import, as the game writes it
    f = log(post(T0, auction=1, match="same", seq=7), post(T0, auction=2, match="single", seq=8))
    news, posts, clashes = imported(tmp_path, f)
    assert news == [1]
    assert posts == [("", 8, 50, 1, "same", 7, 1)]          # its id is not trusted any more
    assert [c[0] for c in clashes] == ["|8|50|2|8#0"]
    assert '"auction_id": 2' in clashes[0][2] and '"seq": 8' in clashes[0][2]
    assert ownresults.trusted_id(dict(zip(("suffix", "duration_h", "deposit", "auction_id",
                                           "id_match", "seq", "collided"), posts[0]))) is None


def test_a_file_read_again_changes_nothing(tmp_path):
    f = log(post(T0, auction=1, match="same"), post(T0, auction=2, match="same"),
            post(T0 + 300, 1300, auction=3, match="single"))
    news, posts, clashes = imported(tmp_path, f, f, f)
    assert news == [2, 0, 0]
    assert len(posts) == 2 and len(clashes) == 1
    assert posts[0][-1] == 1 and posts[1][-1] is None


def test_same_key_but_another_duration_deposit_or_suffix_is_another_post(tmp_path):
    for n, other in enumerate((post(T0, duration=3), post(T0, deposit=80),
                               post(T0, suffix="of the Bear"))):
        (tmp_path / str(n)).mkdir()
        _news, posts, clashes = imported(tmp_path / str(n), log(post(T0)), log(other))
        assert len(posts) == 1 and posts[0][-1] == 1, other
        assert clashes and "different post with this key is stored" in clashes[0][1]


def test_identical_posts_with_different_ids_from_two_files(tmp_path):
    _news, posts, clashes = imported(tmp_path, log(post(T0, auction=1, match="single")),
                                     log(post(T0, auction=2, match="single")))
    assert posts[0][3] == 1 and posts[0][-1] == 1 and len(clashes) == 1


def test_a_post_imported_without_id_is_enriched_later(tmp_path):
    news, posts, clashes = imported(tmp_path, log(post(T0, seq=4)),
                                    log(post(T0, auction=11, match="single", seq=4)))
    assert news == [1, 0] and not clashes
    assert posts == [("", 8, 50, 11, "single", 4, None)]


def test_old_logs_imported_after_migration_21_are_classified(tmp_path):
    # no idMatch (Price Broker before 2.6.0): near another post -> lifo, else legacy
    _news, posts, _ = imported(tmp_path, log(post(T0, 1100, auction=2), post(T0 + 1, 1200, auction=1),
                                             post(T0 + H, 1300, auction=9)))
    assert [p[4] for p in posts] == ["lifo", "lifo", "legacy"]


# -- final review of PR 101: collisions keep everything and never collapse ----------------------
def _collisions(tmp_path):
    db = HistoryDB(tmp_path / "history.db")
    rows = db.conn.execute("SELECT fingerprint, reason, detail FROM my_post_collisions"
                           " ORDER BY fingerprint").fetchall()
    db.close()
    return [(fp, why, json.loads(d)) for fp, why, d in rows]


def test_a_collision_keeps_every_field_of_the_post(tmp_path):
    imported(tmp_path, log(post(T0, auction=1, match="single", seq=1)),
             log(post(T0, suffix="of the Bear", duration=3, deposit=80, auction=2,
                      match="fifo", seq=2)))
    (_fp, _why, detail), = _collisions(tmp_path)
    kept = detail["post"]
    assert set(kept) == {c.strip() for c in ownresults._POST_COLUMNS.split(",")}
    assert (kept["suffix"], kept["duration_h"], kept["deposit"], kept["auction_id"],
            kept["id_match"], kept["seq"], kept["market"], kept["character"]) == \
        ("of the Bear", 24, 80, 2, "fifo", 2, "pve_horde", "Tester")


def test_three_old_posts_with_one_key_and_different_ids_from_three_files(tmp_path):
    # no seq (Price Broker before 2.6.0), one post per file, each with its own id
    files = [log(post(T0, auction=a)) for a in (1, 2, 3)]
    news, posts, _ = imported(tmp_path, *files)
    assert news == [1, 0, 0]
    assert posts[0][3] == 1 and posts[0][-1] == 2              # kept, its id untrusted
    clashes = _collisions(tmp_path)
    assert sorted(c[2]["post"]["auction_id"] for c in clashes) == [2, 3]
    assert len({c[0] for c in clashes}) == 2
    # every file read again (any order): nothing new, nothing lost
    news, posts, _ = imported(tmp_path, files[2], files[0], files[1])
    assert news == [0, 0, 0] and posts[0][-1] == 2
    assert [c[:2] for c in _collisions(tmp_path)] == [c[:2] for c in clashes]


def test_a_colliding_post_that_gets_its_id_later_is_filled_in_not_lost(tmp_path):
    # the kept post (id 1) and a second post of the same key read before its id
    first = log(post(T0, auction=1, match="single", seq=1), post(T0, seq=2))
    later = log(post(T0, auction=1, match="single", seq=1),
                post(T0, auction=2, match="single", seq=2))
    news, posts, _ = imported(tmp_path, first, later, later, first)
    assert news == [1, 0, 0, 0]
    (fp, _why, detail), = _collisions(tmp_path)
    assert fp == "|8|50|2|2#0"
    assert detail["post"]["auction_id"] == 2 and detail["post"]["id_match"] == "single"
    assert detail["earlier"] == ["|8|50||2#0"]
    assert posts == [("", 8, 50, 1, "single", 1, 1)]


def test_an_uncertain_late_id_is_kept_as_evidence(tmp_path):
    # the kept post has id 1; two more posts of its key had no id yet. Then a
    # file shows id 7 for one of them: which one cannot be known, so the new
    # reading is kept beside them, nothing is overwritten (PR 5 reconciles)
    news, _posts, _ = imported(tmp_path, log(post(T0, auction=1), post(T0), post(T0)),
                               log(post(T0, auction=1), post(T0, auction=7)))
    clashes = _collisions(tmp_path)
    assert news == [1, 0]
    assert [c[0] for c in clashes] == ["|8|50|7|#0", "|8|50||#0", "|8|50||#1"]
    assert "identity uncertain" in clashes[0][1]
    assert clashes[0][2]["post"]["auction_id"] == 7


def test_identical_old_posts_that_get_an_id_are_filled_in(tmp_path):
    # three identical posts, then the same three with one id known: whichever
    # it is, they are alike, so the one left unmatched takes it
    news, _posts, _ = imported(tmp_path, log(post(T0), post(T0), post(T0)),
                               log(post(T0), post(T0), post(T0, auction=7)))
    assert news == [1, 0]
    assert [c[0] for c in _collisions(tmp_path)] == ["|8|50|7|#0", "|8|50||#0"]
