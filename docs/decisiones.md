# Decisiones de diseño

Registro de las decisiones confirmadas por el equipo. Si algo del enunciado es ambiguo, se documenta aquí.

## 1. Tiempo
- 1 paso de mercado = **15 min simulados**; 1 episodio = 1 día = **96 pasos**.
- Cada paso tiene **4 sub-ticks** (`dt` = 0,25 s de plataforma, 1000 ms = 1 paso) que sostienen el Contract-Net:
  `CFP → PROPOSE/REFUSE → ACCEPT/REJECT → INFORM/FAILURE`.
- **Por qué 15 min:** con γ = 0,99 el horizonte efectivo es 1/(1−γ) ≈ 100 pasos ≈ 1 día; con γ = 0,5 son ≈ 2 pasos
  (30 min). Así el efecto del factor de descuento se ve en un solo día de simulación.
- Los mensajes ACL se entregan al **inicio del siguiente sub-tick**, de modo que el resultado no depende del orden en que
  se ejecutan los agentes (determinismo).

## 2. MDP de la batería
- S = (SoC, nivel de precio, franja). A = {cargar, descargar, mantener}.
- El nivel de precio **no** sale de las subastas (es endógeno): el MDP usa un modelo exógeno. Ver `mdp_pomdp.md`.

## 3. POMDP de la flota
- Creencia factorizada por estación sobre la congestión {libre, media, saturada}; observación = cola reportada con ruido;
  política QMDP.

## 4. Flota de VE
- Un `FlotaVEAgent` agregador por flota decide; los VE son entidades de su propiedad (se dibujan, no son agentes).

## 5. Agentes por defecto
- 4 generadores (3 solares + 1 eólico), 3 baterías, 3 estaciones, 3 flotas de 8 VE (24 VE) y un `MonitorAgent` pasivo.

## 6. Subasta
- FIPA-Contract-Net de sobre cerrado, una ronda por paso, **first-price**, adjudicación parcial por orden de mérito.
  Vickrey (segundo precio) queda como opción de configuración.
- La red externa **no es agente**: es el vendedor de último recurso; su uso cuenta como sobrecosto.
- Cantidades y precios **se derivan del estado** de cada agente (no son aleatorios ni los ingresa el usuario):
  - **Estación (compradora):** kWh = déficit de energía de los VE en su cola − su stock;
    `precio_max` = tarifa externa de la franja × factor de urgencia (sube con VE en SoC crítico), con tope
    tarifa externa + margen configurable.
  - **Generador:** ofrece toda su producción a un precio mínimo cercano a su costo marginal (≈ 0).
  - **Batería:** E1 usa umbrales; E2/E3 fijan el precio mínimo de venta con el **costo de oportunidad** de la política MDP
    (vende solo si el precio supera el valor de conservar esa energía). Esto conecta la subasta con la ecuación de Bellman.
- Tarifas, factores de urgencia y márgenes viven en `config/`.

## 7. Estrategias comparadas
- E1 reactiva (umbrales), E2 MDP con observabilidad total (oráculo), E3 híbrida POMDP + Contract-Net.
- **Mismo mecanismo de subasta** en las tres; solo cambia la política de decisión.

## 8. Configuración
- JSON (biblioteca estándar; evita agregar PyYAML).

## 9. Git y base del profesor
- Trabajo por ramas `feature/*` desde `main`. `base/` (demos del profesor) está en `.gitignore`; solo es referencia y el
  README da crédito al framework.

## 10. Opcionales (después de la etapa 5, por prioridad)
1. Apagón en cascada (muy visual en la demo).
2. Reputación de generadores.
3. COP centralizado con OR-Tools (cota superior; requiere librería nueva y se consulta antes).

## 11. Entorno (etapa 1)
- **Unidades:** kW, kWh y soles (S/) por kWh; 1 paso = 15 min.
- **Red en árbol** con la red externa como raíz (slack). El flujo de cada línea es la suma neta de su subárbol: exacto,
  sin librerías nuevas. Limitación: no modela mallas (requeriría flujo DC); se discute en el paper.
