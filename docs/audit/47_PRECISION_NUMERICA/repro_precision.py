#!/usr/bin/env python3
"""Informe 47 (precisión numérica): reproducción de cada hallazgo.

Ejecuta las funciones REALES de producción (app Python y, con lupa/Lua 5.1, las
funciones del addon extraídas tal cual de sus ficheros) con entradas extremas
y compara con una referencia de alta precisión (decimal con 60 dígitos o
log-espacio con expm1/log1p). No modifica nada.

Uso:  python3 repro_precision.py [/ruta/al/worktree]   (por defecto /home/user/wt/r2)
"""
from __future__ import annotations

import math
import re
import sys
from decimal import Decimal, getcontext
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/home/user/wt/r2")
sys.path.insert(0, str(ROOT / "downloader"))
getcontext().prec = 60

from auction_forever import flipping, kpis, matrisk, sellmodel as sm, survival  # noqa: E402
from auction_forever import gearprice, broker_export, analysis  # noqa: E402

ROWS: list[tuple] = []


def D(x) -> Decimal:
    return Decimal(repr(x)) if isinstance(x, float) else Decimal(x)


def rel(obs, ref) -> str:
    try:
        if ref == 0:
            return "abs=%.3g" % abs(float(obs))
        return "%.3g" % abs((float(obs) - float(ref)) / float(ref))
    except (TypeError, ValueError, OverflowError):
        return "n/a"


def row(fid, where, inp, obs, ref, note=""):
    ROWS.append((fid, where, inp, obs, ref, note))
    print(f"[{fid}] {where} | {inp} | observado={obs!r} | referencia={ref!r} | err_rel={rel(obs, ref) if isinstance(obs, (int, float)) and isinstance(ref, (int, float, Decimal)) else '-'} {note}")


# ---------------------------------------------------------------- P0: el prototipo
def poisson_tail_naive(k, lam):
    t = math.exp(-lam)            # exp(-1000) = 0.0: todos los términos salen 0
    s = 0.0
    for i in range(k):
        s += t
        t *= lam / (i + 1)
    return 1 - s


def poisson_tail_ref(k, lam):
    """P(X >= k) con decimal (60 dígitos), suma en log-espacio hacia arriba."""
    lam = D(lam)
    # suma de la cola superior: terms i >= k hasta que sean despreciables
    term = (-lam + D(k) * lam.ln() - D(math.lgamma(k + 1))).exp()  # pmf(k) aprox (lgamma float)
    # recalcula pmf(k) exactamente con decimal
    lf = sum(D(i).ln() for i in range(1, k + 1)) if k > 0 else D(0)
    term = (-lam + D(k) * lam.ln() - lf).exp()
    tot, i = D(0), k
    while True:
        tot += term
        i += 1
        term = term * lam / D(i)
        if term < tot * D("1e-40") or i > k + 100000:
            break
    return tot


print("== P0 (prototipo, no producción): poissonTail ingenuo")
try:
    obs = poisson_tail_naive(2000, 1000)
except OverflowError as e:
    obs = f"OverflowError {e}"
row("P0", "prototipo poissonTail(k, lam)", "k=2000, lam=1000", obs, float(poisson_tail_ref(2000, 1000)),
    "exp(-1000)=0.0 -> 1 - 0 = 1")

# ---------------------------------------------------------------- F1: kpis 1 - exp(-h t)
print("\n== F1 kpis.py:937-938 sell_prob = 1 - exp(-h*t)")
for h in (1e-18, 1e-12, 1e-9, 1e-6, 0.5, 1e3, 1e308):
    obs = 1 - math.exp(-h * 8)          # expresión literal de kpis.py:937
    ref = -(D(-h) * 8).exp() + 1 if h < 1e6 else Decimal(1)
    row("F1", "kpis.py:937", f"h={h:g}/h, t=8 h", obs, float(ref))

# ---------------------------------------------------------------- F2: undercut_chance
print("\n== F2 sellmodel.py:926 undercut_chance = 1 - exp(-ln2/m*60*H)")
for m, hrs in ((1e12, 2), (1e9, 2), (1e6, 8), (30, 8), (1e-12, 8)):
    obs = sm.undercut_chance(m, hrs)
    x = D(2).ln() / D(m) * 60 * hrs
    ref = 1 - (-x).exp()
    row("F2", "sellmodel.py:926", f"m={m:g} min, H={hrs} h", obs, float(ref))

