"""Las pruebas usan la bodega construida por `make todo`. Si no existe, la construyen una vez."""
from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
BODEGA = RAIZ / "bodega" / "fraude.db"
sys.path.insert(0, str(RAIZ))


PASOS = [["datos.generar_datos"], ["etl.pipeline"], ["modelo.entrenar"], ["modelo.mulas"],
         ["agente.evaluar", "--sin-ia"], ["analisis.cifras"], ["tablero.construir"]]


def _completa() -> bool:
    if not BODEGA.exists():
        return False
    with sqlite3.connect(BODEGA) as c:
        return c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'puntaje_transaccion'").fetchone()[0] == 1


@pytest.fixture(scope="session")
def bodega() -> Path:
    if not _completa():   # sin bodega se corre todo; si el ETL la reconstruyó, desde el modelo en adelante
        desde = 0 if not (RAIZ / "datos" / "crudos").exists() else (1 if not BODEGA.exists() else 2)
        for paso in PASOS[desde:]:
            subprocess.run([sys.executable, "-m", *paso], cwd=RAIZ, check=True)
    return BODEGA


@pytest.fixture(scope="session")
def conn(bodega):
    c = sqlite3.connect(f"file:{bodega}?mode=ro", uri=True)
    yield c
    c.close()
