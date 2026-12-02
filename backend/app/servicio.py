"""Comparar un documento contra los textos de un juego (sin base de datos).

Es la orquestación de `comparador/servicios/comparar.py` del ComparadorQA original,
sin Drive, CDN ni IA: los textos del juego llegan ya leídos de PostgreSQL.
"""
import dataclasses

from comparador import motor

MINIMO_PARES = 5   # con menos pares la comparación queda "sin revisar" (igual que el original)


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
    """Idioma a partir del nombre del archivo (`..._SPANISH.docx` -> `esp`), o ""."""
    alto = (nombre or "").upper()
    for i in motor.IDIOMAS:
        if i.archivo and "_" + i.archivo in alto:
            return i.codigo
    return ""


def preparar_pares(datos, lang):
    """Pares del documento más los de la tabla de pagos que no repite."""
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
    return pares + pagos, lang


def comparar(datos, textos_por_idioma, lang="", nombre_juego=""):
    """`datos`: bytes del .docx; `textos_por_idioma`: {lang: info.json} del juego;
    `nombre_juego`: nombre comercial, que el juego muestra sin traducir."""
    pares, lang = preparar_pares(datos, lang)
    if not pares:
        raise NoSeCompara("No encontré pares inglés -> %s en el documento." % lang, 400)
    info = textos_por_idioma.get(lang)
    if info is None:
        raise NoSeCompara("El juego no tiene publicado el idioma '%s'." % lang, 409)
    entradas = motor.entries_from_info_json(info, lang)
    if nombre_juego:
        # En el original el nombre llegaba del CDN (messages/gamename).
        entradas.append({"id": "gamename", "file": lang, "lang": lang, "text": nombre_juego})
    out = motor.compare(entradas, pares, lang)
    filas = [{"seccion": r.get("section", ""), "en": r.get("en", ""),
              "doc_texto": r.get("doc_ja", ""), "juego_texto": r.get("game_ja", ""),
              "estado": r.get("status", ""), "clave": r.get("game_key", "")}
             for r in out.get("results", [])]
    return Resultado(lang=lang, pares=len(pares), counts=out.get("counts", {}), filas=filas,
                     sin_revisar=len(pares) < MINIMO_PARES)
