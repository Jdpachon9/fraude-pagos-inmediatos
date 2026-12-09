"""Carga: crea la bodega SQLite desde los scripts SQL y la llena en orden de dependencias."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ORDEN = ["dim_fecha", "dim_cliente", "dim_llave", "fact_transferencia", "fact_evento_seguridad", "fact_cambio_sim",
         "fact_reclamo", "etiqueta", "cuenta_cerrada"]


def conectar(ruta: Path, solo_lectura: bool = False) -> sqlite3.Connection:
    if solo_lectura:
        return sqlite3.connect(f"file:{ruta}?mode=ro", uri=True)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(ruta)


def ejecutar_script(conn: sqlite3.Connection, ruta_sql: Path) -> None:
    conn.executescript(ruta_sql.read_text(encoding="utf-8"))


def _a_python(df: pd.DataFrame) -> list[tuple]:
    """Convierte NA/NaN de pandas en None para que SQLite guarde NULL."""
    limpio = df.astype(object).where(df.notna(), None)
    return list(limpio.itertuples(index=False, name=None))


def cargar_tabla(conn: sqlite3.Connection, tabla: str, df: pd.DataFrame) -> int:
    columnas = ", ".join(df.columns)
    marcas = ", ".join("?" for _ in df.columns)
    conn.executemany(f"INSERT INTO {tabla} ({columnas}) VALUES ({marcas})", _a_python(df))
    return len(df)


def cargar_todo(tablas: dict[str, pd.DataFrame], ruta_bodega: Path, carpeta_sql: Path) -> dict[str, int]:
    if ruta_bodega.exists():
        ruta_bodega.unlink()
    conn = conectar(ruta_bodega)
    try:
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA synchronous = OFF")
        ejecutar_script(conn, carpeta_sql / "01_esquema.sql")
        conteos = {}
        with conn:
            for tabla in ORDEN:
                conteos[tabla] = cargar_tabla(conn, tabla, tablas[tabla])
        problemas = conn.execute("PRAGMA foreign_key_check").fetchall()
        if problemas:
            raise ValueError(f"La bodega quedó con {len(problemas)} llaves foráneas rotas: {problemas[:5]}")
        for script in ["02_variables.sql", "03_vistas.sql"]:
            if (carpeta_sql / script).exists():
                ejecutar_script(conn, carpeta_sql / script)
        conn.execute("ANALYZE")
        conn.commit()
        return conteos
    finally:
        conn.close()
