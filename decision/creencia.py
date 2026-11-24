"""
Creencia sobre un estado oculto discreto y su actualización bayesiana (un filtro de Bayes).

    predicción:     b̄(s') = Σ_s T(s'|s) · b(s)             (el estado oculto evoluciona con la cadena T)
    corrección:     b'(s') ∝ O(z|s') · b̄(s')               (la lectura z, ruidosa, reduce la incertidumbre)
    entropía:       H(b) = −Σ b(s) log2 b(s)               (0 bits = seguro; log2 n = ignorancia total)

T[s, s'] = P(s'|s) y O[s, z] = P(z|s), con filas que suman 1.
"""
from __future__ import annotations

import numpy as np


def uniforme(n: int) -> np.ndarray:
    return np.full(n, 1.0 / n)


def predecir(b: np.ndarray, T: np.ndarray) -> np.ndarray:
    """b̄ = b·T (b es un vector fila)."""
    return np.asarray(b, dtype=float) @ T


def corregir(b_pred: np.ndarray, O: np.ndarray, z: int) -> np.ndarray:
    """Bayes: pondera la predicción por la verosimilitud de la lectura y normaliza.
    Si la lectura fuera imposible bajo el modelo (suma 0) se conserva la predicción."""
    post = O[:, z] * b_pred
    total = post.sum()
    return post / total if total > 0.0 else b_pred


def actualizar(b: np.ndarray, T: np.ndarray, O: np.ndarray, z: int) -> np.ndarray:
    """Un paso completo: predecir con T y corregir con la lectura z."""
    return corregir(predecir(b, T), O, z)


def entropia(b: np.ndarray) -> float:
    """Entropía de Shannon en bits (0·log 0 = 0)."""
    p = np.asarray(b, dtype=float)
    p = p[p > 0.0]
    return float(-(p * np.log2(p)).sum())
