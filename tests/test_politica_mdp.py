"""Política E2 (MDP de la batería): modelo, VI = PI, efecto de γ, decisiones y episodio completo."""
import dataclasses

import numpy as np
import pytest

from core.config import RUTA_DEFAULT, cargar_config
from decision.bateria_mdp import (CARGAR, DESCARGAR, MANTENER, ConfigMDPBateria, ParamsBateria, PoliticaBateriaMDP,
                                  construir_mdp_bateria, resolver)
from decision.mdp import policy_iteration, value_iteration
from env.tarifas import ConfigTarifas
from policies.base import ObsBateria
from sim.construir import construir_sistema

CFG = cargar_config(RUTA_DEFAULT)
TARIFAS = ConfigTarifas.desde_dict(CFG.extra["tarifas"])
PARAMS = ParamsBateria(250.0, 120.0, 0.95, 0.2, 0.9, 0.25)


def cfg_mdp(**cambios) -> ConfigMDPBateria:
    d = dict(CFG.extra["politica_mdp"], **cambios)
    return ConfigMDPBateria.desde_dict(d)


def obs(soc=0.5, franja=68, nivel="normal", tarifa=0.60, **kw) -> ObsBateria:
    base = dict(soc=soc, capacidad_kwh=250.0, potencia_kw=120.0, eficiencia=0.95, soc_min=0.2, soc_max=0.9, dt_h=0.25,
                hora=franja * 0.25, franja=franja, nivel_tarifa=nivel, tarifa_compra=tarifa, precio_venta_red=tarifa * 0.5)
    base.update(kw)
    return ObsBateria(**base)


def test_el_modelo_tiene_3168_estados_y_matrices_estocasticas():
    m = construir_mdp_bateria(PARAMS, TARIFAS, cfg_mdp())
    assert m.mdp.n_estados == 11 * 3 * 96 == 3168 and m.mdp.n_acciones == 3
    assert m.delta_kwh == pytest.approx(25.0)                # 1 nivel de SoC = 25 kWh con 250 kWh y 11 niveles
    assert (m.nivel_min, m.nivel_max) == (2, 9)               # reserva 20 % y tope 90 %
    for t in m.mdp.T:                                         # MDP.__post_init__ ya exige filas que suman 1
        assert t.nnz <= 3 * m.mdp.n_estados


def test_las_acciones_que_violan_la_reserva_o_el_tope_son_invalidas():
    m = construir_mdp_bateria(PARAMS, TARIFAS, cfg_mdp())
    valid = m.mdp.valid
    assert not valid[m.indice(2, 0, 0), DESCARGAR] and valid[m.indice(3, 0, 0), DESCARGAR]
    assert not valid[m.indice(9, 0, 0), CARGAR] and valid[m.indice(8, 0, 0), CARGAR]
    assert valid[:, MANTENER].all()


@pytest.mark.parametrize("gamma", [0.5, 0.9, 0.99])
def test_value_iteration_y_policy_iteration_dan_lo_mismo_en_la_bateria(gamma):
    mdp = construir_mdp_bateria(PARAMS, TARIFAS, cfg_mdp(gamma=gamma)).mdp
    vi, pi = value_iteration(mdp, 1e-10), policy_iteration(mdp)
    assert vi.V == pytest.approx(pi.V, abs=1e-5)
    # Cada política es óptima respecto al V del otro (las diferencias solo pueden ser empates).
    filas = np.arange(mdp.n_estados)
    assert vi.Q[filas, pi.politica] == pytest.approx(vi.Q.max(axis=1), abs=1e-5)


def test_gamma_chico_es_miope_y_gamma_grande_prepara_el_pico():
    """A las 17:00 (tarifa normal, el pico empieza a las 18:00): γ=0,5 no carga; γ=0,99 sí, para vender en el pico."""
    def accion(gamma):
        modelo = construir_mdp_bateria(PARAMS, TARIFAS, cfg_mdp(gamma=gamma))
        return int(resolver(modelo).politica[modelo.indice(5, 1, 68)])

    assert accion(0.5) != CARGAR
    assert accion(0.99) == CARGAR


def test_el_pico_vende_y_el_valle_con_poco_horizonte_no_carga():
    modelo = construir_mdp_bateria(PARAMS, TARIFAS, cfg_mdp(gamma=0.99))
    sol = resolver(modelo)
    assert sol.politica[modelo.indice(6, 2, 76)] == DESCARGAR                       # 19:00, pico
    assert sol.politica[modelo.indice(modelo.nivel_min, 2, 76)] == MANTENER         # sin energía sobre la reserva no vende


def test_la_nubosidad_no_es_parte_del_estado_ni_de_lo_que_ve_la_politica():
    """La nube solo afecta a la batería vía el precio, que ya está en S (decisión de docs/mdp_pomdp.md §1.2)."""
    campos = {f.name for f in dataclasses.fields(ObsBateria)}
    assert not any(p in c for c in campos for p in ("nube", "irradiancia", "clima"))
    m1 = construir_mdp_bateria(PARAMS, TARIFAS, cfg_mdp())
    m2 = construir_mdp_bateria(PARAMS, TARIFAS, cfg_mdp())
    assert m1.mdp.n_estados == 11 * 3 * 96
    assert (resolver(m1).politica == resolver(m2).politica).all()


