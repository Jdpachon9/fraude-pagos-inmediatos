"""La bodega cuadra, no guarda datos personales y sus variables no miran el futuro."""
import re
from pathlib import Path

import pandas as pd
import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))


def test_integridad_referencial(conn):
    huerfanas = conn.execute("""SELECT
        (SELECT COUNT(*) FROM fact_transferencia t LEFT JOIN dim_cliente c USING (id_cliente) WHERE c.id_cliente IS NULL),
        (SELECT COUNT(*) FROM fact_transferencia t LEFT JOIN dim_llave l ON l.id_llave = t.id_llave_destino WHERE l.id_llave IS NULL),
        (SELECT COUNT(*) FROM fact_reclamo r LEFT JOIN fact_transferencia t USING (id_transaccion) WHERE t.id_transaccion IS NULL),
        (SELECT COUNT(*) FROM etiqueta e LEFT JOIN fact_transferencia t USING (id_transaccion) WHERE t.id_transaccion IS NULL)""").fetchone()
    assert huerfanas == (0, 0, 0, 0)


def test_fechas_dentro_del_periodo_y_en_hora_de_bogota(conn):
    desde, hasta, horas = conn.execute("SELECT MIN(fecha), MAX(fecha), COUNT(DISTINCT hora) FROM fact_transferencia").fetchone()
    assert desde >= CONFIG["periodo"]["desde"] and hasta <= CONFIG["periodo"]["hasta"] and horas == 24
    assert conn.execute("SELECT COUNT(*) FROM fact_transferencia WHERE ts LIKE '%Z' OR ts LIKE '%T%'").fetchone()[0] == 0


def test_sin_datos_personales(conn):
    columnas = {r[1] for r in conn.execute("PRAGMA table_info(dim_cliente)")}
    assert not columnas & {"documento", "celular", "cedula", "nombre"}
    llaves = [r[0] for r in conn.execute("SELECT id_llave FROM dim_llave LIMIT 5000")]
    assert all(re.fullmatch(r"[0-9a-f]{16}", x) for x in llaves)
    textos = " ".join(r[0] or "" for r in conn.execute("SELECT descripcion FROM fact_transferencia"))
    assert not re.search(r"\d{7,}", textos) and "@" not in textos


def test_la_etiqueta_llega_despues_del_hecho(conn):
    assert conn.execute("SELECT COUNT(*) FROM etiqueta e JOIN fact_transferencia t USING (id_transaccion) "
                        "WHERE e.ts_conocimiento < t.ts").fetchone()[0] == 0


@pytest.fixture(scope="module")
def muestra_variables(conn):
    ids = pd.read_sql("SELECT id_transaccion FROM fact_transferencia ORDER BY RANDOM() LIMIT 150", conn)["id_transaccion"]
    lista = ",".join(f"'{i}'" for i in ids)
    v = pd.read_sql(f"SELECT * FROM variables_transaccion WHERE id_transaccion IN ({lista})", conn)
    t = pd.read_sql("SELECT id_transaccion, ts_epoch, id_cliente, id_llave_destino FROM fact_transferencia", conn)
    r = pd.read_sql("SELECT r.ts_epoch, t.id_llave_destino FROM fact_reclamo r JOIN fact_transferencia t USING (id_transaccion)", conn)
    return v, t, r


def test_variables_en_su_momento(muestra_variables):
    """Se recalculan a mano, con pandas, usando solo lo anterior a cada transferencia: deben coincidir con el SQL."""
    v, t, r = muestra_variables
    por_cliente = dict(tuple(t.groupby("id_cliente")))
    for _, f in v.iterrows():
        h = por_cliente[f["id_cliente"]]
        antes = h[h["ts_epoch"] < f["ts_epoch"]]
        assert f["transf_24h_previas"] == (antes["ts_epoch"] >= f["ts_epoch"] - 86400).sum()
        assert f["transf_1h_previas"] == (antes["ts_epoch"] >= f["ts_epoch"] - 3600).sum()
        nuevo = not (antes["id_llave_destino"] == f["id_llave_destino"]).any()
        assert f["beneficiario_nuevo"] == int(nuevo) or (h["ts_epoch"] == f["ts_epoch"]).sum() > 1
        reclamos = ((r["id_llave_destino"] == f["id_llave_destino"]) & (r["ts_epoch"] < f["ts_epoch"])).sum()
        assert f["reclamos_previos_destino"] == reclamos


def test_vistas_y_preguntas_corren(conn):
    for vista in ["v_resumen_diario", "v_fraude_por_hora", "v_desempeno_reglas", "v_cuentas_internas", "v_llaves_destino"]:
        assert conn.execute(f"SELECT COUNT(*) FROM {vista}").fetchone()[0] > 0
    texto = (RAIZ / "sql" / "04_preguntas_negocio.sql").read_text(encoding="utf-8")
    consultas = [q for q in re.split(r";\s*\n", texto) if re.search(r"\bSELECT\b", q, re.I)]
    assert len(consultas) >= 10
    for q in consultas:
        assert conn.execute(q).fetchall(), q[:80]
