"""
Cliente mínimo de la API de Gemini (REST) con llamadas a funciones.

Sin SDK: un POST a generateContent. Dos detalles que importan:
  - Los modelos Gemini 3 devuelven una "firma de pensamiento" (thoughtSignature) en cada llamada a función.
    Hay que devolverla tal cual en el siguiente turno o la API responde 400. Por eso el agente guarda el
    contenido del modelo completo, sin reconstruirlo.
  - El plan gratuito tiene límites por minuto: ante un 429 o un 503 se reintenta con espera creciente.
"""
from __future__ import annotations

import os
import time
from typing import Protocol

import requests

URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
MODELO_POR_DEFECTO = "gemini-3.5-flash-lite"


class ClienteLLM(Protocol):
    modelo: str

    def generar(self, contenidos: list[dict], herramientas: list[dict], instrucciones: str) -> dict:
        """Devuelve el 'content' del primer candidato: {'role': 'model', 'parts': [...]}."""


class ErrorGemini(RuntimeError):
    pass


class ClienteGemini:
    def __init__(self, clave: str | None = None, modelo: str | None = None, timeout: int = 60, reintentos: int = 6):
        self.clave = clave or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not self.clave:
            raise ErrorGemini("Falta la clave: define GEMINI_API_KEY (se consigue gratis en Google AI Studio).")
        self.modelo = modelo or os.environ.get("MODELO", MODELO_POR_DEFECTO)
        self.timeout, self.reintentos = timeout, reintentos
        self.tokens = {"entrada": 0, "salida": 0, "llamadas": 0}

    def generar(self, contenidos: list[dict], herramientas: list[dict], instrucciones: str) -> dict:
        cuerpo = {
            "systemInstruction": {"parts": [{"text": instrucciones}]},
            "contents": contenidos,
            "tools": [{"functionDeclarations": herramientas}],
        }
        for intento in range(self.reintentos + 1):
            r = requests.post(URL.format(modelo=self.modelo), json=cuerpo, timeout=self.timeout,
                              headers={"x-goog-api-key": self.clave, "Content-Type": "application/json"})
            if r.status_code in (429, 500, 503) and intento < self.reintentos:
                time.sleep(min(60, 2 ** intento * 4))
                continue
            if r.status_code != 200:
                raise ErrorGemini(f"Gemini respondió {r.status_code}: {r.text[:300]}")
            datos = r.json()
            uso = datos.get("usageMetadata", {})
            self.tokens["entrada"] += uso.get("promptTokenCount", 0)
            self.tokens["salida"] += uso.get("candidatesTokenCount", 0) + uso.get("thoughtsTokenCount", 0)
            self.tokens["llamadas"] += 1
            candidatos = datos.get("candidates") or []
            if not candidatos or "content" not in candidatos[0]:
                motivo = (candidatos[0].get("finishReason") if candidatos else datos.get("promptFeedback"))
                raise ErrorGemini(f"Gemini no devolvió contenido (motivo: {motivo}).")
            return candidatos[0]["content"]
        raise ErrorGemini("Se agotaron los reintentos.")
