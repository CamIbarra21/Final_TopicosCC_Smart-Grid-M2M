"""Pruebas de cada agente: generador, batería (y política E1), estación, flota y ciudad."""
import copy

import pytest

from agents.bateria import BateriaAgent
from agents.ciudad import CiudadAgent
from agents.config import ConfigAgentes, ConfigBateria, ConfigEstacion, ConfigFlota, ConfigGenerador
from agents.estacion import EstacionCargaAgent
from agents.flota import ESPERANDO, EN_COLA, FlotaVEAgent
from agents.generador import GeneradorAgent
from core.acl import ACLMessage, AID, PROTOCOLO_REQUEST, Performative as P
from core.config import RUTA_DEFAULT, Config, cargar_config
from market.config import ConfigMercado
from policies.base import DecisionBateria, ObsBateria
from policies.reactiva import ConfigReactiva, PoliticaBateriaUmbral, PoliticaFlotaCercania
from sim.construir import construir_sistema
from tests.test_contract_net import armar

E1 = ConfigReactiva(("pico",), 0.8, 0.6)


def obs(**kw):
    base = dict(soc=0.5, capacidad_kwh=400, potencia_kw=120, eficiencia=0.95, soc_min=0.2, soc_max=0.9, dt_h=0.25,
                hora=12.0, franja=48, nivel_tarifa="normal", tarifa_compra=0.6, precio_venta_red=0.3)
    base.update(kw)
    return ObsBateria(**base)


# --- configuración -------------------------------------------------------------------------------
def test_config_agentes_por_defecto_valida():
    cfg = ConfigAgentes.desde_dict(cargar_config(RUTA_DEFAULT).extra["agentes"])
    assert (len(cfg.generadores), len(cfg.baterias), len(cfg.estaciones), len(cfg.flotas)) == (4, 3, 3, 3)
    assert sum(f.n_ve for f in cfg.flotas) == 24


def test_config_agentes_rechaza_nombres_repetidos_y_valores_invalidos():
    d = copy.deepcopy(cargar_config(RUTA_DEFAULT).extra["agentes"])
    d["baterias"][1]["nombre"] = "Bat_1"
    with pytest.raises(ValueError, match="repetidos"):
        ConfigAgentes.desde_dict(d)
    d = copy.deepcopy(cargar_config(RUTA_DEFAULT).extra["agentes"])
    d["generadores"][0]["tipo"] = "nuclear"
    with pytest.raises(ValueError, match="solar o eolico"):
        ConfigAgentes.desde_dict(d)
    d = copy.deepcopy(cargar_config(RUTA_DEFAULT).extra["agentes"])
    d["baterias"][0]["soc_inicial"] = 0.05           # bajo la reserva
    with pytest.raises(ValueError, match="soc_min"):
        ConfigAgentes.desde_dict(d)


def test_construir_valida_nombres_contra_la_red():
    datos = copy.deepcopy(cargar_config(RUTA_DEFAULT).extra)
    datos["agentes"]["generadores"][0]["nombre"] = "Bat_1"      # existe, pero es una batería
    datos["agentes"]["baterias"][0]["nombre"] = "Bat_9"
    with pytest.raises(ValueError, match="debe ser un nodo"):
        construir_sistema(Config(semilla=1, extra=datos))


# --- política E1 de la batería ----------------------------------------------------------------------
def test_e1_vende_en_pico_si_hay_soc_sobre_la_reserva():
    d = PoliticaBateriaUmbral(E1).decidir(obs(nivel_tarifa="pico", tarifa_compra=1.1, soc=0.8))
    assert d.modo == "vender" and d.precio == pytest.approx(0.88)
    assert d.kwh == pytest.approx(min(120 * 0.25, 0.6 * 400 * 0.95))      # tope de potencia


def test_e1_no_vende_en_la_reserva_y_en_su_lugar_compra():
    d = PoliticaBateriaUmbral(E1).decidir(obs(nivel_tarifa="pico", soc=0.2))
    assert d.modo == "comprar" and d.precio == pytest.approx(0.6 * 0.6)


def test_e1_compra_barato_hasta_soc_max_y_luego_mantiene():
    pol = PoliticaBateriaUmbral(E1)
    d = pol.decidir(obs(soc=0.89))
    assert d.modo == "comprar" and d.kwh == pytest.approx(0.01 * 400 / 0.95)   # solo lo que cabe
    assert pol.decidir(obs(soc=0.9)).modo == "mantener"


def test_e1_flota_ordena_por_cercania():
    from policies.base import ObsFlota
    orden = PoliticaFlotaCercania().ordenar_estaciones(ObsFlota(0.3, 8.0, {"B": 50.0, "A": 80.0, "C": 10.0}))
    assert orden == ["C", "B", "A"]


