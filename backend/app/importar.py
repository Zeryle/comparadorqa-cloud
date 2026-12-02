"""Carga juegos en PostgreSQL desde una carpeta (la usa el despliegue, no la página).

    python -m app.importar /datos/juegos

Cada subcarpeta es un juego:

    <CODIGO>/juego.json               {"codigo": "G113", "nombre": "101 Lions", "version": "0.14.153-t"}
    <CODIGO>/info_<lang>.json         info.json publicado de cada idioma (obligatorio al menos uno)
    <CODIGO>/messages_<lang>.json     textos de interfaz (opcionales), con los nombres de la
    <CODIGO>/techinfo_<lang>.json     caché del ComparadorQA original: messages_default.json,
    <CODIGO>/malfunctiontip_*.json    malfunctiontip_eng.json, gamename.json...

Los textos reales del proveedor NO están en el repositorio: se copian al servidor
y se cargan con este comando. Volver a cargar un juego reemplaza sus textos.
"""
import json
import pathlib
import sys

from . import db, servicio


def leer_juego(carpeta):
    meta = json.loads((carpeta / "juego.json").read_text(encoding="utf-8"))
    archivos = {}
    for f in sorted(carpeta.glob("*.json")):
        if f.name != "juego.json":
            archivos[f.name] = json.loads(f.read_text(encoding="utf-8-sig"))
    if not servicio.idiomas_publicados(archivos):
        raise ValueError("%s no tiene ningún info_<lang>.json" % carpeta)
    return meta, archivos


def main(raiz):
    carpetas = sorted(p for p in pathlib.Path(raiz).iterdir() if (p / "juego.json").is_file())
    if not carpetas:
        sys.exit("No hay juegos en %s (cada uno es una carpeta con juego.json)" % raiz)
    for carpeta in carpetas:
        meta, archivos = leer_juego(carpeta)
        db.cargar_juego(meta["codigo"], meta["nombre"], meta.get("version", ""), archivos)
        print("%-6s %-32s v%-14s %2d idiomas, %3d archivos" % (
            meta["codigo"], meta["nombre"], meta.get("version", ""),
            len(servicio.idiomas_publicados(archivos)), len(archivos)))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/datos/juegos")
