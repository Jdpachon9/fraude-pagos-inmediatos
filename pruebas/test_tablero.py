"""El tablero es un solo archivo, sin recursos externos, con datos válidos y textos que cuadran con las cifras."""
import json
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_tablero_autocontenido(bodega):
    html = (RAIZ / "docs" / "index.html").read_text(encoding="utf-8")
    assert not re.search(r'<script[^>]+src=|<link[^>]+href="http', html)      # funciona sin internet
    datos = json.loads(re.search(r'<script id="datos" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert {"por_mes", "modelo", "simulador", "red", "agente"} <= set(datos)
    assert "NaN" not in json.dumps(datos)
    assert html.count("<section>") == 8


def test_textos_con_las_cifras_del_modelo(bodega):
    html = (RAIZ / "docs" / "index.html").read_text(encoding="utf-8")
    c = json.loads((RAIZ / "resultados" / "cifras.json").read_text(encoding="utf-8"))
    m = c["modelo"]["prueba"]["modelo_misma_cola_que_reglas"]
    assert f"{m['recall'] * 100:.0f} % de los fraudes" in html
    assert f"{c['mulas']['cerradas_que_la_regla_marca']} de las {c['mulas']['cerradas_por_el_banco']}" in html
