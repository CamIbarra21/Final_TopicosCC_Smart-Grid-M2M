"""
Sensor de congestión de una estación: nivel real {libre, media, saturada} -> lectura {corta, media, larga}.

La matriz de observación O[s, z] = P(lectura z | estado real s) es la MISMA que usa la estación para generar su reporte
ruidoso y la flota para actualizar su creencia (la flota conoce el modelo del sensor, no el estado de la estación).
"""
from __future__ import annotations

import numpy as np

NIVELES_CONGESTION = ("libre", "media", "saturada")
LECTURAS = ("corta", "media", "larga")


def matriz_observacion(sigma: float) -> np.ndarray:
    """O[s, z]: acierta con prob. 1−σ; el error σ se reparte entre las otras lecturas, más a las vecinas (peso 1)
    que a la opuesta (peso 0,2): confundir "libre" con "saturada" es menos probable que con "media"."""
    if not 0.0 <= sigma <= 1.0:
        raise ValueError(f"sigma debe estar en [0, 1], se recibió {sigma}")
    n = len(NIVELES_CONGESTION)
    O = np.zeros((n, n))
    for s in range(n):
        pesos = np.array([0.0 if z == s else (1.0 if abs(z - s) == 1 else 0.2) for z in range(n)])
        O[s] = sigma * pesos / pesos.sum()
        O[s, s] = 1.0 - sigma
    return O
