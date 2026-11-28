"""
Mensajes ACL para la interfaz: texto explicativo, color y significado de cada performativa. Sin PyGame.

Lo usan la fachada `sim.simulacion` (para la instantánea) y cualquier frontend.
"""
from __future__ import annotations

from typing import Any, List

from core.acl import COLOR_POR_PERFORMATIVA, Performative as P

COLOR_INFORM = (170, 190, 215)   # color por defecto (INFORM, REQUEST, AGREE…)

EXPLICACION = {
    P.CFP: "Convocatoria: el comprador pide ofertas",
    P.PROPOSE: "Oferta del vendedor",
    P.ACCEPT_PROPOSAL: "Adjudicación al ganador",
    P.REJECT_PROPOSAL: "Oferta no adjudicada",
    P.REFUSE: "El vendedor no puede ofertar",
    P.FAILURE: "Incumplimiento del vendedor",
    P.INFORM: "Informe",
    P.REQUEST: "Petición de turno de carga",
    P.AGREE: "Turno concedido",
}


def color_de(p: P) -> tuple:
    return COLOR_POR_PERFORMATIVA.get(p, COLOR_INFORM)



def describir_rayo(b: Any) -> List[str]:
    """Líneas de texto que explican qué dice el mensaje, con sus kWh y precios."""
    d = b.data or {}
    p = b.performative
    lineas = [f"{p.value}: {b.sender_name} -> {b.receiver_name}", EXPLICACION.get(p, "")]
    if p == P.CFP:
        lineas.append(f"necesita {d.get('kwh', 0):.1f} kWh, paga hasta S/ {d.get('precio_max', 0):.2f}/kWh")
    elif p == P.PROPOSE:
        lineas.append(f"ofrece {d.get('kwh', 0):.1f} kWh a S/ {d.get('precio', 0):.2f}/kWh")
    elif p == P.ACCEPT_PROPOSAL:
        lineas.append(f"compra {d.get('kwh', 0):.1f} kWh a S/ {d.get('precio', 0):.2f}/kWh")
    elif p in (P.REJECT_PROPOSAL, P.REFUSE):
        if b.content:
            lineas.append(f"motivo: {b.content}")
    elif p in (P.INFORM, P.FAILURE) and b.content == "contrato":
        lineas.append(f"pedido {d.get('kwh_pedido', 0):.1f} kWh, entregado {d.get('kwh_entregado', 0):.1f} kWh "
                      f"a S/ {d.get('precio', 0):.2f}/kWh")
    elif p == P.INFORM and b.content == "carga_completada":
        lineas.append(f"{d.get('ve_id', '?')} terminó de cargar (SoC {d.get('soc', 0) * 100:.0f}%, "
                      f"esperó {d.get('espera_pasos', 0)} pasos)")
    elif p == P.INFORM and b.content == "demanda_perdida":
        lineas.append(f"VE sin atender ({d.get('motivo', '?')})")
    elif p == P.REQUEST and b.content == "estado_cola":
        lineas.append("la flota pregunta qué tan llena está la estación")
    elif p == P.INFORM and b.content == "estado_cola":
        lineas.append(f"lectura ruidosa de la cola: {['corta', 'media', 'larga'][int(d.get('lectura', 0))]}")
    elif d:
        lineas.append(", ".join(f"{k}={v}" for k, v in d.items()))
    lineas.append(f"enviado en t={b.t:.2f} s   conversación {b.conversation_id or '-'}")
    return [x for x in lineas if x]
