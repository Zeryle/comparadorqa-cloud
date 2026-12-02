"""Pares inglés -> idioma de la tabla de pagos de un documento .docx.

Los usan el informe Word (`informes/informe_word.py`) y el documento verificado
(`verificador`), los dos como `motor.pares_tabla_de_pagos`. Vive
en el motor, encima de `lector_docx`: así ninguno de los dos importa al otro (S-10).
"""
import re

from . import idiomas, lector_docx, normalizacion, tipos


# ------------------------------------------------------- tabla de pagos
SECCION_PAGOS = "TABLA DE PAGOS"
_NS_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# Etiquetas de idioma de VARIAS palabras. LABEL_TOKEN_RE solo captura la última
# («KOREA:»), así que las anteriores («SOUTH») quedaban al final del inglés.
_ETIQUETAS_LARGAS = sorted(
    {k.upper() for k, _ in idiomas.LANG_KEYWORDS if " " in k}
    | {"COREA DEL SUR", "CHINO TRADICIONAL", "CHINO SIMPLIFICADO"},
    key=len, reverse=True)


def _sin_cola_de_etiqueta(texto, siguiente):
    """Quita del FINAL del inglés el comienzo de la etiqueta que sigue.

    Solo si esa cola y la etiqueta `siguiente` forman juntas una etiqueta de
    idioma conocida: «FEATURES SOUTH» + «KOREA:» pierde «SOUTH», pero
    «GO SOUTH» + «ALEMÁN:» queda igual."""
    sig = (siguiente or "").upper()
    for larga in _ETIQUETAS_LARGAS:
        cabeza, _, ultima = larga.rpartition(" ")
        if ultima != sig:
            continue
        m = re.search(r"\s+" + re.escape(cabeza) + r"\s*$", texto, re.I)
        if m:
            return texto[:m.start()]
    return texto


_ETIQUETAS_IDIOMA = ({k.upper() for k, _ in idiomas.LANG_KEYWORDS if " " not in k}
                     | {"INGLÉS", "INGLES", "ENGLISH", "ENG", "ING"})
_ETIQUETA_MIXTA = re.compile(r"(?:^|(?<=[\s(\[]))([A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]{1,16})(?=\s*:)")


def _etiquetas_a_mayusculas(t):
    """«Inglés: WILD  German: Wild» → «INGLÉS: WILD  GERMAN: Wild».

    `LABEL_TOKEN_RE` solo ve etiquetas en mayúsculas. Una celda puede traer un
    segundo par escrito con minúsculas (G465 «Nombre INGLÉS: JOKERS GERMAN:
    JOKERS Inglés: WILD GERMAN: Wild», G458 «Ingles: … German: …») y sin esto
    «Inglés: WILD» se pegaba al nombre del primer símbolo. Solo se tocan las
    palabras que son una etiqueta de idioma conocida."""
    return _ETIQUETA_MIXTA.sub(
        lambda m: m.group(1).upper() if m.group(1).upper() in _ETIQUETAS_IDIOMA
        else m.group(1), t)


def pares_tabla_de_pagos(datos):
    """Pares inglés → idioma de las celdas «Nombre INGLÉS: X  JAPAN: Y».

    `parse_doc` salta esas celdas a propósito (son los nombres de los símbolos
    de la tabla de pagos, no reglas) y así lo sigue haciendo para la página y
    el lote. Pero hay documentos que SOLO traen la tabla de pagos: los 14 de
    G469 dan un único par (el nombre del juego) y sin esto el juego entero
    quedaba sin revisar. Medido el 2026-09-25 en G469 alemán: 7 pares, 5 en
    MATCH contra el juego.

    La etiqueta inglesa es la que empieza por ING (`INGLÉS`, `ING`); la que
    lleva barra (`ING/FRAN: BONUS`) dice que el texto es el mismo en los dos
    idiomas y no es un par.

    En un documento verificado (verificador.py) los nombres van en su propia
    tabla, ya decididos por QA: se leen de ahí (`pares_pagos_verificado`).
    """
    verif = lector_docx.pares_pagos_verificado(datos)
    if verif is not None:
        return [dict(p, section=SECCION_PAGOS) for p in verif]
    root = lector_docx.document_xml(datos)
    body = root.find(_NS_W + "body")
    if body is None:
        body = root
    out, vistos = [], set()
    for el in lector_docx.bloques_de(body):
        if el.tag.split("}")[-1] != "tbl":
            continue
        for tc in el.iter(_NS_W + "tc"):
            t = lector_docx.el_text(tc)
            if "Nombre" not in t:
                continue
            t = re.sub(r"\bNombre\s+", "", t)
            t = _etiquetas_a_mayusculas(t)
            ms = list(lector_docx.LABEL_TOKEN_RE.finditer(t))
            segs = []
            for j, m in enumerate(ms):
                fin = ms[j + 1].start() if j + 1 < len(ms) else len(t)
                segs.append((m.group(1), t[m.end():fin].strip()))
            for (la, ta), (lb, tb) in zip(segs, segs[1:]):
                if (not la.upper().startswith("ING") or "/" in la
                        or lb.upper().startswith("ING")):
                    continue
                en = lector_docx.norm_doc(_sin_imagenes(_sin_cola_de_etiqueta(ta, lb)))
                tr = lector_docx.norm_doc(_sin_imagenes(tb))
                if not en or not tr or not re.search(r"[A-Za-z]", en):
                    continue
                if (en, tr) in vistos:
                    continue
                vistos.add((en, tr))
                out.append(tipos.Par(SECCION_PAGOS, en, tr, "tabla_de_pagos").to_dict())
    return out


_IMG = "\x00"
# Entre dos imágenes de una lista puede ir una coma y UNA palabra corta que las
# une (and, und, et, и, と, និង…). Solo entre DOS imágenes: «[SYMBOL_18] -SYMBOLE»
# o «[SYMBOL_13] AND X» no son listas y la palabra se queda.
_LISTA_IMG_RE = re.compile(_IMG + r"(?:[\s,、，;]*(?:[^\s" + _IMG + r",、，;]{1,6}[\s、，]*)?" + _IMG + r")*")


def _sin_imagenes(s):
    """Quita las plantillas de imagen de un texto de la tabla de pagos.

    En el juego los títulos de la tabla de pagos NUNCA llevan la imagen en el
    texto (medido en los 4 juegos: 0 de 150 títulos): el símbolo va dibujado
    aparte. El documento sí la escribe («8 OR MORE WITH [SYMBOL_18] TRIGGERS…»),
    y compararla daba «imagen faltante» en todos los idiomas. Una lista de
    imágenes («[SYMBOL_13], [SYMBOL_14] and [SYMBOL_15] CAN TRIGGER…») sale
    entera, con sus comas y su «and»: el juego la dibuja y escribe solo «CAN
    TRIGGER…». Los corchetes de TEXTO (`[inklusive]`) se quedan."""
    s = normalizacion._TOK_HASH_RE.sub(_IMG, s or "")
    s = re.sub(r"\[[^\[\]]+\]",
               lambda m: _IMG if normalizacion.corchete_es_imagen(m.group(0)) else m.group(0), s)
    s = _LISTA_IMG_RE.sub(" ", s)
    s = re.sub(r"\s+([,;:.、，])", r"\1", s)          # « , UM» -> «, UM»
    s = re.sub(r"^[\s,;:、，]+", "", s)
    return re.sub(r"[ \t]+", " ", s).strip()
