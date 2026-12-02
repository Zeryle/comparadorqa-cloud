# -*- coding: utf-8 -*-
"""Los datos que se pasan entre las piezas del motor (M-12).

Dentro del motor el texto traducido se llama `tr` (vale para los 18 idiomas).
Fuera, las claves son las de siempre (`ja`, `doc_ja`, `game_ja`): las leen la
página, el baseline de `tests/regresion.py`, las fixtures y los informes. Por eso
cada tipo sale a dict con `to_dict()`, que es el ÚNICO sitio que escribe esas
claves, en el mismo orden que antes. Cambiarlas exige migrar todo eso a la vez.
"""
import dataclasses


@dataclasses.dataclass(frozen=True)
class Par:
    """Un par del documento: el inglés y su traducción, con la sección."""
    section: str
    en: str
    tr: str
    source: str = ""

    @classmethod
    def de_dict(cls, d):
        return cls(d["section"], d["en"], d["ja"], d.get("source", ""))

    def to_dict(self):
        return {"section": self.section, "en": self.en, "ja": self.tr,
                "source": self.source}


@dataclasses.dataclass(frozen=True)
class Entrada:
    """Un texto del juego: `id` es `<archivo>/<ruta>` y `lang` su idioma."""
    id: str
    file: str
    lang: str
    text: str

    def to_dict(self):
        return {"id": self.id, "file": self.file, "lang": self.lang, "text": self.text}


@dataclasses.dataclass(frozen=True)
class Fila:
    """Una fila del resultado de `compare()`."""
    section: str
    en: str
    doc_tr: str
    game_tr: str
    game_key: object
    status: str
    kind: str = ""

    def to_dict(self):
        return {"section": self.section, "en": self.en, "doc_ja": self.doc_tr,
                "game_ja": self.game_tr, "game_key": self.game_key,
                "status": self.status, "kind": self.kind}


@dataclasses.dataclass
class MetaFuente:
    """Lo que una fuente del CDN dice de lo que leyó. Los campos en None no
    salen en `to_dict()` (cada fuente llena los suyos); `avisos` sale solo si
    hay alguno, al final, como lo escribía `red._avisar`."""
    game_id: str
    game_version: str
    lang: str
    common_version: str = None
    game_tech: str = None
    url: str = None
    entries: int = None
    ruta_cache: str = None
    avisos: list = dataclasses.field(default_factory=list)

    _ORDEN = ("game_id", "game_version", "common_version", "game_tech", "lang", "url",
              "entries", "ruta_cache")

    def avisar(self, texto):
        """Agrega un aviso (M-04) sin repetirlo."""
        if texto not in self.avisos:
            self.avisos.append(texto)

    def to_dict(self):
        d = {k: getattr(self, k) for k in self._ORDEN if getattr(self, k) is not None}
        if self.avisos:
            d["avisos"] = list(self.avisos)
        return d
