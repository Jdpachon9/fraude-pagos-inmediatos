"""Extracción: lee cada fuente como llega (todo como texto) y anota de qué archivo salió cada fila."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from etl.calidad import RegistroCalidad


def _csv(ruta: Path) -> pd.DataFrame:
    return pd.read_csv(ruta, dtype=str, keep_default_na=False, encoding="utf-8").assign(_archivo=ruta.name)


def transferencias(carpeta: Path, registro: RegistroCalidad) -> pd.DataFrame:
    """Un JSON Lines por día; el destino viene anidado: {'destino': {'llave': ..., 'entidad': ...}}."""
    filas, malas = [], 0
    for ruta in sorted((carpeta / "switch").glob("transferencias_*.jsonl")):
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if not linea.strip():
                continue
            try:
                r = json.loads(linea)
            except json.JSONDecodeError:
                malas += 1
                continue
            d = r.pop("destino", {}) or {}
            filas.append(r | {"tipo_llave": d.get("tipo_llave"), "llave": d.get("llave"),
                              "entidad_destino": d.get("entidad"), "_archivo": ruta.name})
    registro.registrar("transferencias", "Líneas JSON ilegibles", malas, "Se descartan")
    df = pd.DataFrame(filas)
    registro.contar("transferencias", "leídas", len(df))
    return df


def todo(carpeta: Path, registro: RegistroCalidad) -> dict[str, pd.DataFrame]:
    crudos = {
        "clientes": _csv(carpeta / "nucleo" / "clientes.csv"),
        "cuentas": _csv(carpeta / "nucleo" / "cuentas.csv"),
        "llaves": _csv(carpeta / "directorio" / "llaves.csv"),
        "transferencias": transferencias(carpeta, registro),
        "eventos": _csv(carpeta / "seguridad" / "eventos_sesion.csv"),
        "sims": _csv(carpeta / "operadores" / "cambios_sim.csv"),
        "reclamos": pd.read_excel(carpeta / "reclamos" / "reclamos_transferencias.xlsx", dtype=str).fillna(""),
        "alertas": _csv(carpeta / "reglas" / "alertas_motor.csv"),
        "cerradas": _csv(carpeta / "investigaciones" / "cuentas_cerradas.csv"),
    }
    for nombre, df in crudos.items():
        if nombre != "transferencias":
            registro.contar(nombre, "leídas", len(df))
    return crudos
