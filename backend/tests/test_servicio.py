"""El motor portado da los mismos veredictos con los datos de demostración."""
import pathlib

import generar_demo as G
import pytest

from app import servicio

DEMO = pathlib.Path(G.__file__).parent


def _comparar(archivo, juego):
    textos = {lang: G.info_json(juego, lang) for lang in juego["secciones"]}
    datos = (DEMO / archivo).read_bytes()
    return servicio.comparar(datos, textos, servicio.idioma_por_nombre(archivo), juego["nombre"])


def test_documento_correcto_coincide_entero():
    r = _comparar("G900_Fortune_Dragon___SPANISH.docx", G.JUEGOS[0])
    assert r.lang == "esp"
    assert r.counts == {"MATCH": r.pares}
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
        servicio.comparar(datos, {"esp": G.info_json(juego, "esp")}, "fra")
    assert e.value.http == 409


def test_archivo_que_no_es_docx_da_400():
    with pytest.raises(servicio.NoSeCompara) as e:
        servicio.comparar(b"esto no es un docx", {}, "esp")
    assert e.value.http == 400


@pytest.mark.parametrize("nombre,lang", [("X___SPANISH.docx", "esp"), ("x_french.docx", "fra"),
                                         ("sin_idioma.docx", "")])
def test_idioma_por_nombre(nombre, lang):
    assert servicio.idioma_por_nombre(nombre) == lang
