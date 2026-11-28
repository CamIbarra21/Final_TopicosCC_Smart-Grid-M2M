# Arquitectura del sistema

Mapa para todo el equipo: qué hace cada carpeta, cómo fluye un paso de simulación y dónde vive cada concepto del
curso. Pensado para estudiar la sustentación. Los detalles están en los documentos enlazados.

## 1. Capas

```
             ┌─────────────────────────────── FRONTEND ───────────────────────────────┐
             │  graphics/  (visor PyGame de referencia)  ·  cualquier diseño nuevo    │
             └───────────────▲─────────────────────────────────────┬──────────────────┘
                 instantanea() (dict JSON, solo lectura)         comandos (nube, falla, E1/E2/E3, γ, …)
             ┌───────────────┴─────────────────────────────────────▼──────────────────┐
             │  sim/simulacion.py  — FACHADA (único punto de contacto; docs/api_frontend.md)
             └───────────────▲─────────────────────────────────────┬──────────────────┘
             ┌───────────────┴──────────── SIMULACIÓN (sin PyGame) ┴──────────────────┐
             │ sim/construir.py arma todo desde config/*.json                          │
             │                                                                         │
             │  core/  plataforma JADE: agentes, comportamientos, DF, mensajes ACL     │
             │  agents/  generador · batería · estación · flota · ciudad · monitor     │
             │  market/  subasta Contract-Net + liquidación física                     │
             │  policies/ + decision/  E1 reactiva · E2 MDP · E3 POMDP                 │
             │  env/  clima, movilidad, tarifas, red eléctrica, eventos, sensores      │
             └─────────────────────────────────────────────────────────────────────────┘
             experiments/  corre miles de episodios headless y hace la estadística
```

Reglas que sostienen el diseño:
1. **Descentralización:** un agente nunca lee ni modifica a otro; todo se coordina con mensajes ACL. El entorno se
   consulta como percepción (con ruido). El Monitor solo observa.
2. **Simulación ≠ render:** nada fuera de `graphics/` importa PyGame (hay tests que lo verifican).
3. **Reproducibilidad:** toda la aleatoriedad sale de generadores con semilla (`core/rng.py`), uno por agente y por
   componente del entorno. Misma semilla ⇒ misma simulación, aunque cambie el orden de ejecución.
4. **Configuración en JSON:** `config/default.json`; los escenarios heredan con `"heredar"`.

## 2. Carpetas y archivos

| Carpeta | Archivo | Responsabilidad |
|---|---|---|
| `core/` | `acl.py` | FIPA-ACL: `Performative`, `AID`, `ACLMessage` (con `reply_by`, `conversation_id`), rayos de radio |
| | `behaviours.py` | estilo JADE: `BaseAgent`, `CyclicBehaviour`, `TickerBehaviour`, `ParallelBehaviour`… |
| | `df.py` | Directory Facilitator: páginas amarillas por servicio (`venta_energia`, `estacion_carga`…) |
| | `plataforma.py` | AMS + MTS: altas/bajas en caliente, entrega de mensajes con un sub-tick de retardo, bucle `step()` |
| | `reloj.py`, `rng.py`, `config.py` | reloj discreto (paso / sub-tick / franja), semillas, carga y validación de JSON |
| `env/` | `entorno.py` | fachada del entorno: avanza una vez por paso, percepciones con ruido, eventos, `estado()` |
| | `clima.py` | irradiancia (curva solar × cadena de Markov de nubosidad) y viento |
| | `movilidad.py` | llegadas de VE (Poisson con perfil horario por zona) |
| | `tarifas.py` | tarifa externa valle / normal / pico |
| | `red.py` | red radial con capacidades: flujos, saturación, **ENS** (apagón) y **recorte** |
| | `eventos.py` | nube, pico de tráfico, falla, cambio de tarifa, ruido de sensores |
| | `lectura.py` | sensor de congestión de estación (matriz de observación O, para el POMDP) |
| `market/` | `contract_net.py` | papeles `CompradorCN` / `VendedorCN` de la subasta de sobre cerrado |
| | `liquidacion.py` | medidores + despacho físico al final de cada paso; costos de importar/exportar |
| `agents/` | `base_energia.py` | ciclo común por sub-tick y fase de decisión `preparar_paso` |
| | `generador.py` | vende su producción **percibida** (con ruido); se anuncia como vendedor solo si tiene oferta |
| | `bateria.py` | arbitraje: su **política** decide vender / comprar / mantener; la subasta la ejecuta |
| | `estacion.py` | cola con prioridad (SoC crítico primero), compra energía, responde turnos y lecturas de cola |
| | `flota.py` | agregador de VE: pide turno (FIPA-Request); con E3 mantiene una **creencia** por estación |
| | `ciudad.py` | demanda base inelástica |
| | `monitor.py` | observador pasivo: métricas, nunca decide ni envía |
| `policies/` | `base.py`, `reactiva.py` | interfaz de políticas y **E1** (umbrales; línea base) |
| `decision/` | `mdp.py` | MDP genérico: Value Iteration y Policy Iteration (Bellman) |
| | `bateria_mdp.py` | **E2**: MDP de la batería (SoC × precio × franja) |
| | `creencia.py`, `flota_pomdp.py` | **E3**: filtro de Bayes, entropía y QMDP |
| | `calibracion.py` | estima los precios de mercado que usa el MDP a partir de episodios E1 |
| `sim/` | `construir.py` | ensambla plataforma + entorno + mercado + agentes desde la config |
| | `episodio.py` | CLI headless de uno o más días |
| | `simulacion.py`, `mensajes.py` | **fachada para el frontend** y textos/colores de los mensajes |
| `experiments/` | `run_experiments.py` y módulos | suites E1/E2/E3, γ, ruido, clima, demanda; IC 95 % y prueba t; CSV y PNG |
| `graphics/` | `visor.py`, `escena.py`, `hud.py` | visor PyGame de referencia sobre la fachada |