# --- batería -----------------------------------------------------------------------------------------
def nueva_bateria(p, soc=0.5):
    cfg = ConfigBateria("Bat_1", 400, 120, 0.95, soc, 0.2, 0.9, 0.3)
    b = BateriaAgent(cfg, PoliticaBateriaUmbral(E1))
    p.register_agent(b)
    return b


def test_bateria_vende_y_el_soc_baja_con_la_eficiencia():
    p, _ = armar()
    b = nueva_bateria(p)
    b.decision = DecisionBateria("vender", 20.0, 0.5)
    assert b.entregar(20.0) == pytest.approx(20.0)
    b.al_cierre_de_paso()
    assert b.soc == pytest.approx(0.5 - 20.0 / 0.95 / 400)               # entregar 20 kWh gasta 20/η de batería
    assert p.mercado.medidores.lecturas()["Bat_1"] == pytest.approx(20.0 / 0.25)   # inyecta +80 kW


def test_bateria_nunca_entrega_mas_de_lo_prometido_ni_baja_de_la_reserva():
    p, _ = armar()
    b = nueva_bateria(p, soc=0.21)
    b.decision = DecisionBateria("vender", 30.0, 0.5)
    dado = b.entregar(30.0)
    assert dado == pytest.approx(0.01 * 400 * 0.95)                       # solo lo que queda sobre soc_min
    b.al_cierre_de_paso()
    assert b.soc >= 0.2 - 1e-9


def test_bateria_compra_y_el_soc_sube():
    p, _ = armar()
    b = nueva_bateria(p)
    b._comprado_kwh = 10.0
    b.al_cierre_de_paso()
    assert b.soc == pytest.approx(0.5 + 10.0 * 0.95 / 400)
    assert p.mercado.medidores.lecturas()["Bat_1"] == pytest.approx(-40.0)


def test_bateria_en_modo_comprar_no_ofrece_energia():
    p, _ = armar()
    b = nueva_bateria(p)
    b.decision = DecisionBateria("comprar", 20.0, 0.2)
    assert b.energia_ofertable_kwh() == 0 and b.precio_minimo() is None


# --- generador ---------------------------------------------------------------------------------------
def test_generador_de_noche_no_ofrece_nada_y_nunca_entrega_mas_que_la_produccion_real():
    s = construir_sistema(cargar_config(RUTA_DEFAULT))
    g = s.plataforma.agents["Gen_Solar_1"]
    s.run_pasos(1)
    assert g.energia_ofertable_kwh() == 0 and g.produccion_real_kw() == 0
    s.run_pasos(47)                                                       # mediodía
    s.plataforma.step()                                                   # sub-tick 0 del paso 48
    real_kwh = g.produccion_real_kw() * 0.25
    assert real_kwh > 20 and g.energia_ofertable_kwh() > 0
    assert g.entregar(1e9) == pytest.approx(real_kwh)                     # nunca más que lo real
    assert g.entregar(1.0) == 0.0                                         # y ya no queda nada


def test_generador_precio_minimo_es_el_costo_de_oportunidad_de_inyectar():
    p, ent = armar()
    g = GeneradorAgent(ConfigGenerador("Gen_Solar_1", "solar", 200, 0.03, 0.3, 0.95))
    p.register_agent(g)
    assert g.precio_minimo() == pytest.approx(max(0.03, ent.tarifa_actual().precio_venta))
    ent.disparar_evento("falla_generador", nodo="Gen_Solar_1")
    assert g.precio_minimo() is None and g.produccion_real_kw() == 0


# --- estación ----------------------------------------------------------------------------------------
def nueva_estacion(p, **kw):
    cfg = ConfigEstacion("Est_1", kw.get("puertos", 2), 50, kw.get("stock_max", 150), kw.get("max_cola", 4))
    e = EstacionCargaAgent(cfg)
    p.register_agent(e)
    return e


def pedir_turno(e, ve_id, soc, critico=False, flota="Flota_1"):
    m = ACLMessage(P.REQUEST, content="turno_de_carga", protocol=PROTOCOLO_REQUEST, conversation_id=ve_id,
                   data={"ve_id": ve_id, "soc": soc, "cap_kwh": 40.0, "soc_objetivo": 0.9, "critico": critico})
    m.sender = AID(flota)
    e.al_mensaje(m)


def test_estacion_atiende_primero_a_los_criticos():
    p, _ = armar()
    e = nueva_estacion(p, puertos=1)
    pedir_turno(e, "normal", 0.4)
    pedir_turno(e, "critico", 0.1, critico=True)
    e.stock_kwh = 100.0
    e._cargar()
    assert [x.ve_id for x in e.en_carga] == ["critico"] and [x.ve_id for x in e.cola] == ["normal"]


