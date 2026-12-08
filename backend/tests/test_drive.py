"""Drive portado del original: cliente, refresco del token y lista, sin red ni BD.

El `fetch` se inyecta (un Drive falso) y el token es un JSON temporal.
"""
import io
import json
import urllib.error

import pytest

from app import drive, lote
from comparador import config
from comparador.drive import cliente, lista, oauth


def http(code):
    return urllib.error.HTTPError("https://x.test/", code, "x", {}, io.BytesIO(b""))


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    """Token en un archivo temporal y carpeta configurada; sin red."""
    tok = tmp_path / "drive_token.json"
    tok.write_text(json.dumps({"type": "authorized_user", "client_id": "id", "client_secret": "s",
                               "refresh_token": "r", "token_uri": "https://t.test/token"}))
    monkeypatch.setenv("QA_DRIVE_TOKEN", str(tok))
    monkeypatch.setenv("QA_DRIVE_DOCX_FOLDER", "carpeta")
    monkeypatch.setenv("QA_DRIVE_API", "https://api.test")
    config.get_config.cache_clear()
    drive.limpiar()
    yield tok
    drive.limpiar()
    config.get_config.cache_clear()


# ------------------------------------------------------------------ oauth
def test_renovar_pide_el_refresh_token_y_devuelve_el_access_token():
    pedido = {}

    def post(datos, url):
        pedido.update(datos, url=url)
        return {"access_token": "AT", "expires_in": 3600}

    at, segundos = oauth.renovar({"client_id": "id", "client_secret": "s", "refresh_token": "r",
                                  "token_uri": "https://t.test/token"}, post=post)
    assert (at, segundos) == ("AT", 3600)
    assert pedido["grant_type"] == "refresh_token" and pedido["refresh_token"] == "r"
    assert pedido["url"] == "https://t.test/token"


def test_renovar_token_revocado_lo_dice():
    def post(datos, url):
        raise http(400)

    with pytest.raises(oauth.TokenRevocado):
        oauth.renovar({"refresh_token": "r"}, post=post, intentos=1)


def test_renovar_falla_de_red_no_es_token_revocado():
    def post(datos, url):
        raise OSError("sin red")

    with pytest.raises(oauth.DriveTokenNoRenovado) as e:
        oauth.renovar({"refresh_token": "r"}, post=post, intentos=1)
    assert not isinstance(e.value, oauth.TokenRevocado)


# ---------------------------------------------------------------- cliente
def test_pedir_arma_la_url_y_los_parametros(entorno):
    visto = {}

    def fetch(url, headers, timeout):
        visto.update(url=url, headers=headers)
        return b'{"files": []}'

    api = cliente.DriveClient(lambda: "AT", lambda: None, fetch=fetch)
    assert api.pedir("files", {"q": "x", "pageSize": "2"}) == {"files": []}
    assert visto["url"].startswith("https://api.test/drive/v3/files?")
    assert "q=x" in visto["url"] and "pageSize=2" in visto["url"]
    assert visto["headers"]["Authorization"] == "Bearer AT"


def test_un_401_tira_el_token_y_repite_una_vez(entorno):
    usado = {"valor": "viejo"}

    def cambiar():
        usado["valor"] = "nuevo"

    def fetch(url, headers, timeout):
        if headers["Authorization"] == "Bearer viejo":
            raise http(401)
        return b'{"ok": true}'

    api = cliente.DriveClient(lambda: usado["valor"], cambiar, fetch=fetch)
    assert api.pedir("files") == {"ok": True}
    assert usado["valor"] == "nuevo"


def test_un_429_se_repite_y_luego_pasa():
    veces = {"n": 0}

    def fetch(url, headers, timeout):
        veces["n"] += 1
        if veces["n"] == 1:
            raise http(429)
        return b"{}"

    api = cliente.DriveClient(lambda: "AT", lambda: None, fetch=fetch, espera=0, intentos=2)
    assert api.pedir("files") == {}
    assert veces["n"] == 2


def test_el_error_que_no_se_arregla_sube():
    def fetch(url, headers, timeout):
        raise http(404)

    api = cliente.DriveClient(lambda: "AT", lambda: None, fetch=fetch, espera=0, intentos=3)
    with pytest.raises(urllib.error.HTTPError):
        api.pedir("files/nada")


