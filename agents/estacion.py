"""
Estación de carga: cola con prioridad (SoC crítico primero), búfer de energía y compra por Contract-Net.

Cada paso la estación compra la energía que le falta para los VE que tiene en cola o cargando
(déficit − stock), la recibe durante el paso y la reparte entre los puertos. Lo que no consiga en la
subasta lo cubre la red externa (último recurso), y por eso su medidor registra siempre la compra completa.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from agents.base_energia import AgenteEnergia
from agents.config import ConfigEstacion
from core.acl import ACLMessage, AID, PROTOCOLO_REQUEST, Performative as P


@dataclass
class EntradaCola:
    ve_id: str
    flota: AID
    soc: float
    cap_kwh: float
    soc_objetivo: float
    critico: bool
    seq: int
    paso_llegada: int
    paso_inicio: Optional[int] = None

    @property
    def deficit_kwh(self) -> float:
        return max(0.0, (self.soc_objetivo - self.soc) * self.cap_kwh)

    @property
    def prioridad(self):
        return (not self.critico, self.seq)    # críticos primero; luego orden de llegada


class EstacionCargaAgent(AgenteEnergia):
    SERVICIOS = ("estacion_carga",)

    def __init__(self, cfg: ConfigEstacion) -> None:
        super().__init__(cfg.nombre, "estacion")
        self.cfg = cfg
        self.cola: List[EntradaCola] = []
        self.en_carga: List[EntradaCola] = []
        self.stock_kwh = 0.0
        self._pedido_kwh = 0.0
        self._seq = 0
        self.ve_atendidos = 0
        self.kwh_entregados = 0.0

    def setup(self) -> None:
        super().setup()
        self.usar_comprador()

    # --- necesidad y precio ------------------------------------------------------------------
    def _atendiendo(self) -> List[EntradaCola]:
        return self.en_carga + self.cola

    def necesidad_kwh(self) -> float:
        """Déficit de los VE en cola o cargando − stock, acotado por búfer y por la potencia de la línea."""
        deficit = sum(e.deficit_kwh for e in self._atendiendo())
        tope = min(self.cfg.stock_max_kwh - self.stock_kwh, self.cfg.potencia_max_kw * self.dt_h)
        return max(0.0, min(deficit - self.stock_kwh, tope))

    def precio_max(self) -> float:
        """Tarifa externa × (1 + urgencia × fracción de VE críticos), con tope tarifa + margen.

        La tarifa externa es el techo natural: nadie paga más de lo que cuesta importar de la red.
        """
        m = self.mercado.cfg
        tarifa = self.entorno.tarifa_actual().precio_compra
        atendidos = self._atendiendo()
        frac = sum(1 for e in atendidos if e.critico) / len(atendidos) if atendidos else 0.0
        return min(tarifa * (1.0 + m.factor_urgencia * frac), tarifa + m.margen_tope)

    # --- ciclo -----------------------------------------------------------------------------
    def al_inicio_de_paso(self) -> None:
        need = self.necesidad_kwh()
        self._pedido_kwh = need if need >= self.mercado.cfg.kwh_minimo else 0.0
        if self._pedido_kwh > 0.0:
            self.comprador.abrir(self._pedido_kwh, self.precio_max())

    def al_cierre_de_paso(self) -> None:
        # La energía comprada llega durante el paso (el faltante lo pone la red) y se reparte a los VE.
        self.stock_kwh += self._pedido_kwh
        self.escribir_medidor(-self._pedido_kwh / self.dt_h)
        self._cargar()

    def _cargar(self) -> None:
        r = self.platform.reloj
        self.cola.sort(key=lambda e: e.prioridad)
        while len(self.en_carga) < self.cfg.puertos and self.cola:
            e = self.cola.pop(0)
            e.paso_inicio = r.paso
            self.en_carga.append(e)
        terminados = []
        for e in sorted(self.en_carga, key=lambda x: x.prioridad):
            kwh = min(self.cfg.kw_por_puerto * self.dt_h, e.deficit_kwh, self.stock_kwh)
            if kwh > 0.0:
                self.stock_kwh -= kwh
                self.kwh_entregados += kwh
                e.soc += kwh / e.cap_kwh
            if e.deficit_kwh <= 1e-6:
                terminados.append(e)
        for e in terminados:
            self.en_carga.remove(e)
            self.ve_atendidos += 1
            inf = ACLMessage(P.INFORM, content="carga_completada",
                             data={"ve_id": e.ve_id, "soc": e.soc, "estacion": self.local_name,
                                   "espera_pasos": e.paso_inicio - e.paso_llegada})
            inf.add_receiver(e.flota)
            for mon in self.monitores():
                inf.add_receiver(mon)
            self.send(inf)

    # --- FIPA-Request: el VE pide turno -------------------------------------------------------
    def congestion_real(self) -> int:
        """Nivel REAL de congestión (0 libre, 1 media, 2 saturada) según su propia ocupación. Es estado propio:
        los demás solo lo conocen por el reporte ruidoso de `al_mensaje`."""
        n = len(self._atendiendo())
        if n < self.cfg.puertos:
            return 0
        return 2 if n >= self.cfg.max_cola - 1 else 1

    def al_mensaje(self, m: ACLMessage) -> None:
        if m.performative != P.REQUEST or m.protocol != PROTOCOLO_REQUEST:
            return
        if m.content == "estado_cola":
            # Consulta de una flota con política POMDP: se responde con una lectura RUIDOSA (sensor imperfecto).
            rep = m.create_reply(P.INFORM)
            rep.content = "estado_cola"
            rep.data = {"lectura": self.entorno.percibir_lectura_cola(self.congestion_real(), self.rng)}
            self.send(rep)
            return
        if len(self._atendiendo()) >= self.cfg.max_cola:
            rep = m.create_reply(P.REFUSE)
            rep.content = "cola_llena"
        else:
            d = m.data
            self._seq += 1
            self.cola.append(EntradaCola(d["ve_id"], m.sender, d["soc"], d["cap_kwh"], d["soc_objetivo"],
                                         d["critico"], self._seq, self.platform.reloj.paso))
            rep = m.create_reply(P.AGREE)
            rep.content = "turno"
        self.send(rep)

    def estado_publico(self) -> dict:
        return {"nombre": self.local_name, "rol": self.rol, "cola": len(self.cola), "cargando": len(self.en_carga),
                "stock_kwh": self.stock_kwh, "atendidos": self.ve_atendidos, "puertos": self.cfg.puertos,
                "max_cola": self.cfg.max_cola, "kw_por_puerto": self.cfg.kw_por_puerto,
                "kwh_entregados": self.kwh_entregados}
