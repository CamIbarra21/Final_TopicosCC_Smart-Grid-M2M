# Diccionario del entorno

Describe, componente por componente, cada parámetro de `config/default.json` (y de los escenarios que heredan de él)
y cada magnitud que expone el entorno (`env/`). Sirve para la sustentación y para el paper (Fase II, entorno).

**Convenciones**

- **Unidades:** potencia en **kW**, energía en **kWh** (kWh = kW × 0,25 por paso de 15 min), dinero en **S/** (soles) por kWh,
  viento en **m/s**, irradiancia en **W/m²**, horas en **horas decimales** (13,5 = 13:30).
- **Origen** de cada fila: **Config** = se lee de `config/*.json`; **Estado** = variable que evoluciona en la simulación;
  **Derivado** = se calcula a partir de otras.
- **Real vs. percibido:** `*_real` es la física del mundo; `percibir_*` es lo que ve un agente (con ruido de sensor).
  Los agentes deciden solo con lo percibido.
- Todo valor está validado al cargar (`desde_dict`): un valor fuera de rango o una clave desconocida lanza `ValueError`.

---

## 0. Tiempo (`tiempo`, módulo `core/config.py`)

| Parámetro | Valor | Unidad | Significado |
|---|---|---|---|
| `minutos_por_paso` | 15 | min | Duración de un **paso de mercado** simulado. Cada paso se hace una subasta Contract-Net. |
| `pasos_por_dia` | 96 | pasos | Un episodio = un día = 24 h × 4. |
| `subticks` | 4 | sub-ticks/paso | Pulsos de la plataforma dentro de un paso; sostienen `CFP → PROPOSE → ACCEPT/REJECT → INFORM`. |
| `dt_subtick` | 0,25 | s de plataforma | Duración real de un sub-tick (1000 ms de plataforma = 1 paso). Solo afecta a la velocidad de la demo. |
| `semilla` (raíz) | 42 | — | Semilla maestra. Cada módulo y cada agente deriva su propio flujo aleatorio de ella, así la misma semilla reproduce el mismo día. |

---

## 1. Clima (`clima`, `env/clima.py`)

Produce la **irradiancia solar** y el **viento**. Ambos son intermitentes y alimentan la oferta de los generadores.

### 1.1 Parámetros de configuración

| Parámetro | Valor | Unidad | Significado |
|---|---|---|---|
| `irradiancia_max_wm2` | 1000 | W/m² | **Irradiancia máxima**: potencia de luz solar que llega por cada metro cuadrado con cielo despejado y el sol en lo más alto. Es el techo de la curva diaria. 1000 W/m² es el valor estándar de un día soleado. |
| `hora_amanecer` | 6,0 | h | Antes de esta hora la irradiancia es 0. |
| `hora_ocaso` | 18,0 | h | Desde esta hora la irradiancia es 0. |
| `ruido_proceso` | 0,05 | fracción | Desviación relativa del **ruido físico** (turbulencia, aerosoles): la irradiancia real varía ±5 % al azar. No es error de sensor; es la naturaleza misma del clima. |
| `nubosidad.estados` | despejado, parcial, nublado | — | Los 3 estados de la **cadena de Markov** de nubosidad. |
| `nubosidad.factores` | 1,0 · 0,5 · 0,15 | fracción | **Atenuación** que cada estado aplica a la irradiancia (despejado deja pasar 100 %, nublado solo 15 %). |
| `nubosidad.matriz` | 3×3 | prob. | `P[i][j]` = probabilidad de pasar al estado *j* en el siguiente paso estando en *i*. **Cada fila suma 1.** La diagonal alta (0,90 / 0,80 / 0,85) hace que el cielo cambie despacio (persistencia). |
| `nubosidad.estado_inicial` | 0 | índice | Estado en el paso 0 (0 = despejado). |
| `viento.media_ms` | 6,0 | m/s | Velocidad media a largo plazo del viento. |
| `viento.phi` | 0,9 | [0, 1) | **Inercia** del viento (coeficiente AR(1)). Cerca de 1 = cambia lentamente; 0 = sin memoria. Debe ser < 1 para que el proceso sea estacionario. |
| `viento.sigma_ms` | 1,5 | m/s | Desviación estándar **estacionaria** del viento alrededor de su media. |
| `eolica.v_arranque` | 3,0 | m/s | Por debajo, el aerogenerador no produce nada. |
| `eolica.v_nominal` | 12,0 | m/s | Desde aquí produce su potencia nominal. |
| `eolica.v_corte` | 25,0 | m/s | Por encima, se detiene por protección. Se exige `arranque < nominal < corte`. |
| `solar.irradiancia_ref_wm2` | 1000 | W/m² | Irradiancia a la que un panel entrega su **potencia pico**. Con la mitad de luz da la mitad de potencia. |

### 1.2 Variables de estado

| Variable | Tipo | Significado |
|---|---|---|
| `nubosidad` | índice 0..2 | Estado actual de la cadena de Markov (nombre en `nombre_nubosidad`). |
| `irradiancia_wm2` | W/m² | Irradiancia **a cielo abierto** en este paso (sin sombras de nubes-evento). |
| `viento_ms` | m/s | Velocidad actual del viento (nunca negativa). |

### 1.3 Ecuaciones

- **Curva solar** `sol(h)` ∈ [0, 1]: medio seno entre amanecer y ocaso, 0 de noche → máximo a las 12:00.
- **Irradiancia:** `I = I_max · sol(h) · factor_nubosidad · ruido`, con `ruido = max(0, 1 + ruido_proceso·ε)`, `ε ~ N(0,1)`.
- **Viento (AR(1)):** `v' = μ + φ·(v − μ) + σ·√(1−φ²)·ε`, recortado a ≥ 0.
- **Potencia solar:** `P = min(1, I / irradiancia_ref) · kW_pico` (lineal, sin pasar del pico).
- **Potencia eólica:** 0 bajo el arranque o sobre el corte; **cúbica** `(v³ − v_arr³)/(v_nom³ − v_arr³)` entre arranque y nominal; `kW_nominal` entre nominal y corte.
- **Distribución estacionaria** `π`: vector con `π P = π`; es la fracción de tiempo que el cielo pasa en cada estado a largo plazo (con la matriz por defecto: 0,397 despejado, 0,346 parcial, 0,257 nublado; se valida con tests).

---

## 2. Movilidad (`movilidad`, `env/movilidad.py`)

Genera la **demanda de carga**: cuántos vehículos eléctricos llegan a cada zona en cada paso.

### 2.1 Parámetros de configuración

| Parámetro | Valor | Unidad | Significado |
|---|---|---|---|
| `zonas` | Flota_1, Flota_2, Flota_3 | — | Una zona por flota. Los nombres deben ser únicos. |
| `lambda_base_por_hora` | 0,6 | VE/h por zona | **Tasa base de llegadas** fuera de los picos. |
| `picos[].hora` | 8,0 · 19,0 | h | Centro de cada hora punta (mañana y tarde). |
| `picos[].ancho` | 1,0 · 1,2 | h | Desviación estándar de la campana: cuánto dura el pico. |
| `picos[].amplitud` | 2,5 · 3,0 | fracción | Incremento relativo sobre la base en el centro del pico: λ llega a `base·(1+2,5)` = 3,5× a las 8 h y 4× a las 19 h. |
| `soc_beta.a`, `.b` | 2,0 · 3,5 | — | Parámetros de la **distribución Beta(a, b)** del SoC con el que llega cada VE. Con `a < b` la masa queda en SoC bajos (llegan a cargar); media = a/(a+b) ≈ 0,36. |

### 2.2 Variables y ecuaciones

| Magnitud | Unidad | Significado |
|---|---|---|
| `lambda_hora(h)` | VE/h por zona | `λ_base · (1 + Σ A_k · exp(−½(Δ/σ_k)²))`. Distancia `Δ` circular (23 h está cerca de 0 h). |
| `lambda_paso(h, mult)` | VE/paso | `λ_hora · mult · 15/60`: media de la Poisson de este paso. |
| `llegadas_ve[zona]` | VE (entero) | Llegadas sorteadas en el paso: `N ~ Poisson(λ_paso)`. Es la **demanda real**. |
| `mult` | adimensional | Multiplicador del evento `pico_trafico` (1 = normal). |
| `soc_inicial(n)` | fracción 0..1 | SoC de cada VE que llega, sorteado de la Beta. |

> **SoC** (*State of Charge*) = energía almacenada / capacidad de la batería: 0 = vacía, 1 = llena.

---

## 3. Tarifas (`tarifas`, `env/tarifas.py`)

Precio al que la **red externa** compra y vende energía. La red externa **no es un agente**: es el vendedor de último recurso,
y su tarifa es el **techo** del precio en la microrred.

| Parámetro | Valor | Unidad | Significado |
|---|---|---|---|
| `tramos[].desde`, `.hasta` | 0–6 · 6–18 · 18–22 · 22–24 | h | Franjas horarias. Deben **cubrir [0, 24) sin huecos ni solapes**. |
| `tramos[].nivel` | valle · normal · pico | — | Nivel de precio de la franja (de menor a mayor demanda). |
| `precio_compra.valle` | 0,35 | S/kWh | Lo que paga la microrred por **importar** de la red en valle (madrugada). |
| `precio_compra.normal` | 0,60 | S/kWh | Ídem en horario normal. |
| `precio_compra.pico` | 1,10 | S/kWh | Ídem en hora punta (18–22 h). Se exige `valle ≤ normal ≤ pico`. |
| `factor_venta` | 0,5 | fracción | Lo que la red paga por **recibir** excedentes: `precio_venta = precio_compra · 0,5`. |

| Salida (`Tarifa`) | Unidad | Significado |
|---|---|---|
| `nivel` | — | Nivel vigente en la hora actual. |
| `precio_compra` | S/kWh | `precio_base[nivel] · mult_tarifa` (incluye el evento `cambio_tarifa`). |
| `precio_venta` | S/kWh | `precio_compra · factor_venta`. |

Usar la red externa cuenta como **sobrecosto** en las métricas. La tarifa es información **pública** (sin ruido).

---

## 4. Ruido de sensores (`ruido`, `env/entorno.py`)

Es el error de **medición** de los agentes (distinto del ruido físico de `clima.ruido_proceso`). Es la fuente de la
observabilidad parcial que motiva el POMDP.

| Parámetro | Valor | Unidad | Significado |
|---|---|---|---|
| `irradiancia_rel` | 0,05 | fracción | σ relativa de la lectura de irradiancia: `lectura = real·(1 + σ·ε)`. |
| `viento_ms` | 0,5 | m/s | σ absoluta de la lectura de viento: `lectura = real + σ·ε`. |

`σ` efectiva = σ de config × `mult_ruido` (el evento `ruido_sensores` la multiplica). Las lecturas nunca son negativas.

---

## 5. Red eléctrica (`red`, `env/red.py`)

Topología de la microrred, **árbol radial** con la red externa como raíz (nodo *slack*: aporta o absorbe lo que falte).
Se eligió árbol porque el flujo de cada línea es exactamente la suma neta de su subárbol (sin flujo de potencia). Limitación:
no modela mallas.

### 5.1 Nodos (`red.nodos[]`)

| Campo | Significado |
|---|---|
| `nombre` | Identificador único (`Gen_Solar_1`, `Est_2`...). |
| `tipo` | `externa` (exactamente uno, la raíz) · `barra` (punto de conexión sin carga) · `generador` · `bateria` · `estacion` · `ciudad`. |
| `pos` | `[x, y]` en el mapa 2D (unidades de pantalla). Lo usa la visualización **y la sombra de las nubes**: un panel solo se sombrea si su `pos` cae bajo la nube. |

Nodos por defecto (16): `Red_Externa`; barras `Barra_Central`, `Barra_Gen`, `Barra_Ciudad`, `Barra_Mov`; generadores
`Gen_Solar_1..3`, `Gen_Eolico_1`; baterías `Bat_1..3`; `Ciudad`; estaciones `Est_1..3`.

### 5.2 Líneas (`red.lineas[]`)

| Campo | Unidad | Significado |
|---|---|---|
| `a`, `b` | — | Extremos de la línea (sin orientar; el código la orienta hacia la raíz). Un árbol de N nodos necesita N−1 líneas. |
| `capacidad_kw` | kW | **Potencia máxima** que puede transportar en cualquier sentido. Si se supera: apagón local o recorte. |

Capacidades por defecto: raíz 800 · `Barra_Gen` 450 · `Barra_Ciudad` 300 · `Barra_Mov` 300 · cada generador solar 220 ·
eólico 180 · `Ciudad` 250 · cada estación 150 · cada batería 120.

### 5.3 Carga base (`red.carga_base_kw`)

| Parámetro | Unidad | Significado |
|---|---|---|
| `Ciudad`: 24 valores | kW | **Demanda residencial/comercial** de la ciudad, uno por hora (0..23 h). Se **interpola** linealmente entre horas, con período 24 h. Por defecto va de 50 kW (3 h) a 200 kW (19 h). Solo se admiten nodos de tipo `ciudad`. |

### 5.4 Despacho (`despachar(inyecciones_kw)` → `ResultadoRed`)

**Signo de las inyecciones:** positivo = el nodo aporta (generador, batería que descarga); negativo = consume (ciudad,
estación, batería que carga).

| Campo del resultado | Unidad | Significado |
|---|---|---|
| `flujos_kw` | kW | Flujo por línea (clave = nodo hijo); positivo = hacia la raíz. |
| `saturadas` | — | Líneas que tuvieron que limitarse. |
| `no_servida_kw` | kW | **Energía no servida (ENS)** por nodo consumidor: demanda que no se pudo atender = **apagón local**. Se reparte proporcional al consumo del subárbol. |
| `curtailment_kw` | kW | **Recorte**: producción renovable desperdiciada porque la línea no puede evacuarla. Proporcional al aporte de cada generador. |
| `importacion_kw` | kW | Lo que la microrred toma de la red externa. |
| `exportacion_kw` | kW | Lo que inyecta a la red externa. |

> Los **kW pico** de cada generador y la capacidad (kWh) de cada batería **no** viven en el entorno: son parámetros de los
> agentes (etapa 2). Aquí solo se fija cuánto puede transportar cada línea.

---

## 6. Eventos (`eventos`, `env/eventos.py`)

Perturbaciones que modifican el **entorno** (nunca a los agentes). Se disparan en vivo con
`entorno.disparar_evento(tipo, **params)` o se programan en la config. Un tipo desconocido, un parámetro faltante/extra o un
valor fuera de rango lanza `ValueError`.

### 6.1 Tipos y parámetros

| Tipo | Requeridos | Opcionales (defecto) | Efecto |
|---|---|---|---|
| `nube` | `x`, `y`, `radio`, `duracion_pasos` | `vx`=0, `vy`=0, `opacidad`=0,8 | Aparece una nube que **se desplaza** `(vx, vy)` por paso y proyecta sombra sobre los paneles bajo ella. |
| `pico_trafico` | `multiplicador`, `duracion_pasos` | `zona` (todas) | Multiplica λ de llegadas de VE (en una zona o en todas). |
| `falla_generador` | `nodo` | `duracion_pasos` (sin valor = hasta nuevo aviso) | El generador deja de producir. Debe ser un nodo de tipo `generador`. |
| `cambio_tarifa` | `factor`, `duracion_pasos` | — | Multiplica la tarifa externa (p. ej. 1,5 = +50 %). |
| `ruido_sensores` | `factor`, `duracion_pasos` | — | Multiplica la σ de las lecturas de sensores. |

### 6.2 Significado de los parámetros

| Parámetro | Unidad | Significado |
|---|---|---|
| `x`, `y` | unid. de mapa | Centro de la nube. |
| `vx`, `vy` | unid. de mapa / paso | Velocidad de la nube. |
| `radio` | unid. de mapa | Alcance de la sombra. |
| `opacidad` | 0..1 | Cuánta luz bloquea en el centro (0,8 deja pasar 20 %). |
| `duracion_pasos` | pasos (entero > 0) | Cuánto dura el evento (4 pasos = 1 h). Al vencer, desaparece. |
| `multiplicador`, `factor` | adimensional > 0 | Factor aplicado; varios eventos del mismo tipo se **multiplican** entre sí. |
| `zona` | nombre | Zona de movilidad afectada (`Flota_1`...). |
| `nodo` | nombre | Generador que falla. |

**Sombra de la nube:** `atenuación = 1 − opacidad · exp(−d²/radio²)`, con `d` = distancia del panel al centro de la nube.
En el centro deja pasar `1 − opacidad`; lejos no afecta. Dos nubes se acumulan multiplicando.

### 6.3 Eventos programados (`eventos[]` en el JSON)

| Campo | Significado |
|---|---|
| `hora` | `"HH:MM"`. Debe caer en un paso (múltiplo de 15 min). |
| `dia` | Entero ≥ 0 (por defecto 0) o `"todos"` para repetirlo cada día. |
| `tipo` | Uno de los tipos de 6.1. |
| `params` | Parámetros de 6.1. Se **validan al cargar** (también que el nodo/zona exista). |

Ejemplo (`config/escenario_nube_13h.json`): nube a las 13:00, pico de tráfico ×2 a las 18:00 durante 8 pasos, falla de
`Gen_Solar_1` a las 19:00 durante 6 pasos.

---

## 7. Interfaz del entorno (`env/entorno.py`)

### 7.1 Percepción (lo que usan los agentes para decidir)

| Método | Devuelve | Ruido |
|---|---|---|
| `percibir_irradiancia(donde, rng)` | W/m² en un nodo o coordenada, con sombra de nubes | Sí (σ relativa) |
| `percibir_viento(rng)` | m/s | Sí (σ absoluta) |
| `tarifa_actual()` | `Tarifa` vigente | No (pública) |
| `llegadas_zona(zona)` | VE que llegan a la zona este paso | No |
| `generador_disponible(nombre)` | `False` si está en falla (estado propio del generador) | No |

### 7.2 Física real (simulador y el propio agente sobre sí mismo; **no** para decidir)

`irradiancia_real(donde)`, `viento_real()`, `carga_base_real_kw(nodo)`.

### 7.3 Instantánea `EstadoEntorno` (para HUD, render y métricas; inmutable)

| Campo | Unidad | Significado |
|---|---|---|
| `paso`, `dia`, `hora` | — | Reloj de simulación. |
| `nubosidad` | texto | Estado de la cadena de Markov. |
| `irradiancia_wm2`, `viento_ms` | W/m², m/s | Clima del paso. |
| `tarifa` | `Tarifa` | Nivel y precios de compra/venta vigentes. |
| `lambda_ve_paso` | VE/paso por zona | Media esperada de llegadas (con multiplicadores). |
| `llegadas_ve` | VE por zona | Llegadas sorteadas. |
| `carga_base_kw` | kW por nodo ciudad | Demanda base actual. |
| `nubes` | `(x, y, radio, opacidad)` | Nubes activas. |
| `generadores_en_falla` | nombres | Generadores caídos. |
| `mult_trafico`, `mult_tarifa`, `mult_ruido` | adimensional | Multiplicadores de eventos activos (1 = ninguno). |

### 7.4 Salida de `simular_entorno(semilla, dias)` (tabla por paso)

| Columna | Significado |
|---|---|
| `paso`, `dia`, `hora` | Reloj. |
| `nubosidad` | Estado de nubosidad. |
| `irradiancia_wm2`, `viento_ms` | Clima. |
| `nivel_tarifa`, `precio_compra` | Franja y precio S/kWh. |
| `llegadas_ve` | Total de VE llegados (suma de zonas). |
| `lambda_ve` | Media esperada total de llegadas por paso. |
| `carga_base_kw` | Demanda base total de la ciudad. |
| `nubes` | Cantidad de nubes activas. |

---

## 8. Reproducibilidad

- Cada módulo usa un flujo aleatorio propio y estable: `env.clima` (nubosidad, viento, ruido) y `env.movilidad` (Poisson, Beta).
  Cada agente tendrá el suyo (`core/rng.py`: `SeedSequence([semilla, crc32(nombre)])`).
- Misma semilla ⇒ misma tabla; semilla distinta ⇒ otro día. Cambiar el número de agentes no altera el clima.
- El entorno avanza **una vez por paso** (hook de la plataforma, antes de los agentes), nunca por sub-tick.