def test_decide_cargar_antes_del_pico_con_precio_maximo_razonable():
    pol = PoliticaBateriaMDP(cfg_mdp(gamma=0.99), TARIFAS)
    d = pol.decidir(obs(soc=0.5, franja=68))
    assert d.modo == "comprar"
    assert 0 < d.kwh <= 120 * 0.25 + 1e-9
    assert 0 < d.precio <= 0.60 + 1e-9                         # nunca paga más que la tarifa externa


def test_decide_vender_en_el_pico_sin_bajar_de_lo_que_paga_la_red():
    pol = PoliticaBateriaMDP(cfg_mdp(gamma=0.99), TARIFAS)
    d = pol.decidir(obs(soc=0.8, franja=76, nivel="pico", tarifa=1.10))
    assert d.modo == "vender"
    assert d.precio >= 1.10 * 0.5 - 1e-9
    assert d.kwh <= (0.8 - 0.2) * 250 * 0.95 + 1e-9 and d.kwh <= 30 + 1e-9    # respeta reserva y potencia


def test_nunca_vende_bajo_la_reserva_ni_carga_sobre_el_tope():
    pol = PoliticaBateriaMDP(cfg_mdp(gamma=0.99), TARIFAS)
    assert pol.decidir(obs(soc=0.2, franja=76, nivel="pico", tarifa=1.10)).modo != "vender"
    assert pol.decidir(obs(soc=0.9, franja=40)).modo != "comprar"


def test_se_resuelve_una_sola_vez_por_tipo_de_bateria():
    pol = PoliticaBateriaMDP(cfg_mdp(), TARIFAS)
    pol.decidir(obs())
    pol.decidir(obs(soc=0.7))
    assert len(pol._cache) == 1
    pol.decidir(obs(capacidad_kwh=500.0, potencia_kw=240.0))
    assert len(pol._cache) == 2


def test_un_nivel_de_soc_que_la_potencia_no_puede_mover_se_rechaza():
    with pytest.raises(ValueError, match="potencia"):
        construir_mdp_bateria(ParamsBateria(250.0, 50.0, 0.95, 0.2, 0.9, 0.25), TARIFAS, cfg_mdp())


def test_validacion_de_la_configuracion():
    base = dict(CFG.extra["politica_mdp"])
    for malo in (dict(base, gamma=1.0), dict(base, metodo="otro"), dict(base, niveles_soc=2), dict(base, prob_tarifa=1.5)):
        with pytest.raises(ValueError):
            ConfigMDPBateria.desde_dict(malo)
    with pytest.raises(ValueError, match="faltan"):
        ConfigMDPBateria.desde_dict({k: v for k, v in base.items() if k != "gamma"})


# --- integración en el sistema ----------------------------------------------------------------------
def correr(politica, gamma=None, semilla=42):
    s = construir_sistema(CFG.con_semilla(semilla), politica_bateria=politica, gamma=gamma, registrar_traza=False)
    socs = []
    for _ in range(96):
        s.run_pasos(1)
        socs += [s.plataforma.agents[n].soc for n in ("Bat_1", "Bat_2", "Bat_3")]
    return s, socs


def test_episodio_e2_cumple_el_balance_y_los_limites_de_soc():
    s, socs = correr("E2")
    df = s.dataframe()
    balance = df["generacion_kwh"] - df["curtailment_kwh"] + df["importacion_kwh"] \
        - (df["consumo_kwh"] - df["ens_kwh"] + df["exportacion_kwh"])
    assert balance.abs().max() < 1e-6
    assert min(socs) >= 0.2 - 1e-6 and max(socs) <= 0.9 + 1e-6


def test_episodio_e2_es_determinista_con_la_misma_semilla():
    a = correr("E2")[0].resumen()
    b = correr("E2")[0].resumen()
    assert a == b


def test_e2_se_distingue_de_e1_y_gamma_se_puede_sobrescribir():
    e1 = correr("E1")[0].resumen()
    e2 = correr("E2", gamma=0.99)[0].resumen()
    e2_miope = correr("E2", gamma=0.5)[0].resumen()
    assert e1["costo_neto_red"] != e2["costo_neto_red"]
    assert e2["costo_neto_red"] != e2_miope["costo_neto_red"]
    print(f"\ncosto neto de red: E1 {e1['costo_neto_red']:.0f} | E2 gamma=0.99 {e2['costo_neto_red']:.0f} | "
          f"E2 gamma=0.5 {e2_miope['costo_neto_red']:.0f}")


def test_politica_desconocida_da_error_claro():
    with pytest.raises(ValueError, match="E1"):
        construir_sistema(CFG, politica_bateria="E9")
