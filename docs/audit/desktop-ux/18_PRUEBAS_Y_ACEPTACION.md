# 18. Plan de pruebas de usabilidad y criterios de aceptación

En esta auditoría **no se ha hecho ninguna prueba con usuarios**. Las cifras de clics de [03](03_RECORRIDOS.md) son estimaciones a partir del código y de las capturas. Este documento propone cómo medir de verdad, antes y después de cada fase.

## 1. Participantes

| Perfil | Número | Notas |
|---|---|---|
| El PO como jugador experto | 1 | Lo usa a diario; se miden la eficiencia y los errores |
| Jugadores de WoW que no conocen la app | 3–5 | Para medir descubrimiento y comprensión. Pueden ser amigos o compañeros de hermandad |
| Un revisor externo de UX (opcional) | 1 | Evaluación heurística independiente |

Con 3–5 personas no hay significación estadística. Sirve para encontrar los problemas grandes, que es el objetivo.

## 2. Preparación

- Base de datos ficticia ([herramientas/make_fake_db.py](herramientas/make_fake_db.py)), nunca los datos reales: la prueba no debe poder comprar ni vender.
- Versión actual y versión de cada fase en la misma máquina Windows, a 1920×1080 100 % y a 1366×768 125 %.
- Grabación de pantalla y "pensar en voz alta". El moderador no ayuda salvo bloqueo de más de 3 minutos.
- Para las tareas del ciclo con el juego (J08, J12) se usa el addon con el mock de WoW del repositorio, o una sesión real **sin** comprar ni publicar.

## 3. Tareas (subconjunto de J01–J28)

| # | Tarea | Recorrido | Éxito | Objetivo tras fase 3 |
|---|---|---|---|---|
| T1 | "Abre la app y dime qué harías ahora mismo y por qué" | J02 | Nombra la siguiente acción y su motivo | ≤ 1 pantalla, ≤ 60 s |
| T2 | "¿Los datos están al día? ¿Ha recibido el juego tus últimos cambios?" | J03, J25 | Responde correctamente las dos | ≤ 20 s, sin abrir Data |
| T3 | "Encuentra una compra para revender y dime cuánto arriesgas" | J06, J07 | Elige una fila BUY y dice el peor caso | ≤ 2 pantallas |
| T4 | "¿Por qué no te recomienda comprar Earthroot?" | Caso Earthroot | Explica "no se vende al precio de reventa" | Sin abrir la ficha |
| T5 | "Prepara la venta de lo que tienes en las bolsas" | J10–J12 | Cola preparada **sin precio fijo involuntario** | 0 precios fijados por error |
| T6 | "Quita X de la lista de compra y asegúrate de que el juego lo sabe" | J08, C del informe 45 | Ve "Written to Data.lua HH:MM — type /reload" y no cree que el juego ya lo tiene ("Loaded in game" solo si existe el PR D) | 100 % |
| T7 | "¿Cuánto has ganado esta semana?" | J20 | Da Realised profit, no Cash flow ni Paper value | 100 % |
| T8 | "¿Qué compras no están saliendo bien?" | J22, J23 | Encuentra Earthroot en Positions | ≤ 2 clics |
| T9 | "Cambia el mercado a Alliance y vuelve" | J26 | Lo hace sin entrar en Settings | ≤ 2 clics |
| T10 | "¿Qué significa Confidence C?" | J28 | Lo encuentra en el tooltip o en Help | ≤ 30 s |

## 4. Métricas

- **Tasa de éxito** por tarea (éxito, con ayuda o fallo).
- **Tiempo** y **clics**, medidos en la grabación.
- **Errores críticos**: cualquier acción que en la vida real movería oro equivocadamente, por ejemplo fijar un precio sin querer, añadir una compra bloqueada o creer que algo está enviado cuando no lo está. **El objetivo es 0.**
- **Comprensión**: tras T3, T4 y T7 el participante explica con sus palabras qué significa la cifra.
- **SUS** (System Usability Scale, 10 preguntas) al final. Línea base con la versión actual.

## 5. Criterios de aceptación por fase

| Fase | Criterio |
|---|---|
| 0 | PR #150–#155 fusionados en orden; arnés E0 #150 (A–E y F1–F11) en verde sin `xfail` de la fase 1. T5 y T6 sin errores críticos en el PO |
| 1 | Las 10 observaciones de captura (lista en [17](17_HOJA_DE_RUTA.md) fase 1) dejan de reproducirse, salvo las que sean artefacto del entorno de prueba, comprobado con [herramientas/shoot.py](herramientas/shoot.py) |
| 2 | T2 y T6 al 100 %; la ventana se abre entera a 1366×768 y 125 % (captura) |
| 3 | T1, T3, T4, T7 y T8 dentro de los objetivos con al menos 4 de 5 participantes; 0 errores críticos; SUS no inferior a la línea base |
| 4 | Navegación completa por teclado (Tab, Ctrl+Tab, Esc) y lector de pantalla NVDA en Today, Flips y Sell queue |

## 6. Comprobaciones automáticas que se proponen

- Captura de todas las páginas a 1366×768, 1920×1080, 125 % y 150 % en cada PR de GUI. Ya existe un harness reutilizable ([herramientas/shoot.py](herramientas/shoot.py)).
- Test de que ninguna tabla muestra "Gain after cut" en filas con decisión SKIP.
- Test de que ningún color se define fuera de `theme.py`.
- Test de contraste WCAG de los tokens (los valores calculados están en [10](10_SISTEMA_VISUAL.md)).
- Prueba en Windows real: lo pendiente de [08](08_ESCRITORIO_ACCESIBILIDAD.md) (DPI, fuentes Segoe UI, 2560 y 4K).
