"""
Calibración offline del precio de mercado por nivel (valle / normal / pico) a partir de episodios de E1.

Las subastas fijan el precio de verdad (endógeno); el MDP de la batería necesita un modelo fijo, así que se usa el
precio medio ponderado por kWh de los contratos de E1 en cada nivel de tarifa. Se corre una sola vez (semillas fijas)
y el resultado se copia a `politica_mdp.precios_mercado` en config/.

    python -m decision.calibracion --semillas 1 2 3 4 5
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, Iterable

from core.config import RUTA_DEFAULT, Config, cargar_config
from env.tarifas import NIVELES
from sim.construir import construir_sistema


def calibrar_precios(config: Config, semillas: Iterable[int], dias: int = 1) -> Dict[str, float]:
    valor = {n: 0.0 for n in NIVELES}
    kwh = {n: 0.0 for n in NIVELES}
    for sem in semillas:
        s = construir_sistema(config.con_semilla(sem), politica_bateria="E1")
        s.run_pasos(dias * config.tiempo.pasos_por_dia)
        for _, fila in s.dataframe().iterrows():
            valor[fila["nivel_tarifa"]] += fila["valor_contratos"]
            kwh[fila["nivel_tarifa"]] += fila["kwh_contratados"]
    return {n: round(valor[n] / kwh[n], 2) for n in NIVELES if kwh[n] > 0}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Calibra precios de mercado por nivel con episodios de E1")
    ap.add_argument("--config", default=str(RUTA_DEFAULT))
    ap.add_argument("--semillas", type=int, nargs="+", default=[1, 2, 3, 4, 5])
    ap.add_argument("--dias", type=int, default=1)
    a = ap.parse_args(argv)
    print(json.dumps(calibrar_precios(cargar_config(Path(a.config)), a.semillas, a.dias), indent=2))


if __name__ == "__main__":
    main()
