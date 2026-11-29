"""
Subasta FIPA-Contract-Net de sobre cerrado, una ronda por paso de mercado.

Línea de tiempo (cada mensaje tarda UN sub-tick en llegar; ver docs/protocolo_contract_net.md):

    sub-tick 0  comprador  -> CFP(kwh, precio_max)            a todos los del DF "venta_energia"
    sub-tick 1  vendedores -> PROPOSE(kwh, precio) | REFUSE
    sub-tick 2  comprador  -> ACCEPT_PROPOSAL | REJECT_PROPOSAL   (adjudica por orden de mérito)
    sub-tick 3  vendedor   -> INFORM(entregado) | FAILURE(faltante)   (copia al MonitorAgent)

`adjudicar` es una función pura (fácil de probar). `CompradorCN` y `VendedorCN` son los "papeles"
del protocolo; los agentes los COMPONEN y solo hablan por mensajes ACL: nadie lee el estado de otro.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

from core.acl import ACLMessage, AID, PROTOCOLO_CONTRACT_NET, Performative as P

EPS = 1e-9
SERVICIO_VENTA = "venta_energia"
SERVICIO_MONITOR = "monitor"


@dataclass(frozen=True)
class Propuesta:
    vendedor: str
    kwh: float
    precio: float      # S/kWh ofertado


@dataclass(frozen=True)
class Asignacion:
    vendedor: str
    kwh: float
    precio_pago: float   # lo que realmente se paga (first-price: la oferta; Vickrey: el precio del mejor perdedor)
    precio_oferta: float


@dataclass
class Adjudicacion:
    aceptadas: List[Asignacion]
    rechazadas: List[Propuesta]

    @property
    def kwh_total(self) -> float:
        return sum(a.kwh for a in self.aceptadas)


def adjudicar(propuestas: List[Propuesta], kwh_necesarios: float, precio_max: float,
              modo: str = "first_price") -> Adjudicacion:
    """Orden de mérito: se adjudica de la oferta más barata a la más cara hasta cubrir `kwh_necesarios`.

    * Se descartan las ofertas por encima de `precio_max` (el comprador nunca paga más que su tope,
      porque siempre puede comprarle a la red externa).
    * Adjudicación PARCIAL: la última oferta aceptada puede cubrir solo lo que falta.
    * Empates (mismo precio): gana la de mayor cantidad y luego el nombre (determinismo).
    * first_price: cada ganador cobra su propia oferta.
    * vickrey: cada ganador cobra el precio de la mejor oferta PERDEDORA (la siguiente en el orden de mérito
      que no recibió nada); sin perdedores se paga `precio_max`. Con un solo ganador es la subasta de
      segundo precio clásica y hace que ofertar el costo real sea estrategia dominante.
    """
    if modo not in ("first_price", "vickrey"):
        raise ValueError(f"modo de subasta desconocido: {modo!r}")
    validas, descartadas = [], []
    for p in propuestas:
        (validas if p.kwh > EPS and p.precio <= precio_max + EPS else descartadas).append(p)
    orden = sorted(validas, key=lambda p: (p.precio, -p.kwh, p.vendedor))
    restante = max(0.0, kwh_necesarios)
    ganadoras, perdedoras = [], []
    for p in orden:
        if restante > EPS:
            k = min(p.kwh, restante)
            ganadoras.append((p, k))
            restante -= k
        else:
            perdedoras.append(p)
    precio_unico = perdedoras[0].precio if perdedoras else precio_max
    aceptadas = []
    for p, k in ganadoras:
        pago = p.precio if modo == "first_price" else min(precio_max, max(p.precio, precio_unico))
        aceptadas.append(Asignacion(p.vendedor, k, pago, p.precio))
    return Adjudicacion(aceptadas, perdedoras + descartadas)


def aids_monitor(agente: Any) -> List[AID]:
    """El MonitorAgent se descubre por el DF; recibe copia de los resultados (solo observa)."""
    return [m.aid for m in agente.df.search(SERVICIO_MONITOR)]


class CompradorCN:
    """Papel de comprador: abre el CFP, recoge ofertas, adjudica y responde."""

    def __init__(self, agente: Any, modo: str) -> None:
        self.agente = agente
        self.modo = modo
        self.subasta: Optional[Dict[str, Any]] = None
        self._cerradas: Set[str] = set()
        self.ultima: Optional[Adjudicacion] = None   # resultado de la subasta de este paso
        self._ultima_cerrada: Optional[Dict[str, Any]] = None   # pedido + ofertas + resultado, solo para mostrar

    def abrir(self, kwh: float, precio_max: float) -> bool:
        """Sub-tick 0: envía el CFP a los vendedores del DF (excepto uno mismo)."""
        ag = self.agente
        self.ultima = None
        vendedores = [a.aid for a in ag.df.search(SERVICIO_VENTA) if a.local_name != ag.local_name]
        if not vendedores or kwh <= EPS:
            self.subasta = None
            return False
        r = ag.platform.reloj
        cid = ag.platform.nuevo_conversation_id(ag.local_name)
        msg = ACLMessage(P.CFP, content="cfp", conversation_id=cid, protocol=PROTOCOLO_CONTRACT_NET,
                         data={"kwh": kwh, "precio_max": precio_max},
                         reply_by=r.t + r.cfg.dt_subtick)      # plazo: los vendedores responden en el sub-tick 1
        for v in vendedores:
            msg.add_receiver(v)
        ag.send(msg)
        self.subasta = {"cid": cid, "kwh": kwh, "precio_max": precio_max,
                        "t_cierre": r.t + 2 * r.cfg.dt_subtick, "propuestas": []}
        return True

    def recibir(self, msgs: List[ACLMessage]) -> None:
        """Procesa PROPOSE/REFUSE/INFORM/FAILURE y, llegado el momento, cierra la subasta."""
        ag = self.agente
        for m in msgs:
            if m.performative == P.PROPOSE:
                if self.subasta and m.conversation_id == self.subasta["cid"]:
                    self.subasta["propuestas"].append(Propuesta(m.sender.local_name, m.data["kwh"], m.data["precio"]))
                else:   # llegó después del cierre (timeout): se rechaza para que el vendedor libere la reserva
                    rep = m.create_reply(P.REJECT_PROPOSAL)
                    rep.content = "vencida"
                    ag.send(rep)
            elif m.performative in (P.INFORM, P.FAILURE):
                ag.al_resultado_contrato(m)
            # REFUSE: no hay nada que hacer, el vendedor simplemente no compite
        s = self.subasta
        if s and ag.platform.reloj.t >= s["t_cierre"] - EPS:
            self._cerrar()

    def _cerrar(self) -> None:
        ag = self.agente
        s = self.subasta
        self.subasta = None
        self._cerradas.add(s["cid"])
        adj = adjudicar(s["propuestas"], s["kwh"], s["precio_max"], self.modo)
        r = ag.platform.reloj
        for a in adj.aceptadas:
            m = ACLMessage(P.ACCEPT_PROPOSAL, content="accept", conversation_id=s["cid"],
                           protocol=PROTOCOLO_CONTRACT_NET, data={"kwh": a.kwh, "precio": a.precio_pago},
                           reply_by=r.t + r.cfg.dt_subtick)
            m.add_receiver(AID(a.vendedor))
            ag.send(m)
            ag.platform.log(f"{ag.local_name} compra {a.kwh:.1f} kWh a {a.vendedor} @ {a.precio_pago:.2f}",
                            (95, 230, 130))
        for p in adj.rechazadas:
            m = ACLMessage(P.REJECT_PROPOSAL, content="rechazada", conversation_id=s["cid"],
                           protocol=PROTOCOLO_CONTRACT_NET, data={})
            m.add_receiver(AID(p.vendedor))
            ag.send(m)
        self.ultima = adj
        self._ultima_cerrada = {"conversacion": s["cid"], "paso": r.paso, "kwh": s["kwh"], "precio_max": s["precio_max"],
                                "propuestas": list(s["propuestas"]), "adjudicacion": adj}
        ag.al_adjudicar(adj)

    def resumen(self) -> Optional[Dict[str, Any]]:
        """Lectura para el render: la subasta abierta o, si no hay, la última cerrada (pedido, ofertas y resultado).

        Cada oferta trae `resultado`: "aceptada" (con los kWh y el precio que se pagan), "rechazada" (otra fue más
        barata y ya se cubrió el pedido), "sobre el tope" (precio > precio_max) o "pendiente" (subasta abierta).
        """
        if self.subasta is not None:
            s = self.subasta
            return {"estado": "abierta", "conversacion": s["cid"], "paso": self.agente.platform.reloj.paso,
                    "kwh": s["kwh"], "precio_max": s["precio_max"], "modo": self.modo,
                    "propuestas": [{"vendedor": p.vendedor, "kwh": p.kwh, "precio": p.precio, "resultado": "pendiente"}
                                   for p in sorted(s["propuestas"], key=lambda p: (p.precio, -p.kwh, p.vendedor))]}
        c = self._ultima_cerrada
        if c is None:
            return None
        adj: Adjudicacion = c["adjudicacion"]
        ganadas = {a.vendedor: a for a in adj.aceptadas}
        filas = []
        for p in sorted(c["propuestas"], key=lambda p: (p.precio, -p.kwh, p.vendedor)):
            fila = {"vendedor": p.vendedor, "kwh": p.kwh, "precio": p.precio}
            if p.vendedor in ganadas:
                a = ganadas[p.vendedor]
                fila.update(resultado="aceptada", kwh_adjudicados=a.kwh, precio_pago=a.precio_pago)
            elif p.precio > c["precio_max"] + EPS:
                fila["resultado"] = "sobre el tope"
            else:
                fila["resultado"] = "rechazada"
            filas.append(fila)
        return {"estado": "cerrada", "conversacion": c["conversacion"], "paso": c["paso"], "kwh": c["kwh"],
                "precio_max": c["precio_max"], "modo": self.modo, "propuestas": filas,
                "kwh_adjudicados": adj.kwh_total}


class VendedorCN:
    """Papel de vendedor: responde a los CFP sin sobrevender y entrega lo adjudicado.

    El agente aporta cuatro cosas: `energia_ofertable_kwh()`, `precio_minimo()` (None = no vende),
    `margen_oferta` y `entregar(kwh)` (devuelve lo que realmente pudo entregar).
    """

    def __init__(self, agente: Any, kwh_minimo: float) -> None:
        self.agente = agente
        self.kwh_minimo = kwh_minimo
        self.reservado = 0.0

    def nuevo_paso(self) -> None:
        self.reservado = 0.0     # lo reservado y no adjudicado se pierde (una sola ronda por paso)

    def recibir(self, msgs: List[ACLMessage]) -> None:
        # Todos los CFP de este sub-tick llegan juntos. Se atienden por precio_max descendente (el que más
        # necesita se sirve primero) y, a igualdad, por nombre: así nunca se ofrece la misma energía dos veces.
        cfps = sorted((m for m in msgs if m.performative == P.CFP),
                      key=lambda m: (-m.data["precio_max"], m.sender.local_name))
        for m in cfps:
            self._responder(m)
        for m in msgs:
            if m.performative == P.ACCEPT_PROPOSAL:
                self._entregar(m)

    def _responder(self, cfp: ACLMessage) -> None:
        ag = self.agente
        r = ag.platform.reloj
        precio_max = cfp.data["precio_max"]
        precio_min = ag.precio_minimo()
        disponible = ag.energia_ofertable_kwh() - self.reservado
        if (cfp.vencido(r.t) or precio_min is None or precio_min > precio_max + EPS
                or disponible < max(self.kwh_minimo, EPS)):
            rep = cfp.create_reply(P.REFUSE)
            rep.content = "plazo" if cfp.vencido(r.t) else "sin_oferta"
            ag.send(rep)
            return
        kwh = min(cfp.data["kwh"], disponible)
        self.reservado += kwh
        # first-price: el precio de la oferta es el costo de oportunidad más una fracción de la ganancia posible
        precio = precio_min + ag.margen_oferta * (precio_max - precio_min)
        rep = cfp.create_reply(P.PROPOSE)
        rep.content = "propuesta"
        rep.data = {"kwh": kwh, "precio": precio}
        rep.reply_by = r.t + r.cfg.dt_subtick
        ag.send(rep)

    def _entregar(self, accept: ACLMessage) -> None:
        ag = self.agente
        pedido = accept.data["kwh"]
        entregado = ag.entregar(pedido)
        ok = entregado >= pedido - 1e-6
        rep = accept.create_reply(P.INFORM if ok else P.FAILURE)
        rep.content = "contrato"
        rep.data = {"comprador": accept.sender.local_name, "vendedor": ag.local_name, "kwh_pedido": pedido,
                    "kwh_entregado": entregado, "precio": accept.data["precio"]}
        for mon in aids_monitor(ag):
            rep.add_receiver(mon)
        ag.send(rep)
        if not ok:
            ag.platform.log(f"{ag.local_name} FALLA: entregó {entregado:.1f} de {pedido:.1f} kWh", (255, 100, 100))
