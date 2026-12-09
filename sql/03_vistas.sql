-- =============================================================================
-- Vistas de indicadores: el tablero, el análisis y el agente leen de aquí.
-- "Fraude" = confirmado por la revisión de una alerta o por la investigación de un reclamo.
-- =============================================================================
DROP VIEW IF EXISTS v_resumen_diario;
DROP VIEW IF EXISTS v_fraude_por_hora;
DROP VIEW IF EXISTS v_desempeno_reglas;
DROP VIEW IF EXISTS v_cuentas_internas;
DROP VIEW IF EXISTS v_llaves_destino;

-- Un renglón por día: volumen, fraude confirmado y alertas de las reglas actuales.
CREATE VIEW v_resumen_diario AS
SELECT t.fecha,
       COUNT(*)                                                   AS transferencias,
       SUM(t.monto)                                               AS monto,
       SUM(COALESCE(e.fraude, 0))                                 AS fraudes,
       SUM(CASE WHEN e.fraude = 1 THEN t.monto ELSE 0 END)        AS monto_fraude,
       SUM(CASE WHEN e.tipo_fraude = 'toma_de_cuenta' THEN 1 ELSE 0 END) AS tomas_de_cuenta,
       SUM(CASE WHEN e.tipo_fraude = 'estafa' THEN 1 ELSE 0 END)  AS estafas,
       SUM(t.alerta_reglas)                                       AS alertas_reglas,
       SUM(CASE WHEN t.alerta_reglas = 1 AND e.fraude = 1 THEN 1 ELSE 0 END) AS fraudes_alertados,
       SUM(CASE WHEN t.estado = 'RECHAZADA' THEN t.monto ELSE 0 END) AS monto_bloqueado
FROM fact_transferencia t
LEFT JOIN etiqueta e ON e.id_transaccion = t.id_transaccion
GROUP BY t.fecha;

-- Tasa de fraude por hora del día y tipo (por cada mil transferencias).
CREATE VIEW v_fraude_por_hora AS
SELECT t.hora,
       COUNT(*)                                                                    AS transferencias,
       SUM(CASE WHEN e.tipo_fraude = 'toma_de_cuenta' THEN 1 ELSE 0 END)           AS tomas_de_cuenta,
       SUM(CASE WHEN e.tipo_fraude = 'estafa' THEN 1 ELSE 0 END)                   AS estafas,
       ROUND(1000.0 * SUM(CASE WHEN e.tipo_fraude = 'toma_de_cuenta' THEN 1 ELSE 0 END) / COUNT(*), 3) AS tomas_por_mil,
       ROUND(1000.0 * SUM(CASE WHEN e.tipo_fraude = 'estafa' THEN 1 ELSE 0 END) / COUNT(*), 3)         AS estafas_por_mil
FROM fact_transferencia t
LEFT JOIN etiqueta e ON e.id_transaccion = t.id_transaccion
GROUP BY t.hora;

-- Desempeño de cada regla del motor actual (una transferencia puede disparar varias).
CREATE VIEW v_desempeno_reglas AS
WITH reglas(regla, descripcion) AS (
    VALUES ('R1', 'Monto de $3 millones o más a un beneficiario nuevo'),
           ('R2', 'Entre medianoche y las 5 a. m. por $1 millón o más'),
           ('R3', '4 o más transferencias en una hora'),
           ('R4', 'Dispositivo nuevo (menos de 24 h) y $2 millones o más')
)
SELECT r.regla, r.descripcion,
       COUNT(t.id_transaccion)                                          AS alertas,
       SUM(COALESCE(e.fraude, 0))                                       AS fraudes,
       ROUND(1.0 * SUM(COALESCE(e.fraude, 0)) / COUNT(t.id_transaccion), 4) AS precision
FROM reglas r
LEFT JOIN fact_transferencia t ON instr(t.reglas_disparadas, r.regla) > 0
LEFT JOIN etiqueta e ON e.id_transaccion = t.id_transaccion
GROUP BY r.regla, r.descripcion;

