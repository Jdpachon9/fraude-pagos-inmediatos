"""Transformación: limpia cada fuente, seudonimiza lo personal, empareja reclamos y arma las etiquetas."""
from __future__ import annotations

import numpy as np
import pandas as pd

from etl.calidad import RegistroCalidad
from etl.utilidades import (a_fecha, a_numero, enmascarar_texto, hora_local_bogota, normalizar_texto, seudonimo_texto,
                            solo_digitos, telefono_10_digitos)

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def _epoch(ts: pd.Series) -> pd.Series:
    return (ts.astype("datetime64[ns]").astype("int64") // 10**9).astype("int64")


def clientes(raw: pd.DataFrame, cuentas: pd.DataFrame, corte: pd.Timestamp, registro: RegistroCalidad) -> pd.DataFrame:
    nac = a_fecha(raw["FECHA_NACIMIENTO"], ("%Y-%m-%d",))
    edad = ((corte - nac).dt.days // 365.25).astype("Int64")
    c = pd.DataFrame({
        "id_cliente": raw["ID_CLIENTE"], "edad": edad,
        "rango_edad": pd.cut(edad.astype(float), [0, 29, 44, 59, 200], labels=["18-29", "30-44", "45-59", "60+"]).astype(str),
        "ciudad": raw["CIUDAD"], "segmento": raw["SEGMENTO"], "ingreso_reportado": a_numero(raw["INGRESO_REPORTADO"]),
        "fecha_vinculacion": a_fecha(raw["FECHA_VINCULACION"], ("%d/%m/%Y",)).dt.strftime("%Y-%m-%d"),
        "documento": solo_digitos(raw["NUM_DOCUMENTO"]), "celular": telefono_10_digitos(raw["CELULAR"]),
    })
    c = c.merge(cuentas[["id_cliente", "numero_cuenta"]], on="id_cliente", how="left")
    registro.registrar("clientes", "Cédula y celular", len(c), "Se usan solo para cruzar fuentes y no entran a la bodega",
                       "la bodega identifica al cliente por su código interno")
    return c


def llaves(raw: pd.DataFrame, cli: pd.DataFrame, registro: RegistroCalidad) -> pd.DataFrame:
    ll = pd.DataFrame({"llave": raw["llave"], "tipo_llave": normalizar_texto(raw["tipo"]),
                       "entidad": raw["entidad"], "fecha_registro": raw["fecha_registro"]})
    dup = ll.duplicated("llave")
    registro.registrar("llaves", "Llaves repetidas en el directorio", dup.sum(), "Se conserva la primera")
    ll = ll[~dup].copy()
    ll["es_interna"] = (ll["entidad"] == "BANCO_EJEMPLO").astype(int)
    titular = dict(zip(cli["celular"], cli["id_cliente"]))
    ll["id_cliente_titular"] = np.where(ll["es_interna"] == 1, ll["llave"].map(titular), None)
    ll["id_llave"] = seudonimo_texto(ll["llave"])
    registro.registrar("llaves", "Llaves (celulares, cédulas, correos)", len(ll), "Se reemplazan por un hash",
                       "la bodega no guarda el valor de la llave")
    return ll


def transferencias(raw: pd.DataFrame, cuentas: pd.DataFrame, ll: pd.DataFrame, alertas: pd.DataFrame,
                   registro: RegistroCalidad) -> pd.DataFrame:
    t = raw.copy()
    dup = t.duplicated(subset=[c for c in t.columns if c != "_archivo"])
    registro.registrar("transferencias", "Retransmisiones (misma transacción dos veces)", dup.sum(), "Se elimina la copia")
    t = t[~dup]
    utc = t["fecha_hora"].str.endswith("Z")
    registro.registrar("transferencias", "Horas en UTC mezcladas con hora de Bogotá", utc.sum(),
                       "Todo se convierte a hora de Bogotá", "un componente del switch registra en UTC")
    ts = hora_local_bogota(t["fecha_hora"])
    texto = t["monto"].map(lambda x: isinstance(x, str))
    registro.registrar("transferencias", "Montos como texto con formato colombiano", texto.sum(), "Se convierten a número")
    monto = a_numero(t["monto"].astype(str))
    malos = ts.isna() | monto.isna() | (monto <= 0)
    registro.apartar("transferencias", t[malos], "fecha_o_monto_invalido")
    registro.registrar("transferencias", "Fecha o monto inválido", malos.sum(), "Cuarentena")
    cuenta_cliente = dict(zip(cuentas["numero_cuenta"], cuentas["id_cliente"]))
    out = pd.DataFrame({
        "id_transaccion": t["id"], "ts_dt": ts, "id_cliente": t["cuenta_origen"].map(cuenta_cliente),
        "llave": t["llave"], "monto": monto, "saldo_antes": pd.to_numeric(t["saldo_disponible"], errors="coerce"),
        "canal": t["canal"], "id_dispositivo": t["dispositivo"], "ciudad_ip": t["ciudad_ip"],
        "descripcion": enmascarar_texto(t["descripcion"]), "estado": t["estado"],
    })[~malos.to_numpy()]
    sin_cuenta = out["id_cliente"].isna()
    registro.apartar("transferencias", out[sin_cuenta], "cuenta_origen_desconocida")
    registro.registrar("transferencias", "Cuenta de origen que no está en el maestro", sin_cuenta.sum(), "Cuarentena")
    out = out[~sin_cuenta]
    id_llave = dict(zip(ll["llave"], ll["id_llave"]))
    out["id_llave_destino"] = out["llave"].map(id_llave)
    sin_llave = out["id_llave_destino"].isna()
    registro.registrar("transferencias", "Llave destino que no está en el directorio", sin_llave.sum(), "Cuarentena")
    registro.apartar("transferencias", out[sin_llave], "llave_desconocida")
    out = out[~sin_llave].copy()
    con_texto = enmascarar_texto(raw["descripcion"]).str.contains(r"\[NÚMERO\]|\[CORREO\]", regex=True).sum()
    registro.registrar("transferencias", "Descripciones con números o correos", con_texto, "Se tapan antes de guardar")

    out["ts"] = out["ts_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
    out["ts_epoch"] = _epoch(out["ts_dt"])
    out["fecha"] = out["ts_dt"].dt.strftime("%Y-%m-%d")
    out["hora"] = out["ts_dt"].dt.hour
    a = alertas.drop_duplicates("id_transaccion").set_index("id_transaccion")
    out["reglas_disparadas"] = out["id_transaccion"].map(a["reglas_disparadas"])
    out["alerta_reglas"] = out["reglas_disparadas"].notna().astype(int)
    out["resultado_revision"] = out["id_transaccion"].map(a["resultado_revision"])
    registro.contar("transferencias", "limpias", len(out))
    return out.drop(columns=["llave", "ts_dt"]).sort_values("ts_epoch").reset_index(drop=True)


def eventos(raw: pd.DataFrame, ids: set, registro: RegistroCalidad) -> pd.DataFrame:
    ts = a_fecha(raw["FECHA_HORA"], ("%Y-%m-%d %H:%M:%S",))
    e = pd.DataFrame({"ts": ts.dt.strftime("%Y-%m-%d %H:%M:%S"), "ts_epoch": _epoch(ts), "id_cliente": raw["ID_CLIENTE"],
                      "evento": normalizar_texto(raw["EVENTO"]), "id_dispositivo": raw["ID_DISPOSITIVO"],
                      "ciudad": raw["CIUDAD_IP"]})
    fuera = ~e["id_cliente"].isin(ids)
    registro.registrar("eventos", "Eventos de clientes que no existen", fuera.sum(), "Se descartan")
    return e[~fuera]


def sims(raw: pd.DataFrame, cli: pd.DataFrame, registro: RegistroCalidad) -> pd.DataFrame:
    cel = telefono_10_digitos(raw["numero"])
    formatos = (~raw["numero"].str.fullmatch(r"\d{10}")).sum()
    registro.registrar("sims", "Celulares en formatos distintos (+57, paréntesis, guiones)", formatos,
                       "Se dejan los 10 dígitos para cruzar con el cliente")
    ts = a_fecha(raw["fecha_hora_cambio"], ("%d/%m/%Y %H:%M",))
    s = pd.DataFrame({"ts": ts.dt.strftime("%Y-%m-%d %H:%M:%S"), "ts_epoch": _epoch(ts),
                      "id_cliente": cel.map(dict(zip(cli["celular"], cli["id_cliente"]))), "operador": raw["operador"]})
    sin = s["id_cliente"].isna()
    registro.registrar("sims", "Avisos de SIM de números que no son clientes", sin.sum(), "Se descartan")
    return s[~sin]


def reclamos(raw: pd.DataFrame, cli: pd.DataFrame, tx: pd.DataFrame, registro: RegistroCalidad) -> pd.DataFrame:
    doc = solo_digitos(raw["Documento cliente"])
    r = pd.DataFrame({"radicado": raw["Radicado"], "ts_dt": a_fecha(raw["Fecha radicación"], ("%Y-%m-%d %H:%M",)),
                      "id_cliente": doc.map(dict(zip(cli["documento"], cli["id_cliente"]))),
                      "id_transaccion": raw["ID transacción"].replace("", pd.NA),
                      "fecha_tx": raw["Fecha transacción"], "monto": a_numero(raw["Monto reclamado"]),
                      "tipo": raw["Tipo"], "resultado": raw["Resultado investigación"]})
    r["emparejado_por"] = np.where(r["id_transaccion"].notna(), "id", None)
    sin_id = r["id_transaccion"].isna()
    # Reclamo sin ID: se busca la transacción del mismo cliente, el mismo día y por el mismo monto
    clave = tx.assign(k=tx["id_cliente"] + "|" + tx["fecha"] + "|" + tx["monto"].round(0).astype("int64").astype(str))
    unicas = clave.drop_duplicates("k", keep=False).set_index("k")["id_transaccion"]
    k = r["id_cliente"] + "|" + r["fecha_tx"] + "|" + r["monto"].round(0).astype("Int64").astype(str)
    hallado = sin_id & k.map(unicas).notna()
    r.loc[hallado, "id_transaccion"] = k[hallado].map(unicas)
    r.loc[hallado, "emparejado_por"] = "cliente+fecha+monto"
    registro.registrar("reclamos", "Reclamos sin ID de transacción", sin_id.sum(),
                       f"Se emparejan por cliente, fecha y monto ({int(hallado.sum())} recuperados)")
    perdido = r["id_transaccion"].isna()
    registro.apartar("reclamos", r[perdido], "sin_transaccion")
    r = r[~perdido].copy()
    r["ts"] = r["ts_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
    r["ts_epoch"] = _epoch(r["ts_dt"])
    return r[["radicado", "ts", "ts_epoch", "id_cliente", "id_transaccion", "tipo", "resultado", "emparejado_por"]]


def etiquetas(tx: pd.DataFrame, rec: pd.DataFrame, registro: RegistroCalidad) -> pd.DataFrame:
    """Fraude = lo confirmó la revisión de una alerta o la investigación de un reclamo."""
    rev = tx[tx["resultado_revision"].fillna("").str.startswith("BLOQUEADA")]
    e1 = pd.DataFrame({"id_transaccion": rev["id_transaccion"], "fraude": 1,
                       "tipo_fraude": np.where(rev["resultado_revision"].str.contains("toma"), "toma_de_cuenta", "estafa"),
                       "fuente": "revision", "ts_conocimiento": rev["ts"]})
    conf = rec[rec["resultado"] == "Fraude confirmado"]
    e2 = pd.DataFrame({"id_transaccion": conf["id_transaccion"], "fraude": 1,
                       "tipo_fraude": np.where(conf["tipo"].str.contains("reconozco"), "toma_de_cuenta", "estafa"),
                       "fuente": "reclamo", "ts_conocimiento": conf["ts"]})
    e = pd.concat([e1, e2]).sort_values("ts_conocimiento").drop_duplicates("id_transaccion")
    registro.registrar("etiquetas", "Fraudes confirmados", len(e), "Etiqueta = 1",
                       f"{len(e1)} frenados en revisión y {len(e2)} por reclamo")
    abiertos = (rec["resultado"] == "En investigación").sum()
    registro.registrar("etiquetas", "Reclamos aún en investigación", abiertos, "Todavía no cuentan como fraude",
                       "por eso noviembre queda fuera de la evaluación")
    return e


def fechas(desde: str, hasta: str) -> pd.DataFrame:
    d = pd.date_range(desde, hasta, freq="D")
    return pd.DataFrame({"fecha": d.strftime("%Y-%m-%d"), "anio": d.year, "mes": d.month, "dia": d.day,
                         "dia_semana": d.dayofweek, "nombre_dia": [DIAS[i] for i in d.dayofweek],
                         "fin_de_semana": (d.dayofweek >= 5).astype(int),
                         "dia_de_pago": np.isin(d.day, [1, 2, 15, 16, 30, 31]).astype(int)})


def transformar_todo(crudos: dict, registro: RegistroCalidad, cfg: dict) -> dict[str, pd.DataFrame]:
    corte = pd.Timestamp(cfg["periodo"]["hasta"])
    cli = clientes(crudos["clientes"], crudos["cuentas"], corte, registro)
    ll = llaves(crudos["llaves"], cli, registro)
    tx = transferencias(crudos["transferencias"], crudos["cuentas"], ll, crudos["alertas"], registro)
    ev = eventos(crudos["eventos"], set(cli["id_cliente"]), registro)
    sm = sims(crudos["sims"], cli, registro)
    rc = reclamos(crudos["reclamos"], cli, tx, registro)
    et = etiquetas(tx, rc, registro)
    usadas = set(tx["id_llave_destino"])
    ll = ll[ll["id_llave"].isin(usadas) | (ll["es_interna"] == 1)]
    cer = crudos["cerradas"].drop(columns="_archivo")
    return {
        "dim_fecha": fechas(cfg["periodo"]["desde"], cfg["periodo"]["hasta"]),
        "dim_cliente": cli.drop(columns=["documento", "celular"]),
        "dim_llave": ll[["id_llave", "tipo_llave", "entidad", "fecha_registro", "es_interna", "id_cliente_titular"]],
        "fact_transferencia": tx[["id_transaccion", "ts", "ts_epoch", "fecha", "hora", "id_cliente", "id_llave_destino",
                                  "monto", "saldo_antes", "canal", "id_dispositivo", "ciudad_ip", "descripcion", "estado",
                                  "reglas_disparadas", "alerta_reglas", "resultado_revision"]],
        "fact_evento_seguridad": ev, "fact_cambio_sim": sm, "fact_reclamo": rc, "etiqueta": et,
        "cuenta_cerrada": cer,
    }
