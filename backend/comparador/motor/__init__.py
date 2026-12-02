"""Motor de comparación de traducciones de ComparadorQA. 100 % stdlib y determinista.

    detect_lang(docx)            -> código de idioma ("esp", "fra", ...) o ""
    parse_doc(docx, lang)        -> (pares [{section, en, ja}], lang)
    pares_tabla_de_pagos(docx)   -> pares de la tabla de pagos
    entries_from_info_json(d, l) -> textos del juego desde su info.json
    compare(entries, pares, l)   -> {"counts": {...}, "results": [...]}

Los textos del juego ya no vienen del CDN del proveedor: los guarda PostgreSQL.
"""
from .comparar import compare
from .idiomas import IDIOMAS, LANGS
from .info_json import entries_from_info_json
from .lector_docx import detect_lang, parse_doc
from .red import ArchivoDemasiadoGrande
from .tabla_pagos import pares_tabla_de_pagos

__all__ = ["compare", "IDIOMAS", "LANGS", "entries_from_info_json", "detect_lang", "parse_doc",
           "ArchivoDemasiadoGrande", "pares_tabla_de_pagos"]
