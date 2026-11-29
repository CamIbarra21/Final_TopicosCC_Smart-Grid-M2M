"""
MDP de la batería (E2): S = (nivel de SoC, nivel de precio, franja), A = {mantener, cargar, descargar}.

- SoC: `niveles_soc` niveles equiespaciados (11 → 0, 10, …, 100 %). Cargar o descargar mueve UN nivel, que equivale a
  una cantidad fija de energía (capacidad/(niveles−1) kWh almacenados, 25 kWh con 250 kWh y 11 niveles).
- Precio: {bajo, medio, alto} ↔ {valle, normal, pico} de la tarifa externa. Es una cadena de Markov NO estacionaria
  (depende de la franja): el nivel siguiente es el que fija la tarifa con probabilidad `prob_tarifa` y se desvía a los
  niveles vecinos con el resto (eventos de tarifa, clima…). La nubosidad NO está en S: solo afectaría al precio, que ya está.
- Franja: avanza +1 módulo (24 h / dt). El MDP es cíclico de horizonte infinito.
- La batería es *price taker*: ignora que sus ofertas mueven el precio de la subasta (limitación declarada en decisiones.md).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy import sparse

from decision.mdp import MDP, Solucion, policy_iteration, value_iteration
from env._cfg import numero, validar_claves
from env.tarifas import NIVELES, ConfigTarifas, Tarifas
from policies.base import DecisionBateria, ObsBateria

ACCIONES = ("mantener", "cargar", "descargar")
MANTENER, CARGAR, DESCARGAR = 0, 1, 2
N_PRECIOS = len(NIVELES)          # 0 = bajo/valle, 1 = medio/normal, 2 = alto/pico


@dataclass(frozen=True)
class ConfigMDPBateria:
    gamma: float
    tolerancia: float
    metodo: str                  # "value_iteration" | "policy_iteration"
    niveles_soc: int
    prob_tarifa: float           # prob. de que el nivel siguiente sea el que fija la tarifa
    costo_degradacion: float     # S por kWh ciclado (desgaste de la batería)
    precios_mercado: Tuple[float, float, float]   # S/kWh a los que se transa de verdad por nivel (bajo, medio, alto)

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigMDPBateria":
        validar_claves(d, ["gamma", "tolerancia", "metodo", "niveles_soc", "prob_tarifa", "costo_degradacion",
                           "precios_mercado"], [], "politica_mdp")
        metodo = d["metodo"]
        if metodo not in ("value_iteration", "policy_iteration"):
            raise ValueError(f"[politica_mdp] metodo desconocido {metodo!r}")
        niveles = int(numero(d["niveles_soc"], "niveles_soc", minimo=3))
        return cls(numero(d["gamma"], "gamma", minimo=0.0, maximo=0.999999),
                   numero(d["tolerancia"], "tolerancia", minimo=0.0, estricto=True), metodo, niveles,
                   numero(d["prob_tarifa"], "prob_tarifa", minimo=0.0, maximo=1.0),
                   numero(d["costo_degradacion"], "costo_degradacion", minimo=0.0),
                   _precios_mercado(d["precios_mercado"]))

    def con_gamma(self, gamma: float) -> "ConfigMDPBateria":
        return ConfigMDPBateria(numero(gamma, "gamma", minimo=0.0, maximo=0.999999), self.tolerancia, self.metodo,
                                self.niveles_soc, self.prob_tarifa, self.costo_degradacion, self.precios_mercado)


@dataclass(frozen=True)
class ParamsBateria:
    """Lo físico de la batería que entra al MDP."""
    capacidad_kwh: float
    potencia_kw: float
    eficiencia: float
    soc_min: float
    soc_max: float
    dt_h: float


@dataclass(frozen=True)
class ModeloBateria:
    mdp: MDP
    params: ParamsBateria
    cfg: ConfigMDPBateria
    n_franjas: int
    delta_kwh: float                  # energía almacenada por nivel de SoC
    precios_tarifa: Tuple[float, ...]  # S/kWh de la tarifa externa en cada nivel (para discretizar lo observado)
    nivel_min: int
    nivel_max: int

    def indice(self, soc_i: int, precio: int, franja: int) -> int:
        return (soc_i * N_PRECIOS + precio) * self.n_franjas + franja


def _nivel_programado(tarifas: ConfigTarifas, franja: int, dt_h: float) -> int:
    return NIVELES.index(Tarifas(tarifas).nivel(franja * dt_h))


def _fila_precio(programado: int, prob_tarifa: float) -> np.ndarray:
    """Distribución del nivel de precio siguiente: la tarifa con prob_tarifa, el resto a los niveles vecinos."""
    p = np.zeros(N_PRECIOS)
    p[programado] = prob_tarifa
    vecinos = [n for n in (programado - 1, programado + 1) if 0 <= n < N_PRECIOS]
    for n in vecinos:
        p[n] += (1.0 - prob_tarifa) / len(vecinos)
    return p


def _precios_mercado(d: Any) -> Tuple[float, float, float]:
    validar_claves(d, NIVELES, [], "politica_mdp.precios_mercado")
    return tuple(numero(d[n], f"precios_mercado.{n}", minimo=0.0, estricto=True) for n in NIVELES)  # type: ignore[return-value]


def construir_mdp_bateria(params: ParamsBateria, tarifas: ConfigTarifas, cfg: ConfigMDPBateria) -> ModeloBateria:
    n_soc, F = cfg.niveles_soc, int(round(24.0 / params.dt_h))
    delta = params.capacidad_kwh / (n_soc - 1)
    if delta / params.eficiencia > params.potencia_kw * params.dt_h * (1 + 1e-9):
        raise ValueError("un nivel de SoC excede lo que la potencia permite mover en un paso: "
                         "suba `niveles_soc` o la potencia de la batería")
    precios_tarifa = tuple(tarifas.precio_compra[n] for n in NIVELES)
    nivel_min = int(np.ceil(params.soc_min * (n_soc - 1) - 1e-9))
    nivel_max = int(np.floor(params.soc_max * (n_soc - 1) + 1e-9))
    S = n_soc * N_PRECIOS * F
    # Distribución del precio siguiente según la franja siguiente (F×3).
    prog = [_nivel_programado(tarifas, f, params.dt_h) for f in range(F)]
    dist = np.array([_fila_precio(prog[f], cfg.prob_tarifa) for f in range(F)])

    soc_i, precio, franja = np.unravel_index(np.arange(S), (n_soc, N_PRECIOS, F))
    valid = np.ones((S, 3), dtype=bool)
    valid[:, CARGAR] = soc_i + 1 <= nivel_max
    valid[:, DESCARGAR] = soc_i - 1 >= nivel_min

    R = np.zeros((S, 3))
    # Precio al que SE TRANSA la energía en cada nivel (calibrado con el historial de E1, ver decision/calibracion.py).
    # Es uno solo para comprar y vender: ciclar carga→descarga en el mismo nivel pierde dinero (eficiencia² y
    # degradación), y el único arbitraje rentable es entre niveles (barato → caro).
    p_energia = np.array(cfg.precios_mercado)[precio]
    R[:, CARGAR] = -(delta / params.eficiencia) * p_energia - cfg.costo_degradacion * delta
    R[:, DESCARGAR] = delta * params.eficiencia * p_energia - cfg.costo_degradacion * delta

    T: List[sparse.csr_matrix] = []
    f2 = (franja + 1) % F
    for a, paso in ((MANTENER, 0), (CARGAR, 1), (DESCARGAR, -1)):
        soc2 = np.where(valid[:, a], soc_i + paso, soc_i)          # acción inválida: se queda (nunca se elige)
        filas, cols, vals = [], [], []
        for lvl in range(N_PRECIOS):
            pr = dist[f2, lvl]
            idx = np.nonzero(pr > 0)[0]
            filas.append(idx)
            cols.append((soc2[idx] * N_PRECIOS + lvl) * F + f2[idx])
            vals.append(pr[idx])
        T.append(sparse.csr_matrix((np.concatenate(vals), (np.concatenate(filas), np.concatenate(cols))), shape=(S, S)))
    return ModeloBateria(MDP(tuple(T), R, cfg.gamma, valid), params, cfg, F, delta, precios_tarifa, nivel_min, nivel_max)


def resolver(modelo: ModeloBateria) -> Solucion:
    if modelo.cfg.metodo == "value_iteration":
        return value_iteration(modelo.mdp, modelo.cfg.tolerancia)
    return policy_iteration(modelo.mdp)


class PoliticaBateriaMDP:
    """E2: la batería sigue la política óptima del MDP. La subasta es la misma que en E1; solo cambia `decidir`."""

    def __init__(self, cfg: ConfigMDPBateria, tarifas: ConfigTarifas) -> None:
        self.cfg, self.tarifas = cfg, tarifas
        self._cache: Dict[ParamsBateria, Tuple[ModeloBateria, Solucion]] = {}   # una solución por tipo de batería

    def solucion(self, o: ObsBateria) -> Tuple[ModeloBateria, Solucion]:
        p = ParamsBateria(o.capacidad_kwh, o.potencia_kw, o.eficiencia, o.soc_min, o.soc_max, o.dt_h)
        if p not in self._cache:
            modelo = construir_mdp_bateria(p, self.tarifas, self.cfg)
            self._cache[p] = (modelo, resolver(modelo))
        return self._cache[p]

    def estado(self, modelo: ModeloBateria, o: ObsBateria) -> int:
        """Discretiza lo observado: SoC al nivel más cercano, precio al nivel de tarifa más cercano."""
        soc_i = int(round(o.soc * (modelo.cfg.niveles_soc - 1)))
        precio = int(np.argmin([abs(o.tarifa_compra - p) for p in modelo.precios_tarifa]))
        return modelo.indice(soc_i, precio, o.franja % modelo.n_franjas)

    def decidir(self, o: ObsBateria) -> DecisionBateria:
        modelo, sol = self.solucion(o)
        s = self.estado(modelo, o)
        a = int(sol.politica[s])
        mdp, cfg, d, eta = modelo.mdp, modelo.cfg, modelo.delta_kwh, o.eficiencia
        tope = o.potencia_kw * o.dt_h
        # G(a) = γ·E[V(s')] = Q − R: el valor FUTURO de cada acción; sirve para el costo de oportunidad.
        G = sol.Q[s] - mdp.R[s]
        q = tuple(float(x) for x in sol.Q[s])          # (mantener, cargar, descargar), solo para mostrar
        if a == CARGAR:
            kwh = min(d / eta, (o.soc_max - o.soc) * o.capacidad_kwh / eta, tope)
            # Precio máximo: el que deja a cargar tan bien como a mantener (Q(cargar) = Q(mantener)).
            p_max = (G[CARGAR] - G[MANTENER] - cfg.costo_degradacion * d) / (d / eta)
            p_max = min(p_max, o.tarifa_compra)
            if kwh > 1e-9 and p_max > 0:
                return DecisionBateria("comprar", kwh, p_max, q)
        elif a == DESCARGAR:
            kwh = min(d * eta, (o.soc - o.soc_min) * o.capacidad_kwh * eta, tope)
            # Precio mínimo = costo de oportunidad de la energía: lo que se pierde de valor futuro al soltarla.
            p_min = (G[MANTENER] - G[DESCARGAR] + cfg.costo_degradacion * d) / (d * eta)
            if kwh > 1e-9:
                return DecisionBateria("vender", kwh, max(p_min, o.precio_venta_red), q)   # nunca bajo lo que paga la red
        return DecisionBateria("mantener", valores=q)
