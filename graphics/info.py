"""Compatibilidad: la descripción de mensajes vive en `sim.mensajes` (sin PyGame) para que la use cualquier frontend."""
from sim.mensajes import COLOR_INFORM, EXPLICACION, color_de, describir_rayo  # noqa: F401
