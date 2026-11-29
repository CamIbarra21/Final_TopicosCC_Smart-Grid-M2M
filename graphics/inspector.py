"""
Inspección de nodos con el ratón: tooltip con el estado y la DECISIÓN de cada agente, y el tablero de la subasta
Contract-Net de un comprador (pedido, ofertas en orden de mérito y quién ganó). Solo lee la instantánea.
"""
from __future__ import annotations

from typing import Any, List, Mapping, Optional, Sequence, Tuple

import pygame

from graphics.escena import AMARILLO, AZUL, BLANCO, CELESTE, GRIS, ROJO, VERDE, texto

Linea = Tuple[str, Tuple[int, int, int]]
RADIO_NODO = 24                 # píxeles de tolerancia para apuntar a un nodo
ACCIONES_Q = ("mantener", "cargar", "descargar")      # orden de los valores Q (decision/bateria_mdp.py)
ESTADOS_COLA = ("libre", "media", "saturada")
COLOR_RESULTADO = {"aceptada": VERDE, "rechazada": GRIS, "sobre el tope": ROJO, "pendiente": AMARILLO}


def nodo_en(pos: Tuple[int, int], posiciones: Mapping[str, Tuple[int, int]]) -> Optional[str]:
    """Nombre del nodo (o flota) más cercano al puntero dentro de RADIO_NODO; None si no hay ninguno."""
    mejor, dmin = None, RADIO_NODO ** 2 + 1
    for nombre, (x, y) in posiciones.items():
        d = (x - pos[0]) ** 2 + (y - pos[1]) ** 2
        if d < dmin:
            mejor, dmin = nombre, d
    return mejor


# --- tooltip por rol --------------------------------------------------------------------------------------
def describir_nodo(nombre: str, snap: Mapping[str, Any]) -> List[Linea]:
    """Líneas (texto, color) que explican el estado y la decisión del agente `nombre` en este instante."""
    ag = next((a for a in snap["agentes"] if a["nombre"] == nombre), None)
    tarifa = snap["entorno"]["tarifa"]
    if ag is None:                                      # nodos que no son agentes
        nodo = next((n for n in snap["red"]["nodos"] if n["nombre"] == nombre), {"tipo": ""})
        if nodo["tipo"] == "externa":
            return [("Red externa", AMARILLO),
                    (f"vende a S/ {tarifa['precio_compra']:.2f}/kWh (tarifa {tarifa['nivel']})", BLANCO),
                    (f"compra a S/ {tarifa['precio_venta']:.2f}/kWh", BLANCO),
                    ("proveedor de último recurso: cubre lo que la subasta no cubre", GRIS)]
        return [(nombre, AMARILLO), ("punto de conexión de la red (no es un agente)", GRIS)]
    rol = ag["rol"]
    f = {"generador": _generador, "bateria": _bateria, "estacion": _estacion, "ciudad": _ciudad,
         "flota": _flota}.get(rol)
    lineas = f(ag, snap) if f else [(nombre, AMARILLO)]
    if ag.get("subasta"):
        lineas.append(("clic: ver su subasta", CELESTE))
    return lineas


def _generador(ag: Mapping[str, Any], snap: Mapping[str, Any]) -> List[Linea]:
    tipo = "panel solar" if ag.get("tipo") == "solar" else "aerogenerador"
    if not ag.get("disponible", True):
        return [(f"{ag['nombre']} · {tipo}", AMARILLO), ("EN FALLA: no produce ni ofrece", ROJO)]
    prod, pot = ag.get("produccion_kw", 0.0), ag.get("potencia_kw") or 1.0
    e = snap["entorno"]
    causa = (f"irradiancia {e['irradiancia_wm2']:.0f} W/m², cielo {e['nubosidad']}" if ag.get("tipo") == "solar"
             else f"viento {e['viento_ms']:.1f} m/s")
    return [(f"{ag['nombre']} · {tipo} · vendedor", AMARILLO),
            (f"produce {prod:.0f} de {pot:.0f} kW ({prod / pot * 100:.0f} %)", BLANCO),
            (causa, GRIS),
            (f"ofrece {ag.get('oferta_kwh', 0.0):.1f} kWh en este paso", BLANCO)]


