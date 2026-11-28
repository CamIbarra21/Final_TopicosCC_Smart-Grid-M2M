"""
Ensamblado del sistema: plataforma + entorno + mercado + agentes, todo desde la configuración.

Orden de los hooks de la plataforma (importa):
    inicio de paso : el entorno avanza (clima, llegadas, eventos)   -> los agentes ya ven el paso nuevo
    fin de paso    : liquidación física (medidores -> despacho de red -> costos)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Union

from agents.bateria import BateriaAgent
from agents.ciudad import CiudadAgent
from agents.config import ConfigAgentes
from agents.estacion import EstacionCargaAgent
from agents.flota import FlotaVEAgent
from agents.generador import GeneradorAgent
from agents.monitor import MonitorAgent
from core.config import Config
from core.plataforma import AgentPlatform
from decision.bateria_mdp import ConfigMDPBateria, PoliticaBateriaMDP
from decision.flota_pomdp import ConfigPOMDPFlota, PoliticaFlotaPOMDP
from env._cfg import seccion
from env.entorno import Entorno
from env.movilidad import ConfigMovilidad
from env.tarifas import ConfigTarifas
from market.config import ConfigMercado
from market.liquidacion import ContextoMercado
from policies.base import PoliticaBateria, PoliticaFlota
from policies.reactiva import ConfigReactiva, PoliticaBateriaUmbral, PoliticaFlotaCercania


@dataclass
class Sistema:
    config: Config
    plataforma: AgentPlatform
    entorno: Entorno
    mercado: ContextoMercado
    monitor: MonitorAgent

    def run_pasos(self, n: int) -> None:
        self.plataforma.run_pasos(n)

    def dataframe(self):
        return self.monitor.a_dataframe()

    def resumen(self) -> Dict[str, Any]:
        return self.monitor.resumen()


def _validar_contra_la_red(cfg: ConfigAgentes, entorno: Entorno) -> None:
    """Cada agente de energía debe corresponder a un nodo de su tipo en la red (el nombre es el nodo)."""
    nodos = entorno.red.nodos
    grupos = (("generador", [g.nombre for g in cfg.generadores]), ("bateria", [b.nombre for b in cfg.baterias]),
              ("estacion", [e.nombre for e in cfg.estaciones]), ("ciudad", list(cfg.ciudades)))
    for tipo, nombres in grupos:
        for n in nombres:
            if n not in nodos or nodos[n].tipo != tipo:
                raise ValueError(f"[agentes] {n!r} debe ser un nodo de tipo {tipo!r} en la red")
    zonas = set(entorno.cfg.movilidad.zonas)
    for f in cfg.flotas:
        if f.zona not in zonas:
            raise ValueError(f"[agentes] la flota {f.nombre!r} usa la zona desconocida {f.zona!r}")


def crear_agentes(cfg: ConfigAgentes, pol_bateria: PoliticaBateria, pol_flota: PoliticaFlota,
                  omitir: Iterable[str] = ()) -> List[Any]:
    omitir = set(omitir)
    agentes: List[Any] = []
    agentes += [GeneradorAgent(g) for g in cfg.generadores]
    agentes += [BateriaAgent(b, pol_bateria) for b in cfg.baterias]
    agentes += [EstacionCargaAgent(e) for e in cfg.estaciones]
    agentes += [FlotaVEAgent(f, pol_flota) for f in cfg.flotas]
    agentes += [CiudadAgent(c) for c in cfg.ciudades]
    return [a for a in agentes if a.local_name not in omitir]


def politica_de_bateria(config: Config, nombre: str, gamma: Optional[float] = None) -> PoliticaBateria:
    """E1 = umbrales reactivos; E2 = MDP (Value Iteration), con γ sobrescribible."""
    if nombre == "E1":
        return PoliticaBateriaUmbral(ConfigReactiva.desde_dict(seccion(config.extra, "politica_reactiva")))
    if nombre == "E2":
        cfg = ConfigMDPBateria.desde_dict(seccion(config.extra, "politica_mdp"))
        if gamma is not None:
            cfg = cfg.con_gamma(gamma)
        return PoliticaBateriaMDP(cfg, ConfigTarifas.desde_dict(seccion(config.extra, "tarifas")))
    raise ValueError(f"política de batería desconocida {nombre!r} (use 'E1' o 'E2')")


def politica_de_flota(config: Config, nombre: str, ruido_sensor: Optional[float] = None,
                      gamma: Optional[float] = None) -> PoliticaFlota:
    """E1 = estación más cercana; E3 = POMDP (creencia bayesiana + QMDP). `ruido_sensor` es lo que la flota ASUME."""
    if nombre == "E1":
        return PoliticaFlotaCercania()
    if nombre == "E3":
        cfg = ConfigPOMDPFlota.desde_dict(seccion(config.extra, "politica_pomdp"))
        cambios = {k: v for k, v in (("ruido_sensor", ruido_sensor), ("gamma", gamma)) if v is not None}
        if cambios:
            cfg = cfg.con(**cambios)
        return PoliticaFlotaPOMDP(cfg, ConfigMovilidad.desde_dict(seccion(config.extra, "movilidad")),
                                  config.tiempo.minutos_por_paso)
    raise ValueError(f"política de flota desconocida {nombre!r} (use 'E1' o 'E3')")


def construir_sistema(config: Config, *, politica_bateria: Union[None, str, PoliticaBateria] = None,
                      gamma: Optional[float] = None,
                      politica_flota: Union[None, str, PoliticaFlota] = None, ruido_sensor: Optional[float] = None,
                      gamma_flota: Optional[float] = None, omitir: Iterable[str] = (),
                      visual: bool = False, registrar_traza: bool = False) -> Sistema:
    """Crea y registra todo. `omitir` deja fuera agentes por nombre (para agregarlos en caliente después)."""
    extra = config.extra
    cfg_mercado = ConfigMercado.desde_dict(seccion(extra, "mercado"))
    cfg_agentes = ConfigAgentes.desde_dict(seccion(extra, "agentes"))

    plataforma = AgentPlatform(config, visual=visual, registrar_traza=registrar_traza)
    entorno = Entorno(config, plataforma.rng_para)
    _validar_contra_la_red(cfg_agentes, entorno)
    entorno.enganchar(plataforma)                                   # hook de inicio de paso
    mercado = ContextoMercado(cfg_mercado, entorno, config.tiempo.minutos_por_paso)
    mercado.enganchar(plataforma)                                   # hook de fin de paso

    monitor = MonitorAgent()
    plataforma.register_agent(monitor)
    if politica_bateria is None or isinstance(politica_bateria, str):
        pol_b = politica_de_bateria(config, politica_bateria or "E1", gamma)
    else:
        pol_b = politica_bateria
    if politica_flota is None or isinstance(politica_flota, str):
        pol_f = politica_de_flota(config, politica_flota or "E1", ruido_sensor, gamma_flota)
    else:
        pol_f = politica_flota
    for a in crear_agentes(cfg_agentes, pol_b, pol_f, omitir):
        plataforma.register_agent(a)
    return Sistema(config, plataforma, entorno, mercado, monitor)
