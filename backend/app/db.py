"""Acceso a PostgreSQL (psycopg 3, sin ORM: son pocas consultas)."""
import json
import logging
import os
import threading

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

log = logging.getLogger("uvicorn.error")

# Migración idempotente: el volumen de producción ya existe y PostgreSQL solo
# ejecuta db/init/ con el volumen vacío, así que lo nuevo del esquema lo aplica la
# API en su primera conexión (IF NOT EXISTS: correrla dos veces no hace nada).
# - juegos.origen: 'importado' (app.importar / semilla) o 'cdn' (bajado del CDN).
# - textos_juego.version: la versión publicada de la que salió cada archivo. Con el
#   CDN la clave efectiva es juego + versión + archivo: si el demo publica otra
#   versión, lo guardado deja de valer y se vuelve a bajar.
# - descargas_cdn: qué idiomas de qué versión ya están completos en textos_juego.
# - textos_juego.crudo: el JSON tal como vino del CDN. JSONB reordena las claves, y el
#   motor recorre esa estructura: con el orden cambiado, el inventario GAME_ONLY sale en
#   otro orden y un texto repetido en dos sitios apunta a otro sitio. Guardar el texto
#   original hace que la comparación con caché dé EXACTAMENTE lo mismo que la primera.
_MIGRACION = (
    "ALTER TABLE juegos ADD COLUMN IF NOT EXISTS origen TEXT NOT NULL DEFAULT 'importado'",
    "ALTER TABLE juegos ADD COLUMN IF NOT EXISTS tecnologia TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE textos_juego ADD COLUMN IF NOT EXISTS version TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE textos_juego ADD COLUMN IF NOT EXISTS crudo TEXT",
    # La versión publicada de la que salió cada comparación: el lote evita repetir
    # un documento cuyo sha256 ya está comparado contra esta misma versión.
    "ALTER TABLE comparaciones ADD COLUMN IF NOT EXISTS version TEXT NOT NULL DEFAULT ''",
    """CREATE TABLE IF NOT EXISTS descargas_cdn (
           juego_id INTEGER NOT NULL REFERENCES juegos(id) ON DELETE CASCADE,
           version  TEXT NOT NULL,
           lang     TEXT NOT NULL,
           meta     JSONB NOT NULL DEFAULT '{}',   -- url del info.json, versión común...
           bajado   TIMESTAMPTZ NOT NULL DEFAULT now(),
           PRIMARY KEY (juego_id, version, lang))""",
)
_migrado = False
_migrado_lock = threading.Lock()


def _dsn():
    return os.environ.get("DATABASE_URL", "postgresql://qa:qa@db:5432/comparadorqa")


def _crudo(v):
    """El JSON como texto, con el orden de claves que traía. `crudo` conserva el orden
    del archivo original (JSONB no lo hace) y con él la comparación da lo mismo siempre."""
    return json.dumps(v, ensure_ascii=False)


def _migrar(c):
    global _migrado
    with _migrado_lock:
        if _migrado:
            return
        with c.transaction():
            c.execute("SELECT pg_advisory_xact_lock(7331)")   # varias réplicas a la vez
            for sql in _MIGRACION:
                c.execute(sql)
        _migrado = True
        log.info("Esquema al día (migración idempotente aplicada)")


def conectar():
    # connect_timeout corto: si la BD está caída, /api/health responde 503 enseguida.
    c = psycopg.connect(_dsn(), connect_timeout=3, row_factory=dict_row)
    if not _migrado:
        try:
            _migrar(c)
        except Exception:
            c.close()
            raise
    return c


def ping():
    with conectar() as c:
        c.execute("SELECT 1")


def juegos():
    """Catálogo con los idiomas publicados (los que tienen info_<lang>.json)."""
    with conectar() as c:
        return c.execute("""
            SELECT j.codigo, j.nombre, j.version,
                   array_agg(substring(t.archivo from '^info_(.+)\\.json$') ORDER BY t.archivo)
                     FILTER (WHERE t.archivo LIKE 'info\\_%%') AS idiomas
            FROM juegos j JOIN textos_juego t ON t.juego_id = j.id
            GROUP BY j.id ORDER BY j.nombre""").fetchall()


def juego_id(codigo):
    """Id en la tabla `juegos` de ese código, o None si todavía no está guardado."""
    with conectar() as c:
        j = c.execute("SELECT id FROM juegos WHERE codigo = %s", (codigo,)).fetchone()
    return j["id"] if j else None


