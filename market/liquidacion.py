"""
Liquidación física del paso: medidores de los agentes + despacho de la red.

Cada agente escribe en su MEDIDOR los kW que inyecta (+) o consume (−) en su nodo durante el paso
(lo único que la física necesita saber de él). Al final del paso un hook llama a `entorno.despachar`:
la red externa es el nodo *slack* y cubre cualquier diferencia (faltante de un vendedor, demanda sin
contrato, excedente sin comprador). Lo que importa de la red se cobra a la tarifa vigente y es el
SOBRECOSTO; lo que se le inyecta se paga a `precio_venta`.

Balance de energía de cada paso (kWh), verificado en los tests:
    generación − recorte + importación = consumo − no servida + exportación
"""
from __future__ import annotations

from typing import Any, Dict, List

from core.reloj import RelojSim
from market.config import ConfigMercado


class Medidores:
    """Lecturas de potencia por nodo (kW; + inyecta, − consume) del paso en curso."""

    def __init__(self) -> None:
        self._kw: Dict[str, float] = {}

    def escribir(self, nodo: str, kw: float) -> None:
        self._kw[nodo] = float(kw)

    def lecturas(self) -> Dict[str, float]:
        return dict(self._kw)

    def limpiar(self) -> None:
        self._kw.clear()


class Liquidacion:
    def __init__(self, entorno: Any, minutos_por_paso: int) -> None:
        self.entorno = entorno
        self.dt_h = minutos_por_paso / 60.0
        self.registro: List[Dict[str, Any]] = []   # una fila por paso (la lee el Monitor)
        self.ultimo: Any = None                    # ResultadoRed del último paso (lo lee el render)

    def liquidar(self, reloj: RelojSim, medidores: Medidores) -> Dict[str, Any]:
        lecturas = medidores.lecturas()
        res = self.entorno.despachar(lecturas)
        self.ultimo = res
        tarifa = self.entorno.tarifa_actual()
        h = self.dt_h
        fila = {
            "paso": reloj.paso, "dia": reloj.dia, "hora": reloj.hora,
            "generacion_kwh": sum(v for v in lecturas.values() if v > 0) * h,
            "consumo_kwh": -sum(v for v in lecturas.values() if v < 0) * h,
            "importacion_kwh": res.importacion_kw * h,
            "exportacion_kwh": res.exportacion_kw * h,
            "ens_kwh": res.total_no_servida_kw * h,
            "curtailment_kwh": res.total_curtailment_kw * h,
            "lineas_saturadas": len(res.saturadas),
            "nivel_tarifa": tarifa.nivel,
            "precio_compra": tarifa.precio_compra,
            "precio_venta": tarifa.precio_venta,
            "costo_importacion": res.importacion_kw * h * tarifa.precio_compra,
            "ingreso_exportacion": res.exportacion_kw * h * tarifa.precio_venta,
            "ens_por_nodo": {n: v * h for n, v in res.no_servida_kw.items()},
        }
        self.registro.append(fila)
        medidores.limpiar()
        return fila


class ContextoMercado:
    """Lo que comparten los agentes a través de la plataforma: configuración, medidores y liquidación."""

    def __init__(self, cfg: ConfigMercado, entorno: Any, minutos_por_paso: int) -> None:
        self.cfg = cfg
        self.medidores = Medidores()
        self.liquidacion = Liquidacion(entorno, minutos_por_paso)

    @staticmethod
    def _preparar_agentes(plataforma: Any) -> None:
        """Fase de decisión (después de que el entorno avanzó, antes de que actúen los agentes), en orden por
        nombre para que sea determinista."""
        for ag in sorted(plataforma.agents.values(), key=lambda a: a.local_name):
            if ag.alive and hasattr(ag, "preparar_paso"):
                ag.preparar_paso()

    def enganchar(self, plataforma: Any) -> None:
        plataforma.mercado = self
        plataforma.hooks_inicio_de_paso.append(lambda reloj: self._preparar_agentes(plataforma))
        plataforma.hooks_fin_de_paso.append(lambda reloj: self.liquidacion.liquidar(reloj, self.medidores))
