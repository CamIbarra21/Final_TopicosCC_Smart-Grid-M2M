"""
Comportamientos estilo JADE: Behaviour, CyclicBehaviour, OneShotBehaviour, TickerBehaviour,
ParallelBehaviour, y la clase base de agente (BaseAgent).

Adaptado del demo del profesor (Zombies_v2, agents/behaviours.py). La API es la misma
(períodos en milisegundos de plataforma). Cambios:
  * `BaseAgent` es 2D (`pos`), tiene `rol` y un generador aleatorio propio `rng` con semilla.
  * `receive(plantilla)` permite recibir selectivamente (como `MessageTemplate` de JADE), útil
    para que un comprador solo lea las ofertas de SU subasta (`conversation_id`).
  * Corrección: en el demo, un behaviour agregado desde dentro de otro `action()` se perdía al
    reconstruir la lista; aquí solo se eliminan los behaviours terminados.
"""
from __future__ import annotations

from collections import deque
from typing import Callable, Deque, List, Optional, TYPE_CHECKING

import numpy as np

from core.acl import AID, ACLMessage

if TYPE_CHECKING:
    from core.df import DFService
    from core.plataforma import AgentPlatform

Plantilla = Callable[[ACLMessage], bool]


class Behaviour:
    def __init__(self, agent: "BaseAgent") -> None:
        self.my_agent = agent
        self._done = False
        self._block_timer: float = 0.0

    def block(self, millis: float) -> None:
        """Suspende el behaviour `millis` ms de plataforma."""
        self._block_timer = millis / 1000.0

    def tick_timer(self, dt: float) -> bool:
        if self._block_timer > 0.0:
            self._block_timer -= dt
            return False
        return True

    def action(self, dt: float) -> None:
        raise NotImplementedError

    def done(self) -> bool:
        return self._done


class CyclicBehaviour(Behaviour):
    """Se ejecuta en cada sub-tick; nunca termina (buzón, capa reactiva)."""

    def done(self) -> bool:
        return False


class OneShotBehaviour(Behaviour):
    """Se ejecuta una sola vez (p. ej. resolver Value Iteration en el setup)."""

    def action(self, dt: float) -> None:
        self.on_execute()
        self._done = True

    def on_execute(self) -> None:
        raise NotImplementedError


class TickerBehaviour(Behaviour):
    """Se ejecuta cada `period_ms`. `initial_delay_ms` escalona los primeros disparos para que
    todos los agentes no abran su subasta en el mismo instante."""

    def __init__(self, agent: "BaseAgent", period_ms: float, initial_delay_ms: Optional[float] = None) -> None:
        super().__init__(agent)
        self.period: float = period_ms / 1000.0
        self.elapsed: float = 0.0 if initial_delay_ms is None else (self.period - initial_delay_ms / 1000.0)

    def action(self, dt: float) -> None:
        if not self.tick_timer(dt):
            return
        self.elapsed += dt
        if self.elapsed >= self.period - 1e-9:  # tolerancia por acumulación en coma flotante
            self.elapsed %= self.period
            if self.elapsed > self.period - 1e-9:
                self.elapsed = 0.0
            self.on_tick()

    def on_tick(self) -> None:
        raise NotImplementedError


class ParallelBehaviour(Behaviour):
    """Varios behaviours a la vez: base de un agente híbrido (capa reactiva + deliberativa)."""

    def __init__(self, agent: "BaseAgent") -> None:
        super().__init__(agent)
        self.sub_behaviours: List[Behaviour] = []

    def add_sub_behaviour(self, behaviour: Behaviour) -> None:
        self.sub_behaviours.append(behaviour)

    def action(self, dt: float) -> None:
        for sub in list(self.sub_behaviours):
            sub.action(dt)
        self.sub_behaviours = [s for s in self.sub_behaviours if not s.done()]

    def done(self) -> bool:
        return len(self.sub_behaviours) == 0


class BaseAgent:
    """Agente base. Un agente NUNCA lee ni modifica el estado de otro: solo envía mensajes ACL."""

    def __init__(self, local_name: str, rol: str = "") -> None:
        self.local_name = local_name
        self.aid = AID(local_name=local_name, is_local_name=True)
        self.rol = rol
        self.platform: Optional["AgentPlatform"] = None
        self.mailbox: Deque[ACLMessage] = deque()
        self.behaviours: List[Behaviour] = []
        self.alive: bool = True
        self.pos: List[float] = [0.0, 0.0]  # posición 2D en el mapa (solo para visualización/red)
        # Lo asigna la plataforma al registrar el agente (flujo propio, estable por nombre).
        self.rng: np.random.Generator = np.random.default_rng(0)

    # --- ciclo de vida -------------------------------------------------------------------
    def setup(self) -> None:
        """Se invoca al registrar el agente; aquí se agregan behaviours y se registra en el DF."""

    @property
    def df(self) -> "DFService":
        assert self.platform is not None, "el agente aún no está registrado en una plataforma"
        return self.platform.df

    def registrar_en_df(self, *servicios: str) -> None:
        self.df.register(self, servicios)

    def add_behaviour(self, behaviour: Behaviour) -> None:
        self.behaviours.append(behaviour)

    def do_delete(self) -> None:
        """Baja del agente (apertura: los agentes pueden salir en caliente)."""
        if self.platform is not None:
            self.platform.remove_agent(self.local_name)
        else:
            self.alive = False

    # --- mensajería ----------------------------------------------------------------------
    def post_message(self, msg: ACLMessage) -> None:
        self.mailbox.append(msg)

    def receive(self, plantilla: Optional[Plantilla] = None) -> Optional[ACLMessage]:
        """Saca del buzón el primer mensaje (que cumpla `plantilla`, si se da)."""
        if plantilla is None:
            return self.mailbox.popleft() if self.mailbox else None
        for i, msg in enumerate(self.mailbox):
            if plantilla(msg):
                del self.mailbox[i]
                return msg
        return None

    def send(self, msg: ACLMessage) -> None:
        msg.sender = self.aid
        if self.platform is not None:
            self.platform.send(msg)

    # --- ejecución -----------------------------------------------------------------------
    def step(self, dt: float) -> None:
        if not self.alive:
            return
        for b in list(self.behaviours):
            if not self.alive:
                break
            b.action(dt)
        self.behaviours = [b for b in self.behaviours if not b.done()]
