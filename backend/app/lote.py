"""Pasada completa: los .docx de Drive de unos juegos (o de todos), uno tras otro.

Un hilo por pasada, con el progreso en memoria y Cancelar a media. Cada
documento se compara con `textos.comparar` (que ya cachea los textos del juego en
PostgreSQL) y queda en el historial como cualquier otra comparación.

Antes de comparar se mira si ese mismo documento (sha256) ya se comparó contra
esta misma versión publicada: si está, se reutiliza el resultado guardado, salvo
que se pida forzar.
"""
import hashlib
import logging
import threading
import time
import uuid

from comparador import motor
from comparador.motor.idiomas import lang_por_nombre

from . import db, drive, servicio, textos

log = logging.getLogger("uvicorn.error")

_ESTADOS = ("preparando", "en_curso", "terminado", "cancelado", "error")
_CANDADO = threading.Lock()
_TRABAJOS = {}
_MAX_RESULTADOS = 400          # la respuesta no crece sin freno; los conteos sí son completos


class Trabajo:
    """Una pasada en curso o terminada."""

    def __init__(self, juegos, forzar):
        self.id = uuid.uuid4().hex[:12]
        self.juegos = [j for j in (juegos or []) if j]
        self.forzar = bool(forzar)
        self.estado = "preparando"
        self.error = ""
        self.total = 0
        self.hechos = 0
        self.actual = ""
        self.creado = time.time()
        self.terminado = 0.0
        self.estados = {}
        self.resumen = {"documentos": 0, "juegos": 0, "idiomas": 0, "reutilizadas": 0,
                        "errores": 0, "sin_revisar": 0, "omitidos": 0}
        self._juegos = set()
        self._idiomas = set()
        self.sin_catalogo = 0
        self.resultados = []
        self.cancelar = threading.Event()

    def anotar(self, **datos):
        """Suma un documento al resumen."""
        estado = datos.get("estado")
        if estado == "reutilizada":
            self.resumen["reutilizadas"] += 1
        elif estado == "sin_revisar":
            self.resumen["sin_revisar"] += 1
        elif estado == "error":
            self.resumen["errores"] += 1
        if datos.get("contado"):
            self.resumen["documentos"] += 1
            for k, v in (datos.get("counts") or {}).items():
                self.estados[k] = self.estados.get(k, 0) + int(v or 0)
        self._juegos.add(datos["juego"])
        self._idiomas.add(datos["lang"])
        self.resultados.append({k: datos.get(k) for k in
                                ("juego", "nombre", "lang", "documento", "estado", "id",
                                 "counts", "error", "pares")})
        if len(self.resultados) > _MAX_RESULTADOS:
            del self.resultados[0]

    def a_dict(self):
        return {"id": self.id, "estado": self.estado, "error": self.error,
                "juegos_pedidos": self.juegos, "forzar": self.forzar,
                "total": self.total, "hechos": self.hechos, "actual": self.actual,
                "resumen": {**self.resumen, "juegos": len(self._juegos),
                            "idiomas": len(self._idiomas), "estados": self.estados,
                            "sin_catalogo": self.sin_catalogo},
                "resultados": list(self.resultados),
                "creado": self.creado, "terminado": self.terminado}


def _carpeta(nombre):
    """El juego de un documento de Drive: lo que va antes del último « / »."""
    i = (nombre or "").rfind("/")
    return (nombre[:i] if i > 0 else "").strip()


def _limpiar(t):
    """Nombre comparable: minúsculas y espacios de más fuera."""
    return " ".join((t or "").lower().split())


def _elegido(g, pedidos):
    """¿Entra este juego en lo que se pidió? Vacío = todos."""
    if not pedidos:
        return True
    cod, nom = _limpiar(g.get("game_id")), _limpiar(g.get("game_name"))
    for q in pedidos:
        q = _limpiar(q)
        if q and (q == cod or q == nom or q in nom):
            return True
    return False