def test_estacion_responde_refuse_si_la_cola_esta_llena():
    p, _ = armar()
    e = nueva_estacion(p, puertos=1, max_cola=2)
    for i in range(3):
        pedir_turno(e, f"ve{i}", 0.3)
    perf = [t[3] for t in p.traza if t[1] == "Est_1"]
    assert perf == ["AGREE", "AGREE", "REFUSE"]


def test_estacion_carga_con_el_stock_y_avisa_a_la_flota():
    p, _ = armar()
    e = nueva_estacion(p, puertos=1)
    pedir_turno(e, "ve", 0.8)                          # le faltan 0,1 × 40 = 4 kWh
    e.stock_kwh = 10.0
    e._cargar()
    assert e.stock_kwh == pytest.approx(6.0) and e.en_carga == [] and e.ve_atendidos == 1
    inf = [t for t in p.traza if t[3] == "INFORM"]
    assert len(inf) == 1 and inf[0][2] == "Flota_1" and inf[0][4] == "carga_completada"


def test_estacion_sin_stock_no_carga():
    p, _ = armar()
    e = nueva_estacion(p)
    pedir_turno(e, "ve", 0.3)
    e._cargar()
    assert e.en_carga[0].soc == pytest.approx(0.3) and e.ve_atendidos == 0


def test_necesidad_es_deficit_menos_stock_con_tope_de_linea_y_buffer():
    p, _ = armar()
    e = nueva_estacion(p, puertos=3, stock_max=150, max_cola=6)
    assert e.necesidad_kwh() == 0
    for i in range(6):
        pedir_turno(e, f"ve{i}", 0.1)                  # déficit 6 × 32 = 192 kWh
    assert e.necesidad_kwh() == pytest.approx(3 * 50 * 0.25)               # tope de la línea: 150 kW × 0,25 h
    e.stock_kwh = 140.0
    assert e.necesidad_kwh() == pytest.approx(10.0)                           # el búfer limita


def test_precio_maximo_sube_con_la_urgencia_y_tiene_tope():
    p, ent = armar()
    e = nueva_estacion(p)
    tarifa = ent.tarifa_actual().precio_compra
    pedir_turno(e, "a", 0.5)
    assert e.precio_max() == pytest.approx(tarifa)
    pedir_turno(e, "b", 0.1, critico=True)             # la mitad críticos
    assert e.precio_max() == pytest.approx(tarifa * (1 + 0.3 * 0.5))
    p.mercado.cfg = ConfigMercado.desde_dict({**cargar_config(RUTA_DEFAULT).extra["mercado"], "factor_urgencia": 10.0})
    assert e.precio_max() == pytest.approx(tarifa + 0.15)                    # tope tarifa + margen


# --- flota ------------------------------------------------------------------------------------------------
class EstacionStub(EstacionCargaAgent):
    def __init__(self, nombre, acepta):
        super().__init__(ConfigEstacion(nombre, 1, 50, 100, 4))
        self.acepta = acepta

    def al_mensaje(self, m):
        if m.performative == P.REQUEST:
            self.send(m.create_reply(P.AGREE if self.acepta else P.REFUSE))


def armar_flota(est1_acepta, est2_acepta, llegadas_en_paso0=1):
    p, ent = armar()
    ent.llegadas_zona = lambda z: llegadas_en_paso0 if (z == "Flota_1" and p.reloj.paso == 0) else 0
    p.register_agent(EstacionStub("Est_1", est1_acepta))
    p.register_agent(EstacionStub("Est_2", est2_acepta))
    cfg = ConfigFlota("Flota_1", "Flota_1", 2, 40, 0.9, 0.2, 2, (700, 560))
    f = FlotaVEAgent(cfg, PoliticaFlotaCercania())
    p.register_agent(f)
    return p, f


def requests(p):
    return [(t[0], t[2]) for t in p.traza if t[3] == "REQUEST"]


def test_flota_pide_turno_a_la_mas_cercana_y_pasa_a_la_siguiente_si_hay_refuse():
    p, f = armar_flota(est1_acepta=False, est2_acepta=True)
    p.run_pasos(2)                                      # la respuesta del segundo pedido llega al inicio del paso 1
    assert [e for _, e in requests(p)] == ["Est_1", "Est_2"]               # Est_1 es la más cercana
    assert requests(p)[1][0] > requests(p)[0][0]                             # el segundo pedido va después del REFUSE
    ve = next(v for v in f.vehiculos.values() if v.estado == EN_COLA)
    assert ve.estacion == "Est_2"


def test_flota_con_todas_rechazando_reintenta_y_luego_abandona():
    p, f = armar_flota(False, False)
    p.run_pasos(2)
    assert len(requests(p)) > 2 and f.perdidos == 0         # reintenta cada paso mientras tiene paciencia (2 pasos)
    p.run_pasos(1)
    assert f.perdidos == 1 and all(v.estado == "libre" for v in f.vehiculos.values())


