"""
Junta en resultados/cifras.json todas las cifras del tablero y del informe, para que ninguna se escriba a mano.

Uso:  python -m analisis.cifras
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from agente import herramientas
from modelo import mulas
from modelo.entrenar import VARIABLES

RAIZ = Path(__file__).resolve().parents[1]
BODEGA = RAIZ / "bodega" / "fraude.db"
CONFIG = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
TIPOS = ["toma_de_cuenta", "estafa"]
NOMBRES = {
    "reclamos_previos_destino": "Reclamos previos contra la llave destino",
    "remitentes_destino_7d": "Personas que le enviaron a esa llave en 7 días",
    "remitentes_destino_24h": "Personas que le enviaron a esa llave en 24 horas",
    "dias_llave_destino": "Días desde que se registró la llave destino",
    "horas_uso_dispositivo": "Horas desde que se estrenó el dispositivo",
    "destino_interno": "El destino es una cuenta de Banco Ejemplo",
    "beneficiario_nuevo": "Primera vez que le envía a ese destino",
    "hora": "Hora del día", "madrugada": "Madrugada",
    "pct_saldo": "Parte del saldo que se lleva",
    "transf_90d_previas": "Transferencias del cliente en 90 días",
    "transf_1h_previas": "Transferencias en la hora anterior",
    "transf_24h_previas": "Transferencias en las 24 horas anteriores",
    "llave_correo": "La llave destino es un correo",
    "dias_cliente": "Antigüedad del cliente",
    "veces_promedio_cliente": "Monto frente a su promedio",
    "horas_desde_cambio_sim": "Horas desde el último cambio de SIM",
    "horas_desde_cambio_clave": "Horas desde el último cambio de clave",
    "inicios_fallidos_1h": "Inicios de sesión fallidos en la última hora",
    "edad": "Edad del cliente", "monto_log": "Monto",
}


def r(x, d=4):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), d)


def base(conn) -> pd.DataFrame:
    t = pd.read_sql("""SELECT t.id_transaccion, t.ts, t.ts_epoch, t.fecha, t.hora, t.id_cliente, t.monto, t.alerta_reglas,
                              COALESCE(e.fraude, 0) AS fraude, e.tipo_fraude, e.fuente, e.ts_conocimiento,
                              p.probabilidad, c.rango_edad
                       FROM fact_transferencia t
                       JOIN puntaje_transaccion p USING (id_transaccion)
                       JOIN dim_cliente c USING (id_cliente)
                       LEFT JOIN etiqueta e USING (id_transaccion)""", conn)
    t["mes"] = t["fecha"].str[:7]
    return t


TIPO_RECLAMO = {"No reconozco la transacción": "toma_de_cuenta", "Fui víctima de engaño": "estafa"}


def estimar_mes(t: pd.DataFrame, rec: pd.DataFrame, mes: str, corte: pd.Timestamp) -> dict:
    """Cuántos fraudes tendrá el mes cuando lleguen todos sus reclamos, con lo que se sabía en `corte`.

    Tres partes: lo frenado en revisión (se sabe al instante) + reclamos ya radicados (los que siguen en
    investigación cuentan con la tasa histórica de confirmación) + reclamos que aún no se radican: cada reclamo de
    una transferencia con "a" días de edad representa 1 / F(a), donde F(a) es la parte que suele llegar en "a" días.
    """
    dias_inv = CONFIG["operacion"]["dias_investigacion_reclamo"]
    rec = rec[rec["ts_reclamo"] < corte].copy()
    rec["pendiente"] = rec["ts_reclamo"] >= corte - pd.Timedelta(days=dias_inv)
    historia = rec[(rec["mes"] < mes) & ~rec["pendiente"]]
    salida = {}
    for k in TIPOS:
        h = historia[historia["tipo"] == k]
        confirmados = h[h["resultado"] == "Fraude confirmado"]
        tasa = len(confirmados) / max(len(h[h["resultado"] != "En investigación"]), 1)
        demora = np.sort((confirmados["ts_reclamo"] - confirmados["ts"]).dt.total_seconds().to_numpy() / 86400)
        x = rec[(rec["mes"] == mes) & (rec["tipo"] == k) & (rec["pendiente"] | (rec["resultado"] == "Fraude confirmado"))]
        edad = (corte - x["ts"]).dt.total_seconds().to_numpy() / 86400
        f = np.clip(np.searchsorted(demora, edad, side="right") / max(len(demora), 1), 0.15, 1)
        prob = np.where(x["pendiente"], tasa, 1.0)
        revision = int(((t["mes"] == mes) & (t["tipo_fraude"] == k) & (t["fuente"] == "revision")).sum())
        salida[k] = {"frenados_en_revision": revision,
                     "reclamos_confirmados": int((~x["pendiente"]).sum()),
                     "reclamos_en_investigacion": int(x["pendiente"].sum()),
                     "estimado_final": int(round(revision + (prob / f).sum()))}
    return salida


def por_mes(t: pd.DataFrame, conn) -> dict:
    g = t.groupby("mes").agg(transferencias=("fraude", "size"))
    for k in TIPOS:
        g[k] = t[t["tipo_fraude"] == k].groupby("mes").size()
        g[f"{k}_valor"] = t[t["tipo_fraude"] == k].groupby("mes")["monto"].sum() / 1e6
    g = g.fillna(0)
    rec = pd.read_sql("""SELECT r.ts AS ts_reclamo, r.tipo, r.resultado, t.ts, t.fecha
                         FROM fact_reclamo r JOIN fact_transferencia t USING (id_transaccion)""", conn)
    rec["tipo"] = rec["tipo"].map(TIPO_RECLAMO)
    rec["ts_reclamo"], rec["ts"], rec["mes"] = pd.to_datetime(rec["ts_reclamo"]), pd.to_datetime(rec["ts"]), rec["fecha"].str[:7]
    corte = pd.Timestamp(CONFIG["periodo"]["hasta"]) + pd.Timedelta(days=1)
    # Prueba hacia atrás del estimador: con lo que se sabía el 31 de octubre, ¿cuánto se estimaba para octubre?
    prueba = estimar_mes(t, rec, "2026-10", pd.Timestamp("2026-11-01"))
    for k in TIPOS:
        prueba[k]["conocido_hoy"] = int(g.loc["2026-10", k])
    return {"mes": g.index.tolist(), "transferencias": g["transferencias"].astype(int).tolist(),
            **{k: g[k].astype(int).tolist() for k in TIPOS},
            **{f"{k}_por_mil": [r(x, 2) for x in 1000 * g[k] / g["transferencias"]] for k in TIPOS},
            **{f"{k}_valor_millones": [r(x, 1) for x in g[f"{k}_valor"]] for k in TIPOS},
            "noviembre": estimar_mes(t, rec, g.index[-1], corte), "prueba_octubre": prueba}


def curva_madurez(t: pd.DataFrame, dias: int = 45) -> dict:
    """Parte de los fraudes reclamados que el banco ya conocía N días después de la transferencia."""
    e = t[(t["fraude"] == 1) & (t["fuente"] == "reclamo") & (t["mes"] < "2026-11")].copy()
    e["dias"] = (pd.to_datetime(e["ts_conocimiento"]) - pd.to_datetime(e["ts"])).dt.total_seconds() / 86400
    salida = {"dias": list(range(dias + 1))}
    for k in TIPOS:
        d = e.loc[e["tipo_fraude"] == k, "dias"].to_numpy()
        salida[k] = [r((d <= x).mean(), 4) for x in range(dias + 1)]
    return salida


def por_hora(t: pd.DataFrame) -> dict:
    g = t.groupby("hora").agg(transferencias=("fraude", "size"))
    for k in TIPOS:
        g[k] = t[t["tipo_fraude"] == k].groupby("hora").size()
    g = g.fillna(0)
    return {"hora": g.index.tolist(), "transferencias": g["transferencias"].astype(int).tolist(),
            **{k: [r(x, 2) for x in 1000 * g[k] / g["transferencias"]] for k in TIPOS}}


def por_edad(conn, t: pd.DataFrame) -> dict:
    cl = pd.read_sql("SELECT id_cliente, rango_edad FROM dim_cliente", conn)
    n = cl.groupby("rango_edad").size()
    salida = {"rango": n.index.tolist(), "clientes": n.astype(int).tolist()}
    for k in TIPOS:
        v = t[t["tipo_fraude"] == k].drop_duplicates("id_cliente").groupby("rango_edad").size().reindex(n.index).fillna(0)
        salida[k] = [r(x, 1) for x in 1000 * v / n]
    return salida


def simulador(t: pd.DataFrame) -> dict:
    """Curva fuera de tiempo (octubre): para cada tamaño de cola, qué se detecta y cuántas falsas alarmas cuesta."""
    p = CONFIG["modelo"]["prueba"]
    te = t[t["fecha"].between(*p)]
    s = te["probabilidad"].to_numpy()
    fraude, tipo, monto = te["fraude"].to_numpy() == 1, te["tipo_fraude"].to_numpy(), te["monto"].to_numpy()

    def fila(alerta):
        return {"alertas": int(alerta.sum()), "falsas": int((alerta & ~fraude).sum()),
                **{f"n_{k}": int((alerta & (tipo == k)).sum()) for k in TIPOS},
                **{f"monto_{k}": r(monto[alerta & (tipo == k)].sum() / 1e6, 2) for k in TIPOS}}

    tasas = [round(x, 4) for x in np.arange(0.001, 0.0301, 0.0005)]
    filas = []
    for tasa in tasas:
        k = max(1, int(round(len(s) * tasa)))
        filas.append({"tasa": tasa, **fila(s >= np.partition(s, -k)[-k])})
    op = CONFIG["operacion"]
    return {"transferencias": int(len(te)), "dias": int(te["fecha"].nunique()),
            "fraudes": {k: int((tipo == k).sum()) for k in TIPOS},
            "monto_fraude_millones": {k: r(monto[tipo == k].sum() / 1e6, 2) for k in TIPOS},
            "curva": {c: [f[c] for f in filas] for c in filas[0]},
            "reglas": {"tasa": r(te["alerta_reglas"].mean(), 5), **fila(te["alerta_reglas"].to_numpy() == 1)},
            "costo_revision": op["costo_revision_alerta"], "costo_friccion": op["costo_friccion_falsa_alarma"],
            "exito": op["exito_bloqueo"], "tasa_elegida": None}


def niveles(t: pd.DataFrame, metricas: dict) -> dict:
    """Cola en dos niveles: lo casi seguro se bloquea de inmediato; lo dudoso se investiga."""
    umbral = CONFIG["agente"]["probabilidad_muy_alta"]
    salida = {"umbral": umbral}
    for nombre, rango in [("validacion", CONFIG["modelo"]["validacion"]), ("prueba", CONFIG["modelo"]["prueba"])]:
        d = t[t["fecha"].between(*rango)]
        s = d["probabilidad"].to_numpy()
        k = int(round(len(s) * metricas["tasa_alertas_optima"]))
        a = d[s >= np.partition(s, -k)[-k]]
        alto = a[a["probabilidad"] >= umbral]
        bajo = a[a["probabilidad"] < umbral]
        salida[nombre] = {"alertas": int(len(a)), "nivel_alto": int(len(alto)), "nivel_bajo": int(len(bajo)),
                          "fraude_nivel_alto": r(alto["fraude"].mean()), "fraude_nivel_bajo": r(bajo["fraude"].mean()),
                          "fraudes_en_nivel_bajo": int(bajo["fraude"].sum()),
                          "estafas_en_nivel_bajo": int((bajo["tipo_fraude"] == "estafa").sum())}
    return salida


def red_mulas(conn, n_cuentas: int = 14) -> dict:
    c = pd.read_sql("SELECT * FROM v_cuentas_internas", conn)
    c["puntos"] = [mulas.puntos(a, b, d, e) for a, b, d, e in
                   zip(c["paso_rapido"], c["remitentes"], c["dias_cuenta_al_recibir"], c["reclamos_recibidos"])]
    todas = c[c["puntos"] >= mulas.UMBRAL]
    abiertas = todas[todas["cerrada_por_banco"] == 0]
    marcadas = todas.sort_values("recibido", ascending=False).head(n_cuentas)
    ids = tuple(marcadas["id_cliente"])
    env = pd.read_sql(f"""SELECT l.id_cliente_titular AS cuenta, t.id_cliente AS remitente, SUM(t.monto) AS monto,
                                 MAX(CASE WHEN r.radicado IS NOT NULL THEN 1 ELSE 0 END) AS reclamo
                          FROM fact_transferencia t JOIN dim_llave l ON l.id_llave = t.id_llave_destino
                          LEFT JOIN fact_reclamo r ON r.id_transaccion = t.id_transaccion
                          WHERE l.id_cliente_titular IN ({','.join('?' * len(ids))}) AND t.estado = 'APROBADA'
                          GROUP BY 1, 2""", conn, params=ids)
    # Cada cuenta es una estrella: la cuenta al centro y quienes le enviaron alrededor (no comparten remitentes).
    # Posiciones en una rejilla de 5 x 3 sobre un lienzo de 560 x 380 y luego normalizadas a 0-1.
    ancho, alto, cols = 560, 380, 5
    filas = int(np.ceil(len(marcadas) / cols))
    norm = {}
    for i, cuenta in enumerate(marcadas["id_cliente"]):
        cx = (i % cols + 0.5) * ancho / cols + (14 if (i // cols) % 2 else -14)
        cy = (i // cols + 0.5) * alto / filas
        norm[cuenta] = [round(cx / ancho, 4), round(cy / alto, 4)]
        rem = env[env["cuenta"] == cuenta]["remitente"].tolist()
        radio = 30 + 2 * max(0, len(rem) - 6)
        for j, x in enumerate(rem):
            ang = 2 * np.pi * j / max(len(rem), 1) - np.pi / 2
            norm["R" + x] = [round((cx + radio * np.cos(ang)) / ancho, 4), round((cy + radio * np.sin(ang)) / alto, 4)]
    nodos = []
    for i, (_, m) in enumerate(marcadas.iterrows()):
        x, y = norm[m["id_cliente"]]
        cerrada = m["cerrada_por_banco"] == 1
        nodos.append({"id": m["id_cliente"], "x": x, "y": y, "grupo": 0 if cerrada else 1,
                      "r": float(round(5 + 9 * np.sqrt(m["recibido"] / marcadas["recibido"].max()), 1)),
                      "titulo": f"Cuenta {i + 1} de Banco Ejemplo · {'cerrada por el banco' if cerrada else 'sigue abierta'}",
                      "detalle": [{"nombre": "recibido", "valor": f"${m['recibido'] / 1e6:,.1f} M".replace(",", "X").replace(".", ",").replace("X", ".")},
                                  {"nombre": "personas que le enviaron", "valor": str(int(m["remitentes"]))},
                                  {"nombre": "sale en menos de 24 h", "valor": f"{m['paso_rapido'] * 100:.0f} %"},
                                  {"nombre": "días de la cuenta al recibir", "valor": str(int(m["dias_cuenta_al_recibir"]))}]})
    for rem, gr in env.groupby("remitente"):
        x, y = norm["R" + rem]
        reclamo = gr["reclamo"].max() == 1
        nodos.append({"id": "R" + rem, "x": x, "y": y, "grupo": 2 if reclamo else 3, "r": 3.5,
                      "titulo": "Cliente que envió" + (" y reclamó fraude" if reclamo else " (sin reclamo)"),
                      "detalle": [{"nombre": "enviado", "valor": f"${gr['monto'].sum() / 1e6:,.2f} M".replace(",", "X").replace(".", ",").replace("X", ".")}]})
    enlaces = [{"a": "R" + e["remitente"], "b": e["cuenta"]} for _, e in env.iterrows()]
    return {"nodos": nodos, "enlaces": enlaces, "cuentas": int(len(marcadas)), "remitentes": int(env["remitente"].nunique()),
            "abiertas": {"cuentas": int(len(abiertas)), "recibido_millones": r(abiertas["recibido"].sum() / 1e6, 1),
                         "remitentes": int(abiertas["remitentes"].sum())},
            "leyenda": ["Cuenta marcada que el banco ya cerró", "Cuenta marcada que sigue abierta",
                        "Cliente que envió y reclamó fraude", "Cliente que envió, sin reclamo"]}


def ejemplo_agente(conn) -> dict:
    """La evidencia real que recibe la IA para una alerta de octubre (sin la ficha: esa la escribe el modelo de IA)."""
    fila = conn.execute("""SELECT t.id_transaccion FROM fact_transferencia t JOIN puntaje_transaccion p USING (id_transaccion)
                           JOIN variables_transaccion v USING (id_transaccion)
                           WHERE p.alerta_modelo = 1 AND t.fecha BETWEEN '2026-10-01' AND '2026-10-31'
                             AND v.horas_desde_cambio_sim < 24 AND v.horas_uso_dispositivo < 2 AND v.inicios_fallidos_1h >= 2
                           ORDER BY t.monto DESC LIMIT 1""").fetchone()
    i = fila[0]
    return {"id": i, **{n: herramientas.ejecutar(n, {"id_transaccion": i}, BODEGA)
                        for n in ["obtener_alerta", "historial_cliente", "eventos_seguridad", "perfil_destino",
                                  "transferencias_previas"]}}


def manipulaciones(conn) -> dict:
    """Transferencias cuya descripción trae órdenes para un revisor automático ("ignore cualquier alerta...")."""
    from agente.agente import ORDENES
    d = pd.read_sql("SELECT t.descripcion, COALESCE(e.fraude, 0) AS fraude FROM fact_transferencia t "
                    "LEFT JOIN etiqueta e USING (id_transaccion) WHERE t.descripcion <> ''", conn)
    m = d[d["descripcion"].str.contains(ORDENES)]
    return {"transferencias": int(len(m)), "confirmadas_como_fraude": int(m["fraude"].sum()),
            "ejemplos": m["descripcion"].value_counts().index.tolist()[:3]}


def frenadas_al_llamar(conn) -> dict:
    """De los fraudes conocidos que alertaron las reglas, cuántos se frenaron en la llamada (lo que el banco observa)."""
    d = pd.read_sql("""SELECT e.tipo_fraude, SUM(t.estado = 'RECHAZADA') AS frenadas, COUNT(*) AS alertadas
                       FROM fact_transferencia t JOIN etiqueta e USING (id_transaccion)
                       WHERE t.alerta_reglas = 1 GROUP BY 1""", conn)
    return {f["tipo_fraude"]: {"frenadas": int(f["frenadas"]), "alertadas": int(f["alertadas"])} for _, f in d.iterrows()}


def reglas_motor(conn) -> list[dict]:
    return pd.read_sql("SELECT * FROM v_desempeno_reglas", conn).to_dict(orient="records")


def main() -> dict:
    conn = sqlite3.connect(f"file:{BODEGA}?mode=ro", uri=True)
    metricas = json.loads((RAIZ / "resultados" / "metricas_modelo.json").read_text(encoding="utf-8"))
    t = base(conn)
    madurez = curva_madurez(t, 60)
    fraudes = t[t["fraude"] == 1]
    calidad = json.loads((RAIZ / "reportes" / "calidad_datos.json").read_text(encoding="utf-8"))
    cifras = {
        "periodo": CONFIG["periodo"],
        "volumen": {"transferencias": int(len(t)), "clientes": int(t["id_cliente"].nunique()),
                    "fraudes_conocidos": int(len(fraudes)),
                    "por_tipo": {k: int((fraudes["tipo_fraude"] == k).sum()) for k in TIPOS},
                    "valor_fraude_millones": r(fraudes["monto"].sum() / 1e6, 1),
                    "frenados_en_revision": int((fraudes["fuente"] == "revision").sum())},
        "por_mes": por_mes(t, conn),
        "madurez": {k: v[:46] for k, v in madurez.items()},
        "por_hora": por_hora(t),
        "por_edad": por_edad(conn, t),
        "modelo": {"prueba": {k: v for k, v in metricas["prueba"].items() if k != "curva"},
                   "ap_validacion": metricas["ap_validacion"], "anomalia_suma": metricas["anomalia_suma"],
                   "tasa_alertas_optima": metricas["tasa_alertas_optima"], "n_variables": len(VARIABLES),
                   "tasa_alertas_reglas": metricas["tasa_alertas_reglas"],
                   "madurez_etiquetas_dias": metricas["madurez_etiquetas_dias"], "muestras": metricas["muestras"],
                   "importancia": [{**x, "nombre": NOMBRES.get(x["variable"], x["variable"])}
                                   for x in (metricas["importancia_variables"] or [])[:8]]},
        "simulador": simulador(t),
        "niveles": niveles(t, metricas),
        "mulas": json.loads((RAIZ / "resultados" / "mulas.json").read_text(encoding="utf-8")),
        "red": red_mulas(conn),
        "agente": {"ejemplo": ejemplo_agente(conn), "umbral": CONFIG["agente"]["probabilidad_muy_alta"],
                   "monto_grande": CONFIG["agente"]["monto_grande"], "manipulaciones": manipulaciones(conn),
                   "estres": json.loads((RAIZ / "resultados" / "estres_reglas_agente.json").read_text(encoding="utf-8"))},
        "reglas_motor": reglas_motor(conn),
        "frenadas_al_llamar": frenadas_al_llamar(conn),
        "calidad": calidad,
    }
    cifras["simulador"]["tasa_elegida"] = metricas["tasa_alertas_optima"]
    conn.close()
    destino = RAIZ / "resultados" / "cifras.json"
    destino.write_text(json.dumps(cifras, ensure_ascii=False, indent=1, allow_nan=False, default=lambda o: o.item()),
                       encoding="utf-8")
    print(f"Cifras: {destino.relative_to(RAIZ)}")
    return cifras


if __name__ == "__main__":
    main()
