"""Pruebas de la fachada `sim.simulacion.Simulacion` (contrato con el frontend). Sin PyGame."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from core.config import RUTA_DEFAULT, cargar_config
from sim.construir import construir_sistema
from sim.simulacion import Simulacion

RAIZ = Path(__file__).resolve().parent.parent
CLAVES = {"tiempo", "politicas", "entorno", "red", "agentes", "mensajes", "ultimo_paso", "apagon", "acumulados", "log",
          "comandos"}


@pytest.fixture(scope="module")
def sim_e3():
    s = Simulacion(politica_bateria="E2", politica_flota="E3")
    s.avanzar_pasos(40)
    s.avanzar_subtick()
    return s


# --- instantánea -------------------------------------------------------------------------------------------
def test_la_instantanea_es_json_y_tiene_todas_las_secciones(sim_e3):
    snap = sim_e3.instantanea()
    assert set(snap) == CLAVES
    texto = json.dumps(snap, allow_nan=False)           # tipos nativos, sin NaN ni numpy
    assert json.loads(texto) == snap


def test_la_instantanea_describe_tiempo_red_agentes_y_mensajes(sim_e3):
    snap = sim_e3.instantanea()
    assert snap["tiempo"]["paso"] == 40 and snap["tiempo"]["subtick"] == 1 and snap["tiempo"]["hora_str"] == "10:00"
    nodos = {n["nombre"] for n in snap["red"]["nodos"]}
    for ln in snap["red"]["lineas"]:
        assert ln["desde"] in nodos and ln["hasta"] in nodos and ln["uso"] >= 0
    roles = {a["rol"] for a in snap["agentes"]}
    assert roles == {"generador", "bateria", "estacion", "ciudad", "flota"}   # el Monitor no se dibuja
    assert all("x" in a and "y" in a for a in snap["agentes"])
    flota = next(a for a in snap["agentes"] if a["rol"] == "flota")
    assert flota["creencias"]                           # con E3 la flota expone su creencia
    assert snap["mensajes"]
    m = snap["mensajes"][0]
    assert 0.0 <= m["progreso"] <= 1.0 and len(m["color"]) == 3 and m["descripcion"][0].startswith(m["tipo"])


def test_leer_la_instantanea_no_cambia_la_simulacion():
    cfg = cargar_config(RUTA_DEFAULT)
    a = Simulacion(cfg)
    for _ in range(96 * 4):
        a.avanzar_subtick()
        a.instantanea()
    b = construir_sistema(cfg, visual=True)
    b.run_pasos(96)
    assert a.sistema.resumen() == b.resumen()


def test_los_acumulados_coinciden_con_el_registro_de_liquidacion():
    s = Simulacion()
    s.avanzar_pasos(30)
    s.instantanea()                                      # lectura intermedia: no debe contar doble
    s.avanzar_pasos(30)
    acum = s.instantanea()["acumulados"]
    reg = s.sistema.mercado.liquidacion.registro
    assert acum["pasos_liquidados"] == len(reg) == 60
    assert acum["ens_kwh"] == pytest.approx(sum(f["ens_kwh"] for f in reg))
    assert acum["costo_neto_red"] == pytest.approx(sum(f["costo_importacion"] - f["ingreso_exportacion"] for f in reg))


def test_avanzar_paso_termina_el_paso_en_curso():
    s = Simulacion()
    s.avanzar_subtick()
    s.avanzar_paso()
    r = s.sistema.plataforma.reloj
    assert (r.paso, r.subtick) == (1, 0)


def test_catalogo_es_json():
    cat = Simulacion.catalogo()
    json.dumps(cat)
    assert {m["tipo"] for m in cat["mensajes"]} >= {"CFP", "PROPOSE", "ACCEPT_PROPOSAL"}


# --- comandos ----------------------------------------------------------------------------------------------
def test_cambiar_politicas_en_vivo_y_estrategias():
    s = Simulacion()
    s.avanzar_pasos(20)
    s.aplicar_estrategia(3)
    assert all(b.politica.__class__.__name__ == "PoliticaBateriaMDP" for b in s._agentes("bateria"))
    assert all(f.usa_informacion for f in s._agentes("flota"))
    s.avanzar_pasos(10)
    assert any(f.creencias for f in s._agentes("flota"))  # E3 empezó a consultar
    s.aplicar_estrategia(1)
    assert all(not f.usa_informacion and not f.creencias for f in s._agentes("flota"))
    s.avanzar_pasos(10)
    assert s.instantanea()["politicas"]["bateria"] == "E1"
    with pytest.raises(ValueError):
        s.aplicar_estrategia(4)


def test_cambiar_politica_en_vivo_conserva_el_balance_de_energia():
    s = Simulacion()
    for n in (1, 3, 2, 1):
        s.aplicar_estrategia(n)
        s.avanzar_pasos(12)
    for f in s.sistema.mercado.liquidacion.registro:
        entra = f["generacion_kwh"] + f["importacion_kwh"] + f["ens_kwh"]
        sale = f["consumo_kwh"] + f["exportacion_kwh"] + f["curtailment_kwh"]
        assert entra == pytest.approx(sale, abs=1e-6)


def test_gamma_recorre_los_valores_de_la_demo_y_valida():
    s = Simulacion(politica_bateria="E2")
    vistos = [s.gamma]
    for _ in range(3):
        s.cambiar_gamma()
        vistos.append(s.gamma)
    assert vistos == [0.99, 0.5, 0.9, 0.99]
    with pytest.raises(ValueError):
        s.cambiar_gamma(1.0)


def test_eventos_de_la_demo_aparecen_como_activos_y_afectan_al_entorno():
    s = Simulacion()
    s.avanzar_pasos(48)                                   # mediodía
    antes = sum(a["produccion_kw"] for a in s.instantanea()["agentes"] if a["rol"] == "generador")
    s.provocar_nube(radio=400, vx=0.0, opacidad=1.0)
    s.provocar_falla("Gen_Eolico_1")
    s.provocar_pico_trafico()
    s.cambiar_ruido()
    s.cambiar_tarifa()
    s.avanzar_paso()
    snap = s.instantanea()
    tipos = {e["tipo"] for e in snap["entorno"]["eventos_activos"]}
    assert tipos == {"nube", "falla_generador", "pico_trafico", "ruido_sensores", "cambio_tarifa"}
    assert snap["entorno"]["nubes"] and snap["entorno"]["generadores_en_falla"] == ["Gen_Eolico_1"]
    assert snap["entorno"]["multiplicadores"]["trafico"] > 1
    despues = sum(a["produccion_kw"] for a in snap["agentes"] if a["rol"] == "generador")
    assert despues < antes
    assert len(snap["comandos"]) == 5


def test_falla_sin_generadores_libres_da_error_claro():
    s = Simulacion()
    for _ in range(len(s._agentes("generador"))):
        s.provocar_falla()
    with pytest.raises(ValueError, match="en falla"):
        s.provocar_falla()


def test_agregar_generador_entra_a_la_red_y_al_mercado():
    s = Simulacion()
    s.avanzar_pasos(44)
    s.agregar_generador()
    snap = s.instantanea()
    assert snap["red"]["version"] == 1
    assert "Gen_Solar_4" in {n["nombre"] for n in snap["red"]["nodos"]}
    assert any(ln["desde"] == "Gen_Solar_4" for ln in snap["red"]["lineas"])
    s.avanzar_pasos(4)                                    # al mediodía produce y se anuncia como vendedor
    s.avanzar_subtick()
    s.avanzar_subtick()                                   # los CFP llegan y el nuevo vendedor responde
    snap = s.instantanea()
    nuevo = next(a for a in snap["agentes"] if a["nombre"] == "Gen_Solar_4")
    assert nuevo["produccion_kw"] > 0
    assert "Gen_Solar_4" in [g.local_name for g in s.sistema.plataforma.df.search("venta_energia")]
    assert any(m["de"] == "Gen_Solar_4" and m["tipo"] == "PROPOSE" for m in snap["mensajes"])


def test_agregar_vehiculo_suma_un_ve_libre():
    s = Simulacion()
    flota = s._agentes("flota")[0]
    n = len(flota.vehiculos)
    s.agregar_vehiculo()
    assert len(flota.vehiculos) == n + 1
    with pytest.raises(ValueError):
        s.agregar_vehiculo("No_Existe")


def test_reiniciar_con_la_misma_semilla_repite_la_simulacion():
    s = Simulacion(politica_flota="E3")
    s.avanzar_pasos(30)
    a = s.instantanea()["acumulados"]
    s.provocar_nube()
    s.reiniciar()
    assert s.sistema.plataforma.reloj.paso == 0 and s.instantanea()["entorno"]["eventos_activos"] == []
    s.avanzar_pasos(30)
    assert s.instantanea()["acumulados"] == a
    s.reiniciar(semilla=7)
    s.avanzar_pasos(30)
    assert s.instantanea()["acumulados"] != a


def test_mismos_comandos_mismo_resultado():
    def correr():
        s = Simulacion(semilla=5)
        s.avanzar_pasos(20)
        s.aplicar_estrategia(3)
        s.provocar_nube()
        s.agregar_generador()
        s.avanzar_pasos(30)
        return s.instantanea()["acumulados"]
    assert correr() == correr()


def test_la_fachada_no_importa_pygame():
    codigo = "import sys, sim.simulacion\nsys.exit(1 if 'pygame' in sys.modules else 0)"
    assert subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ).returncode == 0


def test_los_compradores_muestran_su_subasta_con_ofertas_y_resultado():
    s = Simulacion()
    s.avanzar_pasos(52)
    s.avanzar_subtick()                                # sub-tick 0: la Ciudad abre su CFP
    ciudad = next(a for a in s.instantanea()["agentes"] if a["nombre"] == "Ciudad")
    assert ciudad["subasta"]["estado"] == "abierta" and ciudad["subasta"]["kwh"] > 0
    s.avanzar_paso()                                   # termina el paso: la subasta ya se cerró
    sub = next(a for a in s.instantanea()["agentes"] if a["nombre"] == "Ciudad")["subasta"]
    assert sub["estado"] == "cerrada" and sub["propuestas"]
    precios = [p["precio"] for p in sub["propuestas"]]
    assert precios == sorted(precios)                  # orden de mérito: de la más barata a la más cara
    aceptadas = [p for p in sub["propuestas"] if p["resultado"] == "aceptada"]
    assert aceptadas and abs(sum(p["kwh_adjudicados"] for p in aceptadas) - sub["kwh_adjudicados"]) < 1e-9
    assert all(p["precio_pago"] <= sub["precio_max"] + 1e-9 for p in aceptadas)
    assert all("subasta" not in a for a in s.instantanea()["agentes"] if a["rol"] in ("generador", "flota"))


def test_la_bateria_con_mdp_expone_sus_valores_q_y_la_reactiva_no():
    s = Simulacion(politica_bateria="E2")
    s.avanzar_pasos(3)
    bat = next(a for a in s.instantanea()["agentes"] if a["rol"] == "bateria")
    assert len(bat["q_valores"]) == 3                  # (mantener, cargar, descargar)
    s1 = Simulacion()
    s1.avanzar_pasos(3)
    assert next(a for a in s1.instantanea()["agentes"] if a["rol"] == "bateria")["q_valores"] == []
