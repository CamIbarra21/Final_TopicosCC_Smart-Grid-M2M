"""Experimentos: configuraciones, métricas, estadística, reproducibilidad y gráficos (todo sin pantalla)."""
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from experiments.configuraciones import SUITES, Configuracion
from experiments.ejecucion import construir_config, correr_episodio, ejecutar
from experiments.estadistica import (intervalo_confianza, prueba_pareada, pruebas_contra_referencia,
                                     resumen_por_configuracion)
from experiments.metricas import ETIQUETAS
from experiments.run_experiments import correr_suite


# --- configuraciones --------------------------------------------------------------------------
def test_toda_referencia_existe_en_su_suite_y_los_nombres_son_unicos():
    for nombre, fabrica in SUITES.items():
        confs = fabrica()
        nombres = [c.nombre for c in confs]
        assert len(set(nombres)) == len(nombres), nombre
        for c in confs:
            assert c.referencia is None or c.referencia in nombres, (nombre, c.nombre)


def test_las_suites_cubren_gamma_y_ruido_del_enunciado():
    gammas = {c.gamma for c in SUITES["gamma"]() if c.bateria == "E2"}
    assert gammas == {0.5, 0.9, 0.99}
    sigmas = {c.sigma_real for c in SUITES["ruido"]() if c.flota == "E3"}
    assert len(sigmas) >= 3                                   # bajo / medio / alto


def test_los_cambios_de_config_se_aplican_sin_tocar_el_escenario_base():
    conf = Configuracion("x", escenario="default", mult_demanda=2.0, sigma_real=0.4)
    c0 = construir_config(Configuracion("y"), 1)
    c1 = construir_config(conf, 7)
    assert c1.semilla == 7
    assert c1.extra["movilidad"]["lambda_base_por_hora"] == pytest.approx(2 * c0.extra["movilidad"]["lambda_base_por_hora"])
    assert c1.extra["ruido"]["lectura_cola"] == 0.4
    assert construir_config(Configuracion("z"), 1).extra["ruido"]["lectura_cola"] == c0.extra["ruido"]["lectura_cola"]


# --- métricas -----------------------------------------------------------------------------------
def test_un_episodio_produce_todas_las_metricas_y_son_coherentes():
    fila, tray = correr_episodio(Configuracion("e", bateria="E2", flota="E3", escenario="congestion"), 3, trayectoria=True)
    for m in ETIQUETAS:
        assert m in fila and np.isfinite(fila[m]), m
    assert 0.0 <= fila["autoconsumo"] <= 1.0 and fila["ciclos_bateria"] >= 0.0
    assert 0.0 <= fila["entropia_media"] <= np.log2(3) + 1e-9
    esperado = (fila["costo_neto_red"] + 5.0 * fila["ens_kwh"] + 20.0 * fila["ve_perdidos"] + 1.0 * fila["espera_total_pasos"])
    assert fila["costo_total"] == pytest.approx(esperado)         # pesos de config/default.json → experimentos
    assert fila["bienestar"] == pytest.approx(-fila["costo_total"])
    assert len(tray) == 96 and tray["soc_medio"].between(0.2 - 1e-6, 0.9 + 1e-6).all()


def test_sin_pomdp_la_entropia_es_cero():
    fila, _ = correr_episodio(Configuracion("e1"), 3)
    assert fila["entropia_media"] == 0.0


# --- estadística --------------------------------------------------------------------------------
def test_intervalo_de_confianza_coincide_con_scipy():
    x = np.array([1.0, 2.0, 4.0, 7.0, 11.0])
    lo, hi = intervalo_confianza(x)
    esperado = stats.t.interval(0.95, len(x) - 1, loc=x.mean(), scale=stats.sem(x))
    assert (lo, hi) == pytest.approx(esperado)
    assert intervalo_confianza(np.array([3.0, 3.0, 3.0])) == (3.0, 3.0)


def test_t_pareada_detecta_una_mejora_clara_y_no_inventa_diferencias():
    rng = np.random.default_rng(0)
    base = rng.normal(100, 20, 30)
    mejor = base - 10 + rng.normal(0, 1, 30)
    r = prueba_pareada(mejor, base)
    assert r["p"] < 1e-6 and r["dif_media"] == pytest.approx(-10, abs=1.0) and r["d_cohen"] < -3
    ruido = prueba_pareada(base + rng.normal(0, 5, 30), base)
    assert ruido["p"] > 0.05
    assert prueba_pareada(base, base)["p"] == 1.0                    # idénticos: sin diferencia


def test_pruebas_alinean_los_episodios_por_semilla():
    df = pd.DataFrame({"config": ["A"] * 3 + ["B"] * 3, "semilla": [1, 2, 3, 3, 2, 1],      # B desordenada a propósito
                       "x": [10.0, 20.0, 30.0, 31.0, 21.0, 11.0]})
    p = pruebas_contra_referencia(df, {"A": None, "B": "A"}, ["x"]).iloc[0]
    assert p["dif_media"] == pytest.approx(1.0)                       # cada B es A + 1 con la misma semilla


# --- reproducibilidad y salidas -----------------------------------------------------------------
def test_los_episodios_se_repiten_y_el_resultado_no_depende_de_los_procesos():
    confs = SUITES["gamma"]()[:2]
    a = ejecutar(confs, [5, 6], workers=1)
    b = ejecutar(confs, [5, 6], workers=1)
    c = ejecutar(confs, [5, 6], workers=2)
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(a, c)


def test_todas_las_configuraciones_comparten_las_mismas_semillas(tmp_path):
    res = correr_suite("gamma", 2, 100, 1, tmp_path, con_graficos=False)
    df = res["df"]
    por_config = df.groupby("config")["semilla"].apply(lambda s: tuple(sorted(s)))
    assert por_config.nunique() == 1 and por_config.iloc[0] == (100, 101)


def test_la_suite_escribe_csv_pruebas_manifiesto_log_y_graficos(tmp_path):
    res = correr_suite("gamma", 2, 100, 1, tmp_path, con_graficos=True)
    carpeta = tmp_path / "gamma"
    for nombre in ("episodios.csv", "resumen.csv", "pruebas_t.csv", "manifiesto.json", "log.txt"):
        assert (carpeta / nombre).stat().st_size > 0, nombre
    pngs = list(carpeta.glob("*.png"))
    assert len(pngs) >= 5 and all(p.stat().st_size > 1000 for p in pngs)
    assert len(pd.read_csv(carpeta / "episodios.csv")) == 4 * 2
    import json
    man = json.loads((carpeta / "manifiesto.json").read_text(encoding="utf-8"))
    assert man["semillas"] == [100, 101] and man["episodios_por_config"] == 2
    assert set(res["pruebas"]["config"]) == {"E2_g0.5", "E2_g0.9", "E2_g0.99"}


def test_el_cli_corre_en_headless_y_no_carga_pygame():
    codigo = ("import sys; from experiments.run_experiments import main; "
              "main(['--episodios','1','--headless','--workers','1','--sin-graficos','--salida',sys.argv[1]]); "
              "assert 'pygame' not in sys.modules")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run([sys.executable, "-c", codigo, d], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-800:]