def juego(codigo):
    """(fila del juego, {archivo: json}) o (None, {})."""
    with conectar() as c:
        j = c.execute("SELECT id, codigo, nombre, version FROM juegos WHERE codigo = %s",
                      (codigo,)).fetchone()
        if not j:
            return None, {}
        textos = c.execute("""SELECT archivo, COALESCE(crudo, contenido::text) AS texto
                              FROM textos_juego WHERE juego_id = %s ORDER BY archivo""",
                           (j["id"],)).fetchall()
        return j, {t["archivo"]: json.loads(t["texto"]) for t in textos}


def juego_por_consulta(q):
    """Como `resolve_game` del original sobre los juegos guardados: código exacto,
    nombre exacto o nombre que contiene. (fila, {archivo: json}) o (None, {})."""
    q = (q or "").strip()
    if not q:
        return None, {}
    with conectar() as c:
        j = c.execute("""
            SELECT codigo FROM juegos
            WHERE lower(codigo) = lower(%(q)s) OR lower(nombre) = lower(%(q)s)
               OR strpos(lower(nombre), lower(%(q)s)) > 0
            ORDER BY lower(codigo) = lower(%(q)s) DESC, lower(nombre) = lower(%(q)s) DESC, nombre
            LIMIT 1""", {"q": q}).fetchone()
    return juego(j["codigo"]) if j else (None, {})


def textos_cdn(codigo, version, lang):
    """Lo ya bajado del CDN para ese juego, versión e idioma: (fila, {archivo: json},
    meta) o None si falta (o si se guardó otra versión)."""
    with conectar() as c:
        d = c.execute("""
            SELECT j.id, j.codigo, j.nombre, j.version, d.meta
            FROM descargas_cdn d JOIN juegos j ON j.id = d.juego_id
            WHERE j.codigo = %s AND d.version = %s AND d.lang = %s AND j.version = %s""",
                      (codigo, version, lang, version)).fetchone()
        if not d:
            return None
        textos = c.execute("""SELECT archivo, COALESCE(crudo, contenido::text) AS texto
                              FROM textos_juego WHERE juego_id = %s AND version = %s
                              ORDER BY archivo""", (d["id"], version)).fetchall()
        meta = d.pop("meta")
        return d, {t["archivo"]: json.loads(t["texto"]) for t in textos}, meta


def guardar_cdn(codigo, nombre, version, tecnologia, lang, archivos, meta, completo=True):
    """Guarda lo bajado del CDN (caché). Si la versión publicada cambió, lo de la
    versión anterior se borra. `completo=False` (algo no respondió) guarda los textos
    pero no marca el idioma como bajado: la próxima vez se vuelve a pedir."""
    with conectar() as c, c.transaction():
        j = c.execute("""
            INSERT INTO juegos (codigo, nombre, version, origen, tecnologia)
            VALUES (%s, %s, %s, 'cdn', %s)
            ON CONFLICT (codigo) DO UPDATE SET nombre = EXCLUDED.nombre, origen = 'cdn',
                tecnologia = EXCLUDED.tecnologia
            RETURNING id, codigo, nombre, version""",
                      (codigo, nombre, version, tecnologia)).fetchone()
        if j["version"] != version:
            c.execute("DELETE FROM textos_juego WHERE juego_id = %s", (j["id"],))
            c.execute("DELETE FROM descargas_cdn WHERE juego_id = %s", (j["id"],))
            c.execute("UPDATE juegos SET version = %s, cargado = now() WHERE id = %s",
                      (version, j["id"]))
            j["version"] = version
        with c.cursor() as cur:
            cur.executemany("""
                INSERT INTO textos_juego (juego_id, archivo, contenido, crudo, version)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (juego_id, archivo) DO UPDATE
                   SET contenido = EXCLUDED.contenido, crudo = EXCLUDED.crudo,
                       version = EXCLUDED.version""",
                            [(j["id"], a, Jsonb(v), _crudo(v), version)
                             for a, v in sorted(archivos.items())])
        if completo:
            c.execute("""
                INSERT INTO descargas_cdn (juego_id, version, lang, meta) VALUES (%s, %s, %s, %s)
                ON CONFLICT (juego_id, version, lang) DO UPDATE
                   SET meta = EXCLUDED.meta, bajado = now()""",
                      (j["id"], version, lang, Jsonb(meta)))
        return j


