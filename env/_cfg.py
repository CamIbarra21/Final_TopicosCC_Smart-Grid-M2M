"""Utilidades de validación de las secciones JSON del entorno."""
from __future__ import annotations

from typing import Any, Dict, Iterable


def validar_claves(d: Any, requeridas: Iterable[str], opcionales: Iterable[str], seccion: str) -> Dict[str, Any]:
    """Exige un objeto JSON con exactamente las claves esperadas (errores claros en español)."""
    if not isinstance(d, dict):
        raise ValueError(f"[{seccion}] debe ser un objeto JSON")
    requeridas, opcionales = set(requeridas), set(opcionales)
    faltan = requeridas - set(d)
    if faltan:
        raise ValueError(f"[{seccion}] faltan claves: {sorted(faltan)}")
    sobran = set(d) - requeridas - opcionales
    if sobran:
        raise ValueError(f"[{seccion}] claves desconocidas: {sorted(sobran)}")
    return d


def seccion(extra: Dict[str, Any], nombre: str) -> Any:
    if nombre not in extra:
        raise ValueError(f"falta la sección '{nombre}' en la configuración del entorno")
    return extra[nombre]


def numero(valor: Any, nombre: str, *, minimo: float | None = None, maximo: float | None = None,
           estricto: bool = False) -> float:
    """Convierte a float validando tipo y rango (bool no cuenta como número)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{nombre} debe ser un número, se recibió {valor!r}")
    v = float(valor)
    if minimo is not None and (v <= minimo if estricto else v < minimo):
        raise ValueError(f"{nombre} debe ser {'>' if estricto else '>='} {minimo}, se recibió {v}")
    if maximo is not None and v > maximo:
        raise ValueError(f"{nombre} debe ser <= {maximo}, se recibió {v}")
    return v
