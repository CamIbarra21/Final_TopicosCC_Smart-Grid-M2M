# API para el frontend: `sim.simulacion.Simulacion`

Este documento es el **contrato** entre la lógica (simulación multiagente) y la parte visual. Para dibujar la microrred y
manejar la demo **no hace falta entender los agentes**: basta con esta clase.

- Se importa una sola cosa: `from sim.simulacion import Simulacion`.
- La fachada **no importa PyGame**: el frontend puede usar PyGame (como el visor de referencia), otra librería o exportar a JSON.
- `instantanea()` devuelve un `dict` con **tipos JSON** (números, textos, listas y dicts). Leerla **no cambia** la simulación.
- Los comandos (nube, falla, cambiar política…) actúan como un **operador externo**: cambian el entorno o la política,
  nunca el estado interno de un agente. Así se respeta la descentralización.
- Misma semilla + mismos comandos en los mismos instantes ⇒ misma simulación (reproducible).

Ejemplo completo y funcional: `graphics/visor.py` (visor de referencia). Tests del contrato: `tests/test_simulacion.py`.

---

## 1. Bucle mínimo

```python
import pygame
from sim.simulacion import Simulacion

sim = Simulacion(politica_bateria="E2", politica_flota="E3")   # o Simulacion() = todo E1
pygame.init()
pantalla = pygame.display.set_mode((1280, 700))
reloj = pygame.time.Clock()
acum = 0.0
subticks_por_segundo = sim.subticks_por_paso / sim.segundos_por_paso   # 4 sub-ticks cada 2 s a velocidad x1

while True:
    for ev in pygame.event.get():
        if ev.type == pygame.QUIT:
            raise SystemExit
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_n:
            sim.provocar_nube()
    acum += reloj.tick(60) / 1000 * subticks_por_segundo
    while acum >= 1:                    # avanzar al ritmo deseado
        sim.avanzar_subtick()
        acum -= 1
    estado = sim.instantanea()          # todo lo que se dibuja
    dibujar(pantalla, estado)           # <- esto es lo que diseña el frontend
    pygame.display.flip()
```

**Rendimiento:** `instantanea()` tarda ~1 ms; se puede llamar en cada fotograma. Un día completo (384 sub-ticks) se
simula en ~0,3 s, así que la simulación nunca es el cuello de botella. Los modelos MDP/POMDP se resuelven una sola
vez por política y γ y quedan en caché.

---

## 2. Tiempo

| Concepto | Valor | Para qué sirve en la interfaz |
|---|---|---|
| **Paso** | 15 min simulados | unidad del mercado: una subasta completa por paso |
| **Sub-tick** | 1/4 de paso | cada mensaje tarda un sub-tick en llegar: así se ven viajar las bolitas |
| **Día** | 96 pasos = 384 sub-ticks | |
| Ritmo sugerido | 1 paso cada 2 s reales (`sim.segundos_por_paso`) | configurable en `config/default.json` → `visual.segundos_por_paso` |

| Método | Qué hace |
|---|---|
| `avanzar_subtick()` | un sub-tick (lo normal en un bucle de animación) |
| `avanzar_paso()` | completa el paso en curso (si estaba a la mitad, solo lo termina) |
| `avanzar_pasos(n)` | `n` pasos completos (saltar en el tiempo, p. ej. `avanzar_pasos(48)` = mediodía) |
| `subticks_por_paso` | 4 |
| `segundos_por_paso` | ritmo sugerido para velocidad x1 |

La **pausa** y la **velocidad** son del frontend: simplemente no llames a `avanzar_*` o llámalo más/menos veces.

---

## 3. Comandos (teclas y botones de la demo)

Todos devuelven un texto corto (útil para un aviso en pantalla), quedan escritos en el `log` (amarillo) y en
`instantanea()["comandos"]`. Si un comando no se puede aplicar lanza `ValueError` con un mensaje en español
(el visor de referencia lo muestra en la consola en rojo).

