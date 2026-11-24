"""
MDP genérico de horizonte infinito con descuento γ, resuelto con Value Iteration y Policy Iteration.

Un MDP es ⟨S, A, T, R, γ⟩. Aquí:
    T[a]  matriz dispersa S×S con T[a][s, s'] = P(s' | s, a)
    R     arreglo S×A con la recompensa esperada al tomar `a` en `s`
    valid máscara S×A opcional: las acciones inválidas nunca se eligen

Ecuación de Bellman de optimalidad (la que ambos algoritmos resuelven):
    Q(s, a) = R(s, a) + γ · Σ_s' T(s' | s, a) · V(s')
    V*(s)   = max_a Q(s, a)            π*(s) = argmax_a Q(s, a)

γ cerca de 0 vuelve al agente miope (solo importa la recompensa inmediata); γ cerca de 1 lo vuelve previsor, pero VI
converge más lento (el error decrece como γ^k).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve


@dataclass(frozen=True)
class MDP:
    T: Sequence[sparse.csr_matrix]
    R: np.ndarray
    gamma: float
    valid: Optional[np.ndarray] = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.gamma < 1.0:
            raise ValueError(f"gamma debe estar en [0, 1), se recibió {self.gamma}")
        n, a = self.R.shape
        if len(self.T) != a:
            raise ValueError("hay una matriz T por acción")
        for t in self.T:
            if t.shape != (n, n):
                raise ValueError("cada T[a] debe ser S×S")
            sumas = np.asarray(t.sum(axis=1)).ravel()
            if not np.allclose(sumas, 1.0):
                raise ValueError("las filas de T deben sumar 1")
        if self.valid is not None and self.valid.shape != self.R.shape:
            raise ValueError("`valid` debe tener la forma de R")

    @property
    def n_estados(self) -> int:
        return self.R.shape[0]

    @property
    def n_acciones(self) -> int:
        return self.R.shape[1]


@dataclass(frozen=True)
class Solucion:
    V: np.ndarray            # valor óptimo por estado
    Q: np.ndarray            # Q(s, a); -inf donde la acción es inválida
    politica: np.ndarray     # acción óptima por estado
    iteraciones: int


def valores_q(mdp: MDP, V: np.ndarray) -> np.ndarray:
    """Q(s,a) = R(s,a) + γ·(T[a]·V)(s), con -inf en las acciones inválidas."""
    futuro = np.column_stack([t @ V for t in mdp.T])
    Q = mdp.R + mdp.gamma * futuro
    if mdp.valid is not None:
        Q = np.where(mdp.valid, Q, -np.inf)
    return Q


def value_iteration(mdp: MDP, tolerancia: float = 1e-9, max_iter: int = 100_000) -> Solucion:
    """Aplica el operador de Bellman hasta que V deje de cambiar (norma infinito < tolerancia)."""
    V = np.zeros(mdp.n_estados)
    for k in range(1, max_iter + 1):
        V_nuevo = valores_q(mdp, V).max(axis=1)
        delta = float(np.max(np.abs(V_nuevo - V)))
        V = V_nuevo
        if delta < tolerancia:
            break
    else:
        raise RuntimeError(f"Value Iteration no convergió en {max_iter} iteraciones (γ={mdp.gamma})")
    Q = valores_q(mdp, V)
    return Solucion(V, Q, Q.argmax(axis=1), k)


def _transicion_de_politica(mdp: MDP, politica: np.ndarray) -> sparse.csr_matrix:
    """T_π: a cada estado le toma la fila de la matriz de la acción que π elige allí."""
    partes = [sparse.diags((politica == a).astype(float)) @ mdp.T[a] for a in range(mdp.n_acciones)]
    return sum(partes[1:], partes[0]).tocsr()


def evaluar_politica(mdp: MDP, politica: np.ndarray) -> np.ndarray:
    """Resuelve el sistema lineal (I − γ·T_π)·V = R_π (evaluación exacta de una política)."""
    n = mdp.n_estados
    R_pi = mdp.R[np.arange(n), politica]
    A = sparse.identity(n, format="csc") - mdp.gamma * _transicion_de_politica(mdp, politica).tocsc()
    return np.asarray(spsolve(A, R_pi)).ravel()


def policy_iteration(mdp: MDP, max_iter: int = 1_000, eps: float = 1e-10) -> Solucion:
    """Alterna evaluar la política (lineal) y mejorarla (greedy en Q) hasta que no cambie."""
    n = mdp.n_estados
    valid = mdp.valid if mdp.valid is not None else np.ones(mdp.R.shape, dtype=bool)
    politica = valid.argmax(axis=1)                       # primera acción válida de cada estado
    for k in range(1, max_iter + 1):
        V = evaluar_politica(mdp, politica)
        Q = valores_q(mdp, V)
        mejor = Q.argmax(axis=1)
        # Solo se cambia de acción si mejora de verdad: evita ciclar por empates numéricos.
        cambia = Q[np.arange(n), mejor] > Q[np.arange(n), politica] + eps
        if not cambia.any():
            return Solucion(V, Q, politica, k)
        politica = np.where(cambia, mejor, politica)
    raise RuntimeError(f"Policy Iteration no convergió en {max_iter} iteraciones")
