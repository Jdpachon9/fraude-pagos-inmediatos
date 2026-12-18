# Fraude en transferencias inmediatas: informe al comité

Corte al 30 de noviembre de 2026. Banco Ejemplo es ficticio y los datos son simulados. Las cifras salen de `resultados/cifras.json` y de las consultas en `sql/`, y se regeneran con `make todo`.

Lo más importante: con las mismas alertas de hoy, un modelo detecta cerca del 70 % del fraude y las reglas el 15 %. En las estafas, además, ya no basta con detectar; hay que lograr que la víctima no realice la transferencia.

## 1. Qué está pasando

Entre mayo y noviembre se confirmaron 1.030 transferencias de fraude por $1.289 millones: 596 por toma de cuenta y 434 por estafa.

![Fraude por hora y por edad](../docs/img/hora_y_edad.png)

La toma de cuenta deja rastro. Alguien cambia la SIM o la clave, entra desde otro celular y vacía la cuenta. De medianoche a 5 a. m. pasa el 1 % de las transferencias, pero el 22 % de las tomas de cuenta.

La estafa no. La hace el mismo cliente, desde su celular y a la hora de siempre (92 % de día), así que la señal está en quién recibe. Los mayores de 60 la sufren el doble: 63 de cada mil.

![Fraude por mes y días hasta conocerlo](../docs/img/mes_y_madurez.png)

Noviembre parece el mejor mes, con 43 estafas y 53 tomas de cuenta, pero es porque faltan reclamos por llegar. A los 7 días se conoce el 93 % de las tomas de cuenta y solo el 54 % de las estafas, y hay 66 reclamos en investigación. Se estimó cómo va a cerrar: unas 92 estafas y 86 tomas de cuenta. El mismo cálculo, aplicado hacia atrás a octubre, daba 96 y 70 frente a 91 y 64 reales, o sea que exagera un poco.

También se revisó la quincena, porque es común reforzar el equipo esos días. Hay 0,7 estafas por cada mil transferencias en días de pago y 1,4 el resto del mes.

## 2. Las reglas de hoy

![Reglas contra modelo](../docs/img/reglas_vs_modelo.png)

De las cuatro reglas, dos aciertan bien pero cubren poco (cuatro transferencias en una hora, 90 %; celular de menos de 24 horas con $2 millones o más, 51 %). La que produce casi todo es R1, $3 millones o más a un beneficiario nuevo: 2.844 de 3.276 alertas, con 2,5 % de acierto. Enviar un monto alto a un beneficiario nuevo casi siempre corresponde a una compra legítima.

## 3. El modelo

Usa 31 variables calculadas solo con lo que se sabía antes de cada transferencia, y una prueba lo comprueba. Se entrenó con junio a septiembre y se evaluó una sola vez con octubre.

Como solo hay 3 fraudes por cada mil, acertar mucho en general no dice nada. Lo que se compara es cuánto fraude se encuentra con la misma cantidad de alertas.

| Octubre, 425 alertas | Reglas | Regresión logística | Gradient boosting |
|---|---:|---:|---:|
| Fraudes detectados | 14,8 % | 52,9 % | 70,3 % |
| Valor del fraude detectado | 43,6 % | 65,6 % | 78,9 % |
| Tomas de cuenta / estafas | 31 % / 3 % | 89 % / 27 % | 94 % / 54 % |
| Alertas que eran fraude | 5,4 % | 19,3 % | 25,7 % |
| Ahorro neto del mes | $53,5 M | $81,0 M | $90,0 M |

La primera simulación salió demasiado fácil (el modelo detectaba el 98 %). Se agregaron casos difíciles, como cuentas mula que no son nuevas y estafas que parecen compras, y los resultados bajaron a algo más creíble. También se probó Isolation Forest para encontrar transferencias raras y no aportó.

![Lo que mira el modelo y la cola en dos niveles](../docs/img/modelo.png)

Lo que más pesa es la llave que recibe: si ya tiene reclamos, cuánta gente le envía y qué tan nueva es. El punto débil son las llaves sin ningún antecedente. De 113 estafas de octubre se escaparon 48, y con los datos de un solo banco no es posible detectarlas. Ayudaría compartir llaves reportadas entre entidades.

Las alertas se pueden partir en dos. Por encima de una probabilidad de 0,30, entre el 84 % y el 95 % es fraude: se bloquea y se llama. Debajo queda la mayoría, con 9 % de fraude, y ahí entra el agente.

## 4. Cuántas alertas revisar

![Simulador](../docs/img/simulador.png)

Se supuso que revisar una alerta cuesta $6.000, y otros $6.000 si el cliente era legítimo y se molestó. Pasadas unas 3 alertas por cada mil transferencias, revisar más casi no cambia el ahorro.

Lo que sí cambia es la llamada. De 26 estafas alertadas por las reglas solo se frenaron 14. Si en vez de frenar el 40 % se frenara el 70 %, serían $11,1 millones más al mes. Propongo probar una pausa de 30 minutos con preguntas del tipo «¿le prometieron una ganancia?», comparando contra un grupo sin cambios. Mientras no se pruebe, el 70 % es una suposición.

## 5. Cuentas mula

![Cuentas mula](../docs/img/mulas.png)

Una cuenta suma puntos si saca el 70 % o más de lo que recibe en menos de un día, si le envían varias personas, si es nueva o si tiene reclamos. Con eso se marcaron 81 de 6.401 cuentas, entre ellas 34 de las 35 que el banco cerró, con una mediana de 26 días de anticipación. Las otras 47 siguen abiertas y recibieron $139 millones.

No se usó un modelo porque con 35 casos no alcanza.

## 6. El agente de IA

![Agente](../docs/img/agente.png)

Para detectar sirve mejor el modelo. El agente entra después: consulta el historial del cliente, los cambios de seguridad y la llave destino, y le deja al analista un resumen y una pregunta para la llamada. No puede liberar montos altos, llaves con reclamos ni transferencias cuya descripción traiga órdenes.

Se probó qué pasa si la IA recomienda liberar todo: las reglas igual frenan 98 de 129 fraudes de la cola de octubre y las 5 alertas con órdenes escondidas, a cambio de retener 71 de 404 falsas alarmas.

Falta examinarlo con Gemini. Para pasar debe dar 95 % o más de fichas válidas, no liberar ningún fraude ni manipulación y acertar el tipo de fraude en 70 % o más.

## 7. Qué propongo

1. Apagar R1 y correr el modelo en paralelo cuatro semanas antes de reemplazar las reglas.
2. Bloquear y llamar de inmediato en las alertas de probabilidad alta.
3. Probar la nueva llamada en estafas con un grupo de control.
4. Revisar las 47 cuentas marcadas y correr la regla de mulas todos los días.
5. Poner un botón de reporte en la app, porque el reclamo es la mejor señal que hay.

## 8. Hasta dónde llega esto

Con datos simulados se puede mostrar el método, no prometer cifras. El fraude cambia, así que habría que reentrenar cada mes. Y lo que nadie reclama (cerca del 15 % de las estafas) el modelo no lo aprende.
