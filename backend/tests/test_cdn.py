"""Catálogo y fuente CDN portados del original, con `fetch` inyectado (sin red ni BD)."""
import io
import json
import pathlib
import subprocess
import urllib.error

import pytest

import generar_demo as G
from app import servicio
from comparador import config, motor
from comparador.motor import catalogo, fuente_cdn

DEMO, CDN, PLAYER = "https://demo.ejemplo.test", "https://cdn.ejemplo.test", "123"
DEMO_DIR = pathlib.Path(G.__file__).parent
MENSAJES = {"spin": "SPIN", "bet": "BET"}


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    monkeypatch.setenv("QA_DEMO_URL", DEMO + "/")
    monkeypatch.setenv("QA_CDN_URL", CDN)
    monkeypatch.setenv("QA_DEMO_PLAYER", PLAYER)
    config.get_config.cache_clear()
    yield
    config.get_config.cache_clear()


def _http(url, code):
    return urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(b""))


class CDNFalso:
    """Demo + CDN en un dict: url -> bytes, o un código HTTP. Lo demás da 404."""

    def __init__(self, extra=None, ids=("G900", "G901")):
        self.pedidas = []
        a, b = ids
        cat = {"Versions": [
            {"game_id": a, "game_name": "Fortune Dragon", "game_tech": "",
             "latest_version": {"game_version": "1.2.3"}},
            {"game_id": b, "game_name": "Jade Temple", "game_tech": "pixi",
             "latest_version": {"game_version": "2.0.1"}},
            {"game_name": "fila sin id"}, "basura"]}
        self.r = {DEMO + "/demopage": json.dumps(cat).encode()}
        for gid, ver in ((a, "1.2.3"), (b, "2.0.1")):
            self.r[DEMO + "/loadgame/loadgame?playerid=%s&variation=0&gameid=%s&skin=habanero"
                   "&lang=eng&uid=4" % (PLAYER, gid)] = (
                'x = {gversion: "%s", gcommon: "9.9"}' % ver).encode()
        g900, g901 = G.JUEGOS
        for lang, data in G.archivos_juego(g900).items():
            self.r[CDN + "/%s/v1.2.3/res/languages/%s/info/info.json"
                   % (a, lang[5:-5])] = json.dumps(data).encode()
        for lang, data in G.archivos_juego(g901).items():
            self.r[CDN + "/%s/v2.0.1/assets/languages/%s/info/info.json"
                   % (b, lang[5:-5])] = json.dumps(data).encode()
        self.r.update(extra or {})

    def __call__(self, url):
        self.pedidas.append(url)
        v = self.r.get(url, 404)
        if isinstance(v, int):
            raise _http(url, v)
        if isinstance(v, Exception):
            raise v
        return v


# ---------------------------------------------------------------- catálogo
def test_catalogo_salta_filas_rotas():
    cat = motor.catalog(CDNFalso())
    assert [g["game_id"] for g in cat] == ["G900", "G901"]
    assert cat[1] == {"game_id": "G901", "game_name": "Jade Temple", "game_tech": "pixi",
                      "catalog_version": "2.0.1"}


def test_catalogo_vacio_o_sin_versions_es_error():
    with pytest.raises(RuntimeError):
        motor.catalog(CDNFalso({DEMO + "/demopage": b'{"Versions": []}'}))
    with pytest.raises(RuntimeError):
        motor.catalog(CDNFalso({DEMO + "/demopage": b'{"otra": 1}'}))


@pytest.mark.parametrize("q,gid", [("g900", "G900"), ("Jade Temple", "G901"), ("dragon", "G900"),
                                   ("no existe", None)])
def test_resolve_game(q, gid):
    g = motor.resolve_game(q, fetch=CDNFalso())
    assert (g or {}).get("game_id") == gid
    if g:
        assert g["game_version"] == g["catalog_version"]


def test_versiones_de_lee_loadgame_con_el_player_configurado():
    f = CDNFalso()
    assert catalogo.versiones_de("G900", fetch=f) == ("1.2.3", "9.9")
    assert "playerid=%s&" % PLAYER in f.pedidas[0]


def test_catalogo_recuerda_el_fallo_y_sigue_con_la_lista_anterior():
    estado = {"falla": False}

    def cargar():
        if estado["falla"]:
            raise OSError("demo caído")
        return [{"game_id": "G1", "game_name": "Uno"}]

    c = catalogo.Catalogo(cargar, ttl_fallo=60)
    assert c.obtener()[0]["game_id"] == "G1"
    c.vence, estado["falla"] = 0, True
    assert c.obtener()[0]["game_id"] == "G1" and "demo caído" in c.aviso


# ---------------------------------------------------------------- rutas del CDN
def test_url_info_json_por_tecnologia_y_con_v():
    assert fuente_cdn.url_info_json("G1", "1.0", "", "fra") == \
        CDN + "/G1/v1.0/res/languages/fra/info/info.json"
    assert fuente_cdn.url_info_json("G1", "v2.0.77.dice.2", "PIXI", "esp") == \
        CDN + "/G1/v2.0.77.dice.2/assets/languages/esp/info/info.json"


