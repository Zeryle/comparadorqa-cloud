# -*- coding: utf-8 -*-
"""La lista de .docx de la carpeta de Drive (y de sus subcarpetas).

Del original (`motor/fuente_drive.py`): el nombre que se devuelve lleva la ruta
dentro de la carpeta («Juego / archivo.docx»), que es lo que usa la página para
saber de qué juego es cada documento.
"""
from concurrent.futures import ThreadPoolExecutor

from . import cliente

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CAMPOS = "id,name,mimeType,modifiedTime"


def es_docx(f):
    """Un Word: por el nombre o por el tipo. En Drive hay .docx sin extensión en el
    nombre («Griffin Deluxe / THAI»): por nombre no salían y el juego aparecía sin
    documentos."""
    return (f.get("name") or "").lower().endswith(".docx") or f.get("mimeType") == DOCX_MIME


def con_docx(nombre):
    """El nombre con «.docx»: la página deduce el idioma del nombre."""
    return nombre if nombre.lower().endswith(".docx") else nombre + ".docx"


def _todas_las_paginas(api, q, fields=CAMPOS, page_size="1000"):
    """Todas las páginas de un `files.list` (una carpeta con más hijos que `pageSize`
    se devolvía recortada sin aviso)."""
    out, token = [], None
    for _ in range(1000):          # tope de seguridad
        params = {"q": q, "fields": "nextPageToken,files(%s)" % fields, "pageSize": page_size}
        if token:
            params["pageToken"] = token
        d = api.pedir("files", params)
        out.extend(d.get("files", []) or [])
        token = d.get("nextPageToken")
        if not token:
            return out
    raise RuntimeError("Drive devolvió más de 1000 páginas para %r" % q)


def hijos(api, folder_id):
    return _todas_las_paginas(api, "'%s' in parents and trashed=false" % folder_id)


def recorrer(api, root_id):
    """Recorre la carpeta y sus subcarpetas (nombradas por juego), etiquetando
    'Juego / archivo.docx' (con la extensión aunque en Drive no la tenga). Las
    carpetas de un mismo nivel se piden en paralelo (8 hilos, como el original):
    en serie, una carpeta de 333 juegos no cabe en el tiempo de espera de nginx."""
    docx = []
    frontier = [(root_id, "")]
    with ThreadPoolExecutor(max_workers=8) as ex:
        while frontier:
            resultados = list(ex.map(lambda t: (t[0], t[1], hijos(api, t[0])), frontier))
            frontier = []
            for _fid, prefijo, kids in resultados:
                for f in kids:
                    if f.get("mimeType") == "application/vnd.google-apps.folder":
                        frontier.append((f["id"], prefijo + f["name"] + " / "))
                    elif es_docx(f):
                        docx.append({**f, "name": prefijo + con_docx(f["name"])})
    return docx


def listar(api, folder_id):
    """(docx, errores) de la carpeta configurada; sin ella, búsqueda global."""
    if folder_id:
        try:
            return recorrer(api, folder_id), []
        except cliente.ERRORES as e:
            return [], ["docx: %s" % e]
    try:
        todos = _todas_las_paginas(
            api, "(name contains '.docx' or mimeType='%s') and trashed=false" % DOCX_MIME,
            page_size="500")
        return [{**f, "name": con_docx(f["name"])} for f in todos if es_docx(f)], []
    except cliente.ERRORES as e:
        return [], ["docx: %s" % e]


def meta(api, file_id):
    """{id, name, mimeType, modifiedTime} de un archivo."""
    return api.pedir("files/" + file_id, {"fields": CAMPOS})