-- Cuentas de Banco Ejemplo que reciben transferencias: insumo para detectar cuentas mula internas.
CREATE VIEW v_cuentas_internas AS
WITH recibido AS (
    SELECT l.id_cliente_titular AS id_cliente, t.id_transaccion, t.ts_epoch, t.monto, t.id_cliente AS remitente
    FROM fact_transferencia t
    JOIN dim_llave l ON l.id_llave = t.id_llave_destino
    WHERE l.es_interna = 1 AND l.id_cliente_titular IS NOT NULL AND t.estado = 'APROBADA'
),
por_cuenta AS (
    SELECT id_cliente, COUNT(*) AS recepciones, COUNT(DISTINCT remitente) AS remitentes,
           SUM(monto) AS recibido, MIN(ts_epoch) AS primera_recepcion
    FROM recibido
    GROUP BY id_cliente
),
movimientos AS (     -- recepciones (R) y envíos (E) de esas mismas cuentas, en una sola línea de tiempo
    SELECT id_cliente, ts_epoch, monto, 'R' AS tipo FROM recibido
    UNION ALL
    SELECT t.id_cliente, t.ts_epoch, t.monto, 'E' FROM fact_transferencia t
    WHERE t.estado = 'APROBADA' AND t.id_cliente IN (SELECT id_cliente FROM recibido)
),
con_ultima AS (      -- para cada movimiento, cuándo fue la última recepción hasta ese momento
    SELECT id_cliente, ts_epoch, monto, tipo,
           MAX(CASE WHEN tipo = 'R' THEN ts_epoch END)
               OVER (PARTITION BY id_cliente ORDER BY ts_epoch, tipo DESC ROWS UNBOUNDED PRECEDING) AS ultima_recepcion
    FROM movimientos
),
salida_rapida AS (   -- lo que sale en las 24 horas siguientes a una recepción (el "paso" de la cuenta mula)
    SELECT id_cliente, SUM(monto) AS enviado_24h
    FROM con_ultima
    WHERE tipo = 'E' AND ultima_recepcion IS NOT NULL AND ts_epoch - ultima_recepcion <= 86400
    GROUP BY id_cliente
),
reclamos AS (
    SELECT r.id_cliente, COUNT(*) AS reclamos_recibidos
    FROM recibido r
    JOIN fact_reclamo c ON c.id_transaccion = r.id_transaccion
    GROUP BY r.id_cliente
)
SELECT p.id_cliente,
       c.fecha_vinculacion,
       ROUND(julianday(date(p.primera_recepcion, 'unixepoch')) - julianday(c.fecha_vinculacion), 0) AS dias_cuenta_al_recibir,
       p.recepciones, p.remitentes, p.recibido,
       COALESCE(s.enviado_24h, 0)                               AS enviado_24h,
       ROUND(MIN(COALESCE(s.enviado_24h, 0) / p.recibido, 1), 3) AS paso_rapido,
       COALESCE(rc.reclamos_recibidos, 0)                       AS reclamos_recibidos,
       CASE WHEN cc.id_cliente IS NOT NULL THEN 1 ELSE 0 END    AS cerrada_por_banco,
       cc.fecha_cierre
FROM por_cuenta p
JOIN dim_cliente c ON c.id_cliente = p.id_cliente
LEFT JOIN salida_rapida s ON s.id_cliente = p.id_cliente
LEFT JOIN reclamos rc     ON rc.id_cliente = p.id_cliente
LEFT JOIN cuenta_cerrada cc ON cc.id_cliente = p.id_cliente;

-- Llaves destino con su actividad: cuánta gente distinta les envía y cuántos reclamos acumulan.
CREATE VIEW v_llaves_destino AS
SELECT l.id_llave, l.tipo_llave, l.entidad, l.es_interna, l.fecha_registro,
       COUNT(t.id_transaccion)                       AS recepciones,
       COUNT(DISTINCT t.id_cliente)                  AS remitentes,
       SUM(t.monto)                                  AS monto_recibido,
       SUM(COALESCE(e.fraude, 0))                    AS fraudes_confirmados,
       MIN(t.fecha)                                  AS primera_recepcion,
       MAX(t.fecha)                                  AS ultima_recepcion
FROM dim_llave l
JOIN fact_transferencia t ON t.id_llave_destino = l.id_llave
LEFT JOIN etiqueta e ON e.id_transaccion = t.id_transaccion
GROUP BY l.id_llave, l.tipo_llave, l.entidad, l.es_interna, l.fecha_registro;
