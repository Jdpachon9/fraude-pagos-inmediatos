"""
Cuentas mula dentro del banco: cuentas de Banco Ejemplo que reciben dinero de fraudes y lo sacan rápido.

No hay etiquetas suficientes para un modelo (el banco solo cerró algunas), así que se usa una regla con
puntos, transparente y fácil de auditar, y se mide contra las cuentas que el banco terminó cerrando.
La pregunta clave no es solo "¿cuáles son?", sino "¿cuántos días antes las habríamos frenado?".

Uso:  python -m modelo.mulas
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
BODEGA = RAIZ / "bodega" / "fraude.db"
UMBRAL = 4
CRITERIOS = {"paso_rapido": (0.7, 2), "remitentes": (2, 1), "cuenta_nueva_dias": (90, 1), "reclamos": (1, 2)}


def puntos(paso: float, remitentes: int, dias_cuenta: float, reclamos: int) -> int:
    return (2 * (paso >= 0.7)) + (1 * (remitentes >= 2)) + (1 * (dias_cuenta < 90)) + (2 * (reclamos >= 1))


def fecha_de_marca(conn, id_cliente: str) -> pd.Timestamp | None:
    """Recorre la historia de la cuenta día a día y devuelve el primer día en que la regla la habría marcado,
    usando solo lo que se sabía hasta ese día."""
    rec = pd.read_sql("""SELECT t.ts_epoch, t.monto, t.id_cliente AS remitente, t.id_transaccion
                         FROM fact_transferencia t JOIN dim_llave l ON l.id_llave = t.id_llave_destino
                         WHERE l.id_cliente_titular = ? AND t.estado = 'APROBADA' ORDER BY t.ts_epoch""",
                      conn, params=(id_cliente,))
    env = pd.read_sql("SELECT ts_epoch, monto FROM fact_transferencia WHERE id_cliente = ? AND estado = 'APROBADA'",
                      conn, params=(id_cliente,))
    recl = pd.read_sql("""SELECT r.ts_epoch FROM fact_reclamo r JOIN fact_transferencia t USING (id_transaccion)
                          JOIN dim_llave l ON l.id_llave = t.id_llave_destino WHERE l.id_cliente_titular = ?""",
                       conn, params=(id_cliente,))
    apertura = pd.Timestamp(conn.execute("SELECT fecha_vinculacion FROM dim_cliente WHERE id_cliente = ?",
                                         (id_cliente,)).fetchone()[0])
    if rec.empty:
        return None
    dias = pd.date_range(pd.Timestamp(rec["ts_epoch"].min(), unit="s").normalize(),
                         pd.Timestamp(max(rec["ts_epoch"].max(), env["ts_epoch"].max() if len(env) else 0), unit="s")
                         .normalize() + pd.Timedelta(days=2))
    for d in dias:
        corte = int((d + pd.Timedelta(days=1)).timestamp())
        r, e = rec[rec["ts_epoch"] < corte], env[env["ts_epoch"] < corte]
        if r.empty:
            continue
        ult = np.searchsorted(r["ts_epoch"].to_numpy(), e["ts_epoch"].to_numpy(), side="right") - 1
        ok = ult >= 0
        rapido = e["monto"].to_numpy()[ok][(e["ts_epoch"].to_numpy()[ok] - r["ts_epoch"].to_numpy()[ult[ok]]) <= 86400].sum()
        p = puntos(min(rapido / r["monto"].sum(), 1), r["remitente"].nunique(),
                   (pd.Timestamp(r["ts_epoch"].min(), unit="s") - apertura).days, int((recl["ts_epoch"] < corte).sum()))
        if p >= UMBRAL:
            return d
    return None


def main() -> dict:
    conn = sqlite3.connect(BODEGA)
    c = pd.read_sql("SELECT * FROM v_cuentas_internas", conn)
    c["puntos"] = [puntos(a, b, d, e) for a, b, d, e in
                   zip(c["paso_rapido"], c["remitentes"], c["dias_cuenta_al_recibir"], c["reclamos_recibidos"])]
    c["marcada"] = c["puntos"] >= UMBRAL
    marcadas = c[c["marcada"]].copy()
    marcadas["fecha_marca"] = [fecha_de_marca(conn, i) for i in marcadas["id_cliente"]]
    cerradas = c[c["cerrada_por_banco"] == 1].copy()
    ambas = marcadas.dropna(subset=["fecha_cierre", "fecha_marca"])
    adelanto = (pd.to_datetime(ambas["fecha_cierre"]) - pd.to_datetime(ambas["fecha_marca"])).dt.days
    resultado = {
        "regla": "2 pts si saca 70 % o más de lo recibido en menos de 24 h; 1 pt si le envían 2 o más personas; "
                 "1 pt si la cuenta tenía menos de 90 días al recibir; 2 pts si ya tiene reclamos. Se marca con 4 pts o más.",
        "cuentas_que_reciben": int(len(c)), "marcadas": int(len(marcadas)),
        "cerradas_por_el_banco": int(len(cerradas)),
        "cerradas_que_la_regla_marca": int(cerradas["marcada"].sum()),
        "marcadas_que_el_banco_no_ha_cerrado": int((marcadas["cerrada_por_banco"] == 0).sum()),
        "dias_de_adelanto_mediana": float(adelanto.median()) if len(adelanto) else None,
        "dias_de_adelanto_promedio": round(float(adelanto.mean()), 1) if len(adelanto) else None,
        "monto_recibido_por_marcadas_millones": round(float(marcadas["recibido"].sum()) / 1e6, 1),
    }
    clave = RAIZ / "datos" / "crudos" / "_clave" / "mulas.csv"
    if clave.exists():   # solo en simulación: la verdad completa permite medir lo que el banco no puede
        m = pd.read_csv(clave)
        reales = set(m.loc[m["interna"], "id_cliente"])
        recibieron = c["id_cliente"].isin(reales)
        resultado["solo_simulacion"] = {
            "mulas_reales_que_recibieron": int(recibieron.sum()),
            "precision_regla": round(float(marcadas["id_cliente"].isin(reales).mean()), 3),
            "recall_regla": round(float(c.loc[recibieron, "marcada"].mean()), 3),
            "recall_cierres_del_banco": round(float(c.loc[recibieron, "cerrada_por_banco"].mean()), 3),
        }
    conn.close()
    (RAIZ / "resultados").mkdir(exist_ok=True)
    (RAIZ / "resultados" / "mulas.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    return resultado


if __name__ == "__main__":
    main()
