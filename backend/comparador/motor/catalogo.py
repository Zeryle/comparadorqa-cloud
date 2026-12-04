# -*- coding: utf-8 -*-
"""Catálogo del demo: juegos, versión y tecnología (`catalog`, `resolve_game`).

Portado de ComparadorQA (`comparador/motor/catalogo.py`). Cambios mínimos:
- Las URLs salen de variables de entorno (QA_DEMO_URL, QA_DEMO_PLAYER), sin valor
  por defecto: el repositorio es público.
- Sin las carpetas de Drive (Cloud no usa Drive).
"""
import json
import re
import threading
import time
import urllib.error

from .. import config as _config
from . import cache, red

GVERSION_RE = re.compile(rb'gversion\s*:\s*"([^"]+)"')


class SinConfigurar(RuntimeError):
    """Falta QA_DEMO_URL / QA_CDN_URL: no hay catálogo del demo ni CDN."""


def _demo():
    url = _config.get_config().demo_url
    if not url:
        raise SinConfigurar("el catálogo del demo no está configurado (QA_DEMO_URL)")
    return url


def url_demopage():
    return _demo() + "/demopage"


def _url_loadgame(game_id):
    """La página de loadgame del juego: trae `gversion` (y `gcommon`) en el HTML."""
    return (_demo() + "/loadgame/loadgame?playerid=" + _config.get_config().demo_player
            + "&variation=0&gameid=" + game_id + "&skin=habanero&lang=eng&uid=4")


# ---------------- Versiones de la build (loadgame) ----------------
_MEMO_MAX = 512
_versiones = None
_versiones_lock = threading.Lock()


def _memo_versiones():
    global _versiones
    with _versiones_lock:
        if _versiones is None:
            _versiones = cache.MemoTTL(ttl=_config.get_config().memo_ttl, maximo=_MEMO_MAX)
        return _versiones


def versiones_de(game_id, fetch=None):
    """`(gversion, gcommon)` del loadgame del juego, memorizado `QA_MEMO_TTL`.

    Solo se guarda lo que el demo RESPONDIÓ; un 5xx o un timeout suben sin dejar
    nada en el memo. Con `fetch` (pruebas) no se usa ni se llena el memo.
    """
    memo = None if fetch else _memo_versiones()
    if memo is not None:
        par = memo.get(game_id, cache._FALTA)
        if par is not cache._FALTA:
            return par
    html = (fetch or red._get_retry)(_url_loadgame(game_id))
    gv = GVERSION_RE.search(html)
    cv = re.search(rb'gcommon\s*:\s*"([^"]+)"', html)
    par = (gv.group(1).decode() if gv else "", cv.group(1).decode() if cv else "")
    if memo is not None:
        memo.put(game_id, par)
    return par


def reset_versiones():
    global _versiones
    with _versiones_lock:
        _versiones = None


# ---------------- Catálogo ----------------
_CATALOG_FAIL_TTL = 60           # tras un fallo, no volver a pedirle al demo por 60 s
ERRORES_CATALOGO = red.ERRORES_HTTP + (RuntimeError,)


def _ahora():
    return time.time()


class Catalogo:
    """El catálogo del demo con su candado.

    El ÉXITO se recuerda `QA_CATALOGO_TTL` segundos. Si el refresco falla, se
    sigue con la lista anterior y `aviso` dice por qué. El FALLO (sin catálogo
    bueno todavía) se recuerda `ttl_fallo` segundos y las llamadas siguientes
    fallan al instante."""

    def __init__(self, cargar, ttl_fallo):
        self._cargar, self._ttl_fallo = cargar, ttl_fallo
        self._lock = threading.Lock()
        self.lista, self.fallo_hasta, self.vence, self.aviso = None, 0.0, 0.0, ""

    def obtener(self):
        with self._lock:
            now = _ahora()
            if self.lista is not None and now < self.vence:
                return self.lista
            if now < self.fallo_hasta:
                if self.lista is not None:
                    return self.lista
                raise RuntimeError("el catálogo del demo está caído (fallo reciente, "
                                   "se reintenta en unos segundos)")
            try:
                self.lista = self._cargar()
            except ERRORES_CATALOGO as e:
                self.fallo_hasta = now + self._ttl_fallo
                if self.lista is None:
                    raise
                self.aviso = aviso_sin_refrescar(e)
                return self.lista
            self.aviso = ""
            ttl = _config.get_config().catalogo_ttl
            self.vence = now + ttl if ttl else float("inf")
            return self.lista

    def reset(self):
        with self._lock:
            self.lista, self.fallo_hasta, self.vence, self.aviso = None, 0.0, 0.0, ""


