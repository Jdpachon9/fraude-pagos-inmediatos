"""
Construye el tablero (docs/index.html): una sola página, sin dependencias externas, lista para GitHub Pages.
Toma las cifras de resultados/cifras.json y escribe los textos con esos mismos números.

Uso:  python -m tablero.construir
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

RAIZ = Path(__file__).resolve().parents[1]


def pct(v: float, d: int = 0) -> str:
    return f"{v * 100:.{d}f} %".replace(".", ",")


def miles(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


def millones(v: float, d: int = 1) -> str:
    return "$" + f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".") + " M"


def textos(c: dict) -> dict:
    p = c["modelo"]["prueba"]
    reglas, modelo = p["reglas_actuales"], p["modelo_misma_cola_que_reglas"]
    optima, intervencion = p["modelo_cola_optima"], p["modelo_cola_optima_intervencion_estafa"]
    n, mu, red = c["niveles"], c["mulas"], c["red"]
    r1 = next(x for x in c["reglas_motor"] if x["regla"] == "R1")
    nov = c["por_mes"]["noviembre"]
    umbral = f"{n['umbral']:.2f}".replace(".", ",")
    fr = c["frenadas_al_llamar"]["estafa"]
    pend = sum(nov[k]["reclamos_en_investigacion"] for k in nov)
    extra = modelo["ahorro_neto_millones"] - reglas["ahorro_neto_millones"]
    return {
        "subtitulo": (f"{miles(c['volumen']['transferencias'])} transferencias de {miles(c['volumen']['clientes'])} clientes "
                      f"entre mayo y noviembre de 2026, con {miles(c['volumen']['fraudes_conocidos'])} fraudes confirmados "
                      f"({millones(c['volumen']['valor_fraude_millones'], 0)}). Corte: 30 de noviembre."),
        "texto_mes": (f"Con lo que se sabe hoy, noviembre parece el mejor mes del año. No lo es: hay {pend} reclamos en "
                      f"investigación y faltan los que todavía no llegan. La línea punteada estima cómo cerrará el mes."),
        "texto_reglas": (f"El motor actual alerta por montos, horas y velocidad. La regla R1 ({r1['descripcion'].lower()}) "
                         f"produce {miles(r1['alertas'])} alertas y solo {pct(r1['precision'], 1)} son fraude: el equipo "
                         f"gasta casi todo su tiempo llamando a clientes que no tenían nada raro."),
        "texto_modelo": (f"Un modelo de gradient boosting con {c['modelo']['n_variables']} variables, calculadas "
                         f"solo con lo que se sabía antes de cada transferencia. Se entrenó con junio a septiembre y se "
                         f"evaluó una sola vez en octubre, un mes que nunca vio."),
        "texto_mulas": (f"{mu['regla']} No hay etiquetas suficientes para un modelo, así que se usa una regla transparente "
                        f"y se mide contra las cuentas que el banco terminó cerrando."),
        "decisiones": [
            {"titulo": "Cambiar las reglas por el modelo, sin aumentar la carga del equipo.",
             "texto": (f" Con las mismas {miles(reglas['alertas'])} alertas de octubre, el modelo detecta "
                       f"{pct(modelo['recall'])} de los fraudes (las reglas, {pct(reglas['recall'])}) y "
                       f"{pct(modelo['recall_valor'])} del valor. Son {millones(extra)} más de ahorro neto al mes. "
                       f"El primer paso no espera al modelo: apagar R1, que produce casi todas las alertas con "
                       f"{pct(r1['precision'], 1)} de acierto.")},
            {"titulo": "Atender la cola en dos niveles.",
             "texto": (f" Las alertas con probabilidad de {umbral} o más fueron fraude "
                       f"{pct(n['validacion']['fraude_nivel_alto'])} de las veces en septiembre y "
                       f"{pct(n['prueba']['fraude_nivel_alto'])} en octubre: se bloquean y se contacta al cliente de inmediato. "
                       f"El resto ({miles(n['prueba']['nivel_bajo'])} alertas en octubre, {pct(n['prueba']['fraude_nivel_bajo'])} "
                       f"de fraude, casi todo estafas) va a investigación, donde el agente de IA prepara la evidencia.")},
            {"titulo": "En la estafa, el problema ya no es detectar: es convencer a la víctima.",
             "texto": (f" El modelo ya encuentra más de la mitad de las estafas, pero de las {fr['alertadas']} que alertaron "
                       f"las reglas solo {fr['frenadas']} se frenaron al llamar: la víctima, convencida, confirma que quiere "
                       f"enviar (los cálculos usan un 40 % prudente). Una pausa de 30 minutos con "
                       f"preguntas específicas para beneficiarios nuevos con llaves recientes, priorizando a los mayores "
                       f"de 60, vale {millones(intervencion['ahorro_neto_millones'] - optima['ahorro_neto_millones'])} "
                       f"al mes si sube el éxito al 70 %. Se prueba primero con un grupo de control.")},
            {"titulo": "Cerrar antes las cuentas mula propias.",
             "texto": (f" Una regla de puntos marca {mu['cerradas_que_la_regla_marca']} de las {mu['cerradas_por_el_banco']} "
                       f"cuentas que el banco cerró, una mediana de {mu['dias_de_adelanto_mediana']:.0f} días antes. "
                       f"Hoy hay {red['abiertas']['cuentas']} cuentas marcadas abiertas que recibieron "
                       f"{millones(red['abiertas']['recibido_millones'])}: revisarlas esta semana.")},
            {"titulo": "Medir con rezago y acelerar los reclamos.",
             "texto": (f" Las estafas se reclaman con una mediana de {str(c['modelo']['madurez_etiquetas_dias']['estafa']['p50']).replace('.', ',')} "
                       f"días: evaluar el mes en curso subestima el fraude y premia al modelo equivocado. Y como la señal que "
                       f"más pesa son los reclamos previos contra la llave destino, cada reclamo que llega antes protege a "
                       f"los siguientes clientes: botón de reporte en la app y llaves reportadas compartidas con otras entidades.")},
        ],
    }


def con_huellas(html: str) -> str:
    """La política de seguridad de la página solo admite los programas que trae escritos. Aquí se anota la huella de cada uno,
    de modo que siempre corresponda a lo que quedó en el archivo."""
    programas = re.findall(r"<script>(.*?)</script>", html, re.S)
    huellas = (base64.b64encode(hashlib.sha256(p.encode("utf-8")).digest()).decode() for p in programas)
    return html.replace("@HUELLAS@", " ".join(f"'sha256-{h}'" for h in huellas))


def main() -> Path:
    c = json.loads((RAIZ / "resultados" / "cifras.json").read_text(encoding="utf-8"))
    t = textos(c)
    datos = {k: c[k] for k in ["periodo", "volumen", "por_mes", "madurez", "por_hora", "por_edad", "modelo",
                               "simulador", "niveles", "mulas", "red", "agente", "reglas_motor"]}
    env = Environment(loader=FileSystemLoader(RAIZ / "tablero"), autoescape=True)
    html = env.get_template("plantilla.html").render(
        datos_json=json.dumps(datos, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("</", "<\\/"),
        graficos_js=(RAIZ / "tablero" / "graficos.js").read_text(encoding="utf-8"), **t)
    destino = RAIZ / "docs" / "index.html"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(con_huellas(html), encoding="utf-8")
    print(f"Tablero: {destino.relative_to(RAIZ)} ({len(html) / 1024:.0f} KB)")
    return destino


if __name__ == "__main__":
    main()
