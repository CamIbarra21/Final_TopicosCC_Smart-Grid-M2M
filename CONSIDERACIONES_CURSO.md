# Consideraciones del curso para el Trabajo Final: Smart Grid M2M

**Alternativa elegida:** 3. Gobernanza Descentralizada de Microrredes Energéticas y Movilidad (Smart Grid M2M).

Este documento reúne los **conceptos de clase**, las **funcionalidades de los demos del profesor** y las **librerías** que **se pueden** aprovechar en el proyecto. Ninguno es obligatorio por sí mismo: son opciones para elegir. Lo que **sí exige** el enunciado está en la sección 1, como referencia.

---

## 1. Lo que exige el enunciado (resumen)

| Fase | Exigencia | Rúbrica |
|---|---|---|
| I. Análisis | Alcance en CC (decisión secuencial, coordinación distribuida, complejidad PSPACE / estocasticidad); necesidades técnicas (latencia, tolerancia a fallos, escalabilidad) y de negocio; variables internas y externas con causa-efecto; **matriz de priorización**; **3 alternativas** algorítmicas comparadas y una elegida | 6 pts (con la Fase II) |
| II. Formalización | Tupla **MDP ⟨S, A, T, R, γ⟩** o **POMDP ⟨S, A, Z, T, O, R, γ⟩** con actualización bayesiana de b_t; diseño **AEIO / VOWELS** (Agentes, Entorno, Interacciones, Organización) | |
| III. Implementación | **Python obligatorio**: simulador estocástico + Value/Policy Iteration (o aproximación) + **visualización en tiempo real**. JADE/FIPA en Java es **opcional** | 6 pts (con la Fase IV) |
| IV. Experimentos | Múltiples episodios; **política óptima vs. política base**; sensibilidad (γ ∈ {0.5, 0.9, 0.99}, ruido); **≥ 6 fuentes** indexadas en formato IEEE; conclusiones propias con métricas | |
| Entregables | Repo con README, scripts de experimentos y **logs**; paper IEEE de 6–8 páginas; demo en vivo **sin fallos** + preguntas individuales | 8 pts (exposición) |

Específico de la Alternativa 3:

- **Roles:** Generadores (solar/eólica), Almacenadores (baterías), Estaciones de Carga Rápida y Flotas de Vehículos Eléctricos (VE).
- **Variables externas:** irradiancia intermitente, picos de demanda de tráfico, tarifas dinámicas.
- **Variables internas:** SoC, degradación de baterías, umbral de reserva, γ.
- **Riesgos a modelar:** apagones locales y sobrecostos.
- **Técnicas:** agentes basados en **utilidad**, políticas de compra/venta/almacenamiento con **programación dinámica (MDP/POMDP)**, efecto del horizonte (γ) y **subastas descentralizadas**.

---

## 2. Conceptos de clase aplicables

### 2.1 Semana 11: Agentes y MDP

| Concepto | Cómo aplicarlo en la Smart Grid |
|---|---|
| **Tipos de agente** (reflejo simple, basado en modelo, en objetivos, en utilidad, que aprende) | La política base es un **agente reflejo**, por ejemplo "si SoC < 30 % cargo; si el precio es alto vendo". La política óptima es un **agente basado en utilidad**. Comparar ambos cumple la Fase IV |
| **Propiedades del entorno** | Microrred **parcialmente observable**, **estocástica**, **dinámica**, **multiagente** y **secuencial**. El tiempo puede ser discreto en pasos de 15 min o 1 h |
| **Retorno y valor** G₀ = R₁ + γR₂ + γ²R₃ + … | La recompensa acumulada de una batería en un día, que depende de γ |
| **Factor de descuento γ** | γ bajo: batería "miope" que vende ya. γ alto: guarda energía para el pico nocturno. Es el experimento obligatorio γ ∈ {0.5, 0.9, 0.99} |
| **Juego del dado (seguir / salir)** | Es análogo a **"vender ahora a precio seguro" vs. "guardar y arriesgar"** por un precio mayor en el pico. Sirve como ejemplo didáctico en el paper y en la expo |
| **Ecuación de Bellman**, Q(s,a) = Σ T(s,a,s')[R + γV(s')] | Base de todos los solvers |
| **Policy evaluation** | Evaluar la política reactiva con el modelo (V^π) y compararla con V* |
| **Value Iteration** | Solver principal de la batería: S = (SoC, nivel de precio, franja horaria) es pequeño y discreto |
| **Policy Iteration** | Segundo solver para **validar** que da la misma política (el notebook hace esta verificación cruzada) |
| **Experimentos de descuento, ruido y costo por paso** | El notebook de la semana 11 (sección 8) tiene exactamente esta estructura: variar un factor y fijar los demás |
| **Validar con episodios (predicción vs. experiencia)** | Comparar V^π predicho por Bellman con el retorno medio simulado (Monte Carlo). Es la sección 9 del notebook |
| **Comprobaciones numéricas** | Probar que las transiciones suman 1, que el residuo de Bellman es menor que ε y que VI y PI coinciden. Son buenos tests automáticos |

