"""Pruebas de la plataforma: entrega de mensajes, determinismo, apertura y modo headless."""
import subprocess
import sys
from pathlib import Path

import pytest

from core.acl import ACLMessage, Performative
from core.behaviours import BaseAgent, CyclicBehaviour, OneShotBehaviour, TickerBehaviour
from core.config import Config
from core.plataforma import AgentPlatform

RAIZ = Path(__file__).resolve().parent.parent


# --- agentes de juguete ---------------------------------------------------------------------
class EnviaUnaVez(OneShotBehaviour):
    def __init__(self, agent, destino):
        super().__init__(agent)
        self.destino = destino

    def on_execute(self):
        msg = ACLMessage(Performative.INFORM, content="hola")
        msg.add_receiver(self.destino.aid)
        self.my_agent.send(msg)


class Registra(CyclicBehaviour):
    """Anota en qué sub-tick absoluto recibió cada mensaje."""

    def action(self, dt):
        while (msg := self.my_agent.receive()) is not None:
            self.my_agent.recibidos.append((self.my_agent.platform.reloj.n_subticks, msg.content))


class Receptor(BaseAgent):
    def __init__(self, nombre):
        super().__init__(nombre)
        self.recibidos = []

    def setup(self):
        self.add_behaviour(Registra(self))


class Emisor(BaseAgent):
    def __init__(self, nombre, destino):
        super().__init__(nombre)
        self.destino = destino

    def setup(self):
        self.add_behaviour(EnviaUnaVez(self, self.destino))


class Ruidoso(BaseAgent):
    """Cada paso sortea un número con su rng propio y se lo manda a un vecino."""

    def __init__(self, nombre, vecino):
        super().__init__(nombre)
        self.vecino = vecino
        self.sorteos = []

    def setup(self):
        agente = self

        class Sortea(TickerBehaviour):
            def on_tick(self):
                x = float(agente.rng.random())
                agente.sorteos.append(x)
                msg = ACLMessage(Performative.INFORM, content=f"{x:.12f}")
                msg.add_receiver(agente.vecino.aid)
                agente.send(msg)

        self.add_behaviour(Sortea(self, period_ms=1000, initial_delay_ms=250))


# --- entrega de mensajes ----------------------------------------------------------------------
def test_mensaje_se_entrega_al_siguiente_subtick(plataforma):
    rx = Receptor("Rx")
    plataforma.register_agent(rx)
    plataforma.register_agent(Emisor("Tx", rx))
    plataforma.step()  # sub-tick 0: Tx envía
    assert rx.recibidos == []
    plataforma.step()  # sub-tick 1: se entrega al inicio y Rx lo lee
    assert rx.recibidos == [(1, "hola")]


@pytest.mark.parametrize("orden", [("Rx", "Tx"), ("Tx", "Rx")])
def test_resultado_independiente_del_orden_de_los_agentes(config, orden):
    p = AgentPlatform(config)
    rx = Receptor("Rx")
    agentes = {"Rx": rx, "Tx": Emisor("Tx", rx)}
    for n in orden:
        p.register_agent(agentes[n])
    p.run_pasos(1)
    assert rx.recibidos == [(1, "hola")]


def test_mensaje_a_agente_inexistente_se_cuenta_como_perdido(plataforma):
    a, b = Receptor("A"), Receptor("B")
    plataforma.register_agent(a)
    plataforma.register_agent(b)
    plataforma.register_agent(Emisor("Tx", b))
    b.do_delete()
    plataforma.run_pasos(1)
    assert plataforma.contadores["mensajes_perdidos"] == 1


def test_contadores_por_performativa(plataforma):
    rx = Receptor("Rx")
    plataforma.register_agent(rx)
    plataforma.register_agent(Emisor("Tx", rx))
    plataforma.run_pasos(1)
    assert plataforma.contadores["mensajes_enviados"] == 1
    assert plataforma.contadores["msg_INFORM"] == 1


