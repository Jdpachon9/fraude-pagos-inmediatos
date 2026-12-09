"""
Toma capturas del tablero para el README y el informe (docs/img/). Opcional: requiere Playwright y Chrome.

Uso:  python -m tablero.capturar
"""
from __future__ import annotations

import asyncio
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SECCIONES = {"mes_y_madurez": 1, "hora_y_edad": 2, "reglas_vs_modelo": 3, "modelo": 4, "simulador": 5, "mulas": 6, "agente": 7}


async def capturar() -> None:
    from playwright.async_api import async_playwright
    destino = RAIZ / "docs" / "img"
    destino.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        navegador = await p.chromium.launch(executable_path=_chrome())
        pagina = await navegador.new_page(viewport={"width": 1280, "height": 860}, device_scale_factor=2)
        await pagina.goto((RAIZ / "docs" / "index.html").as_uri())
        await pagina.wait_for_timeout(500)
        await pagina.screenshot(path=destino / "tablero.png")
        for nombre, n in SECCIONES.items():
            await pagina.locator("section").nth(n - 1).screenshot(path=destino / f"{nombre}.png")
        await navegador.close()
    print(f"Capturas en {destino.relative_to(RAIZ)}")


def _chrome() -> str | None:
    for ruta in ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]:
        if Path(ruta).exists():
            return ruta
    return None


if __name__ == "__main__":
    asyncio.run(capturar())
