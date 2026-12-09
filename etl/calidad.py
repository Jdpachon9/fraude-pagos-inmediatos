"""Registro de calidad de datos: qué se encontró, cuántas filas afectó y qué se hizo con ellas."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pandas as pd


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


@dataclass
class Hallazgo:
    fuente: str
    regla: str
    filas: int
    accion: str
    detalle: str = ""


@dataclass
class RegistroCalidad:
    hallazgos: list[Hallazgo] = field(default_factory=list)
    conteos: dict[str, dict[str, int]] = field(default_factory=dict)
    cuarentena: dict[str, list[pd.DataFrame]] = field(default_factory=dict)

    def registrar(self, fuente: str, regla: str, filas: int, accion: str, detalle: str = "") -> None:
        self.hallazgos.append(Hallazgo(fuente, regla, int(filas), accion, detalle))

    def contar(self, fuente: str, etapa: str, filas: int) -> None:
        self.conteos.setdefault(fuente, {})[etapa] = int(filas)

    def apartar(self, fuente: str, filas: pd.DataFrame, motivo: str) -> None:
        """Manda filas a cuarentena (no se pierden: quedan en un archivo para revisión)."""
        if len(filas):
            self.cuarentena.setdefault(fuente, []).append(filas.assign(motivo_cuarentena=motivo))

    def a_markdown(self) -> str:
        lineas = ["# Reporte de calidad de datos", "",
                  "Lo genera `python -m etl.pipeline` en cada corrida. Nada se borra en silencio: "
                  "lo que no pasa las reglas queda en `datos/cuarentena/`.", "",
                  "## Filas por etapa", "", "| Fuente | Etapa | Filas |", "|---|---|---:|"]
        for fuente, etapas in self.conteos.items():
            for etapa, n in etapas.items():
                lineas.append(f"| {fuente} | {etapa} | {_miles(n)} |")
        lineas += ["", "## Hallazgos", "", "| Fuente | Regla | Filas | Acción | Detalle |", "|---|---|---:|---|---|"]
        for h in self.hallazgos:
            lineas.append(f"| {h.fuente} | {h.regla} | {_miles(h.filas)} | {h.accion} | {h.detalle} |")
        return "\n".join(lineas) + "\n"

    def guardar(self, carpeta_reporte: Path, carpeta_cuarentena: Path) -> None:
        carpeta_reporte.mkdir(parents=True, exist_ok=True)
        (carpeta_reporte / "calidad_datos.md").write_text(self.a_markdown(), encoding="utf-8")
        (carpeta_reporte / "calidad_datos.json").write_text(json.dumps(
            {"conteos": self.conteos, "hallazgos": [asdict(h) for h in self.hallazgos]},
            ensure_ascii=False, indent=2), encoding="utf-8")
        carpeta_cuarentena.mkdir(parents=True, exist_ok=True)
        for fuente, partes in self.cuarentena.items():
            pd.concat(partes).to_csv(carpeta_cuarentena / f"{fuente}.csv", index=False, encoding="utf-8")
