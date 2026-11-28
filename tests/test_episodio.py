"""Pruebas de extremo a extremo: un día completo headless, reproducibilidad y descentralización."""
import subprocess
import sys
from pathlib import Path

import pytest

from core.acl import Performative as P
from core.behaviours import BaseAgent
from core.config import RUTA_DEFAULT, cargar_config
from sim.construir import construir_sistema
from sim.episodio import ejecutar_episodio, main

RAIZ = Path(__file__).resolve().parent.parent
ESCENARIO = RUTA_DEFAULT.parent / "escenario_nube_13h.json"


@pytest.fixture(scope="module")
def dia42():
    return ejecutar_episodio(cargar_config(RUTA_DEFAULT), 1)


def test_un_dia_completo_corre_y_produce_metricas_razonables(dia42):
    s, res = dia42
    assert len(s.dataframe()) == 96
    assert res["contratos"] > 0 and res["kwh_contratados"] > 0
    assert res["importacion_kwh"] > 0 and res["ens_kwh"] == 0                # la microrred base no tiene apagones
    assert res["ve_atendidos"] > 0 and res["mensajes"] > 0
    assert (s.dataframe()[["importacion_kwh", "exportacion_kwh", "ens_kwh", "curtailment_kwh"]] >= 0).all().all()


def test_cada_contrato_pasa_por_el_protocolo_completo(dia42):
    s, _ = dia42
    c = s.plataforma.contadores
    assert c["msg_CFP"] > 0 and c["msg_PROPOSE"] > 0 and c["msg_ACCEPT_PROPOSAL"] > 0 and c["msg_INFORM"] > 0
    # cada contrato que ve el Monitor corresponde a un ACCEPT enviado
    contratos = s.monitor.a_dataframe()["contratos"].sum()
    assert contratos <= c["msg_ACCEPT_PROPOSAL"]


def test_misma_semilla_mismas_metricas_y_otra_semilla_difiere():
    a = ejecutar_episodio(cargar_config(RUTA_DEFAULT).con_semilla(5), 1)[1]
    b = ejecutar_episodio(cargar_config(RUTA_DEFAULT).con_semilla(5), 1)[1]
    c = ejecutar_episodio(cargar_config(RUTA_DEFAULT).con_semilla(6), 1)[1]
    assert a == b and a != c


def test_el_soc_de_las_baterias_se_mantiene_en_sus_limites():
    s = construir_sistema(cargar_config(RUTA_DEFAULT))
    for _ in range(96):
        s.run_pasos(1)
        for n in ("Bat_1", "Bat_2", "Bat_3"):
            b = s.plataforma.agents[n]
            assert b.cfg.soc_min - 1e-9 <= b.soc <= b.cfg.soc_max + 1e-9


def test_la_nube_reduce_la_generacion_solar():
    cfg_nube = cargar_config(ESCENARIO)
    sin = ejecutar_episodio(cfg_nube.__class__(semilla=cfg_nube.semilla, tiempo=cfg_nube.tiempo,
                                               extra={**cfg_nube.extra, "eventos": []}), 1)[0].dataframe()
    con = ejecutar_episodio(cfg_nube, 1)[0].dataframe()
    ventana = slice(52, 64)
    assert con["generacion_kwh"][ventana].sum() < 0.95 * sin["generacion_kwh"][ventana].sum()
    assert con["generacion_kwh"][:52].equals(sin["generacion_kwh"][:52])      # antes del evento, idéntico


def test_la_falla_del_generador_eolico_lo_saca_de_las_subastas():
    cfg = cargar_config(ESCENARIO)
    s = construir_sistema(cfg, registrar_traza=True)
    s.run_pasos(76 + 6)
    cfp = [t[0] for t in s.plataforma.traza if t[2] == "Gen_Eolico_1" and t[3] == P.CFP.value]
    assert any(t < 76 for t in cfp)                                          # antes de la falla participaba
    assert not any(76 <= t < 82 for t in cfp)                                # durante la falla (pasos 76..81) no recibe CFP


def test_de_noche_los_generadores_solares_no_reciben_cfp():
    s = construir_sistema(cargar_config(RUTA_DEFAULT), registrar_traza=True)
    s.run_pasos(96)
    solares = {"Gen_Solar_1", "Gen_Solar_2", "Gen_Solar_3"}
    noche = [t for t in s.plataforma.traza if t[2] in solares and t[3] == P.CFP.value and (t[0] < 6 * 4 or t[0] >= 18 * 4)]
    assert noche == []


def test_los_agentes_no_guardan_referencias_a_otros_agentes():
    s = construir_sistema(cargar_config(RUTA_DEFAULT))
    s.run_pasos(12)

    def contiene_agente(v, nivel=0):
        if isinstance(v, BaseAgent):
            return True
        if nivel > 3:
            return False
        if isinstance(v, dict):
            return any(contiene_agente(x, nivel + 1) for x in list(v.values()) + list(v.keys()))
        if isinstance(v, (list, tuple, set)):
            return any(contiene_agente(x, nivel + 1) for x in v)
        return False

    for a in s.plataforma.agents.values():
        for nombre, valor in vars(a).items():
            if nombre in ("platform",):
                continue
            assert not contiene_agente(valor), f"{a.local_name}.{nombre} guarda un agente"


def test_el_sistema_no_importa_pygame():
    codigo = "import sys, sim.construir, sim.episodio; sys.exit(1 if 'pygame' in sys.modules else 0)"
    assert subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ).returncode == 0


def test_cli_headless_escribe_csv(tmp_path, capsys):
    csv = tmp_path / "d.csv"
    main(["--dias", "1", "--semilla", "3", "--csv", str(csv)])
    assert csv.exists() and len(csv.read_text(encoding="utf-8").splitlines()) == 97
    assert "costo_neto_red" in capsys.readouterr().out
