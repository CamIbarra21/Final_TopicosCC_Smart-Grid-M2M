"""Pruebas del protocolo Contract-Net con agentes de prueba (sin depender de los agentes reales)."""
import pytest

from agents.base_energia import AgenteEnergia
from core.acl import ACLMessage, Performative as P, PROTOCOLO_CONTRACT_NET
from core.config import RUTA_DEFAULT, cargar_config
from core.plataforma import AgentPlatform
from env.entorno import Entorno
from market.config import ConfigMercado
from market.contract_net import VendedorCN
from market.liquidacion import ContextoMercado


def armar(modo="first_price"):
    cfg = cargar_config(RUTA_DEFAULT)
    p = AgentPlatform(cfg, registrar_traza=True)
    ent = Entorno(cfg, p.rng_para)
    ent.enganchar(p)
    datos = dict(cfg.extra["mercado"], modo_subasta=modo)
    ContextoMercado(ConfigMercado.desde_dict(datos), ent, 15).enganchar(p)
    return p, ent


class Vendedor(AgenteEnergia):
    """Vendedor de prueba: ofrece `kwh` a `pmin` y entrega `real` (por defecto, todo lo aceptado)."""
    SERVICIOS = ("venta_energia",)

    def __init__(self, nombre, kwh, pmin, real=None, margen=0.0):
        super().__init__(nombre, "generador")
        self.kwh, self.pmin, self.real, self.margen_oferta = kwh, pmin, real, margen

    def setup(self):
        super().setup()
        self.usar_vendedor()

    def energia_ofertable_kwh(self):
        return self.kwh

    def precio_minimo(self):
        return self.pmin

    def entregar(self, kwh):
        return kwh if self.real is None else min(kwh, self.real)


class Comprador(AgenteEnergia):
    """Comprador de prueba: abre un CFP en el paso 0."""

    def __init__(self, nombre, kwh, pmax):
        super().__init__(nombre, "estacion")
        self.kwh, self.pmax = kwh, pmax
        self.adjudicacion, self.resultados = None, []

    def setup(self):
        super().setup()
        self.usar_comprador()

    def al_inicio_de_paso(self):
        if self.platform.reloj.paso == 0:
            self.comprador.abrir(self.kwh, self.pmax)

    def al_adjudicar(self, adj):
        self.adjudicacion = adj

    def al_resultado_contrato(self, m):
        self.resultados.append(m)


def perfs(p, perf):
    return [t for t in p.traza if t[3] == perf.value]


def test_traza_completa_cfp_propose_accept_inform_en_los_cuatro_subticks():
    p, _ = armar()
    comp, vend = Comprador("C", 10, 0.8), Vendedor("V", 10, 0.3)
    p.register_agent(comp)
    p.register_agent(vend)
    p.run_pasos(2)
    orden = [(t[0], t[3]) for t in p.traza if t[1] in ("C", "V")]
    assert orden == [(0.0, "CFP"), (0.25, "PROPOSE"), (0.5, "ACCEPT_PROPOSAL"), (0.75, "INFORM")]
    assert len({t[5] for t in p.traza}) == 1                           # una sola conversación
    (inf,) = comp.resultados
    assert inf.performative == P.INFORM and inf.data["kwh_entregado"] == pytest.approx(10)
    assert comp.adjudicacion.kwh_total == pytest.approx(10)


def test_el_perdedor_recibe_reject_y_el_ganador_accept():
    p, _ = armar()
    p.register_agent(Comprador("C", 10, 0.8))
    p.register_agent(Vendedor("Caro", 10, 0.5))
    p.register_agent(Vendedor("Barato", 10, 0.2))
    p.run_pasos(1)
    assert [t[2] for t in perfs(p, P.ACCEPT_PROPOSAL)] == ["Barato"]
    assert [t[2] for t in perfs(p, P.REJECT_PROPOSAL)] == ["Caro"]