**Lo que hay que agregar más allá de clase (lo pide el enunciado):** POMDP y creencias.

- **Creencia** b_t(s): distribución sobre estados ocultos, por ejemplo la **congestión real de una estación** (libre / media / saturada), que la flota no ve directamente.
- **Actualización bayesiana:** b'(s') ∝ O(z | s', a) · Σ_s T(s, a, s') · b(s).
- **Entropía de la creencia:** H(b) = −Σ b(s) log b(s), una métrica de incertidumbre. El enunciado la menciona explícitamente.
- **Aproximaciones tratables:** **QMDP** (la más simple: Q(b,a) = Σ_s b(s)·Q_MDP(s,a)), **PBVI** (point-based) o **Monte Carlo / POMCP**. Para el paper basta argumentar que el POMDP exacto es **PSPACE-completo** y que por eso se usa una aproximación.

### 2.2 Semana 12: Sistemas Multi-Agente (Open & Decentralized AI)

| Concepto | Cómo aplicarlo |
|---|---|
| **Requisitos de los sistemas abiertos y descentralizados**: apertura, no centralización, distribución, normas, bucles micro-macro | **No hay operador central**: la asignación de energía sale de **subastas entre agentes**. **Apertura**: se puede **agregar o quitar agentes en caliente** (un generador o un VE nuevo) usando el DF |
| **VOWELS / AEIO** (Demazeau) | Es la estructura de la Fase II: **A**gentes, **E**ntorno, **I**nteracciones, **O**rganización |
| **Principios de MAS**: distribución, descentralización, coordinación, comportamiento emergente | El **precio de equilibrio** y el balance oferta-demanda **emergen** de las subastas locales |
| **Principios de agente**: situado, reactivo, pro-activo, social, consciente de la organización | Por ejemplo, la batería es pro-activa (compra en el valle anticipando el pico) y la flota es social (negocia turnos de carga) |
| **Arquitecturas**: reactiva, deliberativa (**BDI**), **híbrida** (Touring Machines, InterRaP) | Una **capa reactiva** para emergencias (SoC < reserva → corta la venta; sobrecarga de línea → corta la carga) y una **capa deliberativa** con la política MDP/POMDP |
| **BDI** (Belief-Desire-Intention) | *Beliefs* = b_t y el estado observado; *Desires* = maximizar la utilidad y no causar apagones; *Intentions* = el plan actual (cargar hasta las 18 h, vender en el pico) |
| **Actos de habla / FIPA-ACL** | Performativas `CFP`, `PROPOSE`, `ACCEPT_PROPOSAL`, `REJECT_PROPOSAL`, `INFORM`, `REQUEST`, `AGREE`, `REFUSE`, `FAILURE` |
| **Protocolos de interacción**: **FIPA-Contract-Net**, FIPA-Request | Contract-Net para comprar energía: la estación lanza un CFP, los generadores y baterías proponen, y se adjudica al mejor. FIPA-Request para que una flota pida un turno |
| **Subastas y negociación** | Subasta **doble continua** o **subasta de sobre cerrado por ronda**, Vickrey (segundo precio) como opción teórica. Mencionar el **bienestar social** y la eficiencia de asignación |
| **Normas** | Reglas de la organización, por ejemplo: "ninguna batería puede bajar de la reserva mínima en hora pico" o "prioridad de carga a VE con SoC crítico". Se pueden aplicar con sanciones (multas) |
| **Confianza y reputación** (*trust & reputation*) | Opcional: un generador que **no entrega** lo prometido (por una nube) pierde reputación y recibe menos contratos. Es muy defendible en un sistema abierto |
| **Formación de coaliciones** | Opcional: varias baterías pequeñas se agrupan para cubrir un pedido grande |
| **Bucles micro-macro / emergencia** | Las decisiones locales (micro) producen la curva de precio y la estabilidad de la red (macro). Es buen gráfico para el paper |
| **Plataformas** (JADE, Jason, Jadex, JaCaMo) | Citarlas en el análisis de alternativas. Implementar en Python imitando JADE, como hace el profesor |

