"""
Modelo de fraude para transferencias inmediatas, comparado contra las reglas que usa hoy el banco.

Separación por tiempo, como en producción:
  mayo                 calentamiento (solo historia para las variables)
  junio a agosto       entrenamiento
  septiembre           validación: elige hiperparámetros y el tamaño de la cola de alertas
  octubre              prueba: se mira una sola vez, al final
  noviembre            fuera: muchos fraudes todavía no se han reclamado

Candidatos: reglas actuales, regresión logística, gradient boosting y un detector de anomalías
(Isolation Forest) que no usa etiquetas.

Uso:  python -m modelo.entrenar
"""
from __future__ import annotations

import itertools
import json
import sqlite3
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import yaml
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

RAIZ = Path(__file__).resolve().parents[1]
BODEGA = RAIZ / "bodega" / "fraude.db"
RESULTADOS = RAIZ / "resultados"
ARTEFACTOS = RAIZ / "modelo" / "artefactos"
NUNCA = 99_999.0          # "nunca ha pasado" (p. ej., sin cambio de SIM registrado)

VARIABLES = ["monto_log", "pct_saldo", "veces_promedio_cliente", "sin_historia", "monto_24h_previo_log",
             "transf_1h_previas", "transf_24h_previas", "transf_90d_previas", "hora", "madrugada", "dia_semana",
             "dia_de_pago", "canal_web", "ciudad_distinta", "beneficiario_nuevo", "dias_llave_destino",
             "destino_interno", "remitentes_destino_24h", "remitentes_destino_7d", "reclamos_previos_destino",
             "horas_desde_cambio_sim", "horas_desde_cambio_clave", "horas_uso_dispositivo", "inicios_fallidos_1h",
             "edad", "dias_cliente", "preferente", "llave_celular", "llave_cedula", "llave_correo", "llave_alfanumerica"]
ANOMALIA = ["monto_log", "pct_saldo", "veces_promedio_cliente", "transf_1h_previas", "dias_llave_destino",
            "horas_desde_cambio_sim", "horas_uso_dispositivo", "remitentes_destino_7d", "hora", "ciudad_distinta"]


def cargar(conn) -> pd.DataFrame:
    v = pd.read_sql("SELECT * FROM variables_transaccion", conn)
    v["monto_log"] = np.log1p(v["monto"])
    v["monto_24h_previo_log"] = np.log1p(v["monto_24h_previo"])
    v["sin_historia"] = v["veces_promedio_cliente"].isna().astype(int)
    v["veces_promedio_cliente"] = v["veces_promedio_cliente"].fillna(1.0)
    v["pct_saldo"] = v["pct_saldo"].fillna(v["pct_saldo"].median()).clip(0, 5)
    for c in ["horas_desde_cambio_sim", "horas_desde_cambio_clave", "horas_uso_dispositivo"]:
        v[c] = v[c].fillna(NUNCA)
    v["preferente"] = (v["segmento"] == "Preferente").astype(int)
    for t in ["CELULAR", "CEDULA", "CORREO", "ALFANUMERICA"]:
        v[f"llave_{t.lower()}"] = (v["tipo_llave"] == t).astype(int)
    v["edad"] = v["edad"].fillna(v["edad"].median())
    return v


def seleccionar(v: pd.DataFrame, rango: list[str]) -> pd.DataFrame:
    return v[v["fecha"].between(*rango)]


def alertas_por_presupuesto(score: np.ndarray, tasa: float) -> np.ndarray:
    """Marca como alerta el `tasa` de transferencias con puntaje más alto (la cola que el equipo alcanza a revisar)."""
    k = max(1, int(round(len(score) * tasa)))
    corte = np.partition(score, -k)[-k]
    return score >= corte


