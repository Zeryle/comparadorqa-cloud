# -*- coding: utf-8 -*-
"""Fuente CDN: rutas del info.json publicado (`url_info_json`, `url_ayuda`) y
sus textos (`entries_from_cdn`, `extract`, `textos_del_cdn`).

Portado de ComparadorQA (`comparador/motor/fuente_cdn.py`). Cambios mínimos:
- El host del CDN sale de QA_CDN_URL, sin valor por defecto (repositorio público).
- Sin caché en disco: las funciones devuelven el JSON bajado y quien llama lo
  guarda en PostgreSQL (`app/textos.py`), clave juego + versión + archivo.
- `textos_del_cdn` junta en un dict `{archivo: json}` lo que el original
  guardaba en cache/ con esos mismos nombres (info_<lang>.json, messages_*.json…),
  que es justo lo que `app.servicio.comparar` recibe.
"""
import json
import urllib.error

from .. import config as _config
from . import cache, catalogo, idiomas, info_json, red, tipos


def _cdn():
    """Host del CDN (`QA_CDN_URL`), leído al usarlo."""
    url = _config.get_config().cdn_url
    if not url:
        raise catalogo.SinConfigurar("el CDN no está configurado (QA_CDN_URL)")
    return url


# El CDN reparte el info.json en DOS rutas según la tecnología del juego, y el
# catálogo del demo la dice en `game_tech`: "pixi" cuelga de `assets/`; vacío o
# "cocos" cuelga de `res/`. La ruta equivocada da 404 en todo el catálogo.
CDN_SUBDIR = {"pixi": "assets"}
CDN_SUBDIR_DEFECTO = "res"


def _ver_v(game_version):
    """La versión como va en la ruta del CDN: con `v` delante y COMPLETA."""
    ver = str(game_version or "").strip()
    return ver if ver.startswith("v") else "v" + ver


def url_info_json(game_id, game_version, game_tech="", lang="eng"):
    """URL del info.json de un juego en el CDN."""
    ver = _ver_v(game_version)
    sub = CDN_SUBDIR.get((game_tech or "").strip().lower(), CDN_SUBDIR_DEFECTO)
    return f"{_cdn()}/{game_id}/{ver}/{sub}/languages/{lang}/info/info.json"


# Hay juegos PIXI que guardan la ayuda en otra ruta: la de verdad está en el
# `assets/gameassets.json` de la build, clave `game_helppage_json`. Se consulta
# una vez por build.
_ayuda_cache = cache.MemoTTL()   # (game_id, ver) -> plantilla con {lang} o "" si no hay


class CDNNoResponde(RuntimeError):
    """El CDN no contestó (red caída, timeout, 5xx): no se sabe qué publica."""


class IdiomaNoPublicado(RuntimeError):
    """El juego existe en el CDN pero no en ese idioma (404 de la ruta buena)."""


def _buscar_clave(x, clave):
    if isinstance(x, dict):
        v = x.get(clave)
        if isinstance(v, str):
            return v
        x = list(x.values())
    if isinstance(x, list):
        for v in x:
            r = _buscar_clave(v, clave)
            if r:
                return r
    return ""


def plantilla_ayuda_pixi(game_id, game_version, fetch=None):
    """`assets/languages/{lang}/…/info.json` según el gameassets.json de la build,
    o "" si no lo dice (o la build no está). Sin red (o un 5xx): None, sin guardar.
    Con `fetch` (pruebas) no se usa ni se llena el memo."""
    ver = _ver_v(game_version)
    clave = (game_id, ver)
    if fetch is None:
        t = _ayuda_cache.get(clave, cache._FALTA)
        if t is not cache._FALTA:
            return t
    try:
        data = json.loads((fetch or red._get_retry)(
            f"{_cdn()}/{game_id}/{ver}/assets/gameassets.json").decode("utf-8-sig"))
        t = _buscar_clave(data, "game_helppage_json")
        t = t.lstrip("/") if "{lang}" in t and t.endswith(".json") else ""
    except urllib.error.HTTPError as e:
        e.close()
        if e.code != 404:
            return None
        t = ""
    except red.ERRORES_HTTP:        # sin red o ilegible: no se sabe, sin cachear
        return None
    if fetch is None:
        _ayuda_cache.put(clave, t)
    return t


