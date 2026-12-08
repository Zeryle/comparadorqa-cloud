"""Configuración del motor desde variables de entorno (12-factor).

En ComparadorQA original esto lee `config.local` y unas 40 variables; aquí el
motor solo necesita estas. Las direcciones del proveedor (demo y CDN) NO tienen
valor por defecto: el repositorio es público, y sin ellas el sistema trabaja con
los juegos importados en PostgreSQL.
"""
import dataclasses
import functools
import os


@dataclasses.dataclass(frozen=True)
class Config:
    max_docx_xml: int          # tope del XML descomprimido de un .docx (bytes)
    simbolo_estricto: bool     # "N°" y "Nº" cuentan como distintos
    demo_url: str = ""         # QA_DEMO_URL: base del demo (catálogo /demopage y /loadgame)
    cdn_url: str = ""          # QA_CDN_URL: host del CDN con los textos publicados
    demo_player: str = ""      # QA_DEMO_PLAYER: playerid de la página loadgame
    max_descarga: int = 64 * 1024 * 1024   # tope de una descarga HTTP (bytes)
    memo_ttl: int = 900        # segundos que se recuerda una respuesta del demo
    catalogo_ttl: int = 900    # segundos que vale el catálogo del demo (0 = no caduca)
    drive_token: str = ""      # QA_DRIVE_TOKEN: ruta al JSON del token (solo lectura)
    drive_docx_folder: str = ""   # QA_DRIVE_DOCX_FOLDER: id de la carpeta de documentos
    drive_api: str = "https://www.googleapis.com"       # QA_DRIVE_API (las pruebas la apuntan)
    drive_token_url: str = "https://oauth2.googleapis.com/token"   # QA_DRIVE_TOKEN_URL
    drive_ttl: int = 300       # QA_DRIVE_TTL: segundos que vale la lista de Drive

    @property
    def drive_activo(self):
        """True con token y carpeta: sin las dos, la sección Drive no aparece."""
        return bool(self.drive_token and self.drive_docx_folder)

    @property
    def cdn_activo(self):
        """True con demo y CDN configurados: el catálogo y los textos salen de ahí."""
        return bool(self.demo_url and self.cdn_url)


def _entero(nombre, defecto):
    try:
        return max(0, int(os.environ.get(nombre, defecto)))
    except ValueError:
        return defecto


@functools.lru_cache(maxsize=1)
def get_config():
    return Config(
        max_docx_xml=_entero("QA_MAX_DOCX_XML", 16 * 1024 * 1024),
        simbolo_estricto=os.environ.get("QA_SIMBOLO_NUMERO_ESTRICTO", "0") == "1",
        demo_url=os.environ.get("QA_DEMO_URL", "").strip().rstrip("/"),
        cdn_url=os.environ.get("QA_CDN_URL", "").strip().rstrip("/"),
        demo_player=os.environ.get("QA_DEMO_PLAYER", "").strip(),
        max_descarga=_entero("QA_MAX_DESCARGA", 64 * 1024 * 1024),
        memo_ttl=_entero("QA_MEMO_TTL", 900),
        catalogo_ttl=_entero("QA_CATALOGO_TTL", 900),
        drive_token=os.environ.get("QA_DRIVE_TOKEN", "").strip(),
        drive_docx_folder=os.environ.get("QA_DRIVE_DOCX_FOLDER", "").strip(),
        drive_api=os.environ.get("QA_DRIVE_API", "https://www.googleapis.com").strip().rstrip("/"),
        drive_token_url=os.environ.get("QA_DRIVE_TOKEN_URL",
                                       "https://oauth2.googleapis.com/token").strip(),
        drive_ttl=_entero("QA_DRIVE_TTL", 300),
    )
