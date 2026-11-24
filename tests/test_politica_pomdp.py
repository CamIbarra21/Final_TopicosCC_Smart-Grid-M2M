"""Política E3 (POMDP de la flota): modelo, QMDP, sensor de las estaciones y episodio completo."""
import inspect
from pathlib import Path

import numpy as np
import pytest

import agents.flota as modulo_flota
from core.acl import Performative as P
from core.config import RUTA_DEFAULT, cargar_config
from decision.flota_pomdp import ConfigPOMDPFlota, ModeloCongestion, PoliticaFlotaPOMDP, matriz_transicion
from env.movilidad import ConfigMovilidad
from policies.base import ObsFlota
from sim.construir import construir_sistema

CFG = cargar_config(RUTA_DEFAULT)
CONGESTION = cargar_config(Path("config/escenario_congestion.json"))
MOV = ConfigMovilidad.desde_dict(CFG.extra["movilidad"])
PASO_MIN = CFG.tiempo.minutos_por_paso


def cfg_pomdp(**cambios) -> ConfigPOMDPFlota:
    return ConfigPOMDPFlota.desde_dict(CFG.extra["politica_pomdp"]).con(**cambios)


def politica(**cambios) -> PoliticaFlotaPOMDP:
    return PoliticaFlotaPOMDP(cfg_pomdp(**cambios), MOV, PASO_MIN)


# --- modelo ------------------------------------------------------------------------------------
def test_las_transiciones_son_estocasticas_y_el_pico_empuja_hacia_arriba():
    c = cfg_pomdp()
    fuera, pico = matriz_transicion(c, 0.0), matriz_transicion(c, 1.0)
    for T in (fuera, pico):
        assert T.sum(axis=1) == pytest.approx(1.0) and (T >= 0).all()
    assert pico[1, 2] > fuera[1, 2] and pico[1, 0] < fuera[1, 0]          # en pico se llena más y se vacía menos
    assert fuera[1, 1] == pytest.approx(c.persistencia)


def test_ir_a_una_estacion_libre_vale_mas_que_a_una_saturada():
    m = politica().modelo
    assert m.q_ir[0] > m.q_ir[1] > m.q_ir[2]
    assert m.q_esperar.shape == (3, 96)


def test_la_configuracion_se_valida():
    base = dict(CFG.extra["politica_pomdp"])
    for malo in (dict(base, gamma=1.0), dict(base, espera_pasos=[0, 1]), dict(base, prob_abandono=[0, 0.1, 1.5]),
                 dict(base, descartar_peores="si")):
        with pytest.raises(ValueError):
            ConfigPOMDPFlota.desde_dict(malo)


# --- QMDP --------------------------------------------------------------------------------------
def obs(creencias, distancias=None, franja=40):
    return ObsFlota(0.3, franja * 0.25, distancias or {"A": 100.0, "B": 300.0}, franja=franja, creencias=creencias)


def test_sin_informacion_elige_la_mas_cercana():
    assert politica().ordenar_estaciones(obs(None)) == ["A", "B"]
    assert politica().ordenar_estaciones(obs({"A": (1 / 3,) * 3, "B": (1 / 3,) * 3})) == ["A", "B"]


def test_con_la_cercana_saturada_y_la_lejana_libre_prefiere_la_lejana():
    b = {"A": (0.0, 0.0, 1.0), "B": (1.0, 0.0, 0.0)}
    assert politica().ordenar_estaciones(obs(b)) == ["B", "A"]


def test_si_la_cercana_esta_libre_se_queda_con_ella():
    b = {"A": (1.0, 0.0, 0.0), "B": (1.0, 0.0, 0.0)}
    assert politica().ordenar_estaciones(obs(b)) == ["A", "B"]


def test_qmdp_pondera_por_la_creencia_no_por_el_estado_mas_probable():
    """A: 60 % libre / 40 % saturada; B: media segura. El valor esperado de A decide, no su moda."""
    p = politica()
    q = p.valores(obs({"A": (0.6, 0.0, 0.4), "B": (0.0, 1.0, 0.0)}, {"A": 0.0, "B": 0.0}))
    m = p.modelo
    assert q["A"][0] == pytest.approx(0.6 * m.q_ir[0] + 0.4 * m.q_ir[2])
    assert q["B"][0] == pytest.approx(m.q_ir[1])


def test_descartar_peores_deja_a_la_flota_esperando_cuando_todo_esta_saturado():
    b = {"A": (0.0, 0.0, 1.0), "B": (0.0, 0.0, 1.0)}
    assert politica(descartar_peores=True).ordenar_estaciones(obs(b)) == []
    assert len(politica(descartar_peores=False).ordenar_estaciones(obs(b))) == 2     # por defecto intenta todas


def test_el_modelo_se_comparte_y_se_resuelve_una_vez_por_politica():
    p = politica()
    assert isinstance(p.modelo, ModeloCongestion) and p.usa_informacion is True


