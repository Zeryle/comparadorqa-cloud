# -*- coding: utf-8 -*-
"""Idiomas: códigos (`LANGS`), etiquetas del documento (`LANG_KEYWORDS`),
rangos de escritura y detección por el texto o por el nombre."""
import re
from collections import Counter
from typing import NamedTuple



# ---------------- Detección de idioma ----------------
# Pista de idioma que `detect_lang` acepta SIN script propio que la confirme.
# Solo el indonesio: medido sobre los 3057 .docx del caché, «INDONESIA» como
# PALABRA COMPLETA (no subcadena) 3 o más veces acierta en 65 de 65; con 2
# veces ya hay 4 errores (documentos malayos que repiten la tabla de nombres).
# CAMBODIA y JAPON no hacen falta: el khmer y el kana se ven en el script.
_PISTA_IDO_RE = re.compile(r"(?<![A-ZÁÉÍÓÚÑÜ])INDONESIA(?![A-ZÁÉÍÓÚÑÜ])")
_MIN_PISTA_IDO = 3
# Fracción mínima de las letras del texto que tiene que estar en un script para
# decidir por él. Antes bastaba UN carácter en los primeros 4000, y los .docx
# reales traen la tabla «Nombre RUSO: … / Nombre GRIEGO: …» con el nombre del
# juego en varios idiomas: 18 documentos (THAI -> rus, ITALIAN -> ell,
# MALAYSIA -> jpn/krs) se comparaban contra el paquete equivocado. Con 5 %:
# 0 errores en los 3057 (medido 2026-09-25; con 2 % también 0, con 25 % ya 6).
_MIN_FRACCION_SCRIPT = 0.05
# Rangos por script. KANA y CJK van aparte porque japonés y chino COMPARTEN los
# ideogramas: la única señal que distingue japonés es el kana.
KANA_RANGES = [("\u3040", "\u309f"), ("\u30a0", "\u30ff"), ("\uff66", "\uff9d")]
CJK_RANGES = [("\u3400", "\u4dbf"), ("\u4e00", "\u9fff")]
SCRIPT_RANGES = {
    "jpn": KANA_RANGES + CJK_RANGES,
    "kmb": [("\u1780", "\u17ff"), ("\u19e0", "\u19ff")],
    "rus": [("\u0400", "\u04ff")],
    "tha": [("\u0e00", "\u0e7f")],
    "ell": [("\u0370", "\u03ff"), ("\u1f00", "\u1fff")],
    "krs": [("\uac00", "\ud7a3"), ("\u3130", "\u318f")],
    "zh-hans": CJK_RANGES,
    "zh-hant": CJK_RANGES,
}
# Idiomas que comparten alfabeto latino con EN: se distinguen por posición y por
# conteo de palabras, no por script. OJO: 'ell' (griego) NO va aquí.
LATIN_LANGS = ("eng", "esp", "ido", "por", "vie", "deu", "fra", "ita", "mly", "tur")


def detect_script_lang(text):
    """Idioma por script, o '' si el script no alcanza para decidir: alfabeto
    latino (esp/por/ita/fra/deu/tur/vie/mly/ido/eng son indistinguibles entre sí
    por script) o CJK sin kana (zh-hans vs zh-hant).

    Decide por PROPORCIÓN sobre el texto entero, no por la presencia de un
    carácter: un documento tailandés que cita el nombre ruso del juego en su
    tabla de nombres sigue siendo tailandés (ver `_MIN_FRACCION_SCRIPT`)."""
    if not text:
        return ""
    letras = sum(1 for ch in text if ch.isalpha())
    if not letras:
        return ""
    cuenta = Counter()
    for ch in text:
        if ch < "\u0370":
            continue          # latino y signos: no cuentan para ningún script
        for code, ranges in (("kana", KANA_RANGES), ("cjk", CJK_RANGES),
                             ("krs", SCRIPT_RANGES["krs"]), ("kmb", SCRIPT_RANGES["kmb"]),
                             ("rus", SCRIPT_RANGES["rus"]), ("tha", SCRIPT_RANGES["tha"]),
                             ("ell", SCRIPT_RANGES["ell"])):
            if any(a <= ch <= b for a, b in ranges):
                cuenta[code] += 1
                break
    minimo = _MIN_FRACCION_SCRIPT * letras
    # kana primero: japonés y chino comparten ideogramas y la única señal que
    # distingue al japonés es el kana.
    if cuenta["kana"] and cuenta["kana"] + cuenta["cjk"] >= minimo:
        return "jpn"
    n, code = max((cuenta[c], c) for c in ("krs", "kmb", "rus", "tha", "ell"))
    if n and n >= minimo:
        return code
    return ""