def url_ayuda(game_id, game_version, game_tech="", lang="eng", estricto=False, fetch=None):
    """URL del info.json que muestra el juego: la de `url_info_json` salvo que el
    gameassets.json de una build PIXI diga otra. Con `estricto=True` y el
    gameassets.json sin responder se levanta `CDNNoResponde`."""
    url = url_info_json(game_id, game_version, game_tech, lang)
    if (game_tech or "").strip().lower() == "pixi":
        t = plantilla_ayuda_pixi(game_id, game_version, fetch)
        if t is None and estricto:
            raise CDNNoResponde(
                "el CDN no respondió el gameassets.json de %s %s: sin él no se sabe "
                "en qué ruta publica la ayuda. Reintenta en un momento."
                % (game_id, game_version))
        if t:
            base = url.split("/assets/languages/")[0]
            url = base + "/" + t.replace("{lang}", lang)
    return url


# ---------------- info.json del idioma ----------------
def bajar_info_json(game_id, lang, game_version="", game_tech="", fetch=None):
    """(data, meta) del info.json publicado del idioma. 404 -> IdiomaNoPublicado;
    5xx o sin red -> CDNNoResponde."""
    pedir = fetch or red._get_retry
    if not game_version or not game_tech:
        g = catalogo.resolve_game(game_id, with_version=False, fetch=fetch) or {}
        game_version = game_version or g.get("catalog_version") or ""
        game_tech = game_tech or g.get("game_tech") or ""
    if not game_version:
        raise ValueError("no sé la versión de %s: el catálogo del demo no la "
                         "trae y no se puede armar la ruta del CDN" % game_id)
    url = url_ayuda(game_id, game_version, game_tech, lang, estricto=True, fetch=pedir)
    meta = tipos.MetaFuente(game_id, game_version, lang, game_tech=game_tech or "cocos", url=url)
    try:
        crudo = pedir(url)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code == 404:
            raise IdiomaNoPublicado(
                "%s no publica el idioma %s en el CDN, así que no hay con qué "
                "comparar el documento. URL consultada: %s" % (game_id, lang, url)) from None
        raise CDNNoResponde("el CDN respondió HTTP %d por %s en %s. URL: %s"
                            % (e.code, game_id, lang, url)) from None
    except red.ArchivoDemasiadoGrande:
        raise
    except red._ERRORES_RED as e:
        raise CDNNoResponde("el CDN no respondió por %s en %s (%s). URL: %s"
                            % (game_id, lang, e, url)) from None
    try:
        data = json.loads(crudo.decode("utf-8-sig"))
    except ValueError as e:
        raise CDNNoResponde("el info.json de %s (%s) llegó ilegible (%s). URL: %s"
                            % (game_id, lang, e, url)) from None
    if not isinstance(data, dict):
        meta.avisar("el info.json de %s (%s) no es un objeto JSON sino %s: "
                    "no hay textos que comparar" % (game_id, lang, type(data).__name__))
    return data, meta


def entries_from_cdn(game_id, lang, game_version="", game_tech="", fetch=None):
    """Textos de un juego bajando su info.json del CDN. Devuelve (entries, meta)."""
    data, meta = bajar_info_json(game_id, lang, game_version, game_tech, fetch)
    entries = info_json.entries_from_info_json(data, lang) if isinstance(data, dict) else []
    meta.entries = len(entries)
    if isinstance(data, dict) and not entries:
        meta.avisar("el info.json de %s (%s) se leyó pero no dio ningún texto; claves en la "
                    "raíz: %s" % (game_id, lang, ", ".join(sorted(data)[:8]) or "(ninguna)"))
    return entries, meta.to_dict()


# ---------------- textos de interfaz (messages, techinfo, gamename…) ----------------
def _archivos_interfaz(game_id, lang, game_version, common_version):
    gpath, cpath = f"{_cdn()}/{game_id}/{game_version}", f"{_cdn()}/common/v{common_version}"
    return [
        (f"{cpath}/messages/{lang}.json", f"messages_{lang}.json", lang),
        (f"{cpath}/messages/default.json", "messages_default.json", "eng"),
        (f"{cpath}/info/technicalinformation/{lang}.json", f"techinfo_{lang}.json", lang),
        (f"{cpath}/info/technicalinformation/eng.json", "techinfo_eng.json", "eng"),
        (f"{cpath}/info/malfunctiontip/{lang}.json", f"malfunctiontip_{lang}.json", lang),
        (f"{cpath}/info/malfunctiontip/default.json", "malfunctiontip_eng.json", "eng"),
        (f"{gpath}/res/gamename.json", "gamename.json", lang),
    ]


