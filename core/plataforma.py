"""
Plataforma multiagente (equivalente al AMS + MTS de JADE) SIN PyGame.

Adaptado de `AgentPlatform` del demo del profesor. Cambios clave:
  * No depende de un "edificio" ni de efectos 3D/sonido: la simulación corre headless. El
    render (graphics/) solo LEE `radio_beams`, `efectos` y `console_logs`.
  * Cada `step()` es UN sub-tick. Los mensajes enviados en el sub-tick k se entregan al INICIO
    del sub-tick k+1, así el resultado NO depende del orden en que se ejecutan los agentes
    (determinismo). Un Contract-Net (CFP, PROPOSE, ACCEPT/REJECT, INFORM) usa 4 sub-ticks.
  * Toda la aleatoriedad sale de `numpy.random.default_rng` con una semilla y un flujo propio
    por agente (`rng_para`), de modo que agregar un agente en caliente no altera los flujos
    de los demás.
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import replace
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple, TYPE_CHECKING

import numpy as np

from core.acl import ACLMessage, VisualEffect, VisualRadioBeam
from core.config import Config
from core.df import DFService
from core.reloj import RelojSim
from core.rng import rng_para

if TYPE_CHECKING:
    from core.behaviours import BaseAgent

Color = Tuple[int, int, int]


class AgentPlatform:
    def __init__(
        self,
        config: Optional[Config] = None,
        *,
        visual: bool = False,
        registrar_traza: bool = False,
    ) -> None:
        """
        visual: si True guarda rayos de radio y efectos flotantes para el renderer (en headless
                se omiten, porque nadie los lee).
        registrar_traza: si True guarda cada mensaje enviado en `traza` (tests y logs).
        """
        self.config = config or Config()
        self.reloj = RelojSim(self.config.tiempo)
        self.df = DFService()
        self.agents: Dict[str, "BaseAgent"] = {}
        self.contadores: Counter = Counter()
        self.console_logs: Deque[Tuple[str, str, Color]] = deque(maxlen=200)
        self.visual = visual
        self.radio_beams: List[VisualRadioBeam] = []
        self.efectos: List[VisualEffect] = []
        self.registrar_traza = registrar_traza
        self.traza: List[Tuple[float, str, str, str, str, str]] = []

        # El entorno (clima, demanda, red) NO es un agente: avanza con un hook al inicio de cada
        # paso de mercado, antes de que los agentes actúen, y los agentes solo lo perciben.
        self.hooks_inicio_de_paso: List[Callable[[RelojSim], None]] = []
        self.entorno: Optional[Any] = None
        # Hooks de CIERRE: se invocan al final del último sub-tick del paso, después de que todos los
        # agentes escribieron sus medidores (la liquidación física de la red corre aquí).
        self.hooks_fin_de_paso: List[Callable[[RelojSim], None]] = []
        self.mercado: Optional[Any] = None  # contexto del mercado (medidores, liquidación); lo pone sim/construir

        self._cola_mensajes: List[ACLMessage] = []  # enviados en este sub-tick, se entregan en el próximo
        self._en_step = False
        self._altas: List["BaseAgent"] = []
        self._bajas: List[str] = []
        self._seq_conversacion = 0
        self.rng = self.rng_para("__plataforma__")  # flujo propio para el entorno

    # --- aleatoriedad reproducible --------------------------------------------------------
    def rng_para(self, nombre: str) -> np.random.Generator:
        """Generador con semilla = (semilla global, hash estable del nombre); ver core/rng.py."""
        return rng_para(self.config.semilla, nombre)

    def nuevo_conversation_id(self, prefijo: str) -> str:
        """Identificador determinista de conversación (p. ej. 'Estacion_1-7')."""
        self._seq_conversacion += 1
        return f"{prefijo}-{self._seq_conversacion}"

    # --- registro de agentes (apertura) ---------------------------------------------------
    def register_agent(self, agent: "BaseAgent") -> None:
        """Alta de agente. Durante un `step` se difiere al final del sub-tick."""
        if agent.local_name in self.agents or any(a.local_name == agent.local_name for a in self._altas):
            raise ValueError(f"ya existe un agente llamado {agent.local_name!r}")
        if self._en_step:
            self._altas.append(agent)
        else:
            self._activar(agent)

    def _activar(self, agent: "BaseAgent") -> None:
        agent.platform = self
        agent.rng = self.rng_para(agent.local_name)
        self.agents[agent.local_name] = agent
        agent.setup()

    def remove_agent(self, local_name: str) -> None:
        """Baja de agente. Sale del DF de inmediato; se retira de la plataforma al fin del sub-tick."""
        agent = self.agents.get(local_name)
        if agent is None:
            return
        agent.alive = False
        self.df.deregister(agent)
        if self._en_step:
            self._bajas.append(local_name)
        else:
            self.agents.pop(local_name, None)

    # --- mensajería -----------------------------------------------------------------------
    def send(self, msg: ACLMessage) -> None:
        """Encola el mensaje; se entrega al inicio del siguiente sub-tick (una copia por receptor)."""
        msg.timestamp = self.reloj.t
        emisor = msg.sender.local_name if msg.sender else "Sistema"
        for rec in msg.receivers:
            copia = replace(msg, receivers=[rec], data=dict(msg.data))
            self._cola_mensajes.append(copia)
            self.contadores["mensajes_enviados"] += 1
            self.contadores[f"msg_{msg.performative.value}"] += 1
            if self.visual:
                self.radio_beams.append(
                    VisualRadioBeam(emisor, rec.local_name, msg.performative, msg.content,
                                    data=dict(msg.data), conversation_id=msg.conversation_id, t=msg.timestamp)
                )
            if self.registrar_traza:
                self.traza.append(
                    (msg.timestamp, emisor, rec.local_name, msg.performative.value,
                     msg.content, msg.conversation_id)
                )

    def _entregar_mensajes(self) -> None:
        pendientes, self._cola_mensajes = self._cola_mensajes, []
        for msg in pendientes:
            destino = self.agents.get(msg.receivers[0].local_name)
            if destino is not None and destino.alive:
                destino.post_message(msg)
            else:
                self.contadores["mensajes_perdidos"] += 1

    # --- registro y efectos ---------------------------------------------------------------
    def log(self, texto: str, color: Color = (215, 228, 240)) -> None:
        r = self.reloj
        self.console_logs.append((f"d{r.dia} {r.hora_str()}", texto, color))

    def spawn_effect(self, pos: List[float], color: Color, label: str) -> None:
        if self.visual:
            self.efectos.append(VisualEffect(position=list(pos), color=color, label=label))

    # --- bucle principal ------------------------------------------------------------------
    def step(self, dt: Optional[float] = None) -> None:
        """Avanza UN sub-tick: entrega mensajes, ejecuta agentes y avanza el reloj."""
        if dt is None:
            dt = self.config.tiempo.dt_subtick
        self._en_step = True
        try:
            if self.reloj.es_inicio_de_paso:
                for hook in self.hooks_inicio_de_paso:
                    hook(self.reloj)
            self._entregar_mensajes()
            for agent in list(self.agents.values()):
                if agent.alive:
                    agent.step(dt)
            if self.reloj.subtick == self.config.tiempo.subticks - 1:
                for hook in self.hooks_fin_de_paso:
                    hook(self.reloj)
        finally:
            self._en_step = False
        self._aplicar_altas_y_bajas()
        self._envejecer_visuales(dt)
        self.reloj.avanzar()

    def run_pasos(self, n_pasos: int) -> None:
        """Atajo para headless: avanza `n_pasos` pasos de mercado completos."""
        for _ in range(n_pasos * self.config.tiempo.subticks):
            self.step()

    def _aplicar_altas_y_bajas(self) -> None:
        for nombre in self._bajas:
            self.agents.pop(nombre, None)
        self._bajas.clear()
        altas, self._altas = self._altas, []
        for agent in altas:  # fuera de `_en_step`: si su setup() registra más agentes, entran de inmediato
            self._activar(agent)

    def _envejecer_visuales(self, dt: float) -> None:
        if not self.visual:
            return
        for b in self.radio_beams:
            b.ttl -= dt
        self.radio_beams = [b for b in self.radio_beams if b.ttl > 0.0]
        for e in self.efectos:
            e.ttl -= dt
            e.position[1] -= dt * 12.0  # el texto sube en pantalla
        self.efectos = [e for e in self.efectos if e.ttl > 0.0]
