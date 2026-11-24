"""
FIPA-ACL: performativas, identificadores de agente y mensajes.

Adaptado del demo del profesor (Zombies_v2, agents/acl.py). Cambios respecto al demo:
  * Se agregan las performativas del Contract-Net (CFP, PROPOSE, ACCEPT/REJECT_PROPOSAL,
    AGREE, REFUSE, FAILURE).
  * Se agregan `conversation_id`, `protocol` y `reply_by` (campos FIPA) para correlacionar
    las ofertas de una misma subasta y manejar timeouts.
  * El `timestamp` es tiempo de SIMULACIÓN (no `time.time()`), requisito de reproducibilidad.
  * El DFService y la plataforma viven en archivos aparte (df.py, plataforma.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple


class Performative(str, Enum):
    """Actos de habla (Searle/FIPA): cada mensaje no solo informa, también *hace* algo."""

    # Ya existentes en el demo
    INFORM = "INFORM"
    REQUEST = "REQUEST"
    ALERT = "ALERT"
    CONFIRM = "CONFIRM"
    # Contract-Net (el comprador anuncia una necesidad y adjudica a la mejor oferta)
    CFP = "CFP"                              # Call For Proposal: abre la subasta
    PROPOSE = "PROPOSE"                      # oferta del vendedor (kWh, precio)
    ACCEPT_PROPOSAL = "ACCEPT_PROPOSAL"      # adjudicación al ganador
    REJECT_PROPOSAL = "REJECT_PROPOSAL"      # oferta no adjudicada
    # FIPA-Request y resultados
    AGREE = "AGREE"
    REFUSE = "REFUSE"                        # el vendedor no puede ofertar
    FAILURE = "FAILURE"                      # incumplimiento (p. ej. una nube redujo la producción)
    NOT_UNDERSTOOD = "NOT_UNDERSTOOD"


# Nombres de protocolos FIPA usados en `ACLMessage.protocol`
PROTOCOLO_CONTRACT_NET = "fipa-contract-net"
PROTOCOLO_REQUEST = "fipa-request"


@dataclass(frozen=True)
class AID:
    """Identificador de agente (Agent IDentifier)."""

    local_name: str
    is_local_name: bool = True


@dataclass
class ACLMessage:
    performative: Performative
    sender: Optional[AID] = None
    receivers: List[AID] = field(default_factory=list)
    content: str = ""
    data: dict = field(default_factory=dict)  # carga útil estructurada: {"kwh": 12, "precio": 0.31}
    conversation_id: str = ""                 # une todos los mensajes de una misma subasta
    protocol: str = ""
    reply_by: Optional[float] = None          # plazo (tiempo de plataforma, s) para responder
    timestamp: float = 0.0                    # lo fija la plataforma al enviar (tiempo sim)

    def add_receiver(self, aid: AID) -> None:
        self.receivers.append(aid)

    def create_reply(self, performative: Performative = Performative.CONFIRM) -> "ACLMessage":
        """Respuesta al emisor, conservando conversación y protocolo (como en JADE)."""
        reply = ACLMessage(
            performative=performative,
            conversation_id=self.conversation_id,
            protocol=self.protocol,
        )
        if self.sender is not None:
            reply.add_receiver(self.sender)
        return reply

    def vencido(self, t_actual: float) -> bool:
        """True si ya pasó `reply_by` (el receptor debe ignorar o rechazar la oferta)."""
        return self.reply_by is not None and t_actual > self.reply_by


@dataclass
class VisualRadioBeam:
    """Dato puro (sin PyGame) para dibujar un mensaje como rayo entre emisor y receptor."""

    sender_name: str
    receiver_name: str
    performative: Performative
    content: str
    ttl: float = 0.85
    max_ttl: float = 0.85
    data: dict = field(default_factory=dict)   # copia de la carga útil, para mostrarla al inspeccionar el rayo
    conversation_id: str = ""
    t: float = 0.0                             # tiempo de simulación en que se envió


@dataclass
class VisualEffect:
    """Texto flotante 2D (p. ej. 'APAGÓN!', 'VENDIDO 12 kWh')."""

    position: List[float]
    color: Tuple[int, int, int]
    label: str
    ttl: float = 1.2
    max_ttl: float = 1.2


# Mapa de apoyo a la parte visual y a los logs
COLOR_POR_PERFORMATIVA: Dict[Performative, Tuple[int, int, int]] = {
    Performative.CFP: (90, 160, 255),               # azul
    Performative.PROPOSE: (250, 215, 80),           # amarillo
    Performative.ACCEPT_PROPOSAL: (95, 230, 130),   # verde
    Performative.REJECT_PROPOSAL: (255, 100, 100),  # rojo
    Performative.FAILURE: (255, 100, 100),
    Performative.REFUSE: (200, 140, 140),
}