- **Nodo `Ciudad`:** carga base residencial con perfil horario (24 valores, interpolado). Pendiente de decidir en la etapa 2
  si lo representa un agente comprador (recomendado: sí, por Contract-Net, como una estación) o una carga pasiva.
- **Entorno por hook:** la plataforma invoca `hooks_inicio_de_paso` una vez por paso (sub-tick 0, antes de los agentes);
  el entorno nunca es un agente.
- **Percepción:** lo que decide un agente sale de `percibir_*` (con ruido); `*_real` es la física.
- **Escenarios:** un JSON puede declarar `"heredar": "default.json"` y listar solo las diferencias (fusión profunda).
- **Aleatoriedad:** un flujo independiente por módulo (`env.clima`, `env.movilidad`) y por agente (`core/rng.py`).

## 12. Agentes y mercado (etapa 2)
- **Ciudad = agente comprador** inelástico: compra su carga base por Contract-Net y acepta pagar hasta la tarifa externa;
  lo que no consigue lo importa de la red.
- **Liquidación física por hook de fin de paso:** cada agente escribe en su *medidor* los kW propios (+ inyecta, − consume) y
  la plataforma llama a `entorno.despachar`. La red externa (slack) cubre diferencias; su costo es el **sobrecosto**.
  El dinero interno entre agentes lo registra el Monitor desde los INFORM/FAILURE.
- **Precio de oferta** = `precio_min + margen_oferta·(precio_max − precio_min)`. Un generador no vende por menos de lo que le
  pagaría la red por inyectar (costo de oportunidad), así el mercado interno cierra entre `precio_venta` y la tarifa.
- **Estación:** la energía comprada en un paso se reparte a los VE en ese mismo paso (búfer `stock`); la compra completa se
  registra en el medidor y lo no adjudicado lo cubre la red.
- **Flota:** un VE libre toma cada llegada Poisson de su zona (SoC ~ Beta con el generador propio de la flota, para que las
  llegadas del entorno no dependan de la política); sin VE libre se cuenta como demanda perdida.
- **Fase de decisión:** antes de que actúe cualquier agente (hook de inicio de paso, en orden por nombre) cada uno llama a `preparar_paso()`.
  Cada vendedor se anuncia en el DF como `venta_energia` **solo si tiene algo que ofrecer**: la batería si decide vender; el generador si su
  producción prevista alcanza `kwh_minimo` (de noche, sin viento o en falla no se anuncia). Así nadie recibe CFP que tendría que rechazar
  y el resultado no depende del orden de ejecución (hay un test que registra los agentes al revés).
- **Políticas inyectables** (`policies/`): E1 por umbrales; E2/E3 reemplazan `PoliticaBateria`/`PoliticaFlota` sin tocar el mercado.
- **Límites declarados:** una sola ronda por paso (lo reservado y no adjudicado se pierde); si una línea satura, la estación no
  se entera de su ENS (el Monitor sí); no hay agentes de red.

## 13. Visual mínima (etapa 2b)
- **Render solo lectura:** `graphics/` es el único paquete con PyGame y lee `estado_publico()` de cada agente, `entorno.estado()`,
  los rayos de radio y la liquidación; un test verifica que dibujar no cambia las métricas.
- **Ritmo (ajustable):** por defecto 1 paso de mercado (15 min simulados) cada **2 s** de reloj real. Se cambia en `visual.segundos_por_paso`
  del JSON o con `--segundos-por-paso`, y en vivo con la velocidad (x0,25 … x32, multiplica el ritmo base; con tope de 64 sub-ticks por
  fotograma). El HUD muestra el ritmo efectivo. Es solo ritmo de visualización: no cambia `tiempo` ni los resultados de la simulación.
  Los rayos envejecen con el tiempo de simulación (en pausa se quedan visibles).
