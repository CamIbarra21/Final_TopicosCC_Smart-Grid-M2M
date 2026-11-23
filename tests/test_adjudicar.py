"""Pruebas de la función pura `adjudicar` (orden de mérito, parcialidad, first-price y Vickrey)."""
import pytest

from market.contract_net import Propuesta, adjudicar


def P(v, kwh, precio):
    return Propuesta(v, kwh, precio)


def test_first_price_gana_el_mas_barato_y_cobra_su_oferta():
    adj = adjudicar([P("A", 10, 0.40), P("B", 10, 0.30)], 10, 0.60)
    assert [(a.vendedor, a.kwh, a.precio_pago) for a in adj.aceptadas] == [("B", 10, 0.30)]
    assert [p.vendedor for p in adj.rechazadas] == ["A"]


def test_adjudicacion_parcial_por_orden_de_merito():
    adj = adjudicar([P("A", 6, 0.40), P("B", 6, 0.30), P("C", 6, 0.50)], 10, 0.60)
    assert [(a.vendedor, a.kwh) for a in adj.aceptadas] == [("B", 6), ("A", 4)]   # la segunda cubre solo lo que falta
    assert [p.vendedor for p in adj.rechazadas] == ["C"]
    assert adj.kwh_total == pytest.approx(10)


def test_si_la_oferta_no_alcanza_se_acepta_todo_lo_que_hay():
    adj = adjudicar([P("A", 3, 0.2), P("B", 2, 0.3)], 10, 0.6)
    assert adj.kwh_total == pytest.approx(5) and adj.rechazadas == []


def test_oferta_sobre_el_precio_maximo_se_descarta():
    adj = adjudicar([P("A", 10, 0.61), P("B", 10, 0.60)], 10, 0.60)
    assert [a.vendedor for a in adj.aceptadas] == ["B"]
    assert [p.vendedor for p in adj.rechazadas] == ["A"]


def test_ofertas_vacias_o_sin_necesidad():
    assert adjudicar([], 10, 1.0).aceptadas == []
    adj = adjudicar([P("A", 5, 0.2)], 0, 1.0)
    assert adj.aceptadas == [] and len(adj.rechazadas) == 1


def test_empate_de_precio_gana_mayor_cantidad_y_luego_nombre():
    adj = adjudicar([P("B", 5, 0.3), P("A", 5, 0.3), P("C", 8, 0.3)], 8, 1.0)
    assert [a.vendedor for a in adj.aceptadas] == ["C"]
    adj = adjudicar([P("B", 5, 0.3), P("A", 5, 0.3)], 5, 1.0)
    assert [a.vendedor for a in adj.aceptadas] == ["A"]        # desempate determinista por nombre


def test_el_orden_de_llegada_no_importa():
    ofertas = [P("A", 6, 0.4), P("B", 6, 0.3), P("C", 6, 0.5)]
    assert adjudicar(ofertas, 10, 1.0) == adjudicar(list(reversed(ofertas)), 10, 1.0)


def test_vickrey_el_ganador_cobra_el_precio_del_mejor_perdedor():
    adj = adjudicar([P("A", 10, 0.40), P("B", 10, 0.30)], 10, 0.60, "vickrey")
    (a,) = adj.aceptadas
    assert a.vendedor == "B" and a.precio_oferta == 0.30 and a.precio_pago == pytest.approx(0.40)


def test_vickrey_sin_perdedores_se_paga_el_precio_maximo():
    (a,) = adjudicar([P("A", 10, 0.30)], 10, 0.60, "vickrey").aceptadas
    assert a.precio_pago == pytest.approx(0.60)


def test_vickrey_nunca_paga_menos_que_la_oferta_ni_mas_que_el_tope():
    adj = adjudicar([P("A", 5, 0.2), P("B", 5, 0.3), P("C", 5, 0.9)], 8, 0.5, "vickrey")
    for a in adj.aceptadas:
        assert a.precio_oferta <= a.precio_pago <= 0.5 + 1e-12


def test_modo_desconocido():
    with pytest.raises(ValueError):
        adjudicar([], 1, 1, "otro")
