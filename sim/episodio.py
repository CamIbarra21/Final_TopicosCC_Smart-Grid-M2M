"""
Corre uno o más días de la microrred sin pantalla e imprime el resumen.

    python -m sim.episodio --dias 1 --semilla 42
    python -m sim.episodio --config config/escenario_nube_13h.json --csv salida.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from core.config import RUTA_DEFAULT, Config, cargar_config
from sim.construir import Sistema, construir_sistema


def ejecutar_episodio(config: Config, dias: int = 1, **kwargs: Any) -> Tuple[Sistema, Dict[str, Any]]:
    sistema = construir_sistema(config, **kwargs)
    sistema.run_pasos(dias * config.tiempo.pasos_por_dia)
    return sistema, sistema.resumen()


def main(argv: Optional[list] = None) -> None:
    ap = argparse.ArgumentParser(description="Episodio headless de la microrred (E1 reactiva / E2 MDP)")
    ap.add_argument("--config", default=str(RUTA_DEFAULT))
    ap.add_argument("--dias", type=int, default=1)
    ap.add_argument("--semilla", type=int, default=None)
    ap.add_argument("--politica", choices=["E1", "E2"], default="E1", help="E1 reactiva, E2 MDP de la batería")
    ap.add_argument("--politica-flota", choices=["E1", "E3"], default="E1", help="E1 más cercana, E3 POMDP de la flota")
    ap.add_argument("--ruido-sensor", type=float, default=None, help="σ que la flota asume del sensor de cola (solo E3)")
    ap.add_argument("--gamma", type=float, default=None, help="γ del MDP (solo E2); por defecto el de la configuración")
    ap.add_argument("--csv", default=None, help="guarda la tabla por paso en este CSV")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")   # la consola de Windows usa cp1252 por defecto

    config = cargar_config(Path(a.config))
    if a.semilla is not None:
        config = config.con_semilla(a.semilla)
    sistema, res = ejecutar_episodio(config, a.dias, politica_bateria=a.politica, gamma=a.gamma,
                                   politica_flota=a.politica_flota, ruido_sensor=a.ruido_sensor)
    print(f"Batería {a.politica} · Flota {a.politica_flota} · Semilla {config.semilla} · {a.dias} día(s) · {config.tiempo.pasos_por_dia * a.dias} pasos")
    for k, v in res.items():
        print(f"  {k:22s} {v:12.2f}")
    c = sistema.plataforma.contadores
    print("  mensajes por performativa:",
          {k[4:]: v for k, v in sorted(c.items()) if k.startswith("msg_")})
    if a.csv:
        sistema.dataframe().to_csv(a.csv, index=False)
        print(f"  tabla por paso -> {a.csv}")


if __name__ == "__main__":
    main()