def test_url_ayuda_pixi_sigue_el_gameassets():
    ga = {CDN + "/G460/v1.0/assets/gameassets.json":
          json.dumps({"x": {"game_helppage_json": "/assets/languages/{lang}/json/info.json"}}).encode()}
    url = fuente_cdn.url_ayuda("G460", "1.0", "pixi", "kor", fetch=CDNFalso(ga))
    assert url == CDN + "/G460/v1.0/assets/languages/kor/json/info.json"


def test_url_ayuda_estricta_sin_gameassets_es_cdn_no_responde():
    f = CDNFalso({CDN + "/G460/v1.0/assets/gameassets.json": 503})
    with pytest.raises(motor.CDNNoResponde):
        fuente_cdn.url_ayuda("G460", "1.0", "pixi", "kor", estricto=True, fetch=f)


# ---------------------------------------------------------------- textos
def test_idioma_sin_publicar_es_idioma_no_publicado():
    with pytest.raises(motor.IdiomaNoPublicado):
        motor.entries_from_cdn("G900", "jpn", "1.2.3", "", fetch=CDNFalso())


@pytest.mark.parametrize("fallo", [500, urllib.error.URLError("sin red"), TimeoutError("lento")])
def test_cdn_caido_es_cdn_no_responde(fallo):
    url = CDN + "/G900/v1.2.3/res/languages/fra/info/info.json"
    with pytest.raises(motor.CDNNoResponde):
        motor.entries_from_cdn("G900", "fra", "1.2.3", "", fetch=CDNFalso({url: fallo}))


def test_entries_from_cdn_resuelve_version_y_tecnologia_en_el_catalogo():
    entries, meta = motor.entries_from_cdn("G901", "esp", fetch=CDNFalso())
    assert entries and meta["game_version"] == "2.0.1" and meta["game_tech"] == "pixi"
    assert meta["url"].endswith("/G901/v2.0.1/assets/languages/esp/info/info.json")


def test_interfaz_404_es_normal_y_5xx_avisa():
    msgs = {CDN + "/common/v9.9/messages/default.json": json.dumps(MENSAJES).encode(),
            CDN + "/common/v9.9/messages/fra.json": 502}
    entries, meta = motor.extract("G900", "fra", fetch=CDNFalso(msgs))
    assert {e["text"] for e in entries} == {"SPIN", "BET"}
    assert len(meta["avisos"]) == 1 and "messages_fra.json (HTTP 502)" in meta["avisos"][0]


def _comparar(archivos, nombre="G900_Fortune_Dragon___FRENCH_con_errores.docx"):
    datos = (DEMO_DIR / nombre).read_bytes()
    return servicio.comparar(datos, archivos, servicio.idioma_por_nombre(nombre))


def test_textos_del_cdn_comparan_igual_que_los_de_postgresql():
    """Lo bajado del CDN (y guardado tal cual en PostgreSQL) da el mismo informe que
    los mismos archivos importados en la BD."""
    game = motor.resolve_game("G900", with_version=False, fetch=CDNFalso())
    archivos, meta = motor.textos_del_cdn(game, "fra", fetch=CDNFalso())
    assert sorted(archivos) == ["info_fra.json"] and not meta["avisos"]
    de_cdn = _comparar(archivos)
    de_bd = _comparar(G.archivos_juego(G.JUEGOS[0]))
    assert de_cdn.counts == de_bd.counts and de_cdn.filas == de_bd.filas
    assert de_cdn.counts["TYPO"] == 1


def test_comparar_con_funcion_pide_solo_el_idioma_del_documento():
    pedidos = []

    def archivos(lang):
        pedidos.append(lang)
        return G.archivos_juego(G.JUEGOS[0])

    r = _comparar(archivos)
    assert pedidos == ["fra"] and r.counts["TYPO"] == 1
    assert r.respuesta({"game": "G900"})["meta"]["pairs"] == r.pares


# ---------------------------------------------------------------- configuración
def test_sin_variables_no_hay_cdn(monkeypatch):
    for v in ("QA_DEMO_URL", "QA_CDN_URL", "QA_DEMO_PLAYER"):
        monkeypatch.delenv(v)
    config.get_config.cache_clear()
    assert not config.get_config().cdn_activo
    with pytest.raises(motor.SinConfigurar):
        fuente_cdn.url_info_json("G1", "1.0")
    with pytest.raises(motor.SinConfigurar):
        catalogo.url_demopage()


def test_el_repositorio_no_trae_las_direcciones_del_proveedor():
    """El repo es público: las URLs y el playerid reales van solo en variables de entorno."""
    raiz = pathlib.Path(__file__).resolve().parents[2]
    try:
        r = subprocess.run(["git", "ls-files"], cwd=raiz, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("sin git")
    prohibidas = ["gamemedia" + "works", "gmw" + "rgs", "world" + "ssl", "1000" + "00088"]
    for nombre in r.stdout.split():
        p = raiz / nombre
        if p.suffix in (".docx", ".png", ".ico") or not p.is_file():
            continue
        texto = p.read_text(encoding="utf-8", errors="ignore").lower()
        for s in prohibidas:
            assert s not in texto, "%s contiene %s" % (nombre, s)
