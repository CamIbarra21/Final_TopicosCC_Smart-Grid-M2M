"""
Generadores aleatorios reproducibles.

Regla del proyecto: toda la aleatoriedad pasa por `numpy.random.default_rng` con semilla
configurable; nunca `random` global. Cada componente (agente, clima, movilidad...) recibe su
PROPIO flujo, derivado de (semilla global, nombre). Así agregar un agente o un módulo no altera
los números aleatorios de los demás (los experimentos siguen siendo comparables).
"""
from __future__ import annotations

import zlib

import numpy as np


def rng_para(semilla: int, nombre: str) -> np.random.Generator:
    """Flujo independiente y estable para `nombre`.

    Se usa crc32 y no `hash()`, porque este último cambia entre ejecuciones de Python.
    """
    ss = np.random.SeedSequence([int(semilla), zlib.crc32(nombre.encode("utf-8"))])
    return np.random.default_rng(ss)
