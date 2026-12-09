"""Las funciones de limpieza hacen lo que dicen con los formatos que de verdad llegan."""
import pandas as pd

from etl.utilidades import a_numero, enmascarar_texto, hora_local_bogota, seudonimo_texto, telefono_10_digitos


def test_montos_en_formato_colombiano():
    s = pd.Series(["$1.250.000", "1.250.000,50", "350000", "350000.00", "24,5", "", None, "abc"])
    r = a_numero(s)
    assert r.iloc[:5].tolist() == [1_250_000, 1_250_000.5, 350_000, 350_000, 24.5]
    assert r.iloc[5:].isna().all()


def test_horas_utc_y_bogota_quedan_iguales():
    r = hora_local_bogota(pd.Series(["2026-10-06T23:52:00Z", "2026-10-06T18:52:00-05:00"]))
    assert r.iloc[0] == r.iloc[1] == pd.Timestamp("2026-10-06 18:52:00")


def test_celulares_en_cualquier_formato():
    r = telefono_10_digitos(pd.Series(["+57 300 123 4567", "(300) 123-4567", "3001234567", "573001234567"]))
    assert set(r) == {"3001234567"}


def test_descripcion_sin_datos_personales():
    r = enmascarar_texto(pd.Series(["consigné a la 300 123 4567", "cuenta 0012-3456-7890 ok", "a pepe@correo.com", "mercado"]))
    assert r.tolist() == ["consigné a la [NÚMERO]", "cuenta [NÚMERO] ok", "a [CORREO]", "mercado"]


def test_seudonimo_estable_y_sin_colisiones_por_formato():
    a = seudonimo_texto(pd.Series(["Pepe@Correo.com ", "pepe@correo.com", "3001234567", "@3001234567"]))
    assert a.iloc[0] == a.iloc[1]                  # mismo dato, mismo seudónimo
    assert a.iloc[2] != a.iloc[3]                  # llaves distintas no chocan aunque compartan dígitos
    assert "3001234567" not in "".join(a)
