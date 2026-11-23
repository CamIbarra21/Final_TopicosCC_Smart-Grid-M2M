"""Pruebas de la configuración JSON."""
import json

import pytest

from core.config import RUTA_DEFAULT, Config, ConfigTiempo, cargar_config


def test_default_json_coincide_con_los_valores_por_defecto():
    """Evita que config/default.json y el código se desincronicen."""
    assert cargar_config(RUTA_DEFAULT) == Config()


def test_valores_por_defecto_de_la_decision_1():
    t = Config().tiempo
    assert (t.minutos_por_paso, t.pasos_por_dia, t.subticks, t.dt_subtick) == (15, 96, 4, 0.25)
    assert t.paso_ms == 1000.0


def test_campos_ausentes_toman_el_default(tmp_path):
    ruta = tmp_path / "c.json"
    ruta.write_text(json.dumps({"semilla": 7}), encoding="utf-8")
    cfg = cargar_config(ruta)
    assert cfg.semilla == 7 and cfg.tiempo == ConfigTiempo()


def test_secciones_futuras_se_conservan_en_extra(tmp_path):
    ruta = tmp_path / "c.json"
    ruta.write_text(json.dumps({"clima": {"lambda": 3}}), encoding="utf-8")
    assert cargar_config(ruta).extra == {"clima": {"lambda": 3}}


@pytest.mark.parametrize("tiempo", [
    {"minutos_por_paso": 10, "pasos_por_dia": 96},   # no suma 1440 min
    {"subticks": 0},
    {"dt_subtick": 0},
    {"pasos_por_dia": -1},
    {"inexistente": 1},
])
def test_tiempo_invalido_falla(tiempo):
    with pytest.raises(ValueError):
        Config.desde_dict({"tiempo": tiempo})


@pytest.mark.parametrize("semilla", ["42", 1.5, True])
def test_semilla_debe_ser_entera(semilla):
    with pytest.raises(ValueError):
        Config.desde_dict({"semilla": semilla})


def test_raiz_no_objeto_falla(tmp_path):
    ruta = tmp_path / "c.json"
    ruta.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError):
        cargar_config(ruta)


def test_con_semilla_no_muta_el_original():
    base = Config(semilla=1)
    assert base.con_semilla(9).semilla == 9 and base.semilla == 1
