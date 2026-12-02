"""Errores de entrada compartidos (en el original, el módulo de red del CDN)."""


class ArchivoDemasiadoGrande(ValueError):
    """Un miembro del .docx supera el tope descomprimido: no se lee entero."""
