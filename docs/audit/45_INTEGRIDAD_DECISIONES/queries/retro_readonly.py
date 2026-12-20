"""Retrospectiva SOLO LECTURA (sección 9 de INFORME_INTEGRIDAD.md).

Uso (sobre COPIAS, nunca sobre la carpeta real):
    python -I retro_readonly.py <carpeta_con_copias> <carpeta_salida> [region=eu] [home=pve_horde]

<carpeta_con_copias> contiene history.db, stats.db, addon.db y, si existen, sus -wal
(copiar el -wal junto a su .db ANTES de abrir; sin -shm). Las copias se abren con mode=ro:
SQLite aplica el -wal en memoria y no escribe nada. Escribe sólo en <carpeta_salida>:
retro.json (todas las consultas + la reevaluación PR #148 + resultados de flips).
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[4] / "downloader"))   # código de main e010d83

SQL = Path(__file__).with_name("retrospectiva.sql")


def connect(copies: Path) -> sqlite3.Connection:
    def uri(p: Path) -> str:
        return f"file:{p.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri(copies / "history.db"), uri=True)
    for name in ("stats", "addon"):
        f = copies / f"{name}.db"
        if f.exists():
            conn.execute(f"ATTACH DATABASE ? AS {name}", (uri(f),))
    conn.execute("PRAGMA query_only = ON")
    return conn


def queries() -> list[tuple[str, str]]:
    text = SQL.read_text(encoding="utf-8")
    parts = re.split(r"^-- name: (\w+)\s*$", text, flags=re.M)
    return [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts), 2)]


def run_sql(conn, region: str) -> dict:
    out = {}
    for name, sql in queries():
        try:
            cur = conn.execute(sql, {"region": region})
            cols = [c[0] for c in cur.description]
            out[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
        except sqlite3.Error as exc:
            out[name] = {"error": str(exc)}
    return out


def houses_of(conn, region: str, market: str) -> list[int]:
    from auction_forever import markets
    return [h for (h,) in conn.execute(
        f"SELECT h.house_id FROM houses h WHERE h.region = ? AND {markets.MARKET_SQL} = ?",
        (region, market))]


def pr148(conn, region: str, rows: list[dict]) -> list[dict]:
    """¿Habría bloqueado flipsupport (PR #148) cada compra automática, con los datos de
    entonces? Aproximación: ventana que acaba en la compra, casas del mercado (todas las de
    ese tipo y facción), unidades = las compradas, reventa = target_price."""
    from auction_forever import flipsupport
    out = []
    for r in rows:
        houses = houses_of(conn, region, r["market"]) if r.get("market") else []
        if not houses:
            out.append({**r, "state": "sin_casas"})
            continue
        try:
            s = flipsupport.check(conn, region, houses, (r["item_id"], r["suffix"] or ""),
                                  int(r["bought_at"]), int(r["bought_at"]), int(r["quantity"]),
                                  int(r["target_price"]))
            out.append({**r, "state": s.state, "units_at_target": s.units_at_target,
                        "units_sold": s.units_sold, "median": s.median_price,
                        "coverage": round(s.coverage, 3)})
        except sqlite3.Error as exc:
            out.append({**r, "state": f"error: {exc}"})
    return out


def flips(conn, region: str, home: str) -> dict:
    """Resultados de flips por origen (flipresults.load, el mismo cálculo que My flips)."""
    from auction_forever import flipresults
    res = flipresults.load(conn, region, home, days=3650)
    by: dict = {}
    for f in res.flips:
        k = f.get("buy_for") or "?"
        a = by.setdefault(k, {"flips": 0, "cost": 0, "result_closed_loss": 0, "deposits": 0,
                              "pending_cost_left": 0, "pending": 0, "status": {}})
        a["flips"] += 1
        a["cost"] += f.get("cost") or 0
        a["deposits"] += f.get("deposits") or 0
        a["status"][f["status"]] = a["status"].get(f["status"], 0) + 1
        if f["status"] in ("loss", "unsold") and (f.get("result") or 0) < 0:
            a["result_closed_loss"] += f["result"]
        if f["status"] == "pending" and f.get("units"):
            left = f.get("left") or 0
            a["pending_cost_left"] += int(left * (f.get("cost") or 0) / max(1, f["units"]))
            a["pending"] += 1
    return by


def main(copies: str, out_dir: str, region: str = "eu", home: str = "pve_horde") -> None:
    started = time.time()
    conn = connect(Path(copies))
    report = {"generated_at": int(started), "region": region, "home": home,
              "code": "main e010d83", "sql": run_sql(conn, region)}
    q7 = report["sql"].get("Q7_flip_compras_para_pr148")
    if isinstance(q7, list):
        report["pr148"] = pr148(conn, region, q7)
    try:
        report["flips_by_origin"] = flips(conn, region, home)
    except Exception as exc:   # informe parcial antes que nada
        report["flips_by_origin"] = {"error": repr(exc)}
    conn.close()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "retro.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(f"retro.json written in {time.time() - started:.1f} s")


if __name__ == "__main__":
    main(*sys.argv[1:])
