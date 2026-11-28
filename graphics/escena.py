"""
Dibujo del mapa: red, nodos, nubes y rayos de radio. Son funciones que reciben una `Surface` y partes de la
INSTANTÁNEA de `sim.simulacion.Simulacion` (dicts simples, ver docs/api_frontend.md); no tocan la simulación.
"""
from __future__ import annotations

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
def dibujar_red(pantalla: pygame.Surface, vista: Vista, red: Mapping[str, Any]) -> None:
    """Líneas del árbol (`instantanea["red"]`); color y grosor siguen el `uso` del último paso liquidado."""
    pos = {n["nombre"]: (n["x"], n["y"]) for n in red["nodos"]}
    for ln in red["lineas"]:
        u = ln["uso"]
        color = ROJO if ln["saturada"] else color_utilizacion(u)
        pygame.draw.line(pantalla, color, vista.a_pantalla(pos[ln["hasta"]]), vista.a_pantalla(pos[ln["desde"]]),
                         2 + int(4 * min(u, 1.0)))


def dibujar_nubes(pantalla: pygame.Surface, vista: Vista, nubes: Sequence[Mapping[str, float]]) -> None:
    """Nubes del entorno (`instantanea["entorno"]["nubes"]`) como círculos translúcidos (radio y opacidad reales)."""
    for n in nubes:
        r = max(4, int(n["radio"] * vista.escala))
        capa = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
        pygame.draw.circle(capa, (190, 200, 215, int(95 * n["opacidad"])), (r, r), r)
        cx, cy = vista.a_pantalla((n["x"], n["y"]))
        pantalla.blit(capa, (cx - r, cy - r))


# --- nodos ---------------------------------------------------------------------------------------------
def _barra(pantalla: pygame.Surface, rect: pygame.Rect, frac: float, color: Color) -> None:
    pygame.draw.rect(pantalla, (40, 48, 60), rect)
    llena = rect.copy()
    llena.width = int(rect.width * max(0.0, min(1.0, frac)))
    pygame.draw.rect(pantalla, color, llena)
    pygame.draw.rect(pantalla, GRIS, rect, 1)


