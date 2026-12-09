"""El modelo se evaluó como se debe (por tiempo, sin noviembre) y sus cifras sostienen lo que dice el informe."""
import json
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))


def metricas(bodega):
    return json.loads((RAIZ / "resultados" / "metricas_modelo.json").read_text(encoding="utf-8"))


def test_cortes_por_tiempo_sin_traslape():
    m = CONFIG["modelo"]
    assert m["calentamiento"][1] < m["entrenamiento"][0] <= m["entrenamiento"][1] < m["validacion"][0]
    assert m["validacion"][1] < m["prueba"][0] and m["prueba"][1] < "2026-11-01"   # noviembre: etiquetas inmaduras


def test_el_modelo_supera_a_las_reglas(bodega):
    p = metricas(bodega)["prueba"]
    assert p["ap"]["gradient_boosting"] > 0.45 and p["ap"]["gradient_boosting"] > 20 * p["ap"]["reglas_actuales"]
    reglas, modelo = p["reglas_actuales"], p["modelo_misma_cola_que_reglas"]
    assert modelo["alertas"] == reglas["alertas"]                    # comparación justa: misma carga para el equipo
    assert modelo["recall"] > 3 * reglas["recall"] and modelo["ahorro_neto_millones"] > reglas["ahorro_neto_millones"]


def test_la_anomalia_no_se_adopta_si_no_suma(bodega):
    m = metricas(bodega)
    suma = m["ap_validacion"]["gradient_boosting_mas_anomalia"] > m["ap_validacion"]["gradient_boosting"]
    assert m["anomalia_suma"] is suma


def test_puntajes_y_cola(conn):
    minimo, maximo, tasa = conn.execute("SELECT MIN(puntaje), MAX(puntaje), AVG(alerta_modelo) FROM puntaje_transaccion "
                                        "JOIN fact_transferencia USING (id_transaccion) "
                                        "WHERE fecha BETWEEN '2026-09-01' AND '2026-10-31'").fetchone()
    assert 0 <= minimo and maximo <= 1000 and 0.005 < tasa < 0.02


def test_regla_de_mulas_se_adelanta_al_banco(bodega):
    m = json.loads((RAIZ / "resultados" / "mulas.json").read_text(encoding="utf-8"))
    assert m["cerradas_que_la_regla_marca"] / m["cerradas_por_el_banco"] >= 0.9
    assert m["dias_de_adelanto_mediana"] > 7
