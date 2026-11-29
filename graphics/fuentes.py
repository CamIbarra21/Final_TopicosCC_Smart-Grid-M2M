"""
Tipografía del visor: una fuente del sistema con buen suavizado (Segoe UI en Windows, DejaVu Sans en Linux,
Helvetica/Arial en macOS) y, si no hay ninguna, la fuente por defecto de PyGame como respaldo.

`pygame.font.match_font` a veces elige variantes finas ("Light") en Windows, por eso se buscan primero los
archivos exactos de la variante normal y negrita.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import pygame

_WIN = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
# (normal, negrita) por sistema, en orden de preferencia
CANDIDATOS = [
    (_WIN / "segoeui.ttf", _WIN / "segoeuib.ttf"),
    (_WIN / "arial.ttf", _WIN / "arialbd.ttf"),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
    (Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf")),
    (Path("/System/Library/Fonts/Supplemental/Arial.ttf"), Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")),
]
# La fuente por defecto de PyGame es más chica a igual tamaño nominal: estos tamaños vienen de ella
# y se convierten para que el texto ocupe lo mismo y no se desarme el HUD.
FACTOR_SISTEMA = 0.67


@lru_cache(maxsize=None)
def _archivo(negrita: bool) -> Optional[str]:
    for normal, fuerte in CANDIDATOS:
        ruta = fuerte if negrita else normal
        if ruta.is_file():
            return str(ruta)
    return None


def fuente(tamano: int, negrita: bool = False) -> pygame.font.Font:
    """Fuente del sistema con un tamaño equivalente al de `pygame.font.Font(None, tamano)`."""
    ruta = _archivo(negrita)
    if ruta is not None:
        try:
            return pygame.font.Font(ruta, max(8, round(tamano * FACTOR_SISTEMA)))
        except (OSError, pygame.error):
            pass
    f = pygame.font.Font(None, tamano)
    f.set_bold(negrita)
    return f


def disponibles() -> List[str]:
    """Rutas encontradas (para diagnóstico)."""
    return [r for r in (_archivo(False), _archivo(True)) if r]
