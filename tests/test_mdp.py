"""MDP genérico: el juego didáctico de 4 estados de docs/mdp_pomdp.md §2, Bellman y VI = PI."""
import numpy as np
import pytest
from scipy import sparse

from decision.mdp import MDP, evaluar_politica, policy_iteration, valores_q, value_iteration

# Estados: idx = precio*2 + carga (precio 0 = bajo=1, 1 = alto=3; carga 0 = vacía, 1 = llena).
# Acciones: 0 esperar, 1 cargar, 2 vender. Acción inválida: R = −5 y no cambia la carga.
P_PRECIO = np.array([[0.7, 0.3], [0.4, 0.6]])
VALOR = [1.0, 3.0]
NOMBRES = ["esperar", "cargar", "vender"]


def juego(gamma: float) -> MDP:
    R = np.zeros((4, 3))
    T = [np.zeros((4, 4)) for _ in range(3)]
    for p in range(2):
        for c in range(2):
            s = p * 2 + c
            for a in range(3):
                c2, r = c, 0.0
                if a == 1:
                    r, c2 = (-VALOR[p], 1) if c == 0 else (-5.0, c)
                if a == 2:
                    r, c2 = (VALOR[p], 0) if c == 1 else (-5.0, c)
                R[s, a] = r
                for p2 in range(2):
                    T[a][s, p2 * 2 + c2] = P_PRECIO[p, p2]
    return MDP(tuple(sparse.csr_matrix(t) for t in T), R, gamma)


def test_value_iteration_reproduce_la_tabla_del_documento():
    sol = value_iteration(juego(0.9), 1e-9)
    # (bajo,vacía) (bajo,llena) (alto,vacía) (alto,llena)
    assert sol.V == pytest.approx([2.77, 3.77, 2.17, 5.17], abs=0.01)
    assert [NOMBRES[a] for a in sol.politica] == ["cargar", "esperar", "esperar", "vender"]


def test_primeras_iteraciones_a_mano():
    """V1 = recompensa inmediata máxima; V2(bajo, vacía) = −1 + 0,9·(0,7·1 + 0,3·3) = 0,44 (ver el documento)."""
    m = juego(0.9)
    v1 = valores_q(m, np.zeros(4)).max(axis=1)
    assert v1 == pytest.approx([0, 1, 0, 3])
    v2 = valores_q(m, v1).max(axis=1)
    assert v2[0] == pytest.approx(0.44)


def test_gamma_cambia_la_politica():
    """γ = 0,5 es miope (no almacena y vende pronto); γ ≥ 0,9 prevé (carga barato y espera el precio alto)."""
    miope = value_iteration(juego(0.5), 1e-9).politica
    previsor = value_iteration(juego(0.99), 1e-9).politica
    assert [NOMBRES[a] for a in miope] == ["esperar", "vender", "esperar", "vender"]
    assert [NOMBRES[a] for a in previsor] == ["cargar", "esperar", "esperar", "vender"]


@pytest.mark.parametrize("gamma", [0.5, 0.9, 0.99])
def test_value_iteration_y_policy_iteration_coinciden(gamma):
    m = juego(gamma)
    vi, pi = value_iteration(m, 1e-10), policy_iteration(m)
    assert vi.V == pytest.approx(pi.V, abs=1e-6)
    assert (vi.politica == pi.politica).all()


def test_bellman_se_cumple_en_el_optimo():
    sol = value_iteration(juego(0.9), 1e-11)
    assert sol.V == pytest.approx(valores_q(juego(0.9), sol.V).max(axis=1), abs=1e-9)
    # y evaluar la política óptima da el mismo V
    assert evaluar_politica(juego(0.9), sol.politica) == pytest.approx(sol.V, abs=1e-6)


def test_las_filas_de_T_deben_sumar_uno_y_gamma_ser_menor_que_uno():
    R = np.zeros((2, 1))
    malo = sparse.csr_matrix(np.array([[0.5, 0.2], [0.0, 1.0]]))
    with pytest.raises(ValueError, match="sumar 1"):
        MDP((malo,), R, 0.9)
    bien = sparse.csr_matrix(np.eye(2))
    with pytest.raises(ValueError, match="gamma"):
        MDP((bien,), R, 1.0)


def test_las_acciones_invalidas_nunca_se_eligen():
    m = juego(0.9)
    valid = np.ones((4, 3), dtype=bool)
    valid[:, 1] = False                                   # prohibido cargar
    sol = value_iteration(MDP(m.T, m.R, 0.9, valid), 1e-9)
    assert (sol.politica != 1).all()
    sol_pi = policy_iteration(MDP(m.T, m.R, 0.9, valid))
    assert (sol_pi.politica != 1).all()
