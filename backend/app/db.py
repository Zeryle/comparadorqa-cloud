"""Acceso a PostgreSQL (psycopg 3, sin ORM: son cuatro consultas)."""
import os

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


def _dsn():
    return os.environ.get("DATABASE_URL", "postgresql://qa:qa@db:5432/comparadorqa")


def conectar():
    # connect_timeout corto: si la BD está caída, /api/health responde 503 enseguida.
    return psycopg.connect(_dsn(), connect_timeout=3, row_factory=dict_row)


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


def juego(codigo):
    """(fila del juego, {archivo: json}) o (None, {})."""
    with conectar() as c:
        j = c.execute("SELECT id, codigo, nombre, version FROM juegos WHERE codigo = %s",
                      (codigo,)).fetchone()
        if not j:
            return None, {}
        textos = c.execute("SELECT archivo, contenido FROM textos_juego WHERE juego_id = %s",
                           (j["id"],)).fetchall()
        return j, {t["archivo"]: t["contenido"] for t in textos}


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
            cur.executemany("INSERT INTO textos_juego (juego_id, archivo, contenido) VALUES (%s, %s, %s)",
                            [(jid, a, Jsonb(v)) for a, v in sorted(archivos.items())])
        return jid


def guardar(juego_id, documento, sha256, res):
    """Guarda la comparación y sus filas en una transacción; devuelve el id."""
    with conectar() as c, c.transaction():
        cid = c.execute("""
            INSERT INTO comparaciones (juego_id, lang, documento, sha256, pares, conteos, sin_revisar)
            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                        (juego_id, res.lang, documento, sha256, res.pares, Jsonb(res.counts),
                         res.sin_revisar)).fetchone()["id"]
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
