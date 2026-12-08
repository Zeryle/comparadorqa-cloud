"""API de ComparadorQA Cloud (capa de negocio). Documentación interactiva en /docs."""
import base64
import binascii
import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from comparador import motor
from comparador.config import get_config

from . import db, drive, lote, servicio, textos

log = logging.getLogger("uvicorn.error")
MAX_DOCX = 10 * 1024 * 1024
VERSION = os.environ.get("APP_VERSION", "dev")


def _calentar_drive():
    """El primer recorrido de la carpeta se hace al arrancar, no en la primera
    visita: la página abre con la lista ya lista (si tarda, la petición espera)."""
    try:
        drive.lista()
        log.info("lista de Drive al día: %d documentos", len(drive.cuerpo_lista().get("docx", [])))
    except Exception as e:  # noqa: BLE001 — sin Drive se sigue igual
        log.warning("no pude precalentar la lista de Drive: %s", e)


@asynccontextmanager
async def lifespan(_app):
    if drive.disponible():
        threading.Thread(target=_calentar_drive, name="drive-calentar", daemon=True).start()
    yield


app = FastAPI(title="ComparadorQA Cloud API", version=VERSION, lifespan=lifespan,
              description="Compara documentos de traducción (.docx) contra los textos "
                          "publicados de un juego. Motor determinista de ComparadorQA.",
              docs_url="/docs", openapi_url="/api/openapi.json")


@app.get("/api/health", tags=["sistema"])
def health():
    """Estado de la API y de la base de datos. 503 si la BD no responde."""
    estado = {"api": "ok", "db": "ok", "version": VERSION, "host": os.environ.get("HOSTNAME", ""),
              "textos": "cdn" if get_config().cdn_activo else "postgres",
              "drive": "on" if drive.disponible() else "off"}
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


@app.get("/api/games", tags=["catalogo"])
def games(q: str = ""):
    """Catálogo como en el original: el del demo (con QA_DEMO_URL y QA_CDN_URL) o,
    sin él, los juegos guardados en PostgreSQL. Si el demo no responde se usan los de
    PostgreSQL y `aviso` lo dice."""
    return textos.catalogo(q)


@app.get("/api/langmap", tags=["catalogo"])
def langmap():
    """Palabras clave nombre-de-archivo -> idioma (LANG_KEYWORDS), códigos e idiomas
    con su nombre: la página deduce el idioma de cada .docx con esto (como el original)."""
    return {"keywords": [[k, v] for k, v in motor.LANG_KEYWORDS], "langs": motor.LANGS,
            "idiomas": [[i.codigo, i.nombre_es] for i in motor.IDIOMAS]}


def _error(e, game="", lang=""):
    """Un `NoSeCompara` como lo responde /api/compare del original: {error, motivo}."""
    cuerpo = {"error": str(e)}
    if e.motivo:
        cuerpo.update(motivo=e.motivo, game=game, lang=lang)
    return JSONResponse(cuerpo, status_code=e.http)


@app.post("/api/compare", tags=["comparaciones"])
async def compare(request: Request):
    """Compara un .docx con los textos del juego (como `POST /api/compare` del original).

    Acepta JSON `{game, lang, docx (base64), docx_name}` o multipart
    (`game`, `lang`, `documento`). `lang` vacío o `auto`: por el documento.
    Devuelve `{counts, results, meta, avisos, sin_revisar?, id}`; los errores,
    `{error, motivo}` con 404 (juego no encontrado), 409 (idioma_no_publicado) o
    503 (cdn_no_responde). Cada comparación queda en el historial."""
    tipo = request.headers.get("content-type", "")
    if tipo.startswith("multipart/form-data"):
        form = await request.form()
        game, lang = str(form.get("game") or ""), str(form.get("lang") or "")
        doc = form.get("documento")
        if doc is None or isinstance(doc, str):
            return JSONResponse({"error": "Falta 'documento' (.docx)"}, status_code=400)
        datos, nombre = await doc.read(MAX_DOCX + 1), doc.filename or "documento.docx"
    else:
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "El cuerpo no es JSON ni multipart"}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"error": "El cuerpo debe ser un objeto JSON"}, status_code=400)
        game, lang = str(body.get("game") or ""), str(body.get("lang") or "")
        drive_id = str(body.get("drive_id") or "").strip()
        if drive_id:
            # El documento no viaja en la petición: se baja de Drive con el id.
            if not drive.disponible():
                return JSONResponse({"error": "Drive no está configurado en esta API "
                                              "(QA_DRIVE_TOKEN y QA_DRIVE_DOCX_FOLDER)."},
                                    status_code=503)
            try:
                nombre, datos = await run_in_threadpool(drive.descargar, drive_id)
            except drive.cliente.ERRORES as e:
                return JSONResponse({"error": "No pude bajar el documento de Drive: %s" % e},
                                    status_code=502)
        else:
            nombre = str(body.get("docx_name") or "documento.docx")
            try:
                datos = base64.b64decode(str(body.get("docx") or ""), validate=True)
            except (binascii.Error, ValueError):
                return JSONResponse({"error": "'docx' no es base64 válido"}, status_code=400)
            if not datos:
                return JSONResponse({"error": "Falta 'docx' (el documento en base64)"},
                                    status_code=400)
    if len(datos) > MAX_DOCX:
        return JSONResponse({"error": "El documento supera 10 MB."}, status_code=413)
    if lang in ("", "auto"):        # como la página del original: primero el nombre del archivo
        lang = servicio.idioma_por_nombre(nombre)
    try:
        c = await run_in_threadpool(textos.comparar, game, lang, datos, nombre)
    except servicio.NoSeCompara as e:
        return _error(e, game.strip(), lang)
    return c.respuesta()


