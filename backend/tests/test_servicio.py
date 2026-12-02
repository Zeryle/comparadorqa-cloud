"""El motor portado da los mismos veredictos con los datos de demostración."""
import pathlib

import pytest

import generar_demo as G
from app import servicio

DEMO = pathlib.Path(G.__file__).parent


def _comparar(archivo, juego):
    datos = (DEMO / archivo).read_bytes()
    return servicio.comparar(datos, G.archivos_juego(juego), servicio.idioma_por_nombre(archivo))


def test_documento_correcto_coincide_entero():
    r = _comparar("G900_Fortune_Dragon___SPANISH.docx", G.JUEGOS[0])
    assert r.lang == "esp"
    # El nombre comercial no está entre los textos del juego (como en el original, ADR 0005).
    assert [f["seccion"] for f in r.filas if f["estado"] != "MATCH"] == ["NOMBRE_DEL_JUEGO"]
    assert not r.sin_revisar


def test_errores_sembrados_se_detectan():
    r = _comparar("G900_Fortune_Dragon___FRENCH_con_errores.docx", G.JUEGOS[0])
    assert r.lang == "fra"
    assert r.counts.get("TYPO") == 1
    assert r.counts.get("DIFF", 0) >= 1
    errata = next(f for f in r.filas if f["estado"] == "TYPO")
    assert errata["doc_texto"].endswith("tableau des gain.")


def test_idioma_no_publicado_da_409():
    juego = G.JUEGOS[1]                      # G901 no tiene francés
    datos = (DEMO / "G900_Fortune_Dragon___FRENCH_con_errores.docx").read_bytes()
    with pytest.raises(servicio.NoSeCompara) as e:
        servicio.comparar(datos, G.archivos_juego(juego), "fra")
    assert e.value.http == 409


def test_archivo_que_no_es_docx_da_400():
    with pytest.raises(servicio.NoSeCompara) as e:
        servicio.comparar(b"esto no es un docx", {}, "esp")
    assert e.value.http == 400


@pytest.mark.parametrize("nombre,lang", [("X___SPANISH.docx", "esp"), ("x_french.docx", "fra"),
                                         ("101_Lions___SOUTH_KOREA.docx", "krs"),
                                         ("Griffin_Deluxe___CAMBO.docx", "kmb"),
                                         ("sin_idioma.docx", "")])
def test_idioma_por_nombre(nombre, lang):
    assert servicio.idioma_por_nombre(nombre) == lang
