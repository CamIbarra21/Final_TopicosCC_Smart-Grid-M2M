"""
Panel lateral: estrategia activa, resultados del episodio, creencia de las flotas (E3) y comparación por tramos
de estrategia. Solo lee la instantánea de `sim.simulacion.Simulacion`; no toca la simulación.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional

import pygame

from graphics.escena import AMARILLO, AZUL, BLANCO, CELESTE, GRIS, ROJO, VERDE, _mezclar, texto

ANCHO_PANEL = 270
H_MAX = math.log2(3)            # entropía máxima con 3 estados de cola (≈ 1,58 bits)
COLORES_COLA = [VERDE, AMARILLO, ROJO]    # P(libre), P(media), P(saturada)
ESTRATEGIAS = {1: ("E1", "E1", "reactiva (base)"), 2: ("E2", "E1", "batería MDP"), 3: ("E2", "E3", "MDP + flota POMDP")}
FONDO_PANEL = (20, 25, 36)
LINEA = (52, 60, 76)


def numero_estrategia(politicas: Mapping[str, Any]) -> Optional[int]:
    """1/2/3 si las políticas coinciden con una estrategia de la demo; None si es otra combinación (p. ej. E1 + E3)."""
    for n, (bat, flota, _) in ESTRATEGIAS.items():
        if politicas.get("bateria") == bat and politicas.get("flota") == flota:
            return n
    return None


class Panel:
    """Dibuja el panel y recuerda los tramos de estrategia para comparar (memoria solo visual).

    Cada vez que cambia la estrategia empieza un tramo nuevo; de cada tramo se muestra el costo neto y la energía
    no servida por paso, para comparar E1/E2/E3 en vivo durante la demo. Un reinicio borra los tramos.
    """

    def __init__(self, rect: pygame.Rect, fuente: pygame.font.Font, fuente_titulo: pygame.font.Font) -> None:
        self.rect = rect
        self.fuente = fuente
        self.fuente_titulo = fuente_titulo
        self.tramos: List[Dict[str, Any]] = []

    # --- tramos de estrategia ------------------------------------------------------------------------
    def actualizar_tramos(self, snap: Mapping[str, Any]) -> None:
        acum, pol = snap["acumulados"], snap["politicas"]
        etiqueta = f"{pol['bateria']}+{pol['flota']}" + (f" γ{pol['gamma']:g}" if pol["bateria"] == "E2" else "")
        pasos = acum["pasos_liquidados"]
        if self.tramos and pasos < self.tramos[-1]["pasos_ini"]:          # hubo un reinicio
            self.tramos = []
        if not self.tramos or self.tramos[-1]["etiqueta"] != etiqueta:
            self.tramos.append({"etiqueta": etiqueta, "pasos_ini": pasos, "costo_ini": acum["costo_neto_red"],
                                "ens_ini": acum["ens_kwh"]})
            self.tramos = self.tramos[-4:]
        # el tramo vigente se actualiza en cada fotograma; los anteriores quedan con sus últimos valores
        self.tramos[-1].update(pasos_fin=pasos, costo_fin=acum["costo_neto_red"], ens_fin=acum["ens_kwh"])

    # --- dibujo -------------------------------------------------------------------------------------------
    def dibujar(self, pantalla: pygame.Surface, snap: Mapping[str, Any]) -> None:
        self.actualizar_tramos(snap)
        r = self.rect
        recorte_previo = pantalla.get_clip()
        pantalla.set_clip(r)
        pygame.draw.rect(pantalla, FONDO_PANEL, r)
        pygame.draw.line(pantalla, LINEA, r.topleft, r.bottomleft, 1)
        y = r.y + 10
        y = self._estrategia(pantalla, snap["politicas"], y)
        y = self._resultados(pantalla, snap["acumulados"], y + 6)
        y = self._creencias(pantalla, snap["agentes"], snap["politicas"], y + 6)
        self._comparacion(pantalla, y + 6)
        pantalla.set_clip(recorte_previo)

    def _titulo(self, pantalla: pygame.Surface, s: str, y: int) -> int:
        texto(pantalla, self.fuente_titulo, s, (self.rect.x + 12, y), CELESTE)
        pygame.draw.line(pantalla, LINEA, (self.rect.x + 12, y + 18), (self.rect.right - 12, y + 18), 1)
        return y + 24

    def _fila(self, pantalla: pygame.Surface, etiqueta: str, valor: str, y: int, color=BLANCO) -> int:
        texto(pantalla, self.fuente, etiqueta, (self.rect.x + 14, y), GRIS)
        img = self.fuente.render(valor, True, color)
        pantalla.blit(img, img.get_rect(topright=(self.rect.right - 14, y)))
        return y + 17

    def _estrategia(self, pantalla: pygame.Surface, pol: Mapping[str, Any], y: int) -> int:
        y = self._titulo(pantalla, "ESTRATEGIA (teclas 1/2/3)", y)
        activa = numero_estrategia(pol)
        for n, (bat, flota, desc) in ESTRATEGIAS.items():
            caja = pygame.Rect(self.rect.x + 12, y, self.rect.width - 24, 20)
            if n == activa:
                pygame.draw.rect(pantalla, (36, 62, 96), caja, border_radius=4)
                pygame.draw.rect(pantalla, AZUL, caja, 1, border_radius=4)
            color = BLANCO if n == activa else GRIS
            texto(pantalla, self.fuente, f"{n}  {bat}+{flota}  {desc}", (caja.x + 6, caja.y + 3), color)
            y += 22
        if activa is None:
            texto(pantalla, self.fuente, f"combinación libre: {pol['bateria']}+{pol['flota']}", (self.rect.x + 14, y),
                  AMARILLO)
            y += 17
        if pol["bateria"] == "E2":
            y = self._fila(pantalla, "γ del MDP (tecla D)", f"{pol['gamma']:g}", y, AMARILLO)
        return y

    def _resultados(self, pantalla: pygame.Surface, a: Mapping[str, Any], y: int) -> int:
        y = self._titulo(pantalla, "RESULTADOS DEL EPISODIO", y)
        ens = a["ens_kwh"]
        y = self._fila(pantalla, "energía no servida", f"{ens:.1f} kWh", y, ROJO if ens > 1e-6 else VERDE)
        y = self._fila(pantalla, "pasos con apagón", f"{a['pasos_apagon']} de {a['pasos_liquidados']}", y,
                       ROJO if a["pasos_apagon"] else BLANCO)
        y = self._fila(pantalla, "renovable recortada", f"{a['curtailment_kwh']:.1f} kWh", y,
                       AMARILLO if a["curtailment_kwh"] > 1e-6 else BLANCO)
        y = self._fila(pantalla, "costo neto de red", f"S/ {a['costo_neto_red']:.0f}", y, AMARILLO)
        consumo = a["consumo_kwh"]
        if consumo > 0:
            local = max(0.0, min(1.0, (a["generacion_kwh"] - a["exportacion_kwh"]) / consumo))
            y = self._fila(pantalla, "consumo cubierto local", f"{local * 100:.0f} %", y, VERDE)
        llegadas = a["ve_llegadas"]
        servicio = f"{a['ve_atendidos']}/{llegadas}" + (f" ({a['ve_atendidos'] / llegadas * 100:.0f} %)" if llegadas else "")
        y = self._fila(pantalla, "VE atendidos", servicio, y)
        if a["ve_perdidos"]:
            y = self._fila(pantalla, "VE perdidos", str(a["ve_perdidos"]), y, ROJO)
        return y

    def _creencias(self, pantalla: pygame.Surface, agentes, pol: Mapping[str, Any], y: int) -> int:
        y = self._titulo(pantalla, "CREENCIA DE LAS FLOTAS (E3)", y)
        flotas = [a for a in agentes if a.get("rol") == "flota"]
        if pol["flota"] != "E3" or not any(f.get("creencias") for f in flotas):
            texto(pantalla, self.fuente, "flota reactiva: no estima la cola.", (self.rect.x + 14, y), GRIS)
            texto(pantalla, self.fuente, "tecla 3 para activar el POMDP", (self.rect.x + 14, y + 16), GRIS)
            return y + 34
        # una fila por flota: una barra apilada por estación [P(libre) | P(media) | P(saturada)] y la entropía
        x0 = self.rect.x + 14
        estaciones = sorted({e for f in flotas for e in f.get("creencias", {})})
        ancho_barra = max(24, (self.rect.width - 28 - 62 - 44) // max(1, len(estaciones)) - 6)
        for i, est in enumerate(estaciones):
            img = self.fuente.render(est, True, GRIS)
            pantalla.blit(img, img.get_rect(midtop=(x0 + 62 + i * (ancho_barra + 6) + ancho_barra // 2, y)))
        img = self.fuente.render("H duda", True, GRIS)
        pantalla.blit(img, img.get_rect(topright=(self.rect.right - 14, y)))
        y += 16
        for f in flotas:
            texto(pantalla, self.fuente, f["nombre"], (x0, y), BLANCO)
            creencias = f.get("creencias", {})
            for i, est in enumerate(estaciones):
                barra = pygame.Rect(x0 + 62 + i * (ancho_barra + 6), y + 2, ancho_barra, 11)
                xa = barra.x
                for prob, col in zip(creencias.get(est, [0, 0, 0]), COLORES_COLA):
                    w = int(round(barra.width * prob))
                    if w > 0:
                        pygame.draw.rect(pantalla, col, (xa, barra.y, min(w, barra.right - xa), barra.height))
                    xa += w
                pygame.draw.rect(pantalla, LINEA, barra, 1)
            # H: 0 bits = la flota está segura (verde); 1,58 bits = no sabe nada (rojo)
            h = f.get("entropia_media", 0.0)
            img = self.fuente.render(f"{h:.2f}", True, _mezclar(VERDE, ROJO, max(0.0, min(1.0, h / H_MAX))))
            pantalla.blit(img, img.get_rect(topright=(self.rect.right - 14, y)))
            y += 17
        y += 2
        # leyenda de colores de la barra apilada
        for i, (nombre, col) in enumerate(zip(("libre", "media", "saturada"), COLORES_COLA)):
            x = x0 + i * 80
            pygame.draw.rect(pantalla, col, (x, y + 4, 10, 8))
            texto(pantalla, self.fuente, nombre, (x + 14, y), GRIS)
        return y + 18

    def _comparacion(self, pantalla: pygame.Surface, y: int) -> None:
        if y > self.rect.bottom - 58:
            return                                             # no hay espacio: el panel prioriza lo de arriba
        y = self._titulo(pantalla, "COMPARACIÓN POR TRAMO", y)
        texto(pantalla, self.fuente, "estrategia", (self.rect.x + 14, y), GRIS)
        for x, s in ((self.rect.right - 92, "S/ por paso"), (self.rect.right - 14, "ENS kWh")):
            img = self.fuente.render(s, True, GRIS)
            pantalla.blit(img, img.get_rect(topright=(x, y)))
        y += 17
        for t in self.tramos:
            if y > self.rect.bottom - 16:
                break
            pasos = t["pasos_fin"] - t["pasos_ini"]
            costo = (t["costo_fin"] - t["costo_ini"]) / pasos if pasos else 0.0
            ens = t["ens_fin"] - t["ens_ini"]
            actual = t is self.tramos[-1]
            if actual:                                          # el tramo vigente va resaltado
                pygame.draw.rect(pantalla, (36, 62, 96), (self.rect.x + 10, y - 1, self.rect.width - 20, 18),
                                 border_radius=3)
            texto(pantalla, self.fuente, t["etiqueta"], (self.rect.x + 14, y), BLANCO if actual else GRIS)
            for x, s, col in ((self.rect.right - 92, f"{costo:.2f}", AMARILLO),
                              (self.rect.right - 14, f"{ens:.1f}", ROJO if ens > 1e-6 else VERDE)):
                img = self.fuente.render(s if pasos else "-", True, col)
                pantalla.blit(img, img.get_rect(topright=(x, y)))
            y += 17


def rect_panel(ancho_ventana: int, y: int, alto: int) -> pygame.Rect:
    return pygame.Rect(ancho_ventana - ANCHO_PANEL, y, ANCHO_PANEL, alto)

