"""Pruebas del entorno completo: simulación de un día, reproducibilidad y acople con la plataforma."""
import dataclasses
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from core.config import RUTA_DEFAULT, cargar_config
from core.plataforma import AgentPlatform
from env.entorno import Entorno, simular_entorno

RAIZ = Path(__file__).resolve().parent.parent


def test_simular_un_dia_tiene_96_pasos_y_columnas_esperadas():
    df = simular_entorno(42)
    assert len(df) == 96 and list(df["paso"]) == list(range(96))
    for col in ("irradiancia_wm2", "viento_ms", "nubosidad", "nivel_tarifa", "precio_compra", "llegadas_ve",
                "lambda_ve", "carga_base_kw"):
        assert col in df.columns
    assert not df.isna().any().any()


def test_forma_diaria_irradiancia_cero_de_noche_y_maximo_al_mediodia():
    df = simular_entorno(42)
    noche = df[(df["hora"] <= 6.0) | (df["hora"] >= 18.0)]
    assert (noche["irradiancia_wm2"] == 0.0).all()
    assert (df["irradiancia_wm2"] >= 0).all()
    mediodia = df[(df["hora"] >= 11) & (df["hora"] <= 13)]["irradiancia_wm2"].mean()
    amanecer = df[(df["hora"] >= 6.5) & (df["hora"] <= 7.5)]["irradiancia_wm2"].mean()
    assert mediodia > 2 * amanecer


def test_lambda_tiene_dos_picos_diarios():
    df = simular_entorno(42).set_index("hora")["lambda_ve"]
    assert df.loc[8.0] > df.loc[3.0] * 2 and df.loc[19.0] > df.loc[13.0] * 2
    assert df.loc[19.0] == pytest.approx(df.max(), rel=0.05)     # el pico de la tarde es el mayor


def test_tarifa_y_carga_base_siguen_el_horario():
    df = simular_entorno(42).set_index("hora")
    assert df.loc[3.0, "nivel_tarifa"] == "valle" and df.loc[20.0, "nivel_tarifa"] == "pico"
    assert df.loc[20.0, "precio_compra"] > df.loc[3.0, "precio_compra"]
    assert df.loc[19.0, "carga_base_kw"] == 200.0


def test_misma_semilla_misma_tabla_y_semilla_distinta_difiere():
    a, b, c = simular_entorno(7), simular_entorno(7), simular_entorno(8)
    assert a.equals(b)
    assert not a.equals(c)


def test_dos_dias():
    assert len(simular_entorno(42, dias=2)) == 192


def test_el_estado_es_inmutable():
    ent = Entorno(cargar_config(RUTA_DEFAULT))
    s = ent.estado()
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.paso = 5


def test_percepcion_es_reproducible_con_el_rng_del_agente():
    ent = Entorno(cargar_config(RUTA_DEFAULT))
    ent.clima.irradiancia_wm2 = 700.0
    r1, r2 = np.random.default_rng(3), np.random.default_rng(3)
    lecturas = [ent.percibir_irradiancia("Gen_Solar_1", r1) for _ in range(3)]
    assert lecturas == [ent.percibir_irradiancia("Gen_Solar_1", r2) for _ in range(3)]
    assert len(set(lecturas)) == 3   # y cada lectura es distinta (ruido)


# --- acople con la plataforma ------------------------------------------------------------------------
def test_el_entorno_avanza_una_vez_por_paso_y_no_por_subtick():
    p = AgentPlatform(cargar_config(RUTA_DEFAULT))
    ent = Entorno(p.config, p.rng_para)
    llamadas = []
    ent.enganchar(p)
    original = p.hooks_inicio_de_paso[0]
    p.hooks_inicio_de_paso[0] = lambda reloj: (llamadas.append(reloj.paso), original(reloj))
    p.step()
    assert llamadas == [0]
    for _ in range(3):           # sub-ticks 1, 2, 3 del mismo paso: el entorno no avanza
        p.step()
    assert llamadas == [0]
    p.step()                      # sub-tick 0 del paso 1
    assert llamadas == [0, 1]
    p.run_pasos(3)
    assert llamadas == [0, 1, 2, 3, 4] and p.entorno is ent
    assert ent.estado().paso == 4


def test_entorno_acoplado_es_reproducible():
    def correr(semilla):
        p = AgentPlatform(cargar_config(RUTA_DEFAULT).con_semilla(semilla))
        ent = Entorno(p.config, p.rng_para)
        ent.enganchar(p)
        serie = []
        for _ in range(96):
            p.run_pasos(1)
            s = ent.estado()
            serie.append((s.irradiancia_wm2, s.viento_ms, tuple(s.llegadas_ve.items())))
        return serie

    assert correr(5) == correr(5) and correr(5) != correr(6)


def test_el_entorno_no_importa_pygame():
    codigo = "import sys, env.entorno; sys.exit(1 if 'pygame' in sys.modules else 0)"
    assert subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ).returncode == 0