### 2.3 Unidades 1 y 2: CSP y COP (opcional, suma puntos en el análisis)

- **Asignación de energía como COP:** maximizar el bienestar (o minimizar el costo) sujeto a restricciones de **capacidad de línea**, **balance oferta = demanda**, **SoC mínimo/máximo** y **potencia máxima de carga**.
- Se puede presentar como la **"Estrategia centralizada óptima"** (por ejemplo con OR-Tools CP-SAT) y usarla como **cota superior** contra la que comparar la solución descentralizada. Sirve para hablar del "precio de la descentralización".
- **Heurísticas vs. óptimo:** las subastas son una heurística distribuida; el COP es el óptimo centralizado. Es buena discusión para la Fase I (las 3 alternativas).

---

## 3. Funcionalidades de los demos del profesor reutilizables

Los dos demos (Torre de Control 3D y Zombies v2) comparten el **mismo micro-framework al estilo JADE en Python**. Conviene reutilizarlo tal cual.

### 3.1 Núcleo de agentes: `agents/acl.py` y `agents/behaviours.py`

| Pieza | Qué hace | Uso en la Smart Grid |
|---|---|---|
| `Performative` (Enum) | INFORM, PROPOSE, ACCEPT/REJECT_PROPOSAL, REQUEST, ALERT, CONFIRM, NOT_UNDERSTOOD… | **Agregar `CFP`, `REFUSE`, `AGREE`, `FAILURE`** para un Contract-Net completo |
| `AID` | Identificador del agente (`local_name`) | Igual |
| `ACLMessage` | `performative`, `content`, `data` (diccionario, en la versión Zombies), `create_reply()`, `add_receiver()` | Ofertas con `data={"kwh": 12, "precio": 0.31, "ronda": 5}`. Conviene agregar `conversation_id` y `reply_by` (FIPA) |
| `DFService` | Directorio Facilitador (páginas amarillas): registro y búsqueda | **Descubrir vendedores** por servicio ("venta_energia"). Es clave para la **apertura** (agentes que entran y salen) |
| `AgentPlatform` | Registro de agentes, entrega de mensajes, `step(dt)`, `log()`, contadores, `radio_beams`, `effects_3d`, `trigger_sound()` | Motor de la simulación. Los **radio beams** dibujan cada mensaje; los contadores alimentan las métricas |
| `BaseAgent` | `setup()`, `receive()`, `send()`, `do_delete()`, `step()` | Clase base de los 4 roles |
| `CyclicBehaviour` | Se ejecuta cada paso (leer el buzón, mover) | Receptor de mensajes y capa reactiva |
| `TickerBehaviour(ms)` | Cada N ms, con `initial_delay_ms` para escalonar | Rondas de subasta, reportes periódicos y actualización de creencias |
| `OneShotBehaviour` | Una sola vez | Calcular la política MDP en el `setup()` |
| `ParallelBehaviour` | Varios behaviours a la vez | Agente híbrido: capa reactiva + capa deliberativa + receptor |
| `HostAgent` | Despliega N agentes de cada tipo | Despliegue de la microrred desde una configuración |
| Agente coordinador pasivo (`TorreAgent` / `EdificioAgent`) | Recibe reportes y registra en el log | Un **MonitorAgent** que **solo observa y mide**, sin decidir, para no romper la descentralización |

