"""
Orquestador del ETL: extraer -> transformar -> cargar, con reporte de calidad.

Uso:  python -m etl.pipeline
"""
from __future__ import annotations

import time
from pathlib import Path

import yaml

from etl import cargar, extraer, transformar
from etl.calidad import RegistroCalidad

RAIZ = Path(__file__).resolve().parents[1]
CRUDOS = RAIZ / "datos" / "crudos"
BODEGA = RAIZ / "bodega" / "fraude.db"


def ejecutar(ruta_bodega: Path = BODEGA, carpeta_crudos: Path = CRUDOS) -> dict[str, int]:
    cfg = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
    registro = RegistroCalidad()
    t0 = time.perf_counter()

    print("1/3 Extrayendo fuentes…")
    crudos = extraer.todo(carpeta_crudos, registro)
    print("2/3 Limpiando y transformando…")
    tablas = transformar.transformar_todo(crudos, registro, cfg)
    print("3/3 Cargando la bodega…")
    conteos = cargar.cargar_todo(tablas, ruta_bodega, RAIZ / "sql")
    for tabla, n in conteos.items():
        registro.contar("bodega", tabla, n)
    registro.guardar(RAIZ / "reportes", RAIZ / "datos" / "cuarentena")

    print(f"Listo en {time.perf_counter() - t0:.1f} s. Bodega: {ruta_bodega.relative_to(RAIZ)}")
    for tabla, n in conteos.items():
        print(f"  {tabla:<22} {n:>9,}")
    return conteos


if __name__ == "__main__":
    ejecutar()