@app.post("/api/comparaciones", status_code=201, tags=["comparaciones"])
async def crear_comparacion(juego: str = Form(..., examples=["G113"]),
                            lang: str = Form("", description="esp, fra... vacío: por el nombre"),
                            documento: UploadFile = File(...)):
    """Compara el .docx con los textos del juego, guarda el resultado y lo devuelve."""
    datos = await documento.read(MAX_DOCX + 1)
    if len(datos) > MAX_DOCX:
        raise HTTPException(413, "El documento supera 10 MB.")
    nombre = documento.filename or "documento.docx"
    lang = lang or servicio.idioma_por_nombre(nombre)
    try:
        c = await run_in_threadpool(textos.comparar, juego, lang, datos, nombre)
    except servicio.NoSeCompara as e:
        raise HTTPException(e.http, str(e)) from None
    return db.detalle(c.id)


@app.get("/api/drive", tags=["drive"])
def drive_lista(refresh: int = 0):
    """Los .docx de la carpeta de Drive, como `GET /api/drive` del original.

    Caché en memoria de QA_DRIVE_TTL segundos (5 min por defecto); `?refresh=1`
    vuelve a recorrer la carpeta. Sin QA_DRIVE_TOKEN y QA_DRIVE_DOCX_FOLDER
    responde `{authed: false}` y la página no muestra la sección."""
    return drive.cuerpo_lista(force=refresh == 1)


@app.get("/api/historial/resumen", tags=["comparaciones"])
def historial_resumen():
    """Lo de arriba del Historial: totales por estado y el último resultado de cada
    juego → idioma (una fila por par, la más reciente)."""
    return {"resumen": db.resumen(), "juegos": db.por_juego_lang()}


@app.post("/api/lote", status_code=201, tags=["lote"])
async def lote_iniciar(request: Request):
    """Arranca una pasada completa: los documentos de Drive de los juegos pedidos
    (vacío = todos los que tengan documentos) se comparan uno tras otro. Devuelve el
    trabajo; el progreso se sigue con GET /api/lote/{id}."""
    try:
        body = await request.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    juegos = [str(j) for j in (body.get("juegos") or []) if str(j).strip()]
    try:
        t = lote.iniciar(juegos, bool(body.get("forzar")))
    except RuntimeError as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    return t.a_dict()


@app.get("/api/lote", tags=["lote"])
def lote_listar():
    """Los trabajos de esta ejecución (el más nuevo primero)."""
    return {"trabajos": lote.listar()}


@app.get("/api/lote/{tid}", tags=["lote"])
def lote_estado(tid: str):
    """Progreso de una pasada: estado, hechos/total, el documento en curso y el
    resumen acumulado."""
    t = lote.estado(tid)
    if not t:
        raise HTTPException(404, "No existe el trabajo %s." % tid)
    return t.a_dict()


@app.post("/api/lote/{tid}/cancelar", tags=["lote"])
def lote_cancelar(tid: str):
    """Pide a la pasada que pare: el documento en curso termina y no empieza otro."""
    if not lote.estado(tid):
        raise HTTPException(404, "No existe el trabajo %s." % tid)
    return {"cancelado": lote.cancelar(tid)}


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
