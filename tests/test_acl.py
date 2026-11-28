"""Pruebas del ACL extendido: performativas FIPA, respuestas y timestamps de simulación."""
from core.acl import AID, ACLMessage, Performative, PROTOCOLO_CONTRACT_NET
from core.behaviours import BaseAgent


def test_performativas_contract_net_presentes():
    for nombre in ("CFP", "PROPOSE", "ACCEPT_PROPOSAL", "REJECT_PROPOSAL", "AGREE", "REFUSE", "FAILURE",
                   "INFORM", "REQUEST"):
        assert Performative(nombre).value == nombre


def test_reply_conserva_conversacion_y_receptor():
    cfp = ACLMessage(Performative.CFP, sender=AID("Estacion_1"), conversation_id="Estacion_1-1",
                     protocol=PROTOCOLO_CONTRACT_NET, data={"kwh": 12})
    reply = cfp.create_reply(Performative.PROPOSE)
    assert reply.performative == Performative.PROPOSE
    assert [a.local_name for a in reply.receivers] == ["Estacion_1"]
    assert reply.conversation_id == "Estacion_1-1"
    assert reply.protocol == PROTOCOLO_CONTRACT_NET


def test_reply_sin_emisor_no_tiene_receptores():
    assert ACLMessage(Performative.INFORM).create_reply().receivers == []


def test_reply_by_vencido():
    msg = ACLMessage(Performative.CFP, reply_by=2.0)
    assert not msg.vencido(2.0)
    assert msg.vencido(2.25)
    assert not ACLMessage(Performative.CFP).vencido(1e9)  # sin plazo, nunca vence


def test_timestamp_es_tiempo_de_simulacion(plataforma):
    a, b = BaseAgent("A"), BaseAgent("B")
    plataforma.register_agent(a)
    plataforma.register_agent(b)
    plataforma.run_pasos(1)  # 1 paso = 4 sub-ticks = t = 1.0 s
    msg = ACLMessage(Performative.INFORM, receivers=[b.aid])
    a.send(msg)
    assert msg.timestamp == plataforma.reloj.t == 1.0
