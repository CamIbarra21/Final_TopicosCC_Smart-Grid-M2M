"""
Tarifa de la red externa por franja horaria (valle / normal / pico), en soles por kWh.

La red externa NO es un agente: es el vendedor de último recurso. Su tarifa es el techo natural
del precio en la microrred: ningún comprador paga más que esto (más un margen de urgencia
configurable), porque siempre puede importar de la red. Comprarle a la red cuenta como sobrecosto.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Tuple

from env._cfg import numero, validar_claves

NIVELES = ("valle", "normal", "pico")


@dataclass(frozen=True)
class Tarifa:
    nivel: str
    precio_compra: float   # S/kWh que paga la microrred por importar
    precio_venta: float    # S/kWh que recibe por inyectar excedentes a la red


@dataclass(frozen=True)
class ConfigTarifas:
    tramos: Tuple[Tuple[float, float, str], ...]  # (desde_h, hasta_h, nivel), cubren [0, 24)
    precio_compra: Dict[str, float]
    factor_venta: float

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigTarifas":
        validar_claves(d, ["tramos", "precio_compra", "factor_venta"], [], "tarifas")
        tramos = []
        for t in d["tramos"]:
            validar_claves(t, ["desde", "hasta", "nivel"], [], "tarifas.tramos")
            if t["nivel"] not in NIVELES:
                raise ValueError(f"[tarifas] nivel desconocido {t['nivel']!r}; válidos: {NIVELES}")
            desde = numero(t["desde"], "tramo.desde", minimo=0.0, maximo=24.0)
            hasta = numero(t["hasta"], "tramo.hasta", minimo=0.0, maximo=24.0)
            if desde >= hasta:
                raise ValueError(f"[tarifas] tramo inválido: desde {desde} >= hasta {hasta}")
            tramos.append((desde, hasta, t["nivel"]))
        tramos.sort()
        # Deben cubrir [0, 24) sin huecos ni solapes
        cursor = 0.0
        for desde, hasta, _ in tramos:
            if abs(desde - cursor) > 1e-9:
                raise ValueError("[tarifas] los tramos deben cubrir [0, 24) sin huecos ni solapes")
            cursor = hasta
        if abs(cursor - 24.0) > 1e-9:
            raise ValueError("[tarifas] los tramos deben cubrir [0, 24) sin huecos ni solapes")
        precios = validar_claves(d["precio_compra"], NIVELES, [], "tarifas.precio_compra")
        precios = {k: numero(v, f"precio_compra.{k}", minimo=0.0, estricto=True) for k, v in precios.items()}
        if not precios["valle"] <= precios["normal"] <= precios["pico"]:
            raise ValueError("[tarifas] se espera precio valle <= normal <= pico")
        factor = numero(d["factor_venta"], "factor_venta", minimo=0.0, maximo=1.0)
        return cls(tuple(tramos), precios, factor)


class Tarifas:
    def __init__(self, cfg: ConfigTarifas) -> None:
        self.cfg = cfg

    def nivel(self, hora: float) -> str:
        for desde, hasta, nivel in self.cfg.tramos:
            if desde <= hora < hasta:
                return nivel
        raise ValueError(f"hora fuera de [0, 24): {hora}")

    def tarifa(self, hora: float, mult: float = 1.0) -> Tarifa:
        """Tarifa vigente; `mult` lo mueve el evento `cambio_tarifa`."""
        nivel = self.nivel(hora)
        compra = self.cfg.precio_compra[nivel] * mult
        return Tarifa(nivel=nivel, precio_compra=compra, precio_venta=compra * self.cfg.factor_venta)