def resumen(d: pd.DataFrame, alerta: np.ndarray, op: dict) -> dict:
    y, fraude = d["fraude"].to_numpy(), d["fraude"].to_numpy() == 1
    tipo = d["tipo_fraude"].to_numpy()
    monto = d["monto"].to_numpy()
    exito = np.where(tipo == "toma_de_cuenta", op["exito_bloqueo"]["toma_de_cuenta"],
                     np.where(tipo == "estafa", op["exito_bloqueo"]["estafa"], 0.0))
    evitado = float((monto * exito)[alerta & fraude].sum())
    falsas = int((alerta & ~fraude).sum())
    costo = alerta.sum() * op["costo_revision_alerta"] + falsas * op["costo_friccion_falsa_alarma"]
    salida = {
        "transferencias": int(len(d)), "alertas": int(alerta.sum()),
        "alertas_por_mil": round(1000 * alerta.mean(), 2),
        "fraudes": int(y.sum()), "fraudes_detectados": int((alerta & fraude).sum()),
        "recall": round(float((alerta & fraude).sum() / max(y.sum(), 1)), 4),
        "recall_valor": round(float(monto[alerta & fraude].sum() / max(monto[fraude].sum(), 1)), 4),
        "precision": round(float((alerta & fraude).sum() / max(alerta.sum(), 1)), 4),
        "falsas_alarmas": falsas,
        "perdida_evitada_millones": round(evitado / 1e6, 1),
        "costo_operacion_millones": round(costo / 1e6, 1),
        "ahorro_neto_millones": round((evitado - costo) / 1e6, 1),
    }
    for t in ["toma_de_cuenta", "estafa"]:
        f = tipo == t
        salida[f"recall_{t}"] = round(float((alerta & f).sum() / max(f.sum(), 1)), 4)
    return salida


def senales(d: pd.DataFrame) -> pd.Series:
    """Explica una alerta con hechos verificables (no con pesos del modelo): lo que un analista revisaría."""
    def fila(r):
        s = []
        if r.horas_uso_dispositivo < 24:
            s.append(f"dispositivo usado por primera vez hace {r.horas_uso_dispositivo:.1f} h")
        if r.horas_desde_cambio_sim < 72:
            s.append(f"cambio de SIM hace {r.horas_desde_cambio_sim:.0f} h")
        if r.horas_desde_cambio_clave < 24:
            s.append(f"cambio de clave hace {r.horas_desde_cambio_clave:.1f} h")
        if r.inicios_fallidos_1h > 0:
            s.append(f"{int(r.inicios_fallidos_1h)} inicios de sesión fallidos en la última hora")
        if r.reclamos_previos_destino > 0:
            s.append(f"la llave destino ya tiene {int(r.reclamos_previos_destino)} reclamos")
        if r.remitentes_destino_7d >= 2 and r.dias_llave_destino < 60:
            s.append(f"llave de {r.dias_llave_destino:.0f} días que recibió de {int(r.remitentes_destino_7d)} personas en 7 días")
        elif r.dias_llave_destino < 30:
            s.append(f"llave destino registrada hace {r.dias_llave_destino:.0f} días")
        if r.beneficiario_nuevo:
            s.append("primera vez que le envía a ese destino")
        if r.veces_promedio_cliente >= 3 and not r.sin_historia:
            s.append(f"monto {r.veces_promedio_cliente:.1f} veces su promedio")
        if r.pct_saldo >= 0.5:
            s.append(f"se lleva el {r.pct_saldo:.0%} del saldo")
        if r.madrugada:
            s.append(f"madrugada ({int(r.hora)} h)")
        if r.ciudad_distinta:
            s.append("conexión desde otra ciudad")
        if r.transf_1h_previas >= 2:
            s.append(f"{int(r.transf_1h_previas)} transferencias en la hora anterior")
        return "; ".join(s[:5])
    return d.apply(fila, axis=1)


