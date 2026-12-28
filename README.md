<p><a href="https://juandavidpachonmoya.com/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/marca/jd-linea-claro.svg"><img src="docs/marca/jd-linea.svg" alt="Juan David Pachón Moya" height="32"></picture></a></p>

# Fraude en transferencias inmediatas

Con Bre-B el dinero llega en segundos, y el dinero robado también. Este proyecto analiza cómo un banco puede detectar mejor el fraude en transferencias inmediatas sin aumentar el equipo que revisa alertas. La entidad («Banco Ejemplo») es ficticia y los datos son simulados.

![Tablero de fraude](docs/img/tablero.png)

[Ver el tablero](https://jdpachon9.github.io/fraude-pagos-inmediatos/) o leer [el informe al comité](analisis/informe.md).

## Resultados

Con el mismo número de alertas de octubre (425), este es el desempeño de las reglas actuales frente a un modelo de machine learning:

| | Reglas | Modelo |
|---|---:|---:|
| Fraudes detectados | 14,8 % | 70,3 % |
| Alertas que correspondían a fraude | 5,4 % | 25,7 % |
| Ahorro neto del mes | $53,5 M | $90,0 M |

Otros hallazgos:

- Las estafas, en las que el propio cliente transfiere bajo engaño, son el caso más difícil. De 26 que alertaron las reglas, solo 14 se detuvieron con la llamada de verificación.
- La quincena no concentra más estafas: en los días de pago la tasa por cada mil transferencias es la mitad que el resto del mes.
- Un puntaje sencillo identifica 34 de las 35 cuentas mula que el banco terminó cerrando, con una mediana de 26 días de anticipación.

## Metodología

El proyecto integra ocho fuentes con problemas típicos de calidad: horas en distintas zonas horarias, montos registrados como texto y reclamos en Excel sin número de transacción. Python las limpia, enmascara cédulas y llaves, y las carga en una bodega SQLite. Las [10 preguntas de negocio](sql/04_preguntas_negocio.sql) se resuelven en SQL.

El modelo es un *gradient boosting* (un conjunto de árboles de decisión que se corrigen entre sí), entrenado con datos de junio a septiembre y evaluado con octubre. Cada variable usa únicamente información disponible antes de la transferencia; de lo contrario, el modelo luciría mejor en las pruebas de lo que funcionaría en producción.

Un agente con Gemini revisa las alertas dudosas y prepara para el analista un resumen con la pregunta más útil para la llamada al cliente. El agente no toma decisiones, y hay reglas que le impiden liberar, por ejemplo, montos altos o llaves con reclamos. Su evaluación con el modelo real está pendiente.

Herramientas: Python (pandas, scikit-learn, pytest), SQL, API de Gemini y un tablero en HTML.

## Limitaciones

Las cifras provienen de [un simulador](datos/COMO_SE_SIMULO.md): demuestran el método, no el resultado que tendría un banco real. El costo de revisar una alerta ($6.000) y la efectividad de la llamada al cliente (40 % en estafas) son supuestos.

## Reproducción

```bash
pip install -r requirements.txt
make todo       # datos, limpieza, bodega, modelo y tablero
make pruebas
```

El agente requiere una clave de Gemini en `GEMINI_API_KEY` y se ejecuta con `make investigar`.

El código se desarrolló con asistencia de inteligencia artificial. El planteamiento del problema, el alcance y los criterios de medición son de mi autoría.