- **Controles de 2b:** Espacio o botón PAUSA/SEGUIR, Arriba/Abajo (o +/-), Der/S (un sub-tick en pausa), B (rayos), Esc/Q. El resto va en la etapa 6.
- **Ventana y leyenda:** tamaño por defecto 1280x700 (recortado a ~85 % del alto del escritorio, mínimo 1180 de ancho para que quepa el HUD).
  Una leyenda en el mapa distingue la **línea gruesa** (red eléctrica; color = % de uso del último paso) de la **línea fina con bolita** (mensaje ACL).
- **Inspección de mensajes:** al pasar el ratón sobre una bolita se muestra su contenido (performativa, emisor → receptor, kWh y precios,
  conversación, tiempo). Un clic **pausa y fija** el cuadro (aro blanco sobre la bolita); clic en un espacio vacío lo cierra. Para esto
  `VisualRadioBeam` guarda una copia de `data`, `conversation_id` y el tiempo de envío (solo si la plataforma es visual).
- **Lectura del mapa:** estación `c+q` = VE cargando + en cola; batería con borde verde = vende, azul = compra; línea roja = saturada;
  rayos: azul CFP, amarillo PROPOSE, verde ACCEPT, rojo REJECT/FAILURE, gris INFORM (los REFUSE y las copias al Monitor no se dibujan).

## 14. Batería con MDP (etapa 3, política E2)
- **Dónde:** `decision/mdp.py` (MDP genérico con matrices dispersas, Value Iteration y Policy Iteration), `decision/bateria_mdp.py`
  (modelo de la batería y `PoliticaBateriaMDP`), `decision/calibracion.py` (calibración offline de precios). La subasta es la misma
  que en E1: solo cambia `PoliticaBateria.decidir`.
- **Modelo:** S = (SoC 11 niveles × precio {bajo, medio, alto} × franja 96) = 3 168 estados; A = {mantener, cargar, descargar};
  cargar/descargar mueve **un nivel** de SoC (25 kWh). Por eso la capacidad por defecto de las baterías bajó de 400 a **250 kWh**
  (un nivel = una acción a plena potencia: 25/η ≤ 120 kW · 0,25 h). Si la potencia no alcanza, el modelo se rechaza con error claro.
- **Precio (cadena de Markov por franja):** el nivel siguiente es el que fija la tarifa con prob. `prob_tarifa` (0,85) y el resto se
  reparte entre los niveles vecinos. Es no estacionaria (depende de la franja). El nivel **observado** es el de la tarifa vigente
  (la más cercana de valle/normal/pico, así un `cambio_tarifa` se discretiza solo).
- **Recompensa:** ingreso − costo − degradación (`costo_degradacion` S/kWh ciclado). Se usa **un solo precio por nivel** para comprar y
  vender (`precios_mercado`, calibrado con 8 semillas de E1: valle 0,23 · normal 0,39 · pico 0,93 S/kWh). Con precios de compra y venta
  distintos en el mismo nivel el MDP descubría un ciclo de arbitraje infinito (comprar a 0,6·tarifa, vender a 0,8·tarifa); con uno solo,
  ciclar pierde por η² y degradación y el único arbitraje rentable es entre niveles.
- **Nubosidad fuera de S** (decisión de §1.2 de `mdp_pomdp.md`): `ObsBateria` no la contiene y hay un test.
- **Del MDP a la subasta:** vender → precio **mínimo** = costo de oportunidad de la energía `(G(mantener) − G(descargar) + deg·Δ)/(Δ·η)` con
  `G = Q − R` (valor futuro), nunca menor que lo que paga la red por inyectar; comprar → precio **máximo** con la misma idea, acotado por
  la tarifa externa.
