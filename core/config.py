"""
Carga y validación de la configuración (JSON).

Regla del proyecto: ningún parámetro del modelo (γ, ruido, capacidades, tarifas, número de
agentes) vive como "número mágico" en el código; todo sale de `config/`. En la etapa 0 solo
existe la sección `tiempo`; las etapas siguientes agregan sus secciones (clima, red, subasta...),
que mientras tanto se conservan sin tocar en `Config.extra`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

RUTA_DEFAULT = Path(__file__).resolve().parent.parent / "config" / "default.json"
MINUTOS_POR_DIA = 24 * 60


@dataclass(frozen=True)
class ConfigTiempo:
    """Granularidad temporal de la simulación (decisión 1 de docs/decisiones.md).

    1 paso de mercado = 15 min simulados; 1 día = 96 pasos. Cada paso tiene 4 sub-ticks
    para que el Contract-Net quepa en un paso: CFP -> PROPOSE -> ACCEPT/REJECT -> INFORM.
    """

    minutos_por_paso: int = 15
    pasos_por_dia: int = 96
    subticks: int = 4
    dt_subtick: float = 0.25  # segundos de plataforma por sub-tick (1000 ms = 1 paso)

    def __post_init__(self) -> None:
        if self.minutos_por_paso <= 0 or self.pasos_por_dia <= 0:
            raise ValueError("minutos_por_paso y pasos_por_dia deben ser > 0")
        if self.minutos_por_paso * self.pasos_por_dia != MINUTOS_POR_DIA:
            raise ValueError(
                "minutos_por_paso * pasos_por_dia debe ser 1440 (un día completo); "
                f"se recibió {self.minutos_por_paso * self.pasos_por_dia}"
            )
        if self.subticks < 1:
            raise ValueError("subticks debe ser >= 1")
        if self.dt_subtick <= 0:
            raise ValueError("dt_subtick debe ser > 0")

    @property
    def paso_ms(self) -> float:
        """Duración de un paso de mercado en ms de plataforma (período de los Tickers)."""
        return self.subticks * self.dt_subtick * 1000.0


@dataclass(frozen=True)
class Config:
    semilla: int = 42
    tiempo: ConfigTiempo = field(default_factory=ConfigTiempo)
    extra: Dict[str, Any] = field(default_factory=dict)  # secciones de etapas futuras

    @classmethod
    def desde_dict(cls, datos: Dict[str, Any]) -> "Config":
        datos = dict(datos)
        semilla = datos.pop("semilla", cls.semilla)
        if isinstance(semilla, bool) or not isinstance(semilla, int):
            raise ValueError(f"semilla debe ser entera, se recibió {semilla!r}")
        tiempo_d = datos.pop("tiempo", {})
        validos = {f.name for f in fields(ConfigTiempo)}
        desconocidas = set(tiempo_d) - validos
        if desconocidas:
            raise ValueError(f"claves desconocidas en 'tiempo': {sorted(desconocidas)}")
        tiempo = ConfigTiempo(**tiempo_d)
        return cls(semilla=semilla, tiempo=tiempo, extra=datos)

    def con_semilla(self, semilla: int) -> "Config":
        """Copia con otra semilla (un experimento usa una semilla distinta por episodio)."""
        return replace(self, semilla=int(semilla))


def _fusionar(base: Dict[str, Any], nuevo: Dict[str, Any]) -> Dict[str, Any]:
    """Fusión profunda: los objetos se combinan clave a clave; listas y valores simples se reemplazan."""
    salida = dict(base)
    for k, v in nuevo.items():
        if isinstance(v, dict) and isinstance(salida.get(k), dict):
            salida[k] = _fusionar(salida[k], v)
        else:
            salida[k] = v
    return salida


def _leer_json(ruta: Path, _vistos: Tuple[Path, ...] = ()) -> Dict[str, Any]:
    ruta = ruta.resolve()
    if ruta in _vistos:
        raise ValueError(f"{ruta}: 'heredar' forma un ciclo")
    with open(ruta, "r", encoding="utf-8") as f:
        datos = json.load(f)
    if not isinstance(datos, dict):
        raise ValueError(f"{ruta}: el JSON debe ser un objeto en la raíz")
    padre = datos.pop("heredar", None)
    if padre is None:
        return datos
    # Un escenario solo declara lo que cambia respecto a otro archivo (p. ej. default.json)
    return _fusionar(_leer_json(ruta.parent / padre, _vistos + (ruta,)), datos)


def cargar_config(ruta: Optional[Union[str, Path]] = None) -> Config:
    """Lee un JSON de configuración; los campos ausentes toman los valores por defecto.

    Un escenario puede incluir `"heredar": "default.json"` y listar solo las diferencias.
    """
    return Config.desde_dict(_leer_json(Path(ruta) if ruta is not None else RUTA_DEFAULT))
