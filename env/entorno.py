"""
Entorno de la microrred: clima + movilidad + tarifas + red + eventos.

El entorno NO es un agente. Avanza una vez por paso de mercado (hook de la plataforma, antes de
que actúen los agentes). Los agentes no leen su estado interno: lo PERCIBEN mediante métodos de
percepción, con ruido gaussiano donde corresponde (sensores imperfectos => observabilidad parcial,
la razón de ser del POMDP). Las funciones `*_real` son la "física" (producción efectiva de un
panel, carga base que realmente consume la ciudad) y las usa el propio agente sobre sí mismo o
el simulador; las decisiones deben basarse en `percibir_*`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union, TYPE_CHECKING

import numpy as np

from core.config import Config, cargar_config, RUTA_DEFAULT
from core.reloj import RelojSim
from core.rng import rng_para as _rng_para
from env._cfg import numero, seccion, validar_claves
from env.clima import Clima, ConfigClima
from env.lectura import LECTURAS, matriz_observacion
from env.eventos import Evento, EventoProgramado, Nube, factor_sombra, validar_evento
from env.movilidad import ConfigMovilidad, Movilidad
from env.red import ConfigRed, Red, ResultadoRed
from env.tarifas import ConfigTarifas, Tarifa, Tarifas

if TYPE_CHECKING:
    import pandas as pd
    from core.plataforma import AgentPlatform

Posicion = Union[str, Tuple[float, float]]  # nombre de nodo o coordenadas


@dataclass(frozen=True)
class ConfigRuido:
    """Ruido de los SENSORES (distinto del ruido del proceso físico, que está en `clima`)."""

    irradiancia_rel: float   # σ relativa de la lectura de irradiancia
    viento_ms: float         # σ absoluta de la lectura de viento
    lectura_cola: float = 0.15   # prob. de error del reporte de congestión de una estación (σ del sensor de cola)

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigRuido":
        validar_claves(d, ["irradiancia_rel", "viento_ms"], ["lectura_cola"], "ruido")
        return cls(numero(d["irradiancia_rel"], "ruido.irradiancia_rel", minimo=0.0),
                   numero(d["viento_ms"], "ruido.viento_ms", minimo=0.0),
                   numero(d.get("lectura_cola", 0.15), "ruido.lectura_cola", minimo=0.0, maximo=1.0))


@dataclass(frozen=True)
class ConfigEntorno:
    clima: ConfigClima
    movilidad: ConfigMovilidad
    tarifas: ConfigTarifas
    red: ConfigRed
    ruido: ConfigRuido
    eventos: Tuple[EventoProgramado, ...]

    @classmethod
    def desde_config(cls, config: Config) -> "ConfigEntorno":
        e = config.extra
        return cls(
            clima=ConfigClima.desde_dict(seccion(e, "clima")),
            movilidad=ConfigMovilidad.desde_dict(seccion(e, "movilidad")),
            tarifas=ConfigTarifas.desde_dict(seccion(e, "tarifas")),
            red=ConfigRed.desde_dict(seccion(e, "red")),
            ruido=ConfigRuido.desde_dict(seccion(e, "ruido")),
            eventos=tuple(EventoProgramado.desde_dict(x) for x in e.get("eventos", [])),
        )


@dataclass(frozen=True)
class EstadoEntorno:
    """Instantánea inmutable para el HUD, el render y las métricas (nunca para decidir)."""

    paso: int
    dia: int
    hora: float
    nubosidad: str
    irradiancia_wm2: float
    viento_ms: float
    tarifa: Tarifa
    lambda_ve_paso: Dict[str, float]
    llegadas_ve: Dict[str, int]
    carga_base_kw: Dict[str, float]
    nubes: Tuple[Tuple[float, float, float, float], ...]  # (x, y, radio, opacidad)
    generadores_en_falla: Tuple[str, ...]
    mult_trafico: float
    mult_tarifa: float
    mult_ruido: float


class Entorno:
    def __init__(self, config: Config, rng_para: Optional[Callable[[str], np.random.Generator]] = None) -> None:
        self.config = config
        self.cfg = ConfigEntorno.desde_config(config)
        rng_para = rng_para or (lambda nombre: _rng_para(config.semilla, nombre))
        self.minutos_por_paso = config.tiempo.minutos_por_paso
        self.clima = Clima(self.cfg.clima, rng_para("env.clima"))
        self.movilidad = Movilidad(self.cfg.movilidad, rng_para("env.movilidad"), self.minutos_por_paso)
        self.tarifas = Tarifas(self.cfg.tarifas)
        self.red = Red(self.cfg.red)
        self._validar_eventos_programados()

        self._paso = -1
        self._dia = 0
        self._hora = 0.0
        self._activos: List[Evento] = []
        self.historial_eventos: List[Tuple[int, str, Dict[str, Any]]] = []
        self.llegadas_ve: Dict[str, int] = {z: 0 for z in self.cfg.movilidad.zonas}

    def _validar_eventos_programados(self) -> None:
        for ep in self.cfg.eventos:
            if ep.minuto_del_dia % self.minutos_por_paso != 0:
                raise ValueError(f"[eventos] la hora de {ep.tipo!r} no cae en un paso de {self.minutos_por_paso} min")
            self._validar_referencias(ep.tipo, ep.params)

    def _validar_referencias(self, tipo: str, params: Dict[str, Any]) -> None:
        """Comprueba que el evento nombre nodos y zonas que existen."""
        if tipo == "falla_generador":
            nodo = self.red.nodos.get(params["nodo"])
            if nodo is None or nodo.tipo != "generador":
                raise ValueError(f"falla_generador: {params['nodo']!r} no es un generador de la red")
        if tipo == "pico_trafico" and params.get("zona") is not None:
            if params["zona"] not in self.cfg.movilidad.zonas:
                raise ValueError(f"pico_trafico: zona desconocida {params['zona']!r}")

    def enganchar(self, plataforma: "AgentPlatform") -> None:
        """Hace que el entorno avance una vez por paso de mercado (no por sub-tick)."""
        plataforma.hooks_inicio_de_paso.append(self.avanzar)
        plataforma.entorno = self

    # --- avance ------------------------------------------------------------------------
    def avanzar(self, reloj: RelojSim) -> None:
        """Un paso de mercado: expira eventos, mueve nubes, dispara los programados y avanza la física."""
        if reloj.paso == self._paso:
            return  # idempotente dentro del mismo paso
        self._paso, self._dia, self._hora = reloj.paso, reloj.dia, reloj.hora
        self._activos = [e for e in self._activos if e.activo(self._paso)]
        for e in self._activos:
            if e.nube is not None and e.paso_inicio < self._paso:
                e.nube.mover()
        for ep in self.cfg.eventos:
            if (ep.dia is None or ep.dia == reloj.dia) and ep.minuto_del_dia == reloj.minuto_del_dia:
                self.disparar_evento(ep.tipo, **ep.params)
        self.clima.avanzar(self._hora)
        self.llegadas_ve = self.movilidad.muestrear_llegadas(
            self._hora, {z: self.mult_trafico(z) for z in self.cfg.movilidad.zonas})

    # --- API de eventos ------------------------------------------------------------------
    def disparar_evento(self, tipo: str, **params: Any) -> Evento:
        """Dispara un evento ahora (tecla de la demo, test o escenario programado).

        Modifica solo el entorno; los agentes lo perciben después. Valida tipo y parámetros.
        """
        p = validar_evento(tipo, params)
        self._validar_referencias(tipo, p)
        inicio = max(self._paso, 0)
        dur = p.get("duracion_pasos")
        nube = Nube(p["x"], p["y"], p["vx"], p["vy"], p["radio"], p["opacidad"]) if tipo == "nube" else None
        ev = Evento(tipo, p, inicio, None if dur is None else inicio + dur, nube)
        self._activos.append(ev)
        self.historial_eventos.append((inicio, tipo, dict(p)))
        return ev

    def _eventos(self, tipo: str) -> List[Evento]:
        return [e for e in self._activos if e.tipo == tipo and e.activo(max(self._paso, 0))]

    def mult_trafico(self, zona: Optional[str] = None) -> float:
        m = 1.0
        for e in self._eventos("pico_trafico"):
            if e.params["zona"] is None or zona is None or e.params["zona"] == zona:
                m *= e.params["multiplicador"]
        return m

    def mult_tarifa(self) -> float:
        m = 1.0
        for e in self._eventos("cambio_tarifa"):
            m *= e.params["factor"]
        return m

    def mult_ruido(self) -> float:
        m = 1.0
        for e in self._eventos("ruido_sensores"):
            m *= e.params["factor"]
        return m

    def eventos_activos(self) -> List[Dict[str, Any]]:
        """Eventos vigentes (para el HUD): tipo, parámetros y pasos que le quedan (None = sin vencimiento)."""
        paso = max(self._paso, 0)
        out = []
        for e in self._activos:
            if e.activo(paso):
                params = {k: v for k, v in e.params.items() if k != "duracion_pasos"}
                out.append({"tipo": e.tipo, "params": params,
                            "pasos_restantes": None if e.paso_fin is None else e.paso_fin - paso})
        return out

    @property
    def nubes(self) -> List[Nube]:
        return [e.nube for e in self._eventos("nube") if e.nube is not None]

    # --- física real (la usan el simulador y el propio agente sobre sí mismo) -----------------
    def _pos(self, donde: Posicion) -> Tuple[float, float]:
        return self.red.nodos[donde].pos if isinstance(donde, str) else donde

    def irradiancia_real(self, donde: Posicion) -> float:
        """Irradiancia efectiva (W/m²) en un nodo o coordenada, con la sombra de las nubes."""
        return self.clima.irradiancia_wm2 * factor_sombra(self.nubes, self._pos(donde))

    def viento_real(self) -> float:
        return self.clima.viento_ms

    def carga_base_real_kw(self, nodo: str) -> float:
        return self.red.carga_base_kw(nodo, self._hora)

    def generador_disponible(self, nombre: str) -> bool:
        """Estado propio del generador (¿está en falla?), no el de otro agente."""
        return all(e.params["nodo"] != nombre for e in self._eventos("falla_generador"))

    # --- percepción con ruido (lo que ven los agentes para decidir) ------------------------
    def percibir_irradiancia(self, donde: Posicion, rng: np.random.Generator) -> float:
        """Lectura ruidosa: real · (1 + σ·ε), ε ~ N(0,1), σ = σ_config · multiplicador de ruido."""
        sigma = self.cfg.ruido.irradiancia_rel * self.mult_ruido()
        return max(0.0, self.irradiancia_real(donde) * (1.0 + sigma * float(rng.standard_normal())))

    def percibir_viento(self, rng: np.random.Generator) -> float:
        sigma = self.cfg.ruido.viento_ms * self.mult_ruido()
        return max(0.0, self.viento_real() + sigma * float(rng.standard_normal()))

    def percibir_lectura_cola(self, nivel_real: int, rng: np.random.Generator) -> int:
        """Reporte ruidoso de la congestión de una estación: índice de lectura sorteado de O[nivel_real] con
        σ = σ_config · multiplicador de ruido (el evento `ruido_sensores` también lo afecta)."""
        sigma = min(1.0, self.cfg.ruido.lectura_cola * self.mult_ruido())
        return int(rng.choice(len(LECTURAS), p=matriz_observacion(sigma)[nivel_real]))

    def tarifa_actual(self) -> Tarifa:
        """La tarifa externa es información pública (sin ruido)."""
        return self.tarifas.tarifa(self._hora, self.mult_tarifa())

    def llegadas_zona(self, zona: str) -> int:
        """VE que necesitan cargar en esta zona durante el paso actual."""
        return self.llegadas_ve.get(zona, 0)

    # --- red -----------------------------------------------------------------------------
    def despachar(self, inyecciones_kw: Dict[str, float]) -> ResultadoRed:
        return self.red.despachar(inyecciones_kw)

    # --- instantánea ------------------------------------------------------------------------
    def estado(self) -> EstadoEntorno:
        h = self._hora
        return EstadoEntorno(
            paso=self._paso, dia=self._dia, hora=h,
            nubosidad=self.clima.nombre_nubosidad,
            irradiancia_wm2=self.clima.irradiancia_wm2,
            viento_ms=self.clima.viento_ms,
            tarifa=self.tarifa_actual(),
            lambda_ve_paso={z: self.movilidad.lambda_paso(h, self.mult_trafico(z)) for z in self.cfg.movilidad.zonas},
            llegadas_ve=dict(self.llegadas_ve),
            carga_base_kw={n: self.red.carga_base_kw(n, h) for n in self.cfg.red.carga_base_kw},
            nubes=tuple((n.x, n.y, n.radio, n.opacidad) for n in self.nubes),
            generadores_en_falla=tuple(sorted(e.params["nodo"] for e in self._eventos("falla_generador"))),
            mult_trafico=self.mult_trafico(), mult_tarifa=self.mult_tarifa(), mult_ruido=self.mult_ruido(),
        )


def simular_entorno(config: Union[Config, int, None] = None, dias: int = 1) -> "pd.DataFrame":
    """Corre SOLO el entorno (sin agentes) y devuelve una fila por paso.

    Sirve para validar el modelo estocástico, calibrar el MDP de la batería (historial de
    precios/niveles) y generar datos de ejemplo. `config` puede ser una Config, una semilla
    (usa config/default.json) o None (semilla por defecto).
    """
    import pandas as pd

    if config is None or isinstance(config, int):
        base = cargar_config(RUTA_DEFAULT)
        config = base if config is None else base.con_semilla(config)
    entorno = Entorno(config)
    reloj = RelojSim(config.tiempo)
    filas = []
    for _ in range(dias * config.tiempo.pasos_por_dia):
        entorno.avanzar(reloj)
        s = entorno.estado()
        filas.append({
            "paso": s.paso, "dia": s.dia, "hora": s.hora, "nubosidad": s.nubosidad,
            "irradiancia_wm2": s.irradiancia_wm2, "viento_ms": s.viento_ms,
            "nivel_tarifa": s.tarifa.nivel, "precio_compra": s.tarifa.precio_compra,
            "llegadas_ve": sum(s.llegadas_ve.values()), "lambda_ve": sum(s.lambda_ve_paso.values()),
            "carga_base_kw": sum(s.carga_base_kw.values()), "nubes": len(s.nubes),
        })
        for _ in range(config.tiempo.subticks):
            reloj.avanzar()
    return pd.DataFrame(filas)
