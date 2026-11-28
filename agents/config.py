"""Parámetros de los agentes (sección `agentes` del JSON). Los nombres deben coincidir con los nodos de `red`."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from env._cfg import numero, validar_claves


@dataclass(frozen=True)
class ConfigGenerador:
    nombre: str
    tipo: str                 # solar | eolico
    potencia_kw: float        # potencia pico (solar) o nominal (eólico)
    costo_marginal: float     # S/kWh: casi 0 para renovables
    margen_oferta: float      # fracción de la ganancia posible que el vendedor se queda (0 = ofrece a su mínimo)
    factor_confianza: float   # ofrece solo esta fracción de la producción PERCIBIDA (cubre el ruido del sensor)

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigGenerador":
        validar_claves(d, ["nombre", "tipo", "potencia_kw", "costo_marginal", "margen_oferta", "factor_confianza"],
                       [], "agentes.generadores")
        if d["tipo"] not in ("solar", "eolico"):
            raise ValueError(f"[agentes.generadores] tipo debe ser solar o eolico, se recibió {d['tipo']!r}")
        return cls(str(d["nombre"]), d["tipo"],
                   numero(d["potencia_kw"], "potencia_kw", minimo=0.0, estricto=True),
                   numero(d["costo_marginal"], "costo_marginal", minimo=0.0),
                   numero(d["margen_oferta"], "margen_oferta", minimo=0.0, maximo=1.0),
                   numero(d["factor_confianza"], "factor_confianza", minimo=0.0, maximo=1.0))


@dataclass(frozen=True)
class ConfigBateria:
    nombre: str
    capacidad_kwh: float
    potencia_kw: float
    eficiencia: float         # por sentido (carga y descarga); la ida y vuelta rinde eficiencia²
    soc_inicial: float
    soc_min: float            # reserva: nunca se descarga por debajo
    soc_max: float
    margen_oferta: float

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigBateria":
        validar_claves(d, ["nombre", "capacidad_kwh", "potencia_kw", "eficiencia", "soc_inicial", "soc_min",
                           "soc_max", "margen_oferta"], [], "agentes.baterias")
        c = cls(str(d["nombre"]),
                numero(d["capacidad_kwh"], "capacidad_kwh", minimo=0.0, estricto=True),
                numero(d["potencia_kw"], "potencia_kw", minimo=0.0, estricto=True),
                numero(d["eficiencia"], "eficiencia", minimo=0.0, maximo=1.0, estricto=True),
                numero(d["soc_inicial"], "soc_inicial", minimo=0.0, maximo=1.0),
                numero(d["soc_min"], "soc_min", minimo=0.0, maximo=1.0),
                numero(d["soc_max"], "soc_max", minimo=0.0, maximo=1.0),
                numero(d["margen_oferta"], "margen_oferta", minimo=0.0, maximo=1.0))
        if not c.soc_min < c.soc_max or not c.soc_min <= c.soc_inicial <= c.soc_max:
            raise ValueError(f"[agentes.baterias] {c.nombre}: se exige soc_min < soc_max y soc_inicial dentro")
        return c


@dataclass(frozen=True)
class ConfigEstacion:
    nombre: str
    puertos: int
    kw_por_puerto: float
    stock_max_kwh: float      # búfer de energía comprada pero aún no entregada a los VE
    max_cola: int             # VE en cola + cargando; más allá se responde REFUSE

    @property
    def potencia_max_kw(self) -> float:
        return self.puertos * self.kw_por_puerto

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigEstacion":
        validar_claves(d, ["nombre", "puertos", "kw_por_puerto", "stock_max_kwh", "max_cola"], [], "agentes.estaciones")
        puertos = int(numero(d["puertos"], "puertos", minimo=1))
        return cls(str(d["nombre"]), puertos,
                   numero(d["kw_por_puerto"], "kw_por_puerto", minimo=0.0, estricto=True),
                   numero(d["stock_max_kwh"], "stock_max_kwh", minimo=0.0, estricto=True),
                   int(numero(d["max_cola"], "max_cola", minimo=puertos)))


@dataclass(frozen=True)
class ConfigFlota:
    nombre: str
    zona: str                 # zona de movilidad de la que recibe llegadas
    n_ve: int
    capacidad_kwh: float      # batería de cada VE
    soc_objetivo: float       # el VE se retira al alcanzarlo
    soc_critico: float        # por debajo es prioritario en la cola
    paciencia_pasos: int      # pasos que un VE insiste antes de abandonar (demanda perdida)
    pos: Tuple[float, float]

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigFlota":
        validar_claves(d, ["nombre", "zona", "n_ve", "capacidad_kwh", "soc_objetivo", "soc_critico",
                           "paciencia_pasos", "pos"], [], "agentes.flotas")
        pos = d["pos"]
        if not isinstance(pos, (list, tuple)) or len(pos) != 2:
            raise ValueError(f"[agentes.flotas] 'pos' de {d['nombre']!r} debe ser [x, y]")
        return cls(str(d["nombre"]), str(d["zona"]),
                   int(numero(d["n_ve"], "n_ve", minimo=1)),
                   numero(d["capacidad_kwh"], "capacidad_kwh", minimo=0.0, estricto=True),
                   numero(d["soc_objetivo"], "soc_objetivo", minimo=0.0, maximo=1.0, estricto=True),
                   numero(d["soc_critico"], "soc_critico", minimo=0.0, maximo=1.0),
                   int(numero(d["paciencia_pasos"], "paciencia_pasos", minimo=1)),
                   (numero(pos[0], "pos.x"), numero(pos[1], "pos.y")))


@dataclass(frozen=True)
class ConfigAgentes:
    generadores: Tuple[ConfigGenerador, ...]
    baterias: Tuple[ConfigBateria, ...]
    estaciones: Tuple[ConfigEstacion, ...]
    flotas: Tuple[ConfigFlota, ...]
    ciudades: Tuple[str, ...]     # nodos tipo ciudad que compran su carga base

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigAgentes":
        validar_claves(d, ["generadores", "baterias", "estaciones", "flotas", "ciudades"], [], "agentes")
        cfg = cls(
            tuple(ConfigGenerador.desde_dict(x) for x in d["generadores"]),
            tuple(ConfigBateria.desde_dict(x) for x in d["baterias"]),
            tuple(ConfigEstacion.desde_dict(x) for x in d["estaciones"]),
            tuple(ConfigFlota.desde_dict(x) for x in d["flotas"]),
            tuple(str(c) for c in d["ciudades"]),
        )
        nombres: List[str] = [c.nombre for g in (cfg.generadores, cfg.baterias, cfg.estaciones, cfg.flotas) for c in g]
        nombres += list(cfg.ciudades)
        repetidos = {n for n in nombres if nombres.count(n) > 1}
        if repetidos:
            raise ValueError(f"[agentes] nombres de agente repetidos: {sorted(repetidos)}")
        return cfg