def is_target_script(s, lang):
    if not s:
        return False
    if lang in LATIN_LANGS:
        return True  # comparte alfabeto con EN: se distingue por posición
    for a, b in SCRIPT_RANGES.get(lang, []):
        for ch in s[:200]:
            if a <= ch <= b:
                return True
    return False


class Idioma(NamedTuple):
    codigo: str
    nombre_es: str      # página, informes, verificador y prompt de la IA
    nombre_en: str      # prompt de la IA
    archivo: str        # nombre en el verificado: <juego>__<ARCHIVO>__<lang>__verificado.docx


# Registro ÚNICO de idiomas (S-18). `LANGS`, los nombres del verificador, del
# informe Word, del generador de terminología y el desplegable de la página
# (por /api/langmap, F-17) salen de aquí. Cambiar un nombre que llega al prompt
# (nombre_es, nombre_en) invalida la caché del verificador de ese idioma.
IDIOMAS = (
    Idioma("deu", "Alemán", "German", "GERMAN"),
    Idioma("ell", "Griego", "Greek", "GREEK"),
    Idioma("eng", "Inglés", "English", ""),     # el original: no se verifica
    Idioma("esp", "Español", "Spanish", "SPANISH"),
    Idioma("fra", "Francés", "French", "FRENCH"),
    Idioma("ido", "Indonesio", "Indonesian", "INDONESIAN"),
    Idioma("ita", "Italiano", "Italian", "ITALIAN"),
    Idioma("jpn", "Japonés", "Japanese", "JAPANESE"),
    Idioma("kmb", "Khmer", "Khmer", "KHMER"),
    Idioma("krs", "Coreano", "Korean", "KOREAN"),
    Idioma("mly", "Malayo", "Malay", "MALAY"),
    Idioma("por", "Portugués", "Portuguese", "PORTUGUESE"),
    Idioma("rus", "Ruso", "Russian", "RUSSIAN"),
    Idioma("tha", "Tailandés", "Thai", "THAI"),
    Idioma("tur", "Turco", "Turkish", "TURKISH"),
    Idioma("vie", "Vietnamita", "Vietnamese", "VIETNAMESE"),
    Idioma("zh-hans", "Chino simplificado", "Simplified Chinese", "CHINESE_SIMPLIFIED"),
    Idioma("zh-hant", "Chino tradicional", "Traditional Chinese", "CHINESE_TRADITIONAL"),
)
LANGS = [i.codigo for i in IDIOMAS]
NOMBRE_ES = {i.codigo: i.nombre_es for i in IDIOMAS}
NOMBRE_EN = {i.codigo: i.nombre_en for i in IDIOMAS}
NOMBRE_ARCHIVO = {i.codigo: i.archivo for i in IDIOMAS if i.archivo}

