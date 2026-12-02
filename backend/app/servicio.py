"""Comparar un documento contra los textos de un juego (sin base de datos).

Es la orquestación de `comparador/servicios/comparar.py` del ComparadorQA original
sin Drive, CDN ni IA: los archivos del juego llegan ya leídos de PostgreSQL, con el
mismo nombre que tenían en la caché del CDN (`info_fra.json`, `messages_fra.json`...).
Los textos que se comparan son los mismos que en el original: el info.json del idioma
más los textos de interfaz que bajaba `motor.extract`.
"""
import dataclasses
import re

from comparador import motor
from comparador.motor import info_json, tipos
from comparador.motor.idiomas import lang_por_nombre

MINIMO_PARES = 5   # con menos pares la comparación queda "sin revisar" (igual que el original)

# Los textos de interfaz, en el orden y con la atribución de idioma de `motor.extract`.
_INTERFAZ = (
    ("messages_{lang}.json", "{lang}"),
    ("messages_default.json", "eng"),
    ("techinfo_{lang}.json", "{lang}"),
    ("techinfo_eng.json", "eng"),
    ("malfunctiontip_{lang}.json", "{lang}"),
    ("malfunctiontip_eng.json", "eng"),
    ("gamename.json", "{lang}"),
)

# «ENG: ANY DICE KOREA: 어떤 주사위든»: nota del traductor con las dos etiquetas (original, D-01).
_ETQ_INGLES = r"(?:Ingl[eé]s|INGL[EÉ]S|English|ENGLISH|ENG)"
_NOTA_B = re.compile(r"^\s*" + _ETQ_INGLES + r"\s*:\s*.+?\s+[^\W\d_][^\W\d_ ]{2,15}\s*:\s*(?P<t>\S.*)$",
                     re.S)


class NoSeCompara(Exception):
    """La comparación no es posible; `http` es el código que devuelve la API."""

    def __init__(self, mensaje, http=400):
        super().__init__(mensaje)
        self.http = http


@dataclasses.dataclass
class Resultado:
    lang: str
    pares: int
    counts: dict
    filas: list
    sin_revisar: bool


def idioma_por_nombre(nombre):
    """Idioma a partir del nombre del archivo (`101_Lions___FRENCH.docx` -> `fra`), o ""."""
    return lang_por_nombre(nombre or "")


def idiomas_publicados(nombres):
    """Idiomas con info.json entre los archivos del juego."""
    return sorted(n[5:-5] for n in nombres if n.startswith("info_") and n.endswith(".json"))


def limpiar_nota_traductor(texto):
    if not texto or ":" not in texto:
        return texto
    m = _NOTA_B.match(texto)
    return m.group("t").strip() if m else texto


def preparar_pares(datos, lang):
    """Pares del documento más los de la tabla de pagos que no repite (como el original)."""
    try:
        pares, lang = motor.parse_doc(datos, lang or "auto")
    except motor.ArchivoDemasiadoGrande as e:
        raise NoSeCompara(str(e), 413) from None
    except ValueError as e:
        raise NoSeCompara(str(e), 400) from None
    except Exception:  # noqa: BLE001 — un .docx corrupto no debe dar 500
        raise NoSeCompara("El archivo no es un .docx válido.", 400) from None
    ya = {(p["en"], p["ja"]) for p in pares}
    pagos = [p for p in motor.pares_tabla_de_pagos(datos) if (p["en"], p["ja"]) not in ya]
    limpios = []
    for p in pares + pagos:
        t = p.get("ja")
        if isinstance(t, str) and limpiar_nota_traductor(t) != t:
            p = dict(p, ja=limpiar_nota_traductor(t))
        limpios.append(p)
    return limpios, lang


def textos_interfaz(archivos, lang):
    """Las entradas que daba `motor.extract` (messages, techinfo, malfunctiontip, gamename)."""
    entradas = []
    for plantilla, de_idioma in _INTERFAZ:
        nombre, lng = plantilla.format(lang=lang), de_idioma.format(lang=lang)
        data = archivos.get(nombre)
        if data is None:
            continue
        for ruta, texto in info_json.walk(data, nombre):
            if isinstance(texto, str) and texto.strip():
                ent_lang = lng
                if nombre == "gamename.json":
                    # gamename.json trae todos los idiomas: manda el primer segmento de la ruta.
                    seg = ruta.split("/")[1:2]
                    if seg and seg[0] in motor.LANGS:
                        ent_lang = seg[0]
                entradas.append(tipos.Entrada(ruta, nombre, ent_lang, texto.strip()).to_dict())
    return entradas


def entradas_del_juego(archivos, lang):
    info = archivos.get("info_%s.json" % lang)
    if info is None:
        raise NoSeCompara("El juego no tiene publicado el idioma '%s'." % lang, 409)
    return motor.entries_from_info_json(info, lang) + textos_interfaz(archivos, lang)


def comparar(datos, archivos, lang=""):
    """`datos`: bytes del .docx; `archivos`: {nombre: json} del juego (ver db.juego)."""
    pares, lang = preparar_pares(datos, lang)
    if not pares:
        raise NoSeCompara("No encontré pares inglés -> %s en el documento." % lang, 400)
    out = motor.compare(entradas_del_juego(archivos, lang), pares, lang)
    filas = [{"seccion": r.get("section", ""), "en": r.get("en", ""),
              "doc_texto": r.get("doc_ja", ""), "juego_texto": r.get("game_ja", ""),
              "estado": r.get("status", ""), "clave": r.get("game_key", "")}
             for r in out.get("results", [])]
    return Resultado(lang=lang, pares=len(pares), counts=out.get("counts", {}), filas=filas,
                     sin_revisar=len(pares) < MINIMO_PARES)
