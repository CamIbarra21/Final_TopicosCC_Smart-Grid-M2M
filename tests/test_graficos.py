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
from graphics.escena import Vista, clave_mensaje  # noqa: E402
from graphics.visor import SEGUNDOS_POR_PASO_DEFECTO, VELOCIDADES, Visor, leer_segundos_por_paso, main  # noqa: E402
from sim.construir import construir_sistema  # noqa: E402
from sim.simulacion import Simulacion  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
ESCENARIO = RUTA_DEFAULT.parent / "escenario_nube_13h.json"


def tecla(visor, key):
    visor.manejar_evento(pygame.event.Event(pygame.KEYDOWN, key=key))


@pytest.fixture
def visor():
    v = Visor(Simulacion())
    yield v
    pygame.quit()


def test_corre_fotogramas_y_avanza_el_reloj(visor):
    n = visor.ejecutar(max_frames=60, dt_fijo=1 / 30)       # 2 s reales a x1 = un paso de 15 min
    assert n == 60
    assert 3 <= visor.sim.sistema.plataforma.reloj.n_subticks <= 4


def test_por_defecto_un_paso_de_15_min_dura_2_segundos_reales(visor):
    assert visor.segundos_por_paso == 2.0 == SEGUNDOS_POR_PASO_DEFECTO
    visor.avanzar(1.0)                                  # 1 s real = medio paso = 2 sub-ticks
    assert visor.sim.sistema.plataforma.reloj.n_subticks == 2
    visor.avanzar(1.0)
    assert visor.sim.sistema.plataforma.reloj.paso == 1     # a los 2 s se completa un paso


def test_velocidad_multiplica_el_ritmo(visor):
    visor.avanzar(2.0)                                  # x1: 4 sub-ticks en 2 s
    assert visor.sim.sistema.plataforma.reloj.n_subticks == 4
    tecla(visor, pygame.K_UP)                           # x2
    visor.avanzar(2.0)
    assert visor.sim.sistema.plataforma.reloj.n_subticks == 4 + 8
    tecla(visor, pygame.K_DOWN)
    tecla(visor, pygame.K_DOWN)                         # x0,5: mas lento
    visor.avanzar(2.0)
    assert visor.sim.sistema.plataforma.reloj.n_subticks == 12 + 2


def test_segundos_por_paso_se_puede_cambiar_por_argumento_y_por_config():
    cfg = cargar_config(RUTA_DEFAULT)
    assert leer_segundos_por_paso(cfg) == 2.0
    assert leer_segundos_por_paso(cfg, 0.5) == 0.5      # el argumento manda
    cfg2 = cfg.__class__(semilla=cfg.semilla, tiempo=cfg.tiempo, extra={**cfg.extra, "visual": {"segundos_por_paso": 5}})
    assert leer_segundos_por_paso(cfg2) == 5.0
    sin_seccion = cfg.__class__(semilla=cfg.semilla, tiempo=cfg.tiempo,
                                extra={k: v for k, v in cfg.extra.items() if k != "visual"})
    assert leer_segundos_por_paso(sin_seccion) == SEGUNDOS_POR_PASO_DEFECTO
    for malo in (0, -1, 500, "2", True):
        with pytest.raises(ValueError, match="segundos_por_paso"):
            leer_segundos_por_paso(cfg, malo)


def test_visor_con_ritmo_propio_cuenta_mas_rapido():
    v = Visor(Simulacion(), segundos_por_paso=0.5)
    v.avanzar(0.5)
    assert v.sim.sistema.plataforma.reloj.paso == 1
    pygame.quit()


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
    assert visor.avanzar(5.0) == 0 and visor.sim.sistema.plataforma.reloj.n_subticks == 0
    tecla(visor, pygame.K_SPACE)
    assert not visor.pausado and visor.avanzar(2.0) == 4


def test_flecha_derecha_avanza_exactamente_un_subtick_solo_en_pausa(visor):
    tecla(visor, pygame.K_RIGHT)                        # sin pausa: no hace nada
    assert visor.sim.sistema.plataforma.reloj.n_subticks == 0
    tecla(visor, pygame.K_SPACE)
    tecla(visor, pygame.K_s)
    assert visor.sim.sistema.plataforma.reloj.n_subticks == 1