def bajar_interfaz(game_id, lang, game_version="", common_version="", fetch=None):
    """({archivo: json}, meta) de los textos de interfaz que bajaba `extract`.

    Un 404 es normal (la build no publica ese recurso) y no avisa; la red caída,
    un 5xx o un JSON ilegible van a `meta["avisos"]`."""
    pedir = fetch or red._get_retry
    aviso_version = None
    if not game_version or not common_version:
        try:
            gv, cv = catalogo.versiones_de(game_id, fetch=fetch)
            game_version = game_version or gv
            common_version = common_version or cv
        except red._ERRORES_RED as e:
            if isinstance(e, urllib.error.HTTPError):
                e.close()
            aviso_version = ("no pude saber la versión de %s (loadgame no respondió: %s); los "
                             "textos de interfaz comunes pueden faltar" % (game_id, e))
    meta = tipos.MetaFuente(game_id, game_version, lang, common_version=common_version)
    if aviso_version:
        meta.avisar(aviso_version)
    archivos, ilegibles, sin_red = {}, [], []
    lista = _archivos_interfaz(game_id, lang, game_version, common_version)
    for url, nombre, _lng in lista:
        try:
            archivos[nombre] = json.loads(pedir(url).decode("utf-8"))
        except urllib.error.HTTPError as e:
            e.close()
            if e.code != 404:
                sin_red.append("%s (HTTP %d)" % (nombre, e.code))
        except ValueError as e:
            ilegibles.append("%s (%s)" % (nombre, e))
        except red._ERRORES_RED as e:
            sin_red.append("%s (%s)" % (nombre, type(e).__name__))
    if ilegibles:
        meta.avisar("archivos del CDN que no se pudieron leer (sus textos faltan en la "
                    "comparación): " + "; ".join(ilegibles))
    if sin_red:
        meta.avisar("el CDN no respondió por %d de %d archivos de interfaz de %s (sus textos "
                    "faltan en la comparación): %s"
                    % (len(sin_red), len(lista), game_id, ", ".join(sin_red)))
    return archivos, meta


# Los textos de interfaz, en el orden y con la atribución de idioma de `extract`.
_INTERFAZ = (
    ("messages_{lang}.json", "{lang}"),
    ("messages_default.json", "eng"),
    ("techinfo_{lang}.json", "{lang}"),
    ("techinfo_eng.json", "eng"),
    ("malfunctiontip_{lang}.json", "{lang}"),
    ("malfunctiontip_eng.json", "eng"),
    ("gamename.json", "{lang}"),
)


def entradas_interfaz(archivos, lang):
    """Las entradas de los textos de interfaz ({archivo: json}), en el orden y con
    la atribución de idioma de `extract` del original."""
    entries = []
    for plantilla, de_idioma in _INTERFAZ:
        nombre, lng = plantilla.format(lang=lang), de_idioma.format(lang=lang)
        data = archivos.get(nombre)
        if data is None:
            continue
        for path, text in info_json.walk(data, nombre):
            if isinstance(text, str) and text.strip():
                ent_lang = lng
                if nombre == "gamename.json":
                    # gamename.json trae TODOS los idiomas: manda el primer segmento.
                    seg = path.split("/")[1:2]
                    if seg and seg[0] in idiomas.LANGS:
                        ent_lang = seg[0]
                entries.append(tipos.Entrada(path, nombre, ent_lang, text.strip()).to_dict())
    return entries


def extract(game_id, lang, game_version="", common_version="", fetch=None):
    """(entries, meta) con los textos de interfaz del juego en {lang} y en default/eng."""
    archivos, meta = bajar_interfaz(game_id, lang, game_version, common_version, fetch)
    return entradas_interfaz(archivos, lang), meta.to_dict()


# ---------------- todo junto, para guardarlo en PostgreSQL ----------------
def textos_del_cdn(game, lang, fetch=None):
    """({archivo: json}, meta) de un idioma: el info.json más la interfaz.

    `game` es una fila del catálogo (`game_id`, `catalog_version`, `game_tech`).
    Levanta IdiomaNoPublicado / CDNNoResponde como `entries_from_cdn`."""
    data, meta = bajar_info_json(game["game_id"], lang, game.get("catalog_version", ""),
                                 game.get("game_tech", ""), fetch)
    archivos = {"info_%s.json" % lang: data}
    interfaz, meta_i = bajar_interfaz(game["game_id"], lang, fetch=fetch)
    archivos.update(interfaz)
    out = {**meta_i.to_dict(), **meta.to_dict()}
    avisos = list(meta.avisos) + [a for a in meta_i.avisos if a not in meta.avisos]
    out["avisos"] = avisos
    return archivos, out
