# -*- coding: utf-8 -*-
"""Red: lecturas HTTP con tope y reintentos (portado de ComparadorQA, sin Drive)."""
import http.client
import logging
import time
import urllib.error
import urllib.request

from .. import config as _config

UA = {"User-Agent": "Mozilla/5.0"}


class ArchivoDemasiadoGrande(ValueError):
    """Una descarga o un miembro de zip supera el tope: no se lee entero."""


def _max_descarga():
    """Tope de una descarga HTTP (demo, CDN), en bytes: QA_MAX_DESCARGA (64 MB)."""
    return _config.get_config().max_descarga


def _leer_con_tope(r, que):
    """El cuerpo de la respuesta `r` sin cargar más de `_max_descarga()` bytes."""
    tope = _max_descarga()
    largo = r.headers.get("Content-Length") or ""
    grande = largo.isdigit() and int(largo) > tope
    data = b"" if grande else r.read(tope + 1)
    if grande or len(data) > tope:
        raise ArchivoDemasiadoGrande(
            "%s mide más de %.1f MB, el máximo de descarga (QA_MAX_DESCARGA = %d "
            "bytes)" % (que, tope / 1048576, tope))
    return data


# Lo que puede levantar una petición HTTP cuando falla la red o el servidor
# (URLError/HTTPError, timeout, conexión cortada y SSL son OSError; una
# respuesta a medias es HTTPException).
_ERRORES_RED = (OSError, http.client.HTTPException)
# Lo mismo más leer lo que llegó: JSON o UTF-8 inválido, una URL mal armada o
# una respuesta de más de QA_MAX_DESCARGA son ValueError.
ERRORES_HTTP = _ERRORES_RED + (ValueError,)

log = logging.getLogger("comparador.pipeline")


def _get(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return _leer_con_tope(r, url)


def _dormir(segundos):
    """La espera entre reintentos. Las pruebas la cambian por una que no duerme."""
    time.sleep(segundos)


def _get_retry(url, tries=2):
    for i in range(tries):
        try:
            return _get(url)
        except _ERRORES_RED as e:   # solo la red se reintenta
            if isinstance(e, urllib.error.HTTPError):
                # Un 4xx es una RESPUESTA (404: no publicado), no un corte de red:
                # se relanza ya. 408 y 429 sí se reintentan: son «ahora no».
                if 400 <= e.code < 500 and e.code not in (408, 429):
                    raise
                if i < tries - 1:
                    e.close()
            if i == tries - 1:
                raise
            _dormir(1.5)
