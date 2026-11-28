"""Gráficos de los experimentos (Matplotlib con backend sin pantalla). Cada función guarda un PNG y devuelve su ruta."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")                       # sin ventana: los experimentos corren headless
import matplotlib.pyplot as plt             # noqa: E402
import pandas as pd                         # noqa: E402

from experiments.metricas import ETIQUETAS  # noqa: E402

COLORES = ["#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2", "#B279A2", "#9D755D", "#BAB0AC"]


def _guardar(fig: plt.Figure, ruta: Path) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(ruta, dpi=130)
    plt.close(fig)
    return ruta


def barras_ic(resumen: pd.DataFrame, metrica: str, orden: Sequence[str], ruta: Path, titulo: str = "") -> Path:
    """Una barra por configuración: media con su intervalo de confianza del 95 %."""
    r = resumen[resumen["metrica"] == metrica].set_index("config").loc[list(orden)]
    fig, ax = plt.subplots(figsize=(max(6.0, 1.1 * len(orden)), 4.2))
    err = [r["media"] - r["ic95_inf"], r["ic95_sup"] - r["media"]]
    ax.bar(range(len(orden)), r["media"], yerr=err, capsize=4, color=[COLORES[i % len(COLORES)] for i in range(len(orden))])
    ax.set_xticks(range(len(orden)))
    ax.set_xticklabels(orden, rotation=30, ha="right", fontsize=8)
    ax.set_ylabel(ETIQUETAS.get(metrica, metrica))
    ax.set_title(titulo or f"{ETIQUETAS.get(metrica, metrica)} (media e IC 95 %)")
    ax.grid(axis="y", alpha=0.3)
    return _guardar(fig, ruta)


def curva(resumen: pd.DataFrame, series: Dict[str, List[Tuple[str, float]]], metrica: str, xlabel: str, ruta: Path,
          referencia: Optional[str] = None) -> Path:
    """Una línea por serie con puntos (configuración, x). `referencia`: configuración dibujada como banda horizontal."""
    r = resumen[resumen["metrica"] == metrica].set_index("config")
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    for i, (nombre, puntos) in enumerate(series.items()):
        xs = [x for _, x in puntos]
        ms = [r.loc[c, "media"] for c, _ in puntos]
        err = [[r.loc[c, "media"] - r.loc[c, "ic95_inf"] for c, _ in puntos],
               [r.loc[c, "ic95_sup"] - r.loc[c, "media"] for c, _ in puntos]]
        ax.errorbar(xs, ms, yerr=err, marker="o", capsize=3, label=nombre, color=COLORES[i % len(COLORES)])
    if referencia is not None:
        ax.axhline(r.loc[referencia, "media"], color="gray", linestyle="--", label=f"{referencia} (base)")
        ax.axhspan(r.loc[referencia, "ic95_inf"], r.loc[referencia, "ic95_sup"], color="gray", alpha=0.12)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ETIQUETAS.get(metrica, metrica))
    ax.set_title(ETIQUETAS.get(metrica, metrica))
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    return _guardar(fig, ruta)


def trayectoria_diaria(trayectorias: Iterable[pd.DataFrame], ruta: Path) -> Path:
    """SoC medio de las baterías y precio de adjudicación a lo largo del día, una línea por configuración."""
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    primera = None
    for i, t in enumerate(trayectorias):
        horas = t["hora"]
        a1.plot(horas, t["soc_medio"] * 100, label=t["config"].iloc[0], color=COLORES[i % len(COLORES)])
        precio = (t["valor_contratos"] / t["kwh_contratados"].where(t["kwh_contratados"] > 0)).rolling(4, min_periods=1).mean()
        a2.plot(horas, precio, color=COLORES[i % len(COLORES)])
        primera = t if primera is None else primera
    if primera is not None:
        a2.step(primera["hora"], primera["precio_compra"], color="black", alpha=0.5, where="post", label="tarifa externa")
    a1.set_ylabel("SoC medio de las baterías (%)")
    a2.set_ylabel("Precio medio de adjudicación (S/kWh)")
    a2.set_xlabel("Hora del día")
    a1.legend(fontsize=8)
    a2.legend(fontsize=8)
    a1.grid(alpha=0.3)
    a2.grid(alpha=0.3)
    return _guardar(fig, ruta)