def test_no_se_dan_mas_subticks_por_fotograma_que_el_maximo(visor):
    for _ in range(10):
        tecla(visor, pygame.K_UP)
    assert visor.avanzar(100.0) == 64


def test_teclas_de_salida_y_rayos(visor):
    assert visor.modo_mensajes == "subasta" and visor.mostrar_rayos
    tecla(visor, pygame.K_b)
    assert visor.modo_mensajes == "todos" and visor.mostrar_rayos
    tecla(visor, pygame.K_b)
    assert visor.modo_mensajes == "ninguno" and not visor.mostrar_rayos
    tecla(visor, pygame.K_b)
    assert visor.modo_mensajes == "subasta"
    tecla(visor, pygame.K_ESCAPE)
    assert visor.salir


def test_dibuja_mapa_hud_y_rayos_sin_errores_en_un_dia_completo(visor):
    for _ in range(96):
        visor.avanzar(2.0)
        visor.dibujar()
    assert visor.ultima["acumulados"]["pasos_liquidados"] == 96


def test_el_render_no_cambia_la_simulacion():
    """Dos episodios iguales: uno dibujado cada sub-tick y otro sin visor deben dar las mismas métricas."""
    cfg = cargar_config(ESCENARIO)
    a = Simulacion(cfg)
    v = Visor(a)
    for _ in range(96 * 4):
        a.avanzar_subtick()
        v.dibujar()
    pygame.quit()
    b = construir_sistema(cfg, visual=True)
    b.run_pasos(96)
    assert a.sistema.resumen() == b.resumen()


def test_la_vista_deja_todos_los_nodos_dentro_de_la_ventana(visor):
    visor.dibujar()
    pts = [n.pos for n in visor.sim.sistema.entorno.red.nodos.values()]
    for p in pts:
        x, y = visor.vista(visor.ultima).a_pantalla(p)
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


# --- inspección con el ratón ---------------------------------------------------------------------------------
def visor_con_bolitas(semilla_pasos=54):
    s = Simulacion(cargar_config(ESCENARIO))
    s.avanzar_pasos(semilla_pasos)
    s.avanzar_subtick()                                # sub-tick 0: los compradores acaban de enviar sus CFP
    s.avanzar_subtick()                                # sub-tick 1: los CFP viajan; llegan las ofertas
    v = Visor(s, ancho=1280, alto=820)
    v.dibujar()
    assert v._puntos, "debería haber bolitas en vuelo"
    return v


def clic(visor, pos):
    visor.manejar_evento(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))


def test_el_boton_alterna_la_pausa_como_la_tecla_espacio(visor):
    clic(visor, visor.rect_boton.center)
    assert visor.pausado
    clic(visor, visor.rect_boton.center)
    assert not visor.pausado


def test_clic_en_una_bolita_pausa_y_fija_su_informacion():
    v = visor_con_bolitas()
    (pos, rayo) = v._puntos[0]
    clic(v, pos)
    assert v.pausado and v.fijado is not None and v.fijado[2] == clave_mensaje(rayo)
    assert v.fijado[0][0].startswith(rayo["tipo"])
    v.dibujar()                                        # dibuja el cuadro fijado sin errores
    pygame.quit()


def test_clic_en_un_espacio_vacio_cierra_el_cuadro_fijado():
    v = visor_con_bolitas()
    clic(v, v._puntos[0][0])
    assert v.fijado is not None
    clic(v, (5, 5))                                    # esquina sin nada
    assert v.fijado is None
    pygame.quit()


def test_pasar_el_raton_sobre_una_bolita_la_detecta_y_fuera_no():
    v = visor_con_bolitas()
    pos = v._puntos[0][0]
    assert v.bolita_en((pos[0] + 3, pos[1] + 2)) is not None
    assert v.bolita_en((pos[0] + 60, pos[1] + 60)) is None or v.bolita_en((pos[0] + 60, pos[1] + 60))[0] != pos
    v.manejar_evento(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(0, 0, 0)))
    v.dibujar()                                        # con tooltip de hover, sin errores
    assert v.fijado is None and not v.pausado          # el hover no pausa ni fija
    pygame.quit()


