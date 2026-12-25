# 47. Precisión numérica de los cálculos de probabilidad y dinero (auditoría, sin cambios de producción)

Fecha: 20-12-2026. Código auditado: pila de la fase 1, rama `claude/integrity-r2-buy-expiry` (`e64b9a1`, contiene `origin/main` `e010d83`), worktree `/home/user/wt/r2`. App Python (`downloader/auction_forever`) y addon Lua (`addon/PriceBrokerForever`).

**Origen.** Un prototipo `poissonTail(k, lam)` calculaba `1 - Σ_{i<k} e^-lam lam^i / i!` de forma ingenua: `exp(-1000)` da 0.0 en coma flotante, todos los términos salen 0 y `P(X ≥ 2000 | lam = 1000)` devolvía **1** en lugar de **3,06·10⁻¹⁷⁰**. Esta auditoría busca el mismo tipo de defecto en producción.

**Reproducción:** `python3 /home/user/uxaudit/p11/repro_precision.py [/ruta/worktree]`. Ejecuta las funciones **reales** de producción (las del addon, extraídas tal cual de sus ficheros y ejecutadas en Lua 5.1 mediante `lupa`) y las compara con una referencia de 60 dígitos (`decimal`) o en log-espacio. Salida guardada en `repro_precision.out` (85 comprobaciones). No se ha cambiado ningún algoritmo.

## Resumen

- **No hay en producción ninguna cola de Poisson, factorial, `lgamma` ni suma de términos `exp(-λ)·λ^i/i!`.** `grep -i "poisson|factorial|lgamma|gammaln|negbin|erlang"` solo encuentra comentarios: el "Gamma-Poisson" de `analysis.smoothed_velocity` es una media ponderada lineal, sin exponenciales. El único `Poisson` ingenuo está en un script desechable de evidencias (`docs/audit/evidence/demo_py.py:11`), que no es producción.
- **El motor de probabilidades de venta es empírico** (ventanas pasadas de `sellmodel.Model`, Kaplan-Meier, logística de supervivencia). No calcula colas de distribuciones paramétricas, así que el modo de fallo del prototipo (devolver 1 por subdesbordamiento) **no existe** en las decisiones reales.
- **Ningún hallazgo cambia una decisión real** (precio recomendado, flip enviado, compra autorizada) con entradas alcanzables. Hay 1 defecto latente (excepción por desbordamiento fuera del rango alcanzable), varios casos de cancelación `1 - exp(-x)` que solo afectan a probabilidades < 10⁻⁹, un error de frontera en los cubos de precio y dos formateos del addon que ocultan valores anómalos que hoy no pueden llegar.
- **Protecciones que ya existen y funcionan** (verificadas): logística estable en `sellmodel.logistic` y `survival._logistic`; `normal_cdf` con `erfc` (estable en la cola baja); `kpi_ln` nunca recibe precios ≤ 0 (filtro `min_price > 0` en `kpis.py:696/702`); la exportación a Lua rechaza `inf`/`nan` (`broker_export.py:524`); los NaN de entrada se propagan en lugar de quedar ocultos por los recortes `min(max(...))` de Python.

## Tabla de hallazgos

Severidad: **Alta** = puede cambiar una decisión real; **Media** = valor visible incorrecto o fallo con entradas plausibles; **Baja** = defecto latente o error relativo apreciable solo en valores despreciables; **Info** = correcto, se documenta.