def test_adjudicacion_parcial_entre_dos_vendedores():
    p, _ = armar()
    comp = Comprador("C", 10, 0.8)
    p.register_agent(comp)
    p.register_agent(Vendedor("A", 6, 0.2))
    p.register_agent(Vendedor("B", 6, 0.3))
    p.run_pasos(2)
    assert {a.vendedor: a.kwh for a in comp.adjudicacion.aceptadas} == {"A": 6, "B": 4}


def test_el_vendedor_no_ofrece_la_misma_energia_a_dos_compradores():
    p, _ = armar()
    urgente, normal = Comprador("Urgente", 8, 0.9), Comprador("Normal", 8, 0.5)
    p.register_agent(urgente)
    p.register_agent(normal)
    p.register_agent(Vendedor("V", 10, 0.2))
    p.run_pasos(1)
    # al que más paga se le sirve primero (8 kWh); al otro solo le queda lo restante (10 − 8 = 2 kWh)
    assert urgente.adjudicacion.kwh_total == pytest.approx(8)
    assert normal.adjudicacion.kwh_total == pytest.approx(2)


def test_cantidad_reservada_no_supera_la_oferta():
    p, _ = armar()
    vend = Vendedor("V", 10, 0.2)
    p.register_agent(Comprador("A", 8, 0.9))
    p.register_agent(Comprador("B", 8, 0.5))
    p.register_agent(vend)
    p.run_pasos(1)
    assert vend.vendedor.reservado == pytest.approx(10)      # 8 + 2, nunca 16


def test_vendedor_sin_energia_o_con_precio_sobre_el_tope_hace_refuse():
    p, _ = armar()
    p.register_agent(Comprador("C", 10, 0.30))
    p.register_agent(Vendedor("Caro", 10, 0.50))           # su mínimo supera el tope del comprador
    p.register_agent(Vendedor("Vacio", 0.0, 0.10))
    p.run_pasos(1)
    assert sorted(t[1] for t in perfs(p, P.REFUSE)) == ["Caro", "Vacio"]
    assert perfs(p, P.ACCEPT_PROPOSAL) == []


def test_cfp_vencido_se_rechaza_con_refuse_por_plazo():
    p, _ = armar()
    vend = Vendedor("V", 10, 0.1)
    p.register_agent(vend)
    cfp = ACLMessage(P.CFP, conversation_id="x", protocol=PROTOCOLO_CONTRACT_NET, reply_by=-1.0,
                     data={"kwh": 5, "precio_max": 1.0})
    from core.acl import AID
    cfp.sender = AID("C")
    cfp.receivers = [AID("V")]
    vend.vendedor.recibir([cfp])
    refuse = perfs(p, P.REFUSE)
    assert len(refuse) == 1 and refuse[0][4] == "plazo"


class VendedorLento(Vendedor):
    """Responde con un sub-tick de retraso: su PROPOSE llega después del cierre de la subasta."""

    def setup(self):
        AgenteEnergia.setup(self)
        agente = self

        class Lento(VendedorCN):
            def __init__(self):
                super().__init__(agente, 0.1)
                self.pendientes = []

            def recibir(self, msgs):
                ahora = [m for m in msgs if m.performative == P.CFP]
                for cfp in self.pendientes:                       # responde tarde, ignorando el plazo
                    rep = cfp.create_reply(P.PROPOSE)
                    rep.data = {"kwh": 10, "precio": 0.05}
                    agente.send(rep)
                self.pendientes = ahora

        self.vendedor = Lento()


def test_timeout_la_oferta_tardia_se_rechaza_y_no_hay_contrato():
    p, _ = armar()
    comp = Comprador("C", 10, 0.8)
    p.register_agent(comp)
    p.register_agent(VendedorLento("Lento", 10, 0.05))
    p.run_pasos(2)
    assert comp.adjudicacion.aceptadas == []                 # la subasta cerró sin esperar
    rej = perfs(p, P.REJECT_PROPOSAL)
    assert [(t[2], t[4]) for t in rej] == [("Lento", "vencida")]
    assert perfs(p, P.ACCEPT_PROPOSAL) == []


