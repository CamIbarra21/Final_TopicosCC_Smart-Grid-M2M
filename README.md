# Smart Grid M2M: gobernanza descentralizada de microrredes energéticas y movilidad

Trabajo final de **Tópicos en Ciencias de la Computación** (UPC), Alternativa 3.
Sistema multiagente abierto y descentralizado en Python: generadores, baterías, estaciones de carga y flotas de
vehículos eléctricos negocian energía con subastas FIPA-Contract-Net y deciden con MDP/POMDP.

> Estado: lógica completa (agentes, subasta Contract-Net, E1 reactiva, E2 MDP, E3 POMDP, experimentos) y **fachada para el
> frontend** (`sim/simulacion.py`). Pendiente: diseño visual final y demo. Mapa del sistema: `docs/arquitectura.md`.

## Integrantes

1. Camila Ibarra
2. Sofia Miranda
3. Lizbeth Olivera
   
## Instalación

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell): `python -m venv .venv` · `.venv\Scripts\Activate.ps1` · `pip install -r requirements.txt`.
Linux/macOS: `python3 -m venv .venv` · `source .venv/bin/activate` · `pip install -r requirements.txt`.

Requiere Python ≥ 3.10.

## Tests

```bash
python -m pytest -q
```

## Simular un día (sin pantalla)

```bash
python -m sim.episodio --dias 1 --semilla 42
python -m sim.episodio --config config/escenario_nube_13h.json --csv salida.csv
python -m sim.episodio --dias 1 --semilla 42 --politica E2 --gamma 0.99   # baterías con MDP (E1 = reactiva, por defecto)
python -m sim.episodio --config config/escenario_congestion.json --politica-flota E3   # flota con POMDP (E3) en un caso con una estación chica
python -m decision.calibracion --semillas 1 2 3 4 5                       # recalibra los precios de mercado del MDP
```

## Experimentos (sin pantalla)

```bash
python -m experiments.run_experiments --episodios 2 --headless              # humo rápido (suite "politicas")
python -m experiments.run_experiments --suite todo --episodios 30           # corrida completa: >= 30 episodios por configuración
python -m experiments.run_experiments --suite gamma --episodios 30 --workers 4
```

Suites: `politicas` (E1/E2/E3 y combinaciones, escenario por defecto y de congestión), `gamma` (γ ∈ {0,5, 0,9, 0,99}), `ruido`
(σ del sensor de cola, con la flota conociendo o no el σ real), `clima` (por defecto vs nube + pico + falla) y `demanda` (llegadas de VE ×1, ×2, ×3).
Todas las configuraciones usan las mismas semillas (diseño pareado) y el resultado no depende de `--workers`. Salidas en
`experiments/results/<suite>/` (no se versionan): `episodios.csv`, `resumen.csv` (media, desviación, IC 95 %), `pruebas_t.csv` (t pareada contra la
base), `manifiesto.json`, `log.txt` y los gráficos PNG.

## Ver la microrred (visor 2D)

```bash
python -m graphics.visor                                      # microrred por defecto
python -m graphics.visor --config config/escenario_nube_13h.json --velocidad 4
python -m graphics.visor --segundos-por-paso 5                # más lento (defecto: 15 min simulados cada 2 s)
python -m graphics.visor --politica E2 --gamma 0.99           # baterías con MDP
python -m graphics.visor --politica-flota E3                  # flotas con POMDP
```

Controles:

| Tecla | Acción | | Tecla | Acción |
|---|---|---|---|---|
| `Espacio` / botón PAUSA | pausa | | `N` | nube sobre los paneles |
| `↑`/`↓` o `+`/`-` | velocidad | | `T` | pico de tráfico de VE |
| `→` o `S` (en pausa) | un sub-tick | | `F` | falla de un generador |
| `1` / `2` / `3` | estrategia E1 · E2+E1 · E2+E3 | | `O` | más ruido en los sensores |
| `D` | γ del MDP: 0,5 → 0,9 → 0,99 | | `G` | entra un generador nuevo |
| ratón sobre un nodo / clic en un comprador | estado y decisión del agente / tablero de su subasta |
| ratón / clic en bolita | información del mensaje | | `V` | un VE más en la flota |
| `B` | mensajes: solo la subasta → todos → ocultos | | `R` | reiniciar (misma semilla) |
| `P` | mostrar/ocultar el panel lateral (resultados, creencia E3, comparación) | | `Esc` / `Q` | salir |
Sin pantalla (capturas y pruebas): `python -m graphics.visor --dummy --saltar-pasos 54 --max-frames 5 --captura f.png`.

## Frontend (diseño visual)

La interfaz se conecta **solo** a la fachada `sim.simulacion.Simulacion`: avanza el tiempo, lee una instantánea JSON con
todo lo que se dibuja y aplica los comandos de la demo. No hace falta tocar la lógica.

```python
from sim.simulacion import Simulacion
sim = Simulacion(politica_bateria="E2", politica_flota="E3")
sim.avanzar_subtick()
estado = sim.instantanea()      # tiempo, entorno, red, agentes, mensajes, balance, apagón, acumulados, log
sim.provocar_nube()
```

Contrato completo (campos, unidades, comandos, colores): **`docs/api_frontend.md`**. Ejemplo funcional: `graphics/visor.py`.

## Estructura

```
core/          ACL extendido, DF por servicios, comportamientos JADE, plataforma headless, reloj, configuración
env/           entorno estocástico: clima, movilidad, tarifas, red con capacidades y API de eventos
market/        subasta FIPA-Contract-Net y liquidación física de la red
agents/        generador, batería, estación, flota de VE, ciudad y monitor
policies/      políticas de decisión intercambiables (E1 reactiva; E2 y E3 usan `decision/`)
decision/      MDP (Value/Policy Iteration), batería E2 y flota E3 (creencia bayesiana + QMDP)
sim/           ensamblado del sistema, episodios headless y fachada para el frontend (simulacion.py)
experiments/   suites de experimentos, métricas, estadística y gráficos (resultados en experiments/results/)
graphics/      visor 2D de referencia con PyGame (único paquete que lo importa; usa solo la fachada)
config/        escenarios en JSON (default.json; los escenarios heredan con "heredar")
docs/          arquitectura, API del frontend, decisiones, protocolo, MDP/POMDP y AEIO
tests/         pytest
```

La simulación corre **sin PyGame** (modo headless); el render solo lee el estado.

## Créditos

El núcleo de agentes (`core/`) adapta el micro-framework estilo JADE de los demos del profesor
(*Zombies_v2* y *Torre de Control 3D*): `ACLMessage`, `Performative`, `AID`, `DFService`, `AgentPlatform`,
`BaseAgent` y los `Behaviour`. El material original no se versiona en este repositorio.
