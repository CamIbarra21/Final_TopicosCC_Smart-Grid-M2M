"""
Clima estocástico: irradiancia solar y viento.

Irradiancia(t) = I_max · sol(hora) · factor_nubosidad(estado) · ruido

  * sol(hora): curva diaria determinista (medio seno entre amanecer y ocaso, 0 de noche).
  * estado de nubosidad: CADENA DE MARKOV de 3 estados {despejado, parcial, nublado}. Es la
    propiedad de Markov del curso: el estado de mañana depende solo del de hoy, no de la
    historia, y se describe con una matriz de transición P cuyas filas suman 1.
  * ruido: perturbación multiplicativa gaussiana (turbulencia, aerosoles).

El viento es un proceso AR(1) (autorregresivo): v' = μ + φ(v − μ) + ε, con φ cercano a 1
(el viento cambia lento) y ε gaussiano. La varianza de ε se escala para que la desviación
estacionaria sea `sigma_ms`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Tuple

import numpy as np

from env._cfg import numero, validar_claves


@dataclass(frozen=True)
class ConfigClima:
    irradiancia_max_wm2: float
    hora_amanecer: float
    hora_ocaso: float
    ruido_proceso: float                        # σ relativa del ruido multiplicativo
    nub_estados: Tuple[str, ...]
    nub_factores: Tuple[float, ...]             # atenuación de la irradiancia por estado
    nub_matriz: Tuple[Tuple[float, ...], ...]   # P[i][j] = P(estado j en t+1 | estado i en t)
    nub_inicial: int
    viento_media_ms: float
    viento_phi: float
    viento_sigma_ms: float
    eolica_arranque_ms: float
    eolica_nominal_ms: float
    eolica_corte_ms: float
    solar_ref_wm2: float                        # irradiancia a la que un panel da su potencia pico

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigClima":
        validar_claves(d, ["irradiancia_max_wm2", "hora_amanecer", "hora_ocaso", "ruido_proceso",
                           "nubosidad", "viento", "eolica", "solar"], [], "clima")
        nub = validar_claves(d["nubosidad"], ["estados", "factores", "matriz", "estado_inicial"], [],
                             "clima.nubosidad")
        vie = validar_claves(d["viento"], ["media_ms", "phi", "sigma_ms"], [], "clima.viento")
        eol = validar_claves(d["eolica"], ["v_arranque", "v_nominal", "v_corte"], [], "clima.eolica")
        sol = validar_claves(d["solar"], ["irradiancia_ref_wm2"], [], "clima.solar")

        estados = tuple(str(e) for e in nub["estados"])
        n = len(estados)
        if n < 1:
            raise ValueError("[clima.nubosidad] se necesita al menos un estado")
        factores = tuple(numero(f, "factor de nubosidad", minimo=0.0, maximo=1.0) for f in nub["factores"])
        if len(factores) != n:
            raise ValueError("[clima.nubosidad] 'factores' debe tener un valor por estado")
        matriz = tuple(tuple(numero(x, "P[i][j]", minimo=0.0, maximo=1.0) for x in fila)
                       for fila in nub["matriz"])
        if len(matriz) != n or any(len(f) != n for f in matriz):
            raise ValueError(f"[clima.nubosidad] 'matriz' debe ser {n}x{n}")
        for i, fila in enumerate(matriz):
            if abs(sum(fila) - 1.0) > 1e-9:
                raise ValueError(f"[clima.nubosidad] la fila {i} de la matriz suma {sum(fila)}, debe sumar 1")
        inicial = nub["estado_inicial"]
        if isinstance(inicial, bool) or not isinstance(inicial, int) or not 0 <= inicial < n:
            raise ValueError("[clima.nubosidad] 'estado_inicial' debe ser un índice de estado válido")

        amanecer = numero(d["hora_amanecer"], "hora_amanecer", minimo=0.0, maximo=24.0)
        ocaso = numero(d["hora_ocaso"], "hora_ocaso", minimo=0.0, maximo=24.0)
        if amanecer >= ocaso:
            raise ValueError("hora_amanecer debe ser menor que hora_ocaso")
        phi = numero(vie["phi"], "viento.phi", minimo=0.0)
        if phi >= 1.0:
            raise ValueError("viento.phi debe estar en [0, 1) para que el proceso sea estacionario")
        arr = numero(eol["v_arranque"], "eolica.v_arranque", minimo=0.0)
        nom = numero(eol["v_nominal"], "eolica.v_nominal", minimo=0.0)
        cor = numero(eol["v_corte"], "eolica.v_corte", minimo=0.0)
        if not arr < nom < cor:
            raise ValueError("se exige v_arranque < v_nominal < v_corte")
        return cls(
            irradiancia_max_wm2=numero(d["irradiancia_max_wm2"], "irradiancia_max_wm2", minimo=0.0, estricto=True),
            hora_amanecer=amanecer, hora_ocaso=ocaso,
            ruido_proceso=numero(d["ruido_proceso"], "ruido_proceso", minimo=0.0),
            nub_estados=estados, nub_factores=factores, nub_matriz=matriz, nub_inicial=inicial,
            viento_media_ms=numero(vie["media_ms"], "viento.media_ms", minimo=0.0),
            viento_phi=phi, viento_sigma_ms=numero(vie["sigma_ms"], "viento.sigma_ms", minimo=0.0),
            eolica_arranque_ms=arr, eolica_nominal_ms=nom, eolica_corte_ms=cor,
            solar_ref_wm2=numero(sol["irradiancia_ref_wm2"], "solar.irradiancia_ref_wm2", minimo=0.0, estricto=True),
        )


def distribucion_estacionaria(matriz: np.ndarray) -> np.ndarray:
    """π tal que π P = π (vector propio izquierdo de P con autovalor 1).

    Es la fracción de tiempo que la cadena pasa en cada estado a largo plazo; sirve para validar
    el simulador (las frecuencias empíricas deben converger a π).
    """
    valores, vectores = np.linalg.eig(np.asarray(matriz, dtype=float).T)
    i = int(np.argmin(np.abs(valores - 1.0)))
    pi = np.real(vectores[:, i])
    return pi / pi.sum()


class Clima:
    def __init__(self, cfg: ConfigClima, rng: np.random.Generator) -> None:
        self.cfg = cfg
        self.rng = rng
        self._P = np.array(cfg.nub_matriz)
        self.nubosidad: int = cfg.nub_inicial
        self.viento_ms: float = cfg.viento_media_ms
        self.irradiancia_wm2: float = 0.0  # irradiancia a cielo abierto (sin sombras de nubes-evento)

    def sol(self, hora: float) -> float:
        """Curva solar diaria en [0, 1]: medio seno entre amanecer y ocaso, 0 de noche."""
        c = self.cfg
        if hora <= c.hora_amanecer or hora >= c.hora_ocaso:
            return 0.0
        return math.sin(math.pi * (hora - c.hora_amanecer) / (c.hora_ocaso - c.hora_amanecer))

    @property
    def factor_nubosidad(self) -> float:
        return self.cfg.nub_factores[self.nubosidad]

    @property
    def nombre_nubosidad(self) -> str:
        return self.cfg.nub_estados[self.nubosidad]

    def avanzar(self, hora: float) -> None:
        """Avanza un paso: transición de Markov de la nubosidad, viento AR(1) y ruido."""
        c = self.cfg
        fila = self._P[self.nubosidad]
        self.nubosidad = int(self.rng.choice(len(fila), p=fila))
        ruido_v = c.viento_sigma_ms * math.sqrt(1.0 - c.viento_phi ** 2) * float(self.rng.standard_normal())
        self.viento_ms = max(0.0, c.viento_media_ms + c.viento_phi * (self.viento_ms - c.viento_media_ms) + ruido_v)
        ruido = max(0.0, 1.0 + c.ruido_proceso * float(self.rng.standard_normal()))
        self.irradiancia_wm2 = c.irradiancia_max_wm2 * self.sol(hora) * self.factor_nubosidad * ruido

    # --- curvas de potencia -------------------------------------------------------------
    def potencia_solar_kw(self, irradiancia_wm2: float, kw_pico: float) -> float:
        """Panel: potencia proporcional a la irradiancia (lineal, sin saturar más allá del pico)."""
        return max(0.0, min(1.0, irradiancia_wm2 / self.cfg.solar_ref_wm2)) * kw_pico

    def potencia_eolica_kw(self, viento_ms: float, kw_nominal: float) -> float:
        """Aerogenerador: 0 bajo la velocidad de arranque, cúbica (P ∝ v³) hasta la nominal,
        potencia nominal hasta la velocidad de corte y 0 por encima (protección)."""
        c = self.cfg
        if viento_ms < c.eolica_arranque_ms or viento_ms > c.eolica_corte_ms:
            return 0.0
        if viento_ms >= c.eolica_nominal_ms:
            return kw_nominal
        a3, n3 = c.eolica_arranque_ms ** 3, c.eolica_nominal_ms ** 3
        return kw_nominal * (viento_ms ** 3 - a3) / (n3 - a3)
