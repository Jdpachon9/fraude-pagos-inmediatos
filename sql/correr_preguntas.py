"""
Corre las preguntas de negocio de sql/04_preguntas_negocio.sql e imprime cada resultado.

Uso:  python -m sql.correr_preguntas            (todas)
      python -m sql.correr_preguntas P04 P05    (solo algunas)
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]


def leer_preguntas(ruta: Path = RAIZ / "sql" / "04_preguntas_negocio.sql") -> dict[str, tuple[str, str]]:
    """Devuelve {código: (pregunta, consulta)} partiendo el archivo por los encabezados '-- Pxx.'."""
    texto = ruta.read_text(encoding="utf-8")
    bloques = re.split(r"\n(?=-- P\d{2}\.)", texto)
    preguntas = {}
    for b in bloques:
        m = re.match(r"-- (P\d{2})\. (.+?)\n(.*)", b, flags=re.S)
        if not m:
            continue
        codigo, titulo, resto = m.groups()
        lineas = resto.splitlines()
        extra = [l[3:] for l in lineas if l.startswith("--  ")]
        consulta = "\n".join(l for l in lineas if not l.startswith("--")).strip().rstrip(";")
        preguntas[codigo] = (" ".join([titulo.strip()] + [e.strip() for e in extra]), consulta)
    return preguntas


def main(codigos: list[str]) -> None:
    conn = sqlite3.connect(f"file:{RAIZ / 'bodega' / 'fraude.db'}?mode=ro", uri=True)
    pd.set_option("display.width", 160)
    pd.set_option("display.max_columns", 20)
    for codigo, (pregunta, consulta) in leer_preguntas().items():
        if codigos and codigo not in codigos:
            continue
        print(f"\n{codigo}. {pregunta}\n" + "-" * 100)
        print(pd.read_sql(consulta, conn).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1:])
