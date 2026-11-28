"""
MonitorAgent: observador PASIVO. Nunca decide ni envía mensajes. Recibe copia de los resultados de
contrato (INFORM/FAILURE), de las cargas completadas y de la demanda perdida, y lee los registros de la
liquidación física y los contadores de la plataforma. Con eso arma la tabla de métricas por paso.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List

from core.acl import ACLMessage, Performative as P
from core.behaviours import BaseAgent, CyclicBehaviour


class _Observar(CyclicBehaviour):
    def action(self, dt: float) -> None:
        self.my_agent.observar()


class MonitorAgent(BaseAgent):
    def __init__(self, nombre: str = "Monitor") -> None:
        super().__init__(nombre, "monitor")
        self._por_paso: Dict[int, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.ingresos: Dict[str, float] = defaultdict(float)   # S cobrados por vendedor (dinero interno)
        self.gastos: Dict[str, float] = defaultdict(float)     # S pagados por comprador
        self._espera: List[float] = []
        self._msgs_previos: Counter = Counter()
        self._msgs_paso: Dict[int, Dict[str, int]] = {}

    def setup(self) -> None:
        self.registrar_en_df("monitor")
        self.add_behaviour(_Observar(self))

    def _paso_de(self, m: ACLMessage) -> int:
        cfg = self.platform.config.tiempo
        return int(round(m.timestamp, 9) // (cfg.subticks * cfg.dt_subtick))   # paso en que se ENVIÓ

    def observar(self) -> None:
        while (m := self.receive()) is not None:
            acc = self._por_paso[self._paso_de(m)]
            if m.performative in (P.INFORM, P.FAILURE) and m.content == "contrato":
                d = m.data
                acc["kwh_contratados"] += d["kwh_entregado"]
                acc["valor_contratos"] += d["kwh_entregado"] * d["precio"]
                acc["contratos"] += 1
                self.ingresos[d["vendedor"]] += d["kwh_entregado"] * d["precio"]
                self.gastos[d["comprador"]] += d["kwh_entregado"] * d["precio"]
                if m.performative == P.FAILURE:
                    acc["fallas"] += 1
                    acc["faltante_kwh"] += d["kwh_pedido"] - d["kwh_entregado"]
            elif m.content == "carga_completada":
                acc["ve_atendidos"] += 1
                acc["espera_pasos_suma"] += m.data["espera_pasos"]
            elif m.content == "demanda_perdida":
                acc["ve_perdidos"] += 1
        # Contadores de mensajes: se toma la diferencia al cierre de cada paso
        r = self.platform.reloj
        if r.subtick == r.cfg.subticks - 1:
            actual = Counter(self.platform.contadores)
            self._msgs_paso[r.paso] = dict(actual - self._msgs_previos)
            self._msgs_previos = actual

    def a_dataframe(self):
        """Una fila por paso liquidado: física de la red + mercado + movilidad + mensajes."""
        import pandas as pd

        filas = []
        for fila in self.platform.mercado.liquidacion.registro:
            p = fila["paso"]
            acc = self._por_paso.get(p, {})
            msgs = self._msgs_paso.get(p, {})
            atendidos = acc.get("ve_atendidos", 0.0)
            f = {k: v for k, v in fila.items() if k != "ens_por_nodo"}
            f.update({
                "kwh_contratados": acc.get("kwh_contratados", 0.0),
                "valor_contratos": acc.get("valor_contratos", 0.0),
                "contratos": acc.get("contratos", 0.0),
                "fallas": acc.get("fallas", 0.0),
                "faltante_kwh": acc.get("faltante_kwh", 0.0),
                "ve_atendidos": atendidos,
                "ve_perdidos": acc.get("ve_perdidos", 0.0),
                "espera_pasos_suma": acc.get("espera_pasos_suma", 0.0),
                "mensajes": msgs.get("mensajes_enviados", 0),
            })
            for perf in ("CFP", "PROPOSE", "ACCEPT_PROPOSAL", "REJECT_PROPOSAL", "REFUSE", "INFORM", "FAILURE"):
                f[f"msg_{perf}"] = msgs.get(f"msg_{perf}", 0)
            filas.append(f)
        return pd.DataFrame(filas)

    def resumen(self) -> Dict[str, Any]:
        """Totales del episodio (lo que compara el experimento E1/E2/E3)."""
        df = self.a_dataframe()
        if df.empty:
            return {}
        atendidos = float(df["ve_atendidos"].sum())
        return {
            "costo_importacion": float(df["costo_importacion"].sum()),
            "ingreso_exportacion": float(df["ingreso_exportacion"].sum()),
            "costo_neto_red": float((df["costo_importacion"] - df["ingreso_exportacion"]).sum()),
            "importacion_kwh": float(df["importacion_kwh"].sum()),
            "exportacion_kwh": float(df["exportacion_kwh"].sum()),
            "ens_kwh": float(df["ens_kwh"].sum()),
            "curtailment_kwh": float(df["curtailment_kwh"].sum()),
            "kwh_contratados": float(df["kwh_contratados"].sum()),
            "contratos": float(df["contratos"].sum()),
            "fallas": float(df["fallas"].sum()),
            "ve_atendidos": atendidos,
            "ve_perdidos": float(df["ve_perdidos"].sum()),
            "espera_media_pasos": float(df["espera_pasos_suma"].sum() / atendidos) if atendidos else 0.0,
            "mensajes": float(df["mensajes"].sum()),
        }