def test_el_modo_subasta_oculta_consultas_y_rechazos():
    v = visor_con_bolitas()
    assert {m["tipo"] for _, m in v._puntos} <= {"CFP", "PROPOSE", "ACCEPT_PROPOSAL", "FAILURE"}
    tecla(v, pygame.K_b)                               # todos
    v.dibujar()
    assert len(v._puntos) >= 1
    tecla(v, pygame.K_b)                               # ocultos
    v.dibujar()
    assert v._puntos == []
    pygame.quit()


def test_los_rayos_guardan_la_carga_util_del_mensaje():
    v = visor_con_bolitas()
    cfp = [m for _, m in v._puntos if m["tipo"] == "CFP"]
    assert cfp and "kwh" in cfp[0]["datos"] and "precio_max" in cfp[0]["datos"] and cfp[0]["conversacion"]
    pygame.quit()


# --- teclas de la demo (comandos de la fachada) --------------------------------------------------------------
def test_teclas_de_estrategia_y_eventos_llaman_a_la_fachada(visor):
    tecla(visor, pygame.K_3)
    assert (visor.sim.politica_bateria, visor.sim.politica_flota) == ("E2", "E3")
    tecla(visor, pygame.K_d)
    assert visor.sim.gamma != 0.99
    for k in (pygame.K_n, pygame.K_t, pygame.K_f, pygame.K_o):
        tecla(visor, k)
    tipos = {e["tipo"] for e in visor.sim.instantanea()["entorno"]["eventos_activos"]}
    assert {"nube", "pico_trafico", "falla_generador", "ruido_sensores"} <= tipos
    tecla(visor, pygame.K_g)
    tecla(visor, pygame.K_v)
    visor.avanzar(2.0)
    visor.dibujar()                                    # la vista se recalcula con el nodo nuevo
    assert visor.ultima["red"]["version"] == 1
    tecla(visor, pygame.K_r)
    assert visor.sim.sistema.plataforma.reloj.n_subticks == 0


def test_un_comando_invalido_no_rompe_el_visor(visor):
    for _ in range(10):                                # mas fallas que generadores: se informa en la consola
        tecla(visor, pygame.K_f)
    visor.dibujar()
    assert any("No se pudo" in l["texto"] for l in visor.ultima["log"])


# --- inspección de nodos y tablero de la subasta -------------------------------------------------------------
def test_todos_los_nodos_tienen_descripcion_con_e2_y_e3():
    from graphics.inspector import describir_nodo
    s = Simulacion(cargar_config(ESCENARIO), politica_bateria="E2", politica_flota="E3")
    s.avanzar_pasos(54)
    snap = s.instantanea()
    nombres = [n["nombre"] for n in snap["red"]["nodos"]] + [a["nombre"] for a in snap["agentes"]]
    for n in nombres:
        lineas = describir_nodo(n, snap)
        assert lineas and all(isinstance(t, str) for t, _ in lineas)
    bat = describir_nodo("Bat_1", snap)
    assert any("Q(s,a)" in t for t, _ in bat)          # con E2 se ve por qué el MDP eligió esa acción


def test_clic_en_un_comprador_muestra_su_subasta_y_clic_vacio_la_cierra():
    v = visor_con_bolitas()
    clic(v, v._posiciones["Ciudad"])
    assert v.subasta_fijada == "Ciudad" and v.fijado is None
    v.manejar_evento(pygame.event.Event(pygame.MOUSEMOTION, pos=v._posiciones["Bat_1"], rel=(0, 0), buttons=(0, 0, 0)))
    v.dibujar()                                        # tablero + tooltip del nodo, sin errores
    clic(v, (5, 5))
    assert v.subasta_fijada is None
    pygame.quit()


def test_clic_en_un_vendedor_no_abre_tablero():
    v = visor_con_bolitas()
    clic(v, v._posiciones["Gen_Solar_1"])
    assert v.subasta_fijada is None
    pygame.quit()