def _documentos(pedidos, t):
    """[(juego del catálogo, nombre del documento, lang)] a comparar."""
    cfg_docx, errores, _ts = drive.lista()
    if errores:
        raise RuntimeError("; ".join(errores))
    cat = motor.catalog()
    por_carpeta, descartados = {}, []
    for d in cfg_docx:
        carpeta = _carpeta(d.get("name"))
        nombre = d.get("name", "")
        archivo = nombre[nombre.rfind("/") + 1:].strip() if "/" in nombre else nombre
        lang = lang_por_nombre(archivo)
        if not carpeta or not lang:
            descartados.append({"documento": nombre, "motivo": "sin juego o sin idioma en el nombre"})
            continue
        por_carpeta.setdefault(carpeta, []).append((d, lang))
    # Resolver cada carpeta una vez (el catálogo es el mismo para todos).
    planes, sin_juego = [], 0
    for carpeta in sorted(por_carpeta):
        g = motor.catalogo.buscar(cat, carpeta)
        if not g:
            sin_juego += len(por_carpeta[carpeta])
            continue
        if not _elegido(g, pedidos):
            continue
        for d, lang in por_carpeta[carpeta]:
            planes.append((g, d.get("name", ""), lang, d.get("id", "")))
    # `omitidos`: documentos de Drive sin juego o sin idioma en el nombre (no se
    # pueden comparar). `sin_catalogo`: los de carpetas que no son de un juego del
    # catálogo del demo; se informa aparte para no mezclarlo con un fallo.
    t.resumen["omitidos"] += len(descartados)
    t.sin_catalogo = sin_juego
    t.omitidos_detalle = descartados[:50]
    return planes


def _correr(t):
    try:
        planes = _documentos(t.juegos, t)
        t.total = len(planes)
        t.estado = "en_curso"
        for g, nombre, lang, file_id in planes:
            if t.cancelar.is_set():
                t.estado = "cancelado"
                break
            t.actual = nombre
            documento = nombre[nombre.rfind("/") + 1:].strip() or nombre
            base = {"juego": g["game_id"], "nombre": g["game_name"], "lang": lang,
                    "documento": documento}
            try:
                _, datos = drive.descargar(file_id)
                sha = hashlib.sha256(datos).hexdigest()
                version = g.get("catalog_version") or motor.catalogo._version_of(g)
                jid = db.juego_id(g["game_id"])
                previo = None if (t.forzar or not jid) else db.existente(jid, sha, version)
                if previo:
                    t.anotar(**base, estado="reutilizada", id=previo)
                else:
                    c = textos.comparar(g["game_id"], lang, datos, documento)
                    t.anotar(**base, estado="ok", id=c.id, counts=c.res.counts,
                             pares=c.res.pares, contado=True)
            except servicio.NoSeCompara as e:
                # El juego no publica ese idioma (o el CDN no respondió): no es un
                # documento malo, es un documento sin con qué comparar.
                motivo = "sin_revisar" if e.motivo in ("idioma_no_publicado", "cdn_no_responde") else "error"
                t.anotar(**base, estado=motivo, error=str(e))
            except Exception as e:  # noqa: BLE001 — un documento malo no corta la pasada
                log.warning("lote %s: %s (%s)", t.id, nombre, e)
                t.anotar(**base, estado="error", error=str(e))
            t.hechos += 1
        if t.estado != "cancelado":
            t.estado = "cancelado" if t.cancelar.is_set() else "terminado"
    except Exception as e:  # noqa: BLE001 — el fallo se cuenta en el estado del trabajo
        log.exception("lote %s: se cortó", t.id)
        t.estado, t.error = "error", str(e)
    finally:
        t.terminado = time.time()
        t.actual = ""


def iniciar(juegos=None, forzar=False):
    """Arranca una pasada. Devuelve el Trabajo (409 si ya hay una en curso)."""
    with _CANDADO:
        if any(t.estado in ("preparando", "en_curso") for t in _TRABAJOS.values()):
            raise RuntimeError("Ya hay una pasada completa en curso: cancélala antes de empezar otra.")
        t = Trabajo(juegos, forzar)
        _TRABAJOS[t.id] = t
    hilo = threading.Thread(target=_correr, args=(t,), name="lote-" + t.id, daemon=True)
    hilo.start()
    return t


def estado(tid):
    with _CANDADO:
        t = _TRABAJOS.get(tid)
    return t


def cancelar(tid):
    t = estado(tid)
    if t and t.estado in ("preparando", "en_curso"):
        t.cancelar.set()
        return True
    return False


def listar():
    with _CANDADO:
        return [t.a_dict() for t in _TRABAJOS.values()]