- **γ por paso de 15 min:** γ = 0,9 equivale a un horizonte de ~10 pasos (2,5 h), demasiado corto para guardar energía hoy y venderla en el
  pico de las 18:00 (0,9⁷² ≈ 5·10⁻⁴). Por eso el valor por defecto es **γ = 0,99** y se barre {0,5, 0,9, 0,99} en la etapa 5. Se puede
  cambiar con `--gamma` o en `politica_mdp.gamma`.
- **Resultado observado (6 semillas, 1 día, costo neto de red):** E1 ≈ 1 027; E2 γ=0,5 ≈ 1 357; γ=0,9 ≈ 1 325; γ=0,99 ≈ 1 200; γ=0,999 ≈ 1 173.
  El efecto de γ es el esperado (más previsión, menor costo), pero **E2 aún no supera a E1**. Causas probables, a discutir en el paper:
  (1) *price taker*: el MDP supone que siempre puede comprar al precio medio y la subasta no lo garantiza (las compras de la batería
  quedan al final de la cola de reservas porque su `precio_max` es menor que el de estaciones y ciudad); (2) con descuento, cargar
  "lo más tarde posible" antes del pico retrasa la compra hasta cuando ya no hay excedente solar; (3) E1 carga de inmediato con el sol del
  mediodía. No se ajustó la política para ganarle a E1: queda como hallazgo y como trabajo de mejora (p. ej. precio por franja en vez de
  por nivel, o calibración con historial de E2).
- **Limitaciones:** *price taker*; calibración con una sola configuración de red; el nivel de precio observado sale de la tarifa y no del
  precio spot de las subastas.

## 15. Flota con POMDP (etapa 4, política E3)
- **Dónde:** `decision/creencia.py` (filtro de Bayes y entropía), `decision/flota_pomdp.py` (modelo, MDP subyacente y `PoliticaFlotaPOMDP`),
  `env/lectura.py` (matriz del sensor). Se enchufa por `PoliticaFlota.ordenar_estaciones`; la subasta y las baterías no cambian.
- **Estado oculto y observación:** congestión de cada estación {libre, media, saturada}, calculada por la propia estación de su ocupación
  (`congestion_real`: libre si hay puerto libre, saturada si le queda un solo lugar o ninguno, media en medio). La flota no la ve: la
  consulta por mensaje (`REQUEST estado_cola` → `INFORM {lectura}`) y recibe una lectura **ruidosa** (`ruido.lectura_cola`, 0,15; el
  evento `ruido_sensores` también la multiplica). El entorno solo presta el sorteo (`percibir_lectura_cola`): el estado real nunca sale de la estación.
- **Creencia factorizada:** un vector de 3 probabilidades por estación (en vez de 3ⁿ conjuntas). Cada paso se predice con T (la congestión
  evoluciona sola) y, cuando llega el reporte, se corrige con Bayes. Se parte de la creencia uniforme (H = 1,585 bits). La entropía media se
  expone en `estado_publico()` para el render; el Monitor no la lee (solo observa mensajes).
- **T paramétrica, no aprendida:** persiste con prob. 0,7 y en las horas pico de `movilidad.picos` sube de nivel con más facilidad
  (`sesgo_pico` = 1,5). Es una limitación declarada; la calibración desde historial queda como mejora.
- **QMDP:** por estación se resuelve con Value Iteration un MDP de (congestión, franja) con acciones {ir, esperar}; Q(b, ir) = Σ b(s)·Q_MDP(s, ir).
  Se ordena por ese valor menos el costo de distancia. QMDP **ignora el valor de la información** (no consulta "para saber más"); el POMDP
  exacto es PSPACE-completo.
- **Hallazgo (no se descarta nada por defecto):** la versión del plan que descartaba las estaciones peores que esperar **empeoró** los VE perdidos
  (en 2,5 llegadas/h: E1 41, E3 78) porque el modelo no cuenta que esperar también agota la paciencia del VE, y intentar una estación llena solo
  cuesta un `REFUSE`. Por eso `descartar_peores` está apagado y E3 solo **reordena**.
