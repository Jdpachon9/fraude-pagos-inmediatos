PY ?= python

.PHONY: todo datos etl modelo tablero preguntas pruebas investigar evaluar-agente capturas limpiar

todo: datos etl modelo tablero          ## Corre todo de punta a punta (cerca de 1 minuto)

datos:                                  ## Simula las ocho fuentes crudas
	$(PY) -m datos.generar_datos

etl:                                    ## Limpia, valida, seudonimiza y carga la bodega con sus variables
	$(PY) -m etl.pipeline

modelo:                                 ## Modelo de fraude, regla de cuentas mula y prueba de estrés del agente
	$(PY) -m modelo.entrenar
	$(PY) -m modelo.mulas
	$(PY) -m agente.evaluar --sin-ia

tablero:                                ## Consolida cifras y construye docs/index.html
	$(PY) -m analisis.cifras
	$(PY) -m tablero.construir

preguntas:                              ## Imprime las 10 preguntas de negocio en SQL
	$(PY) -m sql.correr_preguntas

pruebas:                                ## Corre las pruebas automáticas
	$(PY) -m pytest

investigar:                             ## El agente investiga las 5 alertas de mayor puntaje del último día (requiere GEMINI_API_KEY)
	$(PY) -m agente.investigar --cola 5

evaluar-agente:                         ## Examen del agente con Gemini: aciertos, fraudes liberados y manipulación (requiere GEMINI_API_KEY)
	$(PY) -m agente.evaluar

capturas:                               ## Capturas del tablero para el README (requiere Playwright)
	$(PY) -m tablero.capturar

limpiar:                                ## Borra lo que se regenera
	rm -rf datos/crudos datos/cuarentena bodega
