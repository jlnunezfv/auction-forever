# Crafting: riesgos de reinicio de cantidades (Q3, fuera de B2a)

Fecha: 20-12-2026. Decisión del PO (Q3): crafting mantiene su comportamiento actual durante B2a; este documento registra los riesgos y una propuesta posterior. **No hay cambios de código.**

## Comportamiento actual (main `beec461`)
- Cada material a comprar se exporta como entrada `source = "craft"` con `units = to_buy` y `since = MAX(craft_queue.added_at)` del mercado (`crafting.py`, `buy_entries`).
- `to_buy` lo recalcula la app: unidades necesarias para la cola de crafteo menos lo que ya tienes (inventario, banco, correo según los ajustes).
- El addon cuenta las compras de la entrada desde `since` (`Buy.Since`, clave `market:item:suffix:craft`).

## Riesgos
1. **Cualquier cambio de la cola de crafteo reinicia el contador de todos los materiales del mercado.** Añadir una receta nueva mueve `since` a ahora: las compras anteriores dejan de descontarse. Mientras la app no vea esas compras en tu inventario (importación pendiente, correo sin recoger, otro personaje), `to_buy` todavía las incluye → **se pueden volver a comprar**.
2. **Doble descuento o recompra entre importaciones.** `to_buy` baja cuando la app importa el inventario; el contador del addon baja al comprar. Entre las dos cosas, la protección depende del contador; si `since` cambia en ese intervalo, no hay protección.
3. **Materiales compartidos entre recetas:** un mismo material para varias recetas forma una sola entrada; cambiar una receta reinicia el material entero.
4. **Compras de otro personaje** que no comparte inventario con la app (`chars`): no se ven hasta que la app importa ese personaje.

Impacto: económico acotado (precio máximo por debajo del valor del material, entradas manuales tuyas), pero real: el riesgo es comprar dos veces lo necesario para una cola.

## Propuesta posterior (PR independiente, tras B2a)
- Identidad estable por **intención y material**: `IK = market:item:suffix:craft` con `intentId` propio (la misma tabla `buy_intents` de B2a, `intent = craft`).
- `authorised` = unidades necesarias según la cola; cambiar la cola **ajusta** `authorised` (más recetas → más unidades) sin reiniciar lo consumido.
- `consumed` = compras con id de esa intención que **aún no aparecen en el inventario importado** (las que ya están en el inventario ya restan en `to_buy`): evita contar dos veces.
- Cerrar la intención al vaciar la cola o al quitar la receta que usa el material.
- Pruebas: añadir receta tras comprar la mitad, compras de otro personaje, correo sin recoger, material compartido.
