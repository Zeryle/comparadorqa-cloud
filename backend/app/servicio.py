"""Comparar un documento contra los textos de un juego (sin base de datos).

Es la orquestación de `comparador/servicios/comparar.py` del ComparadorQA original
sin Drive ni IA: los archivos del juego llegan como `{archivo: json}` con el mismo
nombre que tenían en la caché del CDN (`info_fra.json`, `messages_fra.json`...),
ya sea recién bajados del CDN o leídos de PostgreSQL (ver `app/textos.py`).
Los textos que se comparan son los mismos que en el original: el info.json del idioma
más los textos de interfaz que bajaba `motor.extract`.
"""
import dataclasses
import re

from comparador import motor
from comparador.motor import fuente_cdn
from comparador.motor.idiomas import lang_por_nombre

MINIMO_PARES = 5   # con menos pares la comparación queda "sin revisar" (igual que el original)

# «ENG: ANY DICE KOREA: 어떤 주사위든»: nota del traductor con las dos etiquetas (original, D-01).
_ETQ_INGLES = r"(?:Ingl[eé]s|INGL[EÉ]S|English|ENGLISH|ENG)"
_NOTA_B = re.compile(r"^\s*" + _ETQ_INGLES + r"\s*:\s*.+?\s+[^\W\d_][^\W\d_ ]{2,15}\s*:\s*(?P<t>\S.*)$",
                     re.S)


class NoSeCompara(Exception):
    """La comparación no es posible; `http` es el código que devuelve la API y
    `motivo` la clave del original (idioma_no_publicado, cdn_no_responde...)."""

    def __init__(self, mensaje, http=400, motivo=""):
        super().__init__(mensaje)
        self.http, self.motivo = http, motivo


@dataclasses.dataclass
class Resultado:
    lang: str
    pares: int
    counts: dict
    filas: list
    sin_revisar: bool
    results: list = dataclasses.field(default_factory=list)   # filas tal cual de `compare()`
    entries: int = 0                                          # textos del juego comparados

    def respuesta(self, meta=None, avisos=None):
        """El JSON de `POST /api/compare` del original (counts, results, meta, avisos)."""
        out = {"counts": self.counts, "results": self.results, "avisos": list(avisos or []),
               "meta": {**(meta or {}), "lang": self.lang, "pairs": self.pares,
                        "entries": self.entries}}
        if self.sin_revisar:
            out["sin_revisar"] = {
                "motivo": "pocos_pares", "que_es": "Documento sin la tabla de reglas",
                "detalle": "%d pares (hacen falta %d)" % (self.pares, MINIMO_PARES)}
        return out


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
    return fuente_cdn.entradas_interfaz(archivos, lang)


def entradas_del_juego(archivos, lang):
    info = archivos.get("info_%s.json" % lang)
    if info is None:
        raise NoSeCompara("El juego no tiene publicado el idioma '%s'." % lang, 409,
                          "idioma_no_publicado")
    entradas = motor.entries_from_info_json(info, lang) if isinstance(info, dict) else []
    return entradas + textos_interfaz(archivos, lang)


def comparar(datos, archivos, lang=""):
    """`datos`: bytes del .docx; `archivos`: {nombre: json} del juego (ver db.juego),
    o una función `archivos(lang) -> {nombre: json}` que se llama cuando ya se sabe el
    idioma del documento (así el CDN solo baja el idioma que hace falta)."""
    pares, lang = preparar_pares(datos, lang)
    if not pares:
        raise NoSeCompara("No encontré pares EN→%s en el documento. Revisa que el idioma "
                          "seleccionado sea el correcto y que el .docx tenga la tabla de "
                          "traducciones." % lang, 400, "sin_columna")
    textos = archivos(lang) if callable(archivos) else archivos
    entradas = entradas_del_juego(textos, lang)
    out = motor.compare(entradas, pares, lang)
    results = out.get("results", [])
    filas = [{"seccion": r.get("section", ""), "en": r.get("en", ""),
              "doc_texto": r.get("doc_ja", ""), "juego_texto": r.get("game_ja", ""),
              "estado": r.get("status", ""), "clave": r.get("game_key", "")}
             for r in results]
    return Resultado(lang=lang, pares=len(pares), counts=out.get("counts", {}), filas=filas,
                     sin_revisar=len(pares) < MINIMO_PARES, results=results,
                     entries=len(entradas))
