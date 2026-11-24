"""HUD superior (hora, precio, clima, balance, apagones) y consola inferior. Solo lectura."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Sequence, Tuple

import pygame

from graphics.escena import AMARILLO, AZUL, BLANCO, CELESTE, GRIS, ROJO, VERDE, texto

COLOR_NIVEL = {"valle": VERDE, "normal": BLANCO, "pico": ROJO}


@dataclass
class Acumulados:
    """Totales del episodio que muestra el HUD; el visor los actualiza incrementalmente."""

    pasos_liquidados: int = 0
    ens_kwh: float = 0.0
    curtailment_kwh: float = 0.0
    costo_neto: float = 0.0
    ve_perdidos: float = 0.0

    def actualizar(self, registro: Sequence[Dict[str, Any]]) -> None:
        for fila in registro[self.pasos_liquidados:]:
            self.ens_kwh += fila["ens_kwh"]
            self.curtailment_kwh += fila["curtailment_kwh"]
            self.costo_neto += fila["costo_importacion"] - fila["ingreso_exportacion"]
        self.pasos_liquidados = len(registro)


def dibujar_hud(pantalla: pygame.Surface, fuente: pygame.font.Font, fuente_grande: pygame.font.Font,
                rect: pygame.Rect, reloj: Any, estado: Any, ultima: Dict[str, Any], acum: Acumulados,
                velocidad: float, pausado: bool, segundos_por_paso: float, politica: str = "E1 reactiva") -> None:
    pygame.draw.rect(pantalla, (24, 30, 42), rect)
    pygame.draw.line(pantalla, GRIS, rect.bottomleft, rect.bottomright, 1)
    x, y = rect.x + 14, rect.y + 8

    # Columna 1: reloj y política
    texto(pantalla, fuente_grande, f"Día {reloj.dia + 1}  {reloj.hora_str()}", (x, y), BLANCO)
    texto(pantalla, fuente, f"paso {reloj.paso}   política: {politica}", (x, y + 28), GRIS)
    estado_vel = "PAUSA" if pausado else f"x{velocidad:g}"
    minutos = reloj.cfg.minutos_por_paso
    texto(pantalla, fuente, f"velocidad {estado_vel}   ({minutos} min cada {segundos_por_paso:.2g} s)", (x, y + 46),
          AMARILLO if pausado else CELESTE)

    # Columna 2: tarifa y clima
    t = estado.tarifa
    x2 = x + 245
    texto(pantalla, fuente, f"Tarifa {t.nivel.upper()}  S/ {t.precio_compra:.2f}/kWh",
          (x2, y), COLOR_NIVEL.get(t.nivel, BLANCO))
    texto(pantalla, fuente, f"venta a red S/ {t.precio_venta:.2f}", (x2, y + 18), GRIS)
    texto(pantalla, fuente, f"irradiancia {estado.irradiancia_wm2:.0f} W/m²   viento {estado.viento_ms:.1f} m/s",
          (x2, y + 36), BLANCO)
    texto(pantalla, fuente, f"cielo {estado.nubosidad}   nubes {len(estado.nubes)}   fallas {len(estado.generadores_en_falla)}",
          (x2, y + 54), BLANCO)

    # Columna 3: balance del último paso
    x3 = x2 + 335
    if ultima:
        texto(pantalla, fuente, f"último paso (kWh): gen {ultima['generacion_kwh']:.0f}  cons {ultima['consumo_kwh']:.0f}",
              (x3, y), BLANCO)
        texto(pantalla, fuente, f"importa {ultima['importacion_kwh']:.0f}   exporta {ultima['exportacion_kwh']:.0f}",
              (x3, y + 18), BLANCO)
    texto(pantalla, fuente, f"costo neto de red S/ {acum.costo_neto:.0f}", (x3, y + 36), AMARILLO)
    texto(pantalla, fuente, f"recorte acumulado {acum.curtailment_kwh:.0f} kWh", (x3, y + 54), GRIS)

    # Columna 4: apagones
    x4 = x3 + 295
    hay_apagon = bool(ultima) and ultima["ens_kwh"] > 1e-9
    if hay_apagon:
        pygame.draw.rect(pantalla, (120, 20, 20), pygame.Rect(x4 - 8, y - 4, 150, 28))
        texto(pantalla, fuente_grande, "APAGÓN", (x4, y), (255, 220, 220))
    else:
        texto(pantalla, fuente_grande, "red estable", (x4, y), VERDE)
    texto(pantalla, fuente, f"energía no servida {acum.ens_kwh:.1f} kWh", (x4, y + 36), ROJO if acum.ens_kwh > 0 else GRIS)


def dibujar_consola(pantalla: pygame.Surface, fuente: pygame.font.Font, rect: pygame.Rect,
                    lineas: Sequence[Tuple[str, str, Tuple[int, int, int]]], ayuda: str) -> None:
    pygame.draw.rect(pantalla, (20, 24, 34), rect)
    pygame.draw.line(pantalla, GRIS, rect.topleft, rect.topright, 1)
    n = max(1, (rect.height - 24) // 16)
    y = rect.y + 4
    for hora, msg, color in list(lineas)[-n:]:
        texto(pantalla, fuente, f"{hora}  {msg}", (rect.x + 12, y), color)
        y += 16
    texto(pantalla, fuente, ayuda, (rect.x + 12, rect.bottom - 18), GRIS)


def dibujar_boton(pantalla: pygame.Surface, fuente: pygame.font.Font, rect: pygame.Rect, pausado: bool,
                  encima: bool) -> None:
    """Botón Pausa / Seguir (equivale a la tecla Espacio)."""
    base = (150, 120, 30) if pausado else (40, 90, 140)
    pygame.draw.rect(pantalla, tuple(min(255, c + 25) for c in base) if encima else base, rect, border_radius=5)
    pygame.draw.rect(pantalla, BLANCO, rect, 1, border_radius=5)
    texto(pantalla, fuente, "SEGUIR  >" if pausado else "PAUSA  ||", rect.center, BLANCO, centrado=True)


def dibujar_tooltip(pantalla: pygame.Surface, fuente: pygame.font.Font, lineas: Sequence[str],
                    pos: Tuple[int, int], fijo: bool = False) -> None:
    """Cuadro con la información de la bolita; queda dentro de la ventana. `fijo` = anclado con un clic."""
    if not lineas:
        return
    imgs = [fuente.render(l, True, BLANCO if i else AMARILLO) for i, l in enumerate(lineas)]
    ancho = max(i.get_width() for i in imgs) + 20
    alto = 16 * len(imgs) + 14
    sw, sh = pantalla.get_size()
    x = min(pos[0] + 16, sw - ancho - 4)
    y = min(pos[1] + 16, sh - alto - 4)
    caja = pygame.Rect(max(4, x), max(4, y), ancho, alto)
    pygame.draw.rect(pantalla, (10, 14, 22), caja, border_radius=6)
    pygame.draw.rect(pantalla, AMARILLO if fijo else GRIS, caja, 2 if fijo else 1, border_radius=6)
    for i, img in enumerate(imgs):
        pantalla.blit(img, (caja.x + 10, caja.y + 7 + 16 * i))
    if fijo:
        texto(pantalla, fuente, "(clic en un espacio vacío para cerrar)", (caja.x + 10, caja.bottom + 3), GRIS)
