"""
Interfaz de las políticas de decisión.

E1 (reactiva), E2 (MDP) y E3 (POMDP) comparten el MISMO mecanismo de subasta; solo cambia la política
que decide QUÉ ofrecer o A DÓNDE ir. Por eso las políticas viven aparte de los agentes y se inyectan.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Protocol, Tuple


@dataclass(frozen=True)
class ObsBateria:
    """Lo que una batería sabe para decidir en este paso (todo observable por ella misma o público)."""

    soc: float               # fracción 0..1
    capacidad_kwh: float
    potencia_kw: float
    eficiencia: float        # por sentido (carga y descarga)
    soc_min: float
    soc_max: float
    dt_h: float
    hora: float
    franja: int              # 0..95
    nivel_tarifa: str        # valle | normal | pico
    tarifa_compra: float     # S/kWh de la red externa
    precio_venta_red: float  # S/kWh que paga la red por inyectar


@dataclass(frozen=True)
class DecisionBateria:
    modo: str                # "vender" | "comprar" | "mantener"
    kwh: float = 0.0
    precio: float = 0.0      # vender: precio MÍNIMO; comprar: precio MÁXIMO (S/kWh)
    # Q(s, a) del estado actual para (mantener, cargar, descargar). Solo lo llena el MDP (E2); es para mostrar
    # en pantalla por qué eligió esa acción, no lo usa nadie para decidir.
    valores: Tuple[float, ...] = ()


class PoliticaBateria(Protocol):
    def decidir(self, obs: ObsBateria) -> DecisionBateria: ...


@dataclass(frozen=True)
class ObsFlota:
    """Entrada de la política de la flota para un VE que necesita cargar."""

    soc: float
    hora: float
    distancias: Dict[str, float]   # estación -> distancia en el mapa
    franja: int = 0                # franja de 15 min del día (0..95)
    # estación -> creencia sobre su congestión (libre, media, saturada); solo con políticas `usa_informacion`
    creencias: Optional[Dict[str, Tuple[float, ...]]] = None


class PoliticaFlota(Protocol):
    """Opcional: `usa_informacion = True` hace que la flota consulte a las estaciones y mantenga creencias (E3)."""

    def ordenar_estaciones(self, obs: ObsFlota) -> List[str]:
        """Estaciones en orden de preferencia; la flota prueba la primera y pasa a la siguiente si hay REFUSE."""
        ...
