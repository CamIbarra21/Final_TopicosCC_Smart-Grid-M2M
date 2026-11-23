"""Pruebas del DFService: registro por servicio, baja en caliente y aislamiento entre plataformas."""
from core.behaviours import BaseAgent
from core.plataforma import AgentPlatform


class Vendedor(BaseAgent):
    def setup(self):
        self.registrar_en_df("venta_energia")


def test_busqueda_por_servicio_ordenada(plataforma):
    for n in ("Gen_2", "Gen_1", "Bat_1"):
        plataforma.register_agent(Vendedor(n))
    assert [a.local_name for a in plataforma.df.search("venta_energia")] == ["Bat_1", "Gen_1", "Gen_2"]
    assert plataforma.df.search("inexistente") == []


def test_baja_en_caliente_sale_del_df(plataforma):
    g1, g2 = Vendedor("Gen_1"), Vendedor("Gen_2")
    plataforma.register_agent(g1)
    plataforma.register_agent(g2)
    g1.do_delete()
    assert [a.local_name for a in plataforma.df.search("venta_energia")] == ["Gen_2"]
    assert "Gen_1" not in plataforma.agents


def test_alta_en_caliente_es_descubierta(plataforma):
    plataforma.register_agent(Vendedor("Gen_1"))
    plataforma.run_pasos(1)
    plataforma.register_agent(Vendedor("Gen_nuevo"))  # apertura: entra con la simulación andando
    assert "Gen_nuevo" in [a.local_name for a in plataforma.df.search("venta_energia")]


def test_plataformas_independientes():
    p1, p2 = AgentPlatform(), AgentPlatform()
    p1.register_agent(Vendedor("Gen_1"))
    assert p1.df.search("venta_energia") != []
    assert p2.df.search("venta_energia") == []
    p2.register_agent(Vendedor("Gen_1"))  # mismo nombre en otra plataforma: sin conflicto