def main() -> dict:
    cfg = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
    mc, op = cfg["modelo"], cfg["operacion"]
    conn = sqlite3.connect(BODEGA)
    v = cargar(conn)
    tr, va, te = seleccionar(v, mc["entrenamiento"]), seleccionar(v, mc["validacion"]), seleccionar(v, mc["prueba"])
    print(f"Entrenamiento {len(tr):,} ({tr['fraude'].sum()} fraudes) | Validación {len(va):,} ({va['fraude'].sum()}) "
          f"| Prueba {len(te):,} ({te['fraude'].sum()})")
    X = lambda d, cols=VARIABLES: d[cols].astype(float)  # noqa: E731

    # 1. Gradient boosting: los hiperparámetros se eligen en septiembre
    mejor, busqueda = None, []
    for lr, hojas, l2 in itertools.product([0.05, 0.1], [15, 31], [0.0, 1.0]):
        m = HistGradientBoostingClassifier(learning_rate=lr, max_leaf_nodes=hojas, l2_regularization=l2,
                                           max_iter=300, min_samples_leaf=40, random_state=7)
        m.fit(X(tr), tr["fraude"])
        ap = average_precision_score(va["fraude"], m.predict_proba(X(va))[:, 1])
        busqueda.append({"learning_rate": lr, "max_leaf_nodes": hojas, "l2": l2, "ap_validacion": round(ap, 4)})
        if mejor is None or ap > mejor[0]:
            mejor = (ap, dict(learning_rate=lr, max_leaf_nodes=hojas, l2_regularization=l2))
    params = mejor[1]
    gbm_va = HistGradientBoostingClassifier(**params, max_iter=300, min_samples_leaf=40, random_state=7).fit(X(tr), tr["fraude"])

    # 2. Regresión logística (línea base interpretable)
    lr_mod = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=3000)).fit(X(tr), tr["fraude"])

    # 3. Isolation Forest: no usa etiquetas; ¿sirve solo o como variable extra?
    iso = IsolationForest(n_estimators=300, contamination="auto", random_state=7).fit(X(tr, ANOMALIA))
    anom = lambda d: -iso.score_samples(X(d, ANOMALIA))  # noqa: E731
    tr2, va2 = tr.assign(anomalia=anom(tr)), va.assign(anomalia=anom(va))
    gbm_iso = HistGradientBoostingClassifier(**params, max_iter=300, min_samples_leaf=40, random_state=7) \
        .fit(X(tr2, VARIABLES + ["anomalia"]), tr2["fraude"])
    ap_va = {
        "reglas_actuales": round(average_precision_score(va["fraude"], va["alerta_reglas"]), 4),
        "regresion_logistica": round(average_precision_score(va["fraude"], lr_mod.predict_proba(X(va))[:, 1]), 4),
        "isolation_forest": round(average_precision_score(va["fraude"], anom(va)), 4),
        "gradient_boosting": round(mejor[0], 4),
        "gradient_boosting_mas_anomalia": round(average_precision_score(
            va2["fraude"], gbm_iso.predict_proba(X(va2, VARIABLES + ["anomalia"]))[:, 1]), 4),
    }
    suma_anomalia = ap_va["gradient_boosting_mas_anomalia"] - ap_va["gradient_boosting"] >= 0.01
    print("AP validación:", ap_va, "| la anomalía suma:" , suma_anomalia)

    # 4. Tamaño de la cola de alertas: el que más ahorra en septiembre (con el modelo entrenado hasta agosto)
    tasas = [0.001, 0.002, 0.0035, 0.005, 0.0075, 0.01, 0.015, 0.02, 0.03, 0.05]
    s_va = gbm_va.predict_proba(X(va))[:, 1]
    curva_va = [{"tasa_alertas": t, **resumen(va, alertas_por_presupuesto(s_va, t), op)} for t in tasas]
    tasa_optima = max(curva_va, key=lambda r: r["ahorro_neto_millones"])["tasa_alertas"]

    # 5. Modelo final: se reentrena con junio a septiembre y se evalúa UNA vez en octubre
    trva = pd.concat([tr, va])
    final = HistGradientBoostingClassifier(**params, max_iter=300, min_samples_leaf=40, random_state=7) \
        .fit(X(trva), trva["fraude"])
    lr_final = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=3000)).fit(X(trva), trva["fraude"])
    s_te, s_lr = final.predict_proba(X(te))[:, 1], lr_final.predict_proba(X(te))[:, 1]
    reglas_te = te["alerta_reglas"].to_numpy() == 1
    tasa_reglas = float(reglas_te.mean())
    prueba = {
        "ap": {"reglas_actuales": round(average_precision_score(te["fraude"], te["alerta_reglas"]), 4),
               "regresion_logistica": round(average_precision_score(te["fraude"], s_lr), 4),
               "isolation_forest": round(average_precision_score(te["fraude"], anom(te)), 4),
               "gradient_boosting": round(average_precision_score(te["fraude"], s_te), 4)},
        "auc_gradient_boosting": round(roc_auc_score(te["fraude"], s_te), 4),
        "reglas_actuales": resumen(te, reglas_te, op),
        "modelo_misma_cola_que_reglas": resumen(te, alertas_por_presupuesto(s_te, tasa_reglas), op),
        "logistica_misma_cola_que_reglas": resumen(te, alertas_por_presupuesto(s_lr, tasa_reglas), op),
        "modelo_cola_optima": resumen(te, alertas_por_presupuesto(s_te, tasa_optima), op),
        "curva": [{"tasa_alertas": t, **resumen(te, alertas_por_presupuesto(s_te, t), op)} for t in tasas],
    }
    # ¿Y si para las estafas se cambiara la intervención (aviso específico + espera de 30 min)?
    op_mejorada = {**op, "exito_bloqueo": {**op["exito_bloqueo"], "estafa": 0.70}}
    prueba["modelo_cola_optima_intervencion_estafa"] = resumen(te, alertas_por_presupuesto(s_te, tasa_optima), op_mejorada)

    # 6. Puntajes y señales para todas las transferencias (tablero y agente)
    v["probabilidad"] = final.predict_proba(X(v))[:, 1]
    umbral = float(np.quantile(s_te, 1 - tasa_optima))
    v["alerta_modelo"] = (v["probabilidad"] >= umbral).astype(int)
    v["puntaje"] = np.round(1000 * v["probabilidad"].rank(pct=True)).astype(int)
    candidatas = v["alerta_modelo"].eq(1) | v["alerta_reglas"].eq(1) | v["fraude"].eq(1)
    v["senales"] = ""
    v.loc[candidatas, "senales"] = senales(v[candidatas])
    salida = v[["id_transaccion", "probabilidad", "puntaje", "alerta_modelo", "senales"]].copy()
    salida["probabilidad"] = salida["probabilidad"].round(6)
    conn.executescript("""
        DROP TABLE IF EXISTS puntaje_transaccion;
        CREATE TABLE puntaje_transaccion (
            id_transaccion TEXT PRIMARY KEY REFERENCES fact_transferencia(id_transaccion),
            probabilidad   REAL NOT NULL,      -- del gradient boosting final
            puntaje        INTEGER NOT NULL,   -- 0 a 1000: percentil de riesgo
            alerta_modelo  INTEGER NOT NULL,   -- 1 si cae en la cola de alertas elegida
            senales        TEXT                -- hechos que explican la alerta
        );""")
    conn.executemany("INSERT INTO puntaje_transaccion VALUES (?, ?, ?, ?, ?)", salida.itertuples(index=False, name=None))
    conn.commit()

    # 7. Madurez de las etiquetas: cuántos días tarda el banco en enterarse de un fraude
    et = pd.read_sql("""SELECT e.tipo_fraude, e.fuente, julianday(e.ts_conocimiento) - julianday(t.ts) AS dias
                        FROM etiqueta e JOIN fact_transferencia t USING (id_transaccion)""", conn)
    madurez = {t: {f"p{q}": round(float(g["dias"].quantile(q / 100)), 1) for q in (50, 75, 90, 95)}
               for t, g in et[et["fuente"] == "reclamo"].groupby("tipo_fraude")}
    por_mes = v.groupby(v["fecha"].str[:7]).agg(transferencias=("fraude", "size"), fraudes=("fraude", "sum")) \
        .assign(por_mil=lambda d: (1000 * d["fraudes"] / d["transferencias"]).round(2)).reset_index()
    conn.close()

    importancias = None
    try:
        from sklearn.inspection import permutation_importance
        muestra = te.sample(min(len(te), 20_000), random_state=3)
        pi = permutation_importance(final, X(muestra), muestra["fraude"], scoring="average_precision",
                                    n_repeats=3, random_state=3)
        importancias = sorted([{"variable": c, "caida_ap": round(float(m), 4)} for c, m in
                               zip(VARIABLES, pi.importances_mean)], key=lambda r: -r["caida_ap"])[:12]
    except Exception:
        pass

    resultado = {"parametros_gbm": params, "busqueda": busqueda, "ap_validacion": ap_va,
                 "anomalia_suma": bool(suma_anomalia), "tasa_alertas_optima": tasa_optima,
                 "tasa_alertas_reglas": round(tasa_reglas, 5), "umbral_probabilidad": round(umbral, 5),
                 "curva_validacion": curva_va, "prueba": prueba, "madurez_etiquetas_dias": madurez,
                 "fraude_por_mes": por_mes.to_dict(orient="records"), "importancia_variables": importancias,
                 "muestras": {k: [len(d), int(d["fraude"].sum())] for k, d in [("entrenamiento", tr),
                                                                              ("validacion", va), ("prueba", te)]}}
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    ARTEFACTOS.mkdir(parents=True, exist_ok=True)
    (RESULTADOS / "metricas_modelo.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    joblib.dump({"modelo": final, "variables": VARIABLES, "umbral": umbral}, ARTEFACTOS / "modelo_fraude.joblib")
    for k in ["reglas_actuales", "modelo_misma_cola_que_reglas", "logistica_misma_cola_que_reglas", "modelo_cola_optima",
              "modelo_cola_optima_intervencion_estafa"]:
        print(f"{k:<40}", {x: prueba[k][x] for x in ["alertas_por_mil", "recall", "recall_valor", "precision",
                                                       "recall_toma_de_cuenta", "recall_estafa", "ahorro_neto_millones"]})
    print("AP prueba:", prueba["ap"], "| tasa óptima:", tasa_optima, "| madurez:", madurez)
    return resultado


if __name__ == "__main__":
    main()
