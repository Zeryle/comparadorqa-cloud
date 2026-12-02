"""Configuración del motor desde variables de entorno (12-factor).

En ComparadorQA original esto lee `config.local` y unas 40 variables; aquí el
motor solo necesita dos.
"""
import dataclasses
import functools
import os


@dataclasses.dataclass(frozen=True)
class Config:
    max_docx_xml: int          # tope del XML descomprimido de un .docx (bytes)
    simbolo_estricto: bool     # "N°" y "Nº" cuentan como distintos


@functools.lru_cache(maxsize=1)
def get_config():
    return Config(
        max_docx_xml=int(os.environ.get("QA_MAX_DOCX_XML", 16 * 1024 * 1024)),
        simbolo_estricto=os.environ.get("QA_SIMBOLO_NUMERO_ESTRICTO", "0") == "1",
    )