def test_binario_devuelve_los_bytes():
    api = cliente.DriveClient(lambda: "AT", lambda: None,
                              fetch=lambda url, h, t: b"PK\x03\x04")
    assert api.pedir("files/1", {"alt": "media"}, binario=True) == b"PK\x03\x04"


# ------------------------------------------------------------------ lista
class DriveFalso:
    """Carpetas y archivos en un dict: id -> hijos. Cuenta las peticiones."""

    def __init__(self, arbol):
        self.arbol, self.pedidas = arbol, []

    def pedir(self, ruta, params=None, binario=False):
        self.pedidas.append(ruta)
        if ruta == "files":
            return {"files": list(self.arbol.get(params["q"].split("'")[1], []))}
        return {}


def test_recorrer_arma_la_ruta_del_juego_y_completa_la_extension():
    docx = lista.DOCX_MIME
    arbol = {
        "raiz": [{"id": "sub", "name": "Lions", "mimeType": "application/vnd.google-apps.folder"},
                 {"id": "suelto", "name": "101 Lions / OTRO.docx", "mimeType": docx}],
        "sub": [{"id": "d1", "name": " GREEK", "mimeType": docx},          # sin extensión
                {"id": "d2", "name": "FRENCH.docx", "mimeType": docx},
                {"id": "x", "name": "notas.txt", "mimeType": "text/plain"}],
    }
    api = DriveFalso(arbol)
    nombres = sorted(d["name"] for d in lista.recorrer(api, "raiz"))
    assert nombres == ["101 Lions / OTRO.docx", "Lions /  GREEK.docx", "Lions / FRENCH.docx"]


def test_listar_devuelve_el_error_de_drive_sin_tirar_la_lista(monkeypatch):
    def roto(api, folder):
        raise http(429)

    monkeypatch.setattr(lista, "recorrer", roto)
    docx, errores = lista.listar(DriveFalso({}), "raiz")
    assert docx == [] and errores and "429" in errores[0]


# ------------------------------------------------------- app.drive (caché)
def test_sin_variables_drive_no_aparece(monkeypatch):
    monkeypatch.delenv("QA_DRIVE_TOKEN", raising=False)
    monkeypatch.delenv("QA_DRIVE_DOCX_FOLDER", raising=False)
    config.get_config.cache_clear()
    drive.limpiar()
    assert drive.cuerpo_lista() == {"authed": False, "error": drive.cuerpo_lista()["error"]}
    assert drive.cuerpo_lista()["authed"] is False


def test_la_lista_se_cachea_y_refresh_la_vuelve_a_pedir(entorno):
    docx = lista.DOCX_MIME
    api = DriveFalso({"carpeta": [{"id": "d1", "name": "Juego / FRENCH.docx", "mimeType": docx,
                                   "modifiedTime": "2026-01-01"}]})
    uno = drive.cuerpo_lista(api=api)
    assert uno["authed"] and len(uno["docx"]) == 1
    assert uno["docx"][0] == {"id": "d1", "name": "Juego / FRENCH.docx",
                              "modifiedTime": "2026-01-01"}
    drive.cuerpo_lista(api=api)                 # de caché: no vuelve a recorrer
    assert api.pedidas.count("files") == 1
    drive.cuerpo_lista(force=True, api=api)     # ?refresh=1
    assert api.pedidas.count("files") == 2


def test_un_fallo_de_drive_no_pisa_la_lista_buena(entorno, monkeypatch):
    docx = lista.DOCX_MIME
    api = DriveFalso({"carpeta": [{"id": "d1", "name": "Juego / FRENCH.docx", "mimeType": docx}]})
    assert len(drive.cuerpo_lista(api=api)["docx"]) == 1

    def roto(api2, folder):
        raise http(500)

    monkeypatch.setattr(lista, "recorrer", roto)
    dos = drive.cuerpo_lista(force=True, api=api)
    assert len(dos["docx"]) == 1 and "500" in dos["error"]


# ------------------------------------------------------------------- lote
def test_carpeta_y_eleccion_de_juegos():
    assert lote._carpeta("Lions / FRENCH.docx") == "Lions"
    assert lote._carpeta("suelto.docx") == ""
    g = {"game_id": "G468", "game_name": "Lions Deluxe"}
    assert lote._elegido(g, []) and lote._elegido(g, ["g468"]) and lote._elegido(g, ["lions"])
    assert not lote._elegido(g, ["tigre"])
