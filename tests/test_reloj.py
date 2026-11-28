"""Pruebas del reloj: 96 pasos por día, 4 sub-ticks por paso."""
from core.config import ConfigTiempo
from core.reloj import RelojSim


def avanzar(r, n):
    for _ in range(n):
        r.avanzar()


def test_un_paso_son_cuatro_subticks():
    r = RelojSim(ConfigTiempo())
    assert (r.paso, r.subtick, r.es_inicio_de_paso) == (0, 0, True)
    avanzar(r, 3)
    assert (r.paso, r.subtick, r.es_inicio_de_paso) == (0, 3, False)
    r.avanzar()
    assert (r.paso, r.subtick) == (1, 0)


def test_un_dia_son_96_pasos_y_da_la_vuelta():
    r = RelojSim(ConfigTiempo())
    avanzar(r, 96 * 4 - 1)
    assert (r.dia, r.franja, r.hora_str()) == (0, 95, "23:45")
    r.avanzar()
    assert (r.dia, r.franja, r.hora_str(), r.paso) == (1, 0, "00:00", 96)


def test_hora_decimal_y_tiempo_de_plataforma():
    r = RelojSim(ConfigTiempo())
    avanzar(r, 4 * 34)  # 34 pasos * 15 min = 8 h 30 min
    assert r.hora == 8.5 and r.hora_str() == "08:30"
    assert r.t == 34.0  # 1 paso = 1,0 s de plataforma
