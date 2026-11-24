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
