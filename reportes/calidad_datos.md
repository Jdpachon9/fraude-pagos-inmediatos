# Reporte de calidad de datos

Lo genera `python -m etl.pipeline` en cada corrida. Nada se borra en silencio: lo que no pasa las reglas queda en `datos/cuarentena/`.

## Filas por etapa

| Fuente | Etapa | Filas |
|---|---|---:|
| transferencias | leídas | 364.878 |
| transferencias | limpias | 363.760 |
| clientes | leídas | 10.080 |
| cuentas | leídas | 10.080 |
| llaves | leídas | 110.606 |
| eventos | leídas | 365.387 |
| sims | leídas | 679 |
| reclamos | leídas | 1.020 |
| alertas | leídas | 3.276 |
| cerradas | leídas | 39 |
| bodega | dim_fecha | 214 |
| bodega | dim_cliente | 10.080 |
| bodega | dim_llave | 97.313 |
| bodega | fact_transferencia | 363.760 |
| bodega | fact_evento_seguridad | 365.387 |
| bodega | fact_cambio_sim | 679 |
| bodega | fact_reclamo | 1.019 |
| bodega | etiqueta | 1.030 |
| bodega | cuenta_cerrada | 39 |

## Hallazgos

| Fuente | Regla | Filas | Acción | Detalle |
|---|---|---:|---|---|
| transferencias | Líneas JSON ilegibles | 0 | Se descartan |  |
| clientes | Cédula y celular | 10.080 | Se usan solo para cruzar fuentes y no entran a la bodega | la bodega identifica al cliente por su código interno |
| llaves | Llaves repetidas en el directorio | 0 | Se conserva la primera |  |
| llaves | Llaves (celulares, cédulas, correos) | 110.606 | Se reemplazan por un hash | la bodega no guarda el valor de la llave |
| transferencias | Retransmisiones (misma transacción dos veces) | 1.118 | Se elimina la copia |  |
| transferencias | Horas en UTC mezcladas con hora de Bogotá | 72.858 | Todo se convierte a hora de Bogotá | un componente del switch registra en UTC |
| transferencias | Montos como texto con formato colombiano | 109.237 | Se convierten a número |  |
| transferencias | Fecha o monto inválido | 0 | Cuarentena |  |
| transferencias | Cuenta de origen que no está en el maestro | 0 | Cuarentena |  |
| transferencias | Llave destino que no está en el directorio | 0 | Cuarentena |  |
| transferencias | Descripciones con números o correos | 19.032 | Se tapan antes de guardar |  |
| eventos | Eventos de clientes que no existen | 0 | Se descartan |  |
| sims | Celulares en formatos distintos (+57, paréntesis, guiones) | 390 | Se dejan los 10 dígitos para cruzar con el cliente |  |
| sims | Avisos de SIM de números que no son clientes | 0 | Se descartan |  |
| reclamos | Reclamos sin ID de transacción | 63 | Se emparejan por cliente, fecha y monto (62 recuperados) |  |
| etiquetas | Fraudes confirmados | 1.030 | Etiqueta = 1 | 183 frenados en revisión y 847 por reclamo |
| etiquetas | Reclamos aún en investigación | 69 | Todavía no cuentan como fraude | por eso noviembre queda fuera de la evaluación |
