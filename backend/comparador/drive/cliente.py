# -*- coding: utf-8 -*-
"""Cliente HTTP de la API de Drive v3: el único que la llama.

Portado de `comparador/drive/cliente.py` del original, sin subidas ni PATCH: aquí
solo se lee. La base es QA_DRIVE_API y la petición se inyecta (`fetch`), así que
las pruebas usan un Drive falso y no tocan la red.
"""
import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import config as _config

# Lo que puede levantar `pedir`: red y HTTP (OSError, HTTPException), una
# respuesta ilegible o de más de QA_MAX_DESCARGA (ValueError) y la credencial
# (RuntimeError: sin token, revocado, no renovado). Quien sigue sin Drive atrapa
# esto y no `Exception`: un bug no se disfraza de «Drive falló».
ERRORES = (OSError, http.client.HTTPException, ValueError, RuntimeError)


def fetch_urllib(url, headers, timeout):
    """GET con urllib -> bytes. Un 4xx/5xx sube como HTTPError (lo trata `pedir`)."""
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        datos = r.read(_config.get_config().max_descarga + 1)
    if len(datos) > _config.get_config().max_descarga:
        raise ValueError("la respuesta de Drive pasa del tope de %d bytes"
                         % _config.get_config().max_descarga)
    return datos


class DriveClient:
    """Peticiones a Drive v3 con un access token.

    - `token()` da el token vigente (o levanta: sin credencial, revocado, red);
      `invalidar()` lo tira. Un 401 (venció antes de lo anunciado) tira el token y
      repite UNA vez con uno nuevo.
    - Un GET se repite hasta `intentos` veces si hay 429, 5xx o error de red,
      esperando `espera`·k s.
    """

    REPETIBLES = (429, 500, 502, 503, 504)

    def __init__(self, token, invalidar, fetch=None, intentos=3, espera=2, timeout=60):
        self._token, self._invalidar = token, invalidar
        self.fetch = fetch or fetch_urllib
        self.intentos, self.espera, self.timeout = intentos, espera, timeout

    def pedir(self, ruta, params=None, binario=False):
        """`ruta` bajo /drive/v3/ -> JSON, o los bytes con `binario`."""
        url = "%s/drive/v3/%s" % (_config.get_config().drive_api, ruta)
        if params:
            url += "?" + urllib.parse.urlencode(params)
        renovado, k = False, 0
        while True:
            h = {"Authorization": "Bearer " + self._token()}
            try:
                datos = self.fetch(url, h, self.timeout)
                return datos if binario else json.loads(datos)
            except urllib.error.HTTPError as e:
                if e.code == 401 and not renovado:
                    e.close()
                    renovado = True
                    self._invalidar()
                    continue
                if e.code not in self.REPETIBLES or k >= self.intentos - 1:
                    raise
                e.close()
            except OSError:                 # red, timeout (HTTPError ya pasó arriba)
                if k >= self.intentos - 1:
                    raise
            k += 1
            time.sleep(self.espera * k)