| Método | Tecla sugerida | Efecto que se ve |
|---|---|---|
| `aplicar_estrategia(1)` | `1` | todo **E1** reactivo (línea base) |
| `aplicar_estrategia(2)` | `2` | batería **E2 MDP** + flota E1 |
| `aplicar_estrategia(3)` | `3` | batería E2 + flota **E3 POMDP** (solución completa) |
| `cambiar_politica_bateria("E1"\|"E2")` | | solo baterías; rige desde el próximo paso |
| `cambiar_politica_flota("E1"\|"E3")` | | solo flotas. Con E3 aparecen `REQUEST/INFORM estado_cola` y la creencia (`H`) |
| `cambiar_gamma(g=None)` | `D` | γ del MDP de la batería. Sin argumento recorre 0,5 → 0,9 → 0,99 |
| `provocar_nube(...)` | `N` | nube que cruza los paneles: baja la producción solar (se ve en `entorno.nubes`) |
| `provocar_pico_trafico(multiplicador=2.5, duracion_pasos=8, zona=None)` | `T` | más llegadas de VE: colas más largas |
| `provocar_falla(generador=None, duracion_pasos=6)` | `F` | un generador deja de producir (`disponible=false`); por defecto el primero libre |
| `cambiar_ruido(factor=3.0, duracion_pasos=16)` | `O` | multiplica el ruido de todos los sensores (la creencia E3 se vuelve más incierta) |
| `cambiar_tarifa(factor=1.5, duracion_pasos=8)` | | alza de la tarifa externa |
| `agregar_generador(tipo="solar", potencia_kw=150, conectar_a="Barra_Ciudad")` | `G` | **apertura**: entra un agente nuevo, aparece un nodo y una línea (`red.version` sube) |
| `agregar_vehiculo(flota=None)` | `V` | suma un VE libre a una flota |
| `reiniciar(semilla=None)` | `R` | vuelve al día 1, 00:00 con las políticas actuales; sin semilla repite la misma |

Los eventos con duración desaparecen solos; los vigentes están en `entorno.eventos_activos` (con `pasos_restantes`).

---

## 4. La instantánea, campo por campo

`estado = sim.instantanea()` tiene estas 11 secciones. Unidades: kW (potencia), kWh (energía), S/ (soles), coordenadas
del mapa en unidades de mundo (convertir a píxeles con una escala; ver § 5).

### 4.1 `tiempo`
| Campo | Tipo | Ejemplo | Nota |
|---|---|---|---|
| `dia` | int | 1 | **empieza en 1** (para mostrar) |
| `hora` | float | 13.5 | hora decimal 0–24 |
| `hora_str` | str | `"13:30"` | |
| `paso` | int | 54 | pasos desde el inicio |
| `subtick` | int | 0–3 | 0 = inicio del paso (se envían los CFP) |
| `subticks_por_paso`, `minutos_por_paso`, `franja` | int | 4, 15, 54 | franja = paso dentro del día (0–95) |
| `segundos_por_paso_sugerido` | float | 2.0 | |

### 4.2 `politicas`
`{"bateria": "E1"|"E2", "flota": "E1"|"E3", "gamma": 0.99, "texto": "batería E2 MDP, γ=0.99 · flota E3 POMDP", "semilla": 42}`

### 4.3 `entorno`
| Campo | Tipo | Nota |
|---|---|---|
| `tarifa` | `{nivel, precio_compra, precio_venta}` | `nivel` ∈ `valle` (00–06), `normal`, `pico` (18–22). Precios en S/ por kWh |
| `irradiancia_wm2` | float | 0 de noche, hasta ~1000 |
| `viento_ms` | float | m/s |
| `nubosidad` | str | `despejado`, `parcial`, `nublado` |
| `nubes` | lista de `{x, y, radio, opacidad}` | círculos en coordenadas de mundo; opacidad 0–1 |
| `generadores_en_falla` | lista de nombres | |
| `multiplicadores` | `{trafico, tarifa, ruido}` | 1.0 = normal |
| `llegadas_ve` | `{zona: n}` | VE que pidieron carga en este paso |
| `eventos_activos` | lista de `{tipo, params, pasos_restantes}` | `tipo` ∈ `nube`, `pico_trafico`, `falla_generador`, `cambio_tarifa`, `ruido_sensores`; `pasos_restantes` = null si no vence |

