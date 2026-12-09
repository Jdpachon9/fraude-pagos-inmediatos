-- =============================================================================
-- Bodega de fraude en transferencias inmediatas · Banco Ejemplo (entidad ficticia)
-- Modelo en estrella: 3 dimensiones, 5 hechos y la tabla de etiquetas.
-- Motor: SQLite. Las llaves (celulares, cédulas, correos) y las cédulas de los clientes
-- llegan seudonimizadas: la bodega no guarda datos personales.
-- =============================================================================
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS etiqueta;
DROP TABLE IF EXISTS fact_reclamo;
DROP TABLE IF EXISTS fact_cambio_sim;
DROP TABLE IF EXISTS fact_evento_seguridad;
DROP TABLE IF EXISTS fact_transferencia;
DROP TABLE IF EXISTS cuenta_cerrada;
DROP TABLE IF EXISTS dim_llave;
DROP TABLE IF EXISTS dim_cliente;
DROP TABLE IF EXISTS dim_fecha;

CREATE TABLE dim_fecha (
    fecha            TEXT PRIMARY KEY,        -- 'AAAA-MM-DD'
    anio             INTEGER NOT NULL,
    mes              INTEGER NOT NULL,
    dia              INTEGER NOT NULL,
    dia_semana       INTEGER NOT NULL,        -- 0 = lunes
    nombre_dia       TEXT NOT NULL,
    fin_de_semana    INTEGER NOT NULL,
    dia_de_pago      INTEGER NOT NULL         -- 1, 2, 15, 16, 30 y 31: quincenas
);

CREATE TABLE dim_cliente (
    id_cliente        TEXT PRIMARY KEY,       -- código interno del banco (no es la cédula)
    edad              INTEGER,
    rango_edad        TEXT,
    ciudad            TEXT,
    segmento          TEXT,
    ingreso_reportado REAL,
    fecha_vinculacion TEXT,
    numero_cuenta     TEXT
);

CREATE TABLE dim_llave (
    id_llave          TEXT PRIMARY KEY,       -- seudónimo de la llave (hash): nunca el celular o el correo
    tipo_llave        TEXT NOT NULL,          -- CELULAR / CEDULA / CORREO / ALFANUMERICA
    entidad           TEXT NOT NULL,          -- entidad que administra la cuenta destino
    fecha_registro    TEXT NOT NULL,
    es_interna        INTEGER NOT NULL,       -- la cuenta destino es de Banco Ejemplo
    id_cliente_titular TEXT REFERENCES dim_cliente(id_cliente)   -- solo para llaves internas
);

CREATE TABLE fact_transferencia (
    id_transaccion    TEXT PRIMARY KEY,
    ts                TEXT NOT NULL,          -- hora de Bogotá 'AAAA-MM-DD HH:MM:SS'
    ts_epoch          INTEGER NOT NULL,       -- segundos: permite ventanas de tiempo con RANGE
    fecha             TEXT NOT NULL REFERENCES dim_fecha(fecha),
    hora              INTEGER NOT NULL,
    id_cliente        TEXT NOT NULL REFERENCES dim_cliente(id_cliente),
    id_llave_destino  TEXT NOT NULL REFERENCES dim_llave(id_llave),
    monto             REAL NOT NULL,
    saldo_antes       REAL,
    canal             TEXT NOT NULL,
    id_dispositivo    TEXT NOT NULL,
    ciudad_ip         TEXT,
    descripcion       TEXT,                   -- texto libre del cliente, con números y correos tapados
    estado            TEXT NOT NULL,          -- APROBADA / RECHAZADA
    reglas_disparadas TEXT,                   -- R1..R4 del motor actual
    alerta_reglas     INTEGER NOT NULL,
    resultado_revision TEXT
);

CREATE TABLE fact_evento_seguridad (
    ts            TEXT NOT NULL,
    ts_epoch      INTEGER NOT NULL,
    id_cliente    TEXT NOT NULL REFERENCES dim_cliente(id_cliente),
    evento        TEXT NOT NULL,              -- INICIO_SESION / NUEVO_DISPOSITIVO / CAMBIO_CLAVE / INICIO_FALLIDO
    id_dispositivo TEXT,
    ciudad        TEXT
);

CREATE TABLE fact_cambio_sim (
    ts         TEXT NOT NULL,
    ts_epoch   INTEGER NOT NULL,
    id_cliente TEXT NOT NULL REFERENCES dim_cliente(id_cliente),
    operador   TEXT
);

CREATE TABLE fact_reclamo (
    radicado        TEXT PRIMARY KEY,
    ts              TEXT NOT NULL,
    ts_epoch        INTEGER NOT NULL,
    id_cliente      TEXT NOT NULL REFERENCES dim_cliente(id_cliente),
    id_transaccion  TEXT REFERENCES fact_transferencia(id_transaccion),
    tipo            TEXT,
    resultado       TEXT,
    emparejado_por  TEXT                      -- 'id' o 'cliente+fecha+monto' (reclamos sin ID)
);

-- La verdad que el banco conoce: fraude confirmado en la revisión de una alerta o en un reclamo.
CREATE TABLE etiqueta (
    id_transaccion   TEXT PRIMARY KEY REFERENCES fact_transferencia(id_transaccion),
    fraude           INTEGER NOT NULL,
    tipo_fraude      TEXT,                    -- toma_de_cuenta / estafa
    fuente           TEXT NOT NULL,           -- revision / reclamo
    ts_conocimiento  TEXT NOT NULL            -- cuándo lo supo el banco (para medir la madurez)
);

CREATE TABLE cuenta_cerrada (
    id_cliente   TEXT PRIMARY KEY REFERENCES dim_cliente(id_cliente),
    fecha_cierre TEXT NOT NULL,
    motivo       TEXT
);

CREATE INDEX ix_tx_cliente_ts ON fact_transferencia(id_cliente, ts_epoch);
CREATE INDEX ix_tx_llave_ts   ON fact_transferencia(id_llave_destino, ts_epoch);
CREATE INDEX ix_tx_fecha      ON fact_transferencia(fecha);
CREATE INDEX ix_ev_cliente_ts ON fact_evento_seguridad(id_cliente, evento, ts_epoch);
CREATE INDEX ix_sim_cliente   ON fact_cambio_sim(id_cliente, ts_epoch);
CREATE INDEX ix_rec_tx        ON fact_reclamo(id_transaccion);
