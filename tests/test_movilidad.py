"""Pruebas de movilidad: Poisson no homogéneo con picos de tráfico y SoC ~ Beta."""
import numpy as np
import pytest

from core.config import RUTA_DEFAULT, cargar_config
from core.rng import rng_para
from env.movilidad import ConfigMovilidad, Movilidad


@pytest.fixture
def mov():
    cfg = ConfigMovilidad.desde_dict(cargar_config(RUTA_DEFAULT).extra["movilidad"])
    return Movilidad(cfg, rng_para(1, "env.movilidad"), minutos_por_paso=15)


def test_picos_de_manana_y_tarde_superan_a_la_madrugada(mov):
    assert mov.lambda_hora(8.0) > 2 * mov.lambda_hora(3.0)
    assert mov.lambda_hora(19.0) > 2 * mov.lambda_hora(3.0)
    assert mov.lambda_hora(19.0) > mov.lambda_hora(13.0)


def test_lambda_paso_es_una_fraccion_de_la_tasa_horaria(mov):
    assert mov.lambda_paso(8.0) == pytest.approx(mov.lambda_hora(8.0) * 15 / 60)
    assert mov.lambda_paso(8.0, mult=2.0) == pytest.approx(2 * mov.lambda_paso(8.0))


def test_media_muestral_de_poisson_coincide_con_lambda(mov):
    """E[N] = λ: con 20 000 pasos al pico, la media debe caer a ≤ 3σ/√n de λ."""
    lam = mov.lambda_paso(19.0)
    n = 20000
    media = np.mean([mov.muestrear_llegadas(19.0)["Flota_1"] for _ in range(n)])
    assert abs(media - lam) < 3 * np.sqrt(lam / n)


def test_pico_trafico_multiplica_las_llegadas(mov):
    n = 10000
    base = np.mean([mov.muestrear_llegadas(8.0)["Flota_1"] for _ in range(n)])
    pico = np.mean([mov.muestrear_llegadas(8.0, 3.0)["Flota_1"] for _ in range(n)])
    assert pico == pytest.approx(3 * base, rel=0.08)


def test_multiplicador_por_zona(mov):
    n = 8000
    s = [mov.muestrear_llegadas(19.0, {"Flota_2": 4.0}) for _ in range(n)]
    assert np.mean([x["Flota_2"] for x in s]) > 3 * np.mean([x["Flota_1"] for x in s])


def test_soc_inicial_en_el_intervalo_abierto_y_media_beta(mov):
    soc = mov.soc_inicial(20000)
    assert all(0.0 < s < 1.0 for s in soc)
    a, b = mov.cfg.soc_a, mov.cfg.soc_b
    assert np.mean(soc) == pytest.approx(a / (a + b), abs=0.01)  # media de Beta(a, b)


def test_distancia_circular_en_la_medianoche(mov):
    """Un pico a las 23:30 influiría en las 0:30; la distancia entre horas es circular."""
    assert mov.lambda_hora(0.0) == pytest.approx(mov.lambda_hora(24.0 - 1e-12), rel=1e-6)
