-- Esquema inicial. Ver "Modelo de datos" en el documento de diseño.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- similitud de texto para el autocompletado
CREATE EXTENSION IF NOT EXISTS unaccent;  -- quitar tildes al normalizar

-- Una fila por número de registro (signatura) del Registro de Turismo (RTCV).
CREATE TABLE vivienda_turistica (
    signatura            TEXT PRIMARY KEY,           -- formato actual: CV-VUT0052177-V
    signatura_num        INTEGER NOT NULL,           -- 52177: enlaza con el formato antiguo VT-52177-V
    ref_catastral        TEXT,
    rc14                 TEXT,                       -- parcela o edificio (14 primeros caracteres)
    rc_valida            BOOLEAN NOT NULL DEFAULT FALSE,
    rc_origen            TEXT CHECK (rc_origen IN ('gva', 'cruce_direccion')),
    direccion_raw        TEXT NOT NULL,
    via_sigla            TEXT,
    via_nombre           TEXT,
    via_nombre_norm      TEXT,
    numero               TEXT,
    bloque               TEXT,
    escalera             TEXT,
    planta               TEXT,
    puerta               TEXT,
    cp                   TEXT,
    cod_provincia        TEXT NOT NULL,
    cod_municipio_ine    TEXT NOT NULL,
    municipio            TEXT,
    nombre               TEXT,
    web                  TEXT,
    plazas_totales       INTEGER,
    dormitorios          INTEGER,
    superficie           NUMERIC,
    rural                BOOLEAN,
    estudio              BOOLEAN,
    fecha_alta           DATE,                       -- la que publica la GVA
    primera_vez_visto    DATE,                       -- primera ingesta en la que apareció
    ultima_vez_visto     DATE,                       -- última ingesta en la que apareció
    estado               TEXT NOT NULL CHECK (estado IN ('alta', 'baja')),
    fecha_baja           DATE,
    fecha_baja_precision TEXT CHECK (fecha_baja_precision IN ('exacta_gva', 'dia_detectado', 'intervalo')),
    geom                 geometry(Point, 4326)
);
CREATE INDEX vivienda_turistica_signatura_num_idx ON vivienda_turistica (signatura_num);
CREATE INDEX vivienda_turistica_ref_catastral_idx ON vivienda_turistica (ref_catastral);
CREATE INDEX vivienda_turistica_rc14_idx ON vivienda_turistica (rc14);
CREATE INDEX vivienda_turistica_municipio_idx ON vivienda_turistica (cod_provincia, cod_municipio_ine);

-- Historial: altas, bajas, reactivaciones y cambios de cada vivienda.
CREATE TABLE vivienda_evento (
    id        BIGSERIAL PRIMARY KEY,
    signatura TEXT NOT NULL REFERENCES vivienda_turistica (signatura),
    fecha     DATE NOT NULL,
    tipo      TEXT NOT NULL CHECK (tipo IN ('alta', 'baja', 'reactivacion', 'cambio')),
    cambios   JSONB                                  -- {"campo": [antes, después]}
);
CREATE INDEX vivienda_evento_signatura_idx ON vivienda_evento (signatura);

-- Una fila por ejecución de cualquier carga de datos.
CREATE TABLE ingesta (
    id             BIGSERIAL PRIMARY KEY,
    fuente         TEXT NOT NULL CHECK (fuente IN ('rtcv', 'rtcv_historico', 'catastro_cat')),
    resultado      TEXT NOT NULL CHECK (resultado IN ('ok', 'abortada', 'sin_cambios')),
    filas_total    INTEGER,
    filas_valencia INTEGER,
    altas          INTEGER,
    bajas          INTEGER,
    cambios        INTEGER,
    last_modified  TEXT,
    hash           TEXT,
    motivo         TEXT,
    creada_en      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Inmuebles de València según el fichero CAT del Catastro.
CREATE TABLE catastro_inmueble (
    rc20            TEXT PRIMARY KEY,
    rc14            TEXT NOT NULL,
    cod_via         TEXT,
    via_sigla       TEXT,
    via_nombre      TEXT,
    via_nombre_norm TEXT,
    numero          TEXT,
    escalera        TEXT,
    planta          TEXT,
    puerta          TEXT,
    uso             TEXT,
    superficie      INTEGER,
    fecha_carga     DATE NOT NULL
);
CREATE INDEX catastro_inmueble_rc14_idx ON catastro_inmueble (rc14);
CREATE INDEX catastro_inmueble_direccion_idx ON catastro_inmueble (via_nombre_norm, numero);

-- Índice del autocompletado: direcciones del RTCV y del Catastro.
CREATE TABLE direccion_busqueda (
    id            BIGSERIAL PRIMARY KEY,
    texto_norm    TEXT NOT NULL,
    texto_mostrar TEXT NOT NULL,
    origen        TEXT NOT NULL CHECK (origen IN ('rtcv', 'catastro')),
    rc14          TEXT,
    rc20          TEXT,
    signatura     TEXT
);
CREATE INDEX direccion_busqueda_trgm_idx ON direccion_busqueda USING GIN (texto_norm gin_trgm_ops);
