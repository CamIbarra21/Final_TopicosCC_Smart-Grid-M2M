"""Configuración del mercado de energía (sección `mercado` del JSON)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from env._cfg import numero, validar_claves

MODOS_SUBASTA = ("first_price", "vickrey")


@dataclass(frozen=True)
class ConfigMercado:
    modo_subasta: str          # first_price (el ganador cobra su oferta) o vickrey (cobra el precio del mejor perdedor)
    kwh_minimo: float          # por debajo de esto no vale la pena abrir un CFP ni proponer
    factor_urgencia: float     # sube el precio máximo de una estación según la fracción de VE en SoC crítico
    margen_tope: float         # S/kWh máximo que un comprador paga por encima de la tarifa externa
    factor_precio_ciudad: float  # la ciudad (demanda inelástica) ofrece tarifa × este factor

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigMercado":
        validar_claves(d, ["modo_subasta", "kwh_minimo", "factor_urgencia", "margen_tope", "factor_precio_ciudad"],
                       [], "mercado")
        if d["modo_subasta"] not in MODOS_SUBASTA:
            raise ValueError(f"[mercado] modo_subasta debe ser uno de {MODOS_SUBASTA}, se recibió {d['modo_subasta']!r}")
        return cls(
            modo_subasta=d["modo_subasta"],
            kwh_minimo=numero(d["kwh_minimo"], "kwh_minimo", minimo=0.0),
            factor_urgencia=numero(d["factor_urgencia"], "factor_urgencia", minimo=0.0),
            margen_tope=numero(d["margen_tope"], "margen_tope", minimo=0.0),
            factor_precio_ciudad=numero(d["factor_precio_ciudad"], "factor_precio_ciudad", minimo=0.0),
        )
