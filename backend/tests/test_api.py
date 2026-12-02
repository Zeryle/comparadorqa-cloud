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