- **Cuándo ayuda E3:** con las estaciones iguales y tráfico parejo, E3 ≈ E1 (cada flota ya tiene una estación cercana libre). Ayuda cuando una
  estación es más débil: en `config/escenario_congestion.json` (Est_1 con 1 puerto, 1,2 llegadas/h/zona), 3 semillas: **espera media 1,04 → 0,84
  pasos** (−19 %) con los mismos VE perdidos. Esto es lo que la etapa 5 barrerá (ruido del sensor y γ).
- **Costo:** E3 envía 9 consultas por paso (3 flotas × 3 estaciones) más sus respuestas: ~+50 % de mensajes en el día por defecto (3 291 → 4 990).
  E1 no genera ninguna.
- **Limitaciones:** T no aprendida; la flota usa una creencia por estación sin correlación entre estaciones; los parámetros de costo
  (`espera_pasos`, `prob_abandono`) son supuestos del modelo; el VE no considera su SoC al elegir (solo orden de estaciones).

## 16. Experimentos (etapa 5)
- **Diseño:** `experiments/` (sin PyGame). Una *configuración* varía política de batería (E1/E2), γ, política de flota (E1/E3), σ real del sensor de
  cola, σ que la flota asume, escenario y demanda. Todas las configuraciones de una suite usan las **mismas semillas** (`1000…1029`): comparación
  **pareada**. 30 episodios de 1 día por configuración. Resultado idéntico con 1 o más procesos (hay test).
- **Estadística:** media, desviación, IC 95 % (t de Student), **t pareada** de cada tratamiento contra su base (E1/E1 o E1), Welch como control y d de Cohen.
  Con 29 pruebas simultáneas algún p<0,05 puede ser azar: se reportan p-valores sin corrección y se comentan solo los efectos grandes y consistentes.
- **Métricas:** costo neto de red, ENS y pasos con apagón, recorte renovable, autoconsumo (1 − importación/consumo), precio medio de adjudicación,
  VE perdidos, espera media, ciclos equivalentes de batería (energía almacenada + extraída / 2·capacidad), entropía media de la creencia y mensajes.
  **Costo total** = costo neto de red + 5·ENS(kWh) + 20·VE perdidos + 1·espera total (pasos); los pesos son supuestos en `config/default.json → experimentos`.
  El bienestar social se define como −costo total. No se midió el ingreso por agente (el dinero interno solo se registra como valor de los contratos).
- **Resultados reales (30 episodios, escenario por defecto salvo indicación):**
  - *E2 (batería) NO supera a E1:* costo total E1 953 ± 345; E2 γ=0,5: 1 295; γ=0,9: 1 261; γ=0,99: 1 131 (todas p < 1e-12 contra E1). Sí se reproduce el efecto
    de γ: mayor γ → menor costo y la batería guarda energía para el pico (en `gamma/trayectoria_soc_precio.png`, γ=0,5 y 0,9 venden de madrugada, γ=0,99 espera hasta las 18:00).
    Las baterías casi no cargan en ninguna política (0,41 ciclos E1, 0,22 E2): la subasta rara vez les consigue energía barata, que es la limitación *price taker* de §14.
  - *E3 (flota) ayuda cuando hay congestión:* en `escenario_congestion` la espera media baja de 1,11 a 0,92 pasos (−17 %, p = 6e-8) y la ENS de 50,6 a 42,7 kWh (p = 0,04);
    los VE perdidos no cambian (2,17 → 2,13, p = 0,88). En el escenario por defecto E3 empeora levemente la espera (0,08 → 0,11, p = 0,005): sin congestión solo agrega costo de consulta.
  - *Ruido del sensor:* la espera de E3 sube de 0,91 (σ=0,05) a 1,00 (σ=0,5), siempre por debajo de E1; la entropía media de la creencia sube de 0,26 a 1,23 bits. Si la flota
    asume σ=0,15 con σ real 0,5 queda **sobreconfiada** (entropía 0,72 en vez de 1,23) y sale casi igual de bien: E3 es robusta al desajuste del modelo del sensor.
  - *Demanda:* a ×2 y ×3 el costo de E2+E3 no se distingue del de E1 (p = 0,19 y 0,14) y la ENS baja (−21 y −41 kWh, p < 0,01); con más demanda la batería importa más.
  - *Clima:* con nube + pico + falla (`nube`) E2+E3 cuesta más que E1 (+126, p = 2e-5) y la ENS no cambia significativamente.
