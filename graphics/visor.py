"""
Visor 2D de REFERENCIA: ventana PyGame que usa solo la fachada `sim.simulacion.Simulacion`.

Sirve como respaldo de la demo y como ejemplo para un frontend nuevo: avanza con `avanzar_subtick()`, dibuja la
`instantanea()` y traduce teclas a comandos (`provocar_nube()`, `aplicar_estrategia(3)`, …). No modifica la simulación
por ningún otro camino.

    python -m graphics.visor                                   # microrred por defecto
    python -m graphics.visor --config config/escenario_nube_13h.json --velocidad 4
    python -m graphics.visor --dummy --saltar-pasos 54 --max-frames 5 --captura salida.png   # sin ventana

Ritmo base: 1 paso de mercado (15 min simulados) cada 2 s reales a velocidad x1 (`visual.segundos_por_paso` en la
configuración o `--segundos-por-paso`); la velocidad multiplica ese ritmo.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

import pygame

from core.config import RUTA_DEFAULT, cargar_config
from graphics.ambiente import Cielo, dibujar_nubes
from graphics.escena import (FONDO, ORDEN_MODOS, Vista, clave_mensaje, dibujar_aviso_apagon, dibujar_halos_apagon, dibujar_leyenda,
                             dibujar_marcas_apagon, dibujar_nodos, dibujar_rayos, dibujar_red)
from graphics.fuentes import fuente
from graphics.inspector import RADIO_NODO, describir_nodo, dibujar_info_nodo, dibujar_tablero_subasta, nodo_en
from graphics.panel import Panel, rect_panel
from graphics.hud import dibujar_aviso, dibujar_boton, dibujar_consola, dibujar_hud, dibujar_tooltip
from sim.simulacion import Simulacion

VELOCIDADES: List[float] = [0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0]
SEGUNDOS_POR_PASO_DEFECTO = 2.0    # 15 min simulados cada 2 s reales a velocidad x1
RADIO_CLIC = 10                 # píxeles de tolerancia para apuntar a una bolita
MAX_SUBTICKS_POR_FRAME = 64     # evita congelar la ventana a velocidades altas
ALTO_HUD, ALTO_CONSOLA = 84, 96
ANCHO_DEFECTO, ALTO_DEFECTO, ANCHO_MIN = 1280, 700, 1180   # por debajo de ANCHO_MIN el HUD no cabe
AYUDA = ("Espacio pausa · Arr/Abj velocidad · Der sub-tick · 1/2/3 estrategia · D γ · N nube · T tráfico · F falla · "
         "O ruido · G generador · V VE · R reinicio · B mensajes · P panel · Esc salir")

# Tecla -> tipo de aviso que se muestra al aplicar el comando (ver hud.TITULOS_AVISO)
TIPO_AVISO: Dict[int, str] = {
    pygame.K_1: "estrategia", pygame.K_2: "estrategia", pygame.K_3: "estrategia", pygame.K_d: "gamma",
    pygame.K_n: "nube", pygame.K_t: "trafico", pygame.K_f: "falla", pygame.K_o: "ruido", pygame.K_g: "generador",
    pygame.K_v: "vehiculo", pygame.K_r: "reinicio",
}

# Tecla -> comando de la fachada. Un frontend nuevo puede copiar esta tabla tal cual.
COMANDOS: Dict[int, Callable[[Simulacion], Any]] = {
    pygame.K_1: lambda s: s.aplicar_estrategia(1),
    pygame.K_2: lambda s: s.aplicar_estrategia(2),
    pygame.K_3: lambda s: s.aplicar_estrategia(3),
    pygame.K_d: lambda s: s.cambiar_gamma(),
    pygame.K_n: lambda s: s.provocar_nube(),
    pygame.K_t: lambda s: s.provocar_pico_trafico(),
    pygame.K_f: lambda s: s.provocar_falla(),
    pygame.K_o: lambda s: s.cambiar_ruido(),
    pygame.K_g: lambda s: s.agregar_generador(),
    pygame.K_v: lambda s: s.agregar_vehiculo(),
    pygame.K_r: lambda s: s.reiniciar(),
}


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
    def __init__(self, sim: Simulacion, ancho: Optional[int] = None, alto: Optional[int] = None, velocidad: float = 1.0,
                 segundos_por_paso: Optional[float] = None) -> None:
        self.sim = sim
        self.segundos_por_paso = leer_segundos_por_paso(sim.sistema.config, segundos_por_paso)
        pygame.init()
        ancho, alto = tamano_ventana(ancho, alto)
        self.pantalla = pygame.display.set_mode((ancho, alto))
        pygame.display.set_caption("Smart Grid M2M — microrred")
        self.fuente = fuente(19)
        self.fuente_grande = fuente(34, negrita=True)
        self.rect_hud = pygame.Rect(0, 0, ancho, ALTO_HUD)
        self.rect_consola = pygame.Rect(0, alto - ALTO_CONSOLA, ancho, ALTO_CONSOLA)
        self.fuente_titulo = fuente(20, negrita=True)
        self.panel = Panel(rect_panel(ancho, ALTO_HUD, alto - ALTO_HUD - ALTO_CONSOLA), self.fuente, self.fuente_titulo)
        self.mostrar_panel = True
        self.aviso: Optional[Tuple[str, str, float]] = None        # (tipo, texto, instante en t_real)
        self._t_real = 0.0                       # reloj de animaciones puramente visuales (estrellas, aspas)
        self._vista: Optional[Vista] = None
        self._acomodar()
        self._version_vista: Tuple[int, int] = (-1, -1)

        self.indice_velocidad = min(range(len(VELOCIDADES)), key=lambda i: abs(VELOCIDADES[i] - velocidad))
        self.pausado = False
        self.modo_mensajes = ORDEN_MODOS[0]       # B recorre: solo la subasta → todos → ocultos
        self.salir = False
        self._acum_subticks = 0.0
        self.rect_boton = pygame.Rect(ancho - 124, 10, 112, 28)
        self.pos_raton: Optional[Tuple[int, int]] = None
        self._puntos: List[Tuple[Tuple[int, int], Mapping[str, Any]]] = []   # bolitas del último fotograma
        self.fijado: Optional[Tuple[List[str], Tuple[int, int], Tuple[Any, ...]]] = None   # (texto, posición, clave)
        self.ultima: Optional[Dict[str, Any]] = None                         # última instantánea dibujada
        self._posiciones: Dict[str, Tuple[int, int]] = {}                    # nodos del último fotograma
        self.subasta_fijada: Optional[str] = None                            # comprador cuyo tablero se muestra

    def _acomodar(self) -> None:
        """Reparte el ancho entre mapa y panel lateral (tecla P) y fuerza a recalcular la vista y el cielo."""
        ancho, alto = self.pantalla.get_size()
        ancho_mapa = ancho - (self.panel.rect.width if self.mostrar_panel else 0)
        self.rect_mapa = pygame.Rect(0, ALTO_HUD, ancho_mapa, alto - ALTO_HUD - ALTO_CONSOLA)
        self.cielo = Cielo(self.rect_mapa)
        self._vista = None

    @property
    def mostrar_rayos(self) -> bool:
        return self.modo_mensajes != "ninguno"

    @property
    def velocidad(self) -> float:
        return VELOCIDADES[self.indice_velocidad]

    def vista(self, snap: Mapping[str, Any]) -> Vista:
        """Se recalcula solo si cambió la red (p. ej. entró un generador) o tras un reinicio."""
        version = (snap["red"]["version"], id(self.sim.sistema))
        if self._vista is None or version != self._version_vista:
            self._vista, self._version_vista = Vista.para(snap, self.rect_mapa), version
        return self._vista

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
                self.sim.avanzar_subtick()
            elif ev.key == pygame.K_b:
                self.modo_mensajes = ORDEN_MODOS[(ORDEN_MODOS.index(self.modo_mensajes) + 1) % len(ORDEN_MODOS)]
                if self.modo_mensajes == "ninguno":
                    self.fijado = None
            elif ev.key == pygame.K_p:
                self.mostrar_panel = not self.mostrar_panel
                self._acomodar()
            elif ev.key in COMANDOS:
                try:
                    texto_aviso = COMANDOS[ev.key](self.sim)
                    self.aviso = (TIPO_AVISO.get(ev.key, "comando"), str(texto_aviso or ""), self._t_real)
                except ValueError as e:                    # p. ej. todos los generadores ya en falla
                    self.sim.sistema.plataforma.log(f"No se pudo: {e}", (255, 95, 95))
                    self.aviso = ("error", str(e), self._t_real)
                if ev.key == pygame.K_r:
                    self.fijado = None
                    self.subasta_fijada = None
        elif ev.type == pygame.MOUSEMOTION:
            self.pos_raton = ev.pos
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.pos_raton = ev.pos
            if self.rect_boton.collidepoint(ev.pos):
                self.pausado = not self.pausado
            else:
                nodo = self.nodo_apuntado(ev.pos)
                hit = None if nodo else self.bolita_en(ev.pos)
                if nodo is not None and self._es_comprador(nodo):
                    self.subasta_fijada = nodo               # tablero de su subasta (se actualiza en vivo)
                    self.fijado = None
                elif hit is None:
                    self.fijado = None                       # clic en vacío: cierra el cuadro fijado y el tablero
                    self.subasta_fijada = None
                else:
                    self.pausado = True                      # congela para poder leer con calma
                    self.fijado = (list(hit[1]["descripcion"]), hit[0], clave_mensaje(hit[1]))

    def nodo_apuntado(self, pos: Tuple[int, int], radio: int = 16) -> Optional[str]:
        """Nodo bajo el puntero. Radio chico: cerca del nodo nacen y mueren bolitas, y el nodo tiene prioridad."""
        nombre = nodo_en(pos, self._posiciones)
        if nombre is None:
            return None
        x, y = self._posiciones[nombre]
        return nombre if (x - pos[0]) ** 2 + (y - pos[1]) ** 2 <= radio ** 2 else None

    def _es_comprador(self, nombre: str) -> bool:
        return self.ultima is not None and any(a["nombre"] == nombre and "subasta" in a for a in self.ultima["agentes"])

    def bolita_en(self, pos: Tuple[int, int]) -> Optional[Tuple[Tuple[int, int], Mapping[str, Any]]]:
        """La bolita más cercana al puntero (dentro de RADIO_CLIC), o None. Usa las del último fotograma."""
        mejor, dmin = None, RADIO_CLIC ** 2 + 1
        for p, m in self._puntos:
            d = (p[0] - pos[0]) ** 2 + (p[1] - pos[1]) ** 2
            if d < dmin:
                mejor, dmin = (p, m), d
        return mejor

    # --- tiempo ---------------------------------------------------------------------------------------
    def avanzar(self, dt_real: float) -> int:
        """Avanza la simulación lo que corresponde a `dt_real` segundos de reloj real. Devuelve los sub-ticks dados."""
        if self.pausado:
            return 0
        # a velocidad x1 un paso (todos sus sub-ticks) dura `segundos_por_paso` de reloj real
        subticks_por_s = self.sim.subticks_por_paso / self.segundos_por_paso
        self._acum_subticks += dt_real * subticks_por_s * self.velocidad
        n = min(int(self._acum_subticks), MAX_SUBTICKS_POR_FRAME)
        self._acum_subticks = 0.0 if n == MAX_SUBTICKS_POR_FRAME else self._acum_subticks - n
        for _ in range(n):
            self.sim.avanzar_subtick()
        return n

    # --- dibujo -----------------------------------------------------------------------------------------
    def dibujar(self) -> None:
        snap = self.sim.instantanea()
        self.ultima = snap
        vista = self.vista(snap)
        hora, entorno = snap["tiempo"]["hora"], snap["entorno"]
        self.pantalla.fill(FONDO)
        self.cielo.dibujar(self.pantalla, hora, entorno["irradiancia_wm2"], entorno["nubosidad"], self._t_real)
        dibujar_nubes(self.pantalla, vista, entorno["nubes"], hora)       # al fondo: no tapan líneas ni nodos
        apagon = snap["apagon"]
        dibujar_red(self.pantalla, vista, snap["red"], self._t_real)
        dibujar_halos_apagon(self.pantalla, vista, snap["red"], apagon, self._t_real)
        posiciones = dibujar_nodos(self.pantalla, self.fuente, vista, snap["red"], snap["agentes"], hora=hora,
                                   t_real=self._t_real, sin_luz=list(apagon["ens_por_nodo"]))
        dibujar_marcas_apagon(self.pantalla, self.fuente, posiciones, apagon)
        self._posiciones = posiciones
        self._puntos = []
        if self.mostrar_rayos:
            self._puntos = dibujar_rayos(self.pantalla, posiciones, snap["mensajes"], self.modo_mensajes,
                                         resaltado=self.fijado[2] if self.fijado else None)
        if self.mostrar_panel:
            self.panel.dibujar(self.pantalla, snap)
        dibujar_hud(self.pantalla, self.fuente, self.fuente_grande, self.rect_hud, snap, self.velocidad, self.pausado,
                    self.segundos_por_paso / self.velocidad)
        lineas = [(l["cuando"], l["texto"], tuple(l["color"])) for l in snap["log"]]
        dibujar_consola(self.pantalla, self.fuente, self.rect_consola, lineas, AYUDA)
        encima = self.pos_raton is not None and self.rect_boton.collidepoint(self.pos_raton)
        dibujar_boton(self.pantalla, self.fuente, self.rect_boton, self.pausado, encima)
        dibujar_leyenda(self.pantalla, self.fuente, (self.rect_mapa.x + 12, self.rect_mapa.y + 8), self.modo_mensajes)
        dibujar_aviso_apagon(self.pantalla, self.fuente, self.rect_mapa, apagon, self._t_real)
        if self.aviso is not None:
            tipo, detalle, desde = self.aviso
            dibujar_aviso(self.pantalla, self.fuente, self.fuente_grande, self.rect_mapa, tipo, detalle,
                          self._t_real - desde)
        if self.subasta_fijada is not None and self.subasta_fijada in posiciones:
            dibujar_tablero_subasta(self.pantalla, self.fuente, self.fuente_titulo, self.subasta_fijada, snap,
                                    posiciones[self.subasta_fijada], self.rect_mapa)
        nodo = None
        if self.pos_raton is not None and self.rect_mapa.collidepoint(self.pos_raton):
            nodo = self.nodo_apuntado(self.pos_raton) or (
                None if self.bolita_en(self.pos_raton) else self.nodo_apuntado(self.pos_raton, RADIO_NODO))
        if self.fijado is not None:
            dibujar_tooltip(self.pantalla, self.fuente, self.fijado[0], self.fijado[1], fijo=True)
        elif nodo is not None:
            dibujar_info_nodo(self.pantalla, self.fuente, describir_nodo(nodo, snap), self.pos_raton)
        elif self.pos_raton is not None and (hit := self.bolita_en(self.pos_raton)) is not None:
            lineas_tt = list(hit[1]["descripcion"])
            cerca = sum(1 for q, _ in self._puntos if (q[0] - hit[0][0]) ** 2 + (q[1] - hit[0][1]) ** 2 <= RADIO_CLIC ** 2)
            if cerca > 1:
                lineas_tt.append(f"(+{cerca - 1} mensaje(s) más en este punto)")
            dibujar_tooltip(self.pantalla, self.fuente, lineas_tt, hit[0])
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
                self._t_real += dt
                self.avanzar(dt)
                self.dibujar()
                frames += 1
            if captura:
                self.guardar_captura(captura)
        finally:
            pygame.quit()
        return frames


def main(argv: Optional[list] = None) -> None:
    ap = argparse.ArgumentParser(description="Visor 2D de referencia de la microrred")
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

    sim = Simulacion(cargar_config(Path(a.config)), semilla=a.semilla, politica_bateria=a.politica,
                     politica_flota=a.politica_flota, gamma=a.gamma)
    sim.avanzar_pasos(a.saltar_pasos)
    visor = Visor(sim, velocidad=a.velocidad, segundos_por_paso=a.segundos_por_paso)
    visor.ejecutar(max_frames=a.max_frames, dt_fijo=(1 / 30 if a.dummy else None), captura=a.captura)


if __name__ == "__main__":
    main()
