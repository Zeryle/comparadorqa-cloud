# -*- coding: utf-8 -*-
"""Lectura del documento .docx: XML seguro, texto de cada bloque, idioma y
pares inglés -> idioma (`parse_doc`), también del documento verificado."""
import io
import re
import xml.etree.ElementTree as ET
import zipfile

from .. import config as _config
from . import idiomas, normalizacion, red, tipos


def detect_lang(docx_data):
    """Código de idioma del documento, o '' si no hay evidencia suficiente.

    IMPORTANTE: '' significa "no sé" y el llamador DEBE pedir elección manual.
    Un idioma EQUIVOCADO es peor que ninguno: el documento se compara contra el
    paquete de otro idioma y el informe sale entero en NOT_FOUND, culpando a la
    traducción. Por eso solo se devuelve un código con evidencia fuerte:
    - el script del texto (proporción mínima, ver `detect_script_lang`), o
    - «INDONESIA» como palabra completa varias veces en un texto latino.
    Antes se contaban pistas como SUBCADENA («CAMBODIANO» contaba como
    CAMBODIA), se desempataba por orden alfabético del código y una sola
    aparición bastaba: 68 de los 3057 documentos reales recibían un idioma que
    contradice su nombre. Ahora: 0 (medido 2026-09-25)."""
    return _idioma_del_texto(docx_text(docx_data))


def _idioma_del_texto(text):
    """`detect_lang` sobre el texto ya leído del documento."""
    script = idiomas.detect_script_lang(text)
    if script:
        return script
    if len(idiomas._PISTA_IDO_RE.findall(text.upper())) >= idiomas._MIN_PISTA_IDO:
        return "ido"
    return ""


# Tope de lo que se acepta DESCOMPRIMIR de un .docx o de un paquete. Un .docx
# es un zip: 59 KB pueden declarar 60 MB de document.xml y `z.read()` los carga
# enteros (medido: pico de 184 MB antes de cualquier validación). El límite del
# cuerpo del POST (20 MB) no acota eso. Referencia real: el document.xml más
# grande de los 3069 .docx del caché mide 976 KB y el info.json más grande de
# los paquetes, 64 KB; 16 MB deja un margen de 16x sin abrirle la puerta a un
# zip bomb. Se lee también con tope (no solo se mira el tamaño declarado),
# porque la cabecera del zip la escribe quien arma el archivo.
# Tope: `QA_MAX_DOCX_XML` (get_config().max_docx_xml).


def _leer_miembro(z, nombre, tope=None):
    """Lee `nombre` de un ZipFile abierto sin descomprimir más de `tope` bytes."""
    tope = _config.get_config().max_docx_xml if tope is None else tope
    info = z.getinfo(nombre)
    if info.file_size > tope:
        raise red.ArchivoDemasiadoGrande("%s declara %.1f MB descomprimido y el máximo es %.0f MB: "
                         "no parece un documento real (¿un zip bomb?)"
                         % (nombre, info.file_size / 1048576, tope / 1048576))
    with z.open(info) as f:
        data = f.read(tope + 1)
    if len(data) > tope:
        raise red.ArchivoDemasiadoGrande("%s supera el máximo de %.0f MB descomprimido"
                         % (nombre, tope / 1048576))
    return data


_DOCTYPE_MARCAS = (b"<!DOCTYPE", "<!DOCTYPE".encode("utf-16-le"),
                   "<!DOCTYPE".encode("utf-16-be"))