### 4.4 `red` (la red eléctrica: un árbol cuya raíz es la red externa)
- `version` (int): sube cuando entra un nodo nuevo (`agregar_generador`). **Recalcula la escala del mapa cuando cambie.**
- `nodos`: lista de `{nombre, tipo, x, y}`. `tipo` ∈ `externa`, `barra` (punto de conexión), `generador`, `bateria`, `estacion`, `ciudad`.
- `lineas`: lista de `{desde, hasta, capacidad_kw, flujo_kw, uso, saturada}`.
  - `desde` es el nodo hijo y `hasta` el padre (hacia la red externa).
  - `flujo_kw` > 0: la energía va hacia la red externa (exporta); < 0: viene desde ella.
  - `uso` = |flujo| / capacidad (0 = vacía, 1 = al límite). El visor usa gris → amarillo (70 %) → rojo.
  - `saturada` = la línea limitó el flujo en el último paso (causa de **apagón** o de **recorte** de renovables).

### 4.5 `agentes` (lista, ordenada por nombre; el Monitor no aparece porque solo observa)
Todos tienen `nombre`, `rol`, `x`, `y`. Según `rol`:

| `rol` | Campos | Cómo leerlos |
|---|---|---|
| `generador` | `tipo` (`solar`/`eolico`), `disponible`, `produccion_kw`, `potencia_kw`, `oferta_kwh` | `produccion_kw / potencia_kw` = cuánto rinde; `disponible=false` = en falla |
| `bateria` | `soc` (0–1), `soc_min`, `soc_max`, `capacidad_kwh`, `modo` (`vender`/`comprar`/`mantener`), `kwh`, `precio`, `ciclos_equivalentes`, `q_valores` | `modo` es lo que decidió su política este paso; `kwh` y `precio` su oferta/pedido. `q_valores` = Q(s,a) del estado actual para (mantener, cargar, descargar), solo con E2 (lista vacía con E1) |
| `estacion` | `cola`, `cargando`, `puertos`, `max_cola`, `kw_por_puerto`, `stock_kwh`, `atendidos`, `kwh_entregados` | ocupación = (cargando + cola) / max_cola |
| `ciudad` | `carga_kw` | demanda base (no negocia precio) |
| `flota` | `vehiculos` (`{estado: n}`), `detalle_vehiculos` (lista de `{id, soc, estado, estacion}`), `llegadas`, `atendidos`, `perdidos`, `creencias`, `entropia_media` | ver abajo |

**Compradores (batería, estación, ciudad).** Traen además `subasta`: su subasta Contract-Net abierta o, si no hay, la
última cerrada (`null` si nunca abrió una). Campos: `estado` (`abierta`/`cerrada`), `conversacion`, `paso`, `kwh` (pedido),
`precio_max`, `modo` (`first_price`/`vickrey`), `kwh_adjudicados` (solo cerrada) y `propuestas` en orden de mérito:
`{vendedor, kwh, precio, resultado}` con `resultado` ∈ `aceptada` (más `kwh_adjudicados` y `precio_pago`), `rechazada`,
`sobre el tope` o `pendiente`. Los vendedores puros (generadores) y las flotas no tienen `subasta`.

**Flotas.** No están en la red (tienen su propia posición). Cada VE está `libre`, `buscando` (pidió turno), `en_cola`
(en una estación, ver `estacion`) o `esperando` (todas lo rechazaron; reintenta). Con E3, `creencias` es
`{estacion: [P(libre), P(media), P(saturada)]}` (suma 1) y `entropia_media` (0 a 1.58 bits) mide la incertidumbre:
**0 = la flota está segura**, 1.58 = no sabe nada. Es un buen candidato para una barra o un "termómetro de duda".

### 4.6 `mensajes` (rayos de radio: mensajes ACL en vuelo)
Lista de `{de, para, tipo, contenido, datos, conversacion, t_envio, progreso, color, descripcion}`.
- `progreso` 0 → 1: dónde dibujar la bolita entre `de` y `para` (interpolación lineal). Al llegar a 1 el mensaje desaparece.
- `color`: `[r, g, b]` sugerido según el tipo (ver catálogo). `descripcion`: líneas de texto listas para un tooltip.
- Si `de` o `para` no está en el mapa (p. ej. copias al Monitor), no se dibuja.
- El tráfico es alto (sobre todo `INFORM` y `REQUEST`). El visor de referencia muestra por defecto solo la subasta
  (`CFP`, `PROPOSE`, `ACCEPT_PROPOSAL`, `FAILURE`) con una estela corta; la tecla `B` pasa a todos los tipos y luego los oculta.

Tipos (`tipo`) y su significado en la subasta (detalle en `docs/protocolo_contract_net.md`):

