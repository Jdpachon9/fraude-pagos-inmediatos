-- =============================================================================
-- Preguntas de negocio sobre fraude, respondidas con SQL sobre la bodega
-- (python -m sql.correr_preguntas imprime los resultados)
-- =============================================================================

-- P01. ¿Cuánto fraude hubo cada mes y qué parte del valor frenaron las reglas actuales?
SELECT substr(fecha, 1, 7)                                      AS mes,
       SUM(transferencias)                                      AS transferencias,
       SUM(fraudes)                                             AS fraudes,
       ROUND(1000.0 * SUM(fraudes) / SUM(transferencias), 2)    AS fraudes_por_mil,
       ROUND(SUM(monto_fraude) / 1e6, 1)                        AS fraude_millones,
       ROUND(SUM(monto_bloqueado) / NULLIF(SUM(monto_fraude), 0), 3) AS parte_del_valor_frenada
FROM v_resumen_diario
GROUP BY substr(fecha, 1, 7)
ORDER BY mes;

-- P02. ¿A qué horas pasa cada tipo de fraude? (las 6 horas con más tomas de cuenta por cada mil transferencias)
SELECT hora, transferencias, tomas_de_cuenta, tomas_por_mil, estafas, estafas_por_mil
FROM v_fraude_por_hora
ORDER BY tomas_por_mil DESC
LIMIT 6;

-- P03. ¿Qué tan buena es cada regla del motor actual?
SELECT regla, descripcion, alertas, fraudes, precision,
       ROUND(1.0 * (alertas - fraudes) / NULLIF(fraudes, 0), 1) AS clientes_legitimos_frenados_por_cada_fraude
FROM v_desempeno_reglas
ORDER BY regla;

-- P04. ¿A quién le pasa la estafa? Clientes víctimas por cada mil clientes, por rango de edad
WITH victimas AS (
    SELECT DISTINCT t.id_cliente, e.tipo_fraude
    FROM etiqueta e JOIN fact_transferencia t USING (id_transaccion)
)
SELECT c.rango_edad,
       COUNT(DISTINCT c.id_cliente)                                                         AS clientes,
       ROUND(1000.0 * COUNT(DISTINCT CASE WHEN v.tipo_fraude = 'estafa' THEN v.id_cliente END)
             / COUNT(DISTINCT c.id_cliente), 1)                                             AS victimas_estafa_por_mil,
       ROUND(1000.0 * COUNT(DISTINCT CASE WHEN v.tipo_fraude = 'toma_de_cuenta' THEN v.id_cliente END)
             / COUNT(DISTINCT c.id_cliente), 1)                                             AS victimas_toma_por_mil
FROM dim_cliente c
LEFT JOIN victimas v ON v.id_cliente = c.id_cliente
GROUP BY c.rango_edad
ORDER BY c.rango_edad;

-- P05. Llaves destino con más fraudes confirmados: ¿son nuevas? ¿cuánta gente les envía?
SELECT tipo_llave, entidad, es_interna,
       CAST(julianday(primera_recepcion) - julianday(fecha_registro) AS INT) AS dias_de_la_llave_al_primer_uso,
       recepciones, remitentes, ROUND(monto_recibido / 1e6, 1) AS recibido_millones, fraudes_confirmados
FROM v_llaves_destino
WHERE fraudes_confirmados > 0
ORDER BY fraudes_confirmados DESC, remitentes DESC
LIMIT 10;

-- P06. ¿Cuántos días tarda el banco en enterarse de un fraude reclamado? (mediana y percentil 90)
WITH d AS (
    SELECT e.tipo_fraude,
           julianday(e.ts_conocimiento) - julianday(t.ts)                                      AS dias,
           ROW_NUMBER() OVER (PARTITION BY e.tipo_fraude
                              ORDER BY julianday(e.ts_conocimiento) - julianday(t.ts))          AS fila,
           COUNT(*) OVER (PARTITION BY e.tipo_fraude)                                           AS n
    FROM etiqueta e JOIN fact_transferencia t USING (id_transaccion)
    WHERE e.fuente = 'reclamo'
)
SELECT tipo_fraude,
       MAX(n)                                                               AS reclamos,
       MAX(CASE WHEN fila = CAST(0.5 * n AS INT) THEN ROUND(dias, 1) END)   AS mediana_dias,
       MAX(CASE WHEN fila = CAST(0.9 * n AS INT) THEN ROUND(dias, 1) END)   AS p90_dias
FROM d
GROUP BY tipo_fraude;