| ID | Fichero:línea | Entrada | Observado | Esperado (referencia) | Impacto en decisiones reales | Severidad |
|---|---|---|---|---|---|---|
| P0 | prototipo `poissonTail` (no producción) | k=2000, λ=1000 | **1.0** | 3,058·10⁻¹⁷⁰ | — (no está en producción) | — |
| F5 | `gearprice.py:75-76` `_expit(x) = 1/(1+exp(-x))` | x = −710 / −1000 | **OverflowError** | 4,48·10⁻³⁰⁹ / 0,0 | Ninguno hoy: `x = _logit(prior) + offset`, y `_logit` recorta a [0,005; 0,995], así que \|x\| ≤ 15,88 (F5b). Si se quitara ese recorte, el cálculo de precios de equipo abortaría (falla de forma visible, no silenciosa) | Baja (latente) |
| F1 | `kpis.py:937-938` `sell_prob_8h/24h = 1 - exp(-h·t)` | h = 1e-18 /h | 0,0 | 8·10⁻¹⁸ | Ninguno: se muestra como "Sells in 8 h" en % (0,0 %) y ninguna regla compara con umbrales tan bajos | Baja |
| F1 | ídem | h = 1e-12 /h | 8,000045·10⁻¹² | 7,99999999997·10⁻¹² (err. rel. 5,6·10⁻⁶) | Ninguno | Info |
| F2 | `sellmodel.py:926` `undercut_chance = 1 - exp(-ln2/m·60·H)` | m = 1e12 min, H = 2 h | 8,31777·10⁻¹¹ | 8,31777·10⁻¹¹ (err. rel. 3·10⁻⁷) | Ninguno: probabilidad informativa de que te rebajen el precio | Info |
| F3 | `survival.py:64-76` `Hazard.prob` (`surv *= (1-h)^share`; `1 - surv`) | cola de 10¹² uds, demanda 0 | **0,0** (2, 24 y 72 h) | 7,4·10⁻²⁰ … 1,7·10⁻¹⁹ | Ninguno: el objetivo de venta es 0,80 (`sellmodel.TARGET`) y `best_price` solo compara `p ≥ objetivo` | Baja |
| F3 | ídem | cola de 10⁹ uds, demanda 1/día | 7,5495·10⁻¹⁵ … 1,6986·10⁻¹⁴ | 7,5594·10⁻¹⁵ … 1,7087·10⁻¹⁴ (err. rel. 0,13-0,59 %) | Ninguno (mismo motivo) | Info |
| F3d | `survival.py:41` `min(max(r or 1.0, 0.2), 5.0)` | r = 0,0 (precio 0) | log(1) = 0 (se lee como precio normal) | log(0,2) | Inalcanzable: `best_price` descarta precios ≤ 0 (`sellmodel.py:611`) | Info |
| F4 | `sellmodel.py:133-135` `logit` recorta a [1e-4; 1−1e-4] | p = 0 / 1e-9 / 1 | 1,0·10⁻⁴ / 1,0·10⁻⁴ / 0,9999 | 0 / 1e-9 / 1 | Mínimo y deliberado: cuando hay recalibración u `offset`, una probabilidad bruta de 0 o 1 pasa a 0,0001 / 0,9999 antes de la corrección. Diferencia de beneficio esperado ≈ 10⁻⁴ × precio | Info |
| F4c | `sellmodel.py:134`, `survival.py:41` | p = NaN | NaN (se propaga) | NaN | Correcto: `max(nan, 1e-4)` devuelve NaN porque NaN es el primer argumento; `best_price` trata `NaN ≥ objetivo` como falso (precio no vendible, lado seguro) | Info |
| F6 | `sellmodel.py:931-962` `kaplan_meier` | 7 ventas de peso 0,1 (todo vendido) | 0,9999999999999998 | 1,0 | Ninguno (residuo de `at_risk -= d + c`). No se observaron valores > 1 ni < 0 en 5 combinaciones | Info |
| F11 | `sellmodel.py:78-80` `r_bucket = floor(log(p/p50)/log 1,02)` | p = 10 404, p50 = 10 000 (= 1,02² exacto) | cubo 1 | cubo 2 | Despreciable: 1 de 35 000 precios enteros probados; solo el precio exactamente en la frontera se cuenta con el escalón vecino | Baja |
| F9 | `matrisk.py:142` `sqrt(1 - R^(2d))` | d = 1e-12 días | 8,44582·10⁻⁷ | 8,44600·10⁻⁷ (err. rel. 2·10⁻⁵) | Ninguno: los días reales son 1-7 | Info |
| F7 | `flipping.py:182-189` `wilson_low`, `kpis.py:189-194` | p = 1e-9, n = 1e12 | 9,4932·10⁻¹⁰ | ídem (err. rel. 2·10⁻¹⁶) | Ninguno (no hay cancelación relevante) | Info |
| F8 | `flipping.py:192-193` `normal_cdf = 0,5·erfc(-x/√2)` | z = −20 | 2,75·10⁻⁸⁹ | ídem (la versión ingenua con `erf` da 0,0) | Correcto. Por debajo de z ≈ −38 sale 0,0 (subdesbordamiento), sin efecto en Benjamini-Hochberg (`p ≤ q·i/m` se cumple igual) | Info |
| F10 | `analysis.py:478-488` `smoothed_velocity` (Gamma-Poisson) | v = 1e12/h, ventana 1e-9 h; v = 1e-300, ventana 1e300 | 15,888…; 1,45·10⁻²⁹⁸ | idénticos (err. rel. ≤ 1,5·10⁻¹⁶) | Ninguno: lineal, sin exponenciales | Info |
| F13 | `flipping.py:262-267` `kelly` | pérdida l = 1e-300 | 3·10²⁹⁹ | ídem | Ninguno: después `min(KELLY_CAP = 1,0, 0,25·kf)` (`flipping.py:334`), y el tamaño se aplica solo si es menor que el tope `MAX_ITEM_SHARE` (`flipping.py:345-350`) | Info |
| F12 | `broker_export.py:517-528` `_lua_scalar` | `inf`, `nan` | `ExportError` (no se escribe el fichero) | rechazo | Correcto (Lua leería `inf`/`nan` como nombres de variable `nil`) | Info |
| F12b / F14c | `broker_export.py:527` y Lua 5.1 | entero 2⁵³+1 cobre | Python escribe 9007199254740993; Lua lo lee como 9007199254740992 | — | Inalcanzable: 2⁵³ cobre = 9·10¹¹ oro; el tope de oro del juego es ~10¹¹ **cobre** | Info |
| F14 | `Core.lua:241-260` `ns.MoneyText` | −150 cobre / −1 cobre | **"98s 50c"** / **"99s 99c"** | "−1s 50c" / "−1c" | Ninguno hoy: todas las llamadas con diferencias usan `math.abs` o `math.max(0, …)` (`Ledger.lua:490,494`, `BuyUI.lua:241,281,310`, `UI.lua:1966`). Defecto latente si se le pasa un beneficio negativo | Baja (latente) |
| F14b | `Card.lua:71-76` `SpeedFraction` | perHour = NaN | **1** (barra llena) | "desconocido" | Inalcanzable: la exportación rechaza NaN (F12). `math.min(1, nan)` devuelve 1 en Lua 5.1 | Info |
| F14d | Lua 5.1 `string.format("%d", 3e9)` | 3·10⁹ | "3000000000" | ídem | Sin desbordamiento de 32 bits | Info |