def aviso_sin_refrescar(error):
    return ("no pude refrescar el catálogo del demo (%s): sigo con la lista anterior, "
            "así que puede que algún juego haya publicado una versión nueva" % error)


def aviso_catalogo():
    """El aviso del último intento de refresco ("" si el catálogo está al día)."""
    return _catalogo.aviso


def catalog(fetch=None):
    """Catálogo del demo. `fetch(url) -> bytes` reemplaza a la red (pruebas) y
    entonces no se usa ni se llena la memoria del proceso."""
    if fetch is not None:
        return _bajar_catalogo(fetch)
    return _catalogo.obtener()


def _bajar_catalogo(fetch=None):
    data = json.loads((fetch or red._get_retry)(url_demopage()))
    # Una fila incompleta se SALTA, no tumba el catálogo entero; y una lista
    # VACÍA no es un éxito (el demo renombró `Versions` o respondió otra cosa).
    filas = data.get("Versions") if isinstance(data, dict) else None
    if not isinstance(filas, list):
        raise RuntimeError("el catálogo del demo no trae la lista 'Versions' "
                           "(claves: %s)" % (", ".join(sorted(data)[:8])
                                             if isinstance(data, dict) else type(data).__name__))
    cat = []
    for v in filas:
        if not isinstance(v, dict):
            continue
        gid, gname = v.get("game_id"), v.get("game_name")
        if not isinstance(gid, str) or not gid.strip() or not isinstance(gname, str):
            continue
        lv = v.get("latest_version") if isinstance(v.get("latest_version"), dict) else {}
        cat.append({"game_id": gid.strip(), "game_name": gname,
                    "game_tech": (v.get("game_tech") or "").strip()
                    if isinstance(v.get("game_tech"), str) else "",
                    "catalog_version": lv.get("game_version") or ""})
    if not cat:
        raise RuntimeError("el catálogo del demo llegó sin ningún juego legible "
                           "(%d filas)" % len(filas))
    return cat


_catalogo = Catalogo(_bajar_catalogo, _CATALOG_FAIL_TTL)


def buscar(cat, query):
    """Código exacto, nombre exacto o nombre que contiene (el orden del original)."""
    q = (query or "").strip().lower()
    if not q:
        return None
    for g in cat:
        if g["game_id"].lower() == q:
            return g
    for g in cat:
        if g["game_name"].lower() == q:
            return g
    for g in cat:
        if q in g["game_name"].lower():
            return g
    return None


def resolve_game(query, with_version=True, fetch=None):
    """Resuelve por código exacto, nombre exacto o nombre que contiene.
    with_version=False evita el GET a loadgame (que solo sirve para game_version)."""
    if not (query or "").strip():
        return None
    g = buscar(catalog(fetch), query)
    if g is None:
        return None
    return {**g, "game_version": _version_of(g, fetch) if with_version else ""}


def _version_of(g, fetch=None):
    """Versión publicada del juego. El catálogo ya la trae; el GET a loadgame
    queda de respaldo para un catálogo que no la incluyera."""
    if g.get("catalog_version"):
        return g["catalog_version"]
    try:
        url = _url_loadgame(g["game_id"])
        html = fetch(url) if fetch else red._get_retry(url, tries=1)
        m = GVERSION_RE.search(html)
        if m:
            return m.group(1).decode()
    except red._ERRORES_RED as e:
        if isinstance(e, urllib.error.HTTPError):
            e.close()
        red.log.warning("loadgame no respondió por %s: %s", g.get("game_id"), e)
    return ""
