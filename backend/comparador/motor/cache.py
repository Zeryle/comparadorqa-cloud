# -*- coding: utf-8 -*-
"""Memo en proceso con caducidad (`MemoTTL`), portado de ComparadorQA.

En el original este módulo también guardaba en disco los archivos del CDN; en
Cloud esa caché es PostgreSQL (`app/textos.py`), así que aquí solo queda el memo.
"""
import re
import threading
import time


class MemoTTL:
    """Memo con candado propio. `ttl` en segundos (None = no vence);
    `maximo`: al llenarse se vacía entero."""

    def __init__(self, ttl=None, maximo=None):
        self._lock = threading.Lock()
        self._d = {}
        self.ttl, self.maximo = ttl, maximo

    def get(self, clave, defecto=None):
        with self._lock:
            par = self._d.get(clave)
            if par is None or (self.ttl is not None and time.time() - par[0] >= self.ttl):
                return defecto
            return par[1]

    def put(self, clave, valor):
        with self._lock:
            if self.maximo and clave not in self._d and len(self._d) >= self.maximo:
                self._d.clear()
            self._d[clave] = (time.time(), valor)

    def clear(self):
        with self._lock:
            self._d.clear()


_FALTA = object()


def _slug(s):
    """Un trozo de nombre seguro: lo que no sea letra, cifra, `.`, `_` o `-` pasa a `_`."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", s)
