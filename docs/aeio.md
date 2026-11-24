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

## E — Entorno (implementado en la etapa 1, paquete `env/`)
El entorno **no es un agente**: avanza una vez por paso de mercado (hook de la plataforma, antes de los agentes) y los agentes
solo lo **perciben**, con ruido en los sensores.

| Componente | Modelo | Variables externas del enunciado |
|---|---|---|
| Clima (`env/clima.py`) | Irradiancia = I_max · sol(hora) · factor de nubosidad · ruido. Nubosidad = cadena de Markov {despejado, parcial, nublado}. Viento = AR(1). Curva solar lineal y eólica cúbica con arranque, nominal y corte | irradiancia intermitente |
| Movilidad (`env/movilidad.py`) | Llegadas de VE ~ Poisson no homogénea, λ(h) = base · (1 + picos gaussianos a las 8 h y 19 h); SoC inicial ~ Beta(2; 3,5) | demanda pico de tráfico |
| Tarifas (`env/tarifas.py`) | Red externa por franja: valle 0,35 / normal 0,60 / pico 1,10 S/kWh; venta de excedentes = 50 % | tarifas dinámicas |
| Red (`env/red.py`) | **Árbol** radial con raíz en la red externa (nodo slack); capacidad por línea; carga base de la Ciudad con perfil horario | apagones locales, sobrecostos |
| Eventos (`env/eventos.py`) | `nube`, `pico_trafico`, `falla_generador`, `cambio_tarifa`, `ruido_sensores`; en vivo o programados en `config/` | robustez de la demo |

Unidades: kW, kWh, soles (S/) por kWh; 1 paso = 15 min (kWh = kW × 0,25). **Apagón local** = energía no servida
(ENS) por línea saturada; **curtailment** = energía renovable recortada por exceso de generación.
Percepción (`percibir_*`) = real · (1 + σ·ε); `σ` sube con el evento `ruido_sensores`. Las funciones `*_real` son la física
(producción efectiva) y no deben usarse para decidir.

## I — Interacciones
Actos de habla FIPA-ACL. Detalle en `docs/protocolo_contract_net.md`.

| Protocolo | Participantes | Mensajes |
|---|---|---|
| FIPA-Contract-Net (energía) | estación / ciudad / batería (compradores) ↔ generadores / baterías (vendedores) | `CFP → PROPOSE \| REFUSE → ACCEPT_PROPOSAL \| REJECT_PROPOSAL → INFORM \| FAILURE` |
| FIPA-Request (turno de carga) | flota → estación | `REQUEST → AGREE \| REFUSE`; la estación avisa `INFORM carga_completada` |
| Consulta de congestión (solo E3) | flota → estación | `REQUEST estado_cola → INFORM {lectura}`: lectura ruidosa {corta, media, larga} del estado real de la cola (σ = `ruido.lectura_cola`) |
| Observación | vendedores, estaciones, flotas → Monitor | copia de `INFORM`/`FAILURE`, `carga_completada`, `demanda_perdida` |

## O — Organización
- **Roles y descubrimiento:** el DF registra los servicios `venta_energia`, `estacion_carga`, `flota_ve`, `demanda_base` y `monitor`;
  el comprador consulta el DF en cada CFP. Un agente se anuncia como
  `venta_energia` solo cuando tiene algo que vender (la batería, en los pasos en que decide vender; el generador, cuando produce).
- **Normas:** la tarifa externa es el techo del precio; los VE en SoC crítico tienen prioridad en la cola y suben el `precio_max`
  de la estación; la batería respeta una reserva (`soc_min`).
- **Apertura:** altas y bajas en caliente (`register_agent` / `remove_agent`); un vendedor nuevo entra en la siguiente subasta.
- **Descentralización:** ningún agente guarda referencias a otro (los tests lo verifican); el Monitor solo observa.