# ---------------------------------------------------------------- F3: survival hazard
print("\n== F3 survival.py:64-76 Hazard.prob (producto de (1-h)^share, 1 - surv)")


def hazard_ref(hz: survival.Hazard, x, hours):
    c = hz.coef
    lin = D(c[3]) * D(x[0]) + D(c[4]) * D(x[1]) + D(c[5]) * D(x[2])
    hs = [1 / (1 + (-(D(c[j]) + lin)).exp()) for j in range(3)]
    log_s = D(0)
    for (lo, hi), h in zip(survival.INTERVALS, hs):
        if hours <= lo:
            break
        share = min(D(1), (D(hours) - lo) / (hi - lo))
        log_s += share * (1 - h).ln()
    if hours > survival.INTERVALS[-1][1]:
        lo, hi = survival.INTERVALS[-1]
        log_s += (D(hours) - hi) / (hi - lo) * (1 - hs[-1]).ln()
    return 1 - log_s.exp()


hz = survival.Hazard([-1.0, -2.0, -2.5, -1.5, -1.0, 0.2])
cases = [
    ("stack enorme, demanda 0", (1e12, 1e6, 0.0, 5.0)),
    ("cola 1e9 uds, demanda 1/día", (1e9, 10, 1.0, 5.0)),
    ("normal", (100, 20, 200, 1.0)),
    ("demanda enorme, precio bajo", (0, 1, 1e9, 0.2)),
]
for name, (ahead, qty, daily, r) in cases:
    x = survival.features(ahead, qty, daily, r)
    for hrs in (2, 24, 72):
        row("F3", "survival.py:76", f"{name}, x={tuple(round(v, 2) for v in x)}, {hrs} h",
            hz.prob(x, hrs), float(hazard_ref(hz, x, hrs)))
# NaN de entrada
x = survival.features(float("nan"), 1, 1, 1)
row("F3b", "survival.py:40", "ahead=NaN", hz.prob(x, 8), "NaN (propagado, no ocultado)")
x = survival.features(10, 1, 1, float("nan"))
row("F3c", "survival.py:41", "r=NaN (min/max con NaN primero)", x[1], "NaN", "min(max(nan,.2),5) devuelve nan: no se oculta")
x = survival.features(10, 1, 1, 0.0)
row("F3d", "survival.py:41", "r=0.0 (precio 0)", x[1], math.log(0.2), "`r or 1.0`: un r=0 se lee como r=1 (precio normal)")

# ---------------------------------------------------------------- F4: logit/logistic
print("\n== F4 sellmodel.py:133-142 logit (recorte 1e-4) / logistic")
for p in (0.0, 1e-9, 1e-4, 0.5, 1 - 1e-9, 1.0):
    row("F4", "sellmodel.py:134", f"logistic(logit({p:g}))", sm.logistic(sm.logit(p)), p,
        "recorte [1e-4, 1-1e-4]")
for x in (-1000.0, -745.2, 1000.0, float("nan")):
    row("F4b", "sellmodel.py:138", f"logistic({x})", sm.logistic(x), float(1 / (1 + (-D(x)).exp())) if x == x else "nan")
row("F4c", "sellmodel.py:134", "logit(nan)", sm.logit(float("nan")), "nan", "max(p,1e-4) con p=nan devuelve nan: no se oculta")

# ---------------------------------------------------------------- F5: gearprice._expit
print("\n== F5 gearprice.py:75 _expit = 1/(1+exp(-x)) sin forma estable")
for x in (-50.0, -709.0, -710.0, -1000.0):
    try:
        obs = gearprice._expit(x)
    except OverflowError as e:
        obs = f"OverflowError({e})"
    row("F5", "gearprice.py:76", f"_expit({x})", obs, float(1 / (1 + (-D(x)).exp())))
raw = gearprice._logit(1.0) - gearprice._logit(0.0)          # |raw| máximo (línea 261)
reach = gearprice._logit(1.0) + raw                           # + _logit(prior) máximo
row("F5b", "gearprice.py:259-268", "rango alcanzable de x = _logit(prior)+offset",
    f"[{-reach:.2f}, {reach:.2f}]", "no llega a -709", "_logit recorta a [0.005,0.995]; |offset| <= |raw|")

