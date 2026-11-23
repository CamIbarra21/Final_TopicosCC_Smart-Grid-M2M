"""Pruebas de la tarifa externa por franja."""
import copy

import pytest

from core.config import RUTA_DEFAULT, cargar_config
from env.tarifas import ConfigTarifas, Tarifas


@pytest.fixture(scope="module")
def datos():
    return cargar_config(RUTA_DEFAULT).extra["tarifas"]


@pytest.fixture
def tarifas(datos):
    return Tarifas(ConfigTarifas.desde_dict(datos))


def test_franja_a_nivel(tarifas):
    assert tarifas.nivel(3.0) == "valle"
    assert tarifas.nivel(6.0) == "normal"       # borde: [6, 18)
    assert tarifas.nivel(12.0) == "normal"
    assert tarifas.nivel(20.0) == "pico"
    assert tarifas.nivel(23.75) == "normal"


def test_valle_menor_que_normal_menor_que_pico(tarifas):
    v, n, p = (tarifas.tarifa(h).precio_compra for h in (3.0, 12.0, 20.0))
    assert v < n < p


def test_precio_de_venta_menor_que_el_de_compra(tarifas):
    t = tarifas.tarifa(20.0)
    assert 0 < t.precio_venta < t.precio_compra


def test_cambio_de_tarifa_multiplica(tarifas):
    base = tarifas.tarifa(20.0)
    x2 = tarifas.tarifa(20.0, mult=2.0)
    assert x2.precio_compra == pytest.approx(2 * base.precio_compra)
    assert x2.nivel == base.nivel


@pytest.mark.parametrize("mutar", [
    lambda d: d["tramos"].pop(),                                    # hueco al final
    lambda d: d["tramos"].append({"desde": 5, "hasta": 7, "nivel": "pico"}),   # solape
    lambda d: d["precio_compra"].update(valle=2.0),                 # valle más caro que pico
    lambda d: d["tramos"][0].update(nivel="extra"),
    lambda d: d.update(factor_venta=1.5),
])
def test_config_invalida_falla(datos, mutar):
    d = copy.deepcopy(datos)
    mutar(d)
    with pytest.raises(ValueError):
        ConfigTarifas.desde_dict(d)
