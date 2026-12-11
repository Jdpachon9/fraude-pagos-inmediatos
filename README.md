# Fraude en transferencias inmediatas

Con Bre-B la plata llega en segundos, y la robada también. Este ejercicio busca que un banco detecte mejor ese fraude sin poner a más gente a revisar alertas. El banco («Banco Ejemplo») no existe y los datos son simulados.

![Tablero de fraude](docs/img/tablero.png)

[Ver el tablero](https://jdpachon9.github.io/fraude-pagos-inmediatos/) o leer [el informe](analisis/informe.md).

## Qué salió

Con las mismas 425 alertas de octubre, esto detectan las reglas actuales y esto un modelo de machine learning:

| | Reglas | Modelo |
|---|---:|---:|
| Fraudes detectados | 14,8 % | 70,3 % |
| Alertas que sí eran fraude | 5,4 % | 25,7 % |
| Ahorro neto del mes | $53,5 M | $90,0 M |

Además:

- Las estafas, en las que el mismo cliente manda la plata engañado, son lo más difícil. De 26 que alertaron las reglas, solo 14 se frenaron al llamarlo.
- La quincena no trae más estafas: en esos días, por cada mil transferencias hay la mitad.
- Una suma de puntos sencilla marca 34 de las 35 cuentas mula que el banco terminó cerrando, con una mediana de 26 días de anticipación.

## Cómo está hecho

Son ocho fuentes que llegan desordenadas: horas en zonas distintas, montos escritos como texto, reclamos en Excel sin número de transacción. Python las limpia, oculta cédulas y llaves, y las carga en una bodega SQLite. Las [10 preguntas de negocio](sql/04_preguntas_negocio.sql) están resueltas en SQL.

El modelo es un gradient boosting (muchos árboles de decisión sumados), entrenado con junio a septiembre y probado con octubre. Cada variable usa solo lo que se sabía antes de la transferencia, porque si no, en las pruebas se ve muy bien y en la vida real falla.

También hay un agente con Gemini que revisa las alertas dudosas y le deja al analista un resumen con la pregunta que conviene hacerle al cliente. No decide, y hay reglas que le impiden liberar, por ejemplo, montos altos o llaves con reclamos. Falta correr su examen con el modelo real.

Herramientas: Python (pandas, scikit-learn, pytest), SQL, API de Gemini y un tablero en HTML.

## Ojo con las cifras

Salen de [un simulador](datos/COMO_SE_SIMULO.md), así que muestran el método, no lo que pasaría en un banco real. El costo de revisar una alerta ($6.000) y qué tanto sirve llamar al cliente (40 % en estafas) son supuestos.

## Para correrlo

```bash
pip install -r requirements.txt
make todo       # datos, limpieza, bodega, modelo y tablero
make pruebas
```

Para el agente hace falta una clave de Gemini en `GEMINI_API_KEY` y luego `make investigar`.

El código lo escribió la IA. Yo definí el problema, hasta dónde llegar y con qué medir cada resultado.
