"""
Dibujo del mapa: red, nodos, nubes y rayos de radio. Son funciones que reciben una `Surface` y partes de la
INSTANTÁNEA de `sim.simulacion.Simulacion` (dicts simples, ver docs/api_frontend.md); no tocan la simulación.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import pygame

Color = Tuple[int, int, int]
Punto = Tuple[float, float]

FONDO: Color = (16, 20, 28)
GRIS: Color = (95, 105, 120)
BLANCO: Color = (225, 232, 240)
AMARILLO: Color = (250, 215, 80)
CELESTE: Color = (110, 205, 235)
VERDE: Color = (95, 230, 130)
ROJO: Color = (255, 95, 95)
AZUL: Color = (90, 160, 255)


class Vista:
    """Transformación mundo → pantalla: encaja todos los puntos del mapa en un rectángulo con margen."""

    def __init__(self, puntos: Iterable[Punto], rect: pygame.Rect, margen: int = 62) -> None:
        pts = list(puntos)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.min_x, self.min_y = min(xs), min(ys)
        dx = max(max(xs) - self.min_x, 1.0)
        dy = max(max(ys) - self.min_y, 1.0)
        self.escala = min((rect.width - 2 * margen) / dx, (rect.height - 2 * margen) / dy)
        # centrado dentro del rectángulo
        self.ox = rect.x + (rect.width - dx * self.escala) / 2
        self.oy = rect.y + (rect.height - dy * self.escala) / 2

    @classmethod
    def para(cls, snap: Mapping[str, Any], rect: pygame.Rect) -> "Vista":
        """Vista que encaja todos los nodos de la red y las flotas de una instantánea."""
        puntos = [(n["x"], n["y"]) for n in snap["red"]["nodos"]]
        puntos += [(a["x"], a["y"]) for a in snap["agentes"] if a.get("rol") == "flota"]
        return cls(puntos, rect)

    def a_pantalla(self, p: Punto) -> Tuple[int, int]:
        return (int(self.ox + (p[0] - self.min_x) * self.escala), int(self.oy + (p[1] - self.min_y) * self.escala))


def _mezclar(a: Color, b: Color, t: float) -> Color:
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def color_utilizacion(u: float) -> Color:
    """Gris (libre) → amarillo (70 %) → rojo (saturada)."""
    if u <= 0.7:
        return _mezclar(GRIS, AMARILLO, u / 0.7)
    return _mezclar(AMARILLO, ROJO, (u - 0.7) / 0.3)


def texto(pantalla: pygame.Surface, fuente: pygame.font.Font, s: str, pos: Tuple[int, int],
          color: Color = BLANCO, centrado: bool = False) -> pygame.Rect:
    img = fuente.render(s, True, color)
    r = img.get_rect()
    if centrado:
        r.center = pos
    else:
        r.topleft = pos
    pantalla.blit(img, r)
    return r


# --- red --------------------------------------------------------------------------------------------
def dibujar_red(pantalla: pygame.Surface, vista: Vista, red: Mapping[str, Any], t_real: float = 0.0) -> None:
    """Líneas del árbol (`instantanea["red"]`); color y grosor siguen el `uso` del último paso liquidado.

    Una línea `saturada` (limitó el flujo: causa de apagón o de recorte) lleva además un resplandor rojo que late.
    """
    pos = {n["nombre"]: (n["x"], n["y"]) for n in red["nodos"]}
    latido = 0.5 + 0.5 * math.sin(t_real * 5.0)
    for ln in red["lineas"]:
        u = ln["uso"]
        a, b = vista.a_pantalla(pos[ln["hasta"]]), vista.a_pantalla(pos[ln["desde"]])
        grosor = 2 + int(4 * min(u, 1.0))
        if ln["saturada"]:
            _linea_brillo(pantalla, a, b, (255, 60, 60), grosor + 8, int(40 + 60 * latido))
        color = ROJO if ln["saturada"] else color_utilizacion(u)
        pygame.draw.line(pantalla, color, a, b, grosor)
    for ln in red["lineas"]:                      # la energía va encima de todas las líneas
        _energia_en_linea(pantalla, vista.a_pantalla(pos[ln["desde"]]), vista.a_pantalla(pos[ln["hasta"]]),
                          ln["flujo_kw"], ln["uso"], t_real)


FLUJO_MINIMO_KW = 0.5         # por debajo no se dibuja energía (línea prácticamente quieta)
SEPARACION_PULSOS = 26        # píxeles entre pulsos de energía


def _energia_en_linea(pantalla: pygame.Surface, hijo: Tuple[int, int], padre: Tuple[int, int], flujo_kw: float,
                      uso: float, t_real: float) -> None:
    """Pulsos que recorren la línea en el sentido real del flujo; más rápidos y gruesos cuanto más cargada va.

    Convención de la instantánea: `flujo_kw` > 0 va del nodo hijo (`desde`) hacia el padre (`hasta`, rumbo a la red
    externa); < 0, al revés. Es solo lectura: la posición de los pulsos sale del reloj visual, no de la simulación.
    """
    if abs(flujo_kw) < FLUJO_MINIMO_KW:
        return
    origen, destino = (hijo, padre) if flujo_kw > 0 else (padre, hijo)
    dx, dy = destino[0] - origen[0], destino[1] - origen[1]
    largo = math.hypot(dx, dy)
    if largo < 1:
        return
    ux, uy = dx / largo, dy / largo
    u = max(0.0, min(1.0, uso))
    velocidad = 25 + 110 * u                      # px por segundo real
    color = _mezclar((255, 236, 150), (255, 255, 235), u)
    media = 3 + 3 * u                             # medio largo del trazo
    grosor = 2 + int(2 * u)
    d = (t_real * velocidad) % SEPARACION_PULSOS
    while d < largo:
        cx, cy = origen[0] + ux * d, origen[1] + uy * d
        pygame.draw.line(pantalla, color, (cx - ux * media, cy - uy * media), (cx + ux * media, cy + uy * media), grosor)
        d += SEPARACION_PULSOS


def _linea_brillo(pantalla: pygame.Surface, a: Tuple[int, int], b: Tuple[int, int], color: Color, grosor: int,
                  alfa: int) -> None:
    """Línea translúcida (PyGame no dibuja líneas con alfa directo: se dibuja en una capa del tamaño justo)."""
    x0, y0 = min(a[0], b[0]) - grosor, min(a[1], b[1]) - grosor
    capa = pygame.Surface((abs(a[0] - b[0]) + 2 * grosor, abs(a[1] - b[1]) + 2 * grosor), pygame.SRCALPHA)
    pygame.draw.line(capa, (*color, alfa), (a[0] - x0, a[1] - y0), (b[0] - x0, b[1] - y0), grosor)
    pantalla.blit(capa, (x0, y0))


def dibujar_halos_apagon(pantalla: pygame.Surface, vista: Vista, red: Mapping[str, Any], apagon: Mapping[str, Any],
                         t_real: float = 0.0) -> None:
    """Halo rojo pulsante bajo cada nodo con energía no servida (`apagon.ens_por_nodo`). Se dibuja antes que los nodos."""
    if not apagon.get("activo"):
        return
    pos = {n["nombre"]: (n["x"], n["y"]) for n in red["nodos"]}
    latido = 0.5 + 0.5 * math.sin(t_real * 5.0)
    for nombre in apagon.get("ens_por_nodo", {}):
        if nombre not in pos:
            continue
        cx, cy = vista.a_pantalla(pos[nombre])
        r = int(30 + 8 * latido)
        capa = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
        for rr, a in ((r, 35), (int(r * 0.75), 60), (int(r * 0.5), 80)):
            pygame.draw.circle(capa, (255, 40, 40, int(a * (0.6 + 0.4 * latido))), (r, r), rr)
        pantalla.blit(capa, (cx - r, cy - r))


def dibujar_marcas_apagon(pantalla: pygame.Surface, fuente: pygame.font.Font, posiciones: Mapping[str, Tuple[int, int]],
                          apagon: Mapping[str, Any]) -> None:
    """Sobre cada nodo sin servicio: un rayo tachado y los kWh que no recibió. Se dibuja después de los nodos."""
    if not apagon.get("activo"):
        return
    for nombre, kwh in apagon.get("ens_por_nodo", {}).items():
        if nombre not in posiciones:
            continue
        x, y = posiciones[nombre]
        etiqueta = f"sin luz {kwh:.1f} kWh"
        img = fuente.render(etiqueta, True, (255, 235, 235))
        caja = img.get_rect(midbottom=(x, y - 24)).inflate(10, 4)
        pygame.draw.rect(pantalla, (150, 25, 25), caja, border_radius=4)
        pygame.draw.rect(pantalla, (255, 120, 120), caja, 1, border_radius=4)
        pantalla.blit(img, img.get_rect(center=caja.center))


def dibujar_aviso_apagon(pantalla: pygame.Surface, fuente: pygame.font.Font, rect: pygame.Rect,
                         apagon: Mapping[str, Any], t_real: float = 0.0) -> None:
    """Marco rojo alrededor del mapa y un cartel con los nodos afectados mientras dure el apagón."""
    if not apagon.get("activo"):
        return
    latido = 0.5 + 0.5 * math.sin(t_real * 5.0)
    marco = pygame.Surface(rect.size, pygame.SRCALPHA)
    for i, a in enumerate((90, 60, 35, 15)):
        pygame.draw.rect(marco, (255, 40, 40, int(a * (0.5 + 0.5 * latido))), marco.get_rect().inflate(-4 * i, -4 * i), 3)
    pantalla.blit(marco, rect.topleft)
    nodos = apagon.get("ens_por_nodo", {})
    total = sum(nodos.values())
    s = f"APAGÓN LOCAL  ·  {', '.join(nodos)}  ·  {total:.1f} kWh sin servir"
    img = fuente.render(s, True, (255, 235, 235))
    caja = img.get_rect(topright=(rect.right - 20, rect.y + 12)).inflate(18, 8)      # arriba a la derecha: no tapa nodos
    pygame.draw.rect(pantalla, (130, 20, 20), caja, border_radius=6)
    pygame.draw.rect(pantalla, (255, 110, 110), caja, 2, border_radius=6)
    pantalla.blit(img, img.get_rect(center=caja.center))


# --- nodos ---------------------------------------------------------------------------------------------
# Íconos dibujados con primitivas de PyGame (sin archivos de imagen): no hay sprites que licenciar ni que falten.
def _etiquetas(pantalla, fuente, c: Tuple[int, int], nombre: str, detalle: str = "", color: Color = BLANCO,
               dy: int = 26) -> None:
    """Nombre y una línea de detalle bajo el ícono, con una sombra suave para leerse sobre cualquier cielo."""
    for s, y, col in ((nombre, c[1] + dy, BLANCO), (detalle, c[1] + dy + 14, color)):
        if not s:
            continue
        texto(pantalla, fuente, s, (c[0] + 1, y + 1), (6, 8, 12), centrado=True)
        texto(pantalla, fuente, s, (c[0], y), col, centrado=True)


def _etiquetas_al_costado(pantalla, fuente, c: Tuple[int, int], nombre: str, detalle: str, color: Color,
                          dx: int = 30) -> None:
    """Como `_etiquetas` pero a la derecha del ícono: flotas y estaciones están muy juntas y abajo se enciman."""
    for s, y, col in ((nombre, c[1] - 14, BLANCO), (detalle, c[1], color)):
        texto(pantalla, fuente, s, (c[0] + dx + 1, y + 1), (6, 8, 12))
        texto(pantalla, fuente, s, (c[0] + dx, y), col)


def _tachar(pantalla, c: Tuple[int, int], r: int = 13) -> None:
    pygame.draw.line(pantalla, ROJO, (c[0] - r, c[1] - r), (c[0] + r, c[1] + r), 4)
    pygame.draw.line(pantalla, ROJO, (c[0] - r, c[1] + r), (c[0] + r, c[1] - r), 4)


def _panel_solar(pantalla, c: Tuple[int, int], rinde: float, ok: bool) -> None:
    """Panel de 3x2 celdas; las celdas brillan según cuánto rinde (producción / potencia)."""
    marco = pygame.Rect(0, 0, 34, 22)
    marco.center = (c[0], c[1] - 2)
    pygame.draw.line(pantalla, GRIS, (c[0], marco.bottom), (c[0], marco.bottom + 7), 3)      # poste
    pygame.draw.rect(pantalla, (30, 36, 48), marco)
    celda = _mezclar((38, 58, 110), (90, 160, 255), rinde) if ok else (60, 64, 72)
    for i in range(3):
        for j in range(2):
            pygame.draw.rect(pantalla, celda, (marco.x + 2 + i * 10 + i, marco.y + 2 + j * 9 + j, 10, 8))
    pygame.draw.rect(pantalla, AMARILLO if ok else GRIS, marco, 2)


def _aerogenerador(pantalla, c: Tuple[int, int], rinde: float, ok: bool, t_real: float) -> None:
    """Torre con tres aspas; giran más rápido cuanto más produce (y se detienen en falla)."""
    buje = (c[0], c[1] - 8)
    pygame.draw.polygon(pantalla, (170, 180, 195), [(c[0] - 2, buje[1]), (c[0] + 2, buje[1]),
                                                    (c[0] + 4, c[1] + 16), (c[0] - 4, c[1] + 16)])
    angulo = t_real * (0.6 + 5.0 * rinde) if ok else 0.4
    color = CELESTE if ok else (90, 96, 106)
    for k in range(3):
        a = angulo + k * 2 * math.pi / 3
        punta = (buje[0] + 17 * math.cos(a), buje[1] + 17 * math.sin(a))
        lado = (buje[0] + 5 * math.cos(a + 0.5), buje[1] + 5 * math.sin(a + 0.5))
        pygame.draw.polygon(pantalla, color, [buje, lado, punta])
    pygame.draw.circle(pantalla, BLANCO, buje, 3)


def dibujar_generador(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any], t_real: float = 0.0) -> None:
    solar = estado.get("tipo") == "solar"
    ok = estado.get("disponible", True)
    potencia = estado.get("potencia_kw") or 1.0
    prod = estado.get("produccion_kw", 0.0)
    rinde = max(0.0, min(1.0, prod / potencia))
    if solar:
        _panel_solar(pantalla, c, rinde, ok)
    else:
        _aerogenerador(pantalla, c, rinde, ok, t_real)
    if not ok:
        _tachar(pantalla, c)
    _etiquetas(pantalla, fuente, c, estado["nombre"], f"{prod:.0f} kW" if ok else "EN FALLA", AMARILLO if ok else ROJO)


def dibujar_bateria(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    """Pila horizontal con borne; el relleno es el SoC y el borde dice qué decidió su política este paso."""
    r = pygame.Rect(0, 0, 40, 22)
    r.center = c
    modo = estado.get("modo", "mantener")
    borde = {"vender": VERDE, "comprar": AZUL}.get(modo, GRIS)
    soc = estado.get("soc", 0.0)
    pygame.draw.rect(pantalla, (22, 28, 38), r, border_radius=4)
    interior = r.inflate(-6, -6)
    lleno = interior.copy()
    lleno.width = int(interior.width * max(0.0, min(1.0, soc)))
    pygame.draw.rect(pantalla, _mezclar(ROJO, VERDE, soc), lleno, border_radius=2)
    pygame.draw.rect(pantalla, borde, r, 2, border_radius=4)
    pygame.draw.rect(pantalla, borde, (r.right, c[1] - 4, 4, 8))                       # borne
    for lim in (estado.get("soc_min"), estado.get("soc_max")):                          # rango permitido
        if lim is not None:
            x = interior.x + int(interior.width * lim)
            pygame.draw.line(pantalla, (230, 230, 230), (x, interior.y), (x, interior.bottom - 1), 1)
    detalle = f"{soc * 100:.0f}%" + (f"  {modo}" if modo != "mantener" else "")
    _etiquetas(pantalla, fuente, c, estado["nombre"], detalle, borde if modo != "mantener" else (190, 200, 210),
               dy=22)


def dibujar_estacion(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    """Surtidor con un rayo; arriba, un punto por puerto (verde = cargando) y abajo la cola como fichas."""
    cuerpo = pygame.Rect(0, 0, 22, 30)
    cuerpo.center = (c[0] - 3, c[1])
    pygame.draw.rect(pantalla, (36, 70, 58), cuerpo, border_radius=3)
    pygame.draw.rect(pantalla, VERDE, cuerpo, 2, border_radius=3)
    pygame.draw.polygon(pantalla, AMARILLO, [(cuerpo.centerx + 2, cuerpo.y + 5), (cuerpo.centerx - 4, cuerpo.centery + 1),
                                             (cuerpo.centerx, cuerpo.centery + 1), (cuerpo.centerx - 2, cuerpo.bottom - 5),
                                             (cuerpo.centerx + 4, cuerpo.centery - 2), (cuerpo.centerx, cuerpo.centery - 2)])
    pygame.draw.lines(pantalla, VERDE, False, [(cuerpo.right, cuerpo.y + 8), (cuerpo.right + 6, cuerpo.y + 8),
                                               (cuerpo.right + 6, cuerpo.bottom - 4)], 2)          # manguera
    puertos, cargando = estado.get("puertos", 0), estado.get("cargando", 0)
    x0 = c[0] - (puertos - 1) * 4
    for i in range(puertos):
        pygame.draw.circle(pantalla, VERDE if i < cargando else (70, 80, 90), (x0 + i * 8, cuerpo.y - 6), 3)
    cola, max_cola = estado.get("cola", 0), max(1, estado.get("max_cola", 1))
    llena = cola / max_cola
    color_cola = _mezclar(AMARILLO, ROJO, llena)
    for i in range(min(cola, 10)):
        pygame.draw.rect(pantalla, color_cola, (c[0] + 18, cuerpo.bottom - 4 - i * 4, 7, 3))
    detalle = f"{cargando}/{puertos} · cola {cola}"
    _etiquetas_al_costado(pantalla, fuente, c, estado["nombre"], detalle, (150, 210, 180) if llena < 0.7 else color_cola,
                          dx=28)


def dibujar_ciudad(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any], hora: float = 12.0,
                   sin_luz: bool = False) -> None:
    """Silueta de edificios; de noche se encienden ventanas (más cuanto mayor es la demanda). En apagón, todo oscuro."""
    edificios = [(-26, 16, 22), (-11, 13, 32), (3, 15, 26), (19, 11, 18)]       # (x, ancho, alto)
    base = c[1] + 14
    de_noche = hora < 6.5 or hora > 18.0
    carga = estado.get("carga_kw", 0.0)
    encendidas = 0.0 if sin_luz else min(1.0, carga / 150.0)
    for k, (dx, w, h) in enumerate(edificios):
        rect = pygame.Rect(c[0] + dx, base - h, w, h)
        pygame.draw.rect(pantalla, (44, 52, 74), rect)
        pygame.draw.rect(pantalla, AZUL, rect, 1)
        for fila in range(rect.y + 4, rect.bottom - 3, 6):
            for col in range(rect.x + 3, rect.right - 3, 5):
                # patrón fijo (no aleatorio) para que las ventanas no parpadeen entre fotogramas
                prendida = ((fila * 7 + col * 13 + k) % 10) / 10 < (encendidas if de_noche or sin_luz else 0.15)
                pygame.draw.rect(pantalla, (250, 220, 120) if prendida else (30, 36, 52), (col, fila, 2, 3))
    _etiquetas(pantalla, fuente, c, estado["nombre"], f"{carga:.0f} kW", (170, 190, 255), dy=22)


def dibujar_flota(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    """Auto eléctrico con un globo que cuenta los VE activos (no libres)."""
    cuerpo = pygame.Rect(0, 0, 34, 12)
    cuerpo.center = (c[0], c[1] + 2)
    techo = [(c[0] - 10, cuerpo.y), (c[0] - 5, cuerpo.y - 8), (c[0] + 7, cuerpo.y - 8), (c[0] + 12, cuerpo.y)]
    pygame.draw.polygon(pantalla, (120, 90, 160), techo)
    pygame.draw.rect(pantalla, (150, 110, 200), cuerpo, border_radius=4)
    pygame.draw.polygon(pantalla, (170, 200, 230), [(c[0] - 7, cuerpo.y - 1), (c[0] - 4, cuerpo.y - 6),
                                                    (c[0], cuerpo.y - 6), (c[0], cuerpo.y - 1)])
    for dx in (-10, 10):
        pygame.draw.circle(pantalla, (20, 22, 28), (c[0] + dx, cuerpo.bottom), 5)
        pygame.draw.circle(pantalla, (150, 150, 160), (c[0] + dx, cuerpo.bottom), 2)
    veh = estado.get("vehiculos", {})
    activos = sum(veh.values()) - veh.get("libre", 0)
    globo = (c[0] + 16, c[1] - 14)
    pygame.draw.circle(pantalla, (200, 160, 235), globo, 9)
    texto(pantalla, fuente, str(activos), globo, (20, 16, 30), centrado=True)
    pie = f"ok {estado.get('atendidos', 0)}  perd {estado.get('perdidos', 0)}"
    if estado.get("creencias"):
        pie += f"  H {estado.get('entropia_media', 0.0):.2f}"     # incertidumbre de la creencia (E3)
    _etiquetas_al_costado(pantalla, fuente, c, estado["nombre"], pie, (200, 160, 235))


def dibujar_red_externa(pantalla, fuente, c: Tuple[int, int]) -> None:
    """Torre de alta tensión: la conexión con la red externa."""
    pie_i, pie_d, cima = (c[0] - 11, c[1] + 18), (c[0] + 11, c[1] + 18), (c[0], c[1] - 20)
    pygame.draw.line(pantalla, BLANCO, pie_i, cima, 2)
    pygame.draw.line(pantalla, BLANCO, pie_d, cima, 2)
    for y, w in ((c[1] - 10, 15), (c[1] - 2, 11)):
        pygame.draw.line(pantalla, BLANCO, (c[0] - w, y), (c[0] + w, y), 2)
    pygame.draw.line(pantalla, GRIS, pie_i, (c[0] + 6, c[1]), 1)
    pygame.draw.line(pantalla, GRIS, pie_d, (c[0] - 6, c[1]), 1)
    _etiquetas(pantalla, fuente, c, "RED externa", dy=24)


def dibujar_nodos(pantalla, fuente, vista: Vista, red: Mapping[str, Any], agentes: Sequence[Mapping[str, Any]],
                  hora: float = 12.0, t_real: float = 0.0,
                  sin_luz: Sequence[str] = ()) -> Dict[str, Tuple[int, int]]:
    """Dibuja cada nodo según su tipo y devuelve nombre → posición en pantalla (para los rayos).

    `hora` (de la instantánea) enciende las ventanas de la ciudad; `t_real` solo anima (aspas), no es tiempo simulado.
    `sin_luz`: nodos con energía no servida en el último paso (`apagon.ens_por_nodo`).
    """
    posiciones: Dict[str, Tuple[int, int]] = {}
    por_nombre = {a["nombre"]: a for a in agentes}
    for nodo in red["nodos"]:
        nombre, tipo = nodo["nombre"], nodo["tipo"]
        c = vista.a_pantalla((nodo["x"], nodo["y"]))
        posiciones[nombre] = c
        est = por_nombre.get(nombre, {"nombre": nombre})
        if tipo == "externa":
            dibujar_red_externa(pantalla, fuente, c)
        elif tipo == "barra":
            pygame.draw.circle(pantalla, (40, 46, 58), c, 6)
            pygame.draw.circle(pantalla, GRIS, c, 6, 2)
        elif tipo == "generador":
            dibujar_generador(pantalla, fuente, c, est, t_real)
        elif tipo == "bateria":
            dibujar_bateria(pantalla, fuente, c, est)
        elif tipo == "estacion":
            dibujar_estacion(pantalla, fuente, c, est)
        elif tipo == "ciudad":
            dibujar_ciudad(pantalla, fuente, c, est, hora, nombre in sin_luz)
    for ag in agentes:                            # las flotas no están en la red: tienen su propia posición
        if ag.get("rol") == "flota":
            c = vista.a_pantalla((ag["x"], ag["y"]))
            posiciones[ag["nombre"]] = c
            dibujar_flota(pantalla, fuente, c, ag)
    return posiciones


# Modos de mensajes (tecla B). "subasta" deja solo el corazón del Contract-Net: quién pide, quién ofrece, a quién se
# adjudica y quién falla. Las consultas de cola (E3), las entregas y los rechazos son el grueso del tráfico.
MODOS_MENSAJES: Dict[str, Optional[Tuple[str, ...]]] = {
    "subasta": ("CFP", "PROPOSE", "ACCEPT_PROPOSAL", "FAILURE"),
    "todos": None,                     # None = todos los tipos
    "ninguno": (),
}
ORDEN_MODOS = ("subasta", "todos", "ninguno")
COLORES_LEYENDA = (("CFP", AZUL), ("PROPOSE", AMARILLO), ("ACCEPT", VERDE), ("FAILURE", ROJO))


def dibujar_leyenda(pantalla: pygame.Surface, fuente: pygame.font.Font, pos: Tuple[int, int],
                    modo: str = "subasta") -> None:
    """Qué es cada tipo de línea del mapa (la red eléctrica vs. los mensajes) y qué modo de mensajes está activo."""
    x, y = pos
    pygame.draw.line(pantalla, AMARILLO, (x, y + 7), (x + 26, y + 7), 5)
    texto(pantalla, fuente, "red: color = % de uso (gris < 70 %, amarillo, rojo = al límite) · trazos = energía", (x + 34, y), GRIS)
    for i, k in enumerate((0.25, 0.5, 0.8)):
        pygame.draw.line(pantalla, _mezclar(FONDO, AZUL, k), (x + i * 7, y + 25), (x + i * 7 + 7, y + 25), 1 + i)
    pygame.draw.circle(pantalla, AZUL, (x + 24, y + 25), 4)
    etiqueta = {"subasta": "mensajes: solo la subasta", "todos": "mensajes: todos",
                "ninguno": "mensajes: ocultos"}.get(modo, modo)
    r = texto(pantalla, fuente, f"{etiqueta} (B cambia)", (x + 34, y + 18), GRIS)
    if modo == "subasta":
        xc = r.right + 10
        for nombre, color in COLORES_LEYENDA:
            pygame.draw.circle(pantalla, color, (xc + 4, y + 25), 4)
            xc = texto(pantalla, fuente, nombre, (xc + 11, y + 18), color).right + 10


# --- rayos de radio --------------------------------------------------------------------------------------
def clave_mensaje(m: Mapping[str, Any]) -> Tuple[Any, ...]:
    """Identidad de un mensaje entre instantáneas (cada instantánea trae dicts nuevos)."""
    return (m["de"], m["para"], m["tipo"], m["conversacion"], m["t_envio"])


def _estela(pantalla: pygame.Surface, a: Tuple[int, int], c: Tuple[int, int], t: float, color: Color,
            largo: float = 0.22) -> None:
    """Estela corta detrás de la bolita (de t-largo a t), más gruesa y viva cerca de ella: se ve hacia dónde va el
    mensaje sin cruzar todo el mapa con una línea."""
    t0 = max(0.0, t - largo)
    tramos = 4
    for i in range(tramos):
        u0 = t0 + (t - t0) * i / tramos
        u1 = t0 + (t - t0) * (i + 1) / tramos
        p0 = (a[0] + (c[0] - a[0]) * u0, a[1] + (c[1] - a[1]) * u0)
        p1 = (a[0] + (c[0] - a[0]) * u1, a[1] + (c[1] - a[1]) * u1)
        pygame.draw.line(pantalla, _mezclar(FONDO, color, 0.2 + 0.6 * (i + 1) / tramos), p0, p1, 1 + i // 2)


def dibujar_rayos(pantalla: pygame.Surface, posiciones: Mapping[str, Tuple[int, int]],
                  mensajes: Sequence[Mapping[str, Any]], modo: str = "subasta",
                  resaltado: Optional[Tuple[Any, ...]] = None) -> List[Tuple[Tuple[int, int], Mapping[str, Any]]]:
    """Cada mensaje es una bolita que viaja del emisor al receptor según su `progreso` (0 → 1), con una estela corta.

    `modo` (ver `MODOS_MENSAJES`) filtra los tipos visibles. El mensaje `resaltado` (una `clave_mensaje`) muestra
    además su trayecto completo y un aro. Devuelve [(posición de la bolita, mensaje)] de lo dibujado, para poder
    inspeccionarlo con el ratón. Se omiten los que no tienen posición (p. ej. copias al Monitor).
    """
    visibles = MODOS_MENSAJES.get(modo, MODOS_MENSAJES["subasta"])
    puntos: List[Tuple[Tuple[int, int], Mapping[str, Any]]] = []
    for m in mensajes:
        if visibles is not None and m["tipo"] not in visibles:
            continue
        a, c = posiciones.get(m["de"]), posiciones.get(m["para"])
        if a is None or c is None or a == c:
            continue
        color = tuple(m["color"])
        t = m["progreso"]
        marcado = resaltado is not None and clave_mensaje(m) == resaltado
        if marcado:
            pygame.draw.line(pantalla, _mezclar(FONDO, color, 0.6), a, c, 1)
        _estela(pantalla, a, c, t, color)
        p = (int(a[0] + (c[0] - a[0]) * t), int(a[1] + (c[1] - a[1]) * t))
        pygame.draw.circle(pantalla, color, p, 4)
        if marcado:
            pygame.draw.circle(pantalla, BLANCO, p, 9, 2)
        puntos.append((p, m))
    return puntos
