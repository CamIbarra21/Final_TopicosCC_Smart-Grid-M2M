# Protocolo de subasta (FIPA-Contract-Net) y liquidación

Un **paso de mercado** = 15 min simulados = **4 sub-ticks**. Cada mensaje tarda un sub-tick en llegar, así que la subasta
completa cabe exactamente en un paso y el resultado no depende del orden en que se ejecutan los agentes.

## Línea de tiempo de un paso

| Sub-tick | Entorno | Compradores (estación, ciudad, batería que carga) | Vendedores (generadores, batería que vende) |
|---|---|---|---|
| 0 | **avanza** (clima, llegadas, eventos) | calculan kWh y `precio_max`; envían **CFP** a los del DF `venta_energia` | calculan su oferta (producción **percibida**, con ruido) |
| 1 | | | atienden los CFP por `precio_max` descendente; **PROPOSE** `min(pedido, disponible)` o **REFUSE** |
| 2 | | cierran la subasta: orden de mérito, adjudicación parcial; **ACCEPT_PROPOSAL** / **REJECT_PROPOSAL** | |
| 3 | | escriben su medidor (consumo) | entregan lo real: **INFORM** o **FAILURE** (+ copia al Monitor); escriben su medidor |
| fin | **liquidación**: despacho de la red, ENS, recorte, importación/exportación y costos | | |

## Mensajes

| Performativa | De → a | `data` |
|---|---|---|
| `CFP` | comprador → todos los vendedores | `kwh`, `precio_max`; `reply_by` = fin del sub-tick 1 |
| `PROPOSE` | vendedor → comprador | `kwh`, `precio` |
| `REFUSE` | vendedor → comprador | motivo en `content`: `plazo` (CFP vencido) o `sin_oferta` (falla, sin energía o precio mínimo sobre el tope) |
| `ACCEPT_PROPOSAL` | comprador → ganador | `kwh` adjudicado, `precio` a pagar |
| `REJECT_PROPOSAL` | comprador → perdedor | `content` = `rechazada`, o `vencida` si su oferta llegó después del cierre |
| `INFORM` | vendedor → comprador (+ Monitor) | `kwh_pedido`, `kwh_entregado`, `precio` |
| `FAILURE` | vendedor → comprador (+ Monitor) | igual que INFORM, con `kwh_entregado < kwh_pedido` |

Otros protocolos: **FIPA-Request** para el turno de carga (`REQUEST` de la flota → `AGREE`/`REFUSE` de la estación) e
`INFORM` de la estación a la flota (`carga_completada`) y al Monitor.

## Reglas de la subasta

- **Precio de oferta:** `precio_min + margen_oferta · (precio_max − precio_min)`.
  - Generador: `precio_min = max(costo_marginal, precio de venta a la red)` (costo de oportunidad: nadie vende por menos de lo
    que le pagaría la red).
  - Batería: `precio_min` lo fija su política (E1: `factor_venta_min × tarifa`; E2/E3: costo de oportunidad del MDP).
- **Adjudicación** (`market/contract_net.py::adjudicar`, función pura): se descartan ofertas sobre `precio_max`; se ordena por
  precio ascendente (empate: mayor cantidad, luego nombre); se acepta hasta cubrir los kWh (la última puede ser parcial).
  - `first_price`: el ganador cobra su oferta.
  - `vickrey`: cobra el precio de la mejor oferta perdedora (sin perdedores, `precio_max`).
- **Sin sobreventa:** un vendedor que recibe varios CFP en el mismo sub-tick reserva su energía por `precio_max` descendente; la
  reserva no adjudicada se pierde ese paso (una sola ronda; límite declarado).
- **Timeout:** una oferta que llega tras el cierre se rechaza con `vencida`; un CFP vencido se rechaza con `REFUSE plazo`.
- **Incumplimiento:** si la producción real es menor que la prometida (el sensor era ruidoso), el vendedor responde `FAILURE` con
  lo entregado; el faltante lo cubre la red externa y se cobra a tarifa.
- **Quién recibe el CFP:** solo los agentes anunciados como `venta_energia` en ese paso. Los generadores, cuando su producción prevista no es
  despreciable (de noche o en falla no); las baterías, cuando su política decide vender (la decisión se toma en una fase previa a que actúe cualquier agente).
- **Apertura:** los compradores descubren a los vendedores por el DF en cada CFP; un agente que entra o sale en caliente
  participa (o deja de hacerlo) desde la siguiente subasta.

## Liquidación física

Cada agente escribe en su **medidor** los kW que inyecta (+) o consume (−). Al final del paso, el hook de la plataforma llama a
`entorno.despachar`: la red externa es el nodo *slack* y cubre cualquier diferencia.

- **Importación** (se paga a la tarifa vigente) = **sobrecosto**; **exportación** se paga a `precio_venta`.
- **ENS** (energía no servida) y **recorte** aparecen cuando una línea supera su capacidad.
- **Balance** de cada paso (verificado en los tests): `generación − recorte + importación = consumo − no servida + exportación`.
- El dinero **interno** (lo que se pagan comprador y vendedor) se registra aparte en el Monitor a partir de los `INFORM`/`FAILURE`.
