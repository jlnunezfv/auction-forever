# 27. Revisiones independientes del plan de implementación (21-12-2026)

Dos revisiones del plan, hechas por agentes nuevos que no conocían las conclusiones del autor:
- tenían acceso de solo lectura a los documentos 25/26/20 y al código real de `origin/main` beec461;
- no modificaron nada.

Se pidió atención especial a pérdidas de funcionalidad, duplicidades, incoherencias entre pantallas y riesgos económicos.

## Revisión 1: plan v1, veredicto RECHAZA

| Id | Hallazgo | Corrección en v2 |
|---|---|---|
| P0-1 | La observación del asesor («loaded: unknown») no estaba en el documento de decisiones; el enlace a este documento no existía | [20](20_DECISIONES_PO.md) §21-12 y este documento |
| P0-2 | «Copia + `--preview`» no garantizaba nada. Las rutas configurables pueden ser absolutas; la importación in-game borra los SavedVariables originales (`ingame.py:899-903`); la app exporta Data.lua al arrancar y al salir; hay copias de seguridad por temporizador | [25](25_PLAN_IMPLEMENTACION.md) §7.4: lista de vías, negarse a arrancar con rutas fuera de la copia, N-05 pasa a M |
| P1-1 | La exportación de Data.lua vive en `gui/page_settings.py:592-675` y el Budget picker escribe `flip_budget`, así que la prueba de alcance «solo `gui/`» no protegía nada. El *golden* «clásica = nueva» era trivial | Símbolos protegidos, PR N-06 (extraer la exportación, sensible) y *golden* de escenarios de usuario |
| P1-2 | Dos *shells* no pueden compartir instancias de `QWidget`. Las páginas usan la API interna de `MainWindow`; los temporizadores viven en la ventana; la bandeja guarda la ventana en *closures* | Protocolo `WindowHost`, instancias por ventana, cambio por reinicio y prueba de duplicados |
| P1-3 | Faltaban las rutas provisionales del MVP | 25 §2.1 |
| P1-4 | Ítems del backlog sin PR; UX-022 y UX-036 son económicos | Tabla backlog → PR, N-38, N-39, D-13 |
| P1-5 | D-04 presentaba como realizadas cifras de coste FIFO con defectos P0 conocidos | D-04: ocultarlas hasta ECO-01; banda «not canonical yet» |
| P1-6 | En el CI, Windows solo corre en `main` o con `workflow_dispatch`; N-00 necesitaba un cambio de workflow; la lista de alcance excluía los propios PR del plan | Aclarado en §4; N-00 depende de D-10; lista de alcance ampliada de forma explícita |
| P1-7 | El esquema de atajos se mezclaba con la interfaz clásica; Help = Ctrl+8 en Classic contradecía el doc 21; faltaba Ctrl+Tab | Los esquemas solo existen en la interfaz nueva; F1 en los dos; Ctrl+Tab añadido |
| P2 | Ids de PR que chocaban con el backlog; doc 17; comportamientos de bandeja y notificaciones; acciones no citadas; rendimiento en CI; capturas; esfuerzo subestimado | Ids N-xx; 17 marcado como sustituido; 26 §3.1 y §6 (9, 10); el rendimiento solo avisa; capturas con `grab()`; esfuerzo recalculado (33 PR, ≈60–89 días) |

## Revisión 2: plan v2, veredicto APRUEBA CON OBSERVACIONES

**Estado de los hallazgos de la revisión 1:**
- resueltos: P0-1, P1-2 (en lo esencial), P1-4, P1-6 y P1-7;
- parciales: P0-2, P1-1, P1-3 y P1-5;
- hallazgos nuevos: dos de nivel P1.

Todas las observaciones son de texto; no hace falta otra iteración del prototipo.

| Id | Observación | Corrección (versión final) |
|---|---|---|
| P0-2 (resto) | Faltaban vías de escritura en el modo preview: `prefs.json` › `old_data_dir` (borrado con `rmtree`), cambios de ruta en caliente, el aviso del escáner en AddOns y los diálogos de exportación | Añadidas a §7.4; preview valida también las rutas de `prefs.json` y bloquea Move data, Delete old copy, el asistente y la edición de rutas |
| P1-1 (resto) | Otros PR tocan símbolos protegidos (N-05, N-10, N-23, N-33); el aviso de B1 está dentro de `MainWindow.__init__` | Marcados con ⚠; aviso de B1 en la lista protegida y en `WindowHost` |
| P1-2 (resto) | `restart()` reinicia el proceso, no solo la ventana; `--classic` sobreviviría al reinicio | Texto corregido; `--classic` se quita al reiniciar |
| P1-3 (resto) | Faltaban Results › Profit, las páginas de Help y Lab › Profiling en las rutas provisionales | Añadidas a §2.1 |
| P1-5 (resto) | La ruta provisional mostraba la tarjeta verde «Profit made» sin aviso | Banda «not canonical yet» en Overview y Profit desde N-10 (también en 26) |
| P1-A | No estaba definido el paso de «/reload pending» a «loaded: unknown»: «pending» podía posponer las publicaciones para siempre | §3.4: la primera señal entre registro de carga del addon, «I typed /reload» o 30 min; nunca verde sin recibo |
| P1-B | ECO-01c (pantallas del motor de lotes) toca las mismas páginas que N-20/N-22/N-31 | §6 y D-12: ECO-01c directamente en las páginas nuevas |
| P2 | Recuento de comportamientos (8 frente a 10); la tabla del MVP omitía N-00…04; dependencias de N-33 y N-39; F1 y Ctrl+/ antes de N-34; redacción del doc 20; README sin 25/26 | Corregidos |

**Lo que las dos revisiones confirman que el plan cubre bien:**
- el árbol, los atajos y el mapa son coherentes con el prototipo v2.3.1;
- el bloqueo #159 sigue intacto y no hay desbloqueo por la UX;
- la fase 4 queda condicionada a B2a, B2b, A3/A2b, D y ECO-01;
- D-06 no introduce un bloqueo permanente;
- el MVP está acotado;
- la reversión no necesita migrar datos;
- la aritmética del esfuerzo es correcta.
