"""
Configuraciones y suites del experimento.

Una `Configuracion` es lo que cambia entre tratamientos (políticas, γ, ruido, escenario, demanda); todo lo demás sale de
`config/`. Todas las configuraciones de una suite se corren con las MISMAS semillas, así la comparación es pareada
(cada episodio de E2 se compara con el episodio de E1 que vivió el mismo clima y las mismas llegadas de VE).
`referencia` es la configuración base contra la que se hace la prueba t de cada una (None = es la referencia).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

RAIZ = Path(__file__).resolve().parent.parent
ESCENARIOS: Dict[str, Path] = {
    "default": RAIZ / "config" / "default.json",
    "congestion": RAIZ / "config" / "escenario_congestion.json",   # una estación chica y más tráfico (donde E3 puede ayudar)
    "nube": RAIZ / "config" / "escenario_nube_13h.json",           # nube a las 13:00, pico a las 18:00, falla eólica a las 19:00
}
GAMMAS = (0.5, 0.9, 0.99)
SIGMAS = (0.05, 0.15, 0.30, 0.50)
MULT_DEMANDA = (1.0, 2.0, 3.0)


@dataclass(frozen=True)
class Configuracion:
    nombre: str
    bateria: str = "E1"                      # E1 reactiva | E2 MDP
    flota: str = "E1"                        # E1 más cercana | E3 POMDP
    gamma: Optional[float] = None            # γ del MDP de la batería (None = el de la configuración)
    sigma_real: Optional[float] = None       # error real del sensor de cola de las estaciones
    sigma_asumido: Optional[float] = None    # error que la flota ASUME (None = igual al real)
    escenario: str = "default"
    mult_demanda: float = 1.0                # multiplica las llegadas de VE
    referencia: Optional[str] = None
    eje: str = ""                            # qué se está variando (para ordenar los gráficos)

    def a_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "Configuracion":
        return cls(**d)


def _par(esc: str, bateria: str, flota: str, ref: Optional[str], **kw: Any) -> Configuracion:
    nombre = f"{esc}:{bateria}+{flota}"
    return Configuracion(nombre, bateria, flota, escenario=esc, referencia=ref if ref != nombre else None,
                         eje="politicas", **kw)


def suite_politicas() -> List[Configuracion]:
    out: List[Configuracion] = []
    for esc in ("default", "congestion"):
        ref = f"{esc}:E1+E1"
        out += [_par(esc, "E1", "E1", ref), _par(esc, "E2", "E1", ref), _par(esc, "E1", "E3", ref),
                _par(esc, "E2", "E3", ref)]
    return out


def suite_gamma() -> List[Configuracion]:
    out = [Configuracion("E1", eje="gamma")]
    out += [Configuracion(f"E2_g{g:g}", bateria="E2", gamma=g, referencia="E1", eje="gamma") for g in GAMMAS]
    return out


def suite_ruido() -> List[Configuracion]:
    """σ real del sensor de cola. `ajustado`: la flota conoce el σ; `desajustado`: sigue asumiendo 0,15."""
    out = [Configuracion("E1", escenario="congestion", eje="ruido")]
    for s in SIGMAS:
        out.append(Configuracion(f"E3_ajustado_s{s:g}", flota="E3", sigma_real=s, escenario="congestion",
                                 referencia="E1", eje="ruido"))
    for s in (0.30, 0.50):
        out.append(Configuracion(f"E3_desajustado_s{s:g}", flota="E3", sigma_real=s, sigma_asumido=0.15,
                                 escenario="congestion", referencia="E1", eje="ruido"))
    return out


def suite_clima() -> List[Configuracion]:
    out: List[Configuracion] = []
    for esc in ("default", "nube"):
        out += [Configuracion(f"{esc}:E1+E1", escenario=esc, eje="clima"),
                Configuracion(f"{esc}:E2+E3", bateria="E2", flota="E3", escenario=esc,
                              referencia=f"{esc}:E1+E1", eje="clima")]
    return out


def suite_demanda() -> List[Configuracion]:
    out: List[Configuracion] = []
    for m in MULT_DEMANDA:
        ref = f"demanda_x{m:g}:E1+E1"
        out += [Configuracion(ref, mult_demanda=m, eje="demanda"),
                Configuracion(f"demanda_x{m:g}:E2+E3", bateria="E2", flota="E3", mult_demanda=m, referencia=ref,
                              eje="demanda")]
    return out


SUITES = {"politicas": suite_politicas, "gamma": suite_gamma, "ruido": suite_ruido, "clima": suite_clima,
          "demanda": suite_demanda}
