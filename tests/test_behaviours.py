"""Pruebas de los behaviours estilo JADE."""
from core.acl import ACLMessage, Performative
from core.behaviours import (BaseAgent, CyclicBehaviour, OneShotBehaviour, ParallelBehaviour,
                             TickerBehaviour)

DT = 0.25


class Contador(TickerBehaviour):
    def __init__(self, agent, period_ms, initial_delay_ms=None):
        super().__init__(agent, period_ms, initial_delay_ms)
        self.disparos = []
        self.n = 0

    def action(self, dt):
        self.n += 1
        super().action(dt)

    def on_tick(self):
        self.disparos.append(self.n)


class UnaVez(OneShotBehaviour):
    veces = 0

    def on_execute(self):
        UnaVez.veces += 1


def test_ticker_dispara_cada_periodo():
    b = Contador(BaseAgent("a"), 1000)
    for _ in range(12):
        b.action(DT)
    assert b.disparos == [4, 8, 12]


def test_ticker_respeta_initial_delay():
    b = Contador(BaseAgent("a"), 1000, initial_delay_ms=500)
    for _ in range(10):
        b.action(DT)
    assert b.disparos == [2, 6, 10]


def test_ticker_escalonados_no_coinciden():
    a, c = Contador(BaseAgent("a"), 1000, 250), Contador(BaseAgent("c"), 1000, 750)
    for _ in range(8):
        a.action(DT)
        c.action(DT)
    assert set(a.disparos).isdisjoint(c.disparos)


def test_oneshot_corre_una_vez_y_se_retira():
    UnaVez.veces = 0
    ag = BaseAgent("a")
    ag.add_behaviour(UnaVez(ag))
    for _ in range(5):
        ag.step(DT)
    assert UnaVez.veces == 1
    assert ag.behaviours == []


def test_cyclic_no_termina():
    class C(CyclicBehaviour):
        def action(self, dt):
            pass

    ag = BaseAgent("a")
    ag.add_behaviour(C(ag))
    for _ in range(3):
        ag.step(DT)
    assert len(ag.behaviours) == 1


def test_parallel_termina_cuando_terminan_los_sub():
    ag = BaseAgent("a")
    UnaVez.veces = 0
    par = ParallelBehaviour(ag)
    par.add_sub_behaviour(UnaVez(ag))
    par.add_sub_behaviour(UnaVez(ag))
    assert not par.done()
    par.action(DT)
    assert par.done() and UnaVez.veces == 2


def test_behaviour_agregado_dentro_de_action_no_se_pierde():
    """Corrige un defecto del demo: la lista se reconstruía y descartaba los behaviours nuevos."""
    ag = BaseAgent("a")
    UnaVez.veces = 0

    class Padre(OneShotBehaviour):
        def on_execute(self):
            self.my_agent.add_behaviour(UnaVez(self.my_agent))

    ag.add_behaviour(Padre(ag))
    ag.step(DT)
    assert len(ag.behaviours) == 1  # el hijo sobrevive
    ag.step(DT)
    assert UnaVez.veces == 1


def test_receive_con_plantilla_es_selectivo():
    ag = BaseAgent("a")
    ag.post_message(ACLMessage(Performative.PROPOSE, conversation_id="x-1"))
    ag.post_message(ACLMessage(Performative.PROPOSE, conversation_id="x-2"))
    msg = ag.receive(lambda m: m.conversation_id == "x-2")
    assert msg is not None and msg.conversation_id == "x-2"
    assert ag.receive(lambda m: m.conversation_id == "x-2") is None
    assert ag.receive().conversation_id == "x-1"  # el otro sigue en el buzón, en orden
    assert ag.receive() is None


def test_block_suspende_el_behaviour():
    b = Contador(BaseAgent("a"), 250)
    b.block(500)
    for _ in range(4):
        b.action(DT)
    assert b.disparos == [3, 4]
