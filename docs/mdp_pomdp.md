# Formalización MDP / POMDP (borrador)

Fase II. La sección 1 (batería, etapa 3) y la sección 3 (flota, etapa 4) están implementadas en `decision/`. Las cifras reales y los hallazgos están en `decisiones.md` §14 y §15.

## 1. MDP de la batería ⟨S, A, T, R, γ⟩

| Elemento | Definición |
|---|---|
| S | (SoC, nivel de precio, franja). SoC en 11 niveles (0, 10, …, 100 %; con 250 kWh, 1 nivel = 25 kWh); precio ∈ {bajo, medio, alto}; franja de 15 min ∈ {0, …, 95}. 3 168 estados |
| A | {mantener, cargar, descargar}; cargar/descargar mueve un nivel de SoC. Las que violan la reserva (20 %) o el tope (90 %) son inválidas |
| T | SoC: determinista dado A (± energía por paso, con eficiencia). Precio: cadena de Markov exógena (sección 1.1). Franja: avanza +1 mod 96 |
| R | ingreso por venta − costo de compra − degradación por kWh ciclado (0,02 S/kWh); precio de mercado por nivel calibrado: 0,23 / 0,39 / 0,93 S/kWh. No hay penalización: las acciones inválidas se enmascaran |
| γ | configurable; experimentos con {0,5, 0,9, 0,99} |

Ecuación de Bellman: `Q(s,a) = Σ_s' T(s,a,s')·[R(s,a,s') + γ·V(s')]`, `V*(s) = max_a Q(s,a)`.

### 1.1 De dónde sale el "nivel de precio" del MDP

El precio **real** de la microrred sale de las subastas Contract-Net: es **endógeno** (depende de lo que ofrecen y piden los
agentes, incluida la propia batería). Un MDP necesita un modelo de transición **fijo y conocido** de sus variables de
estado, así que la batería **no** modela las subastas: usa un modelo **exógeno** del precio.

- **Modelo:** una cadena de Markov de 3 niveles {bajo, medio, alto} **dependiente de la franja horaria**
  (matriz P_f por bloque de franjas, p. ej. valle / normal / pico).
- **Calibración implementada:** la cadena sigue la tarifa por franja (`prob_tarifa` = 0,85, el resto a los niveles vecinos) y el precio de cada nivel sale del historial de E1 (`python -m decision.calibracion`). La opción 2 de abajo (cadena aprendida del historial) queda como mejora. Orden de preferencia original:
  1. *Tarifa externa por franja* (config): fija el nivel central de cada franja (valle → bajo, pico → alto).
  2. *Historial simulado:* se corren episodios con E1 (reactiva) y se discretiza el precio medio de adjudicación por franja
     en 3 niveles por terciles; las frecuencias de transición dan P_f. Es un procedimiento offline y reproducible
     (semilla fija) que se guarda en `config/`.
- **Limitación honesta:** la batería ignora su propio impacto en el precio (supuesto de *price taker*). Es aceptable
  porque cada batería es pequeña frente a la oferta total; se discute en el paper como amenaza a la validez.
- **Conexión con la subasta:** el precio spot observado en cada paso se discretiza al nivel correspondiente y se usa como
  *observación del estado*; el precio mínimo de venta de la batería sale de su costo de oportunidad
  `V(s con energía) − V(s sin energía)` (ver `decisiones.md`, punto 6).

### 1.2 ¿Va la nubosidad en S?

**Propuesta: no.** El estado mínimo que conserva el efecto de γ es (SoC, precio, franja):

- La nubosidad afecta a la batería **solo a través del precio** (menos sol → menos oferta → precio más alto) y eso ya está
  capturado por la cadena de precio. Agregar nubosidad triplica |S| (≈ 9 500) sin una acción nueva que la use.
- El efecto de γ viene de la **franja** (guardar energía hoy para vender en el pico de la noche) y del **precio**;
  ninguno depende de la nube.
- **Verificación (etapa 3):** test que muestra que con γ = 0,5 la política es "miope" (vende ya) y con γ = 0,99 guarda para
  el pico. Si no se cumpliera, se reintroduce la nubosidad y se reporta la comparación.

## 2. Ejemplo didáctico: batería de 4 estados

Análogo al *juego del dado* de clase: **vender ya a precio seguro** vs. **guardar y arriesgar** por un precio mayor.

- Estados: (precio, carga) con precio ∈ {bajo = 1, alto = 3} y carga ∈ {vacía, llena}.
- Acciones: *esperar* (R = 0), *cargar* (R = −precio, vacía → llena), *vender* (R = +precio, llena → vacía).
  Acciones inválidas (cargar llena, vender vacía) dan R = −5 y no cambian la carga.
- Precio: cadena de Markov P(bajo→bajo) = 0,7; P(bajo→alto) = 0,3; P(alto→bajo) = 0,4; P(alto→alto) = 0,6.
- Recompensa de la transición recibida **en el estado actual**; el nuevo precio se sortea con P.

### Value Iteration paso a paso (γ = 0,9; V₀ = 0)

`V_{k+1}(s) = max_a [ R(s,a) + γ · Σ_p' P(p'|p) · V_k(p', carga') ]`

