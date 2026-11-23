# Diseño multiagente AEIO / VOWELS (esqueleto)

Se completa por etapas (Fase II del paper).

## A — Agentes
| Agente | Arquitectura | Decide | Etapa |
|---|---|---|---|
| GeneradorAgent (solar/eólico) | reactiva / utilidad | cuánto ofertar y a qué precio mínimo | 2 |
| BateriaAgent | híbrida (capa reactiva + MDP) | cargar / descargar / mantener y precio mínimo de venta | 2, 3 |
| EstacionCargaAgent | utilidad con cola con prioridad | cuánto comprar y precio máximo | 2 |
| FlotaVEAgent | híbrida (POMDP / QMDP) | a qué estación ir | 2, 4 |
| MonitorAgent | pasivo | nada: solo observa y mide | 2 |

## E — Entorno
Clima (irradiancia × nubosidad de Markov + ruido, viento), llegadas de VE (Poisson con picos), tarifa externa por franja,
red con capacidades de línea y apagón; API de eventos `env.disparar_evento(...)`. Etapa 1.

## I — Interacciones
Actos de habla FIPA-ACL (`CFP`, `PROPOSE`, `ACCEPT_PROPOSAL`, `REJECT_PROPOSAL`, `INFORM`, `REQUEST`, `AGREE`, `REFUSE`,
`FAILURE`). Protocolos: FIPA-Contract-Net (energía), FIPA-Request (turno de carga). Etapa 2.

## O — Organización
Roles, DF para descubrir vendedores, normas (reserva mínima en hora pico, prioridad a VE con SoC crítico), apertura
(alta y baja de agentes en caliente). Etapa 2.
