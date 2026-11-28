"""
Corre los experimentos (sin pantalla) y deja CSV, pruebas estadísticas, gráficos y logs en `experiments/results/<suite>/`.

    python -m experiments.run_experiments --episodios 2 --headless          # humo rápido (suite "politicas")
    python -m experiments.run_experiments --suite todo --episodios 30       # corrida completa (>= 30 episodios por config.)
    python -m experiments.run_experiments --suite gamma --episodios 30 --workers 4

Todas las configuraciones de una suite usan las mismas semillas `semilla_base + k` (diseño pareado). Con `--workers 1` y con
varios procesos el resultado es idéntico.
"""
from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import scipy

from experiments import graficos
from experiments.configuraciones import RAIZ, SUITES, Configuracion
from experiments.ejecucion import config_base, correr_episodio, ejecutar, workers_por_defecto
from experiments.estadistica import pruebas_contra_referencia, resumen_por_configuracion
from experiments.metricas import ETIQUETAS

METRICAS = list(ETIQUETAS)
RESULTADOS = RAIZ / "experiments" / "results"
log = logging.getLogger("experimentos")


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, capture_output=True, text=True,
                              timeout=5).stdout.strip() or "desconocido"
    except Exception:
        return "desconocido"


def _graficos(suite: str, configs: List[Configuracion], resumen: pd.DataFrame, salida: Path,
              semilla_base: int) -> List[Path]:
    """Gráficos propios de cada suite. Devuelve las rutas escritas."""
    g, nombres = [], [c.nombre for c in configs]
    if suite in ("politicas", "clima"):
        mets = ["costo_total", "espera_media_pasos", "ve_perdidos", "ens_kwh", "autoconsumo"] if suite == "politicas" \
            else ["costo_total", "ens_kwh", "pasos_apagon", "curtailment_kwh"]
        g += [graficos.barras_ic(resumen, m, nombres, salida / f"barras_{m}.png") for m in mets]
    elif suite == "gamma":
        e2 = [(c.nombre, c.gamma) for c in configs if c.bateria == "E2"]
        for m in ("costo_total", "ciclos_bateria", "precio_medio", "autoconsumo", "curtailment_kwh"):
            g.append(graficos.curva(resumen, {"E2 (MDP)": e2}, m, "γ (factor de descuento)", salida / f"gamma_{m}.png",
                                    referencia="E1"))
        tray = [correr_episodio(c, semilla_base, trayectoria=True)[1] for c in configs]
        g.append(graficos.trayectoria_diaria(tray, salida / "trayectoria_soc_precio.png"))
    elif suite == "ruido":
        aj = [(c.nombre, c.sigma_real) for c in configs if c.nombre.startswith("E3_ajustado")]
        des = [(c.nombre, c.sigma_real) for c in configs if c.nombre.startswith("E3_desajustado")]
        for m in ("espera_media_pasos", "ve_perdidos", "entropia_media", "costo_total"):
            g.append(graficos.curva(resumen, {"E3, flota conoce σ": aj, "E3, flota asume σ=0,15": des}, m,
                                    "σ real del sensor de cola", salida / f"ruido_{m}.png", referencia="E1"))
    elif suite == "demanda":
        s1 = [(c.nombre, c.mult_demanda) for c in configs if c.bateria == "E1"]
        s2 = [(c.nombre, c.mult_demanda) for c in configs if c.bateria == "E2"]
        for m in ("costo_total", "ve_perdidos", "espera_media_pasos", "ens_kwh"):
            g.append(graficos.curva(resumen, {"E1+E1": s1, "E2+E3": s2}, m, "Llegadas de VE (× lo normal)",
                                    salida / f"demanda_{m}.png"))
    return g