# Palabras del NOMBRE de un archivo o documento que delatan su idioma. Fuente
# ÚNICA: la usa el arnés de regresión, y el frontend la pide por /api/langmap en
# vez de tener su propia copia (una segunda lista se desincroniza sola).
#
# Las 12 primeras están verificadas contra los nombres reales de los documentos de
# 101 Lions en Drive ("101 Lions / SOUTH KOREA.docx"). El resto son sinónimos
# razonables y los 5 idiomas sin documento (esp, mly, tha, zh-*) son suposiciones
# — no hay con qué verificarlos hasta que aparezca un documento de esos idiomas.
#
# ORDEN IMPORTANTE: gana la primera que coincida, así que lo más específico va
# primero. "CHINESE TRADITIONAL" tiene que ganarle a "CHINESE", si no los dos
# chinos caen en el mismo código.
LANG_KEYWORDS = [
    # Las etiquetas las escriben personas, en dos idiomas y con erratas. El
    # orden IMPORTA: gana la primera que coincida, así que las formas largas van
    # antes que las cortas que son su prefijo (`INDONESIA` antes que `IND`, o
    # `IND` se llevaría también los documentos indonesios completos).
    ("CHINESE TRADITIONAL", "zh-hant"), ("CHINESE SIMPLIFIED", "zh-hans"),
    ("TRADITIONAL CHINESE", "zh-hant"), ("SIMPLIFIED CHINESE", "zh-hans"),
    ("ZH-HANT", "zh-hant"), ("ZH-HANS", "zh-hans"),
    ("TRADITIONAL", "zh-hant"), ("SIMPLIFIED", "zh-hans"),
    ("SOUTH KOREANO", "krs"), ("SOUTH KOREA", "krs"), ("KOREANO", "krs"),
    ("KOREAN", "krs"), ("KOREA", "krs"), ("COREANO", "krs"),
    ("CAMBODIANO", "kmb"), ("CAMBOYANO", "kmb"), ("CAMBODIAN", "kmb"),
    ("CAMBODIA", "kmb"), ("KHMER", "kmb"), ("CAMBO", "kmb"), ("CAMB", "kmb"),
    ("INDONESIAN", "ido"), ("INDONESIA", "ido"), ("INDONESEA", "ido"),
    ("INDONESIO", "ido"), ("INDONDEASIA", "ido"), ("INDONES", "ido"), ("BAHASA", "ido"),
    ("INDO", "ido"), ("IND", "ido"),
    ("VIETNAMITA", "vie"), ("VIETMANESE", "vie"), ("VIETNAMESE", "vie"),
    ("VIETNANESE", "vie"), ("VIETNAM", "vie"), ("VIETNAN", "vie"), ("VIETNA", "vie"), ("VIETN", "vie"),
    ("VIET", "vie"),
    ("PORTUGUESE", "por"), ("PORTGUESE", "por"), ("PORTUGUES", "por"),
    ("PORTUGUÉS", "por"), ("PORTUGAL", "por"), ("BRAZIL", "por"), ("PORTU", "por"),
    ("PORT", "por"),
    ("JAPANESE", "jpn"), ("JAPONES", "jpn"), ("JAPONÉS", "jpn"),
    ("JAPAN", "jpn"), ("JAPON", "jpn"), ("JAPA", "jpn"), ("JAP", "jpn"),
    ("RUSSIAN", "rus"), ("RUSSIA", "rus"), ("RUSO", "rus"),
    ("TURKISH", "tur"), ("TUKISH", "tur"), ("TURKEY", "tur"), ("TURCO", "tur"),
    ("TURK", "tur"),
    ("ITALIANO", "ita"), ("ITALIAN", "ita"), ("ITALY", "ita"), ("ITAL", "ita"),
    ("FRENCH", "fra"), ("FRECH", "fra"), ("FRANCES", "fra"), ("FRANCÉS", "fra"), ("FRANCE", "fra"),
    ("GERMAN", "deu"), ("GERMANY", "deu"), ("DEUTSCH", "deu"), ("ALEMAN", "deu"),
    ("ALEMÁN", "deu"),
    ("GREEK", "ell"), ("GREECE", "ell"), ("GRIEGO", "ell"),
    ("SPANISH", "esp"), ("ESPANOL", "esp"), ("ESPAÑOL", "esp"), ("SPAIN", "esp"),
    ("MALAYISIA", "mly"), ("MAYLASIA", "mly"), ("MALYSIA", "mly"), ("MALAYSIA", "mly"),
    ("MALASIA", "mly"), ("MALAYO", "mly"), ("MALAY", "mly"), ("MELAYU", "mly"),
    ("THAILANDES", "tha"), ("THAILANDÉS", "tha"), ("TAILANDES", "tha"),
    ("TAILANDÉS", "tha"), ("THAILAND", "tha"), ("THAI", "tha"),
]


def lang_por_nombre(nombre):
    """Código de idioma deducido del nombre de un archivo, o '' si no se sabe.

    Los códigos de `LANGS` se aceptan solo como palabra completa. Por substring
    serían una trampa: "TRADITIONAL" contiene "ita" e "ITALIAN" también, así que
    un documento de chino tradicional se habría marcado como italiano.
    """
    if not nombre:
        return ""
    # Documento verificado: el nombre estándar trae el código entre «__»
    # («101_Lions__VIETNAMESE__vie__verificado.docx»). Manda sobre las palabras
    # clave, que podrían encontrar un idioma dentro del nombre del juego.
    m = re.search(r"__([a-z]{3}|zh-han[st])__verificado", nombre)
    if m and m.group(1) in LANGS:
        return m.group(1)
    limpio = re.sub(r"[^A-Za-zÁÉÍÓÚÑÜ]+", " ", nombre.upper()).strip()
    if not limpio:
        return ""
    for palabra, code in LANG_KEYWORDS:
        if re.search(r"(?<![A-ZÁÉÍÓÚÑÜ])" + re.escape(palabra) +
                     r"(?![A-ZÁÉÍÓÚÑÜ])", limpio):
            return code
    tokens = set(limpio.split())
    for code in LANGS:                      # 'tur', 'jpn'… como palabra suelta
        if code.upper().replace("-", " ") in tokens or code.upper() in tokens:
            return code
    return ""