# ---------------------------------------------------------------- F6: Kaplan-Meier
print("\n== F6 sellmodel.py:931-962 kaplan_meier con pesos fraccionarios")
worst = (0.0, None)
for ws in ([0.1, 0.2, 0.3], [0.1] * 7, [0.7, 0.1, 0.2], [1 / 3] * 3, [0.3, 0.6, 0.1]):
    ev = [(float(i + 1), True, w) for i, w in enumerate(ws)]   # todas vendidas
    out = sm.kaplan_meier(ev, at=(len(ws) + 1,))
    v = out[len(ws) + 1]
    row("F6", "sellmodel.py:958", f"todas vendidas, pesos={ws}", v, 1.0,
        "debe ser exactamente 1" + (" (>1!)" if v > 1 else " (<0!)" if v < 0 else ""))
# grueso: el residuo at_risk tras restar en coma flotante
ev = [(1.0, False, 0.1), (2.0, False, 0.2), (3.0, True, 0.3)]
row("F6b", "sellmodel.py:957-959", "censura 0.1+0.2, venta 0.3", sm.kaplan_meier(ev, at=(4,))[4], 1.0)

# ---------------------------------------------------------------- F7: Wilson
print("\n== F7 flipping.py:182-189 wilson_low / kpis.py:189-194 wilson_width")


def wilson_low_ref(p, n, z):
    p, n, z = D(p), D(n), D(z)
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * (p * (1 - p) / n + z * z / (4 * n * n)).sqrt()
    return max(D(0), (c - r) / d)


for p, n in ((1e-9, 1e12), (1e-6, 1e9), (0.5, 3), (0.999999, 1e9), (0.0, 1e15)):
    row("F7", "flipping.py:189", f"wilson_low(p={p:g}, n={n:g}, z=1.645)",
        flipping.wilson_low(p, n, 1.645), float(wilson_low_ref(p, n, 1.645)))

# ---------------------------------------------------------------- F8: normal_cdf / FDR
print("\n== F8 flipping.py:192 normal_cdf (erfc, estable en la cola baja)")
for z in (-5.0, -20.0, -38.0, -40.0):
    naive = 0.5 * (1 + math.erf(z / math.sqrt(2)))
    row("F8", "flipping.py:193", f"Phi({z})", flipping.normal_cdf(z), f"ingenuo erf: {naive!r}",
        "erfc evita 1-erf; por debajo de -38 se va a 0.0 (subdesbordamiento, sin efecto en BH)")

# ---------------------------------------------------------------- F9: matrisk spread
print("\n== F9 matrisk.py:142 spread = sqrt(1 - R^(2d))")
for d in (1e-12, 1e-6, 1.0, 1e6):
    ref = (1 - D(matrisk.REVERSION) ** (2 * D(d))).sqrt() if d < 1e5 else Decimal(1)
    row("F9", "matrisk.py:142", f"days={d:g}", matrisk.spread(d), float(ref))

# ---------------------------------------------------------------- F10: Gamma-Poisson suavizado
print("\n== F10 analysis.py:478-488 smoothed_velocity (Gamma-Poisson lineal)")
rates = {"_items": {1: "c"}, "c": 2.0}
for v, w in ((1e12, 1e-9), (0.0, 1e9), (1e-300, 1e300), (3.0, 168.0)):
    obs = analysis.smoothed_velocity({"velocity_per_hour": v}, rates, 1, w)
    H = D(analysis.SMOOTH_HOURS)
    ref = (D(v) * D(w) + H * D(2)) / (D(w) + H)
    row("F10", "analysis.py:488", f"v={v:g}/h, window={w:g} h", obs, float(ref))

# ---------------------------------------------------------------- F11: cubos de precio (floor de log)
print("\n== F11 sellmodel.py:78-80 r_bucket = floor(log(price/p50)/log 1.02)")
bad = []
p50 = 10_000
for k in range(-40, 120):
    exact = Decimal(p50) * Decimal("1.02") ** k
    if exact == exact.to_integral_value():
        price = int(exact)
        if sm.r_bucket(price, p50) != k:
            bad.append((price, k, sm.r_bucket(price, p50)))
