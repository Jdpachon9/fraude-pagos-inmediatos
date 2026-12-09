"""
Investiga alertas desde la terminal. Necesita GEMINI_API_KEY (gratis en Google AI Studio).

Uso:
  python -m agente.investigar TX00123456              una alerta
  python -m agente.investigar --cola 10               las 10 alertas de mayor puntaje del último día con datos
  python -m agente.investigar TX00123456 --evidencia  solo la evidencia que recibe la IA (no necesita clave)
"""
from __future__ import annotations

import json
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path

from agente.agente import InvestigadorAlertas
from agente.gemini import ClienteGemini
from agente.herramientas import BODEGA, DECLARACIONES, ejecutar

RAIZ = Path(__file__).resolve().parents[1]


def cola_del_dia(n: int) -> list[str]:
    with sqlite3.connect(f"file:{BODEGA}?mode=ro", uri=True) as c:
        dia = c.execute("SELECT MAX(fecha) FROM fact_transferencia").fetchone()[0]
        return [r[0] for r in c.execute("""SELECT t.id_transaccion FROM fact_transferencia t
                                           JOIN puntaje_transaccion p USING (id_transaccion)
                                           WHERE t.fecha = ? AND p.alerta_modelo = 1
                                           ORDER BY p.puntaje DESC LIMIT ?""", (dia, n))]


def mostrar(caso) -> None:
    print(f"\n=== {caso.id_transaccion} · acción final: {caso.accion_final.upper()} ===")
    if caso.ficha:
        f = caso.ficha
        print(f"Tipo probable: {f['tipo_probable']} · riesgo {f['riesgo']} · la IA recomendó: {f['accion_recomendada']}")
        for e in f["evidencias"]:
            print(f"  - {e}")
        print(f"Resumen: {f['resumen']}\nPregunta para la llamada: {f['pregunta_para_el_cliente']}")
    for a in caso.ajustes:
        print(f"Regla: {a}")


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        return
    if "--evidencia" in sys.argv:
        for d in DECLARACIONES:
            print(f"\n--- {d['name']} ---")
            print(json.dumps(ejecutar(d["name"], {"id_transaccion": sys.argv[1]}), ensure_ascii=False, indent=1))
        return
    ids = cola_del_dia(int(sys.argv[2])) if sys.argv[1] == "--cola" else [sys.argv[1]]
    agente = InvestigadorAlertas(ClienteGemini())
    salida = RAIZ / "resultados" / "casos.jsonl"
    salida.parent.mkdir(exist_ok=True)
    with salida.open("a", encoding="utf-8") as f:
        for i in ids:
            caso = agente.investigar(i)
            mostrar(caso)
            f.write(json.dumps({k: v for k, v in asdict(caso).items() if k != "pasos"}, ensure_ascii=False) + "\n")
    print(f"\nFichas guardadas en {salida.relative_to(RAIZ)} · tokens: {agente.cliente.tokens}")


if __name__ == "__main__":
    main()