## 3. Un paso de 15 minutos, paso a paso

Un paso = 4 sub-ticks. Cada mensaje tarda **un sub-tick** en llegar; por eso la subasta completa cabe en un paso y el
resultado no depende del orden en que se ejecutan los agentes.

| Momento | Qué pasa | Dónde |
|---|---|---|
| inicio del paso | **el entorno avanza**: clima, llegadas de VE, eventos, nubes | `env/entorno.py: avanzar` |
| | **fase de decisión** de todos los agentes (en orden por nombre): la batería consulta su política (E1 o E2) y se anuncia o no como vendedora en el DF; el generador calcula su oferta | `preparar_paso` |
| sub-tick 0 | compradores (estaciones, ciudad, batería que carga) envían **CFP** a los vendedores del DF. Flotas: piden turno (**REQUEST**); con E3 primero **predicen** su creencia y consultan la cola | `al_inicio_de_paso` |
| sub-tick 1 | vendedores responden **PROPOSE** (o REFUSE) atendiendo los CFP por precio máximo descendente | `VendedorCN` |
| sub-tick 2 | compradores cierran: orden de mérito por precio, adjudicación parcial; **ACCEPT / REJECT** | `CompradorCN` |
| sub-tick 3 | vendedores entregan lo real: **INFORM** o **FAILURE** (+ copia al Monitor). Todos escriben su medidor. Estaciones cargan VE | `al_cierre_de_paso` |
| fin del paso | **liquidación física**: la red reparte flujos con capacidades; lo que falta se importa, lo que sobra se exporta; si una línea se satura hay **ENS** (apagón) o **recorte** | `market/liquidacion.py` |

Detalle de mensajes y reglas: `docs/protocolo_contract_net.md`.

## 4. Dónde está cada concepto del curso

| Concepto | Implementación | Documento |
|---|---|---|
| Sistema multiagente abierto | altas/bajas en caliente (`register_agent`, `agregar_generador`), DF por servicios | `docs/decisiones.md` |
| Protocolos FIPA | Contract-Net (energía), Request (turnos y lecturas de cola) | `docs/protocolo_contract_net.md` |
| AEIO (agentes, entorno, interacciones, organización) | | `docs/aeio.md` |
| Entorno estocástico | Markov de nubosidad, Poisson de llegadas, eventos | `docs/diccionario_entorno.md` |
| MDP y ecuación de Bellman, γ | `decision/mdp.py`, `decision/bateria_mdp.py` | `docs/mdp_pomdp.md` |
| POMDP, creencia bayesiana, entropía | `decision/creencia.py`, `decision/flota_pomdp.py` | `docs/mdp_pomdp.md` |
| Experimentos (≥ 30 episodios, IC, prueba t) | `experiments/` | `docs/decisiones.md` §16 |

## 5. Cómo extender sin romper nada

- **Un dato nuevo para la interfaz:** agregarlo al `estado_publico()` del agente (solo su propio estado) o al entorno, y
  exponerlo en `Simulacion.instantanea()`. Documentarlo en `docs/api_frontend.md` y probarlo en `tests/test_simulacion.py`.
- **Un comando nuevo de la demo:** método en `Simulacion` que use la API de eventos del entorno
  (`entorno.disparar_evento`), cambie políticas o agregue agentes. Nunca modificar el estado interno de un agente.
- **Un parámetro:** en `config/default.json`, no en el código.
- Antes de proponer un commit: `python -m pytest` y `python -m experiments.run_experiments --episodios 2 --headless`.
