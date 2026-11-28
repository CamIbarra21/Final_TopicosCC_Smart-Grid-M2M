"""
Eventos del entorno: perturbaciones que se pueden disparar en vivo (teclas de la demo) o
programar en la configuración (reproducibilidad en los experimentos).

Principio de descentralización: un evento modifica el ENTORNO (nube, tráfico, tarifa, falla,
ruido de sensores). Los agentes nunca son tocados: solo perciben las consecuencias y reaccionan.

Tipos y parámetros:
  nube           x, y, radio, duracion_pasos   [vx=0, vy=0, opacidad=0.8]   sombra sobre los paneles
  pico_trafico   multiplicador, duracion_pasos [zona]                       multiplica λ de llegadas VE
  falla_generador nodo [duracion_pasos]  (sin duración = hasta nuevo aviso)  el generador deja de producir
  cambio_tarifa  factor, duracion_pasos                                     multiplica la tarifa externa
  ruido_sensores factor, duracion_pasos                                     multiplica σ de las lecturas
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from env._cfg import numero, validar_claves


@dataclass
class Nube:
    """Nube que se desplaza y proyecta sombra sobre los paneles solares que cubre."""

    x: float
    y: float
    vx: float
    vy: float
    radio: float
    opacidad: float

    def mover(self) -> None:
        self.x += self.vx
        self.y += self.vy

    def atenuacion(self, pos: Tuple[float, float]) -> float:
        """Factor multiplicativo en (0, 1] sobre la irradiancia en `pos`.

        Sombra suave: 1 − opacidad·exp(−(d/radio)²). En el centro deja pasar (1 − opacidad) y
        lejos de la nube no afecta.
        """
        d2 = (pos[0] - self.x) ** 2 + (pos[1] - self.y) ** 2
        return 1.0 - self.opacidad * math.exp(-d2 / self.radio ** 2)


def factor_sombra(nubes: Iterable[Nube], pos: Tuple[float, float]) -> float:
    f = 1.0
    for n in nubes:
        f *= n.atenuacion(pos)
    return f


@dataclass
class Evento:
    tipo: str
    params: Dict[str, Any]
    paso_inicio: int
    paso_fin: Optional[int]          # exclusivo; None = sin vencimiento
    nube: Optional[Nube] = None      # solo para tipo "nube"

    def activo(self, paso: int) -> bool:
        return self.paso_fin is None or paso < self.paso_fin


# tipo -> (requeridos, opcionales con su valor por defecto)
ESPECIFICACION: Dict[str, Tuple[Tuple[str, ...], Dict[str, Any]]] = {
    "nube": (("x", "y", "radio", "duracion_pasos"), {"vx": 0.0, "vy": 0.0, "opacidad": 0.8}),
    "pico_trafico": (("multiplicador", "duracion_pasos"), {"zona": None}),
    "falla_generador": (("nodo",), {"duracion_pasos": None}),
    "cambio_tarifa": (("factor", "duracion_pasos"), {}),
    "ruido_sensores": (("factor", "duracion_pasos"), {}),
}


def validar_evento(tipo: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Valida tipo y parámetros y devuelve los parámetros completos (con valores por defecto)."""
    if tipo not in ESPECIFICACION:
        raise ValueError(f"tipo de evento desconocido {tipo!r}; válidos: {sorted(ESPECIFICACION)}")
    requeridos, opcionales = ESPECIFICACION[tipo]
    validar_claves(params, requeridos, opcionales, f"evento {tipo}")
    p = {**opcionales, **params}
    if "duracion_pasos" in p and p["duracion_pasos"] is not None:
        d = numero(p["duracion_pasos"], "duracion_pasos", minimo=0.0, estricto=True)
        if d != int(d):
            raise ValueError("duracion_pasos debe ser un entero")
        p["duracion_pasos"] = int(d)
    if tipo == "nube":
        for k in ("x", "y", "vx", "vy"):
            p[k] = numero(p[k], k)
        p["radio"] = numero(p["radio"], "radio", minimo=0.0, estricto=True)
        p["opacidad"] = numero(p["opacidad"], "opacidad", minimo=0.0, maximo=1.0)
    elif tipo == "pico_trafico":
        p["multiplicador"] = numero(p["multiplicador"], "multiplicador", minimo=0.0, estricto=True)
    elif tipo in ("cambio_tarifa", "ruido_sensores"):
        p["factor"] = numero(p["factor"], "factor", minimo=0.0, estricto=True)
    elif tipo == "falla_generador" and not isinstance(p["nodo"], str):
        raise ValueError("falla_generador: 'nodo' debe ser el nombre del generador")
    return p


@dataclass(frozen=True)
class EventoProgramado:
    """Evento fijado en la configuración: 'a las 13:00 del día 0 aparece una nube'."""

    dia: Optional[int]       # None = se repite todos los días
    minuto_del_dia: int
    tipo: str
    params: Dict[str, Any]

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "EventoProgramado":
        validar_claves(d, ["hora", "tipo"], ["dia", "params"], "eventos")
        hora = d["hora"]
        try:
            hh, mm = str(hora).split(":")
            minuto = int(hh) * 60 + int(mm)
        except ValueError:
            raise ValueError(f"[eventos] 'hora' debe tener formato HH:MM, se recibió {hora!r}") from None
        if not 0 <= minuto < 24 * 60:
            raise ValueError(f"[eventos] hora fuera de rango: {hora!r}")
        dia = d.get("dia", 0)
        if dia in ("todos", None):
            dia = None
        elif isinstance(dia, bool) or not isinstance(dia, int) or dia < 0:
            raise ValueError("[eventos] 'dia' debe ser un entero >= 0 o \"todos\"")
        params = validar_evento(d["tipo"], dict(d.get("params", {})))  # falla temprano si es inválido
        return cls(dia=dia, minuto_del_dia=minuto, tipo=d["tipo"], params=params)