- **Costo de mensajes:** E3 agrega ~1 700 mensajes/día (consultas y respuestas); E2 reduce los mensajes (3 030 → 2 120) porque la batería ofrece menos.
- **Limitaciones:** no se barre el número de agentes (la red fija sus nodos en la configuración); un solo día por episodio; sin corrección por comparaciones múltiples;
  el costo total depende de pesos supuestos; la variabilidad del clima se limita a 3 escenarios.

## 17. Fachada para el frontend (`feature/api-frontend`)
- **Por qué:** el diseño visual lo hace otra integrante del equipo. Antes el visor leía la simulación por dentro
  (`plataforma.agents`, `entorno.estado()`, liquidación); cambiar el diseño obligaba a entender toda la lógica.
- **Qué:** `sim/simulacion.py` (`Simulacion`) es el único punto de contacto. Ofrece avance (`avanzar_subtick/paso/pasos`),
  una `instantanea()` en tipos JSON y los comandos de la demo (estrategias 1/2/3, γ, nube, pico de tráfico, falla, ruido,
  tarifa, agregar generador/VE, reiniciar). Contrato: `docs/api_frontend.md`. El visor PyGame se reescribió sobre ella y
  queda como ejemplo y respaldo de la demo.
- **Descentralización intacta:** los comandos actúan como un operador externo: eventos del entorno, cambio de la política
  que usa cada agente (`cambiar_politica`, rige desde la próxima decisión) o alta de participantes. Ningún agente lee a otro.
- **Apertura en caliente:** `agregar_generador` agrega un nodo hoja a la red (sigue siendo un árbol: `Red.agregar_nodo`) y
  registra un agente nuevo, que se anuncia en el DF y participa desde la siguiente subasta. Hereda costos y márgenes del
  primer generador de su tipo; su línea tiene 110 % de su potencia.
- **Cambio de política en vivo:** al pasar la flota a E1 se olvidan las creencias; al pasar a E3 parte de la creencia uniforme.
  Las soluciones MDP/POMDP se cachean por (política, γ) para que el cambio sea instantáneo.
- **Teclas (cambio respecto al plan):** γ con `D` y ruido con `O`, porque `+`/`−` ya controlan la velocidad.
- **Mensajes sin PyGame:** las descripciones y colores de los mensajes pasaron a `sim/mensajes.py` (`graphics/info.py` reexporta).

## Ajustes al plan de etapas
- **Etapa 1 (entorno):** API de eventos `env.disparar_evento(tipo, **params)` con `nube` (posición, velocidad y sombra sobre
  paneles), `pico_trafico` (multiplica λ durante un tiempo), `falla_generador`, `cambio_tarifa`, `ruido_sensores`.
  También se programan desde la configuración (p. ej. nube a las 13:00) para reproducibilidad. Los eventos modifican el
  **entorno**; los agentes solo lo perciben.
- **Etapa 2b (nueva):** `feature/visual-minima`, vista 2D simple para revisar cada etapa siguiente.
- **Etapa 6:** sprites PNG en `assets/img/` con respaldo a figuras si falta el archivo, carga única y solo dentro de
  `graphics/` (los experimentos headless no importan PyGame). Teclas: 1/2/3 política, G/V agregar generador/VE,
  N nube, T pico de tráfico, F falla, +/− ruido, tecla para γ, Espacio pausa, velocidad, R reinicio.
  `assets/CREDITS.md` con fuente y licencia de cada imagen.