| k | (bajo, vacía) | (bajo, llena) | (alto, vacía) | (alto, llena) |
|---|---|---|---|---|
| 1 | 0 | 1,000 | 0 | 3,000 |
| 2 | 0,440 | 1,440 | 0 | 3,000 |
| 3 | 0,717 | 1,717 | 0,158 | 3,158 |
| 4 | 0,935 | 1,935 | 0,344 | 3,344 |
| 5 | 1,122 | 2,122 | 0,522 | 3,522 |
| … | | | | |
| convergido (186 iter., tol. 1e-9) | 2,77 | 3,77 | 2,17 | 5,17 |

Ejemplo de cálculo, k = 2, (bajo, vacía), acción *cargar*:
`−1 + 0,9 · (0,7·V₁(bajo, llena) + 0,3·V₁(alto, llena)) = −1 + 0,9 · (0,7·1 + 0,3·3) = −1 + 1,44 = 0,44`.

### Efecto de γ

| γ | iteraciones | (bajo, vacía) | (bajo, llena) | (alto, vacía) | (alto, llena) |
|---|---|---|---|---|---|
| 0,5 | 2 | **esperar** | vender | esperar | vender |
| 0,9 | 186 | **cargar** | esperar | esperar | vender |
| 0,99 | > 500 (converge lento) | **cargar** | esperar | esperar | vender |

- **γ = 0,5 (miope):** comprar a precio bajo no se paga dentro del horizonte (Q(cargar) = −0,2 < Q(esperar) = 0), así que
  nunca almacena; y con precio bajo y batería llena vende de inmediato.
- **γ ≥ 0,9 (previsor):** carga cuando el precio es bajo y, con batería llena, **espera** al precio alto
  (en (bajo, llena): Q(esperar) > Q(vender)); vende cuando el precio es alto.
- **Dónde ver la ecuación de Bellman:** con γ = 0,99, Q(alto, llena, vender) = 35,68 > Q(esperar) = 34,85.
- **Nota:** el error de Value Iteration decrece como γ^k, por eso γ = 0,99 requiere muchas más iteraciones que γ = 0,5.

*Script de verificación:* se reproduce con ~40 líneas de NumPy; el test de la etapa 3 compara estas cifras con la
implementación de `decision/mdp.py` (Value Iteration y Policy Iteration deben coincidir).

## 3. POMDP de la flota ⟨S, A, Z, T, O, R, γ⟩

| Elemento | Definición |
|---|---|
| S | congestión oculta de cada estación ∈ {libre, media, saturada} (creencia **factorizada** por estación) |
| A | ir a la estación i, esperar, o cargar en el depósito (lento) |
| Z | cola reportada por la estación (INFORM ruidoso) ∈ {corta, media, larga} |
| T | cadena de Markov de la congestión, dependiente de la hora (picos de 7–9 h y 18–20 h) |
| O(z\|s') | matriz de observación con ruido σ configurable |
| R | − tiempo de espera − precio − penalización por abandono |
| γ | configurable |

Actualización bayesiana: `b'(s') ∝ O(z | s') · Σ_s T(s' | s) · b(s)`.
Entropía de la creencia: `H(b) = −Σ b(s) log₂ b(s)`. Política QMDP: `Q(b, a) = Σ_s b(s) · Q_MDP(s, a)`.
El POMDP exacto es PSPACE-completo, por eso se usa la aproximación QMDP (ignora el valor de la información).

**Implementación (etapa 4):** T es una cadena de 3 niveles con persistencia 0,7 y sesgo hacia subir en horas pico; O sale de `env/lectura.py` con σ = 0,15 (acierta con 1−σ, el error se reparte más a la lectura vecina); R de ir = −espera·costo − prob_abandono·penalización − distancia; en el MDP subyacente las acciones son {ir, esperar} (el depósito lento queda fuera). Los tests reproducen la tabla de abajo (`tests/test_creencia.py`).

### Ejemplo de actualización de creencia (una estación)

Transición T (fila = estado actual, columna = siguiente) y observación O (fila = estado, columna = lectura):

```
T = [[0,70 0,25 0,05]     O = [[0,70 0,25 0,05]     estados: libre, media, saturada
     [0,20 0,60 0,20]          [0,20 0,60 0,20]     lecturas: corta, media, larga
     [0,05 0,25 0,70]]         [0,05 0,25 0,70]]
```

Creencia inicial uniforme b₀ = (1/3, 1/3, 1/3), H = log₂3 = **1,585 bits**.

| Paso | Lectura z | Predicción b̄ = bT | b tras Bayes | H(b) |
|---|---|---|---|---|
| 1 | larga | (0,317; 0,367; 0,317) | (0,051; 0,236; 0,713) | **1,058** |
| 2 | larga | — | (0,013; 0,146; 0,841) | **0,696** |
| 3 | corta | — | (0,381; 0,409; 0,210) | **1,531** |

- Dos lecturas "larga" seguidas concentran la creencia en *saturada* y **bajan la entropía** (menos incertidumbre).
- Una lectura contradictoria ("corta") **vuelve a subir** la entropía: la creencia no se revierte del todo porque el
  sensor es ruidoso (σ). Con ruido mayor, la entropía baja más lento.
- Cálculo del paso 1: `no normalizado = O[:, larga] ⊙ (bT) = (0,05·0,317; 0,20·0,367; 0,70·0,317) = (0,016; 0,073; 0,222)`;
  se divide por la suma (0,311).
