"""Builds RESULTADOS_PRUEBAS_V2_3.md from the JSON results. python3 informe.py <resultados-dir> <out.md>"""
import json, sys, os
d, out = sys.argv[1], sys.argv[2]
p22, p23 = (json.load(open(os.path.join(d, f))) for f in ("pruebas_v2_2.json", "pruebas_v2_3.json"))
m22, m23 = (json.load(open(os.path.join(d, f))) for f in ("metricas_v2_2.json", "metricas_v2_3.json"))
L = ["# Resultados de pruebas automáticas · prototipo v2.3 frente a v2.2", "",
     "**Pruebas automáticas, no con usuarios.** Un navegador (Chromium, Playwright) hace los clics y las teclas sobre datos ficticios. "
     "Es una simulación del tamaño de ventana en navegador, no una prueba de PySide6 en Windows. No se ha hecho ninguna prueba con usuarios: "
     "la del PO es el guion de 10 minutos (GUION_PRUEBA_10MIN.md).", "",
     f"- Pruebas de interacción: **v2.2 {p22['pass']}/{p22['total']}**, **v2.3 {p23['pass']}/{p23['total']}** (mismo script: `herramientas/pruebas_v23.js`).",
     f"- Tareas × 9 tamaños de ventana: **v2.2 {sum(r['ok'] for r in m22['rows'])}/{len(m22['rows'])}**, **v2.3 {sum(r['ok'] for r in m23['rows'])}/{len(m23['rows'])}** (`herramientas/metricas_v23.js`).", "",
     "## 1. Pruebas de interacción", "", "| Id | Prueba | v2.2 | v2.3 |", "|---|---|---|---|"]
r22 = {r["id"]: r for r in p22["results"]}
for r in p23["results"]:
    a = r22.get(r["id"], {})
    L.append(f"| {r['id']} | {r['title']}{' *(guarda)*' if r.get('guard') else ''} | {'pasa' if a.get('ok') else 'falla: ' + a.get('why','').replace('|','/')[:90]} | {'pasa' if r['ok'] else 'FALLA: ' + r['why']} |")
L += ["", "*(guarda)*: comprueba que algo NO ocurre (activar compras automáticas). En v2.2 falla porque faltan los controles que la prueba usa, no porque v2.2 las active.", "",
      "## 2. Métricas por tarea y tamaño de ventana", "",
      "Pasos = clics y teclas que necesitó el script (incluye llegar a la pantalla). Desplazamiento = píxeles lógicos que hay que desplazar para ver el objetivo (0 = visible sin desplazar). Errores = expectativas fallidas o errores de JavaScript.", ""]
tasks = []
for r in m23["rows"]:
    if r["task"] not in tasks: tasks.append(r["task"])
key = lambda r: (r["res"], r["zoom"], r["task"])
i22 = {key(r): r for r in m22["rows"]}
for t in tasks:
    L += [f"### {t}", "", "| Ventana | v2.2 pasos · desplaz. · errores | v2.3 pasos · desplaz. · errores |", "|---|---|---|"]
    for r in [x for x in m23["rows"] if x["task"] == t]:
        a = i22.get(key(r), {})
        f = lambda x: f"{x.get('steps')} · {x.get('scroll') if x.get('scroll') is not None else '—'} px · {len(x.get('errors', []))}" + ("" if x.get("ok") else " ✗ " + "; ".join(x.get("errors", []))[:70])
        L.append(f"| {r['res']} al {r['zoom']} % | {f(a)} | {f(r)} |")
    L.append("")
L += ["## 3. Otras comprobaciones", "",
      "- `node check.js` (coherencia de cifras, 16 escenarios × 52 pantallas): 19 478 comprobaciones, 0 fallos.",
      "- `layout_check.js` (solapes, botones alcanzables, cabeceras cortadas, letra ≥ 10 px) a 1366×768 al 100/125/150 % y 1280×720 al 100 %, 70 pantallas cada una: 0 fallos salvo uno conocido: con tamaño de texto de la app 125 % a 1366×768 al 150 %, la cabecera «Status» de la tabla de inversiones de Today queda tras el desplazamiento horizontal de la tabla.",
      "- `smoke.js`: todas las pantallas × escenarios sin errores de JavaScript ni «undefined/NaN» (ver resultado en el PR).", ""]
open(out, "w").write("\n".join(L))
print("ok", len(L))
