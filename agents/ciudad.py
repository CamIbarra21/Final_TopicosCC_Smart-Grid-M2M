"""Ciudad: demanda base inelástica. Compra su carga por Contract-Net; lo que no consigue lo importa de la red."""
from __future__ import annotations

from agents.base_energia import AgenteEnergia


class CiudadAgent(AgenteEnergia):
    SERVICIOS = ("demanda_base",)

    def __init__(self, nombre: str) -> None:
        super().__init__(nombre, "ciudad")
        self._carga_kw = 0.0

    def setup(self) -> None:
        super().setup()
        self.usar_comprador()

    def al_inicio_de_paso(self) -> None:
        self._carga_kw = self.entorno.carga_base_real_kw(self.local_name)   # es su propio consumo, no ruidoso
        kwh = self._carga_kw * self.dt_h
        if kwh >= self.mercado.cfg.kwh_minimo:
            # Demanda inelástica: acepta pagar hasta la tarifa externa (nunca más: ese es su plan B).
            self.comprador.abrir(kwh, self.entorno.tarifa_actual().precio_compra * self.mercado.cfg.factor_precio_ciudad)

    def al_cierre_de_paso(self) -> None:
        self.escribir_medidor(-self._carga_kw)

    def estado_publico(self) -> dict:
        return {"nombre": self.local_name, "rol": self.rol, "carga_kw": self._carga_kw}