### 3.2 Patrones de lógica de los demos

| Patrón | Dónde está | Equivalente en la Smart Grid |
|---|---|---|
| Recurso compartido con exclusión mutua | Torre: la pista | Capacidad de la línea o de los conectores de una estación |
| Cola FIFO con prioridad | Torre (versión modificada): emergencia por combustible | Cola de carga con prioridad para VE con SoC crítico |
| Límite de rechazos → abandono | Torre: el avión se desvía | VE que no consigue turno tras N intentos y **cambia de estación** |
| Función de utilidad para elegir | Zombies: salida más segura = distancia + penalización | VE elige estación = precio + tiempo de espera esperado + distancia + riesgo |
| Máquina de estados por agente | Avión, brigadista | Batería: CARGANDO / DESCARGANDO / RESERVA / MANTENIMIENTO |
| Rol líder-seguidores y delegación | Brigadista | Opcional: **agregador** de una flota que negocia en nombre de sus VE |
| Cascada de fallos | Brigadista mordido → grupo infectado | **Apagón en cascada**: si cae un nodo, la sobrecarga se propaga a sus vecinos. Muy visual para la demo |
| Detección y prevención de deadlocks | Fix de la puerta, capacidad mínima | Evitar que dos agentes esperen ofertas mutuamente (*timeouts* con `reply_by`) |
| Desfase inicial de los tickers | `initial_delay_ms` escalonado | Evitar que todas las subastas abran en el mismo instante |

### 3.3 Visualización (PyGame + NumPy)

| Funcionalidad | Dónde está | Idea para la Smart Grid |
|---|---|---|
| Ventana PyGame, bucle principal con `dt` y velocidad de simulación | `main.py` | Igual |
| Teclas: pausa (Espacio), velocidad (+/−), reinicio (R), audio (M), cambiar N y M (Q/W/A/S), enfocar piso (1–8) | `main.py` (Zombies) | Cambiar de **política en vivo** (reactiva / MDP / POMDP), **γ**, **ruido**, **agregar o quitar agentes** (apertura) |
| HUD superior con contadores | `graphics/hud.py` | Hora del día, irradiancia, precio, demanda total, **apagones**, costo acumulado |
| Panel de consola con el log de mensajes ACL coloreado | `hud.py` | Log de subastas: CFP, PROPOSE, adjudicaciones |
| **Radio beams** (línea entre emisor y receptor, coloreada por performativa) | `engine3d.py` | Muy útil para mostrar la negociación en la demo |
| Efectos flotantes ("SALVADO!", "PISO DESPEJADO") | `effects_3d` | "APAGÓN!", "VENDIDO 12 kWh", "PICO" |
| Sonidos por evento | `assets/sounds`, `trigger_sound()` | Opcional (alerta de apagón) |
| Motor 3D propio con proyección NumPy y cámara orbital | `engine3d.py` | Opcional. **Una vista 2D cenital es más simple y legible** para una red eléctrica |
| Ejecución sin pantalla (`SDL_VIDEODRIVER=dummy`) | Usado en las pruebas | **Separar simulación y render** para correr experimentos sin ventana |

### 3.4 Notebooks (MDP)

- Clase `MDP` con `rewards`, `transition`; `value_iteration`, `extract_policy`, `policy_evaluation`, `policy_improvement` y `policy_iteration`.
- `simular_episodio` y `evaluar_por_simulacion` (Monte Carlo).
- Mapas de calor de V y flechas de política con **matplotlib/seaborn**: replicables para la política de la batería, como heatmap de SoC × precio con la acción óptima.

---

## 4. Librerías sugeridas