def test_si_el_vendedor_no_cumple_responde_failure_con_el_faltante():
    p, _ = armar()
    comp = Comprador("C", 10, 0.8)
    p.register_agent(comp)
    p.register_agent(Vendedor("V", 10, 0.2, real=4.0))      # promete 10, produce 4
    p.run_pasos(2)
    (res,) = comp.resultados
    assert res.performative == P.FAILURE
    assert res.data["kwh_pedido"] == pytest.approx(10) and res.data["kwh_entregado"] == pytest.approx(4)


def test_generador_en_falla_no_se_anuncia_ni_recibe_cfp():
    from agents.config import ConfigGenerador
    from agents.generador import GeneradorAgent

    p, ent = armar()
    ent.disparar_evento("falla_generador", nodo="Gen_Solar_1")
    p.register_agent(Comprador("C", 10, 0.8))
    g = GeneradorAgent(ConfigGenerador("Gen_Solar_1", "solar", 200, 0.03, 0.3, 0.95))
    p.register_agent(g)
    p.run_pasos(1)
    assert [a.local_name for a in p.df.search("venta_energia")] == []     # no se anuncia: no tiene nada que vender
    assert perfs(p, P.CFP) == [] and perfs(p, P.REFUSE) == []              # y por eso nadie le manda CFP


def test_generador_que_produce_se_anuncia_y_de_noche_no():
    from agents.config import ConfigGenerador
    from agents.generador import GeneradorAgent

    p, ent = armar()
    g = GeneradorAgent(ConfigGenerador("Gen_Solar_1", "solar", 200, 0.03, 0.3, 0.95))
    p.register_agent(g)
    p.run_pasos(1)                                                          # 00:00, sin sol
    assert p.df.search("venta_energia") == []
    p.run_pasos(48)                                                         # mediodía
    assert [a.local_name for a in p.df.search("venta_energia")] == ["Gen_Solar_1"]


def test_vickrey_el_ganador_cobra_el_precio_del_perdedor():
    p, _ = armar("vickrey")
    comp = Comprador("C", 10, 0.8)
    p.register_agent(comp)
    p.register_agent(Vendedor("A", 10, 0.2))
    p.register_agent(Vendedor("B", 10, 0.5))
    p.run_pasos(1)
    (a,) = comp.adjudicacion.aceptadas
    assert a.vendedor == "A" and a.precio_pago == pytest.approx(0.5) and a.precio_oferta == pytest.approx(0.2)


def test_apertura_un_vendedor_nuevo_participa_en_la_siguiente_subasta():
    p, _ = armar()

    class CompradorCadaPaso(Comprador):
        def al_inicio_de_paso(self):
            self.comprador.abrir(self.kwh, self.pmax)

    p.register_agent(CompradorCadaPaso("C", 10, 0.8))
    p.register_agent(Vendedor("V1", 10, 0.2))
    p.run_pasos(1)
    assert {t[1] for t in perfs(p, P.PROPOSE)} == {"V1"}
    p.register_agent(Vendedor("V2", 10, 0.1))                # alta en caliente
    p.run_pasos(1)
    assert {t[1] for t in perfs(p, P.PROPOSE)} == {"V1", "V2"}
    p.remove_agent("V1")                                      # baja en caliente
    n = len(perfs(p, P.PROPOSE))
    p.run_pasos(1)
    assert {t[1] for t in perfs(p, P.PROPOSE)[n:]} == {"V2"}


def test_un_comprador_no_se_envia_cfp_a_si_mismo():
    p, _ = armar()

    class Ambos(Vendedor):
        def setup(self):
            super().setup()
            self.usar_comprador()

        def al_inicio_de_paso(self):
            self.comprador.abrir(5, 1.0)

    p.register_agent(Ambos("Solo", 10, 0.1))
    p.run_pasos(1)
    assert perfs(p, P.CFP) == []