# precios enteros justo en la frontera: busca precios cuyo cubo float difiere del exacto
mism = 0
for price in range(5_000, 40_000):
    exact_k = int(((D(price) / p50).ln() / D("1.02").ln()).to_integral_value(rounding="ROUND_FLOOR"))
    if exact_k != sm.r_bucket(price, p50):
        mism += 1
        print(f"   precio={price}: cubo exacto={exact_k}, r_bucket={sm.r_bucket(price, p50)}")
row("F11", "sellmodel.py:80", "precios enteros 5000..39999, p50=10000", f"{mism} cubos distintos del exacto", 0,
    "10404 = 10000 x 1.02^2 exacto cae en el cubo 1")

# ---------------------------------------------------------------- F12: exportación a Lua
print("\n== F12 broker_export.py:517-528 _lua_scalar (inf/nan/enteros > 2^53)")
for v in (float("inf"), float("nan")):
    try:
        obs = broker_export._lua_scalar(v)
    except broker_export.ExportError as e:
        obs = "ExportError (bloquea la exportación)"
    row("F12", "broker_export.py:524", repr(v), obs, "rechazo", "correcto: Lua leería un nombre nil")
big = 2 ** 53 + 1
row("F12b", "broker_export.py:527", f"entero {big} (cobre)", broker_export._lua_scalar(big),
    "Lua 5.1 lo lee como 9007199254740992", "irreal: 9e15 cobre = 9e11 oro (tope del juego ~1e11 cobre)")

# ---------------------------------------------------------------- F13: Kelly
print("\n== F13 flipping.py:262-267 kelly con pérdida casi 0")
for loss in (1e-300, 1e-12, 0.1):
    kf = flipping.kelly(0.3, 0.2, loss)
    row("F13", "flipping.py:267", f"kelly(p=.3, g=.2, l={loss:g})", kf,
        float((D(0.3) * D(0.2) - D(0.7) * D(loss)) / (D(0.2) * D(loss))),
        "después: min(KELLY_CAP, 0.25*kf) -> 1.0 (tope)")

# ---------------------------------------------------------------- F14: addon Lua (Lua 5.1 real)
print("\n== F14 addon (Lua 5.1 vía lupa): funciones extraídas tal cual")
try:
    from lupa import lua51
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)

    def extract(path: Path, name: str) -> str:
        src = path.read_text(encoding="utf-8").splitlines()
        start = next(i for i, l in enumerate(src) if l.startswith(f"function {name}("))
        end = next(i for i in range(start + 1, len(src)) if src[i] == "end")
        return "\n".join(src[start:end + 1])

    addon = ROOT / "addon" / "PriceBrokerForever"
    lua.execute("ns = {}; Card = {}")
    lua.execute(extract(addon / "Core.lua", "ns.MoneyText"))
    lua.execute(extract(addon / "Card.lua", "Card.SpeedFraction"))
    mt, sf = lua.eval("ns.MoneyText"), lua.eval("Card.SpeedFraction")
    for c in (-150, -1, 123456, 99999999999, 2 ** 53 + 1):
        row("F14", "Core.lua:241-260 MoneyText", f"copper={c}", mt(c), "signo/valor correcto",
            "negativo: sale como positivo erróneo" if c < 0 else "")
    for v in (lua.eval("0/0"), 1e308, -0.5, 9.0):
        row("F14b", "Card.lua:71-76 SpeedFraction", f"perHour={v}", sf(v), "-",
            "NaN oculto como barra llena (math.min(1,nan)=1 en Lua 5.1)" if v != v else "")
    row("F14c", "Lua 5.1 número", "2^53+1 + 0", lua.eval("9007199254740993 + 0"), 9007199254740993,
        "doble IEEE: exacto solo hasta 2^53")
    row("F14d", "Lua 5.1 string.format", '("%d", 3e9)', lua.eval('string.format("%d", 3e9)'), "3000000000",
        "sin desbordamiento de 32 bits en este Lua; en el cliente de WoW (64 bits) igual")
except ImportError:
    print("lupa no instalado: se omite F14")

print(f"\n{len(ROWS)} comprobaciones.")
