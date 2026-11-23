"""Pruebas de la API de eventos: validación, expiración, programación en config y percepción."""
import json

import numpy as np
import pytest

from core.config import RUTA_DEFAULT, Config, cargar_config
from core.reloj import RelojSim
from env.entorno import Entorno

ESCENARIO = RUTA_DEFAULT.parent / "escenario_nube_13h.json"


def nuevo(config=None):
    config = config or cargar_config(RUTA_DEFAULT)
    return Entorno(config), RelojSim(config.tiempo)


def avanzar(ent, reloj, pasos):
    """Avanza `pasos` pasos de mercado (el primero procesa el paso 0)."""
    for _ in range(pasos):
        ent.avanzar(reloj)
        for _ in range(reloj.cfg.subticks):
            reloj.avanzar()


def ir_al_paso(ent, reloj, paso):
    """Deja el entorno YA procesado en `paso` (inclusive)."""
    avanzar(ent, reloj, paso + 1)
    return ent


# --- validación ---------------------------------------------------------------------------------
@pytest.mark.parametrize("tipo,params,msg", [
    ("terremoto", {}, "desconocido"),
    ("nube", {"x": 0, "y": 0, "radio": 10}, "faltan"),                                  # sin duracion_pasos
    ("nube", {"x": 0, "y": 0, "radio": 10, "duracion_pasos": 3, "color": "rojo"}, "desconocidas"),
    ("nube", {"x": 0, "y": 0, "radio": -1, "duracion_pasos": 3}, "radio"),
    ("nube", {"x": 0, "y": 0, "radio": 10, "duracion_pasos": 3, "opacidad": 1.5}, "opacidad"),
    ("nube", {"x": 0, "y": 0, "radio": 10, "duracion_pasos": 2.5}, "entero"),
    ("pico_trafico", {"multiplicador": 0, "duracion_pasos": 2}, "multiplicador"),
    ("pico_trafico", {"multiplicador": 2, "duracion_pasos": 2, "zona": "Flota_9"}, "zona"),
    ("falla_generador", {"nodo": "NoExiste"}, "generador"),
    ("falla_generador", {"nodo": "Bat_1"}, "generador"),                               # no es generador
    ("cambio_tarifa", {"factor": -1, "duracion_pasos": 2}, "factor"),
    ("ruido_sensores", {"factor": 2}, "faltan"),
])
def test_evento_invalido_falla(tipo, params, msg):
    ent, _ = nuevo()
    with pytest.raises(ValueError, match=msg):
        ent.disparar_evento(tipo, **params)
    assert ent.historial_eventos == []   # un evento rechazado no deja rastro


# --- nube -----------------------------------------------------------------------------------------
def test_nube_da_sombra_solo_dentro_de_su_radio_y_expira():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 48)                       # mediodía
    ent.clima.irradiancia_wm2 = 1000.0                # fijamos la física para comparar
    antes_cerca = ent.irradiancia_real("Gen_Solar_1")
    antes_lejos = ent.irradiancia_real("Est_2")
    ent.disparar_evento("nube", x=90, y=180, radio=100, opacidad=0.8, duracion_pasos=3)  # sobre Gen_Solar_1
    assert ent.irradiancia_real("Gen_Solar_1") == pytest.approx(antes_cerca * 0.2)       # 1 − 0,8·e⁰
    assert ent.irradiancia_real("Est_2") == pytest.approx(antes_lejos, rel=1e-6)          # fuera del radio
    avanzar(ent, reloj, 3)
    assert ent.nubes == []                            # venció


def test_la_nube_se_desplaza_cada_paso():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 10)
    ent.disparar_evento("nube", x=0, y=100, vx=30, vy=-5, radio=50, duracion_pasos=10)
    n = ent.nubes[0]
    avanzar(ent, reloj, 2)
    assert (n.x, n.y) == (60, 90)


def test_dos_nubes_se_acumulan_multiplicativamente():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 48)
    ent.clima.irradiancia_wm2 = 1000.0
    for _ in range(2):
        ent.disparar_evento("nube", x=90, y=180, radio=100, opacidad=0.5, duracion_pasos=5)
    assert ent.irradiancia_real("Gen_Solar_1") == pytest.approx(1000 * 0.5 * 0.5)


# --- tráfico y tarifa --------------------------------------------------------------------------------
def test_pico_trafico_multiplica_y_expira():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 10)
    ent.disparar_evento("pico_trafico", multiplicador=3.0, duracion_pasos=2)
    assert ent.mult_trafico("Flota_1") == 3.0
    avanzar(ent, reloj, 1)
    assert ent.mult_trafico("Flota_1") == 3.0          # sigue activo en el segundo paso
    avanzar(ent, reloj, 1)
    assert ent.mult_trafico("Flota_1") == 1.0          # expiró


def test_pico_trafico_de_una_sola_zona():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 10)
    ent.disparar_evento("pico_trafico", multiplicador=4.0, duracion_pasos=2, zona="Flota_2")
    assert (ent.mult_trafico("Flota_1"), ent.mult_trafico("Flota_2")) == (1.0, 4.0)


def test_pico_trafico_aumenta_las_llegadas_muestreadas():
    base, rb = nuevo()
    pico, rp = nuevo()
    pico.disparar_evento("pico_trafico", multiplicador=5.0, duracion_pasos=96)
    total_base = total_pico = 0
    for _ in range(96):
        base.avanzar(rb)
        pico.avanzar(rp)
        total_base += sum(base.llegadas_ve.values())
        total_pico += sum(pico.llegadas_ve.values())
        for _ in range(4):
            rb.avanzar()
            rp.avanzar()
    assert total_pico > 2.5 * total_base


