# Smart Grid M2M: gobernanza descentralizada de microrredes energéticas y movilidad

Trabajo final de **Tópicos en Ciencias de la Computación** (UPC), Alternativa 3.
Sistema multiagente abierto y descentralizado en Python: generadores, baterías, estaciones de carga y flotas de
vehículos eléctricos negocian energía con subastas FIPA-Contract-Net y deciden con MDP/POMDP.

> Estado: **etapa 2b** (visual mínima) sobre los agentes con subasta Contract-Net y política reactiva E1. Las demás etapas están descritas en `docs/decisiones.md`.

## Instalación

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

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

## Ver la microrred (visor 2D)

```bash
python -m graphics.visor                                      # microrred por defecto
python -m graphics.visor --config config/escenario_nube_13h.json --velocidad 4
python -m graphics.visor --segundos-por-paso 5                # más lento (defecto: 15 min simulados cada 2 s)
python -m graphics.visor --politica E2 --gamma 0.99           # baterías con MDP
python -m graphics.visor --politica-flota E3                  # flotas con POMDP
```

Controles: `Espacio` o botón **PAUSA** · ratón sobre una bolita = su información · clic en una bolita = pausa y fija el cuadro · `↑`/`↓` o `+`/`-` velocidad · `→` o `S` un sub-tick (en pausa) · `B` rayos de radio · `Esc`/`Q` salir.
Sin pantalla (capturas y pruebas): `python -m graphics.visor --dummy --saltar-pasos 54 --max-frames 5 --captura f.png`.

## Estructura

```
core/          ACL extendido, DF por servicios, comportamientos JADE, plataforma headless, reloj, configuración
env/           entorno estocástico: clima, movilidad, tarifas, red con capacidades y API de eventos
market/        subasta FIPA-Contract-Net y liquidación física de la red
agents/        generador, batería, estación, flota de VE, ciudad y monitor
policies/      políticas de decisión intercambiables (E1 reactiva; E2 y E3 usan `decision/`)
decision/      MDP (Value/Policy Iteration), batería E2 y flota E3 (creencia bayesiana + QMDP)
sim/           ensamblado del sistema y episodios headless
graphics/      visor 2D con PyGame (único paquete que lo importa; solo lee el estado)
config/        escenarios en JSON (default.json; los escenarios heredan con "heredar")
docs/          decisiones de diseño, formalización MDP/POMDP y diseño AEIO
tests/         pytest
```

La simulación corre **sin PyGame** (modo headless); el render solo lee el estado.

## Créditos

El núcleo de agentes (`core/`) adapta el micro-framework estilo JADE de los demos del profesor
(*Zombies_v2* y *Torre de Control 3D*): `ACLMessage`, `Performative`, `AID`, `DFService`, `AgentPlatform`,
`BaseAgent` y los `Behaviour`. El material original no se versiona en este repositorio.
