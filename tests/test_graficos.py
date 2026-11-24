"""Pruebas del visor 2D (sin ventana: SDL_VIDEODRIVER=dummy). El render solo lee la simulación."""
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pytest

pygame = pytest.importorskip("pygame")

from core.config import RUTA_DEFAULT, cargar_config  # noqa: E402
from graphics.escena import Vista  # noqa: E402
from graphics.visor import VELOCIDADES, Visor, main  # noqa: E402
from sim.construir import construir_sistema  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ESCENARIO = RUTA_DEFAULT.parent / "escenario_nube_13h.json"


def tecla(visor, key):
    visor.manejar_evento(pygame.event.Event(pygame.KEYDOWN, key=key))


@pytest.fixture
def visor():
    v = Visor(construir_sistema(cargar_config(RUTA_DEFAULT), visual=True))
    yield v
    pygame.quit()


def test_el_visor_exige_un_sistema_visual():
    with pytest.raises(ValueError, match="visual=True"):
        Visor(construir_sistema(cargar_config(RUTA_DEFAULT)))


def test_corre_fotogramas_y_avanza_el_reloj(visor):
    n = visor.ejecutar(max_frames=30, dt_fijo=1 / 30)
    assert n == 30
    assert 3 <= visor.sistema.plataforma.reloj.n_subticks <= 4          # 30 fotogramas a 1/30 s = 1 s real = 1 paso


def test_velocidad_multiplica_el_ritmo(visor):
    visor.avanzar(1.0)                                  # x1: 1 paso = 4 sub-ticks por segundo
    assert visor.sistema.plataforma.reloj.n_subticks == 4
    tecla(visor, pygame.K_UP)                           # x2
    visor.avanzar(1.0)
    assert visor.sistema.plataforma.reloj.n_subticks == 4 + 8


def test_la_velocidad_se_mantiene_dentro_de_los_limites(visor):
    for _ in range(20):
        tecla(visor, pygame.K_UP)
    assert visor.velocidad == VELOCIDADES[-1]
    for _ in range(20):
        tecla(visor, pygame.K_DOWN)
    assert visor.velocidad == VELOCIDADES[0]


def test_pausa_detiene_el_reloj_y_espacio_alterna(visor):
    tecla(visor, pygame.K_SPACE)
    assert visor.pausado
    assert visor.avanzar(5.0) == 0 and visor.sistema.plataforma.reloj.n_subticks == 0
    tecla(visor, pygame.K_SPACE)
    assert not visor.pausado and visor.avanzar(1.0) == 4


def test_flecha_derecha_avanza_exactamente_un_subtick_solo_en_pausa(visor):
    tecla(visor, pygame.K_RIGHT)                        # sin pausa: no hace nada
    assert visor.sistema.plataforma.reloj.n_subticks == 0
    tecla(visor, pygame.K_SPACE)
    tecla(visor, pygame.K_s)
    assert visor.sistema.plataforma.reloj.n_subticks == 1


def test_no_se_dan_mas_subticks_por_fotograma_que_el_maximo(visor):
    for _ in range(10):
        tecla(visor, pygame.K_UP)
    assert visor.avanzar(100.0) == 64


def test_teclas_de_salida_y_rayos(visor):
    tecla(visor, pygame.K_b)
    assert not visor.mostrar_rayos
    tecla(visor, pygame.K_ESCAPE)
    assert visor.salir


def test_dibuja_mapa_hud_y_rayos_sin_errores_en_un_dia_completo(visor):
    for _ in range(96):
        visor.avanzar(1.0)
        visor.dibujar()
    assert visor._acumulados.pasos_liquidados == 96


def test_el_render_no_cambia_la_simulacion():
    """Dos episodios iguales: uno dibujado cada sub-tick y otro sin visor deben dar las mismas métricas."""
    cfg = cargar_config(ESCENARIO)
    a = construir_sistema(cfg, visual=True)
    v = Visor(a)
    for _ in range(96 * 4):
        a.plataforma.step()
        v.dibujar()
    pygame.quit()
    b = construir_sistema(cfg, visual=True)
    b.run_pasos(96)
    assert a.resumen() == b.resumen()


def test_la_vista_deja_todos_los_nodos_dentro_de_la_ventana(visor):
    pts = [n.pos for n in visor.sistema.entorno.red.nodos.values()]
    for p in pts:
        x, y = visor.vista.a_pantalla(p)
        assert visor.rect_mapa.collidepoint(x, y)


def test_vista_conserva_proporciones():
    v = Vista([(0, 0), (100, 0), (0, 50)], pygame.Rect(0, 0, 400, 400), margen=0)
    assert v.a_pantalla((100, 0))[0] - v.a_pantalla((0, 0))[0] == 400
    assert v.a_pantalla((0, 50))[1] - v.a_pantalla((0, 0))[1] == 200


def test_cli_dummy_guarda_una_captura_png(tmp_path):
    png = tmp_path / "f.png"
    main(["--dummy", "--saltar-pasos", "54", "--max-frames", "3", "--captura", str(png),
          "--config", str(ESCENARIO)])
    assert png.exists() and png.stat().st_size > 5000


def test_solo_graphics_importa_pygame():
    codigo = ("import sys, core.plataforma, env.entorno, market.contract_net, agents.generador, policies.reactiva, "
              "sim.episodio\nsys.exit(1 if 'pygame' in sys.modules else 0)")
    assert subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ).returncode == 0
