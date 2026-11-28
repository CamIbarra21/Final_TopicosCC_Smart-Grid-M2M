"""
Flota de VE: UN agente agregador por flota. Los VE son entidades suyas (se dibujan; no son agentes).

Cada llegada Poisson de su zona toma un VE libre, que llega con un SoC sorteado de una Beta; la
política elige estaciones por preferencia y la flota pide turno por FIPA-Request (AGREE / REFUSE).
Un VE sin turno reintenta cada paso y abandona al agotar su paciencia (demanda perdida).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np

from agents.base_energia import AgenteEnergia
from agents.config import ConfigFlota
from core.acl import ACLMessage, AID, PROTOCOLO_REQUEST, Performative as P
from decision import creencia as bayes
from env.lectura import NIVELES_CONGESTION
from policies.base import ObsFlota, PoliticaFlota

LIBRE, BUSCANDO, EN_COLA, ESPERANDO = "libre", "buscando", "en_cola", "esperando"


@dataclass
class VehiculoElectrico:
    id: str
    soc: float = 0.8
    estado: str = LIBRE
    estacion: Optional[str] = None           # donde está haciendo cola o cargando
    candidatos: List[str] = field(default_factory=list)
    idx: int = 0                             # siguiente candidato a probar
    paso_solicitud: int = 0


class FlotaVEAgent(AgenteEnergia):
    SERVICIOS = ("flota_ve",)

    def __init__(self, cfg: ConfigFlota, politica: PoliticaFlota) -> None:
        super().__init__(cfg.nombre, "flota")
        self.cfg = cfg
        self.politica = politica
        self.vehiculos: Dict[str, VehiculoElectrico] = {
            f"{cfg.nombre}-VE{i + 1}": VehiculoElectrico(f"{cfg.nombre}-VE{i + 1}", soc=cfg.soc_objetivo)
            for i in range(cfg.n_ve)}
        self.llegadas = self.atendidos = self.perdidos = 0
        # Creencia sobre la congestión de cada estación (solo si la política usa información): se llena al consultar.
        self.usa_informacion = bool(getattr(politica, "usa_informacion", False))
        self.creencias: Dict[str, np.ndarray] = {}

    def setup(self) -> None:
        super().setup()
        self.pos = list(self.cfg.pos)

    # --- utilidades ------------------------------------------------------------------------
    def _distancias(self) -> Dict[str, float]:
        """Distancia a cada estación del DF (la posición del mapa es información pública del entorno)."""
        out = {}
        for est in self.df.search("estacion_carga"):
            p = self.entorno.red.nodos[est.local_name].pos
            out[est.local_name] = math.hypot(p[0] - self.pos[0], p[1] - self.pos[1])
        return out

    def _pedir_turno(self, ve: VehiculoElectrico) -> None:
        if ve.idx >= len(ve.candidatos):
            ve.estado = ESPERANDO          # todas rechazaron: se reintenta en el próximo paso
            return
        ve.estado = BUSCANDO
        m = ACLMessage(P.REQUEST, content="turno_de_carga", protocol=PROTOCOLO_REQUEST,
                       conversation_id=f"{ve.id}-{self.platform.reloj.paso}",
                       data={"ve_id": ve.id, "soc": ve.soc, "cap_kwh": self.cfg.capacidad_kwh,
                             "soc_objetivo": self.cfg.soc_objetivo, "critico": ve.soc <= self.cfg.soc_critico})
        m.add_receiver(AID(ve.candidatos[ve.idx]))
        ve.idx += 1
        self.send(m)

    def _reordenar(self, ve: VehiculoElectrico) -> None:
        r = self.platform.reloj
        creencias = {e: tuple(b) for e, b in self.creencias.items()} if self.usa_informacion else None
        ve.candidatos = self.politica.ordenar_estaciones(
            ObsFlota(ve.soc, r.hora, self._distancias(), franja=r.franja, creencias=creencias))
        ve.idx = 0

    def _perder(self, motivo: str) -> None:
        self.perdidos += 1
        inf = ACLMessage(P.INFORM, content="demanda_perdida", data={"flota": self.local_name, "motivo": motivo})
        for mon in self.monitores():
            inf.add_receiver(mon)
        if inf.receivers:
            self.send(inf)

    # --- control en caliente (demo / fachada `sim.simulacion`) --------------------------------
    def cambiar_politica(self, politica: PoliticaFlota) -> None:
        """Rige para las próximas elecciones de estación. Si la nueva política no usa información, se olvidan las
        creencias (y la flota deja de consultar); si la usa, parte de la creencia uniforme."""
        self.politica = politica
        self.usa_informacion = bool(getattr(politica, "usa_informacion", False))
        self.creencias = {}

    def agregar_vehiculo(self) -> str:
        """Suma un VE libre a la flota (más capacidad de atender llegadas). Devuelve su id."""
        vid = f"{self.cfg.nombre}-VE{len(self.vehiculos) + 1}"
        while vid in self.vehiculos:
            vid += "b"
        self.vehiculos[vid] = VehiculoElectrico(vid, soc=self.cfg.soc_objetivo)
        return vid

    # --- creencia (E3) ---------------------------------------------------------------------
    def _consultar_estaciones(self) -> None:
        """Predice la creencia de cada estación un paso adelante (la congestión evoluciona sola) y pide un reporte.
        La lectura llega 2 sub-ticks después y la corrige con Bayes (`al_mensaje`)."""
        r = self.platform.reloj
        modelo = self.politica.modelo
        for est in self.df.search("estacion_carga"):
            b = self.creencias.get(est.local_name)
            self.creencias[est.local_name] = (bayes.uniforme(len(NIVELES_CONGESTION)) if b is None
                                              else modelo.predecir(b, r.franja))
            q = ACLMessage(P.REQUEST, content="estado_cola", protocol=PROTOCOLO_REQUEST,
                           conversation_id=f"{self.local_name}-estado-{r.paso}")
            q.add_receiver(AID(est.local_name))
            self.send(q)

    def entropia_media(self) -> float:
        """Incertidumbre promedio (bits) de las creencias; 0 si la flota no usa información."""
        if not self.creencias:
            return 0.0
        return float(np.mean([bayes.entropia(b) for b in self.creencias.values()]))

    # --- ciclo -----------------------------------------------------------------------------
    def al_inicio_de_paso(self) -> None:
        paso = self.platform.reloj.paso
        if self.usa_informacion:
            self._consultar_estaciones()
        # 1) VE que no consiguieron turno: reintentan o abandonan
        for ve in self.vehiculos.values():
            if ve.estado == ESPERANDO:
                if paso - ve.paso_solicitud >= self.cfg.paciencia_pasos:
                    ve.estado = LIBRE
                    self._perder("paciencia")
                else:
                    self._reordenar(ve)
                    self._pedir_turno(ve)
        # 2) nuevas llegadas (demanda de la zona)
        for _ in range(self.entorno.llegadas_zona(self.cfg.zona)):
            self.llegadas += 1
            libre = next((v for v in self.vehiculos.values() if v.estado == LIBRE), None)
            if libre is None:
                self._perder("sin_vehiculo_libre")
                continue
            mv = self.entorno.cfg.movilidad
            libre.soc = min(self.cfg.soc_objetivo, float(self.rng.beta(mv.soc_a, mv.soc_b)))
            libre.paso_solicitud = paso
            self._reordenar(libre)
            self._pedir_turno(libre)

    def al_mensaje(self, m: ACLMessage) -> None:
        if m.performative in (P.AGREE, P.REFUSE) and m.protocol == PROTOCOLO_REQUEST:
            ve = self.vehiculos.get(m.conversation_id.rsplit("-", 1)[0])
            if ve is None or ve.estado != BUSCANDO:
                return
            if m.performative == P.AGREE:
                ve.estado, ve.estacion = EN_COLA, m.sender.local_name
            else:
                self._pedir_turno(ve)      # siguiente candidato (o ESPERANDO si ya no quedan)
        elif m.performative == P.INFORM and m.content == "estado_cola" and self.usa_informacion:
            est = m.sender.local_name
            if est in self.creencias:
                self.creencias[est] = self.politica.modelo.corregir(self.creencias[est], int(m.data["lectura"]))
        elif m.performative == P.INFORM and m.content == "carga_completada":
            ve = self.vehiculos.get(m.data["ve_id"])
            if ve is not None:
                ve.soc, ve.estado, ve.estacion = m.data["soc"], LIBRE, None
                self.atendidos += 1

    def estado_publico(self) -> dict:
        por_estado: Dict[str, int] = {}
        for v in self.vehiculos.values():
            por_estado[v.estado] = por_estado.get(v.estado, 0) + 1
        return {"nombre": self.local_name, "rol": self.rol, "vehiculos": por_estado, "llegadas": self.llegadas,
                "atendidos": self.atendidos, "perdidos": self.perdidos,
                "creencias": {e: tuple(float(x) for x in b) for e, b in self.creencias.items()},
                "entropia_media": self.entropia_media(),
                "detalle_vehiculos": [{"id": v.id, "soc": v.soc, "estado": v.estado, "estacion": v.estacion}
                                      for v in self.vehiculos.values()]}
