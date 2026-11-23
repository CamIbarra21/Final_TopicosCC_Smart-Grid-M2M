"""Pruebas del clima: Markov de nubosidad, irradiancia diaria, viento y curvas de potencia."""
import copy

import numpy as np
import pytest

from core.config import RUTA_DEFAULT, cargar_config
from core.rng import rng_para
from env.clima import Clima, ConfigClima, distribucion_estacionaria


@pytest.fixture(scope="module")
def datos_clima():
    return cargar_config(RUTA_DEFAULT).extra["clima"]


@pytest.fixture
def cfg(datos_clima):
    return ConfigClima.desde_dict(datos_clima)


def clima(cfg, semilla=1):
    return Clima(cfg, rng_para(semilla, "env.clima"))


def test_filas_de_la_matriz_suman_uno(cfg):
    assert np.allclose(np.array(cfg.nub_matriz).sum(axis=1), 1.0)


def test_matriz_con_fila_que_no_suma_uno_falla(datos_clima):
    d = copy.deepcopy(datos_clima)
    d["nubosidad"]["matriz"][0] = [0.5, 0.2, 0.2]
    with pytest.raises(ValueError, match="suma"):
        ConfigClima.desde_dict(d)


@pytest.mark.parametrize("cambio", [
    ("hora_amanecer", 19.0),          # amanecer después del ocaso
    ("ruido_proceso", -0.1),
])
def test_config_invalida_falla(datos_clima, cambio):
    d = copy.deepcopy(datos_clima)
    d[cambio[0]] = cambio[1]
    with pytest.raises(ValueError):
        ConfigClima.desde_dict(d)


def test_viento_no_estacionario_falla(datos_clima):
    d = copy.deepcopy(datos_clima)
    d["viento"]["phi"] = 1.0
    with pytest.raises(ValueError):
        ConfigClima.desde_dict(d)


def test_irradiancia_cero_de_noche_y_nunca_negativa(cfg):
    c = clima(cfg)
    for paso in range(96 * 3):
        hora = (paso % 96) * 0.25
        c.avanzar(hora)
        assert c.irradiancia_wm2 >= 0.0
        if hora <= cfg.hora_amanecer or hora >= cfg.hora_ocaso:
            assert c.irradiancia_wm2 == 0.0


def test_mediodia_despejado_cerca_del_maximo(cfg):
    """Con cielo despejado y sin ruido, la irradiancia al mediodía es I_max (sin(π/2) = 1)."""
    c = clima(cfg)
    c.nubosidad = 0
    assert c.sol(12.0) == pytest.approx(1.0)
    assert c.sol(6.0) == 0.0 and c.sol(18.0) == 0.0
    assert cfg.irradiancia_max_wm2 * c.sol(12.0) * cfg.nub_factores[0] == pytest.approx(1000.0)


def test_frecuencias_empiricas_convergen_a_la_distribucion_estacionaria(cfg):
    """Propiedad de la cadena de Markov: la fracción de tiempo en cada estado -> π (π P = π)."""
    pi = distribucion_estacionaria(np.array(cfg.nub_matriz))
    assert pi.sum() == pytest.approx(1.0) and np.allclose(pi @ np.array(cfg.nub_matriz), pi)
    c = clima(cfg, semilla=5)
    n = 40000
    conteo = np.zeros(len(pi))
    for _ in range(n):
        c.avanzar(12.0)
        conteo[c.nubosidad] += 1
    assert np.allclose(conteo / n, pi, atol=0.02)


def test_viento_nunca_negativo_y_media_cercana(cfg):
    c = clima(cfg, semilla=3)
    v = []
    for _ in range(20000):
        c.avanzar(12.0)
        v.append(c.viento_ms)
    assert min(v) >= 0.0
    assert np.mean(v) == pytest.approx(cfg.viento_media_ms, abs=0.3)


def test_curva_solar_monotona_y_acotada(cfg):
    c = clima(cfg)
    p = [c.potencia_solar_kw(i, 200.0) for i in range(0, 1300, 100)]
    assert p == sorted(p) and p[0] == 0.0 and max(p) == 200.0


def test_curva_eolica_arranque_cubica_nominal_y_corte(cfg):
    c = clima(cfg)
    assert c.potencia_eolica_kw(cfg.eolica_arranque_ms - 0.1, 150.0) == 0.0
    assert c.potencia_eolica_kw(cfg.eolica_nominal_ms, 150.0) == 150.0
    assert c.potencia_eolica_kw(cfg.eolica_corte_ms, 150.0) == 150.0
    assert c.potencia_eolica_kw(cfg.eolica_corte_ms + 1, 150.0) == 0.0   # protección por viento extremo
    vs = np.linspace(cfg.eolica_arranque_ms, cfg.eolica_nominal_ms, 20)
    p = [c.potencia_eolica_kw(v, 150.0) for v in vs]
    assert p == sorted(p) and p[0] == pytest.approx(0.0)
