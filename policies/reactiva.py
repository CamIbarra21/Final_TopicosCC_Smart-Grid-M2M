"""
E1: política REACTIVA por umbrales (línea base). No planifica ni modela incertidumbre: responde
solo al estado actual (SoC y nivel de tarifa) con reglas fijas.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from env._cfg import numero, validar_claves
from policies.base import DecisionBateria, ObsBateria, ObsFlota


@dataclass(frozen=True)
class ConfigReactiva:
    niveles_venta: Tuple[str, ...]      # niveles de tarifa en los que la batería vende
    factor_venta_min: float             # precio mínimo de venta = factor × tarifa externa
    factor_carga_max: float             # precio máximo de compra al cargar = factor × tarifa externa

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigReactiva":
        validar_claves(d, ["niveles_venta", "factor_venta_min", "factor_carga_max"], [], "politica_reactiva")
        niveles = tuple(str(n) for n in d["niveles_venta"])
        for n in niveles:
            if n not in ("valle", "normal", "pico"):
                raise ValueError(f"[politica_reactiva] nivel desconocido {n!r}")
        return cls(niveles,
                   numero(d["factor_venta_min"], "factor_venta_min", minimo=0.0),
                   numero(d["factor_carga_max"], "factor_carga_max", minimo=0.0))


class PoliticaBateriaUmbral:
    """Vende en los niveles de tarifa configurados (p. ej. pico) mientras haya SoC sobre la reserva;
    si no, compra energía barata hasta SoC máximo; si no, mantiene."""

    def __init__(self, cfg: ConfigReactiva) -> None:
        self.cfg = cfg

    def decidir(self, o: ObsBateria) -> DecisionBateria:
        tope = o.potencia_kw * o.dt_h
        if o.nivel_tarifa in self.cfg.niveles_venta and o.soc > o.soc_min + 1e-9:
            kwh = min(tope, (o.soc - o.soc_min) * o.capacidad_kwh * o.eficiencia)
            return DecisionBateria("vender", kwh, self.cfg.factor_venta_min * o.tarifa_compra)
        if o.soc < o.soc_max - 1e-9:
            kwh = min(tope, (o.soc_max - o.soc) * o.capacidad_kwh / o.eficiencia)
            return DecisionBateria("comprar", kwh, self.cfg.factor_carga_max * o.tarifa_compra)
        return DecisionBateria("mantener")


class PoliticaFlotaCercania:
    """La flota prefiere la estación más cercana (sin información de congestión)."""

    def ordenar_estaciones(self, obs: ObsFlota) -> List[str]:
        return sorted(obs.distancias, key=lambda e: (obs.distancias[e], e))
