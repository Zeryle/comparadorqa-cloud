"""Motor de comparación de traducciones de ComparadorQA. 100 % stdlib y determinista.

    detect_lang(docx)            -> código de idioma ("esp", "fra", ...) o ""
    parse_doc(docx, lang)        -> (pares [{section, en, ja}], lang)
    pares_tabla_de_pagos(docx)   -> pares de la tabla de pagos
    entries_from_info_json(d, l) -> textos del juego desde su info.json
    compare(entries, pares, l)   -> {"counts": {...}, "results": [...]}

    catalog() / resolve_game(q)  -> catálogo del demo (con QA_DEMO_URL)
    entries_from_cdn / extract   -> textos publicados en el CDN (con QA_CDN_URL)
    textos_del_cdn(game, lang)   -> {archivo: json} de un idioma, para guardarlo en PostgreSQL

Como en el original, los textos del juego salen del CDN del proveedor; PostgreSQL
hace de caché. Sin las variables, solo se usan los juegos importados en PostgreSQL.
"""
from . import catalogo
from .catalogo import ERRORES_CATALOGO, SinConfigurar, catalog, resolve_game
from .comparar import compare
from .fuente_cdn import (CDNNoResponde, IdiomaNoPublicado, entries_from_cdn, extract,
                         textos_del_cdn)
from .idiomas import IDIOMAS, LANG_KEYWORDS, LANGS
from .info_json import entries_from_info_json
from .lector_docx import detect_lang, parse_doc
from .red import ArchivoDemasiadoGrande
from .tabla_pagos import pares_tabla_de_pagos

__all__ = ["compare", "IDIOMAS", "LANGS", "LANG_KEYWORDS", "entries_from_info_json", "detect_lang",
           "parse_doc", "ArchivoDemasiadoGrande", "pares_tabla_de_pagos", "catalogo", "catalog",
           "resolve_game", "ERRORES_CATALOGO", "SinConfigurar", "CDNNoResponde",
           "IdiomaNoPublicado", "entries_from_cdn", "extract", "textos_del_cdn"]
