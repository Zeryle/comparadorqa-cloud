"""Drive para la API de Cloud: token en memoria, lista con caché y descarga.

El token se LEE de QA_DRIVE_TOKEN (montado en solo lectura) y el access token
vive en memoria: no se escribe en disco nunca. Sin las dos variables
(QA_DRIVE_TOKEN y QA_DRIVE_DOCX_FOLDER) esto no se llama: la sección Drive no
aparece y todo sigue como sin Drive.
"""
import json
import logging
import threading
import time

from comparador import config
from comparador.drive import cliente, oauth
from comparador.drive import lista as lista_drive

log = logging.getLogger("uvicorn.error")

_TOPE_MEMORIA = 40          # documentos que se guardan en RAM (los últimos)


class _Tokens:
    """Access token en memoria. `obtener` renueva con el refresh_token del JSON."""

    def __init__(self):
        self._candado = threading.Lock()
        self._token, self._vence = "", 0.0

    def leer_credencial(self):
        """El JSON del token, o None. Solo lectura."""
        ruta = config.get_config().drive_token
        if not ruta:
            return None
        try:
            with open(ruta, encoding="utf-8") as f:
                tok = json.load(f)
        except (OSError, ValueError):
            return None
        return tok if isinstance(tok, dict) and tok.get("refresh_token") else None

    def vigente(self):
        with self._candado:
            return self._token if self._token and time.time() < self._vence - 30 else ""

    def obtener(self):
        t = self.vigente()
        if t:
            return t
        tok = self.leer_credencial()
        if not tok:
            raise RuntimeError("Google Drive no autenticado: falta el token en QA_DRIVE_TOKEN.")
        at, segundos = oauth.renovar(tok)
        with self._candado:
            self._token, self._vence = at, time.time() + max(60, int(segundos or 3600))
        return at

    def invalidar(self):
        with self._candado:
            self._token, self._vence = "", 0.0


TOKENS = _Tokens()
CLIENTE = cliente.DriveClient(TOKENS.obtener, TOKENS.invalidar)

_candado = threading.Lock()
# Un solo recorrido a la vez: el hilo que precalienta y la primera petición de la
# página pedirían la misma carpeta dos veces. El segundo espera y usa la caché.
_recorrido = threading.Lock()
# Última lista buena: {docx, errores, ts}. Un fallo de Drive no la pisa (como el
# original: se sigue mostrando lo último que sí cargó, junto con el error).
_CACHE = {"docx": [], "errores": [], "ts": 0.0}
# Documentos ya bajados: {file_id: {nombre, mtime, datos, sha256}}.
_DOCS = {}


def disponible():
    """True si hay token legible y carpeta: sin eso la página no muestra Drive."""
    return bool(config.get_config().drive_activo and TOKENS.leer_credencial())


def _fresca(ts, ttl):
    return bool(ts) and time.time() - ts < ttl


def lista(force=False, api=None):
    """(docx, errores, ts) de la carpeta, con caché de QA_DRIVE_TTL segundos.
    `force` (el ?refresh=1 de la página) vuelve a recorrer."""
    cfg = config.get_config()
    if not cfg.drive_activo:
        return [], ["Drive sin configurar (QA_DRIVE_TOKEN y QA_DRIVE_DOCX_FOLDER)."], 0.0
    with _candado:
        docx, errores, ts = _CACHE["docx"], list(_CACHE["errores"]), _CACHE["ts"]
    if not force and _fresca(ts, cfg.drive_ttl) and docx:
        return docx, errores, ts
    with _recorrido:
        with _candado:                  # el otro hilo pudo dejarla lista mientras esperaba
            docx, errores, ts = _CACHE["docx"], list(_CACHE["errores"]), _CACHE["ts"]
        if not force and _fresca(ts, cfg.drive_ttl) and docx:
            return docx, errores, ts
        nuevos, fallos = lista_drive.listar(api or CLIENTE, cfg.drive_docx_folder)
        with _candado:
            if fallos:
                # La lista vieja, si la hay, se sigue sirviendo: es lo último que se vio.
                return list(_CACHE["docx"]), fallos, _CACHE["ts"]
            _CACHE.update(docx=nuevos, errores=[], ts=time.time())
            return nuevos, [], _CACHE["ts"]


def cuerpo_lista(force=False, api=None):
    """Lo que devuelve GET /api/drive, con la misma forma que el original."""
    if not disponible():
        return {"authed": False,
                "error": "Sin token de Drive: define QA_DRIVE_TOKEN con la ruta del JSON "
                         "y QA_DRIVE_DOCX_FOLDER con la carpeta."}
    docx, errores, ts = lista(force=force, api=api)
    return {"authed": True,
            "docx": [{"id": d.get("id", ""), "name": d.get("name", ""),
                      "modifiedTime": d.get("modifiedTime", "")} for d in docx],
            "error": " · ".join(errores), "docx_folder": config.get_config().drive_docx_folder,
            "ts": ts or time.time()}


def nombre_de(file_id, api=None):
    """El nombre del archivo en Drive (con .docx), o '' si no se pudo leer."""
    return lista_drive.meta(api or CLIENTE, file_id).get("name", "")


def descargar(file_id, api=None):
    """(nombre, bytes) de un .docx de Drive. Se guarda en RAM por id y fecha de
    modificación: comparar dos veces el mismo documento no lo vuelve a bajar."""
    api = api or CLIENTE
    with _candado:
        guardado = _DOCS.get(file_id)
    m = lista_drive.meta(api, file_id)
    nombre = lista_drive.con_docx(m.get("name") or (guardado or {}).get("nombre") or "documento.docx")
    mtime = m.get("modifiedTime", "")
    if guardado and guardado["mtime"] == mtime and guardado["datos"]:
        return guardado["nombre"], guardado["datos"]
    datos = api.pedir("files/%s" % file_id, {"alt": "media"}, binario=True)
    if not datos:
        raise ValueError("Drive devolvió el documento %s vacío" % file_id)
    with _candado:
        if len(_DOCS) >= _TOPE_MEMORIA:
            for k in list(_DOCS)[:_TOPE_MEMORIA // 4 or 1]:
                _DOCS.pop(k, None)
        _DOCS[file_id] = {"nombre": nombre, "mtime": mtime, "datos": datos}
    return nombre, datos


def limpiar():
    """Olvida la lista y los documentos (pruebas y ?refresh=1)."""
    with _candado:
        _CACHE.update(docx=[], errores=[], ts=0.0)
        _DOCS.clear()
