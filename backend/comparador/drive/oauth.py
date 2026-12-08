# -*- coding: utf-8 -*-
"""Refresh token -> access token contra el endpoint de Google (solo urllib).

Del `comparador/drive/oauth.py` del original se conserva lo único que Cloud
necesita: `renovar`. El token no se escribe nunca; vive en memoria (ver
`app/drive.py`).
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import config as _config

_ERRORES_POST = (OSError, ValueError, urllib.error.HTTPError)


class DriveTokenNoRenovado(RuntimeError):
    """La credencial existe pero Google no la renovó (red, 429, 5xx)."""

    def __init__(self, mensaje, motivo=""):
        super().__init__(mensaje)
        self.motivo = motivo


class TokenRevocado(DriveTokenNoRenovado):
    """Google rechazó el refresh token: hay que volver a autorizar."""


def _post(datos, url=None, timeout=25):
    """POST de formulario al endpoint de tokens -> JSON. Un HTTPError sube."""
    cuerpo = urllib.parse.urlencode(datos).encode()
    destino = url or _config.get_config().drive_token_url
    if not destino:
        raise ValueError("no sé el endpoint de tokens de Drive")
    with urllib.request.urlopen(destino, data=cuerpo, timeout=timeout) as r:
        return json.loads(r.read())


def renovar(tok, post=None, intentos=2):
    """(access_token, segundos) con el refresh token de `tok` (un token de usuario
    guardado). 400/401 -> TokenRevocado; red o 5xx -> DriveTokenNoRenovado.

    `post` se inyecta en las pruebas: `post(datos, url)` -> dict, sin red."""
    post = post or _post
    url = tok.get("token_uri") or None
    datos = {"client_id": tok.get("client_id", ""), "client_secret": tok.get("client_secret", ""),
             "refresh_token": tok.get("refresh_token", ""), "grant_type": "refresh_token"}
    ultimo = ""
    for intento in range(intentos):
        try:
            body = post(datos, url)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (400, 401):
                raise TokenRevocado(
                    "Google rechazó el token de Drive (HTTP %d): fue revocado o caducó. "
                    "Vuelve a generar drive_token.json con setup_drive.py del original." % e.code)
            ultimo = "HTTP %d" % e.code
        except (OSError, ValueError) as e:      # red, timeout, DNS, JSON roto
            ultimo = "%s: %s" % (type(e).__name__, e)
        else:
            at = body.get("access_token") or ""
            if at:
                return at, body.get("expires_in", 3600)
            ultimo = "respuesta sin access_token"
        if intento < intentos - 1:
            time.sleep(0.5 * (intento + 1))
    raise DriveTokenNoRenovado(
        "No se pudo renovar el token de Drive (%s). La credencial existe; suele ser la "
        "red o un límite de Google. Reintenta en un momento." % ultimo, ultimo)
