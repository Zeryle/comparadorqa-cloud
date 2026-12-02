"""API de ComparadorQA Cloud (capa de negocio). Documentación interactiva en /docs."""
import hashlib
import logging
import os

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from comparador import motor

from . import db, servicio

log = logging.getLogger("uvicorn.error")
MAX_DOCX = 10 * 1024 * 1024
VERSION = os.environ.get("APP_VERSION", "dev")

app = FastAPI(title="ComparadorQA Cloud API", version=VERSION,
              description="Compara documentos de traducción (.docx) contra los textos "
                          "publicados de un juego. Motor determinista de ComparadorQA.",
              docs_url="/docs", openapi_url="/api/openapi.json")


@app.get("/api/health", tags=["sistema"])
def health():
    """Estado de la API y de la base de datos. 503 si la BD no responde."""
    estado = {"api": "ok", "db": "ok", "version": VERSION, "host": os.environ.get("HOSTNAME", "")}
    try:
        db.ping()
    except Exception as e:  # noqa: BLE001 — cualquier fallo de la BD es "caída"
        log.warning("BD no disponible: %s", e)
        estado["db"] = "caida"
        return JSONResponse(estado, status_code=503)
    return estado


@app.get("/api/juegos", tags=["catalogo"])
def juegos():
    """Catálogo de juegos con los idiomas publicados."""
    return db.juegos()


@app.get("/api/idiomas", tags=["catalogo"])
def idiomas():
    """Códigos de idioma del motor con su nombre en español."""
    return {i.codigo: i.nombre_es for i in motor.IDIOMAS}


@app.post("/api/comparaciones", status_code=201, tags=["comparaciones"])
async def crear_comparacion(juego: str = Form(..., examples=["G113"]),
                            lang: str = Form("", description="esp, fra... vacío: por el nombre"),
                            documento: UploadFile = File(...)):
    """Compara el .docx con los textos del juego, guarda el resultado y lo devuelve."""
    datos = await documento.read(MAX_DOCX + 1)
    if len(datos) > MAX_DOCX:
        raise HTTPException(413, "El documento supera 10 MB.")
    fila_juego, textos = db.juego(juego)
    if not fila_juego:
        raise HTTPException(404, "No existe el juego '%s'." % juego)
    nombre = documento.filename or "documento.docx"
    lang = lang or servicio.idioma_por_nombre(nombre)
    try:
        res = servicio.comparar(datos, textos, lang)
    except servicio.NoSeCompara as e:
        raise HTTPException(e.http, str(e)) from None
    cid = db.guardar(fila_juego["id"], nombre, hashlib.sha256(datos).hexdigest(), res)
    return db.detalle(cid)


@app.get("/api/comparaciones", tags=["comparaciones"])
def listar_comparaciones(limite: int = 50):
    """Últimas comparaciones (resumen)."""
    return db.historial(min(max(limite, 1), 200))


@app.get("/api/comparaciones/{cid}", tags=["comparaciones"])
def ver_comparacion(cid: int):
    """Una comparación con todas sus filas."""
    d = db.detalle(cid)
    if not d:
        raise HTTPException(404, "No existe la comparación %d." % cid)
    return d


@app.post("/api/caos/caida", tags=["sistema"])
def caida():
    """Prueba de tolerancia a fallos: el proceso termina como si fallara de verdad.

    Solo con CHAOS_ENABLED=1. `restart: always` debe levantar el contenedor solo.
    """
    if os.environ.get("CHAOS_ENABLED") != "1":
        raise HTTPException(403, "La prueba de caída está desactivada (CHAOS_ENABLED=0).")
    log.error("Caída provocada por /api/caos/caida: el proceso termina con código 1")
    os._exit(1)
