"""Funciones de limpieza reutilizables: números en formato colombiano, fechas, textos y seudónimos."""
from __future__ import annotations

import hashlib
import os
import unicodedata

import numpy as np
import pandas as pd

SAL_SEUDONIMO = os.environ.get("SAL_SEUDONIMO", "sal-de-demostracion")  # en producción vive en un gestor de secretos


def a_numero(serie: pd.Series) -> pd.Series:
    """Convierte textos como '$12.500.000', '1.000.000', '2350000.00' o '24,35' en números.

    Reglas (formato colombiano):
      - Con punto y coma a la vez ('1.234.567,89'): el punto separa miles y la coma decimales.
      - Solo coma ('24,35'): la coma es el decimal.
      - Solo puntos en grupos de tres ('1.000.000'): los puntos separan miles.
      - Lo demás ('2350000.00', '2350000'): número normal.
    """
    s = serie.astype("string").str.strip().str.replace(r"[\$\s]", "", regex=True)
    con_ambos = s.str.contains(",", regex=False) & s.str.contains(".", regex=False)
    solo_coma = s.str.contains(",", regex=False) & ~con_ambos
    miles = s.str.fullmatch(r"-?\d{1,3}(\.\d{3})+").fillna(False)
    s = s.mask(con_ambos.fillna(False), s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    s = s.mask(solo_coma.fillna(False), s.str.replace(",", ".", regex=False))
    s = s.mask(miles, s.str.replace(".", "", regex=False))
    return pd.to_numeric(s.replace("", pd.NA), errors="coerce").astype("float64")


def a_fecha(serie: pd.Series, formatos: tuple[str, ...] = ("%d/%m/%Y", "%Y-%m-%d", "%Y%m%d",
                                                            "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S")) -> pd.Series:
    """Prueba varios formatos y se queda con el primero que funcione en cada fila. Lo inválido queda NaT."""
    s = serie.astype("string").str.strip()
    resultado = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    for fmt in formatos:
        faltan = resultado.isna()
        if not faltan.any():
            break
        resultado[faltan] = pd.to_datetime(s[faltan], format=fmt, errors="coerce")
    return resultado


def normalizar_texto(serie: pd.Series) -> pd.Series:
    """Mayúsculas, sin tildes y sin espacios sobrantes: 'Término Fijo ' -> 'TERMINO FIJO'."""
    def limpiar(x):
        if x is None or (isinstance(x, float) and np.isnan(x)) or x is pd.NA:
            return pd.NA
        x = unicodedata.normalize("NFKD", str(x)).encode("ascii", "ignore").decode("ascii")
        return " ".join(x.upper().split())
    return serie.map(limpiar).astype("string")


def seudonimo_texto(serie: pd.Series, sal: str = SAL_SEUDONIMO) -> pd.Series:
    """Hash de un texto completo (llaves con letras: correos, alfanuméricas). No quita nada antes de cifrar."""
    return serie.astype("string").str.strip().str.lower().map(
        lambda d: hashlib.sha256(f"{sal}|{d}".encode()).hexdigest()[:16]).astype("string")


def solo_digitos(serie: pd.Series) -> pd.Series:
    return serie.astype("string").str.replace(r"\D", "", regex=True)


def seudonimizar(documentos: pd.Series, sal: str = SAL_SEUDONIMO) -> pd.Series:
    """Reemplaza la cédula por un identificador estable que no permite volver al dato original."""
    return solo_digitos(documentos).map(
        lambda d: hashlib.sha256(f"{sal}|{d}".encode()).hexdigest()[:16]).astype("string")


def telefono_10_digitos(serie: pd.Series) -> pd.Series:
    """'+57 300 123 4567', '(300) 123-4567' y '3001234567' -> '3001234567'."""
    d = solo_digitos(serie)
    return d.where(d.str.len() <= 10, d.str[-10:])


def enmascarar_texto(serie: pd.Series) -> pd.Series:
    """Tapa números largos (cuentas, celulares, cédulas) y correos que la gente escribe en la descripción."""
    s = serie.fillna("").astype("string").str.replace(r"\s+", " ", regex=True).str.strip()
    s = s.str.replace(r"[\w\.-]+@[\w\.-]+\.\w+", "[CORREO]", regex=True)
    return s.str.replace(r"\d[\d\s\.-]{5,}\d", "[NÚMERO]", regex=True)


def hora_local_bogota(serie: pd.Series) -> pd.Series:
    """El switch escribe unas horas con -05:00 y otras en UTC ('Z'). Todo queda en hora de Bogotá, sin zona."""
    t = pd.to_datetime(serie, utc=True, format="ISO8601")
    return t.dt.tz_convert("America/Bogota").dt.tz_localize(None)
