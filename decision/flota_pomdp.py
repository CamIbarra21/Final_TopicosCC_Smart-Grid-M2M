"""
POMDP de la flota (E3): elegir a qué estación ir sin ver su congestión real. Solución aproximada con QMDP.

- Estado oculto por estación: congestión c ∈ {libre, media, saturada}. La creencia es FACTORIZADA: una distribución por
  estación (3 números cada una en vez de 3^n_estaciones).
- Observación: lectura ruidosa {corta, media, larga} que la estación reporta por mensaje (`env.lectura.matriz_observacion`).
- Transición T: cadena de Markov de la congestión, no estacionaria: persiste con prob. `persistencia` y en las horas pico
  (las de `movilidad.picos`) tiende más a subir de nivel (`sesgo_pico`). Es un modelo paramétrico; la flota no aprende T.
- MDP subyacente por estación: S = (congestión, franja) + un estado absorbente; A = {ir, esperar}.
      ir      → R(c) = −espera_pasos[c]·costo_espera − prob_abandono[c]·penalizacion_abandono   (y el episodio termina)
      esperar → R = −costo_espera y el sistema evoluciona con T (quizá mañana la cola baje)
  Se resuelve con Value Iteration (`decision.mdp`), que da Q_MDP(s, a) completamente observable.
- QMDP: Q(b, a) = Σ_s b(s)·Q_MDP(s, a). Aproxima el POMDP asumiendo que tras este paso el estado se conocerá, así que
  IGNORA el valor de la información (nunca "consulta para saber más"): el POMDP exacto es PSPACE-completo.
- Decisión: se ordenan las estaciones por Q(b, ir_i) − costo de distancia. Opcionalmente (`descartar_peores`) se descartan las que
  valen menos que esperar; está apagado por defecto porque el modelo no cuenta que esperar también agota la paciencia del VE y,
  medido en simulación, aumentaba los VE perdidos (intentar una estación llena solo cuesta un REFUSE).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy import sparse

from decision import creencia as bayes
from decision.mdp import MDP, value_iteration
from env._cfg import numero, validar_claves
from env.lectura import NIVELES_CONGESTION, matriz_observacion
from env.movilidad import ConfigMovilidad
from policies.base import ObsFlota

N = len(NIVELES_CONGESTION)
IR, ESPERAR = 0, 1


def _tupla(d: Any, nombre: str, maximo: Optional[float] = None) -> Tuple[float, ...]:
    if not isinstance(d, (list, tuple)) or len(d) != N:
        raise ValueError(f"[politica_pomdp] {nombre} debe tener {N} valores (libre, media, saturada)")
    return tuple(numero(v, f"{nombre}[{i}]", minimo=0.0, maximo=maximo) for i, v in enumerate(d))


def _booleano(v: Any, nombre: str) -> bool:
    if not isinstance(v, bool):
        raise ValueError(f"[politica_pomdp] {nombre} debe ser true o false")
    return v


@dataclass(frozen=True)
class ConfigPOMDPFlota:
    gamma: float
    tolerancia: float
    ruido_sensor: float            # σ que la flota ASUME del sensor de cola (puede diferir del real: sensibilidad)
    persistencia: float            # prob. de que la congestión no cambie en un paso
    sesgo_pico: float              # >0: en horas pico la congestión sube con más facilidad
    costo_espera: float            # costo de cada paso de espera del VE
    costo_distancia: float         # costo por cada 100 unidades de distancia en el mapa
    penalizacion_abandono: float
    espera_pasos: Tuple[float, ...]    # pasos de espera esperados al llegar con cada nivel de congestión
    prob_abandono: Tuple[float, ...]   # prob. de abandonar al llegar con cada nivel
    descartar_peores: bool         # True: no intenta estaciones que valen menos que esperar (el VE espera y reintenta)

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigPOMDPFlota":
        validar_claves(d, ["gamma", "tolerancia", "ruido_sensor", "persistencia", "sesgo_pico", "costo_espera",
                           "costo_distancia", "penalizacion_abandono", "espera_pasos", "prob_abandono"],
                       ["descartar_peores"],
                       "politica_pomdp")
        return cls(numero(d["gamma"], "gamma", minimo=0.0, maximo=0.999999),
                   numero(d["tolerancia"], "tolerancia", minimo=0.0, estricto=True),
                   numero(d["ruido_sensor"], "ruido_sensor", minimo=0.0, maximo=1.0),
                   numero(d["persistencia"], "persistencia", minimo=0.0, maximo=1.0),
                   numero(d["sesgo_pico"], "sesgo_pico", minimo=0.0),
                   numero(d["costo_espera"], "costo_espera", minimo=0.0),
                   numero(d["costo_distancia"], "costo_distancia", minimo=0.0),
                   numero(d["penalizacion_abandono"], "penalizacion_abandono", minimo=0.0),
                   _tupla(d["espera_pasos"], "espera_pasos"),
                   _tupla(d["prob_abandono"], "prob_abandono", maximo=1.0),
                   _booleano(d.get("descartar_peores", False), "descartar_peores"))

    def con(self, **cambios: Any) -> "ConfigPOMDPFlota":
        d = {f: getattr(self, f) for f in self.__dataclass_fields__}
        d.update(cambios)
        return ConfigPOMDPFlota.desde_dict(d)


def _peso_pico(hora: float, picos: Any) -> float:
    """0..1: qué tan cerca está `hora` de un pico de tráfico (campana gaussiana circular, como en `Movilidad`)."""
    w = 0.0
    for p in picos:
        d = abs(hora - p.hora)
        d = min(d, 24.0 - d)
        w = max(w, math.exp(-0.5 * (d / p.ancho) ** 2))
    return w


def matriz_transicion(cfg: ConfigPOMDPFlota, peso_pico: float) -> np.ndarray:
    """T[c, c'] de la congestión. Base: se queda con `persistencia`, el resto sube/baja a los vecinos.
    En pico: la prob. de subir se multiplica por (1+sesgo·peso) y la de bajar se divide por lo mismo."""
    f = 1.0 + cfg.sesgo_pico * peso_pico
    mov = 1.0 - cfg.persistencia
    T = np.zeros((N, N))
    for c in range(N):
        reparto = mov / (2.0 if 0 < c < N - 1 else 1.0)
        sube = min(1.0, reparto * f) if c < N - 1 else 0.0
        baja = reparto / f if c > 0 else 0.0
        if sube + baja > 1.0:
            total = sube + baja
            sube, baja = sube / total, baja / total
        if c < N - 1:
            T[c, c + 1] = sube
        if c > 0:
            T[c, c - 1] = baja
        T[c, c] = 1.0 - T[c].sum()
    return T


class ModeloCongestion:
    """T por franja, O del sensor y el MDP subyacente ya resuelto (Q_MDP). Lo comparten todas las flotas."""

    def __init__(self, cfg: ConfigPOMDPFlota, movilidad: ConfigMovilidad, minutos_por_paso: int) -> None:
        self.cfg = cfg
        self.dt_h = minutos_por_paso / 60.0
        self.F = int(round(24.0 / self.dt_h))
        self.O = matriz_observacion(cfg.ruido_sensor)
        # T[f] = transición QUE LLEGA a la franja f (la que se aplica al predecir al inicio de ese paso)
        self.T = [matriz_transicion(cfg, _peso_pico(f * self.dt_h, movilidad.picos)) for f in range(self.F)]
        self.q_ir, self.q_esperar = self._resolver()      # q_ir[c]; q_esperar[c, f]

    def _resolver(self) -> Tuple[np.ndarray, np.ndarray]:
        c, F = self.cfg, self.F
        S = N * F + 1
        absorbente = S - 1
        r_ir = np.array([-c.espera_pasos[i] * c.costo_espera - c.prob_abandono[i] * c.penalizacion_abandono
                         for i in range(N)])
        R = np.zeros((S, 2))
        R[:-1, IR] = np.repeat(r_ir, F)                              # índice de estado s = c·F + f
        R[:-1, ESPERAR] = -c.costo_espera
        filas, cols, vals = [], [], []
        for ci in range(N):
            for f in range(F):
                f2 = (f + 1) % F
                for cj in range(N):
                    p = self.T[f2][ci, cj]
                    if p > 0:
                        filas.append(ci * F + f)
                        cols.append(cj * F + f2)
                        vals.append(p)
        filas.append(absorbente)
        cols.append(absorbente)
        vals.append(1.0)
        T_esperar = sparse.csr_matrix((vals, (filas, cols)), shape=(S, S))
        T_ir = sparse.csr_matrix((np.ones(S), (np.arange(S), np.full(S, absorbente))), shape=(S, S))
        sol = value_iteration(MDP((T_ir, T_esperar), R, c.gamma), c.tolerancia)
        q_ir = sol.Q[:-1, IR].reshape(N, F)[:, 0]                    # no depende de la franja
        return q_ir, sol.Q[:-1, ESPERAR].reshape(N, F)

    # --- filtro de Bayes con el modelo de la flota ----------------------------------------------
    def predecir(self, b: np.ndarray, franja: int) -> np.ndarray:
        return bayes.predecir(b, self.T[franja % self.F])

    def corregir(self, b_pred: np.ndarray, lectura: int) -> np.ndarray:
        return bayes.corregir(b_pred, self.O, lectura)


class PoliticaFlotaPOMDP:
    """E3: ordena las estaciones por el valor QMDP de ir a cada una dada la creencia actual."""

    usa_informacion = True        # la flota consulta a las estaciones y mantiene creencias (E1 no lo hace)

    def __init__(self, cfg: ConfigPOMDPFlota, movilidad: ConfigMovilidad, minutos_por_paso: int) -> None:
        self.cfg = cfg
        self.modelo = ModeloCongestion(cfg, movilidad, minutos_por_paso)

    def valores(self, obs: ObsFlota) -> Dict[str, Tuple[float, float]]:
        """Por estación: (Q(b, ir) − costo de distancia, Q(b, esperar)). Sin creencia se asume uniforme."""
        m, out = self.modelo, {}
        for est, dist in obs.distancias.items():
            b = np.asarray(obs.creencias[est]) if obs.creencias and est in obs.creencias else bayes.uniforme(N)
            q_ir = float(b @ m.q_ir) - self.cfg.costo_distancia * dist / 100.0
            q_esp = float(b @ m.q_esperar[:, obs.franja % m.F])
            out[est] = (q_ir, q_esp)
        return out

    def ordenar_estaciones(self, obs: ObsFlota) -> List[str]:
        v = self.valores(obs)
        buenas = [(-q_ir, obs.distancias[e], e) for e, (q_ir, q_esp) in v.items() if q_ir >= q_esp or not self.cfg.descartar_peores]
        return [e for _, _, e in sorted(buenas)]