# --- apertura: altas y bajas durante la simulación -----------------------------------------
def test_alta_durante_step_se_difiere_al_fin_del_subtick(plataforma):
    nuevos = []

    class Fundador(BaseAgent):
        def setup(self):
            ag = self

            class Crea(OneShotBehaviour):
                def on_execute(self):
                    hijo = Receptor("Hijo")
                    nuevos.append(hijo)
                    ag.platform.register_agent(hijo)
                    assert "Hijo" not in ag.platform.agents  # aún no: se difiere

            self.add_behaviour(Crea(self))

    plataforma.register_agent(Fundador("Padre"))
    plataforma.step()
    assert "Hijo" in plataforma.agents and nuevos[0].platform is plataforma


def test_baja_durante_step_no_rompe_la_iteracion(plataforma):
    class Suicida(BaseAgent):
        def setup(self):
            ag = self

            class Muere(OneShotBehaviour):
                def on_execute(self):
                    ag.do_delete()

            self.add_behaviour(Muere(self))

    otros = [Receptor(f"R{i}") for i in range(3)]
    for a in otros:
        plataforma.register_agent(a)
    plataforma.register_agent(Suicida("S"))
    plataforma.run_pasos(1)
    assert "S" not in plataforma.agents and len(plataforma.agents) == 3


def test_nombre_duplicado_falla(plataforma):
    plataforma.register_agent(Receptor("X"))
    with pytest.raises(ValueError):
        plataforma.register_agent(Receptor("X"))


# --- reproducibilidad ---------------------------------------------------------------------------
def _correr(semilla, n_agentes=3, pasos=96):
    p = AgentPlatform(Config(semilla=semilla), registrar_traza=True)
    receptor = Receptor("Rx")
    p.register_agent(receptor)
    ruidosos = [Ruidoso(f"N{i}", receptor) for i in range(n_agentes)]
    for r in ruidosos:
        p.register_agent(r)
    p.run_pasos(pasos)
    return p, ruidosos


def test_misma_semilla_misma_traza():
    p1, _ = _correr(7)
    p2, _ = _correr(7)
    assert p1.traza == p2.traza and len(p1.traza) > 0


def test_semilla_distinta_traza_distinta():
    p1, _ = _correr(7)
    p2, _ = _correr(8)
    assert p1.traza != p2.traza


def test_agregar_un_agente_no_altera_el_flujo_de_otro():
    _, tres = _correr(7, n_agentes=3)
    _, cuatro = _correr(7, n_agentes=4)
    assert tres[0].sorteos == cuatro[0].sorteos  # N0 sortea lo mismo con o sin N3


def test_rng_distinto_por_agente():
    _, ags = _correr(7, n_agentes=2)
    assert ags[0].sorteos != ags[1].sorteos


# --- humo headless -----------------------------------------------------------------------------------
def test_un_dia_completo_headless(config):
    p = AgentPlatform(config)
    rx = Receptor("Rx")
    p.register_agent(rx)
    for i in range(5):
        p.register_agent(Ruidoso(f"N{i}", rx))
    p.run_pasos(96)
    assert (p.reloj.dia, p.reloj.franja, p.reloj.subtick) == (1, 0, 0)
    assert p.contadores["mensajes_enviados"] == 5 * 96
    assert len(rx.recibidos) == 5 * 96
    assert p.radio_beams == [] and p.efectos == []  # sin visual no se acumulan


def test_el_nucleo_no_importa_pygame():
    codigo = "import sys, core.plataforma, core.behaviours, core.config; sys.exit(1 if 'pygame' in sys.modules else 0)"
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ)
    assert r.returncode == 0


def test_rayos_de_radio_solo_en_modo_visual_y_caducan(config):
    p = AgentPlatform(config, visual=True)
    rx = Receptor("Rx")
    p.register_agent(rx)
    p.register_agent(Emisor("Tx", rx))
    p.step()
    assert len(p.radio_beams) == 1 and p.radio_beams[0].performative == Performative.INFORM
    p.run_pasos(1)  # 4 sub-ticks * 0,25 s > ttl 0,85 s
    assert p.radio_beams == []


def test_hook_de_fin_de_paso_corre_una_vez_por_paso_en_el_ultimo_subtick(config):
    p = AgentPlatform(config)
    vistos = []
    p.hooks_fin_de_paso.append(lambda reloj: vistos.append((reloj.paso, reloj.subtick)))
    p.run_pasos(3)
    assert vistos == [(0, 3), (1, 3), (2, 3)]
