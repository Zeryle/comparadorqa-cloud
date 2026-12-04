"""API contra una PostgreSQL real (la del CI o `docker compose`). Sin DATABASE_URL se salta."""
import os
import pathlib

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("sin DATABASE_URL no hay base de datos", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

DEMO = pathlib.Path(__file__).resolve().parents[2] / "demo"
cliente = TestClient(app)


def test_health():
    r = cliente.get("/api/health")
    assert r.status_code == 200
    assert r.json()["db"] == "ok"


def test_catalogo_tiene_los_juegos_de_demo():
    codigos = {j["codigo"] for j in cliente.get("/api/juegos").json()}
    assert {"G900", "G901"} <= codigos


def test_comparar_guarda_en_el_historial():
    nombre = "G900_Fortune_Dragon___FRENCH_con_errores.docx"
    with open(DEMO / nombre, "rb") as f:
        r = cliente.post("/api/comparaciones", data={"juego": "G900"},
                         files={"documento": (nombre, f)})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["lang"] == "fra" and c["conteos"]["TYPO"] == 1
    assert any(f["estado"] == "TYPO" for f in c["filas"])
    assert cliente.get("/api/comparaciones").json()[0]["id"] == c["id"]
    assert cliente.get("/api/comparaciones/%d" % c["id"]).status_code == 200


def test_importar_carga_un_juego(tmp_path):
    import json

    import generar_demo as G
    from app import importar

    carpeta = tmp_path / "G950"
    carpeta.mkdir()
    meta = {"codigo": "G950", "nombre": "Importado", "version": "1.0"}
    (carpeta / "juego.json").write_text(json.dumps(meta))
    for archivo, contenido in G.archivos_juego(G.JUEGOS[0]).items():
        (carpeta / archivo).write_text(json.dumps(contenido), encoding="utf-8")
    importar.main(tmp_path)
    importar.main(tmp_path)                     # cargar dos veces reemplaza, no duplica
    j = next(j for j in cliente.get("/api/juegos").json() if j["codigo"] == "G950")
    assert j["idiomas"] == ["eng", "esp", "fra"] and j["version"] == "1.0"


def test_juego_inexistente_da_404():
    r = cliente.post("/api/comparaciones", data={"juego": "G000"},
                     files={"documento": ("a.docx", b"x")})
    assert r.status_code == 404


def test_caida_desactivada_por_defecto():
    assert cliente.post("/api/caos/caida").status_code == 403


# ------------------------------------------------ rutas compatibles con el original
def _b64(nombre):
    import base64
    return base64.b64encode((DEMO / nombre).read_bytes()).decode()


def test_langmap_y_games_sin_cdn():
    lm = cliente.get("/api/langmap").json()
    assert ["FRENCH", "fra"] in lm["keywords"] and "esp" in lm["langs"]
    g = cliente.get("/api/games").json()
    assert g["origen"] == "postgres" and {"G900", "G901"} <= {x["game_id"] for x in g["games"]}
    assert cliente.get("/api/games", params={"q": "jade"}).json()["games"][0]["game_id"] == "G901"


def test_compare_json_y_multipart_como_el_original():
    nombre = "G900_Fortune_Dragon___FRENCH_con_errores.docx"
    r = cliente.post("/api/compare", json={"game": "Fortune Dragon", "lang": "auto",
                                           "docx": _b64(nombre), "docx_name": nombre})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["counts"]["TYPO"] == 1 and d["meta"]["game"] == "G900" and d["meta"]["mode"] == "postgres"
    assert any(x["status"] == "TYPO" and x["doc_ja"] for x in d["results"])
    assert cliente.get("/api/comparaciones").json()[0]["id"] == d["id"]
    with open(DEMO / nombre, "rb") as f:
        r = cliente.post("/api/compare", data={"game": "g900"}, files={"documento": (nombre, f)})
    assert r.status_code == 200 and r.json()["meta"]["lang"] == "fra"


def test_compare_errores_con_motivo():
    nombre = "G900_Fortune_Dragon___FRENCH_con_errores.docx"
    r = cliente.post("/api/compare", json={"game": "G901", "docx": _b64(nombre), "docx_name": nombre})
    assert r.status_code == 409 and r.json()["motivo"] == "idioma_no_publicado"
    r = cliente.post("/api/compare", json={"game": "nada", "docx": _b64(nombre), "docx_name": nombre})
    assert r.status_code == 404 and r.json()["motivo"] == "no_encontrado"


def test_compare_desde_el_cdn_guarda_en_postgresql_y_reutiliza(monkeypatch):
    """Con QA_DEMO_URL/QA_CDN_URL: catálogo del demo, textos del CDN y PostgreSQL de
    caché (la segunda vez no se pide nada al CDN). La red es falsa."""
    import uuid

    import test_cdn as T

    from comparador import config
    from comparador.motor import catalogo, red

    a, b = "C" + uuid.uuid4().hex[:6].upper(), "C" + uuid.uuid4().hex[:6].upper()  # nuevos en cada corrida
    falso = T.CDNFalso(ids=(a, b), extra={
        T.CDN + "/%s/v1.2.3/res/languages/esp/info/info.json" % a: 500})
    monkeypatch.setenv("QA_DEMO_URL", T.DEMO)
    monkeypatch.setenv("QA_CDN_URL", T.CDN)
    monkeypatch.setenv("QA_DEMO_PLAYER", T.PLAYER)
    monkeypatch.setattr(red, "_get_retry", lambda url, tries=2: falso(url))

    def limpiar():
        config.get_config.cache_clear()
        catalogo._catalogo.reset()
        catalogo.reset_versiones()

    limpiar()
    try:
        g = cliente.get("/api/games").json()
        assert g["origen"] == "cdn" and g["total"] == 2
        fr = "G900_Fortune_Dragon___FRENCH_con_errores.docx"
        cuerpo = {"game": "Fortune Dragon", "docx": _b64(fr), "docx_name": fr}
        r = cliente.post("/api/compare", json=cuerpo)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["meta"]["game"] == a and d["meta"]["textos"] == "CDN"
        assert d["meta"]["enlaces"]["info_json"].endswith("/%s/v1.2.3/res/languages/fra/info/info.json" % a)
        assert d["counts"]["TYPO"] == 1
        antes = len(falso.pedidas)
        d2 = cliente.post("/api/compare", json=cuerpo).json()
        assert d2["meta"]["textos"] == "caché PostgreSQL" and d2["counts"] == d["counts"]
        assert len(falso.pedidas) == antes                 # nada nuevo al CDN
        r = cliente.post("/api/compare", json={**cuerpo, "game": b})
        assert r.status_code == 409 and r.json()["motivo"] == "idioma_no_publicado"
        es = "G900_Fortune_Dragon___SPANISH.docx"
        r = cliente.post("/api/compare", json={"game": a, "docx": _b64(es), "docx_name": es})
        assert r.status_code == 503 and r.json()["motivo"] == "cdn_no_responde"
        # El demo publica otra versión: lo guardado deja de valer y se vuelve a bajar.
        import json
        cat = json.loads(falso.r[T.DEMO + "/demopage"])
        cat["Versions"][0]["latest_version"]["game_version"] = "1.2.4"
        falso.r[T.DEMO + "/demopage"] = json.dumps(cat).encode()
        falso.r[T.CDN + "/%s/v1.2.4/res/languages/fra/info/info.json" % a] = \
            falso.r[T.CDN + "/%s/v1.2.3/res/languages/fra/info/info.json" % a]
        catalogo._catalogo.reset()
        d3 = cliente.post("/api/compare", json=cuerpo).json()
        assert d3["meta"]["version"] == "1.2.4" and d3["meta"]["textos"] == "CDN"
    finally:
        monkeypatch.undo()
        limpiar()