def dibujar_generador(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    solar = estado.get("tipo") == "solar"
    ok = estado.get("disponible", True)
    pygame.draw.circle(pantalla, (AMARILLO if solar else CELESTE) if ok else (70, 74, 82), c, 15)
    pygame.draw.circle(pantalla, BLANCO, c, 15, 2)
    if not ok:
        pygame.draw.line(pantalla, ROJO, (c[0] - 11, c[1] - 11), (c[0] + 11, c[1] + 11), 3)
        pygame.draw.line(pantalla, ROJO, (c[0] - 11, c[1] + 11), (c[0] + 11, c[1] - 11), 3)
    texto(pantalla, fuente, "S" if solar else "E", c, (20, 24, 30), centrado=True)
    texto(pantalla, fuente, f"{estado['nombre']}", (c[0], c[1] + 26), BLANCO, centrado=True)
    texto(pantalla, fuente, f"{estado.get('produccion_kw', 0.0):.0f} kW", (c[0], c[1] + 40), AMARILLO if ok else ROJO,
          centrado=True)


def dibujar_bateria(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    r = pygame.Rect(0, 0, 40, 26)
    r.center = c
    modo = estado.get("modo", "mantener")
    borde = {"vender": VERDE, "comprar": AZUL}.get(modo, GRIS)
    pygame.draw.rect(pantalla, (28, 34, 44), r)
    soc = estado.get("soc", 0.0)
    _barra(pantalla, pygame.Rect(r.x + 3, r.y + 15, r.width - 6, 8), soc, _mezclar(ROJO, VERDE, soc))
    pygame.draw.rect(pantalla, borde, r, 2)
    texto(pantalla, fuente, f"{soc * 100:.0f}%", (c[0], c[1] - 4), BLANCO, centrado=True)
    texto(pantalla, fuente, estado["nombre"], (c[0], c[1] + 28), BLANCO, centrado=True)
    if modo != "mantener":
        texto(pantalla, fuente, modo, (c[0], c[1] + 42), borde, centrado=True)


def dibujar_estacion(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    r = pygame.Rect(0, 0, 34, 34)
    r.center = c
    pygame.draw.rect(pantalla, (40, 70, 60), r)
    pygame.draw.rect(pantalla, VERDE, r, 2)
    texto(pantalla, fuente, f"{estado.get('cargando', 0)}+{estado.get('cola', 0)}", c, BLANCO, centrado=True)
    texto(pantalla, fuente, estado["nombre"], (c[0], c[1] + 28), BLANCO, centrado=True)
    texto(pantalla, fuente, f"stock {estado.get('stock_kwh', 0.0):.0f}", (c[0], c[1] + 42), (150, 210, 180),
          centrado=True)


def dibujar_ciudad(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    r = pygame.Rect(0, 0, 54, 32)
    r.center = c
    pygame.draw.rect(pantalla, (50, 56, 78), r)
    pygame.draw.rect(pantalla, AZUL, r, 2)
    texto(pantalla, fuente, f"{estado.get('carga_kw', 0.0):.0f} kW", c, BLANCO, centrado=True)
    texto(pantalla, fuente, estado["nombre"], (c[0], c[1] + 28), BLANCO, centrado=True)


def dibujar_flota(pantalla, fuente, c: Tuple[int, int], estado: Mapping[str, Any]) -> None:
    pts = [(c[0], c[1] - 17), (c[0] - 17, c[1] + 13), (c[0] + 17, c[1] + 13)]
    pygame.draw.polygon(pantalla, (95, 70, 120), pts)
    pygame.draw.polygon(pantalla, (200, 160, 235), pts, 2)
    veh = estado.get("vehiculos", {})
    libres = veh.get("libre", 0)
    texto(pantalla, fuente, str(sum(veh.values()) - libres), (c[0], c[1] + 3), BLANCO, centrado=True)
    texto(pantalla, fuente, estado["nombre"], (c[0], c[1] + 28), BLANCO, centrado=True)
    pie = f"ok {estado.get('atendidos', 0)}  perd {estado.get('perdidos', 0)}"
    if estado.get("creencias"):
        pie += f"  H {estado.get('entropia_media', 0.0):.2f}"     # incertidumbre de la creencia (E3)
    texto(pantalla, fuente, pie, (c[0], c[1] + 42), (200, 160, 235), centrado=True)


def dibujar_nodos(pantalla, fuente, vista: Vista, red: Mapping[str, Any],
                  agentes: Sequence[Mapping[str, Any]]) -> Dict[str, Tuple[int, int]]:
    """Dibuja cada nodo según su tipo y devuelve nombre → posición en pantalla (para los rayos)."""
    posiciones: Dict[str, Tuple[int, int]] = {}
    por_nombre = {a["nombre"]: a for a in agentes}
    for nodo in red["nodos"]:
        nombre, tipo = nodo["nombre"], nodo["tipo"]
        c = vista.a_pantalla((nodo["x"], nodo["y"]))
        posiciones[nombre] = c
        est = por_nombre.get(nombre, {"nombre": nombre})
        if tipo == "externa":
            pygame.draw.circle(pantalla, (60, 66, 80), c, 18)
            pygame.draw.circle(pantalla, BLANCO, c, 18, 2)
            texto(pantalla, fuente, "RED", c, BLANCO, centrado=True)
            texto(pantalla, fuente, "externa", (c[0], c[1] + 28), GRIS, centrado=True)
        elif tipo == "barra":
            pygame.draw.circle(pantalla, GRIS, c, 6)
        elif tipo == "generador":
            dibujar_generador(pantalla, fuente, c, est)
        elif tipo == "bateria":
            dibujar_bateria(pantalla, fuente, c, est)
        elif tipo == "estacion":
            dibujar_estacion(pantalla, fuente, c, est)
        elif tipo == "ciudad":
            dibujar_ciudad(pantalla, fuente, c, est)
    for ag in agentes:                            # las flotas no están en la red: tienen su propia posición
        if ag.get("rol") == "flota":
            c = vista.a_pantalla((ag["x"], ag["y"]))
            posiciones[ag["nombre"]] = c
            dibujar_flota(pantalla, fuente, c, ag)
    return posiciones


def dibujar_leyenda(pantalla: pygame.Surface, fuente: pygame.font.Font, pos: Tuple[int, int]) -> None:
    """Qué es cada tipo de línea del mapa (la red eléctrica vs. los mensajes)."""
    x, y = pos
    pygame.draw.line(pantalla, AMARILLO, (x, y + 7), (x + 26, y + 7), 5)
    texto(pantalla, fuente, "red eléctrica (color = % de uso: gris < 70 %, amarillo, rojo = al límite)", (x + 34, y), GRIS)
    pygame.draw.line(pantalla, AZUL, (x, y + 25), (x + 26, y + 25), 1)
    pygame.draw.circle(pantalla, AZUL, (x + 13, y + 25), 4)
    texto(pantalla, fuente, "mensaje entre agentes (pasa el ratón sobre la bolita)", (x + 34, y + 18), GRIS)


# --- rayos de radio --------------------------------------------------------------------------------------
def clave_mensaje(m: Mapping[str, Any]) -> Tuple[Any, ...]:
    """Identidad de un mensaje entre instantáneas (cada instantánea trae dicts nuevos)."""
    return (m["de"], m["para"], m["tipo"], m["conversacion"], m["t_envio"])


def dibujar_rayos(pantalla: pygame.Surface, posiciones: Mapping[str, Tuple[int, int]],
                  mensajes: Sequence[Mapping[str, Any]], ocultos: Iterable[str] = ("REFUSE",),
                  resaltado: Optional[Tuple[Any, ...]] = None) -> List[Tuple[Tuple[int, int], Mapping[str, Any]]]:
    """Cada mensaje es un rayo del emisor al receptor con un punto que viaja según su `progreso` (0 → 1).

    Devuelve [(posición de la bolita, mensaje)] de lo dibujado, para poder inspeccionarlo con el ratón. Se omiten
    los que no tienen posición (p. ej. copias al Monitor). `resaltado` (una `clave_mensaje`) dibuja un aro.
    """
    ocultos = set(ocultos)
    puntos: List[Tuple[Tuple[int, int], Mapping[str, Any]]] = []
    for m in mensajes:
        if m["tipo"] in ocultos:
            continue
        a, c = posiciones.get(m["de"]), posiciones.get(m["para"])
        if a is None or c is None or a == c:
            continue
        color = tuple(m["color"])
        t = m["progreso"]
        pygame.draw.line(pantalla, _mezclar(FONDO, color, 0.25 + 0.55 * (1.0 - t)), a, c, 1)
        p = (int(a[0] + (c[0] - a[0]) * t), int(a[1] + (c[1] - a[1]) * t))
        pygame.draw.circle(pantalla, color, p, 4)
        if resaltado is not None and clave_mensaje(m) == resaltado:
            pygame.draw.circle(pantalla, BLANCO, p, 9, 2)
        puntos.append((p, m))
    return puntos
