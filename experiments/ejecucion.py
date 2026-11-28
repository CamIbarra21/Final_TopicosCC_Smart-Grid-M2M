"""
Ejecución de episodios del experimento (uno por proceso de trabajo), sin PyGame.

Cada episodio construye el sistema completo con su semilla. Las políticas (MDP de la batería, POMDP de la flota) son
sin estado, así que se resuelven una sola vez por proceso y se reutilizan entre episodios.
"""
from __future__ import annotations

import copy
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

from core.config import Config, cargar_config
from experiments.configuraciones import ESCENARIOS, Configuracion
from experiments.metricas import PesosCosto, entropia_flotas, metricas_episodio
from sim.construir import construir_sistema, politica_de_bateria, politica_de_flota

_CONFIGS: Dict[str, Config] = {}
_POLITICAS: Dict[tuple, Any] = {}


def config_base(escenario: str) -> Config:
    if escenario not in _CONFIGS:
        _CONFIGS[escenario] = cargar_config(ESCENARIOS[escenario])
    return _CONFIGS[escenario]


def construir_config(conf: Configuracion, semilla: int) -> Config:
    """Config del escenario con los cambios de la configuración (demanda, ruido del sensor) y la semilla del episodio."""
    base = config_base(conf.escenario)
    extra = copy.deepcopy(base.extra)
    extra["movilidad"]["lambda_base_por_hora"] *= conf.mult_demanda
    if conf.sigma_real is not None:
        extra["ruido"]["lectura_cola"] = conf.sigma_real
    return replace(base, semilla=int(semilla), extra=extra)


def _politicas(conf: Configuracion, config: Config) -> Tuple[Any, Any]:
    kb = ("bateria", conf.bateria, conf.gamma)
    if kb not in _POLITICAS:
        _POLITICAS[kb] = politica_de_bateria(config, conf.bateria, conf.gamma)
    sigma = conf.sigma_asumido if conf.sigma_asumido is not None else conf.sigma_real
    kf = ("flota", conf.flota, sigma)
    if kf not in _POLITICAS:
        _POLITICAS[kf] = politica_de_flota(config, conf.flota, ruido_sensor=sigma)
    return _POLITICAS[kb], _POLITICAS[kf]


def correr_episodio(conf: Configuracion, semilla: int, dias: int = 1,
                    trayectoria: bool = False) -> Tuple[Dict[str, Any], Optional[pd.DataFrame]]:
    """Un episodio completo. Devuelve la fila de métricas (y, si se pide, la trayectoria por paso)."""
    config = construir_config(conf, semilla)
    pol_b, pol_f = _politicas(conf, config)
    sistema = construir_sistema(config, politica_bateria=pol_b, politica_flota=pol_f)
    pesos = PesosCosto.desde_dict(config.extra["experimentos"]["costo_total"])
    entropias: List[float] = []
    socs: List[float] = []
    baterias = [a for a in sistema.plataforma.agents.values() if getattr(a, "rol", "") == "bateria"]
    for _ in range(dias * config.tiempo.pasos_por_dia):
        sistema.run_pasos(1)
        if conf.flota == "E3":
            entropias.append(entropia_flotas(sistema))
        if trayectoria:
            socs.append(sum(b.soc for b in baterias) / len(baterias))
    fila: Dict[str, Any] = {"config": conf.nombre, "semilla": int(semilla), "eje": conf.eje, "bateria": conf.bateria,
                            "flota": conf.flota, "gamma": conf.gamma, "sigma_real": conf.sigma_real,
                            "sigma_asumido": conf.sigma_asumido, "escenario": conf.escenario,
                            "mult_demanda": conf.mult_demanda}
    fila.update(metricas_episodio(sistema, entropias, pesos))
    tray = None
    if trayectoria:
        tray = sistema.dataframe()
        tray["soc_medio"] = socs
        tray["config"] = conf.nombre
    return fila, tray


def _tarea(args: Tuple[Dict[str, Any], int, int]) -> Dict[str, Any]:
    conf_d, semilla, dias = args
    return correr_episodio(Configuracion.desde_dict(conf_d), semilla, dias)[0]


def ejecutar(configs: List[Configuracion], semillas: List[int], dias: int = 1, workers: int = 1,
             avance: Optional[Callable[[int, int], None]] = None) -> pd.DataFrame:
    """Corre todas las (configuración × semilla). El resultado NO depende de `workers`: sale ordenado y cada episodio
    solo depende de su semilla."""
    tareas = [(c.a_dict(), s, dias) for c in configs for s in semillas]
    filas: List[Dict[str, Any]] = []
    if workers <= 1:
        for i, t in enumerate(tareas, 1):
            filas.append(_tarea(t))
            if avance:
                avance(i, len(tareas))
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for i, fila in enumerate(ex.map(_tarea, tareas, chunksize=1), 1):
                filas.append(fila)
                if avance:
                    avance(i, len(tareas))
    return pd.DataFrame(filas)


def workers_por_defecto() -> int:
    return max(1, min(8, (os.cpu_count() or 2) - 1))
