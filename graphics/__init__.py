"""
Visualización 2D con PyGame. Es el ÚNICO paquete que importa pygame: la simulación (core, env, market,
agents, policies, sim) corre sin él. El render solo LEE el estado (`estado_publico()`, `entorno.estado()`,
rayos de radio y registros de liquidación); nunca modifica la simulación.
"""
