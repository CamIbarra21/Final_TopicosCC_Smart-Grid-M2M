"""
Fachada de la simulación para cualquier FRONTEND (visor PyGame, otra interfaz, notebook). Es el único punto de contacto:

    from sim.simulacion import Simulacion

    sim = Simulacion(politica_bateria="E2", politica_flota="E3")
    while corriendo:
        sim.avanzar_subtick()                 # o avanzar_paso() / avanzar_pasos(n)
        estado = sim.instantanea()            # dict serializable a JSON: todo lo que se dibuja
        dibujar(estado)
        if tecla == "N":
            sim.provocar_nube()               # comandos de la demo

Reglas que garantiza:
- **Leer no cambia nada:** `instantanea()` es de solo lectura (hay un test que lo comprueba).
- **Los comandos actúan como un operador externo**, no como un agente: cambian el entorno (eventos), la política que usan
  los agentes o agregan participantes. Ningún agente lee el estado de otro.
- **Determinismo:** misma semilla + mismos comandos en los mismos sub-ticks ⇒ misma simulación.
- **Sin PyGame:** este módulo no lo importa; el frontend elige su tecnología.

El formato de `instantanea()` y cada comando están documentados en `docs/api_frontend.md`.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np

from agents.config import ConfigGenerador
from agents.generador import GeneradorAgent
from core.acl import Performative
from core.config import RUTA_DEFAULT, Config, cargar_config
from sim.construir import Sistema, construir_sistema, politica_de_bateria, politica_de_flota
from sim.mensajes import EXPLICACION, color_de, describir_rayo

NOMBRES_POLITICA = {"E1": "reactiva", "E2": "MDP", "E3": "POMDP"}
GAMMAS_DEMO = (0.5, 0.9, 0.99)
MAX_LOG = 60


def _json(x: Any) -> Any:
    """Convierte a tipos nativos de JSON (numpy -> float/int, tuplas -> listas, NaN -> None)."""
    if isinstance(x, dict):
        return {str(k): _json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    if isinstance(x, Performative):
        return x.value
    return x


class Simulacion:
    """Simulación completa + comandos de la demo + instantánea para dibujar."""

    def __init__(self, config: Union[None, str, Path, Config] = None, *, semilla: Optional[int] = None,
                 politica_bateria: str = "E1", politica_flota: str = "E1", gamma: Optional[float] = None,
                 ruido_sensor: Optional[float] = None) -> None:
        if config is None or isinstance(config, (str, Path)):
            config = cargar_config(Path(config) if config is not None else RUTA_DEFAULT)
        self._config_base: Config = config
        self._politicas_cache: Dict[Tuple[Any, ...], Any] = {}
        self.politica_bateria = politica_bateria
        self.politica_flota = politica_flota
        self.gamma = gamma if gamma is not None else float(config.extra["politica_mdp"]["gamma"])
        self.ruido_sensor = ruido_sensor
        self.semilla = config.semilla if semilla is None else int(semilla)
        self.sistema: Sistema
        self._construir()

    # --- construcción -------------------------------------------------------------------------------------
    def _pol_bateria(self, nombre: str, gamma: float) -> Any:
        clave = ("bateria", nombre, gamma if nombre == "E2" else None)
        if clave not in self._politicas_cache:          # el MDP se resuelve una sola vez por (política, γ)
            self._politicas_cache[clave] = politica_de_bateria(self._config_base, nombre, gamma)
        return self._politicas_cache[clave]

    def _pol_flota(self, nombre: str) -> Any:
        clave = ("flota", nombre, self.ruido_sensor)
        if clave not in self._politicas_cache:
            self._politicas_cache[clave] = politica_de_flota(self._config_base, nombre, ruido_sensor=self.ruido_sensor)
        return self._politicas_cache[clave]

    def _construir(self) -> None:
        config = self._config_base.con_semilla(self.semilla)
        self.sistema = construir_sistema(config, visual=True,
                                         politica_bateria=self._pol_bateria(self.politica_bateria, self.gamma),
                                         politica_flota=self._pol_flota(self.politica_flota))
        self._acum = {"pasos": 0, "ens_kwh": 0.0, "curtailment_kwh": 0.0, "costo_neto_red": 0.0, "importacion_kwh": 0.0,
                      "exportacion_kwh": 0.0, "generacion_kwh": 0.0, "consumo_kwh": 0.0, "pasos_apagon": 0}
        self._version_red = 0
        self._comandos: List[Dict[str, Any]] = []
        self.sistema.plataforma.log(f"Simulación lista (semilla {self.semilla}, {self.nombre_politica()})")

    # --- tiempo -------------------------------------------------------------------------------------------
    def avanzar_subtick(self) -> None:
        """Un sub-tick (1/4 de paso). Los mensajes tardan un sub-tick en llegar: así se ven viajar."""
        self.sistema.plataforma.step()

    def avanzar_paso(self) -> None:
        """Completa el paso de 15 min en curso (si estaba a la mitad, solo lo termina)."""
        p = self.sistema.plataforma
        self.avanzar_subtick()
        while p.reloj.subtick != 0:
            self.avanzar_subtick()

    def avanzar_pasos(self, n: int) -> None:
        for _ in range(int(n)):
            self.avanzar_paso()

    @property
    def subticks_por_paso(self) -> int:
        return self.sistema.config.tiempo.subticks

    @property
    def segundos_por_paso(self) -> float:
        """Ritmo sugerido para la demo (segundos reales por paso de 15 min a velocidad x1), de `visual` en la config."""
        return float(self.sistema.config.extra.get("visual", {}).get("segundos_por_paso", 2.0))

    # --- comandos: políticas ---------------------------------------------------------------------------------
    def nombre_politica(self) -> str:
        g = f", γ={self.gamma:g}" if self.politica_bateria == "E2" else ""
        return (f"batería {self.politica_bateria} {NOMBRES_POLITICA[self.politica_bateria]}{g} · "
                f"flota {self.politica_flota} {NOMBRES_POLITICA[self.politica_flota]}")

    def _registrar(self, comando: str, mensaje: str, **datos: Any) -> str:
        self._comandos.append({"paso": self.sistema.plataforma.reloj.paso, "comando": comando, **datos})
        self.sistema.plataforma.log(mensaje, (250, 215, 80))
        return mensaje

    def cambiar_politica_bateria(self, nombre: str) -> str:
        """"E1" reactiva | "E2" MDP. Rige desde el próximo paso para todas las baterías."""
        pol = self._pol_bateria(nombre, self.gamma)
        self.politica_bateria = nombre
        for ag in self._agentes("bateria"):
            ag.cambiar_politica(pol)
        return self._registrar("politica_bateria", f"Baterías ahora usan {nombre} ({NOMBRES_POLITICA[nombre]})",
                               valor=nombre)

    def cambiar_politica_flota(self, nombre: str) -> str:
        """"E1" más cercana | "E3" POMDP. Con E3 las flotas empiezan a consultar a las estaciones (creencia uniforme)."""
        pol = self._pol_flota(nombre)
        self.politica_flota = nombre
        for ag in self._agentes("flota"):
            ag.cambiar_politica(pol)
        return self._registrar("politica_flota", f"Flotas ahora usan {nombre} ({NOMBRES_POLITICA[nombre]})", valor=nombre)

    def aplicar_estrategia(self, numero: int) -> str:
        """Atajo de la demo: 1 = todo E1 (base) · 2 = batería E2 + flota E1 · 3 = batería E2 + flota E3 (solución completa)."""
        combos = {1: ("E1", "E1"), 2: ("E2", "E1"), 3: ("E2", "E3")}
        if numero not in combos:
            raise ValueError("estrategia debe ser 1, 2 o 3")
        b, f = combos[numero]
        self.cambiar_politica_bateria(b)
        self.cambiar_politica_flota(f)
        return self._registrar("estrategia", f"Estrategia {numero}: {self.nombre_politica()}", valor=numero)

    def cambiar_gamma(self, gamma: Optional[float] = None) -> str:
        """Cambia γ del MDP de la batería. Sin argumento recorre 0,5 → 0,9 → 0,99. Si la batería usa E1, se guarda
        y rige al pasar a E2."""
        if gamma is None:
            i = min(range(len(GAMMAS_DEMO)), key=lambda k: abs(GAMMAS_DEMO[k] - self.gamma))
            gamma = GAMMAS_DEMO[(i + 1) % len(GAMMAS_DEMO)]
        if not 0.0 <= gamma < 1.0:
            raise ValueError("gamma debe estar en [0, 1)")
        self.gamma = float(gamma)
        if self.politica_bateria == "E2":
            pol = self._pol_bateria("E2", self.gamma)
            for ag in self._agentes("bateria"):
                ag.cambiar_politica(pol)
        return self._registrar("gamma", f"γ = {self.gamma:g}" + ("" if self.politica_bateria == "E2"
                                                                  else " (rige cuando la batería use E2)"), valor=self.gamma)

    # --- comandos: eventos del entorno ---------------------------------------------------------------------
    def provocar_nube(self, x: Optional[float] = None, y: Optional[float] = None, radio: float = 200.0,
                      vx: float = 30.0, vy: float = 0.0, opacidad: float = 0.85, duracion_pasos: int = 14) -> str:
        """Una nube que cruza los paneles solares (por defecto entra por la izquierda a la altura de los solares)."""
        if x is None or y is None:
            solares = [self.sistema.entorno.red.nodos[g.local_name].pos for g in self._agentes("generador")
                       if g.cfg.tipo == "solar"] or [n.pos for n in self.sistema.entorno.red.nodos.values()]
            x = min(p[0] for p in solares) - radio if x is None else x
            y = sum(p[1] for p in solares) / len(solares) if y is None else y
        self.sistema.entorno.disparar_evento("nube", x=x, y=y, radio=radio, vx=vx, vy=vy, opacidad=opacidad,
                                             duracion_pasos=duracion_pasos)
        return self._registrar("nube", f"Nube sobre los paneles ({duracion_pasos} pasos)", x=x, y=y)

    def provocar_pico_trafico(self, multiplicador: float = 2.5, duracion_pasos: int = 8,
                              zona: Optional[str] = None) -> str:
        """Más llegadas de VE (todas las zonas o una)."""
        self.sistema.entorno.disparar_evento("pico_trafico", multiplicador=multiplicador, duracion_pasos=duracion_pasos,
                                             zona=zona)
        return self._registrar("pico_trafico", f"Pico de tráfico ×{multiplicador:g} ({duracion_pasos} pasos)",
                               zona=zona)

    def provocar_falla(self, generador: Optional[str] = None, duracion_pasos: Optional[int] = 6) -> str:
        """Falla de un generador. Por defecto, el primero (por nombre) que no esté ya en falla."""
        en_falla = set(self.sistema.entorno.estado().generadores_en_falla)
        if generador is None:
            libres = sorted(g.local_name for g in self._agentes("generador") if g.local_name not in en_falla)
            if not libres:
                raise ValueError("todos los generadores ya están en falla")
            generador = libres[0]
        self.sistema.entorno.disparar_evento("falla_generador", nodo=generador, duracion_pasos=duracion_pasos)
        return self._registrar("falla", f"Falla de {generador}" + (f" ({duracion_pasos} pasos)" if duracion_pasos else ""),
                               generador=generador)

    def cambiar_ruido(self, factor: float = 3.0, duracion_pasos: int = 16) -> str:
        """Multiplica el ruido de TODOS los sensores (irradiancia, viento y reporte de colas)."""
        self.sistema.entorno.disparar_evento("ruido_sensores", factor=factor, duracion_pasos=duracion_pasos)
        return self._registrar("ruido", f"Ruido de sensores ×{factor:g} ({duracion_pasos} pasos)", factor=factor)

    def cambiar_tarifa(self, factor: float = 1.5, duracion_pasos: int = 8) -> str:
        """Multiplica la tarifa de la red externa (p. ej. un alza)."""
        self.sistema.entorno.disparar_evento("cambio_tarifa", factor=factor, duracion_pasos=duracion_pasos)
        return self._registrar("tarifa", f"Tarifa externa ×{factor:g} ({duracion_pasos} pasos)", factor=factor)

    # --- comandos: apertura (agentes que entran) ---------------------------------------------------------------
    def agregar_generador(self, tipo: str = "solar", potencia_kw: float = 150.0, conectar_a: str = "Barra_Ciudad",
                          pos: Optional[Tuple[float, float]] = None) -> str:
        """Un generador NUEVO entra en caliente: se agrega su nodo a la red y su agente se registra en el DF; participa
        desde la siguiente subasta. Hereda costos y márgenes del primer generador de su tipo."""
        if tipo not in ("solar", "eolico"):
            raise ValueError("tipo debe ser 'solar' o 'eolico'")
        red = self.sistema.entorno.red
        prefijo = "Gen_Solar_" if tipo == "solar" else "Gen_Eolico_"
        k = 1
        while f"{prefijo}{k}" in red.nodos or f"{prefijo}{k}" in self.sistema.plataforma.agents:
            k += 1
        nombre = f"{prefijo}{k}"
        if pos is None:
            bx, by = red.nodos[conectar_a].pos
            n_hijos = len(red.hijos.get(conectar_a, []))
            ang = math.radians(200 + 35 * n_hijos)
            pos = (bx + 120 * math.cos(ang), by + 120 * math.sin(ang))
        modelo = next((g.cfg for g in self._agentes("generador") if g.cfg.tipo == tipo), None)
        cfg = ConfigGenerador(nombre, tipo, float(potencia_kw),
                              modelo.costo_marginal if modelo else 0.03, modelo.margen_oferta if modelo else 0.3,
                              modelo.factor_confianza if modelo else 0.95)
        red.agregar_nodo(nombre, "generador", pos, conectar_a, capacidad_kw=potencia_kw * 1.1)
        self.sistema.plataforma.register_agent(GeneradorAgent(cfg))
        self._version_red += 1
        return self._registrar("agregar_generador", f"Entra {nombre} ({potencia_kw:g} kW, conectado a {conectar_a})",
                               nombre=nombre)

    def agregar_vehiculo(self, flota: Optional[str] = None) -> str:
        """Suma un VE a una flota (por defecto, la primera por nombre)."""
        flotas = {f.local_name: f for f in self._agentes("flota")}
        nombre = flota or sorted(flotas)[0]
        if nombre not in flotas:
            raise ValueError(f"no existe la flota {nombre!r}")
        vid = flotas[nombre].agregar_vehiculo()
        return self._registrar("agregar_vehiculo", f"Nuevo VE {vid}", flota=nombre, ve=vid)

    def reiniciar(self, semilla: Optional[int] = None) -> str:
        """Vuelve al inicio (día 1, 00:00) con las políticas y γ actuales. Sin semilla, repite la misma."""
        if semilla is not None:
            self.semilla = int(semilla)
        self._construir()
        return f"Reinicio con semilla {self.semilla}"

    # --- lectura --------------------------------------------------------------------------------------------
    def _agentes(self, rol: str) -> List[Any]:
        return [a for a in self.sistema.plataforma.agents.values() if getattr(a, "rol", "") == rol and a.alive]

    def _actualizar_acumulados(self) -> None:
        registro = self.sistema.mercado.liquidacion.registro
        for fila in registro[self._acum["pasos"]:]:
            for k in ("ens_kwh", "curtailment_kwh", "importacion_kwh", "exportacion_kwh", "generacion_kwh", "consumo_kwh"):
                self._acum[k] += fila[k]
            self._acum["costo_neto_red"] += fila["costo_importacion"] - fila["ingreso_exportacion"]
            self._acum["pasos_apagon"] += int(fila["ens_kwh"] > 1e-9)
        self._acum["pasos"] = len(registro)

    def instantanea(self) -> Dict[str, Any]:
        """Todo lo que se dibuja, como dict de tipos JSON. NO modifica la simulación. Esquema: docs/api_frontend.md."""
        s = self.sistema
        p, ent = s.plataforma, s.entorno
        r, est = p.reloj, ent.estado()
        liq = s.mercado.liquidacion
        self._actualizar_acumulados()
        ultima = liq.registro[-1] if liq.registro else None
        res = liq.ultimo
        red = ent.red

        lineas = []
        for hijo, ln in red.lineas.items():
            flujo = res.flujos_kw.get(hijo, 0.0) if res is not None else 0.0
            lineas.append({"desde": hijo, "hasta": ln.padre, "capacidad_kw": ln.capacidad_kw, "flujo_kw": flujo,
                           "uso": abs(flujo) / ln.capacidad_kw,
                           "saturada": res is not None and hijo in res.saturadas})
        nodos = [{"nombre": n.nombre, "tipo": n.tipo, "x": n.pos[0], "y": n.pos[1]} for n in red.nodos.values()]

        agentes = []
        for ag in sorted(p.agents.values(), key=lambda a: a.local_name):
            if not ag.alive or ag.rol == "monitor":
                continue
            d = dict(ag.estado_publico())
            comprador = getattr(ag, "comprador", None)
            if comprador is not None:                   # compradores del Contract-Net: su última subasta
                d["subasta"] = comprador.resumen()
            pos = red.nodos[ag.local_name].pos if ag.local_name in red.nodos else tuple(ag.pos)
            d.update({"x": pos[0], "y": pos[1]})
            agentes.append(d)

        mensajes = []
        for b in p.radio_beams:
            vida = max(0.0, min(1.0, b.ttl / b.max_ttl))
            mensajes.append({"de": b.sender_name, "para": b.receiver_name, "tipo": b.performative.value,
                             "contenido": b.content, "datos": dict(b.data), "conversacion": b.conversation_id,
                             "t_envio": b.t, "progreso": 1.0 - vida, "color": list(color_de(b.performative)),
                             "descripcion": describir_rayo(b)})

        ve = {"atendidos": 0, "perdidos": 0, "llegadas": 0}
        for f in self._agentes("flota"):
            e = f.estado_publico()
            for k in ve:
                ve[k] += e[k]
        acum = {k: v for k, v in self._acum.items() if k != "pasos"}
        acum.update({"pasos_liquidados": self._acum["pasos"], "ve_atendidos": ve["atendidos"],
                     "ve_perdidos": ve["perdidos"], "ve_llegadas": ve["llegadas"]})

        snap = {
            "tiempo": {"dia": r.dia + 1, "hora": r.hora, "hora_str": r.hora_str(), "paso": r.paso, "subtick": r.subtick,
                       "subticks_por_paso": self.subticks_por_paso, "franja": r.franja,
                       "minutos_por_paso": r.cfg.minutos_por_paso, "segundos_por_paso_sugerido": self.segundos_por_paso},
            "politicas": {"bateria": self.politica_bateria, "flota": self.politica_flota, "gamma": self.gamma,
                          "texto": self.nombre_politica(), "semilla": self.semilla},
            "entorno": {"tarifa": {"nivel": est.tarifa.nivel, "precio_compra": est.tarifa.precio_compra,
                                   "precio_venta": est.tarifa.precio_venta},
                        "irradiancia_wm2": est.irradiancia_wm2, "viento_ms": est.viento_ms, "nubosidad": est.nubosidad,
                        "nubes": [{"x": x, "y": y, "radio": rad, "opacidad": op} for x, y, rad, op in est.nubes],
                        "generadores_en_falla": list(est.generadores_en_falla),
                        "multiplicadores": {"trafico": est.mult_trafico, "tarifa": est.mult_tarifa,
                                            "ruido": est.mult_ruido},
                        "llegadas_ve": dict(est.llegadas_ve), "eventos_activos": ent.eventos_activos()},
            "red": {"version": self._version_red, "nodos": nodos, "lineas": lineas},
            "agentes": agentes,
            "mensajes": mensajes,
            "ultimo_paso": None if ultima is None else {k: v for k, v in ultima.items() if k != "ens_por_nodo"},
            "apagon": {"activo": bool(ultima and ultima["ens_kwh"] > 1e-9),
                       "ens_por_nodo": {} if ultima is None else {n: v for n, v in ultima["ens_por_nodo"].items() if v > 1e-9}},
            "acumulados": acum,
            "log": [{"cuando": c, "texto": t, "color": list(col)} for c, t, col in list(p.console_logs)[-MAX_LOG:]],
            "comandos": list(self._comandos[-20:]),
        }
        return _json(snap)

    @staticmethod
    def catalogo() -> Dict[str, Any]:
        """Datos fijos para la leyenda y los menús: tipos de mensaje, de nodo, estrategias y comandos."""
        tipos = [Performative.CFP, Performative.PROPOSE, Performative.ACCEPT_PROPOSAL, Performative.REJECT_PROPOSAL,
                 Performative.REFUSE, Performative.FAILURE, Performative.INFORM, Performative.REQUEST, Performative.AGREE]
        return _json({
            "mensajes": [{"tipo": t.value, "significado": EXPLICACION.get(t, ""), "color": list(color_de(t))} for t in tipos],
            "nodos": {"externa": "red eléctrica externa (proveedor de último recurso)", "barra": "punto de conexión",
                      "generador": "panel solar o aerogenerador", "bateria": "almacenamiento", "estacion": "estación de carga de VE",
                      "ciudad": "demanda base de la ciudad"},
            "estrategias": {1: "E1 + E1 (reactiva, base)", 2: "E2 batería MDP + E1 flota", 3: "E2 + E3 flota POMDP (solución)"},
            "gammas_demo": list(GAMMAS_DEMO),
            "comandos": ["aplicar_estrategia(n)", "cambiar_politica_bateria(E1|E2)", "cambiar_politica_flota(E1|E3)",
                         "cambiar_gamma(g=None)", "provocar_nube()", "provocar_pico_trafico()", "provocar_falla(generador=None)",
                         "cambiar_ruido(factor)", "cambiar_tarifa(factor)", "agregar_generador(tipo)", "agregar_vehiculo(flota=None)",
                         "reiniciar(semilla=None)"],
        })
