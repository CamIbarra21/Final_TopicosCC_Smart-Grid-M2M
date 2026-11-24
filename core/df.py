"""
Directory Facilitator (DF): páginas amarillas de la plataforma.

Diferencias con el demo: el DF del profesor era un diccionario GLOBAL de clase y solo buscaba
por nombre. Aquí es una INSTANCIA por plataforma (episodios y tests independientes) y permite
buscar por TIPO DE SERVICIO (p. ej. "venta_energia"), que es lo que hace posible la *apertura*
de un sistema multiagente abierto: un generador nuevo se registra y los compradores lo
descubren en el siguiente CFP sin que nadie los reconfigure.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, TYPE_CHECKING

if TYPE_CHECKING:  # solo para anotaciones; evita importación circular
    from core.behaviours import BaseAgent


class DFService:
    def __init__(self) -> None:
        self._agentes: Dict[str, "BaseAgent"] = {}
        self._servicios: Dict[str, Set[str]] = {}  # servicio -> nombres de agentes

    def register(self, agent: "BaseAgent", servicios: Iterable[str] = ()) -> None:
        """Registra (o amplía el registro de) un agente con los servicios que ofrece."""
        self._agentes[agent.local_name] = agent
        for s in servicios:
            self._servicios.setdefault(s, set()).add(agent.local_name)

    def deregister(self, agent: "BaseAgent") -> None:
        self._agentes.pop(agent.local_name, None)
        for nombres in self._servicios.values():
            nombres.discard(agent.local_name)

    def retirar_servicio(self, agent: "BaseAgent", servicio: str) -> None:
        """Deja de anunciar UN servicio (el agente sigue registrado con los demás)."""
        self._servicios.get(servicio, set()).discard(agent.local_name)

    def search(self, servicio: str) -> List["BaseAgent"]:
        """Agentes vivos que ofrecen `servicio`, ordenados por nombre (determinismo)."""
        nombres = sorted(self._servicios.get(servicio, ()))
        return [self._agentes[n] for n in nombres if n in self._agentes and self._agentes[n].alive]

    def get_agent(self, local_name: str) -> Optional["BaseAgent"]:
        return self._agentes.get(local_name)

    def all_agents(self) -> List["BaseAgent"]:
        return [self._agentes[n] for n in sorted(self._agentes)]