### Otras comprobaciones sin hallazgo

- **Pesos exponenciales** `0,5^(k/168)` (`sellmodel.py:391`): con `ENGINE_DAYS = 28` el peso mínimo es 0,5⁴ ≈ 0,06; no hay subdesbordamiento en `n_eff` (`s2 = Σw²`).
- **Ajuste IRLS de supervivencia** (`survival.py:115-175`): con separación perfecta los coeficientes crecen, pero el paso está limitado (`scale = 5/big`), la diagonal lleva `+1e-9` y `fit` devuelve `None` si aparece un NaN o un infinito. La logística es estable.
- **`holdout.py:61-67`**: log-verosimilitud con `max(q, 1e-12)`; no hay `log(0)`.
- **`selltiming.py:96`** `(1-p)/p`: protegido por `p ≤ 0,01 → sin coste`.
- **`kpis.py:858`** elasticidad: `log(r2) - log(r1)` solo con `r1, r2 > 0`.
- **`matrisk.py:216-218`** semivida: protegida con `0 < REVERSION < 1`.
- **`flipping.py:246-259`** CVaR y **`sellmodel.py:826-839`** liquidación: sin divisiones sin proteger.
- **Dinero en Python**: enteros de precisión arbitraria; en SQLite, `INTEGER` de 64 bits (9,2·10¹⁸ cobre). **Dinero en Lua**: dobles, exactos hasta 2⁵³ cobre. Ninguna suma real se acerca a esos límites.

## Recomendaciones (no aplicadas; cada una necesitaría su PR y su revisión)

1. **F5:** usar en `gearprice._expit` la misma logística estable que `sellmodel.logistic`, o llamarla directamente. Es un cambio sin efecto numérico en el rango actual y elimina el defecto latente.
2. **F1/F2/F3:** si algún día se usan probabilidades pequeñas (por ejemplo un umbral de riesgo de cola o un producto de muchas probabilidades), calcular `-math.expm1(-x)` en lugar de `1 - math.exp(-x)` y la supervivencia en log-espacio (`log_s += share·log1p(-h)`; `prob = -expm1(log_s)`). Hoy no cambia ninguna decisión, así que **no** se recomienda tocarlo dentro de la fase de integridad.
3. **F14:** que `ns.MoneyText` escriba el signo (`-1s 50c`) o lo rechace, para que un uso futuro con beneficios negativos no muestre una cifra positiva falsa.
4. **Regla para el código nuevo** (cualquier cola de Poisson o Gamma-Poisson, por ejemplo para el riesgo de demanda): calcularla en log-espacio con `lgamma`, o con la función gamma incompleta regularizada (`scipy.special.gammaincc` / `pdtrc`). Añadir un test con `λ = 1000, k = 2000` y otro con `λ → 0`. `scipy` no está instalado en este entorno.

## Limitaciones

- Lua se ejecutó con Lua 5.1 (`lupa.lua51`), extrayendo solo las funciones puras (`ns.MoneyText`, `Card.SpeedFraction`). El cliente de WoW usa Lua 5.1 con dobles de 64 bits, pero no se probó dentro del juego.
- F3 usa coeficientes de supervivencia sintéticos plausibles (`[-1, -2, -2,5, -1,5, -1, 0,2]`), no un ajuste real.
- No se auditaron los módulos sin funciones de probabilidad ni de dinero (interfaz gráfica, descargas, programación de tareas).
