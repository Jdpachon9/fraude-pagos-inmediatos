-- =============================================================================
-- Variables de cada transferencia para detectar fraude.
-- Regla de oro: cada variable usa SOLO lo que se sabía ANTES de la transferencia
-- (ventanas que terminan 1 segundo antes, reclamos radicados antes, eventos anteriores).
-- Si una variable mirara el futuro, el modelo se vería brillante en pruebas y fallaría en producción.
-- =============================================================================
CREATE INDEX IF NOT EXISTS ix_ev_cliente_disp ON fact_evento_seguridad(id_cliente, id_dispositivo, ts_epoch);

DROP TABLE IF EXISTS variables_transaccion;
CREATE TABLE variables_transaccion AS
WITH
-- 1. Comportamiento reciente del mismo cliente (funciones de ventana sobre el tiempo)
historia AS (
    SELECT id_transaccion,
           COUNT(*)   OVER w1h  AS transf_1h_previas,
           COUNT(*)   OVER w24h AS transf_24h_previas,
           COALESCE(SUM(monto) OVER w24h, 0) AS monto_24h_previo,
           AVG(monto) OVER w90d AS monto_promedio_90d,
           COUNT(*)   OVER w90d AS transf_90d_previas,
           ROW_NUMBER() OVER (PARTITION BY id_cliente, id_llave_destino ORDER BY ts_epoch, id_transaccion) AS vez_a_este_destino
    FROM fact_transferencia
    WINDOW w1h  AS (PARTITION BY id_cliente ORDER BY ts_epoch RANGE BETWEEN 3600 PRECEDING AND 1 PRECEDING),
           w24h AS (PARTITION BY id_cliente ORDER BY ts_epoch RANGE BETWEEN 86400 PRECEDING AND 1 PRECEDING),
           w90d AS (PARTITION BY id_cliente ORDER BY ts_epoch RANGE BETWEEN 7776000 PRECEDING AND 1 PRECEDING)
),
-- 2. La llave destino vista desde el banco: cuántas personas distintas le enviaron antes (señal de cuenta mula)
destino_24h AS (
    SELECT t.id_transaccion, COUNT(DISTINCT p.id_cliente) AS remitentes_destino_24h
    FROM fact_transferencia t
    JOIN fact_transferencia p
      ON p.id_llave_destino = t.id_llave_destino
     AND p.ts_epoch BETWEEN t.ts_epoch - 86400 AND t.ts_epoch - 1
     AND p.id_cliente <> t.id_cliente
    GROUP BY t.id_transaccion
),
destino_7d AS (
    SELECT t.id_transaccion, COUNT(DISTINCT p.id_cliente) AS remitentes_destino_7d
    FROM fact_transferencia t
    JOIN fact_transferencia p
      ON p.id_llave_destino = t.id_llave_destino
     AND p.ts_epoch BETWEEN t.ts_epoch - 604800 AND t.ts_epoch - 1
     AND p.id_cliente <> t.id_cliente
    GROUP BY t.id_transaccion
),
reclamos_llave AS (
    SELECT p.id_llave_destino, r.ts_epoch
    FROM fact_reclamo r
    JOIN fact_transferencia p ON p.id_transaccion = r.id_transaccion
),
reportes_destino AS (
    SELECT t.id_transaccion, COUNT(*) AS reclamos_previos_destino
    FROM fact_transferencia t
    JOIN reclamos_llave rl ON rl.id_llave_destino = t.id_llave_destino AND rl.ts_epoch < t.ts_epoch
    GROUP BY t.id_transaccion
),
-- 3. Señales de seguridad alrededor de la transferencia (subconsultas correlacionadas, punto en el tiempo)
seguridad AS (
    SELECT t.id_transaccion,
           (SELECT MAX(s.ts_epoch) FROM fact_cambio_sim s
             WHERE s.id_cliente = t.id_cliente AND s.ts_epoch < t.ts_epoch)                         AS ultimo_cambio_sim,
           (SELECT MAX(e.ts_epoch) FROM fact_evento_seguridad e
             WHERE e.id_cliente = t.id_cliente AND e.evento = 'CAMBIO_CLAVE' AND e.ts_epoch < t.ts_epoch) AS ultimo_cambio_clave,
           (SELECT MIN(e.ts_epoch) FROM fact_evento_seguridad e
             WHERE e.id_cliente = t.id_cliente AND e.id_dispositivo = t.id_dispositivo
               AND e.ts_epoch <= t.ts_epoch)                                                       AS primer_uso_dispositivo,
           (SELECT COUNT(*) FROM fact_evento_seguridad e
             WHERE e.id_cliente = t.id_cliente AND e.evento = 'INICIO_FALLIDO'
               AND e.ts_epoch BETWEEN t.ts_epoch - 3600 AND t.ts_epoch)                            AS inicios_fallidos_1h
    FROM fact_transferencia t
)
SELECT t.id_transaccion, t.ts, t.ts_epoch, t.fecha, t.id_cliente, t.id_llave_destino, t.monto, t.estado,
       t.alerta_reglas, t.reglas_disparadas,
       -- monto
       t.monto / NULLIF(t.saldo_antes, 0)                                   AS pct_saldo,
       t.monto / h.monto_promedio_90d                                       AS veces_promedio_cliente,
       h.monto_24h_previo, h.transf_1h_previas, h.transf_24h_previas, h.transf_90d_previas,
       -- cuándo y por dónde
       t.hora, CASE WHEN t.hora < 5 THEN 1 ELSE 0 END                       AS madrugada,
       f.dia_semana, f.dia_de_pago,
       CASE WHEN t.canal = 'WEB' THEN 1 ELSE 0 END                          AS canal_web,
       CASE WHEN t.ciudad_ip <> c.ciudad THEN 1 ELSE 0 END                  AS ciudad_distinta,
       -- a quién
       CASE WHEN h.vez_a_este_destino = 1 THEN 1 ELSE 0 END                 AS beneficiario_nuevo,
       julianday(t.fecha) - julianday(l.fecha_registro)                     AS dias_llave_destino,
       l.tipo_llave, l.es_interna                                           AS destino_interno,
       COALESCE(d24.remitentes_destino_24h, 0)                              AS remitentes_destino_24h,
       COALESCE(d7.remitentes_destino_7d, 0)                                AS remitentes_destino_7d,
       COALESCE(rd.reclamos_previos_destino, 0)                             AS reclamos_previos_destino,
       -- seguridad
       (t.ts_epoch - s.ultimo_cambio_sim) / 3600.0                          AS horas_desde_cambio_sim,
       (t.ts_epoch - s.ultimo_cambio_clave) / 3600.0                        AS horas_desde_cambio_clave,
       (t.ts_epoch - s.primer_uso_dispositivo) / 3600.0                     AS horas_uso_dispositivo,
       s.inicios_fallidos_1h,
       -- quién
       c.edad, c.segmento, julianday(t.fecha) - julianday(c.fecha_vinculacion) AS dias_cliente,
       -- etiqueta (lo que el banco sabe hoy)
       COALESCE(e.fraude, 0) AS fraude, e.tipo_fraude, e.ts_conocimiento
FROM fact_transferencia t
JOIN dim_cliente c ON c.id_cliente = t.id_cliente
JOIN dim_llave l   ON l.id_llave = t.id_llave_destino
JOIN dim_fecha f   ON f.fecha = t.fecha
JOIN historia h    ON h.id_transaccion = t.id_transaccion
JOIN seguridad s   ON s.id_transaccion = t.id_transaccion
LEFT JOIN destino_24h d24 ON d24.id_transaccion = t.id_transaccion
LEFT JOIN destino_7d d7   ON d7.id_transaccion = t.id_transaccion
LEFT JOIN reportes_destino rd ON rd.id_transaccion = t.id_transaccion
LEFT JOIN etiqueta e ON e.id_transaccion = t.id_transaccion;

CREATE UNIQUE INDEX ix_var_tx ON variables_transaccion(id_transaccion);
CREATE INDEX ix_var_fecha ON variables_transaccion(fecha);
