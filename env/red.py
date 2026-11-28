"""
Topología de la microrred y despacho con capacidades de línea.

La red es un ÁRBOL cuya raíz es la red externa (nodo "slack": absorbe o aporta lo que falte).
Por qué un árbol: en una red radial el flujo por cada línea es exactamente la suma neta de las
inyecciones del subárbol que cuelga de ella, sin resolver flujos de potencia ni usar librerías
nuevas. Es una simplificación declarada (una malla requeriría flujo DC); se discute en el paper.

Convención de signos de las inyecciones (kW): positivo = el nodo aporta energía (generador,
batería descargando), negativo = consume (demanda de ciudad, estación, batería cargando).

Riesgo "apagón local": si el subárbol necesita importar más que la capacidad de su línea, la
demanda excedente NO SE SIRVE (energía no servida, ENS). Si exporta más que la capacidad,
los generadores deben recortar producción (curtailment = energía renovable desperdiciada).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from env._cfg import numero, validar_claves

TIPOS_NODO = ("externa", "barra", "generador", "bateria", "estacion", "ciudad")
EPS = 1e-9


@dataclass(frozen=True)
class NodoRed:
    nombre: str
    tipo: str
    pos: Tuple[float, float]   # posición en el mapa (la usa la visualización y la sombra de nubes)


@dataclass(frozen=True)
class LineaRed:
    hijo: str            # la línea se identifica por el nodo más alejado de la raíz
    padre: str
    capacidad_kw: float


@dataclass
class ResultadoRed:
    flujos_kw: Dict[str, float]            # por línea (clave = hijo); positivo = hacia la raíz
    saturadas: List[str]                   # líneas que tuvieron que limitarse
    no_servida_kw: Dict[str, float]        # ENS por nodo consumidor (>= 0)
    curtailment_kw: Dict[str, float]       # recorte por nodo generador (>= 0)
    importacion_kw: float                  # lo que la microrred toma de la red externa
    exportacion_kw: float                  # lo que inyecta a la red externa

    @property
    def total_no_servida_kw(self) -> float:
        return sum(self.no_servida_kw.values())

    @property
    def total_curtailment_kw(self) -> float:
        return sum(self.curtailment_kw.values())


@dataclass(frozen=True)
class ConfigRed:
    nodos: Tuple[NodoRed, ...]
    lineas: Tuple[Tuple[str, str, float], ...]       # (a, b, capacidad_kw) sin orientar
    carga_base_kw: Dict[str, Tuple[float, ...]]      # nodo ciudad -> 24 valores kW (uno por hora)

    @classmethod
    def desde_dict(cls, d: Dict[str, Any]) -> "ConfigRed":
        validar_claves(d, ["nodos", "lineas", "carga_base_kw"], [], "red")
        nodos = []
        for n in d["nodos"]:
            validar_claves(n, ["nombre", "tipo", "pos"], [], "red.nodos")
            if n["tipo"] not in TIPOS_NODO:
                raise ValueError(f"[red] tipo de nodo desconocido {n['tipo']!r}; válidos: {TIPOS_NODO}")
            pos = n["pos"]
            if not isinstance(pos, (list, tuple)) or len(pos) != 2:
                raise ValueError(f"[red] 'pos' del nodo {n['nombre']!r} debe ser [x, y]")
            nodos.append(NodoRed(str(n["nombre"]), n["tipo"],
                                 (numero(pos[0], "pos.x"), numero(pos[1], "pos.y"))))
        lineas = []
        for ln in d["lineas"]:
            validar_claves(ln, ["a", "b", "capacidad_kw"], [], "red.lineas")
            lineas.append((str(ln["a"]), str(ln["b"]),
                           numero(ln["capacidad_kw"], "capacidad_kw", minimo=0.0, estricto=True)))
        carga = {}
        for nodo, perfil in d["carga_base_kw"].items():
            if not isinstance(perfil, list) or len(perfil) != 24:
                raise ValueError(f"[red.carga_base_kw] {nodo!r} necesita 24 valores (uno por hora)")
            carga[str(nodo)] = tuple(numero(v, "carga_base_kw", minimo=0.0) for v in perfil)
        return cls(tuple(nodos), tuple(lineas), carga)


class Red:
    def __init__(self, cfg: ConfigRed) -> None:
        self.cfg = cfg
        self.nodos: Dict[str, NodoRed] = {}
        for n in cfg.nodos:
            if n.nombre in self.nodos:
                raise ValueError(f"[red] nombre de nodo duplicado: {n.nombre!r}")
            self.nodos[n.nombre] = n
        raices = [n.nombre for n in cfg.nodos if n.tipo == "externa"]
        if len(raices) != 1:
            raise ValueError(f"[red] debe haber exactamente un nodo 'externa' (hay {len(raices)})")
        self.raiz = raices[0]
        self._construir_arbol()
        for nodo in cfg.carga_base_kw:
            if nodo not in self.nodos or self.nodos[nodo].tipo != "ciudad":
                raise ValueError(f"[red.carga_base_kw] {nodo!r} no es un nodo de tipo 'ciudad'")

    def _construir_arbol(self) -> None:
        """Orienta las líneas hacia la raíz y valida que el grafo sea un árbol conexo."""
        if len(self.cfg.lineas) != len(self.nodos) - 1:
            raise ValueError("[red] un árbol de N nodos necesita N-1 líneas (hay ciclos o nodos sueltos)")
        vecinos: Dict[str, List[Tuple[str, float]]] = {n: [] for n in self.nodos}
        for a, b, cap in self.cfg.lineas:
            for x in (a, b):
                if x not in self.nodos:
                    raise ValueError(f"[red] la línea referencia un nodo inexistente: {x!r}")
            if a == b:
                raise ValueError(f"[red] línea de un nodo consigo mismo: {a!r}")
            vecinos[a].append((b, cap))
            vecinos[b].append((a, cap))
        self.padre: Dict[str, str] = {}
        self.lineas: Dict[str, LineaRed] = {}
        self.hijos: Dict[str, List[str]] = {n: [] for n in self.nodos}
        visitados = {self.raiz}
        orden = [self.raiz]
        for actual in orden:  # BFS desde la raíz
            for vecino, cap in sorted(vecinos[actual]):
                if vecino in visitados:
                    continue
                visitados.add(vecino)
                self.padre[vecino] = actual
                self.hijos[actual].append(vecino)
                self.lineas[vecino] = LineaRed(vecino, actual, cap)
                orden.append(vecino)
        if len(visitados) != len(self.nodos):
            raise ValueError("[red] la red no es conexa: hay nodos sin camino a la red externa")
        # Postorden: hijos antes que padres (se procesan las hojas primero)
        self._postorden = [n for n in reversed(orden) if n != self.raiz]
        self._subarbol: Dict[str, List[str]] = {}
        for n in self._postorden:
            self._subarbol[n] = [n] + [x for h in self.hijos[n] for x in self._subarbol[h]]

    def agregar_nodo(self, nombre: str, tipo: str, pos: Tuple[float, float], conectar_a: str,
                     capacidad_kw: float) -> None:
        """Agrega un nodo hoja colgado de `conectar_a` (apertura: un generador nuevo entra a la microrred en caliente).
        Sigue siendo un árbol, así que el despacho no cambia de método."""
        if nombre in self.nodos:
            raise ValueError(f"[red] ya existe un nodo {nombre!r}")
        if tipo not in TIPOS_NODO or tipo == "externa":
            raise ValueError(f"[red] tipo de nodo inválido para agregar: {tipo!r}")
        if conectar_a not in self.nodos:
            raise ValueError(f"[red] no existe el nodo {conectar_a!r} al que conectar")
        cap = numero(capacidad_kw, "capacidad_kw", minimo=0.0, estricto=True)
        nodo = NodoRed(str(nombre), tipo, (float(pos[0]), float(pos[1])))
        self.cfg = replace(self.cfg, nodos=self.cfg.nodos + (nodo,), lineas=self.cfg.lineas + ((conectar_a, nombre, cap),))
        self.nodos[nombre] = nodo
        self._construir_arbol()

    # --- demanda base de ciudad ---------------------------------------------------------
    def carga_base_kw(self, nodo: str, hora: float) -> float:
        """Carga base (kW) del nodo ciudad a una hora decimal; interpola entre horas, con período 24."""
        perfil = self.cfg.carga_base_kw.get(nodo)
        if perfil is None:
            raise KeyError(f"{nodo!r} no tiene perfil de carga base")
        return float(np.interp(hora % 24.0, np.arange(24), perfil, period=24.0))

    # --- despacho ---------------------------------------------------------------------
    def despachar(self, inyecciones_kw: Dict[str, float]) -> ResultadoRed:
        """Reparte el flujo respetando las capacidades de línea.

        Recorre el árbol de las hojas a la raíz. Para cada línea calcula el flujo neto N del
        subárbol (suma de sus inyecciones ya ajustadas); si |N| supera la capacidad:
          * N > C (exporta de más): se recorta a los generadores del subárbol, proporcional a su aporte;
          * N < -C (importa de más): queda sin servir demanda del subárbol, proporcional a su consumo.
        """
        for n in inyecciones_kw:
            if n not in self.nodos or n == self.raiz:
                raise ValueError(f"inyección para un nodo inválido: {n!r}")
        original = {n: 0.0 for n in self.nodos}
        original.update({n: float(v) for n, v in inyecciones_kw.items()})
        p = dict(original)
        flujos: Dict[str, float] = {}
        saturadas: List[str] = []
        for v in self._postorden:
            sub = self._subarbol[v]
            neto = sum(p[n] for n in sub)
            cap = self.lineas[v].capacidad_kw
            if neto > cap + EPS:
                exceso = neto - cap
                gens = [n for n in sub if p[n] > 0]
                total = sum(p[n] for n in gens)
                for n in gens:
                    p[n] -= exceso * p[n] / total
                neto = cap
                saturadas.append(v)
            elif neto < -cap - EPS:
                falta = -neto - cap
                dem = [n for n in sub if p[n] < 0]
                total = -sum(p[n] for n in dem)
                for n in dem:
                    p[n] += falta * (-p[n]) / total
                neto = -cap
                saturadas.append(v)
            flujos[v] = neto
        flujo_raiz = sum(flujos[h] for h in self.hijos[self.raiz])  # >0: la microrred exporta
        return ResultadoRed(
            flujos_kw=flujos,
            saturadas=saturadas,
            no_servida_kw={n: p[n] - original[n] for n in self.nodos if original[n] < 0 and p[n] - original[n] > EPS},
            curtailment_kw={n: original[n] - p[n] for n in self.nodos if original[n] > 0 and original[n] - p[n] > EPS},
            importacion_kw=max(0.0, -flujo_raiz),
            exportacion_kw=max(0.0, flujo_raiz),
        )