def correr_suite(suite: str, episodios: int, semilla_base: int, workers: int, base_salida: Path,
                 con_graficos: bool = True, dias: int = 1) -> Dict[str, Any]:
    configs = SUITES[suite]()
    semillas = [semilla_base + k for k in range(episodios)]
    salida = base_salida / suite
    salida.mkdir(parents=True, exist_ok=True)
    manejador = logging.FileHandler(salida / "log.txt", mode="w", encoding="utf-8")
    manejador.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(manejador)
    log.setLevel(logging.INFO)          # el log.txt se escribe aunque nadie haya configurado logging
    try:
        t0 = time.time()
        log.info("suite=%s configuraciones=%d episodios=%d semillas=%d..%d workers=%d", suite, len(configs), episodios,
                 semillas[0], semillas[-1], workers)
        paso = max(1, len(configs) * episodios // 10)
        df = ejecutar(configs, semillas, dias, workers,
                      avance=lambda i, n: log.info("  %d/%d episodios", i, n) if i % paso == 0 or i == n else None)
        df = df.sort_values(["config", "semilla"], key=lambda c: c.map({n: i for i, n in enumerate(
            [x.nombre for x in configs])}) if c.name == "config" else c).reset_index(drop=True)
        df.to_csv(salida / "episodios.csv", index=False)
        resumen = resumen_por_configuracion(df, METRICAS)
        resumen.to_csv(salida / "resumen.csv", index=False)
        pruebas = pruebas_contra_referencia(df, {c.nombre: c.referencia for c in configs}, METRICAS)
        pruebas.to_csv(salida / "pruebas_t.csv", index=False)
        rutas = _graficos(suite, configs, resumen, salida, semilla_base) if con_graficos else []
        manifiesto = {
            "suite": suite, "episodios_por_config": episodios, "semillas": semillas, "dias_por_episodio": dias,
            "configuraciones": [c.a_dict() for c in configs], "commit": _commit(), "python": sys.version.split()[0],
            "numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__,
            "pesos_costo_total": config_base("default").extra["experimentos"]["costo_total"],
            "segundos": round(time.time() - t0, 1), "graficos": [p.name for p in rutas],
        }
        (salida / "manifiesto.json").write_text(json.dumps(manifiesto, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("listo en %.1f s -> %s", time.time() - t0, salida)
    finally:
        log.removeHandler(manejador)
        manejador.close()
    return {"suite": suite, "df": df, "resumen": resumen, "pruebas": pruebas, "salida": salida}


def imprimir(res: Dict[str, Any]) -> None:
    r, p = res["resumen"], res["pruebas"]
    print(f"\n=== {res['suite']} ({int(r['n'].iloc[0])} episodios/config) -> {res['salida']}")
    for met in ("costo_total", "espera_media_pasos", "ve_perdidos", "ens_kwh"):
        print(f"  {ETIQUETAS[met]}")
        for _, f in r[r["metrica"] == met].iterrows():
            fila_p = p[(p["config"] == f["config"]) & (p["metrica"] == met)]
            extra = ""
            if not fila_p.empty:
                q = fila_p.iloc[0]
                extra = f"  vs {q['referencia']}: dif {q['dif_media']:+.2f}, p={q['p']:.3g}" + (" *" if q["significativa_5pct"] else "")
            print(f"    {f['config']:28s} {f['media']:10.2f} ± {f['desv']:7.2f}{extra}")
    print("  (* = diferencia significativa al 5 % con t pareada)")


def main(argv: Optional[list] = None) -> None:
    ap = argparse.ArgumentParser(description="Experimentos E1/E2/E3 (sin pantalla)")
    ap.add_argument("--suite", default="politicas", choices=sorted(SUITES) + ["todo"])
    ap.add_argument("--episodios", type=int, default=None, help="episodios por configuración (por defecto, los de config)")
    ap.add_argument("--semilla-base", type=int, default=None)
    ap.add_argument("--workers", type=int, default=None, help="procesos (1 = sin paralelismo)")
    ap.add_argument("--salida", default=str(RESULTADOS))
    ap.add_argument("--dias", type=int, default=1, help="días simulados por episodio")
    ap.add_argument("--sin-graficos", action="store_true")
    ap.add_argument("--headless", action="store_true", help="aceptado por compatibilidad: nunca se abre ventana")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)

    exp = config_base("default").extra["experimentos"]
    episodios = a.episodios if a.episodios is not None else int(exp["episodios"])
    if episodios < 1:
        ap.error("--episodios debe ser >= 1")
    semilla_base = a.semilla_base if a.semilla_base is not None else int(exp["semilla_base"])
    workers = a.workers if a.workers is not None else workers_por_defecto()
    if episodios < 30:
        log.warning("AVISO: %d episodios < 30; las pruebas t son orientativas (el enunciado pide >= 30).", episodios)
    for suite in (sorted(SUITES) if a.suite == "todo" else [a.suite]):
        imprimir(correr_suite(suite, episodios, semilla_base, workers, Path(a.salida), not a.sin_graficos, a.dias))


if __name__ == "__main__":
    main()
