"""
Reloj de simulación discreto.

Dos escalas conviven:
  * sub-tick: unidad mínima de la plataforma (dt = 0,25 s de plataforma). Los mensajes ACL
    viajan un sub-tick, por eso un Contract-Net de 4 mensajes cabe en un paso.
  * paso de mercado: 4 sub-ticks = 15 min simulados. Es el "t" de los MDP/POMDP; con 96 pasos
    por día, γ = 0,99 equivale a un horizonte efectivo de 1/(1-γ) ≈ 100 pasos ≈ 1 día.
"""
from __future__ import annotations

from core.config import ConfigTiempo


class RelojSim:
    def __init__(self, tiempo: ConfigTiempo) -> None:
        self.cfg = tiempo
        self.n_subticks: int = 0  # sub-ticks transcurridos desde el inicio

    def avanzar(self) -> None:
        self.n_subticks += 1

    @property
    def subtick(self) -> int:
        """Sub-tick dentro del paso actual (0..subticks-1)."""
        return self.n_subticks % self.cfg.subticks

    @property
    def es_inicio_de_paso(self) -> bool:
        return self.subtick == 0

    @property
    def paso(self) -> int:
        """Paso de mercado absoluto desde el inicio."""
        return self.n_subticks // self.cfg.subticks

    @property
    def franja(self) -> int:
        """Franja de 15 min dentro del día (0..pasos_por_dia-1); es la 'franja' del MDP."""
        return self.paso % self.cfg.pasos_por_dia

    @property
    def dia(self) -> int:
        return self.paso // self.cfg.pasos_por_dia

    @property
    def minuto_del_dia(self) -> int:
        return self.franja * self.cfg.minutos_por_paso

    @property
    def hora(self) -> float:
        """Hora del día en horas decimales [0, 24)."""
        return self.minuto_del_dia / 60.0

    @property
    def t(self) -> float:
        """Tiempo de plataforma en segundos (unidad de timestamp y reply_by de los mensajes)."""
        return self.n_subticks * self.cfg.dt_subtick

    def hora_str(self) -> str:
        m = self.minuto_del_dia
        return f"{m // 60:02d}:{m % 60:02d}"