| Librería | Para qué | ¿La usa el profesor? |
|---|---|---|
| **NumPy** | Matrices T y R, Bellman vectorizado, procesos estocásticos | Sí (demos y notebooks) |
| **PyGame** | Visualización en tiempo real | Sí (demos) |
| **Matplotlib / Seaborn** | Gráficos de resultados y heatmaps de V y π | Sí (notebooks) |
| **Pandas** | Logs de experimentos y tablas de métricas (CSV) | Sí (notebook semana 11) |
| SciPy | Distribuciones (Poisson para llegadas de VE, Beta para irradiancia), pruebas estadísticas (t-test entre políticas) | Mencionada en el enunciado |
| Mesa | Alternativa de framework ABM con scheduler y DataCollector | Mencionada en el enunciado (opcional) |
| Gymnasium / PettingZoo | Interfaz estándar de entorno multiagente (`reset`/`step`) | Mencionada en el enunciado (opcional) |
| OR-Tools (CP-SAT) | Baseline centralizado óptimo como COP (unidades 1 y 2) | Opcional |
| pytest | Pruebas automáticas (Bellman, creencias, subastas) | Recomendado |
| tqdm | Barra de progreso en experimentos | Opcional |
| JADE (Java) + Py4J o sockets | Módulo FIPA opcional | Opcional (bonus del enunciado) |

---

## 5. Propuesta de arquitectura (referencial)

### 5.1 Agentes (Organización: roles)

| Agente | Decide | Modelo de decisión | Mensajes |
|---|---|---|---|
| **GeneradorAgent** (solar/eólico) | Cuánta energía ofertar y a qué precio mínimo | Reactivo o de utilidad (su producción depende del clima; no almacena) | Responde a CFP con `PROPOSE`; `INFORM` de entrega; `FAILURE` si una nube reduce la producción |
| **BateriaAgent** (almacenador) | Cargar / descargar / mantener, y a qué precio | **MDP** (Value Iteration). S = (SoC, nivel de precio, franja horaria); A = {cargar, descargar, mantener}; R = ingreso − costo − degradación − penalización por reserva | Compra (emite CFP) y vende (responde CFP) |
| **EstacionCargaAgent** | Cuánta energía comprar, qué precio cobrar a los VE, a quién atender | Utilidad, con cola con prioridad | Emite `CFP` a vendedores; `INFORM "estado_cola"` (ruidoso) a las flotas; acepta `REQUEST` de turno |
| **FlotaVEAgent** (o un agente por VE) | A qué estación ir y cuándo cargar | **POMDP**: estado oculto = congestión real de las estaciones; observación = reporte ruidoso de la cola; creencia b_t con Bayes; política QMDP | `REQUEST` de turno; `AGREE`/`REFUSE`; abandono tras N rechazos |
| **MonitorAgent** (pasivo, opcional) | Nada: solo mide | — | Recibe `INFORM` de métricas; **no** da órdenes (se mantiene la descentralización) |

### 5.2 Entorno (no es un agente)

- **Clima:** irradiancia = curva diaria (seno) × factor de nubosidad (cadena de Markov: despejado / parcial / nublado) + ruido. Viento como proceso aleatorio.
- **Demanda de movilidad:** llegadas de VE con distribución **Poisson** y tasa variable por hora (picos de 7–9 h y 18–20 h).
- **Tarifa de la red externa:** por franja (valle / normal / pico), como precio de respaldo e importación cara.
- **Topología:** grafo de nodos (generadores, baterías, estaciones) y líneas con capacidad máxima. Una línea saturada o un nodo con demanda no cubierta significa **apagón local**.

### 5.3 Interacciones: protocolo de subasta (FIPA-Contract-Net por ronda)

```
Comprador (Estación o Batería)          Vendedores (Generadores, Baterías), buscados en el DF
   │── CFP {kwh, precio_max, reply_by} ──────────▶│
   │◀──────────── PROPOSE {kwh, precio} ──────────│  (o REFUSE)
   │  ordena las ofertas por precio (y reputación)
   │── ACCEPT_PROPOSAL ──▶ ganador(es)             │
   │── REJECT_PROPOSAL ──▶ el resto                │
   │◀──────────── INFORM "entregado" / FAILURE ────│
```