def cargar_juego(codigo, nombre, version, archivos):
    """Crea o reemplaza un juego y sus textos en una transacción. Devuelve el id."""
    with conectar() as c, c.transaction():
        jid = c.execute("""
            INSERT INTO juegos (codigo, nombre, version) VALUES (%s, %s, %s)
            ON CONFLICT (codigo) DO UPDATE
               SET nombre = EXCLUDED.nombre, version = EXCLUDED.version, cargado = now()
            RETURNING id""", (codigo, nombre, version)).fetchone()["id"]
        c.execute("DELETE FROM textos_juego WHERE juego_id = %s", (jid,))
        with c.cursor() as cur:
            cur.executemany("""INSERT INTO textos_juego (juego_id, archivo, contenido, crudo)
                               VALUES (%s, %s, %s, %s)""",
                            [(jid, a, Jsonb(v), _crudo(v)) for a, v in sorted(archivos.items())])
        return jid


def guardar(juego_id, documento, sha256, res, version=""):
    """Guarda la comparación y sus filas en una transacción; devuelve el id."""
    with conectar() as c, c.transaction():
        cid = c.execute("""
            INSERT INTO comparaciones (juego_id, lang, documento, sha256, pares, conteos,
                                       sin_revisar, version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (juego_id, res.lang, documento, sha256, res.pares, Jsonb(res.counts),
                         res.sin_revisar, version)).fetchone()["id"]
        with c.cursor() as cur:
            cur.executemany("""
                INSERT INTO filas (comparacion_id, orden, seccion, en, doc_texto, juego_texto, estado, clave)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                            [(cid, i, f["seccion"], f["en"], f["doc_texto"], f["juego_texto"],
                              f["estado"], f["clave"]) for i, f in enumerate(res.filas)])
        return cid


_RESUMEN = """
    SELECT c.id, j.codigo AS juego, j.nombre, c.lang, c.documento, c.pares, c.conteos,
           c.sin_revisar, c.creada
    FROM comparaciones c JOIN juegos j ON j.id = c.juego_id"""


def existente(juego_id, sha256, version):
    """Id de la comparación ya guardada con ese documento y esa versión de textos,
    o None. Es lo que el lote usa para no repetir trabajo."""
    with conectar() as c:
        r = c.execute("""SELECT id FROM comparaciones
                         WHERE juego_id = %s AND sha256 = %s AND version = %s
                         ORDER BY id DESC LIMIT 1""", (juego_id, sha256, version)).fetchone()
        return r["id"] if r else None


def _ultima_por_documento():
    """La última comparación de cada (juego, sha256): una fila por documento."""
    return """SELECT DISTINCT ON (c.juego_id, c.sha256)
                     c.id, j.codigo AS juego, j.nombre, c.lang, c.documento, c.pares,
                     c.conteos, c.sin_revisar, c.creada, c.version
              FROM comparaciones c JOIN juegos j ON j.id = c.juego_id
              ORDER BY c.juego_id, c.sha256, c.id DESC"""


def resumen():
    """Lo de arriba del Historial: cuántos documentos, juegos e idiomas, los
    totales por estado (de la última comparación de cada documento, para no sumar
    dos veces el mismo trabajo) y la fecha de la última."""
    with conectar() as c:
        filas = c.execute(_ultima_por_documento()).fetchall()
        estados = {}
        for f in filas:
            for k, v in (f["conteos"] or {}).items():
                estados[k] = estados.get(k, 0) + int(v or 0)
        return {"documentos": len(filas),
                "juegos": len({f["juego"] for f in filas}),
                "idiomas": len({f["lang"] for f in filas}),
                "estados": estados,
                "ultima": max((f["creada"] for f in filas), default=None)}


def por_juego_lang():
    """El último resultado de cada juego → idioma, para la tabla del Historial."""
    with conectar() as c:
        return c.execute("""
            SELECT DISTINCT ON (j.codigo, c.lang)
                   c.id, j.codigo AS juego, j.nombre, c.lang, c.documento, c.pares,
                   c.conteos, c.sin_revisar, c.creada
            FROM comparaciones c JOIN juegos j ON j.id = c.juego_id
            ORDER BY j.codigo, c.lang, c.id DESC""").fetchall()


def historial(limite=50):
    with conectar() as c:
        return c.execute(_RESUMEN + " ORDER BY c.id DESC LIMIT %s", (limite,)).fetchall()


def detalle(cid):
    with conectar() as c:
        cab = c.execute(_RESUMEN + " WHERE c.id = %s", (cid,)).fetchone()
        if not cab:
            return None
        cab["filas"] = c.execute("""
            SELECT seccion, en, doc_texto, juego_texto, estado, clave
            FROM filas WHERE comparacion_id = %s ORDER BY orden""", (cid,)).fetchall()
        return cab
