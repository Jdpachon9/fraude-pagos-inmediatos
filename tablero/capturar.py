"""
Toma capturas del tablero para el README y el informe (docs/img/). Opcional: requiere Playwright y Chrome.

Uso:  python -m tablero.capturar
"""
from __future__ import annotations

import asyncio
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# Marca de agua de las capturas de cada sección: el símbolo de Juan David Pachón Moya, arriba a la derecha
MARCA = ('<svg viewBox="-0.5 -0.5 58.143 61" aria-hidden="true"><g transform="translate(28.571 30) scale(0.357)"><path d="M-80 -84H-4V23A15 15 0 0 1 -31.083 31.888A20 20 0 1 0 -61.083 38.937A45 45 0 0 0 26 23V-78.46A84 84 0 0 1 -4 84H-80Z" fill="currentColor"/><circle cx="-49" cy="23" r="15" fill="currentColor"/></g></svg>')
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
        await pagina.evaluate("""svg => document.querySelectorAll('section').forEach(s => {
            s.style.position = 'relative'; s.insertAdjacentHTML('beforeend', svg);
            s.lastElementChild.style.cssText = 'position:absolute;top:4px;right:2px;width:26px;height:27px;opacity:.55';
        })""", MARCA)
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