### 5.4 Las 3 alternativas para la Fase I (y los baselines de la Fase IV)

| Estrategia | Descripción | Complejidad | Rol en el proyecto |
|---|---|---|---|
| E1. Reactiva | Reglas por umbral (SoC, precio) | O(1) por decisión; no es óptima | **Política base** |
| E2. MDP con observabilidad total | Value Iteration suponiendo que se conoce todo | Polinomial en \|S\|·\|A\| | Intermedia; cota optimista |
| E3. Híbrida POMDP + subastas | Capa reactiva + MDP/QMDP con creencias + Contract-Net | El POMDP exacto es PSPACE-completo, por eso se usa QMDP | **Solución elegida** |

### 5.5 Métricas para experimentos

- Energía no servida (kWh) y **número de apagones** (rúbrica: "riesgo de apagones").
- **Costo operativo total** e ingreso por agente (rúbrica: "sobrecostos").
- Tiempo medio de espera de los VE y tasa de abandono.
- Energía renovable desperdiciada (*curtailment*) y % de autoconsumo renovable.
- Degradación acumulada de las baterías (ciclos equivalentes).
- **Entropía media de la creencia** H(b_t) de las flotas (la pide el enunciado).
- Precio medio de adjudicación y **bienestar social**.

Experimentos:

- γ ∈ {0.5, 0.9, 0.99}.
- Ruido de observación (σ bajo / medio / alto).
- Variabilidad del clima.
- Número de agentes (escalabilidad).
- E1 vs. E2 vs. E3.

Cada configuración con ≥ 30 episodios y semillas fijas; reportar media ± desviación estándar o un intervalo de confianza, más una prueba t.

### 5.6 Visualización propuesta (2D cenital con PyGame)

- **Mapa:** nodos con íconos (sol, aerogenerador, batería con barra de SoC, estación con su cola) unidos por líneas de la red.
- **Flujo de energía:** partículas que viajan por las líneas; el grosor indica los kW y el color el precio.
- **VE:** puntos que se mueven por calles hacia las estaciones; su color indica el SoC.
- **Ciclo día/noche:** el fondo se oscurece con la hora y una barra de irradiancia acompaña.
- **Mensajes:** *radio beams* como en el demo (CFP en azul, PROPOSE en amarillo, ACCEPT en verde, REJECT/FAILURE en rojo) y un panel de log.
- **HUD:** reloj de simulación, precio actual, oferta vs. demanda (sparkline), apagones, costo, política activa y γ.
- **Controles en vivo:** cambiar de política (1/2/3), γ, ruido, **agregar un generador o un VE** (demuestra la apertura), provocar una **nube** o un **pico de tráfico** (demuestra robustez), pausa y velocidad.
- **Modo sin pantalla** para los experimentos.

### 5.7 Estructura de repositorio sugerida

```
smartgrid/
├── README.md               # instalación, ejecución, experimentos
├── AGENTS.md               # reglas para asistentes de código
├── requirements.txt
├── main.py                 # demo visual
├── config/                 # escenarios (YAML/JSON): nº de agentes, clima, γ, ruido, semillas
├── core/                   # acl.py, behaviours.py, platform (basados en los demos)
├── env/                    # clima.py, movilidad.py, tarifas.py, red.py (topología)
├── agents/                 # generador.py, bateria.py, estacion.py, flota_ve.py, monitor.py, host.py
├── decision/               # mdp.py (VI/PI), bateria_mdp.py, pomdp.py (creencias, QMDP), reactiva.py
├── negotiation/            # contract_net.py, subasta.py, reputacion.py (opcional)
├── graphics/               # renderer2d.py, hud.py
├── experiments/            # run_experiments.py, analisis.ipynb, results/ (CSV, gráficos, logs)
├── tests/                  # pytest
└── jade/ (opcional)        # módulo Java/JADE + puente
```
