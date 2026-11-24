"""
Visor 2D mínimo (etapa 2b): ventana PyGame que avanza la simulación y la dibuja SIN modificarla.

    python -m graphics.visor                                   # microrred por defecto
    python -m graphics.visor --config config/escenario_nube_13h.json --velocidad 4
    python -m graphics.visor --dummy --saltar-pasos 54 --max-frames 5 --captura salida.png   # sin ventana

Controles: Espacio o botón PAUSA · ratón sobre una bolita = info · clic en bolita = pausa y fija el cuadro · ↑/+ y ↓/- velocidad · →/S avanza un sub-tick en pausa · B rayos · Esc/Q salir.
Ritmo base: 1 paso de mercado (15 min simulados) cada 2 s de reloj real; se cambia con `visual.segundos_por_paso` en la
configuración o `--segundos-por-paso`, y en vivo con la velocidad (multiplica el ritmo base).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, List, Optional, Tuple

import pygame

from core.config import RUTA_DEFAULT, cargar_config
from graphics.escena import (FONDO, Vista, dibujar_leyenda, dibujar_nodos, dibujar_nubes, dibujar_rayos, dibujar_red)
from graphics.hud import Acumulados, dibujar_boton, dibujar_consola, dibujar_hud, dibujar_tooltip
from graphics.info import describir_rayo
from sim.construir import Sistema, construir_sistema

VELOCIDADES: List[float] = [0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0]
SEGUNDOS_POR_PASO_DEFECTO = 2.0    # 15 min simulados cada 2 s reales a velocidad x1
RADIO_CLIC = 10                 # píxeles de tolerancia para apuntar a una bolita
MAX_SUBTICKS_POR_FRAME = 64     # evita congelar la ventana a velocidades altas
ALTO_HUD, ALTO_CONSOLA = 84, 96
ANCHO_DEFECTO, ALTO_DEFECTO, ANCHO_MIN = 1280, 700, 1180   # por debajo de ANCHO_MIN el HUD no cabe
AYUDA = "Espacio: pausa   Arr/Abj: velocidad   Der/S: un sub-tick   B: rayos   Ratón o clic en bolita: info   Esc: salir"


def leer_segundos_por_paso(config: Any, explicito: Optional[float] = None) -> float:
    """Segundos reales por paso a velocidad x1: argumento > sección `visual` de la config > valor por defecto."""
    valor = explicito if explicito is not None else config.extra.get("visual", {}).get(
        "segundos_por_paso", SEGUNDOS_POR_PASO_DEFECTO)
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not 0.05 <= valor <= 120:
        raise ValueError(f"segundos_por_paso debe ser un número entre 0,05 y 120, se recibió {valor!r}")
    return float(valor)


def tamano_ventana(ancho: Optional[int], alto: Optional[int]) -> Tuple[int, int]:
    """Tamaño por defecto 1280x700, recortado a ~85 % del escritorio para que quepa con la barra de tareas."""
    info = pygame.display.Info()
    max_w = int(info.current_w * 0.95) if info.current_w > 0 else ANCHO_DEFECTO
    max_h = int(info.current_h * 0.85) if info.current_h > 0 else ALTO_DEFECTO
    return (ancho or max(ANCHO_MIN, min(ANCHO_DEFECTO, max_w)), alto or min(ALTO_DEFECTO, max_h))


class Visor:
    def __init__(self, sistema: Sistema, ancho: Optional[int] = None, alto: Optional[int] = None, velocidad: float = 1.0,
                 segundos_por_paso: Optional[float] = None,
                 politica: str = "E1 reactiva") -> None:
        if not sistema.plataforma.visual:
            raise ValueError("el sistema debe construirse con visual=True para guardar los rayos de radio")
        self.sistema = sistema
        self.politica = politica
        self.segundos_por_paso = leer_segundos_por_paso(sistema.config, segundos_por_paso)
        pygame.init()
        ancho, alto = tamano_ventana(ancho, alto)
        self.pantalla = pygame.display.set_mode((ancho, alto))
        pygame.display.set_caption("Smart Grid M2M — microrred")
        self.fuente = pygame.font.Font(None, 19)
        self.fuente_grande = pygame.font.Font(None, 34)
        self.rect_hud = pygame.Rect(0, 0, ancho, ALTO_HUD)
        self.rect_mapa = pygame.Rect(0, ALTO_HUD, ancho, alto - ALTO_HUD - ALTO_CONSOLA)
        self.rect_consola = pygame.Rect(0, alto - ALTO_CONSOLA, ancho, ALTO_CONSOLA)

        agentes = sistema.plataforma.agents
        puntos = [n.pos for n in sistema.entorno.red.nodos.values()]
        puntos += [(a.pos[0], a.pos[1]) for a in agentes.values() if a.rol == "flota"]
        self.vista = Vista(puntos, self.rect_mapa)

        self.indice_velocidad = min(range(len(VELOCIDADES)), key=lambda i: abs(VELOCIDADES[i] - velocidad))
        self.pausado = False
        self.mostrar_rayos = True
        self.salir = False
        self._acum_subticks = 0.0
        self._acumulados = Acumulados()
        self.rect_boton = pygame.Rect(ancho - 124, 10, 112, 28)
        self.pos_raton: Optional[Tuple[int, int]] = None
        self._puntos: List[Tuple[Tuple[int, int], Any]] = []     # bolitas dibujadas en el último fotograma
        self.fijado: Optional[Tuple[List[str], Tuple[int, int], Any]] = None   # (texto, posición, rayo) tras un clic

    @property
    def velocidad(self) -> float:
        return VELOCIDADES[self.indice_velocidad]

    # --- entrada ------------------------------------------------------------------------------------
    def manejar_evento(self, ev: pygame.event.Event) -> None:
        if ev.type == pygame.QUIT:
            self.salir = True
        elif ev.type == pygame.KEYDOWN:
            if ev.key in (pygame.K_ESCAPE, pygame.K_q):
                self.salir = True
            elif ev.key == pygame.K_SPACE:
                self.pausado = not self.pausado
            elif ev.key in (pygame.K_UP, pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS):
                self.indice_velocidad = min(len(VELOCIDADES) - 1, self.indice_velocidad + 1)
            elif ev.key in (pygame.K_DOWN, pygame.K_MINUS, pygame.K_KP_MINUS):
                self.indice_velocidad = max(0, self.indice_velocidad - 1)
            elif ev.key in (pygame.K_RIGHT, pygame.K_s) and self.pausado:
                self.sistema.plataforma.step()
            elif ev.key == pygame.K_b:
                self.mostrar_rayos = not self.mostrar_rayos
        elif ev.type == pygame.MOUSEMOTION:
            self.pos_raton = ev.pos
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.pos_raton = ev.pos
            if self.rect_boton.collidepoint(ev.pos):
                self.pausado = not self.pausado
            else:
                hit = self.bolita_en(ev.pos)
                if hit is None:
                    self.fijado = None                       # clic en vacío: cierra el cuadro fijado
                else:
                    self.pausado = True                      # congela para poder leer con calma
                    self.fijado = (describir_rayo(hit[1]), hit[0], hit[1])

    def bolita_en(self, pos: Tuple[int, int]) -> Optional[Tuple[Tuple[int, int], Any]]:
        """La bolita más cercana al puntero (dentro de RADIO_CLIC), o None. Usa las del último fotograma."""
        mejor, dmin = None, RADIO_CLIC ** 2 + 1
        for p, b in self._puntos:
            d = (p[0] - pos[0]) ** 2 + (p[1] - pos[1]) ** 2
            if d < dmin:
                mejor, dmin = (p, b), d
        return mejor

    # --- tiempo ---------------------------------------------------------------------------------------
    def avanzar(self, dt_real: float) -> int:
        """Avanza la simulación lo que corresponde a `dt_real` segundos de reloj real. Devuelve los sub-ticks dados."""
        if self.pausado:
            return 0
        # a velocidad x1 un paso (todos sus sub-ticks) dura `segundos_por_paso` de reloj real
        subticks_por_s = self.sistema.config.tiempo.subticks / self.segundos_por_paso
        self._acum_subticks += dt_real * subticks_por_s * self.velocidad
        n = min(int(self._acum_subticks), MAX_SUBTICKS_POR_FRAME)
        self._acum_subticks = 0.0 if n == MAX_SUBTICKS_POR_FRAME else self._acum_subticks - n
        for _ in range(n):
            self.sistema.plataforma.step()
        return n

    # --- dibujo -----------------------------------------------------------------------------------------
    def dibujar(self) -> None:
        s = self.sistema
        p, ent = s.plataforma, s.entorno
        liq = s.mercado.liquidacion
        self._acumulados.actualizar(liq.registro)
        self.pantalla.fill(FONDO)
        dibujar_nubes(self.pantalla, self.vista, ent.estado().nubes)     # al fondo: no tapan líneas ni nodos
        dibujar_red(self.pantalla, self.vista, ent.red, liq.ultimo)
        posiciones = dibujar_nodos(self.pantalla, self.fuente, self.vista, ent.red, p.agents)
        self._puntos = []
        if self.mostrar_rayos:
            self._puntos = dibujar_rayos(self.pantalla, posiciones, p.radio_beams,
                                         resaltado=self.fijado[2] if self.fijado else None)
        ultima = liq.registro[-1] if liq.registro else {}
        dibujar_hud(self.pantalla, self.fuente, self.fuente_grande, self.rect_hud, p.reloj, ent.estado(), ultima,
                    self._acumulados, self.velocidad, self.pausado, self.segundos_por_paso / self.velocidad, self.politica)
        dibujar_consola(self.pantalla, self.fuente, self.rect_consola, list(p.console_logs), AYUDA)
        encima = self.pos_raton is not None and self.rect_boton.collidepoint(self.pos_raton)
        dibujar_boton(self.pantalla, self.fuente, self.rect_boton, self.pausado, encima)
        dibujar_leyenda(self.pantalla, self.fuente, (self.rect_mapa.x + 12, self.rect_mapa.y + 8))
        if self.fijado is not None:
            dibujar_tooltip(self.pantalla, self.fuente, self.fijado[0], self.fijado[1], fijo=True)
        elif self.pos_raton is not None and (hit := self.bolita_en(self.pos_raton)) is not None:
            lineas = describir_rayo(hit[1])
            cerca = sum(1 for q, _ in self._puntos if (q[0] - hit[0][0]) ** 2 + (q[1] - hit[0][1]) ** 2 <= RADIO_CLIC ** 2)
            if cerca > 1:
                lineas.append(f"(+{cerca - 1} mensaje(s) más en este punto)")
            dibujar_tooltip(self.pantalla, self.fuente, lineas, hit[0])
        pygame.display.flip()

    def guardar_captura(self, ruta: str) -> None:
        pygame.image.save(self.pantalla, ruta)

    # --- bucle ------------------------------------------------------------------------------------------
    def ejecutar(self, max_frames: Optional[int] = None, dt_fijo: Optional[float] = None,
                 captura: Optional[str] = None) -> int:
        """Corre hasta cerrar la ventana o hasta `max_frames`. `dt_fijo` evita depender del reloj real (tests)."""
        reloj = pygame.time.Clock()
        frames = 0
        try:
            while not self.salir and (max_frames is None or frames < max_frames):
                for ev in pygame.event.get():
                    self.manejar_evento(ev)
                dt = dt_fijo if dt_fijo is not None else reloj.tick(60) / 1000.0
                self.avanzar(dt)
                self.dibujar()
                frames += 1
            if captura:
                self.guardar_captura(captura)
        finally:
            pygame.quit()
        return frames


def main(argv: Optional[list] = None) -> None:
    ap = argparse.ArgumentParser(description="Visor 2D mínimo de la microrred")
    ap.add_argument("--config", default=str(RUTA_DEFAULT))
    ap.add_argument("--semilla", type=int, default=None)
    ap.add_argument("--politica", choices=["E1", "E2"], default="E1", help="política de las baterías")
    ap.add_argument("--politica-flota", choices=["E1", "E3"], default="E1", help="política de las flotas de VE")
    ap.add_argument("--gamma", type=float, default=None, help="γ del MDP (solo E2)")
    ap.add_argument("--velocidad", type=float, default=1.0, help="uno de " + ", ".join(f"{v:g}" for v in VELOCIDADES))
    ap.add_argument("--segundos-por-paso", type=float, default=None,
                    help=f"segundos reales por paso de 15 min a velocidad x1 (defecto: config o {SEGUNDOS_POR_PASO_DEFECTO:g})")
    ap.add_argument("--saltar-pasos", type=int, default=0, help="avanza N pasos antes de abrir (útil para capturas)")
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--captura", default=None, help="guarda un PNG del último fotograma")
    ap.add_argument("--dummy", action="store_true", help="sin ventana (SDL_VIDEODRIVER=dummy)")
    a = ap.parse_args(argv)
    if a.dummy:
        os.environ["SDL_VIDEODRIVER"] = "dummy"

    config = cargar_config(Path(a.config))
    if a.semilla is not None:
        config = config.con_semilla(a.semilla)
    sistema = construir_sistema(config, visual=True, politica_bateria=a.politica, gamma=a.gamma,
                                politica_flota=a.politica_flota)
    sistema.run_pasos(a.saltar_pasos)
    visor = Visor(sistema, velocidad=a.velocidad, segundos_por_paso=a.segundos_por_paso,
                  politica=("E1 reactiva" if a.politica == "E1" else "E2 MDP") + (" + flota E3 POMDP" if a.politica_flota == "E3" else ""))
    visor.ejecutar(max_frames=a.max_frames, dt_fijo=(1 / 30 if a.dummy else None), captura=a.captura)


if __name__ == "__main__":
    main()
