"""Pruebas de la red: validación del árbol, balance de energía y saturación de líneas."""
import copy

import numpy as np
import pytest

from core.config import RUTA_DEFAULT, cargar_config
from env.red import ConfigRed, Red


@pytest.fixture(scope="module")
def datos_red():
    return cargar_config(RUTA_DEFAULT).extra["red"]


@pytest.fixture
def red(datos_red):
    return Red(ConfigRed.desde_dict(datos_red))


def mini(lineas, nodos=None):
    nodos = nodos or [("R", "externa"), ("B", "barra"), ("G", "generador"), ("E1", "estacion"), ("E2", "estacion")]
    return {
        "nodos": [{"nombre": n, "tipo": t, "pos": [0, 0]} for n, t in nodos],
        "lineas": [{"a": a, "b": b, "capacidad_kw": c} for a, b, c in lineas],
        "carga_base_kw": {},
    }


LINEAS_OK = [("R", "B", 100), ("B", "G", 100), ("B", "E1", 60), ("B", "E2", 60)]


def test_red_valida_se_construye():
    assert Red(ConfigRed.desde_dict(mini(LINEAS_OK))).raiz == "R"


@pytest.mark.parametrize("lineas,nodos,msg", [
    (LINEAS_OK + [("G", "E1", 50)], None, "N-1"),                          # ciclo
    (LINEAS_OK[:-1], None, "N-1"),                                          # nodo suelto
    ([("R", "B", 100), ("B", "G", 100), ("E1", "E2", 60), ("E2", "E1", 60)], None, "conexa"),  # dos componentes
    (LINEAS_OK, [("R", "externa"), ("B", "barra"), ("G", "generador"), ("E1", "estacion"), ("E1", "estacion")],
     "duplicado"),
    (LINEAS_OK, [("R", "externa"), ("B", "externa"), ("G", "generador"), ("E1", "estacion"), ("E2", "estacion")],
     "exactamente un nodo"),
    ([("R", "B", 100), ("B", "G", 100), ("B", "E1", 60), ("B", "X", 60)], None, "inexistente"),
])
def test_topologia_invalida_falla(lineas, nodos, msg):
    with pytest.raises(ValueError, match=msg):
        Red(ConfigRed.desde_dict(mini(lineas, nodos)))


def test_capacidad_no_positiva_falla():
    with pytest.raises(ValueError):
        ConfigRed.desde_dict(mini([("R", "B", 0), ("B", "G", 100), ("B", "E1", 60), ("B", "E2", 60)]))


def test_la_red_por_defecto_es_un_arbol_con_16_nodos(red):
    assert len(red.nodos) == 16 and len(red.lineas) == 15 and red.raiz == "Red_Externa"


def test_sin_saturacion_no_hay_energia_no_servida_ni_recorte():
    red = Red(ConfigRed.desde_dict(mini(LINEAS_OK)))
    r = red.despachar({"G": 80.0, "E1": -30.0, "E2": -20.0})
    assert r.saturadas == [] and r.no_servida_kw == {} and r.curtailment_kw == {}
    assert r.exportacion_kw == pytest.approx(30.0) and r.importacion_kw == 0.0


def test_el_deficit_se_importa_de_la_red_externa():
    red = Red(ConfigRed.desde_dict(mini(LINEAS_OK)))
    r = red.despachar({"G": 10.0, "E1": -50.0, "E2": -40.0})
    assert r.importacion_kw == pytest.approx(80.0) and r.total_no_servida_kw == 0.0


def test_linea_saturada_deja_demanda_sin_servir_solo_en_su_subarbol():
    red = Red(ConfigRed.desde_dict(mini(LINEAS_OK)))
    r = red.despachar({"E1": -90.0, "E2": -20.0})      # E1 pide 90 kW por una línea de 60
    assert r.saturadas == ["E1"]
    assert r.no_servida_kw == {"E1": pytest.approx(30.0)}   # apagón local solo en E1
    assert r.importacion_kw == pytest.approx(80.0)          # 60 + 20 efectivamente servidos


def test_barra_saturada_reparte_la_falta_proporcional_a_la_demanda(red):
    r = red.despachar({"Est_1": -150.0, "Est_2": -150.0, "Est_3": -150.0, "Ciudad": -100.0})
    # Barra_Mov admite 300 kW y las 3 estaciones piden 450: faltan 150, 50 por estación
    assert r.saturadas == ["Barra_Mov"]
    assert {k: round(v, 6) for k, v in r.no_servida_kw.items()} == {"Est_1": 50.0, "Est_2": 50.0, "Est_3": 50.0}
    assert "Ciudad" not in r.no_servida_kw


def test_superavit_sobre_la_capacidad_se_recorta_a_los_generadores(red):
    r = red.despachar({"Gen_Solar_1": 200.0, "Gen_Solar_2": 200.0, "Gen_Solar_3": 200.0, "Gen_Eolico_1": 150.0})
    # 750 kW sobre una barra de 450: se recortan 300 kW, proporcional al aporte de cada generador
    assert r.flujos_kw["Barra_Gen"] == pytest.approx(450.0)
    assert r.total_curtailment_kw == pytest.approx(300.0)
    assert r.curtailment_kw["Gen_Solar_1"] == pytest.approx(300.0 * 200 / 750)
    assert r.exportacion_kw == pytest.approx(450.0)


def test_balance_de_energia_con_inyecciones_aleatorias(red):
    """Invariantes en 300 casos: exportación − importación = Σ inyecciones − recorte + no servida,
    y ninguna línea supera su capacidad."""
    rng = np.random.default_rng(0)
    nombres = [n for n in red.nodos if red.nodos[n].tipo in ("generador", "bateria", "estacion", "ciudad")]
    for _ in range(300):
        inj = {n: float(rng.uniform(-200, 200)) for n in nombres}
        r = red.despachar(inj)
        esperado = sum(inj.values()) - r.total_curtailment_kw + r.total_no_servida_kw
        assert r.exportacion_kw - r.importacion_kw == pytest.approx(esperado, abs=1e-6)
        assert all(abs(f) <= red.lineas[h].capacidad_kw + 1e-6 for h, f in r.flujos_kw.items())
        assert all(v >= 0 for v in r.no_servida_kw.values()) and all(v >= 0 for v in r.curtailment_kw.values())


def test_inyeccion_en_nodo_invalido_falla(red):
    with pytest.raises(ValueError):
        red.despachar({"NoExiste": 1.0})
    with pytest.raises(ValueError):
        red.despachar({"Red_Externa": 1.0})   # la red externa es el slack, no se le inyecta


def test_carga_base_de_la_ciudad_interpola_y_es_periodica(red):
    assert red.carga_base_kw("Ciudad", 0.0) == pytest.approx(60.0)
    assert red.carga_base_kw("Ciudad", 19.0) == pytest.approx(200.0)
    assert red.carga_base_kw("Ciudad", 19.5) == pytest.approx(195.0)   # entre 200 (19 h) y 190 (20 h)
    assert red.carga_base_kw("Ciudad", 23.5) == pytest.approx(67.5)    # entre 75 (23 h) y 60 (0 h)
    with pytest.raises(KeyError):
        red.carga_base_kw("Est_1", 0.0)


def test_perfil_de_carga_debe_tener_24_valores(datos_red):
    d = copy.deepcopy(datos_red)
    d["carga_base_kw"]["Ciudad"] = [1.0] * 23
    with pytest.raises(ValueError):
        ConfigRed.desde_dict(d)