def _bateria(ag: Mapping[str, Any], snap: Mapping[str, Any]) -> List[Linea]:
    pol = snap["politicas"]
    soc = ag.get("soc", 0.0)
    nombre_pol = f"E2 MDP, γ={pol['gamma']:g}" if pol["bateria"] == "E2" else "E1 reactiva"
    t = snap["entorno"]["tarifa"]
    lineas: List[Linea] = [
        (f"{ag['nombre']} · batería · {nombre_pol}", AMARILLO),
        (f"carga {soc * 100:.0f} % (permitido {ag.get('soc_min', 0) * 100:.0f}–{ag.get('soc_max', 1) * 100:.0f} %)"
         f" de {ag.get('capacidad_kwh', 0):.0f} kWh", BLANCO),
        (f"tarifa {t['nivel']} · red vende a S/ {t['precio_compra']:.2f}", GRIS)]
    modo, kwh, precio = ag.get("modo", "mantener"), ag.get("kwh", 0.0), ag.get("precio", 0.0)
    if modo == "vender":
        lineas.append((f"decide VENDER {kwh:.1f} kWh, a no menos de S/ {precio:.2f}/kWh", VERDE))
    elif modo == "comprar":
        lineas.append((f"decide COMPRAR {kwh:.1f} kWh, pagando hasta S/ {precio:.2f}/kWh", AZUL))
    else:
        lineas.append(("decide MANTENER (no compra ni vende)", BLANCO))
    q = ag.get("q_valores") or []
    if len(q) == 3:
        # Bellman: el MDP elige la acción con mayor Q(s,a) = recompensa inmediata + γ·valor futuro esperado
        mejor = max(range(3), key=lambda i: q[i])
        lineas.append(("Q(s,a) = R + γ·E[V(s')]:", GRIS))
        lineas.append(("   " + "   ".join(f"{ACCIONES_Q[i]} {q[i]:.1f}" for i in range(3)), BLANCO))
        lineas.append((f"   → la mayor es «{ACCIONES_Q[mejor]}»", CELESTE))
    elif pol["bateria"] == "E1":
        lineas.append(("regla fija: vende en pico, compra en valle o con excedente barato", GRIS))
    return lineas


def _estacion(ag: Mapping[str, Any], snap: Mapping[str, Any]) -> List[Linea]:
    return [(f"{ag['nombre']} · estación de carga · compradora", AMARILLO),
            (f"cargando {ag.get('cargando', 0)} de {ag.get('puertos', 0)} puertos ({ag.get('kw_por_puerto', 0):.0f} kW c/u)",
             BLANCO),
            (f"cola {ag.get('cola', 0)} de {ag.get('max_cola', 0)} · stock {ag.get('stock_kwh', 0.0):.1f} kWh", BLANCO),
            (f"atendió {ag.get('atendidos', 0)} VE · entregó {ag.get('kwh_entregados', 0.0):.0f} kWh", GRIS)]


def _ciudad(ag: Mapping[str, Any], snap: Mapping[str, Any]) -> List[Linea]:
    return [(f"{ag['nombre']} · demanda base · compradora", AMARILLO),
            (f"consume {ag.get('carga_kw', 0.0):.0f} kW", BLANCO),
            ("compra por subasta; lo que falte lo pone la red externa", GRIS)]


