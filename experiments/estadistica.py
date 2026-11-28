"""
Estadística de los experimentos: media ± desviación, intervalo de confianza del 95 % (t de Student) y prueba t.

Todas las configuraciones usan las mismas semillas, así que cada episodio de un tratamiento tiene su "gemelo" en la
referencia (mismo clima y mismas llegadas). Por eso la prueba principal es la **t pareada** sobre la diferencia por semilla;
se reporta también Welch (muestras independientes) como control y el tamaño del efecto d de Cohen (de las diferencias).
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
from scipy import stats


def intervalo_confianza(x: np.ndarray, nivel: float = 0.95) -> Tuple[float, float]:
    """IC de la media con la t de Student; con n < 2 o varianza 0 colapsa a la media."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    media = float(x.mean())
    if n < 2:
        return media, media
    sem = float(x.std(ddof=1) / np.sqrt(n))
    if sem == 0.0:
        return media, media
    h = float(stats.t.ppf(0.5 + nivel / 2.0, n - 1)) * sem
    return media - h, media + h


def resumen_por_configuracion(df: pd.DataFrame, metricas: Iterable[str]) -> pd.DataFrame:
    filas = []
    for nombre, g in df.groupby("config", sort=False):
        for met in metricas:
            x = g[met].to_numpy(dtype=float)
            lo, hi = intervalo_confianza(x)
            filas.append({"config": nombre, "metrica": met, "n": len(x), "media": float(x.mean()),
                          "desv": float(x.std(ddof=1)) if len(x) > 1 else 0.0, "ic95_inf": lo, "ic95_sup": hi})
    return pd.DataFrame(filas)


def prueba_pareada(tratado: np.ndarray, base: np.ndarray) -> Dict[str, float]:
    """t pareada de (tratado − base). Sin variabilidad en la diferencia: p = 1 si es 0, p = 0 si es constante ≠ 0."""
    d = np.asarray(tratado, dtype=float) - np.asarray(base, dtype=float)
    n = len(d)
    out = {"n": n, "dif_media": float(d.mean()), "t": float("nan"), "p": float("nan"), "d_cohen": float("nan"),
           "welch_p": float("nan")}
    if n < 2:
        return out
    sd = float(d.std(ddof=1))
    if sd == 0.0:
        out.update(t=0.0 if d[0] == 0 else float("inf"), p=1.0 if d[0] == 0 else 0.0, d_cohen=0.0 if d[0] == 0 else float("inf"))
    else:
        t, p = stats.ttest_rel(tratado, base)
        out.update(t=float(t), p=float(p), d_cohen=float(d.mean() / sd))
    if np.std(tratado) > 0 or np.std(base) > 0:
        out["welch_p"] = float(stats.ttest_ind(tratado, base, equal_var=False).pvalue)
    else:
        out["welch_p"] = 1.0
    return out


def pruebas_contra_referencia(df: pd.DataFrame, referencias: Dict[str, Optional[str]],
                              metricas: Iterable[str]) -> pd.DataFrame:
    """Una fila por (configuración con referencia, métrica). Alinea los episodios por semilla."""
    filas: List[dict] = []
    for nombre, ref in referencias.items():
        if ref is None:
            continue
        a = df[df["config"] == nombre].set_index("semilla").sort_index()
        b = df[df["config"] == ref].set_index("semilla").sort_index()
        comunes = a.index.intersection(b.index)
        for met in metricas:
            r = prueba_pareada(a.loc[comunes, met].to_numpy(), b.loc[comunes, met].to_numpy())
            filas.append({"config": nombre, "referencia": ref, "metrica": met,
                          "media_config": float(a.loc[comunes, met].mean()),
                          "media_ref": float(b.loc[comunes, met].mean()), **r,
                          "significativa_5pct": bool(r["p"] < 0.05) if not np.isnan(r["p"]) else False})
    return pd.DataFrame(filas)
