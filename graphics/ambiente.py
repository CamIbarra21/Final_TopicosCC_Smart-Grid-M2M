"""
Ambiente del mapa: cielo según la hora, sol o luna, estrellas y nubes. Solo lee la instantánea
(`tiempo.hora`, `entorno.irradiancia_wm2`, `entorno.nubosidad`, `entorno.nubes`); no toca la simulación.

El cielo se mantiene oscuro a toda hora para que los textos claros del mapa sigan legibles: solo cambia el tono.
"""
from __future__ import annotations

import math
from typing import Any, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pygame

Color = Tuple[int, int, int]

# (hora, color arriba, color abajo): el degradado se interpola entre estas claves
CLAVES_CIELO: List[Tuple[float, Color, Color]] = [
    (0.0, (8, 11, 22), (16, 20, 32)),
    (5.0, (10, 13, 26), (20, 22, 36)),
    (6.5, (44, 34, 62), (78, 52, 58)),      # amanecer
    (8.5, (22, 44, 72), (30, 52, 72)),
    (12.0, (24, 50, 82), (34, 60, 82)),     # mediodía
    (16.5, (22, 44, 72), (32, 52, 70)),
    (18.3, (52, 34, 60), (88, 52, 48)),     # atardecer
    (19.8, (14, 16, 32), (24, 24, 40)),
    (24.0, (8, 11, 22), (16, 20, 32)),
]
SALIDA_SOL, PUESTA_SOL = 6.0, 18.5
N_ESTRELLAS = 90


def _mezclar(a: Color, b: Color, t: float) -> Color:
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def colores_cielo(hora: float) -> Tuple[Color, Color]:
    """Colores (arriba, abajo) del degradado para una hora decimal 0–24."""
    hora = hora % 24.0
    for (h0, a0, b0), (h1, a1, b1) in zip(CLAVES_CIELO, CLAVES_CIELO[1:]):
        if h0 <= hora <= h1:
            t = (hora - h0) / (h1 - h0)
            return _mezclar(a0, a1, t), _mezclar(b0, b1, t)
    return CLAVES_CIELO[0][1], CLAVES_CIELO[0][2]


def factor_noche(hora: float) -> float:
    """1 = noche cerrada, 0 = pleno día; transición suave de una hora en el amanecer y el atardecer."""
    hora = hora % 24.0
    if SALIDA_SOL + 1.0 <= hora <= PUESTA_SOL - 1.0:
        return 0.0
    if hora < SALIDA_SOL - 0.5 or hora > PUESTA_SOL + 0.5:
        return 1.0
    if hora < 12.0:
        return 1.0 - (hora - (SALIDA_SOL - 0.5)) / 1.5
    return (hora - (PUESTA_SOL - 1.0)) / 1.5