def _flota(ag: Mapping[str, Any], snap: Mapping[str, Any]) -> List[Linea]:
    veh = ag.get("vehiculos", {})
    estados = ", ".join(f"{n} {e}" for e, n in sorted(veh.items()))
    lineas: List[Linea] = [(f"{ag['nombre']} · flota de VE", AMARILLO), (f"vehículos: {estados or 'ninguno'}", BLANCO),
                           (f"atendidos {ag.get('atendidos', 0)} · perdidos {ag.get('perdidos', 0)}", BLANCO)]
    creencias = ag.get("creencias") or {}
    if not creencias:
        lineas.append(("E1: va a la estación más cercana, sin estimar la cola", GRIS))
        return lineas
    h = ag.get("entropia_media", 0.0)
    lineas.append((f"E3 POMDP · creencia b(cola) por estación (H media {h:.2f} bits):", GRIS))
    for est, probs in sorted(creencias.items()):
        i = max(range(len(probs)), key=lambda k: probs[k])
        detalle = " ".join(f"{p * 100:.0f}" for p in probs)
        lineas.append((f"   {est}: cree «{ESTADOS_COLA[i]}» ({probs[i] * 100:.0f} %)   [{detalle}]", BLANCO))
    return lineas


def dibujar_info_nodo(pantalla: pygame.Surface, fuente: pygame.font.Font, lineas: Sequence[Linea],
                      pos: Tuple[int, int]) -> None:
    """Cuadro con las líneas de `describir_nodo`, al lado del puntero y siempre dentro de la ventana."""
    if not lineas:
        return
    alto_l = fuente.get_linesize()
    imgs = [fuente.render(s, True, c) for s, c in lineas]
    ancho = max(i.get_width() for i in imgs) + 22
    alto = alto_l * len(imgs) + 14
    sw, sh = pantalla.get_size()
    x = pos[0] + 18 if pos[0] + 18 + ancho < sw - 4 else pos[0] - 18 - ancho
    caja = pygame.Rect(max(4, x), max(4, min(pos[1] - 10, sh - alto - 4)), ancho, alto)
    _caja(pantalla, caja, GRIS)
    for i, img in enumerate(imgs):
        pantalla.blit(img, (caja.x + 11, caja.y + 7 + alto_l * i))


def _caja(pantalla: pygame.Surface, caja: pygame.Rect, borde, grosor: int = 1) -> None:
    capa = pygame.Surface(caja.size, pygame.SRCALPHA)
    pygame.draw.rect(capa, (10, 14, 22, 238), capa.get_rect(), border_radius=7)
    pantalla.blit(capa, caja.topleft)
    pygame.draw.rect(pantalla, borde, caja, grosor, border_radius=7)


