"""
Métricas de un episodio. Salen de la tabla del Monitor (que solo observa mensajes y la liquidación física) y del
`estado_publico()` de los agentes (lo que el render también lee): el experimento observa, nunca decide.

costo_total = costo neto de red + valor_ens·ENS + penalizacion_ve·VE perdidos + costo_espera·espera total
bienestar   = −costo_total   (los pesos viven en config/default.json → experimentos.costo_total)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

import numpy as np


@dataclass(frozen=True)
class PesosCosto:
    valor_ens_kwh: float          # S por kWh no servido (apagón)
    penalizacion_ve: float        # S por VE que abandona sin cargar
    costo_espera_paso: float      # S por paso (15 min) que espera un VE

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "PesosCosto":
        return cls(float(d["valor_ens_kwh"]), float(d["penalizacion_ve"]), float(d["costo_espera_paso"]))


def entropia_flotas(sistema: Any) -> float:
    """Entropía media (bits) de las creencias de todas las flotas en este instante (0 si ninguna usa información)."""
    h = [ag.estado_publico().get("entropia_media", 0.0) for ag in sistema.plataforma.agents.values()
         if getattr(ag, "rol", "") == "flota"]
    return float(np.mean(h)) if h else 0.0


def metricas_episodio(sistema: Any, entropias: List[float], pesos: PesosCosto) -> Dict[str, float]:
    m = dict(sistema.resumen())
    df = sistema.dataframe()
    consumo = float(df["consumo_kwh"].sum())
    kwh_c = float(df["kwh_contratados"].sum())
    espera_total = float(df["espera_pasos_suma"].sum())
    bats = [ag.estado_publico()["ciclos_equivalentes"] for ag in sistema.plataforma.agents.values()
            if getattr(ag, "rol", "") == "bateria"]
    m.update({
        "pasos_apagon": float((df["ens_kwh"] > 1e-6).sum()),
        "autoconsumo": float(np.clip(1.0 - df["importacion_kwh"].sum() / consumo, 0.0, 1.0)) if consumo > 0 else 0.0,
        "precio_medio": float(df["valor_contratos"].sum() / kwh_c) if kwh_c > 0 else 0.0,
        "ciclos_bateria": float(np.mean(bats)) if bats else 0.0,
        "entropia_media": float(np.mean(entropias)) if entropias else 0.0,
        "espera_total_pasos": espera_total,
    })
    m["costo_total"] = (m["costo_neto_red"] + pesos.valor_ens_kwh * m["ens_kwh"]
                        + pesos.penalizacion_ve * m["ve_perdidos"] + pesos.costo_espera_paso * espera_total)
    m["bienestar"] = -m["costo_total"]
    return m


# Métricas que se resumen, se prueban y se grafican (columna -> etiqueta legible)
ETIQUETAS: Dict[str, str] = {
    "costo_total": "Costo total (S)",
    "costo_neto_red": "Costo neto de red (S)",
    "ens_kwh": "Energía no servida (kWh)",
    "pasos_apagon": "Pasos con apagón",
    "curtailment_kwh": "Energía renovable recortada (kWh)",
    "autoconsumo": "Autoconsumo (fracción)",
    "precio_medio": "Precio medio de adjudicación (S/kWh)",
    "ve_perdidos": "VE perdidos",
    "espera_media_pasos": "Espera media de los VE (pasos)",
    "ciclos_bateria": "Ciclos equivalentes por batería",
    "entropia_media": "Entropía media de la creencia (bits)",
    "mensajes": "Mensajes por día",
}