class Cielo:
    """Fondo del mapa. Guarda en caché el degradado (solo se recalcula si cambia el color) y las estrellas."""

    def __init__(self, rect: pygame.Rect) -> None:
        self.rect = rect
        self._clave: Optional[Tuple[Color, Color]] = None
        self._fondo: Optional[pygame.Surface] = None
        # posiciones fijas de las estrellas: aleatoriedad solo visual, con su propio generador
        rng = np.random.default_rng(7)
        self.estrellas = [(int(rect.x + rng.uniform(0, rect.width)), int(rect.y + rng.uniform(0, rect.height * 0.75)),
                           float(rng.uniform(0.3, 1.0)), float(rng.uniform(0, 2 * math.pi))) for _ in range(N_ESTRELLAS)]

    def _degradado(self, arriba: Color, abajo: Color) -> pygame.Surface:
        if self._clave != (arriba, abajo) or self._fondo is None:
            sup = pygame.Surface(self.rect.size)
            h = self.rect.height
            for y in range(0, h, 2):
                pygame.draw.rect(sup, _mezclar(arriba, abajo, y / max(h - 1, 1)), (0, y, self.rect.width, 2))
            self._clave, self._fondo = (arriba, abajo), sup
        return self._fondo

    def dibujar(self, pantalla: pygame.Surface, hora: float, irradiancia: float, nubosidad: str,
                t_real: float = 0.0) -> None:
        arriba, abajo = colores_cielo(hora)
        pantalla.blit(self._degradado(arriba, abajo), self.rect.topleft)
        noche = factor_noche(hora)
        if noche > 0.05:
            self._dibujar_estrellas(pantalla, noche, t_real)
        self._dibujar_astro(pantalla, hora, irradiancia, nubosidad, noche)

    def _dibujar_estrellas(self, pantalla: pygame.Surface, noche: float, t_real: float) -> None:
        for x, y, brillo, fase in self.estrellas:
            titila = 0.75 + 0.25 * math.sin(t_real * 2.0 + fase)
            v = int(200 * brillo * noche * titila)
            pantalla.set_at((x, y), (v, v, min(255, v + 25)))
            if brillo > 0.85:
                pantalla.set_at((x + 1, y), (v // 2, v // 2, v // 2 + 10))

    def posicion_astro(self, hora: float) -> Tuple[int, int, bool]:
        """(x, y, es_sol): el sol recorre un arco de este a oeste entre la salida y la puesta; la luna, el de la noche."""
        hora = hora % 24.0
        es_sol = SALIDA_SOL <= hora <= PUESTA_SOL
        if es_sol:
            t = (hora - SALIDA_SOL) / (PUESTA_SOL - SALIDA_SOL)
        else:
            duracion = 24.0 - (PUESTA_SOL - SALIDA_SOL)
            t = ((hora - PUESTA_SOL) % 24.0) / duracion
        r = self.rect
        # arco en la mitad derecha y alto: no tapa la torre de la red externa ni la leyenda
        x = r.x + r.width * 0.5 + t * (r.width * 0.5 - 50)
        y = r.y + r.height * 0.22 - math.sin(t * math.pi) * r.height * 0.15
        return int(x), int(y), es_sol

    def _dibujar_astro(self, pantalla: pygame.Surface, hora: float, irradiancia: float, nubosidad: str,
                       noche: float) -> None:
        x, y, es_sol = self.posicion_astro(hora)
        if es_sol:
            # el halo crece con la irradiancia real y se apaga con el cielo cubierto
            velo = {"despejado": 1.0, "parcial": 0.7, "nublado": 0.4}.get(nubosidad, 1.0)
            fuerza = max(0.25, min(1.0, irradiancia / 900.0)) * velo
            halo = pygame.Surface((140, 140), pygame.SRCALPHA)
            for r, a in ((68, 18), (50, 30), (34, 50)):
                pygame.draw.circle(halo, (255, 210, 110, int(a * fuerza)), (70, 70), r)
            pantalla.blit(halo, (x - 70, y - 70))
            pygame.draw.circle(pantalla, _mezclar((235, 140, 70), (255, 228, 140), 1.0 - noche), (x, y), 20)
        else:
            pygame.draw.circle(pantalla, (215, 222, 235), (x, y), 15)
            pygame.draw.circle(pantalla, colores_cielo(hora)[0], (x + 7, y - 4), 13)   # creciente


def dibujar_nubes(pantalla: pygame.Surface, vista: Any, nubes: Sequence[Mapping[str, float]], hora: float) -> None:
    """Nubes del entorno como cúmulos de varios círculos (centro, radio y opacidad reales de `entorno.nubes`)."""
    noche = factor_noche(hora)
    base = _mezclar((175, 185, 205), (80, 88, 108), noche)
    for n in nubes:
        r = max(6, int(n["radio"] * vista.escala))
        capa = pygame.Surface((4 * r, 3 * r), pygame.SRCALPHA)
        alfa = int(85 * n["opacidad"])
        cx, cy = 2 * r, int(1.6 * r)
        partes = [(0, 0, 1.0), (-0.75, 0.25, 0.7), (0.75, 0.25, 0.72), (-0.35, -0.35, 0.65), (0.4, -0.3, 0.6)]
        for dx, dy, f in partes:
            pygame.draw.circle(capa, (*base, alfa), (cx + int(dx * r), cy + int(dy * r)), int(r * f))
        px, py = vista.a_pantalla((n["x"], n["y"]))
        pantalla.blit(capa, (px - cx, py - cy))