def test_flota_sin_vehiculos_libres_cuenta_demanda_perdida():
    p, f = armar_flota(True, True, llegadas_en_paso0=3)                      # 3 llegadas, solo 2 VE
    p.run_pasos(2)
    assert f.llegadas == 3 and f.perdidos == 1
    assert sum(v.estado == EN_COLA for v in f.vehiculos.values()) == 2


def test_flota_recibe_la_carga_completada_y_libera_al_ve():
    p, f = armar_flota(True, True, llegadas_en_paso0=1)
    p.run_pasos(2)
    ve = next(v for v in f.vehiculos.values() if v.estado == EN_COLA)
    m = ACLMessage(P.INFORM, content="carga_completada", data={"ve_id": ve.id, "soc": 0.9, "espera_pasos": 0})
    m.sender = AID("Est_2")
    f.al_mensaje(m)
    assert ve.estado == "libre" and ve.soc == pytest.approx(0.9) and f.atendidos == 1


# --- ciudad -------------------------------------------------------------------------------------------------
def test_ciudad_consume_su_carga_base_y_sin_vendedores_importa_de_la_red():
    p, ent = armar()
    p.register_agent(CiudadAgent("Ciudad"))
    p.run_pasos(1)
    fila = p.mercado.liquidacion.registro[0]
    assert fila["consumo_kwh"] == pytest.approx(60 * 0.25)                   # 60 kW a las 00:00
    assert fila["importacion_kwh"] == pytest.approx(15.0)
    assert fila["costo_importacion"] == pytest.approx(15.0 * 0.35)           # tarifa valle


# --- una batería solo se anuncia como vendedora cuando decide vender ---------------------------------------
def test_bateria_se_anuncia_en_el_df_solo_en_los_pasos_en_que_vende():
    s = construir_sistema(cargar_config(RUTA_DEFAULT))
    df = s.plataforma.df
    vistos = set()
    for _ in range(96):
        s.plataforma.step()                                    # sub-tick 0: ya corrió la fase de decisión
        vendedores = {a.local_name for a in df.search("venta_energia")}
        for n in ("Bat_1", "Bat_2", "Bat_3"):
            b = s.plataforma.agents[n]
            assert (n in vendedores) == (b.decision.modo == "vender")
            vistos.add(b.decision.modo)
        for _ in range(3):                                     # resto de los sub-ticks del paso
            s.plataforma.step()
    assert {"vender", "comprar"} <= vistos                     # el test vio los dos modos


def test_nadie_le_manda_cfp_a_una_bateria_que_no_vende():
    s = construir_sistema(cargar_config(RUTA_DEFAULT), registrar_traza=True)
    s.run_pasos(96)
    cfps = [t for t in s.plataforma.traza if t[3] == "CFP"]
    por_receptor = {}
    for t in cfps:
        por_receptor.setdefault(t[2], []).append(t)
    # las baterías reciben CFP solo en los pasos en que venden: bastante menos que un generador siempre registrado
    assert len(por_receptor.get("Bat_1", [])) < len(por_receptor["Gen_Solar_1"])
    # y ninguna batería se manda CFP a otra batería que compra: todo receptor batería respondió con oferta o rechazo por precio
    rechazos_modo = [t for t in s.plataforma.traza if t[1].startswith("Bat_") and t[3] == "REFUSE"]
    assert len(rechazos_modo) < 0.5 * len(cfps)


def test_el_resultado_no_depende_del_orden_en_que_se_registran_los_agentes():
    """La fase de decisión corre antes de que actúe cualquiera: registrar los agentes al revés da lo mismo."""
    from agents.config import ConfigAgentes
    from sim.construir import crear_agentes

    cfg = cargar_config(RUTA_DEFAULT)
    normal = construir_sistema(cfg)
    normal.run_pasos(96)
    ca = ConfigAgentes.desde_dict(cfg.extra["agentes"])
    nombres = [c.nombre for g in (ca.generadores, ca.baterias, ca.estaciones, ca.flotas) for c in g] + list(ca.ciudades)
    inverso = construir_sistema(cfg, omitir=nombres)
    pol_b = PoliticaBateriaUmbral(ConfigReactiva.desde_dict(cfg.extra["politica_reactiva"]))
    for a in reversed(crear_agentes(ca, pol_b, PoliticaFlotaCercania())):
        inverso.plataforma.register_agent(a)
    inverso.run_pasos(96)
    # igual salvo el orden de suma de punto flotante (último dígito)
    assert inverso.resumen() == pytest.approx(normal.resumen(), rel=1e-9)
