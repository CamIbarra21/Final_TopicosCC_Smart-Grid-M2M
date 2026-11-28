"""
Demanda de movilidad: llegadas de vehículos eléctricos que necesitan cargar.

Las llegadas por paso siguen una distribución de POISSON: eventos independientes y raros en un
intervalo corto. La tasa λ(hora) no es constante: tiene picos de tráfico (7–9 h y 18–20 h),
modelados como una base más campanas gaussianas (proceso de Poisson no homogéneo).

    λ_hora(h) = λ_base · (1 + Σ_k  A_k · exp(−½ (Δ(h, μ_k) / σ_k)²))      [VE por hora y zona]
    N_paso ~ Poisson(λ_hora(h) · mult · minutos_por_paso / 60)

El multiplicador `mult` lo mueve el evento `pico_trafico`. El SoC con el que llega cada VE se
sortea de una Beta(a, b): vive en (0, 1) y con a < b queda sesgado a niveles bajos (llegan a cargar).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Tuple, Union

import numpy as np

from env._cfg import numero, validar_claves


@dataclass(frozen=True)
class PicoTrafico:
    hora: float
    ancho: float      # desviación estándar de la campana, en horas
    amplitud: float   # incremento relativo sobre la base en el centro del pico


@dataclass(frozen=True)
class ConfigMovilidad:
    zonas: Tuple[str, ...]
    lambda_base_por_hora: float
    picos: Tuple[PicoTrafico, ...]
    soc_a: float
    soc_b: float

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigMovilidad":
        validar_claves(d, ["zonas", "lambda_base_por_hora", "picos", "soc_beta"], [], "movilidad")
        zonas = tuple(str(z) for z in d["zonas"])
        if not zonas or len(set(zonas)) != len(zonas):
            raise ValueError("[movilidad] 'zonas' debe tener nombres únicos y no estar vacío")
        picos = []
        for p in d["picos"]:
            validar_claves(p, ["hora", "ancho", "amplitud"], [], "movilidad.picos")
            picos.append(PicoTrafico(numero(p["hora"], "pico.hora", minimo=0.0, maximo=24.0),
                                     numero(p["ancho"], "pico.ancho", minimo=0.0, estricto=True),
                                     numero(p["amplitud"], "pico.amplitud", minimo=0.0)))
        beta = validar_claves(d["soc_beta"], ["a", "b"], [], "movilidad.soc_beta")
        return cls(zonas=zonas,
                   lambda_base_por_hora=numero(d["lambda_base_por_hora"], "lambda_base_por_hora", minimo=0.0),
                   picos=tuple(picos),
                   soc_a=numero(beta["a"], "soc_beta.a", minimo=0.0, estricto=True),
                   soc_b=numero(beta["b"], "soc_beta.b", minimo=0.0, estricto=True))


class Movilidad:
    def __init__(self, cfg: ConfigMovilidad, rng: np.random.Generator, minutos_por_paso: int) -> None:
        self.cfg = cfg
        self.rng = rng
        self.minutos_por_paso = minutos_por_paso

    def lambda_hora(self, hora: float) -> float:
        """Tasa de llegadas por zona (VE/hora) a la `hora` del día, sin multiplicadores de eventos."""
        extra = 0.0
        for p in self.cfg.picos:
            d = abs(hora - p.hora)
            d = min(d, 24.0 - d)  # distancia circular: las 23 h están cerca de las 0 h
            extra += p.amplitud * math.exp(-0.5 * (d / p.ancho) ** 2)
        return self.cfg.lambda_base_por_hora * (1.0 + extra)

    def lambda_paso(self, hora: float, mult: float = 1.0) -> float:
        """Media de la Poisson en un paso: λ_hora · mult · (minutos_por_paso / 60)."""
        return self.lambda_hora(hora) * mult * self.minutos_por_paso / 60.0

    def muestrear_llegadas(self, hora: float, mult: Union[float, Mapping[str, float]] = 1.0) -> Dict[str, int]:
        """N ~ Poisson(λ_paso) por zona. `mult` puede ser un número o un dict zona -> multiplicador."""
        llegadas: Dict[str, int] = {}
        for z in self.cfg.zonas:  # orden fijo: reproducibilidad
            m = mult.get(z, 1.0) if isinstance(mult, Mapping) else mult
            llegadas[z] = int(self.rng.poisson(self.lambda_paso(hora, m)))
        return llegadas

    def soc_inicial(self, n: int) -> List[float]:
        """SoC (fracción 0..1) con el que llegan `n` VE: Beta(a, b)."""
        return [float(x) for x in self.rng.beta(self.cfg.soc_a, self.cfg.soc_b, size=n)]
