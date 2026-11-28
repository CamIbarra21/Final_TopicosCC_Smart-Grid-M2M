"""Filtro de Bayes, entropía y sensor de congestión (ejemplo de docs/mdp_pomdp.md §3)."""
import numpy as np
import pytest

from decision.creencia import actualizar, corregir, entropia, predecir, uniforme
from env.lectura import matriz_observacion

# Matrices del ejemplo del documento (libre, media, saturada / corta, media, larga)
T = np.array([[0.70, 0.25, 0.05], [0.20, 0.60, 0.20], [0.05, 0.25, 0.70]])
O = T.copy()
CORTA, MEDIA, LARGA = 0, 1, 2


def test_entropia_de_la_creencia_uniforme_es_log2_3():
    assert entropia(uniforme(3)) == pytest.approx(np.log2(3))            # 1,585 bits
    assert entropia(np.array([1.0, 0.0, 0.0])) == 0.0                    # certeza total


def test_reproduce_la_tabla_del_documento_paso_a_paso():
    b = uniforme(3)
    # paso 1: lectura "larga"
    pred = predecir(b, T)
    assert pred == pytest.approx([0.317, 0.367, 0.317], abs=1e-3)
    b = corregir(pred, O, LARGA)
    assert b == pytest.approx([0.051, 0.236, 0.713], abs=1e-3)
    assert entropia(b) == pytest.approx(1.058, abs=1e-3)
    # paso 2: otra "larga" → más seguro de que está saturada
    b = actualizar(b, T, O, LARGA)
    assert b == pytest.approx([0.013, 0.146, 0.841], abs=1e-3)
    assert entropia(b) == pytest.approx(0.696, abs=1e-3)
    # paso 3: una "corta" contradictoria sube la incertidumbre otra vez
    b = actualizar(b, T, O, CORTA)
    assert b == pytest.approx([0.381, 0.409, 0.210], abs=1e-3)
    assert entropia(b) == pytest.approx(1.531, abs=1e-3)


def test_la_creencia_siempre_suma_uno():
    b = uniforme(3)
    for z in (LARGA, CORTA, MEDIA, LARGA, LARGA):
        b = actualizar(b, T, O, z)
        assert b.sum() == pytest.approx(1.0) and (b >= 0).all()


def test_con_mas_ruido_la_entropia_baja_mas_lento():
    def h_final(sigma):
        Om = matriz_observacion(sigma)
        b = uniforme(3)
        for _ in range(4):                                    # cuatro lecturas "larga" seguidas
            b = actualizar(b, T, Om, LARGA)
        return entropia(b)

    assert h_final(0.05) < h_final(0.2) < h_final(0.5)


def test_una_lectura_imposible_conserva_la_prediccion():
    O_dura = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    pred = np.array([1.0, 0.0, 0.0])
    assert corregir(pred, O_dura, LARGA) == pytest.approx(pred)


@pytest.mark.parametrize("sigma", [0.0, 0.15, 0.5, 1.0])
def test_la_matriz_del_sensor_es_estocastica_y_acierta_con_1_menos_sigma(sigma):
    M = matriz_observacion(sigma)
    assert M.sum(axis=1) == pytest.approx(1.0)
    assert np.diag(M) == pytest.approx(1.0 - sigma)
    if 0 < sigma < 1:
        assert M[0, 1] > M[0, 2]                              # confundir libre con media es más probable que con saturada


def test_sigma_fuera_de_rango_se_rechaza():
    with pytest.raises(ValueError):
        matriz_observacion(1.5)
