"""De dónde salen los textos del juego que se comparan (catálogo + CDN + PostgreSQL).

Con QA_DEMO_URL y QA_CDN_URL, como en el ComparadorQA original: el juego se busca
en el catálogo del demo y los textos se bajan del CDN (info.json del idioma más la
interfaz). PostgreSQL hace de caché: lo bajado se guarda con su versión y la
siguiente comparación del mismo juego, versión e idioma no vuelve a pedirlo.

Sin esas variables (CI, desarrollo) se usan los juegos importados en PostgreSQL.
"""
import dataclasses
import hashlib

from comparador import motor
from comparador.config import get_config

from . import db, servicio


@dataclasses.dataclass
class Comparacion:
    """Lo que devuelve `comparar`: el resultado, de dónde salió y su id en el historial."""
    res: servicio.Resultado
    meta: dict
    avisos: list
    id: int

    def respuesta(self):
        out = self.res.respuesta(self.meta, self.avisos)
        out["id"] = self.id
        return out


def _no_encontrado(q):
    return servicio.NoSeCompara(
        "No encuentro el juego '%s'. Usa el nombre o el código tal cual aparece en la "
        "lista desplegable." % q, 404, "no_encontrado")


def _del_catalogo(q, fetch):
    """(juego del catálogo o None, error del catálogo o None)."""
    if not get_config().cdn_activo:
        return None, None
    try:
        return motor.catalogo.buscar(motor.catalog(fetch), q), None
    except motor.ERRORES_CATALOGO as e:
        return None, e


def _obtener_del_cdn(game, version, estado, fetch):
    """La función `archivos(lang)` que `servicio.comparar` llama con el idioma ya sabido."""
    def obtener(lang):
        guardado = db.textos_cdn(game["game_id"], version, lang)
        if guardado:
            estado["fila"], archivos, meta = guardado
            estado["meta"] = {**meta, "textos": "caché PostgreSQL"}
            return archivos
        g = {**game, "catalog_version": version}
        try:
            archivos, meta = motor.textos_del_cdn(g, lang, fetch)
        except motor.IdiomaNoPublicado as e:
            raise servicio.NoSeCompara(str(e), 409, "idioma_no_publicado") from None
        except (motor.CDNNoResponde, ValueError) as e:
            raise servicio.NoSeCompara(str(e), 503, "cdn_no_responde") from None
        avisos = meta.pop("avisos", [])
        guardar = {"url": meta.get("url", ""), "common_version": meta.get("common_version", "")}
        # Lo que no respondió no se da por bajado (como el original: solo se recuerda lo
        # que el CDN contestó, y un 404 es una respuesta).
        estado["fila"] = db.guardar_cdn(game["game_id"], game["game_name"], version,
                                        game.get("game_tech", ""), lang, archivos, guardar,
                                        completo=not avisos)
        estado["meta"] = {**guardar, "textos": "CDN"}
        estado["avisos"] = avisos
        return archivos
    return obtener


def comparar(q, lang, datos, nombre_doc, fetch=None):
    """Compara el .docx con el juego `q` (código o nombre), lo guarda en el historial y
    devuelve una `Comparacion`. Si no se puede, `servicio.NoSeCompara`."""
    q = (q or "").strip()
    if not q:
        raise servicio.NoSeCompara("Falta 'game' (nombre o código)", 400)
    lang = "" if lang in (None, "", "auto") else lang
    game, error_cat = _del_catalogo(q, fetch)
    avisos = []
    if game:
        version = game.get("catalog_version") or motor.catalogo._version_of(game, fetch)
        if not version:
            raise servicio.NoSeCompara(
                "no sé la versión de %s: el catálogo del demo no la trae y loadgame no "
                "respondió, así que no se puede armar la ruta del CDN" % game["game_id"],
                503, "cdn_no_responde")
        estado = {}
        res = servicio.comparar(datos, _obtener_del_cdn(game, version, estado, fetch), lang)
        fila = estado["fila"]
        avisos += estado.get("avisos", [])
        aviso_cat = motor.catalogo.aviso_catalogo()
        if aviso_cat:
            avisos.append(aviso_cat)
        m = estado.get("meta", {})
        meta = {"game": game["game_id"], "name": game["game_name"], "version": version,
                "common": m.get("common_version", ""), "mode": "cdn", "textos": m.get("textos", ""),
                "enlaces": {"info_json": m["url"]} if m.get("url") else {}}
    else:
        fila, textos = db.juego_por_consulta(q)
        if not fila:
            if error_cat is not None:
                raise servicio.NoSeCompara("No pude leer el catálogo del demo: %s" % error_cat,
                                           503, "cdn_no_responde")
            raise _no_encontrado(q)
        if error_cat is not None:
            avisos.append("No pude leer el catálogo del demo (%s): se comparó con los textos "
                          "guardados en PostgreSQL." % error_cat)
        res = servicio.comparar(datos, textos, lang)
        meta = {"game": fila["codigo"], "name": fila["nombre"], "version": fila["version"],
                "mode": "postgres", "textos": "PostgreSQL", "enlaces": {}}
    cid = db.guardar(fila["id"], nombre_doc, hashlib.sha256(datos).hexdigest(), res,
                     version=fila.get("version", ""))
    return Comparacion(res, meta, avisos, cid)


def catalogo(q="", fetch=None):
    """Lo que devuelve `GET /api/games`: el catálogo del demo o, sin él, los juegos de
    PostgreSQL con la misma forma ({game_id, game_name, game_tech, catalog_version})."""
    q = (q or "").strip().lower()
    aviso, origen, games = "", "postgres", None
    if get_config().cdn_activo:
        try:
            games, origen = motor.catalog(fetch), "cdn"
        except motor.ERRORES_CATALOGO as e:
            aviso = ("No pude leer el catálogo del demo: %s. Se muestran los juegos guardados "
                     "en PostgreSQL." % e)
        else:
            aviso = motor.catalogo.aviso_catalogo()
    if games is None:
        games = [{"game_id": j["codigo"], "game_name": j["nombre"], "game_tech": "",
                  "catalog_version": j["version"], "idiomas": j["idiomas"] or []}
                 for j in db.juegos()]
    if q:
        games = [g for g in games if q in g["game_name"].lower() or q in g["game_id"].lower()]
    out = {"games": games[:500], "total": len(games), "origen": origen}
    if aviso:
        out["aviso"] = aviso
    return out