def test_cambio_tarifa_multiplica_y_expira():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 80)                      # 20:00, tarifa pico
    base = ent.tarifa_actual().precio_compra
    ent.disparar_evento("cambio_tarifa", factor=1.5, duracion_pasos=1)
    assert ent.tarifa_actual().precio_compra == pytest.approx(1.5 * base)
    avanzar(ent, reloj, 1)
    assert ent.tarifa_actual().precio_compra == pytest.approx(base)


# --- falla de generador ---------------------------------------------------------------------------------
def test_falla_generador_con_duracion_y_sin_duracion():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 20)
    ent.disparar_evento("falla_generador", nodo="Gen_Solar_1", duracion_pasos=2)
    ent.disparar_evento("falla_generador", nodo="Gen_Eolico_1")        # hasta nuevo aviso
    assert not ent.generador_disponible("Gen_Solar_1") and not ent.generador_disponible("Gen_Eolico_1")
    assert ent.generador_disponible("Gen_Solar_2")
    avanzar(ent, reloj, 2)
    assert ent.generador_disponible("Gen_Solar_1")                      # se reparó
    assert not ent.generador_disponible("Gen_Eolico_1")                 # sigue caído
    assert ent.estado().generadores_en_falla == ("Gen_Eolico_1",)


# --- ruido de sensores ------------------------------------------------------------------------------------
def test_ruido_sensores_aumenta_la_dispersion_de_las_lecturas():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 48)
    ent.clima.irradiancia_wm2 = 800.0

    def desv(n=4000):
        rng = np.random.default_rng(1)
        return float(np.std([ent.percibir_irradiancia("Gen_Solar_1", rng) for _ in range(n)]))

    normal = desv()
    ent.disparar_evento("ruido_sensores", factor=3.0, duracion_pasos=5)
    assert desv() == pytest.approx(3.0 * normal, rel=0.1)


def test_la_lectura_es_ruidosa_pero_la_fisica_real_no():
    ent, reloj = nuevo()
    ir_al_paso(ent, reloj, 48)
    ent.clima.irradiancia_wm2 = 800.0
    rng = np.random.default_rng(2)
    lecturas = {ent.percibir_irradiancia("Gen_Solar_1", rng) for _ in range(5)}
    assert len(lecturas) == 5 and ent.irradiancia_real("Gen_Solar_1") == 800.0


# --- eventos programados en la configuración -----------------------------------------------------------------
def test_evento_programado_se_dispara_en_la_franja_exacta():
    cfg = cargar_config(ESCENARIO)
    ent, reloj = Entorno(cfg), RelojSim(cfg.tiempo)
    avanzar(ent, reloj, 52)                       # procesados pasos 0..51 (hasta 12:45)
    assert ent.historial_eventos == [] and ent.nubes == []
    avanzar(ent, reloj, 1)                        # paso 52 = 13:00
    assert [(p, t) for p, t, _ in ent.historial_eventos] == [(52, "nube")]
    assert len(ent.nubes) == 1


def test_escenario_completo_dispara_cada_evento_una_vez_en_su_hora():
    cfg = cargar_config(ESCENARIO)
    ent, reloj = Entorno(cfg), RelojSim(cfg.tiempo)
    avanzar(ent, reloj, 2 * 96)                   # dos días
    assert [(p, t) for p, t, _ in ent.historial_eventos] == [(52, "nube"), (72, "pico_trafico"), (76, "falla_generador")]


def test_evento_programado_todos_los_dias(tmp_path):
    cfg0 = cargar_config(RUTA_DEFAULT)
    datos = {"heredar": str(RUTA_DEFAULT), "eventos": [
        {"dia": "todos", "hora": "06:00", "tipo": "cambio_tarifa", "params": {"factor": 2, "duracion_pasos": 4}}]}
    ruta = tmp_path / "e.json"
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    cfg = cargar_config(ruta)
    ent, reloj = Entorno(cfg), RelojSim(cfg.tiempo)
    avanzar(ent, reloj, 3 * 96)
    assert [p for p, _, _ in ent.historial_eventos] == [24, 120, 216]


def test_avanzar_es_idempotente_dentro_del_mismo_paso():
    cfg = cargar_config(ESCENARIO)
    ent, reloj = Entorno(cfg), RelojSim(cfg.tiempo)
    ir_al_paso(ent, reloj, 52)
    for _ in range(3):
        ent.avanzar(reloj)                          # varias llamadas en el mismo paso
    assert len(ent.historial_eventos) == 1


@pytest.mark.parametrize("evento,msg", [
    ({"hora": "13:07", "tipo": "pico_trafico", "params": {"multiplicador": 2, "duracion_pasos": 1}}, "paso"),
    ({"hora": "25:00", "tipo": "pico_trafico", "params": {"multiplicador": 2, "duracion_pasos": 1}}, "rango"),
    ({"hora": "1pm", "tipo": "pico_trafico", "params": {"multiplicador": 2, "duracion_pasos": 1}}, "HH:MM"),
    ({"hora": "13:00", "tipo": "huracan", "params": {}}, "desconocido"),
    ({"hora": "13:00", "tipo": "falla_generador", "params": {"nodo": "Ciudad"}}, "generador"),
])
def test_evento_programado_invalido_falla_al_cargar(tmp_path, evento, msg):
    ruta = tmp_path / "e.json"
    ruta.write_text(json.dumps({"heredar": str(RUTA_DEFAULT), "eventos": [evento]}), encoding="utf-8")
    with pytest.raises(ValueError, match=msg):
        Entorno(cargar_config(ruta))
