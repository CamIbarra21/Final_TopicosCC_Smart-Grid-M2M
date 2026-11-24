"""
Base de los agentes de energía: un ciclo por sub-tick que reparte el buzón entre los papeles del
Contract-Net (comprador / vendedor) y los hooks propios de cada agente.

Orden dentro de cada sub-tick: primero se procesan los mensajes recibidos y luego, si corresponde,
se ejecuta el hook de INICIO (sub-tick 0: decidir y abrir CFP) o de CIERRE (último sub-tick: escribir
el medidor). Así, al inicio del paso ya se conocen los INFORM/FAILURE del paso anterior y al cierre
ya se recibieron los ACCEPT.
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from core.acl import ACLMessage, AID, PROTOCOLO_CONTRACT_NET, Performative as P
from core.behaviours import BaseAgent, CyclicBehaviour
from market.contract_net import CompradorCN, VendedorCN, aids_monitor

_PARA_COMPRADOR = (P.PROPOSE, P.REFUSE, P.INFORM, P.FAILURE)
_PARA_VENDEDOR = (P.CFP, P.ACCEPT_PROPOSAL, P.REJECT_PROPOSAL)


class _Ciclo(CyclicBehaviour):
    def action(self, dt: float) -> None:
        self.my_agent.ciclo()


class AgenteEnergia(BaseAgent):
    SERVICIOS: Tuple[str, ...] = ()

    def __init__(self, nombre: str, rol: str) -> None:
        super().__init__(nombre, rol)
        self.comprador: Optional[CompradorCN] = None
        self.vendedor: Optional[VendedorCN] = None
        self.margen_oferta: float = 0.0

    # --- acceso al mundo (percepción; nunca al estado de otro agente) ---------------------
    @property
    def entorno(self) -> Any:
        return self.platform.entorno

    @property
    def mercado(self) -> Any:
        return self.platform.mercado

    @property
    def dt_h(self) -> float:
        """Duración del paso en horas (kWh = kW × dt_h)."""
        return self.platform.config.tiempo.minutos_por_paso / 60.0

    def escribir_medidor(self, kw: float) -> None:
        self.mercado.medidores.escribir(self.local_name, kw)

    def monitores(self) -> List[AID]:
        return aids_monitor(self)

    # --- ciclo de vida ---------------------------------------------------------------------
    def setup(self) -> None:
        nodo = self.entorno.red.nodos.get(self.local_name) if self.entorno is not None else None
        if nodo is not None:
            self.pos = list(nodo.pos)
        if self.SERVICIOS:
            self.registrar_en_df(*self.SERVICIOS)
        self.add_behaviour(_Ciclo(self))

    def usar_comprador(self) -> None:
        self.comprador = CompradorCN(self, self.mercado.cfg.modo_subasta)

    def usar_vendedor(self) -> None:
        self.vendedor = VendedorCN(self, self.mercado.cfg.kwh_minimo)

    def ciclo(self) -> None:
        r = self.platform.reloj
        msgs = list(self.mailbox)
        self.mailbox.clear()
        cn_comprador, cn_vendedor, otros = [], [], []
        for m in msgs:
            if m.protocol == PROTOCOLO_CONTRACT_NET and m.performative in _PARA_COMPRADOR:
                cn_comprador.append(m)
            elif m.protocol == PROTOCOLO_CONTRACT_NET and m.performative in _PARA_VENDEDOR:
                cn_vendedor.append(m)
            else:
                otros.append(m)
        if self.comprador is not None:
            self.comprador.recibir(cn_comprador)
        if self.vendedor is not None:
            self.vendedor.recibir(cn_vendedor)
        for m in otros:
            self.al_mensaje(m)
        if r.es_inicio_de_paso:
            if self.vendedor is not None:
                self.vendedor.nuevo_paso()
            self.al_inicio_de_paso()
        if r.subtick == r.cfg.subticks - 1:
            self.al_cierre_de_paso()

    # --- hooks que sobreescribe cada agente --------------------------------------------------
    def preparar_paso(self) -> None:
        """Fase de DECISIÓN: la plataforma la llama para todos los agentes al inicio del paso, antes de que
        cualquiera actúe. Así lo que un agente anuncia en el DF (p. ej. "vendo") ya está actualizado cuando
        los compradores buscan vendedores, sin depender del orden de ejecución."""

    def al_inicio_de_paso(self) -> None: ...
    def al_cierre_de_paso(self) -> None: ...
    def al_mensaje(self, m: ACLMessage) -> None: ...
    def al_adjudicar(self, adjudicacion: Any) -> None: ...
    def al_resultado_contrato(self, m: ACLMessage) -> None: ...

    # --- lado vendedor (lo usa VendedorCN) -----------------------------------------------------
    def energia_ofertable_kwh(self) -> float:
        return 0.0

    def precio_minimo(self) -> Optional[float]:
        return None

    def entregar(self, kwh: float) -> float:
        return 0.0

    def estado_publico(self) -> dict:
        """Lectura para el render/HUD (solo lectura; nunca la usa otro agente para decidir)."""
        return {"nombre": self.local_name, "rol": self.rol}