-- P07. ¿Hay más estafas en los días de pago? (en total y por cada mil transferencias)
SELECT CASE f.dia_de_pago WHEN 1 THEN 'Día de pago' ELSE 'Otro día' END   AS tipo_de_dia,
       COUNT(DISTINCT f.fecha)                                          AS dias,
       COUNT(*)                                                         AS transferencias,
       ROUND(1.0 * SUM(CASE WHEN e.tipo_fraude = 'estafa' THEN 1 ELSE 0 END) / COUNT(DISTINCT f.fecha), 2) AS estafas_por_dia,
       ROUND(1000.0 * SUM(CASE WHEN e.tipo_fraude = 'estafa' THEN 1 ELSE 0 END) / COUNT(*), 3) AS estafas_por_mil,
       ROUND(AVG(t.monto), 0)                                           AS monto_promedio
FROM fact_transferencia t
JOIN dim_fecha f ON f.fecha = t.fecha
LEFT JOIN etiqueta e ON e.id_transaccion = t.id_transaccion
GROUP BY f.dia_de_pago;

-- P08. Cuentas de Banco Ejemplo con patrón de cuenta mula (reciben de varios y sacan casi todo en menos de 24 h)
SELECT id_cliente, dias_cuenta_al_recibir, remitentes, ROUND(recibido / 1e6, 2) AS recibido_millones,
       paso_rapido, reclamos_recibidos,
       CASE cerrada_por_banco WHEN 1 THEN 'Sí, el ' || fecha_cierre ELSE 'No' END AS cerrada_por_el_banco
FROM v_cuentas_internas
WHERE paso_rapido >= 0.7 AND remitentes >= 2
ORDER BY reclamos_recibidos DESC, recibido DESC
LIMIT 10;

-- P09. ¿Cómo se ve una toma de cuenta minuto a minuto? (cambio de SIM, clave, dispositivo nuevo y transferencias)
WITH primeras AS (
    SELECT t.id_cliente, MIN(t.ts_epoch) AS inicio, COUNT(*) AS transferencias
    FROM etiqueta e JOIN fact_transferencia t USING (id_transaccion)
    WHERE e.tipo_fraude = 'toma_de_cuenta'
    GROUP BY t.id_cliente
),
caso AS (   -- el caso con más transferencias entre los que tuvieron cambio de SIM y de clave antes
    SELECT p.id_cliente, p.inicio
    FROM primeras p
    WHERE EXISTS (SELECT 1 FROM fact_cambio_sim s
                  WHERE s.id_cliente = p.id_cliente AND s.ts_epoch BETWEEN p.inicio - 172800 AND p.inicio)
      AND EXISTS (SELECT 1 FROM fact_evento_seguridad e
                  WHERE e.id_cliente = p.id_cliente AND e.evento = 'CAMBIO_CLAVE' AND e.ts_epoch BETWEEN p.inicio - 86400 AND p.inicio)
    ORDER BY p.transferencias DESC, p.id_cliente
    LIMIT 1
),
linea AS (
    SELECT s.ts_epoch, 'Cambio de SIM' AS evento, NULL AS monto
    FROM fact_cambio_sim s JOIN caso c USING (id_cliente)
    WHERE s.ts_epoch BETWEEN c.inicio - 172800 AND c.inicio + 7200
    UNION ALL
    SELECT e.ts_epoch, e.evento, NULL
    FROM fact_evento_seguridad e JOIN caso c USING (id_cliente)
    WHERE e.evento <> 'INICIO_SESION' AND e.ts_epoch BETWEEN c.inicio - 172800 AND c.inicio + 7200
    UNION ALL
    SELECT t.ts_epoch, 'Transferencia ' || lower(t.estado), t.monto
    FROM fact_transferencia t JOIN caso c USING (id_cliente)
    WHERE t.ts_epoch BETWEEN c.inicio - 172800 AND c.inicio + 7200
)
SELECT datetime(ts_epoch, 'unixepoch')                                          AS momento,
       evento, monto,
       ROUND((ts_epoch - LAG(ts_epoch) OVER (ORDER BY ts_epoch)) / 60.0, 1)     AS minutos_desde_el_anterior
FROM linea
ORDER BY ts_epoch;

-- P10. ¿Qué tanto se parecen las compras legítimas grandes a una estafa? Montos de 3 millones o más a beneficiarios nuevos
SELECT CASE WHEN e.fraude = 1 THEN 'Fraude' ELSE 'Legítima' END     AS tipo,
       COUNT(*)                                                     AS transferencias,
       ROUND(AVG(v.dias_llave_destino), 0)                          AS dias_promedio_de_la_llave,
       ROUND(AVG(v.veces_promedio_cliente), 1)                      AS veces_su_promedio,
       ROUND(AVG(CASE WHEN v.horas_uso_dispositivo < 24 THEN 1.0 ELSE 0 END), 3) AS con_dispositivo_nuevo
FROM variables_transaccion v
LEFT JOIN etiqueta e ON e.id_transaccion = v.id_transaccion
WHERE v.monto >= 3000000 AND v.beneficiario_nuevo = 1
GROUP BY CASE WHEN e.fraude = 1 THEN 'Fraude' ELSE 'Legítima' END;