| Tipo | Color sugerido | Qué significa |
|---|---|---|
| `CFP` | azul | un comprador pide energía (`datos.kwh`, `datos.precio_max`) |
| `PROPOSE` | amarillo | un vendedor ofrece (`datos.kwh`, `datos.precio`) |
| `ACCEPT_PROPOSAL` | verde | el comprador adjudica |
| `REJECT_PROPOSAL` | rojo | oferta no elegida |
| `REFUSE` | rojo pálido | el vendedor no puede ofertar / la estación rechaza un VE |
| `INFORM` | gris azulado | entrega cumplida, carga completada o lectura de cola (E3) |
| `FAILURE` | rojo | el vendedor entregó menos de lo prometido |
| `REQUEST` / `AGREE` | gris azulado | la flota pide turno / la estación lo concede (o consulta de cola con E3) |

### 4.7 `ultimo_paso` (balance del último paso liquidado; `null` antes del primero)
`{paso, dia (desde 0), hora, generacion_kwh, consumo_kwh, importacion_kwh, exportacion_kwh, ens_kwh, curtailment_kwh,
lineas_saturadas, nivel_tarifa, precio_compra, precio_venta, costo_importacion, ingreso_exportacion}`.
Se cumple siempre: generación + importación + ENS = consumo + exportación + recorte.

### 4.8 `apagon`
`{"activo": bool, "ens_por_nodo": {nodo: kWh}}`. `activo` = hubo **energía no servida** (ENS) en el último paso:
es el evento de "apagón local" que la interfaz debe destacar (en rojo, en los nodos de `ens_por_nodo`).

### 4.9 `acumulados` (totales del episodio desde el inicio o el último reinicio)
`pasos_liquidados, ens_kwh, curtailment_kwh, costo_neto_red (S/), importacion_kwh, exportacion_kwh, generacion_kwh,
consumo_kwh, pasos_apagon, ve_atendidos, ve_perdidos, ve_llegadas`. Son los indicadores para un panel de resultados.

### 4.10 `log`
Últimas 60 líneas de consola: `{cuando: "d0 13:15", texto, color: [r,g,b]}`. Verde = compras adjudicadas,
amarillo = comandos de la demo, rojo = errores o comandos que no se pudieron aplicar.

### 4.11 `comandos`
Últimos 20 comandos aplicados: `{paso, comando, ...}`. Útil para mostrar "qué hizo el presentador".

---

## 5. Datos fijos y coordenadas

- `Simulacion.catalogo()` (método estático, JSON): tipos de mensaje con significado y color, descripción de cada tipo de
  nodo, las 3 estrategias, los valores de γ de la demo y la lista de comandos. Sirve para la **leyenda** y los **menús**.
- Coordenadas: el mapa de `config/default.json` va de ~(90, 40) a ~(980, 560). Para encajarlo en la ventana, usar la
  misma transformación del visor de referencia: `graphics.escena.Vista.para(estado, rect)` (escala uniforme + centrado).
- Los nombres de agentes coinciden con los nombres de los nodos (`Gen_Solar_1`, `Bat_1`, `Est_1`, `Ciudad`…). Las flotas
  (`Flota_1`…) no son nodos de la red.

---

## 6. Ideas para el diseño (sin tocar la lógica)

- Sprites por `tipo`/`rol` (con figura geométrica como respaldo si falta el archivo; créditos en `assets/CREDITS.md`).
- Sol/luna y fondo según `tiempo.hora` e `entorno.irradiancia_wm2`; color del HUD según `tarifa.nivel`.
- Batería: barra con `soc`, borde según `modo`. Estación: puertos ocupados y cola como fichas.
- Flota E3: mini gráfico de barras con `creencias[estacion]` y `entropia_media`.
- Panel de resultados con `acumulados` y comparación al cambiar de estrategia (teclas 1/2/3).
- Animar `provocar_nube()` con `entorno.nubes` (ya se mueven solas).

## 7. Qué NO debe hacer el frontend

- No leer ni escribir `sim.sistema...` (agentes, mercado, entorno) directamente: si falta un dato, se agrega a la
  instantánea en `sim/simulacion.py` (y a este documento), con su test.
- No usar `random` para nada que afecte la simulación (la aleatoriedad visual, p. ej. partículas, sí puede).
- No importar PyGame fuera de `graphics/` (los experimentos corren sin pantalla).