def document_xml(docx_data):
    """El `word/document.xml` de un .docx, o ValueError con un mensaje que sirva.

    Todo lo que no sea un .docx legible sale como ValueError, que el servidor
    traduce a 400: subir un .zip, un .doc viejo o un archivo cortado es un error
    de quien elige el archivo, no una caída del comparador. Antes `BadZipFile`,
    `KeyError` y `ParseError` (que hereda de SyntaxError) llegaban al 500 con
    traza en la consola.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(docx_data)) as z:
            xml = _leer_miembro(z, "word/document.xml")
    except KeyError:
        raise ValueError("El archivo no es un .docx de Word: no trae "
                         "word/document.xml (¿es otro tipo de zip?).")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError) as e:
        raise ValueError("El archivo no es un .docx válido (%s). Si es un .doc "
                         "viejo, ábrelo en Word y guárdalo como .docx." % e)
    # M-16: un document.xml de Word nunca trae DOCTYPE; con él podría declarar
    # entidades (expat limita la expansión, pero no hace falta abrirle la puerta).
    if any(m in xml for m in _DOCTYPE_MARCAS):
        raise ValueError("El .docx trae un document.xml con <!DOCTYPE>, que Word no "
                         "escribe: no se lee por seguridad. Ábrelo en Word y guárdalo "
                         "de nuevo como .docx.")
    try:
        return ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError("El .docx está dañado: su document.xml no se puede "
                         "leer (%s)." % e)


def docx_text(docx_data):
    return el_text(document_xml(docx_data))


# Marca del documento verificado (verificador.py) en docProps/core.xml:
# <cp:keywords>qa-verificado lang:vie</cp:keywords>. Ese documento lo escribe
# este mismo proyecto con una estructura fija, así que se lee tal cual, sin las
# heurísticas de `parse_doc`: lo que QA decidió es exactamente lo que se compara.
MARCA_VERIFICADO = "qa-verificado"
_MARCA_VERIF_RE = re.compile(r"<cp:keywords>\s*qa-verificado\s+lang:([a-z]{3}|zh-han[st])\s*</cp:keywords>")
_NOMBRE_VERIF_RE = re.compile(r"^Nombre (INGLÉS|TRADUCCIÓN): ")


# Sección del documento verificado con los nombres de la tabla de pagos. En el
# original esos pares van en celdas «Nombre INGLÉS: X  IDIOMA: Y» que
# `parse_doc` salta a propósito y que solo lee el informe Word
# (`informe_word.pares_tabla_de_pagos`). El verificado los guarda en su propia
# tabla con este título: `parse_doc` los sigue saltando (la página compara lo
# mismo que con el original) y el informe los lee con `pares_pagos_verificado`.
SECCION_PAGOS_VERIFICADO = "TABLA DE PAGOS"


def pares_pagos_verificado(docx_data):
    """Pares de la tabla de pagos de un documento verificado, o None si el
    .docx no es un documento verificado."""
    v = _pares_verificado(docx_data, con_pagos=True)
    if v is None:
        return None
    return [dict(p, source="tabla_de_pagos") for p in v[0]
            if p["section"] == SECCION_PAGOS_VERIFICADO]


def _pares_verificado(docx_data, con_pagos=False):
    """(pares, lang) si el .docx es un documento verificado; si no, None.
    Sin `con_pagos`, la sección de la tabla de pagos no sale (igual que en el
    original, donde `parse_doc` no la lee)."""
    try:
        with zipfile.ZipFile(io.BytesIO(docx_data)) as z:
            core = _leer_miembro(z, "docProps/core.xml", 1 << 20).decode("utf-8", "replace")
    except (KeyError, zipfile.BadZipFile, zipfile.LargeZipFile, EOFError,
            NotImplementedError, ValueError):
        return None
    m = _MARCA_VERIF_RE.search(core)
    if not m or m.group(1) not in idiomas.LANGS:
        return None
    root = document_xml(docx_data)
    body = root.find(f"{{{NS}}}body")
    pares, section, nombre = [], "meta", {}
    for el in bloques_de(body if body is not None else root):
        tag = el.tag.split("}")[-1]
        if tag == "p":
            t = el_text(el)
            mn = _NOMBRE_VERIF_RE.match(t)
            if mn:
                nombre[mn.group(1)] = norm_doc(t[mn.end():])
                if len(nombre) == 2:
                    pares.append(tipos.Par("NOMBRE_DEL_JUEGO", nombre["INGLÉS"],
                                           nombre["TRADUCCIÓN"], "seq").to_dict())
                    nombre = {}
            elif t.strip():
                section = norm_doc(t)
            continue
        filas = list(el.iter(f"{{{NS}}}tr"))
        for tr in filas[1:]:                       # la primera es la cabecera
            celdas = [el_text(tc) for tc in tr.iter(f"{{{NS}}}tc")]
            if len(celdas) >= 3 and norm_doc(celdas[1]) and norm_doc(celdas[2]):
                pares.append(tipos.Par(section, norm_doc(celdas[1]), norm_doc(celdas[2]),
                                       "table").to_dict())
    if not con_pagos:
        pares = [p for p in pares if p["section"] != SECCION_PAGOS_VERIFICADO]
    # Un nombre de la tabla de pagos igual a una regla sigue siendo un par de la
    # tabla de pagos: se compara contra otra zona del juego.
    return _dedupe(pares, lambda p: (p["section"] == SECCION_PAGOS_VERIFICADO,
                                     p["en"], p["ja"])), m.group(1)


# ---------------- Parseo del documento ----------------
NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
EN_RE = re.compile(r"[A-Za-z]{2,}")
NAME_PREFIX = re.compile(r"^nombre\s+[^:]{2,15}\s*[:=]\s*", re.I)


def norm_doc(s):
    return re.sub(r"\s+", " ", s).strip()


BREAK_TAGS = ("br", "cr", "tab")


def el_text(el):
    """Texto de un <w:p>/<w:tc>/<w:body> respetando los separadores que Word NO
    guarda como texto: saltos de línea (w:br, w:cr), tabs (w:tab) y el límite entre
    párrafos de una misma celda. Sin esto los runs quedan pegados
    ('scattered' + <w:br/> + 'sym_12' -> 'scatteredsym_12')."""
    parts = []
    for node in el.iter():
        tag = node.tag.split("}")[-1]
        if tag == "t":
            parts.append(node.text or "")
        elif tag in BREAK_TAGS:
            parts.append(" ")
        elif tag == "p" and parts:
            parts.append(" ")
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _dedupe(pares, clave):
    """Los pares sin repetir `clave(par)`, en el orden en que llegaron (gana el primero)."""
    vistos, uniq = set(), []
    for p in pares:
        k = clave(p)
        if k not in vistos:
            vistos.add(k)
            uniq.append(p)
    return uniq


# --- Validación de pares (cabeceras, símbolos, celdas combinadas) ---
# Las tres listas de cabeceras salen de estas dos alternancias (antes eran tres
# copias a mano, M-13): etiquetas de idioma de la cabecera de columnas y nombres
# de símbolo o de columna que van en mayúsculas.
_IDIOMAS_CABECERA = r"INGL[ÉE]S|JAPON[ÉE]S|CAMBODIA|INDONESIA"
_PALABRAS_CABECERA = r"WILD|SCATTER|BONUS|PAYS|LINES"
# Palabras sueltas que son cabeceras/etiquetas, nunca pares de traducción.
HEADER_WORD = re.compile(
    r"^(%s|%s|TÍTULO LÍNEAS)$" % (_IDIOMAS_CABECERA, _PALABRAS_CABECERA), re.I)
# Etiquetas de idioma de la cabecera de columnas de las tablas. La lista está
# incompleta (falta RUSO, TURCO, ALEMÁN...) y se deja así a propósito: la fila de
# cabecera se descarta igual porque su celda inglesa ("INGLÉS") la atrapa
# HEADER_WORD en _pair_ok. Volverla estructural sería peligroso — la fila
# ['', 'GAME RULES', 'SPIELREGELN'] es léxicamente idéntica a una cabecera.
LANG_LABEL_RE = re.compile(r"^(%s)$" % _IDIOMAS_CABECERA, re.I)
WORDS_RE = re.compile(r"[A-Za-z]{2,}")

# Etiqueta de idioma dentro de una celda combinada: UN token en mayúsculas seguido
# de ':'. A propósito NO se lista qué etiquetas son válidas. Evidencia de las 12
# traducciones de 101 Lions en Drive (2026-09-02): las etiquetas son el nombre del
# idioma (JAPONÉS, RUSO, TURCO, COREANO, GRIEGO), el del país (CAMBODIA, INDONESIA),
# una abreviatura (ITAL, FRAN, ALEM, ING), una falta de ortografía (VIETNAN) o dos
# variantes distintas en el MISMO documento (PORTUGUES/PORTUGUÉS, COREA DEL
# SUR/COREANO); y JAPAN.docx etiqueta el texto japonés como INDONESIA por un
# copy-paste. Con una lista fija se perdía el par en 6 de los 8 documentos que
# traen esta celda.
LABEL_TOKEN_RE = re.compile(r"(?:^|(?<=[\s(\[]))([A-ZÁÉÍÓÚÑÜ][A-ZÁÉÍÓÚÑÜ/]{1,17})\s*:\s*")


def _pair_ok(en, tr, lang):
    """True si (en, tr) es un par de traducción real (sin cabeceras ni símbolos).

    - Celdas de nombres ("Nombre ...:") y palabras sueltas de cabecerá
      (WILD/SCATTER/INGLÉS/JAPONÉS...) se descartan siempre.
    - Idiomas no latinos (jpn/kmb): la traducción debe usar el script objetivo.
    - Idiomas latinos: el lado EN debe tener 2+ palabras (así caen las palabras
      sueltas tipo WILD/SCATTER/HEADERS). Del lado traducido se pide un conteo de
      palabras parecido O, si compone palabras, un largo comparable — ver abajo.
    """
    if not en or not tr:
        return False
    if "Nombre" in en or "Nombre" in tr:
        return False
    if HEADER_WORD.fullmatch(en) or HEADER_WORD.fullmatch(tr):
        return False
    if lang in idiomas.LATIN_LANGS:
        w_en = len(WORDS_RE.findall(en))
        if w_en < 2:
            return False
        w_tr = len(WORDS_RE.findall(tr))
        if w_tr >= min(w_en, 3):
            return True
        # Contar palabras es un mal proxy en los idiomas que COMPONEN: el alemán
        # traduce "GAME RULES" (2 palabras) por "SPIELREGELN" (1) y "FREE GAMES
        # FEATURE" (3) por "FREISPIEL-FEATURE" (2), y con el umbral por palabras se
        # perdían los dos títulos de sección del GERMAN.docx real. Es el mismo
        # motivo por el que este bloque no se aplica a jpn/kmb/tha/zh, que no
        # separan palabras con espacios. Una traducción compuesta trae menos
        # palabras pero no menos texto, así que se acepta por largo relativo; una
        # cabecera suelta ("JOLLY" frente a "5 OF A KIND") no llega al umbral.
        #
        # El 0.75 está calibrado con los títulos de sección de los 18 paquetes de
        # idioma, no elegido a ojo: de los casos que dependen de este umbral el más
        # corto es "FREISPIEL-FEATURE"/"FREE GAMES FEATURE" = 1.06, la traducción
        # más corta de todas es "LUẬT CHƠI"/"GAME RULES" = 0.89 (y esa pasa igual
        # por conteo de palabras), y el ruido a rechazar es "JOLLY"/"5 OF A KIND"
        # = 0.62. El corte va en el hueco, con margen a los dos lados.
        return bool(w_tr) and len(normalizacion._nosp(tr)) >= 0.75 * len(normalizacion._nosp(en))
    return idiomas.is_target_script(tr, lang)


def _split_labeled(text):
    """Divide una celda combinada 'INGLÉS: ... RUSO: ...' -> (en, tr) o None.

    Se resuelve por POSICIÓN, no por etiqueta: el primer segmento es el inglés y el
    resto es la traducción. Es lo único que los documentos garantizan — la etiqueta
    del idioma destino cambia de documento en documento (ver LABEL_TOKEN_RE), pero
    INGLÉS va siempre primero en las 12 traducciones de 101 Lions.

    La etiqueta se toma como UN solo token. Ante una etiqueta de dos palabras
    ("COREA DEL SUR:") el error resultante es dejar las palabras sobrantes pegadas al
    lado inglés, que solo se muestra en el informe: `compare()` decide el estado
    mirando SOLO el lado traducido, así que ensuciar el inglés no cambia el veredicto.
    Perder el par, en cambio, significa no revisar nunca esa línea del documento.
    """
    ms = list(LABEL_TOKEN_RE.finditer(text))
    if len(ms) < 2:
        return None
    segs = []
    for j, m in enumerate(ms):
        end = ms[j + 1].start() if j + 1 < len(ms) else len(text)
        segs.append(text[m.end():end].strip())
    en, resto = segs[0], [s for s in segs[1:] if s]
    if not en or not resto:
        return None
    return (norm_doc(en), norm_doc(" ".join(resto)))


# Cabeceras de columna y nombres de símbolo: son mayúsculas pero NO son secciones.
# (Es HEADER_WORD sin "TÍTULO LÍNEAS", que sí es una sección real del documento.)
NOT_SECTION = re.compile(r"^(%s|%s)$" % (_IDIOMAS_CABECERA, _PALABRAS_CABECERA), re.I)


def _is_section_title(t, lang):
    """¿Es un título de sección del documento ("GAME RULES", "FREE GAMES FEATURE")?

    Línea corta en MAYÚSCULAS con letras latinas: los títulos del template están en
    inglés en todos los idiomas. No se usa `is_target_script` porque para los idiomas
    de alfabeto latino (ido, por, esp...) devuelve True siempre y las secciones nunca
    llegaban a detectarse. Los scripts sin mayúsculas/minúsculas (jpn, kmb) quedan
    excluidos solos por `isupper()`, y el cirílico/griego por `EN_RE`.
    """
    if not t or not (2 < len(t) <= 40):
        return False
    return bool(t.isupper() and EN_RE.search(t) and not NOT_SECTION.fullmatch(t))


def bloques_de(padre):
    """Párrafos y tablas de `padre`, entrando en los controles de contenido.

    Word puede envolver un párrafo o una tabla en `<w:sdt>` (control de
    contenido, lo pone p. ej. una plantilla corporativa) y entonces el bloque
    NO es hijo directo de `<w:body>`: cuelga de `<w:sdt><w:sdtContent>`.
    Recorrer solo los hijos directos dejaba esas tablas invisibles y el
    documento salía con menos pares SIN ningún aviso, que se lee como "ese
    documento trae menos contenido" en vez de como un defecto del lector.
    Caso real: `Lion Big 5 Fireballs / CAMBODIAN.docx` daba 18 pares contra los
    66-68 de sus 13 hermanos (3 de sus 7 tablas envueltas).

    Se desciende SOLO por `w:sdt`/`w:sdtContent`, en orden de documento, y NO
    se entra en `w:tbl` (sus párrafos internos los lee `el_text` por celda: si
    se emitieran también aquí, cada celda aparecería dos veces). Las tablas
    anidadas dentro de otra tabla quedan cubiertas por el `iter` de filas.
    """
    for el in padre:
        tag = el.tag.split("}")[-1]
        if tag in ("p", "tbl"):
            yield el
        elif tag in ("sdt", "sdtContent"):
            for hijo in bloques_de(el):
                yield hijo


def parse_doc(docx_data, lang="auto"):
    """Extrae pares EN -> idioma del documento. lang resuelto con detect_lang si es auto."""
    verificado = _pares_verificado(docx_data)
    if verificado is not None:
        pares, lang_v = verificado
        if lang in ("auto", "", None) or lang == lang_v:
            return pares, lang_v
        raise ValueError(
            "El documento verificado es de %s y se pidió %s. Deja el idioma en "
            "automático: el documento verificado lo trae escrito." % (lang_v, lang))
    # El XML se lee UNA vez (M-14): antes `detect_lang` lo leía y después otra vez
    # aquí. El orden de los errores no cambia: sin idioma, antes de abrir nada.
    root = None
    if lang == "auto":
        root = document_xml(docx_data)
        lang = _idioma_del_texto(el_text(root))
    if not lang or lang == "auto":
        raise ValueError(
            "No pude detectar el idioma del documento (los idiomas de alfabeto "
            "latino y el chino simplificado/tradicional no se distinguen solos). "
            "Selecciona el idioma manualmente en el desplegable.")
    if root is None:
        root = document_xml(docx_data)
    body = root.find(f"{{{NS}}}body")
    if body is None:
        body = root

    blocks = []
    for el in bloques_de(body):
        tag = el.tag.split("}")[-1]
        if tag == "p":
            blocks.append({"type": "para", "text": el_text(el)})
        elif tag == "tbl":
            rows = []
            for tr in el.iter(f"{{{NS}}}tr"):
                cells = [el_text(tc) for tc in tr.iter(f"{{{NS}}}tc")]
                rows.append(cells)
            blocks.append({"type": "table", "rows": rows})

    pairs = []
    section = "meta"

    # --- tablas: por fila, posición: [numero?, EN, traducido] ---
    # Los bloques se recorren EN ORDEN DE DOCUMENTO manteniendo la sección vigente:
    # los títulos ("GAME RULES", "FREE GAMES FEATURE") son párrafos que preceden a su
    # tabla. Antes este bucle solo miraba tablas y etiquetaba TODO como "meta", así que
    # el informe perdía las pestañas por sección (docs/ARQUITECTURA.md §4.2).
    for b in blocks:
        if b["type"] == "para":
            if _is_section_title(b["text"], lang):
                section = b["text"]
            continue
        for row in b["rows"]:
            # celdas de nombres (WILD/SCATTER/BONUS combinadas): no son pares
            if any("Nombre" in c for c in row):
                continue
            texts = [c for c in row if c and not re.fullmatch(r"\d{1,3}", c)]
            if len(texts) < 2:
                continue
            # cabecera de columnas: todas las celdas son etiquetas de idioma
            if all(LANG_LABEL_RE.fullmatch(c) for c in texts):
                continue
            en, tr = norm_doc(texts[0]), norm_doc(texts[1])
            if _pair_ok(en, tr, lang):
                pairs.append(tipos.Par(section, en, tr, "table").to_dict())

    # --- secuencia de párrafos/celdas ---
    # (texto, origen) — 'p' = párrafo, 'cell' = celda de tabla
    section = "meta"   # se reinicia: el bucle de tablas dejó la última sección vista
    stream = []
    for b in blocks:
        if b["type"] == "para":
            if b["text"]:
                stream.append((b["text"], "p"))
        else:
            for row in b["rows"]:
                for c in row:
                    if c and not re.fullmatch(r"\d{1,3}", c):
                        stream.append((c, "cell"))
    i = 0
    while i < len(stream):
        t, kind = stream[i]
        # celdas de nombres (WILD/SCATTER/BONUS combinadas): no son pares.
        # Los párrafos "Nombre ..." (nombre del juego) sí se procesan abajo.
        if kind == "cell" and "Nombre" in t:
            i += 1
            continue
        if _is_section_title(t, lang):
            section = t
        # celda combinada de TÍTULO LÍNEAS: 'INGLÉS: ... INDONESIA: ...'
        split = _split_labeled(t)
        if split:
            en, tr = split
            if _pair_ok(en, tr, lang):
                pairs.append(tipos.Par(section, en, tr, "seq").to_dict())
            i += 1
            continue
        nxt, nxt_kind = stream[i + 1] if i + 1 < len(stream) else ("", "")
        # regla nombre: "Nombre XXX:" en ambas líneas consecutivas (párrafos)
        if kind == "p" and nxt_kind == "p" and NAME_PREFIX.search(t) and NAME_PREFIX.search(nxt):
            # El nombre del juego va SIEMPRE a su propia sección, no a la que
            # encabeza la página donde aparece ("HELP PAYS" es el título de la
            # página del paytable, no una sección de contenido). Las únicas dos
            # secciones de contenido del documento son GAME RULES y FREE GAMES
            # FEATURE; el nombre y TÍTULO LÍNEAS son "meta" (docs/ARQUITECTURA.md §4.2).
            pairs.append(tipos.Par("NOMBRE_DEL_JUEGO", norm_doc(NAME_PREFIX.sub("", t)),
                                   norm_doc(NAME_PREFIX.sub("", nxt)), "seq").to_dict())
            i += 2
            continue
        # regla script: línea EN+latin seguida de línea del idioma objetivo
        if not idiomas.is_target_script(t, lang) and EN_RE.search(t) and idiomas.is_target_script(nxt, lang):
            if not NAME_PREFIX.search(t) and not HEADER_WORD.search(t):
                if _pair_ok(norm_doc(t), norm_doc(nxt), lang):
                    pairs.append(tipos.Par(section, norm_doc(t), norm_doc(nxt),
                                           "seq").to_dict())
                    i += 2
                    continue
        i += 1

    return _dedupe(pairs, lambda p: (p["en"], p["ja"])), lang
