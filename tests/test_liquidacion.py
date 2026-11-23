"""Pruebas de la liquidación física: balance de energía, apagón local, exportación e importación."""
import pytest

from core.config import RUTA_DEFAULT, cargar_config
from sim.construir import construir_sistema
from tests.test_contract_net import armar


def test_balance_de_energia_en_cada_paso_de_un_dia_completo():
    s = construir_sistema(cargar_config(RUTA_DEFAULT))
    s.run_pasos(96)
    df = s.dataframe()
    assert len(df) == 96
    # generación − recorte + importación = consumo − no servida + exportación
    izq = df.generacion_kwh - df.curtailment_kwh + df.importacion_kwh
    der = df.consumo_kwh - df.ens_kwh + df.exportacion_kwh
    assert (izq - der).abs().max() < 1e-9


def test_linea_saturada_deja_energia_no_servida_y_solo_en_ese_subarbol():
    p, _ = armar()
    p.mercado.medidores.escribir("Est_1", -400.0)       # la línea de Est_1 admite 150 kW
    p.run_pasos(1)
    fila = p.mercado.liquidacion.registro[0]
    assert fila["ens_kwh"] == pytest.approx((400 - 150) * 0.25)
    assert list(fila["ens_por_nodo"]) == ["Est_1"] and fila["lineas_saturadas"] == 1
    assert fila["importacion_kwh"] == pytest.approx(150 * 0.25)


def test_excedente_se_exporta_y_se_paga_a_precio_de_venta():
    p, _ = armar()
    p.mercado.medidores.escribir("Gen_Solar_1", 100.0)
    p.run_pasos(1)
    fila = p.mercado.liquidacion.registro[0]
    assert fila["exportacion_kwh"] == pytest.approx(25.0) and fila["importacion_kwh"] == 0
    assert fila["ingreso_exportacion"] == pytest.approx(25.0 * 0.35 * 0.5)     # valle × factor_venta


def test_excedente_sobre_la_capacidad_de_la_linea_se_recorta():
    p, _ = armar()
    p.mercado.medidores.escribir("Gen_Solar_1", 300.0)  # la línea admite 220 kW
    p.run_pasos(1)
    fila = p.mercado.liquidacion.registro[0]
    assert fila["curtailment_kwh"] == pytest.approx(80 * 0.25)
    assert fila["exportacion_kwh"] == pytest.approx(220 * 0.25)


def test_los_medidores_se_limpian_cada_paso():
    p, _ = armar()
    p.mercado.medidores.escribir("Gen_Solar_1", 100.0)
    p.run_pasos(2)
    r = p.mercado.liquidacion.registro
    assert r[0]["exportacion_kwh"] > 0 and r[1]["exportacion_kwh"] == 0
