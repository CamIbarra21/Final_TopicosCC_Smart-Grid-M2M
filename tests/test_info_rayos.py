"""Texto del panel de inspección de mensajes (sin PyGame)."""
from core.acl import Performative as P, VisualRadioBeam
from graphics.info import describir_rayo


def rayo(perf, content="", **data):
    return VisualRadioBeam("A", "B", perf, content, data=data, conversation_id="A-3", t=1.5)


def test_cfp_muestra_kwh_y_precio_maximo():
    txt = " ".join(describir_rayo(rayo(P.CFP, kwh=27.5, precio_max=0.62)))
    assert "CFP: A -> B" in txt and "27.5 kWh" in txt and "0.62" in txt and "A-3" in txt


def test_propose_accept_y_contrato():
    assert "12.0 kWh a S/ 0.31" in " ".join(describir_rayo(rayo(P.PROPOSE, kwh=12, precio=0.31)))
    assert "compra 5.0 kWh" in " ".join(describir_rayo(rayo(P.ACCEPT_PROPOSAL, kwh=5, precio=0.4)))
    t = " ".join(describir_rayo(rayo(P.FAILURE, "contrato", kwh_pedido=10, kwh_entregado=4, precio=0.3)))
    assert "pedido 10.0" in t and "entregado 4.0" in t


def test_reject_con_motivo_y_carga_completada():
    assert "motivo: vencida" in " ".join(describir_rayo(rayo(P.REJECT_PROPOSAL, "vencida")))
    t = " ".join(describir_rayo(rayo(P.INFORM, "carga_completada", ve_id="Flota_1-VE2", soc=0.9, espera_pasos=1)))
    assert "Flota_1-VE2" in t and "90%" in t