# --- tablero de la subasta ----------------------------------------------------------------------------------
def dibujar_tablero_subasta(pantalla: pygame.Surface, fuente: pygame.font.Font, fuente_titulo: pygame.font.Font,
                            nombre: str, snap: Mapping[str, Any], ancla: Tuple[int, int],
                            limites: pygame.Rect) -> Optional[pygame.Rect]:
    """Tablero de la subasta del comprador `nombre`: pedido, ofertas en orden de mérito y resultado.

    Se dibuja junto a `ancla` (la posición del nodo) y dentro de `limites` (el mapa). Devuelve su rectángulo,
    o None si el agente no compra por subasta.
    """
    ag = next((a for a in snap["agentes"] if a["nombre"] == nombre), None)
    sub = ag.get("subasta") if ag else None
    if ag is None or "subasta" not in ag:
        return None
    alto_l = fuente.get_linesize()
    filas: List[List[Tuple[str, Any]]] = []
    if sub is None:
        cabecera = [("todavía no abrió ninguna subasta", GRIS)]
    else:
        hace = snap["tiempo"]["paso"] - sub["paso"]
        regla = "primer precio" if sub.get("modo") == "first_price" else "segundo precio (Vickrey)"
        estado = ("ABIERTA: esperando ofertas" if sub["estado"] == "abierta"
                  else "cerrada en este paso" if hace <= 0 else f"cerrada hace {hace} paso(s)")
        cabecera = [(f"pide {sub['kwh']:.1f} kWh · paga como máximo S/ {sub['precio_max']:.2f}/kWh", BLANCO),
                    (f"{estado} · adjudica por orden de mérito, {regla}", AMARILLO if sub["estado"] == "abierta" else GRIS)]
        for p in sub["propuestas"]:
            res = p["resultado"]
            if res == "aceptada":
                txt_res = f"GANA {p['kwh_adjudicados']:.1f} kWh, paga {p['precio_pago']:.2f}"
            else:
                txt_res = res
            filas.append([(p["vendedor"], BLANCO), (f"{p['kwh']:.1f}", BLANCO), (f"{p['precio']:.2f}", BLANCO),
                          (txt_res, COLOR_RESULTADO.get(res, GRIS))])
    # columnas: vendedor | kWh | S/kWh | resultado
    cols = [("vendedor", 0), ("kWh", 112), ("S/kWh", 160), ("resultado", 216)]
    ancho_res = max([fuente.size(f[3][0])[0] for f in filas] + [fuente.size("resultado")[0]])
    vacio = "sin ofertas: ningún vendedor tenía energía a ese precio"
    ancho = max(216 + ancho_res, fuente.size(vacio)[0], *(fuente.size(s)[0] for s, _ in cabecera)) + 28
    n_filas = len(filas) if filas else 1
    pie: List[Tuple[str, Any]] = []
    if sub is not None and sub["estado"] == "cerrada":
        cubierto = sub.get("kwh_adjudicados", 0.0)
        falta = sub["kwh"] - cubierto
        pie.append((f"cubierto {cubierto:.1f} de {sub['kwh']:.1f} kWh" +
                    (f" · faltan {falta:.1f} kWh" if falta > 1e-6 else " · pedido completo"),
                    VERDE if falta <= 1e-6 else AMARILLO))
    alto = 30 + alto_l * (len(cabecera) + 1 + n_filas + len(pie)) + 20
    # al lado del nodo, sin salirse del mapa
    x = ancla[0] + 30 if ancla[0] + 30 + ancho < limites.right - 6 else ancla[0] - 30 - ancho
    y = ancla[1] - alto // 2
    caja = pygame.Rect(x, y, ancho, alto).clamp(limites.inflate(-12, -12))
    _caja(pantalla, caja, CELESTE, 2)
    pygame.draw.line(pantalla, CELESTE, ancla, (caja.left if caja.left > ancla[0] else caja.right, caja.centery), 1)
    yy = caja.y + 8
    texto(pantalla, fuente_titulo, f"Subasta de {nombre} · Contract-Net", (caja.x + 12, yy), CELESTE)
    yy += 24
    for s, c in cabecera:
        texto(pantalla, fuente, s, (caja.x + 12, yy), c)
        yy += alto_l
    yy += 4
    for titulo, dx in cols:
        texto(pantalla, fuente, titulo, (caja.x + 12 + dx, yy), GRIS)
    pygame.draw.line(pantalla, (52, 60, 76), (caja.x + 10, yy + alto_l - 1), (caja.right - 10, yy + alto_l - 1), 1)
    yy += alto_l
    if not filas and sub is not None:
        texto(pantalla, fuente, vacio if sub["estado"] == "cerrada" else "…", (caja.x + 12, yy), GRIS)
        yy += alto_l
    for fila in filas:
        if fila[3][1] == VERDE:                          # resalta a los ganadores
            pygame.draw.rect(pantalla, (28, 64, 44), (caja.x + 8, yy - 1, caja.width - 16, alto_l), border_radius=3)
        for (s, c), (_, dx) in zip(fila, cols):
            texto(pantalla, fuente, s, (caja.x + 12 + dx, yy), c)
        yy += alto_l
    for s, c in pie:
        yy += 4
        texto(pantalla, fuente, s, (caja.x + 12, yy), c)
        yy += alto_l
    return caja
