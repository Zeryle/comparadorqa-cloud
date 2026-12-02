-- Esquema de ComparadorQA Cloud. PostgreSQL lo ejecuta solo en el primer arranque
-- (volumen vacío), desde /docker-entrypoint-initdb.d.

-- Catálogo: en el ComparadorQA original venía del demo del proveedor.
CREATE TABLE juegos (
    id      SERIAL PRIMARY KEY,
    codigo  TEXT NOT NULL UNIQUE,          -- G900
    nombre  TEXT NOT NULL                  -- nombre comercial (no se traduce)
);

-- Textos publicados del juego: el info.json de cada idioma (antes, bajado del CDN).
CREATE TABLE textos_juego (
    juego_id  INTEGER NOT NULL REFERENCES juegos(id) ON DELETE CASCADE,
    lang      TEXT    NOT NULL,            -- eng, esp, fra...
    info      JSONB   NOT NULL,
    PRIMARY KEY (juego_id, lang)
);

-- Historial de comparaciones (antes, archivos sueltos en comparativas/).
CREATE TABLE comparaciones (
    id           SERIAL PRIMARY KEY,
    juego_id     INTEGER NOT NULL REFERENCES juegos(id),
    lang         TEXT    NOT NULL,
    documento    TEXT    NOT NULL,         -- nombre del .docx subido
    sha256       TEXT    NOT NULL,
    pares        INTEGER NOT NULL,
    conteos      JSONB   NOT NULL,         -- {"MATCH": 12, "TYPO": 1, ...}
    sin_revisar  BOOLEAN NOT NULL DEFAULT FALSE,
    creada       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE filas (
    comparacion_id  INTEGER NOT NULL REFERENCES comparaciones(id) ON DELETE CASCADE,
    orden           INTEGER NOT NULL,
    seccion         TEXT,
    en              TEXT,
    doc_texto       TEXT,
    juego_texto     TEXT,
    estado          TEXT NOT NULL,         -- MATCH, TYPO, DIFF, NOT_FOUND...
    clave           TEXT,                  -- ruta dentro del info.json
    PRIMARY KEY (comparacion_id, orden)
);

CREATE INDEX comparaciones_creada ON comparaciones (creada DESC);
