"""
Batería: arbitraje de energía. Cada paso su política decide vender, comprar o mantener; la subasta es
la misma para todas las políticas (E1 umbrales, E2/E3 MDP), solo cambia `politica.decidir`.
"""
from __future__ import annotations

from typing import Any, Optional

from agents.base_energia import AgenteEnergia
from agents.config import ConfigBateria
from policies.base import DecisionBateria, ObsBateria, PoliticaBateria


class BateriaAgent(AgenteEnergia):
    SERVICIOS = ("bateria",)      # "venta_energia" se anuncia solo en los pasos en que decide vender

    def __init__(self, cfg: ConfigBateria, politica: PoliticaBateria) -> None:
        super().__init__(cfg.nombre, "bateria")
        self.cfg = cfg
        self.politica = politica
        self.margen_oferta = cfg.margen_oferta
        self.soc = cfg.soc_inicial
        self.decision = DecisionBateria("mantener")
        self._vendido_kwh = 0.0
        self._comprado_kwh = 0.0
        self.energia_ciclada_kwh = 0.0    # energía almacenada + extraída (para medir el desgaste)

    def setup(self) -> None:
        super().setup()
        self.usar_vendedor()
        self.usar_comprador()

    def cambiar_politica(self, politica: PoliticaBateria) -> None:
        """Cambio de política en caliente (demo): rige desde la próxima fase de decisión. La subasta no cambia."""
        self.politica = politica

    def observar(self) -> ObsBateria:
        r = self.platform.reloj
        t = self.entorno.tarifa_actual()
        c = self.cfg
        return ObsBateria(soc=self.soc, capacidad_kwh=c.capacidad_kwh, potencia_kw=c.potencia_kw,
                          eficiencia=c.eficiencia, soc_min=c.soc_min, soc_max=c.soc_max, dt_h=self.dt_h,
                          hora=r.hora, franja=r.franja, nivel_tarifa=t.nivel, tarifa_compra=t.precio_compra,
                          precio_venta_red=t.precio_venta)

    def preparar_paso(self) -> None:
        """Decide y ajusta lo que anuncia: una batería que compra o mantiene NO es vendedora ese paso, así
        los compradores no le mandan CFP inútiles (que ella tendría que rechazar)."""
        self._vendido_kwh = self._comprado_kwh = 0.0
        self.decision = self.politica.decidir(self.observar())
        if self.decision.modo == "vender":
            self.registrar_en_df("venta_energia")
        else:
            self.df.retirar_servicio(self, "venta_energia")

    def al_inicio_de_paso(self) -> None:
        d = self.decision
        if d.modo == "comprar" and d.kwh > self.mercado.cfg.kwh_minimo:
            self.comprador.abrir(d.kwh, d.precio)

    def al_adjudicar(self, adjudicacion: Any) -> None:
        self._comprado_kwh = adjudicacion.kwh_total

    def al_cierre_de_paso(self) -> None:
        c = self.cfg
        # Eficiencia por sentido: cargar guarda kWh·η; entregar un kWh gasta 1/η kWh de la batería.
        self.soc += (self._comprado_kwh * c.eficiencia - self._vendido_kwh / c.eficiencia) / c.capacidad_kwh
        self.energia_ciclada_kwh += self._comprado_kwh * c.eficiencia + self._vendido_kwh / c.eficiencia
        self.soc = min(1.0, max(0.0, self.soc))   # solo corrige errores de redondeo: los límites ya se respetan al ofertar
        self.escribir_medidor((self._vendido_kwh - self._comprado_kwh) / self.dt_h)

    # --- lado vendedor ---------------------------------------------------------------------
    def energia_ofertable_kwh(self) -> float:
        return self.decision.kwh if self.decision.modo == "vender" else 0.0

    def precio_minimo(self) -> Optional[float]:
        return self.decision.precio if self.decision.modo == "vender" else None

    def entregar(self, kwh: float) -> float:
        c = self.cfg
        # No se puede entregar más que lo prometido en la decisión ni dejar la batería bajo su reserva.
        reserva = max(0.0, (self.soc - c.soc_min) * c.capacidad_kwh * c.eficiencia - self._vendido_kwh)
        dado = max(0.0, min(kwh, self.decision.kwh - self._vendido_kwh, reserva))
        self._vendido_kwh += dado
        return dado

    def estado_publico(self) -> dict:
        return {"nombre": self.local_name, "rol": self.rol, "soc": self.soc, "modo": self.decision.modo,
                "kwh": self.decision.kwh,
                "precio": self.decision.precio, "capacidad_kwh": self.cfg.capacidad_kwh,
                "soc_min": self.cfg.soc_min, "soc_max": self.cfg.soc_max,
                "ciclos_equivalentes": self.energia_ciclada_kwh / (2.0 * self.cfg.capacidad_kwh),
                "q_valores": list(self.decision.valores)}