# --- sensor de la estación ------------------------------------------------------------------------
def test_la_lectura_de_la_estacion_acierta_con_frecuencia_1_menos_sigma():
    s = construir_sistema(CFG)
    rng = np.random.default_rng(5)
    n = 4000
    lecturas = [s.entorno.percibir_lectura_cola(1, rng) for _ in range(n)]
    sigma = CFG.extra["ruido"]["lectura_cola"]
    assert np.mean(np.array(lecturas) == 1) == pytest.approx(1 - sigma, abs=0.03)


def test_la_congestion_real_depende_de_la_ocupacion_propia():
    s = construir_sistema(CFG)
    est = s.plataforma.agents["Est_1"]                       # 3 puertos, max_cola 6
    assert est.congestion_real() == 0
    est.en_carga = [object()] * 3
    assert est.congestion_real() == 1                        # puertos llenos, sin cola
    est.cola = [object()] * 2
    assert est.congestion_real() == 2                        # 5 de 6: saturada


# --- integración ----------------------------------------------------------------------------------
def correr(config, flota, dias=1, **kw):
    s = construir_sistema(config, politica_flota=flota, registrar_traza=True, **kw)
    s.run_pasos(96 * dias)
    return s


def test_e1_no_genera_consultas_y_e3_consulta_a_cada_estacion_cada_paso():
    e1, e3 = correr(CFG, "E1"), correr(CFG, "E3")
    consultas = lambda s: [t for t in s.plataforma.traza if t[3] == P.REQUEST.value and t[4] == "estado_cola"]
    assert consultas(e1) == []
    assert len(consultas(e3)) == 3 * 3 * 96                  # 3 flotas × 3 estaciones × 96 pasos


def test_e1_queda_identico_a_antes_de_la_etapa():
    assert correr(CFG, None).resumen() == correr(CFG, "E1").resumen()


def test_e3_es_determinista_y_cumple_el_balance():
    a, b = correr(CFG, "E3"), correr(CFG, "E3")
    assert a.resumen() == b.resumen()
    df = a.dataframe()
    balance = df["generacion_kwh"] - df["curtailment_kwh"] + df["importacion_kwh"] \
        - (df["consumo_kwh"] - df["ens_kwh"] + df["exportacion_kwh"])
    assert balance.abs().max() < 1e-6


def test_las_creencias_se_llenan_solo_por_mensajes_y_la_entropia_esta_acotada():
    s = correr(CFG, "E3")
    est = s.plataforma.agents["Flota_1"].estado_publico()
    assert set(est["creencias"]) == {"Est_1", "Est_2", "Est_3"}
    for b in est["creencias"].values():
        assert sum(b) == pytest.approx(1.0)
    assert 0.0 < est["entropia_media"] < np.log2(3)
    # Descentralización: la flota jamás toca el objeto de una estación.
    codigo = inspect.getsource(modulo_flota)
    assert "EstacionCargaAgent" not in codigo and "platform.agents" not in codigo


def test_la_creencia_sigue_a_la_congestion_real_mejor_que_el_azar():
    """En el escenario con una estación chica, la creencia de la flota acierta el nivel real más que el 33 % del azar."""
    s = construir_sistema(CONGESTION, politica_flota="E3")
    flota, est = s.plataforma.agents["Flota_1"], s.plataforma.agents["Est_1"]
    aciertos = 0
    for _ in range(96):
        s.run_pasos(1)
        aciertos += int(np.argmax(flota.creencias["Est_1"]) == est.congestion_real())
    assert aciertos / 96 > 0.5


def test_en_el_escenario_de_congestion_e3_no_empeora_a_e1_en_espera_ni_en_perdidos():
    """Comparación con tolerancia: es una afirmación sobre el efecto esperado, no sobre una semilla afortunada."""
    e1 = [correr(CONGESTION.con_semilla(k), "E1").resumen() for k in (1, 2, 3)]
    e3 = [correr(CONGESTION.con_semilla(k), "E3").resumen() for k in (1, 2, 3)]
    m = lambda xs, k: np.mean([x[k] for x in xs])
    print(f"\nespera media (pasos): E1 {m(e1, 'espera_media_pasos'):.2f} | E3 {m(e3, 'espera_media_pasos'):.2f}; "
          f"VE perdidos: E1 {m(e1, 've_perdidos'):.1f} | E3 {m(e3, 've_perdidos'):.1f}")
    assert m(e3, "espera_media_pasos") <= m(e1, "espera_media_pasos") * 1.05
    assert m(e3, "ve_perdidos") <= m(e1, "ve_perdidos") + 2


def test_politica_de_flota_desconocida_da_error_claro():
    with pytest.raises(ValueError, match="E3"):
        construir_sistema(CFG, politica_flota="E9")
