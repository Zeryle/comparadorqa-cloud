# -*- coding: utf-8 -*-
"""Drive en Cloud: el token, la lista de .docx y su descarga (portado del original).

Tres piezas, como en ComparadorQA:
  - `oauth.renovar`: refresh_token -> access token (lo único que se pide a Google
    aparte de Drive; aquí no hay canje de código ni service account).
  - `cliente.DriveClient`: peticiones a Drive v3 con renovación ante un 401.
  - `lista`: recorrer la carpeta y sus subcarpetas y quedarse con los .docx.

Todo con urllib y con el `fetch` inyectable: las pruebas no tocan la red.
"""
