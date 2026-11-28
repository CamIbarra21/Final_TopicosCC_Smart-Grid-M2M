"""Generador renovable (solar o eólico): vende toda su producción prevista al mejor postor."""
from __future__ import annotations

from typing import Optional

from agents.base_energia import AgenteEnergia
from agents.config import ConfigGenerador


class GeneradorAgent(AgenteEnergia):
    SERVICIOS = ("generador",)    # "venta_energia" se anuncia solo cuando hay producción que ofrecer

    def __init__(self, cfg: ConfigGenerador) -> None:
        super().__init__(cfg.nombre, "generador")
        self.cfg = cfg
        self.margen_oferta = cfg.margen_oferta
        self._oferta_kwh = 0.0       # lo que prometo este paso (basado en lo PERCIBIDO)
        self._entregado_kwh = 0.0

    def setup(self) -> None:
        super().setup()
        self.usar_vendedor()

    # --- física propia ----------------------------------------------------------------------
    def disponible(self) -> bool:
        return self.entorno.generador_disponible(self.local_name)

    def produccion_real_kw(self) -> float:
        """Lo que el equipo produce de verdad (irradiancia con sombra de nubes, viento real)."""
        if not self.disponible():
            return 0.0
        clima = self.entorno.clima
        if self.cfg.tipo == "solar":
            return clima.potencia_solar_kw(self.entorno.irradiancia_real(self.local_name), self.cfg.potencia_kw)
        return clima.potencia_eolica_kw(self.entorno.viento_real(), self.cfg.potencia_kw)

    def produccion_percibida_kw(self) -> float:
        """Lo que el agente CREE que producirá: el sensor tiene ruido, de ahí que a veces no cumpla."""
        if not self.disponible():
            return 0.0
        clima = self.entorno.clima
        if self.cfg.tipo == "solar":
            return clima.potencia_solar_kw(self.entorno.percibir_irradiancia(self.local_name, self.rng),
                                           self.cfg.potencia_kw)
        return clima.potencia_eolica_kw(self.entorno.percibir_viento(self.rng), self.cfg.potencia_kw)

    # --- ciclo -----------------------------------------------------------------------------
    def preparar_paso(self) -> None:
        """Calcula la oferta del paso y se anuncia como vendedor solo si hay algo que vender: de noche, sin
        viento o en falla no recibe CFP (no tendría nada que ofrecer)."""
        self._entregado_kwh = 0.0
        self._oferta_kwh = self.cfg.factor_confianza * self.produccion_percibida_kw() * self.dt_h
        if self._oferta_kwh >= self.mercado.cfg.kwh_minimo:
            self.registrar_en_df("venta_energia")
        else:
            self.df.retirar_servicio(self, "venta_energia")

    def al_cierre_de_paso(self) -> None:
        # Toda la producción se inyecta a la red; lo no vendido a otros agentes se exporta a precio_venta.
        self.escribir_medidor(self.produccion_real_kw())

    # --- lado vendedor ---------------------------------------------------------------------
    def energia_ofertable_kwh(self) -> float:
        return self._oferta_kwh

    def precio_minimo(self) -> Optional[float]:
        # Costo de oportunidad: nadie vende por menos de lo que le pagaría la red por inyectar.
        if not self.disponible():
            return None
        return max(self.cfg.costo_marginal, self.entorno.tarifa_actual().precio_venta)

    def entregar(self, kwh: float) -> float:
        real = self.produccion_real_kw() * self.dt_h
        dado = max(0.0, min(kwh, real - self._entregado_kwh))
        self._entregado_kwh += dado
        return dado

    def estado_publico(self) -> dict:
        return {"nombre": self.local_name, "rol": self.rol, "tipo": self.cfg.tipo, "disponible": self.disponible(),
                "produccion_kw": self.produccion_real_kw(), "oferta_kwh": self._oferta_kwh,
                "potencia_kw": self.cfg.potencia_kw}
