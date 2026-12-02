# -*- coding: utf-8 -*-
"""Comparación: `compare` y la ubicación de cada texto del documento en el juego."""
import dataclasses
import difflib
import re
import unicodedata
from collections import Counter

from . import lector_docx, normalizacion, tipos


# Longitud mínima (normalizada) para aceptar un MATCH por "está dentro de un bloque
# multilínea". Sin piso, un texto de 2-3 caracteres coincide con cualquier bloque.
MIN_SUBSTR_MATCH = 8
# Estados que puede emitir compare(), en el orden fijo de tablas y JSON. Fuente
# única: tests/regresion.py la importa y FALLA si una corrida trae un estado que
# no está aquí (antes tenía su propia lista y un estado nuevo nacía invisible).
STATUSES = ("MATCH", "TYPO", "DIFF", "NOT_FOUND", "GAME_JA_MISSING", "GAME_ONLY")


def _containers(n_ja, n_ja_ns, ja_index, ja_index_ns):
    """Clave del bloque más corto que contiene el texto del documento, o None.
    Prueba primero con espacios exactos y después ignorándolos.
    Acepta índices cuyo valor es una clave O una lista de claves (colisión de
    norm); devuelve la primera clave del mejor contenedor."""
    for needle, index in ((n_ja, ja_index), (n_ja_ns, ja_index_ns)):
        if not needle:
            continue
        cands = [nk for nk in index if needle in nk]
        if cands:
            best = index[min(cands, key=len)]
            return best[0] if isinstance(best, list) else best
    return None


# Parecido mínimo para dar por UBICADO el texto del documento dentro del juego.
# Medido, no elegido a ojo: sobre los 12 documentos de 101 Lions, los 4 casos en
# que el texto SÍ está y difiere puntúan 0.75, 0.85, 0.93 y 0.98, y el grupo de
# control (el nombre del juego, que de verdad no está en el paquete) puntúa 0.00
# en los 12 idiomas. El corte va en medio de un hueco enorme.
MIN_UBICAR = 0.55
# Ancla mínima: sin esto, dos textos que comparten una palabra corta se "ubicarían"
# el uno en el otro.
MIN_ANCLA = 14


def _ubicar_en_juego(doc_raw, by_key, lang):
    """Ubica la línea del documento DENTRO de los textos del juego.

    Devuelve (clave, tramo, parecido) o (None, '', 0.0).

    Por qué hace falta: el juego parte cada regla en varias líneas físicas y agrupa
    varias reglas por bloque, así que NINGUNA entrada suelta equivale a una línea
    del documento. Y las claves posicionales (`rules[1].lines[0]`) no se
    corresponden entre idiomas: el bloque italiano trae una regla de más al
    principio, así que esa clave es "All symbols pay…" en inglés y "Le vincite
    scatter vengono aggiunte…" en italiano. Buscar por clave comparaba la línea
    del documento contra OTRA regla y concluía que el texto no existía.

    Se ancla en la subcadena común más larga y se recorta el tramo equivalente
    con `_segmento_en`, sobre el texto CRUDO (mapear posiciones desde el texto
    normalizado de vuelta al crudo desalineaba la ventana a mitad de palabra).

    La ventana NO se recorta a `len(doc_raw)`. El juego escribe más caracteres
    que el documento para lo mismo (`##sym_13.png##` = 14 contra `[SYMBOLS_13]`
    = 12), así que un corte al largo del documento se come el final de la frase:
    el juego dice "di posisi mana saja." y el informe mostraba "di posisi mana
    saj", que se lee como que al juego le falta el cierre. Peor que cosmético:
    ese tramo ES el que se compara, así que una línea idéntica salía DIFF.
    """
    if not doc_raw or len(doc_raw) < MIN_ANCLA:
        return (None, "", 0.0)
    n_doc = normalizacion.norm(doc_raw, lang)
    gramas = _gramas(doc_raw)
    mejor = (None, "", 0.0)
    mejor_orden = (False, 0.0)
    for k, langs in by_key.items():
        raw = langs.get(lang, "")
        if len(raw) < MIN_ANCLA or not _comparte_ancla(raw, gramas):
            continue
        tramo = _segmento_en(raw, doc_raw)
        if not tramo:
            continue
        r = difflib.SequenceMatcher(None, normalizacion.norm(tramo, lang), n_doc, autojunk=False).ratio()
        # Un tramo que CONTIENE visiblemente el texto del documento gana a uno
        # más parecido que no lo contiene: si el juego trae la línea dos veces
        # (G450 jpn: rules[13] idéntica, rules[2] con 、 y «または»), la copia
        # idéntica prueba que el texto está; elegir la otra fabricaba un DIFF.
        orden = (r >= MIN_UBICAR and normalizacion.visual_contenido(doc_raw, tramo), r)
        if orden > mejor_orden:
            mejor, mejor_orden = (k, tramo.strip(), r), orden
    return mejor


def _gramas(doc_raw):
    """Los tramos de MIN_ANCLA caracteres de `doc_raw` (ver `_comparte_ancla`)."""
    return {doc_raw[i:i + MIN_ANCLA] for i in range(len(doc_raw) - MIN_ANCLA + 1)}


def _comparte_ancla(raw, gramas):
    """¿`raw` y el documento comparten un tramo de MIN_ANCLA caracteres o más?

    Es exactamente `SequenceMatcher(None, raw, doc, autojunk=False)
    .find_longest_match(...).size >= MIN_ANCLA` (una subcadena común de 14 o más
    contiene una de 14), pero sin armar un SequenceMatcher por clave del juego
    y fila del documento (M-14): se busca cada tramo con `in`, que es C."""
    return any(g in raw for g in gramas)


def _segmento_en(raw, doc_raw):
    """Tramo de `raw` que corresponde a `doc_raw`, alineado por los bloques
    coincidentes (no por el largo del documento).

    Se toma el PRIMER y el ÚLTIMO bloque coincidente significativo para fijar
    inicio y fin dentro de `raw`. Recortar a `len(doc_raw)` a secas partía el
    tramo cuando el juego escribe MÁS caracteres que el documento para lo mismo:
    el doc dice `SYM_12` (6) y el juego `##sym_12.png##` (14), así que el preview
    salía cortado a mitad de token (`##sym_12.pn`) y le hacía creer a QA que al
    juego le faltaba el cierre `제외)`. Además `auditar.py` puntúa el parecido
    con este campo, así que un tramo cortado ensucia la evidencia del arnés.

    Se hace sobre texto CRUDO (mapear posiciones desde el normalizado desalinea).
    """
    if not raw or not doc_raw:
        return ""
    sm = difflib.SequenceMatcher(None, raw, doc_raw, autojunk=False)
    # bloques significativos: los de 1-2 chars son ruido (un espacio, una coma)
    blocks = [b for b in sm.get_matching_blocks() if b.size >= 3]
    if not blocks:
        m = sm.find_longest_match(0, len(raw), 0, len(doc_raw))
        if m.size == 0:
            return ""
        blocks = [m]
    blocks = _cadena_coherente(blocks)
    first, last = blocks[0], blocks[-1]
    # Lo que el documento trae ANTES del primer bloque y DESPUÉS del último se
    # repone en el juego contando UNIDADES, no caracteres: una plantilla es una
    # unidad aunque el documento la escriba `[MINOR_BONUS_ICON]` (18) y el juego
    # `##text_minor_bonus.png##` (24). Restar caracteres caía a mitad de imagen.
    ini = _retroceder_unidades(raw, first.a, _unidades(doc_raw[:first.b]))
    fin = _avanzar_unidades(raw, last.a + last.size,
                            _unidades(doc_raw[last.b + last.size:]))
    # El conteo es una estimación: el juego puede traer un espacio doble, una
    # palabra de más o tres plantillas donde el documento pone una. Se ajusta
    # al borde de línea («•») o de frase más cercano, sin comerse el núcleo
    # coincidente; si no hay borde cerca, al menos al borde de palabra.
    pre = doc_raw[:first.b]
    post = doc_raw[last.b + last.size:]
    # La tolerancia crece con lo que el documento trae fuera del núcleo: si el
    # núcleo ya empieza (o acaba) donde el documento, el borde es exacto y solo
    # se admite la viñeta pegada («• »), no la frase anterior entera.
    ini = _ajustar_inicio(raw, ini, first.a, 2 + 3 * len(pre.strip()))
    fin = _ajustar_fin(raw, fin, last.a + last.size, 2 + 3 * len(post.strip()))
    # no cortar una plantilla de símbolo a mitad: si el tramo deja un '##' sin
    # pareja, extender hasta cerrarla (es una imagen, no texto partido). Antes
    # se buscaba el cierre DESDE el propio '##' abierto, `find` lo devolvía a él
    # mismo y la guarda nunca alargaba nada. La paridad se mira sobre `raw`
    # entero: el '##' suelto puede ser un cierre cuyo inicio quedó ANTES del
    # tramo, y entonces lo que se mueve es el principio.
    tramo = raw[ini:fin]
    if tramo.count("##") % 2:
        suelto = ini + tramo.rfind("##")
        if raw.count("##", 0, suelto) % 2 == 0:       # abre una plantilla
            cierre = raw.find("##", suelto + 2)
            if cierre != -1:
                fin = max(fin, cierre + 2)
        else:                                         # cierra una abierta antes
            primero = ini + tramo.find("##")
            if raw.count("##", 0, primero) % 2:
                abre = raw.rfind("##", 0, primero)
                if abre != -1:
                    ini = min(ini, abre)
    tramo = raw[ini:fin].strip()
    # La viñeta es maquetación del juego, no texto: si el documento no la trae,
    # no entra al tramo (llegó a cambiar TYPO -> DIFF porque vis() la conserva).
    if not doc_raw.lstrip().startswith("•"):
        tramo = tramo.lstrip("•").lstrip()
    return tramo


# Una plantilla (imagen) cuenta como UNA unidad al alinear, se escriba como se
# escriba: `##sym_12.png##` en el juego, `[SYMBOL_12]`, `[SYMBOL_8a]` (familia
# con letra minúscula, G458) o `[MINOR_BONUS_ICON]` en el documento. El corchete
# tiene que tener forma de identificador (guion bajo, dígito o dos mayúsculas):
# `[inklusive]` o `[y compris]` son palabras y se alinean letra por letra.
_PLANTILLA_RE = re.compile(
    r"##[^#\s]+?##|\[[A-Za-z0-9_ ]*(?:_|\d|[A-Z]{2})[A-Za-z0-9_ ]*\]")


def _unidades(s):
    """Cuántas unidades tiene `s`: cada plantilla vale 1, cada carácter 1."""
    n, i = 0, 0
    for m in _PLANTILLA_RE.finditer(s):
        n += (m.start() - i) + 1
        i = m.end()
    return n + (len(s) - i)


def _retroceder_unidades(raw, pos, n):
    """Posición de `raw` que queda `n` unidades antes de `pos`."""
    plantillas = [(m.start(), m.end()) for m in _PLANTILLA_RE.finditer(raw, 0, pos)
                  if m.end() <= pos]
    while n > 0 and pos > 0:
        if plantillas and plantillas[-1][1] == pos:
            pos = plantillas.pop()[0]
        else:
            pos -= 1
        n -= 1
    return pos


def _avanzar_unidades(raw, pos, n):
    """Posición de `raw` que queda `n` unidades después de `pos`."""
    while n > 0 and pos < len(raw):
        m = _PLANTILLA_RE.match(raw, pos)
        pos = m.end() if m else pos + 1
        n -= 1
    return pos


# Donde empieza una regla dentro de un bloque unido: la viñeta, o lo que sigue
# a un fin de frase cuando lo que viene empieza en mayúscula (así «1. makaradan»
# no parte la frase). 。！？ cierran frase siempre.
_FIN_FRASE_RE = re.compile(r"[.!?](?=\s)|[。！？]")


def _abre_regla(raw, j):
    """¿En raw[j] empieza algo que puede ser una regla nueva?"""
    return j < len(raw) and (raw[j] in "•#[" or raw[j].isupper())


def _inicios_de_regla(raw):
    out = {0}
    for i, ch in enumerate(raw):
        if ch == "•":
            out.add(i)
    for m in _FIN_FRASE_RE.finditer(raw):
        j = m.end()
        while j < len(raw) and raw[j].isspace():
            j += 1
        if m.group() in "。！？" or _abre_regla(raw, j):
            out.add(j)
    return sorted(out)


def _finales_de_regla(raw):
    out = {len(raw)}
    for m in _FIN_FRASE_RE.finditer(raw):
        j = m.end()
        while j < len(raw) and raw[j].isspace():
            j += 1
        if m.group() in "。！？" or j >= len(raw) or _abre_regla(raw, j):
            out.add(m.end())
    for i, ch in enumerate(raw):
        if ch == "•":
            k = i
            while k > 0 and raw[k - 1].isspace():
                k -= 1
            out.add(k)
    return sorted(out)


def _en_plantilla(raw, pos):
    """Si `pos` cae dentro de una plantilla ##…##, su inicio; si no, None."""
    for m in _PLANTILLA_RE.finditer(raw):
        if m.start() < pos < m.end():
            return m.start()
        if m.start() >= pos:
            break
    return None


def _ajustar_inicio(raw, ini, nucleo, tol):
    """Lleva `ini` al inicio de regla más cercano que no pase del núcleo."""
    cands = [b for b in _inicios_de_regla(raw) if b <= nucleo and abs(b - ini) <= tol]
    if cands:
        return min(cands, key=lambda b: (abs(b - ini), -b))
    p = _en_plantilla(raw, ini)
    if p is not None:
        return p
    while 0 < ini < len(raw) and not raw[ini - 1].isspace() and not raw[ini].isspace() \
            and raw[ini - 1].isalnum() and ini > nucleo - tol:
        ini -= 1
    return ini


def _ajustar_fin(raw, fin, nucleo, tol):
    """Lleva `fin` al final de regla más cercano que no quede antes del núcleo."""
    cands = [b for b in _finales_de_regla(raw) if b >= nucleo and abs(b - fin) <= tol]
    if cands:
        return min(cands, key=lambda b: (abs(b - fin), b))
    while 0 < fin < len(raw) and raw[fin - 1].isalnum() and raw[fin].isalnum() \
            and fin < nucleo + tol:
        fin += 1
    return fin


def _cadena_coherente(blocks):
    """Los bloques coincidentes que de verdad pertenecen al mismo tramo.

    `get_matching_blocks` da la subsecuencia común más larga, y para
    maximizarla puede casar una palabra corta del documento con la misma
    palabra en OTRA línea del juego: en G468 tur, el `" ve "` de
    `[MINOR_BONUS_ICON] ve` casaba con el de `2, 3 ve 4`, la línea anterior, y
    el tramo arrancaba ahí. Se parte del bloque más largo (el ancla) y se
    agregan los vecinos solo si el hueco que los separa mide parecido en el
    juego y en el documento. La tolerancia cubre las plantillas, que el juego
    escribe más largas (`##text_minor_bonus.png##` 24 contra
    `[MINOR_BONUS_ICON]` 18)."""
    if len(blocks) < 2:
        return blocks
    k = max(range(len(blocks)), key=lambda i: blocks[i].size)
    cadena = [blocks[k]]
    for b in reversed(blocks[:k]):
        if _coherente(b, cadena[0]):
            cadena.insert(0, b)
    for b in blocks[k + 1:]:
        if _coherente(cadena[-1], b):
            cadena.append(b)
    return cadena


def _coherente(p, q):
    """¿El hueco entre los bloques `p` y `q` mide parecido en el juego y en el documento?"""
    g_raw = q.a - (p.a + p.size)
    g_doc = q.b - (p.b + p.size)
    return abs(g_raw - g_doc) <= max(12, g_doc * 0.6)


def best_match(n_doc, pool):
    cands = []
    for key, n, orig in pool:
        if n == n_doc:
            return (key, n, orig, 1.0)
        if n and len(n) >= 6:
            if n in n_doc or n_doc in n:
                # simétrico: penaliza la diferencia de largo. Con el denominador
                # anterior (len(n_doc)) esto daba 1.0 siempre que el EN del doc
                # fuera substring de una clave larga, anulando el umbral.
                cov = min(len(n), len(n_doc)) / max(len(n), len(n_doc), 1)
                if cov >= 0.55 and len(n) >= 8:
                    cands.append((key, n, orig, cov))
        if n and len(n) >= 10 and n_doc and len(n_doc) >= 10:
            r = difflib.SequenceMatcher(None, n, n_doc).ratio()
            if r >= 0.8:
                cands.append((key, n, orig, r))
    if not cands:
        return None
    cands.sort(key=lambda c: -c[3])
    return cands[0]


# ---------------- compare() y sus piezas (M-06) ----------------
# Cada pieza recibe lo que necesita y devuelve un resultado: (estado, texto del
# juego, clave, tipo). El criterio de MATCH sigue SOLO en `visual_igual` y
# `visual_contenido` (normalizacion).


@dataclasses.dataclass(frozen=True)
class _Juego:
    """Los textos del juego en el idioma pedido, indexados para buscar.

    `exacto`: norm(texto) -> [claves]. Es una LISTA y no una clave única porque
    dos textos distintos pueden compartir norm (misma frase con dos grafías,
    p.ej. "WILD - X" y "wild – X"): con clave única la primera ganaba y un
    documento que decía EXACTAMENTE la segunda salía TYPO falso. Al resolver se
    elige la clave que de verdad coincide (`_mejor_hit`).

    `sin_esp`: lo mismo SIN espacios. El juego parte cada regla en varias líneas
    y al unirlas hay que reponer un separador que el JSON no guarda; ninguna
    elección acierta siempre (el corte puede caer en medio de una palabra o entre
    dos). Como una diferencia de solo espacios ya es MATCH por decisión del
    usuario (2026-08-28), este índice cierra ese hueco para los 18 idiomas de
    una vez, en lugar de tener una regla de partido distinta por idioma.

    `sin_img`: de RESPALDO, sin el nombre de las imágenes (regla de QA
    2026-09-25: que el documento llame `[SYMBOL_MASK_ON]` a lo que el juego
    llama `##drum.png##` no es un error). Solo se consulta si los otros fallan
    y solo vale con UNA clave: dos líneas vecinas que solo se distinguen por la
    imagen (Grand/Major) no se confunden. Vacío en modo estricto.

    `en_pool`: (clave, norm, texto) de los textos en inglés del juego, para
    buscar por el inglés del documento cuando el idioma no aparece.
    """
    by_key: dict
    lang: str
    estricto: bool
    en_pool: list
    exacto: dict
    sin_esp: dict
    sin_img: dict

    def texto(self, clave):
        return self.by_key[clave].get(self.lang, "")


def _por_clave(entries):
    """{clave: {idioma: texto}}; la clave es el `id` sin el archivo."""
    by_key = {}
    for e in entries:
        k = e["id"].split("/", 1)[1] if "/" in e["id"] else e["id"]
        by_key.setdefault(k, {})[e["lang"]] = e["text"]
    return by_key


def _pool_ingles(by_key):
    pool = []
    for k in sorted(k for k, v in by_key.items() if "eng" in v):
        en_txt = by_key[k].get("eng", "")
        if lector_docx.EN_RE.search(en_txt) and normalizacion.is_text_entry(k, en_txt):
            pool.append((k, normalizacion.norm(en_txt), en_txt))
    return pool


def _indices(by_key, lang, estricto):
    """Los tres índices del texto del juego (ver `_Juego`)."""
    exacto, sin_esp, sin_img = {}, {}, {}
    for k, langs in by_key.items():
        jt = langs.get(lang, "")
        if jt:
            n = normalizacion.norm(jt, lang)
            exacto.setdefault(n, []).append(k)
            sin_esp.setdefault(normalizacion._nosp(n), []).append(k)
            if not estricto:
                sin_img.setdefault(normalizacion._nosp(normalizacion._norm_veredicto(jt, lang)),
                                   []).append(k)
    return exacto, sin_esp, sin_img


def _juego(entries, lang, estricto):
    by_key = _por_clave(entries)
    return _Juego(by_key, lang, estricto, _pool_ingles(by_key),
                  *_indices(by_key, lang, estricto))


def _sim(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio() if (a and b) else 0.0


def _tipo_typo(d, g, lang):
    """Qué clase de diferencia tipográfica hay entre dos textos."""
    if normalizacion._solo_caso(d, g, lang):
        return "MAYÚSCULAS/MINÚSCULAS"
    d, g = normalizacion.vis(d), normalizacion.vis(g)
    if d.lower() == g.lower():
        return "MAYÚSCULAS/MINÚSCULAS"
    if unicodedata.normalize("NFKC", d) == unicodedata.normalize("NFKC", g):
        return "TIPOGRAFÍA (ancho completo / katakana media-ancho)"
    return "TIPOGRAFÍA"


def _no_igual(d, g, lang, en_bloque=False):
    """(estado, tipo) de dos textos que NO se ven iguales.

    Una imagen ausente o cambiada es CONTENIDO: DIFERENCIA, nunca TIPOGRAFÍA.
    Sin esto, con el modo estricto de símbolos un `[SYMBOL_13]` contra
    `##sym_13d.png##` con el texto idéntico salía «MAYÚSCULAS/MINÚSCULAS» (G249
    fra, corpus 2026-09-25): `_solo_caso` compara sobre `vis()`, que no ve las
    imágenes."""
    if normalizacion._falta_imagen(d, g, en_bloque):
        return "DIFF", ""
    return "TYPO", _tipo_typo(d, g, lang)


def _mejor_hit(cands, doc_raw, juego):
    """Entre las claves que comparten norm (colisión del índice), la que de
    verdad dice lo mismo que el documento; si ninguna coincide visualmente, la
    primera (entonces sí es TIPOGRAFÍA genuina, no un falso positivo)."""
    for c in cands:
        t = juego.texto(c)
        if t and (t == doc_raw or normalizacion.vis(t) == normalizacion.vis(doc_raw)
                  or normalizacion.only_ws_diff(doc_raw, t)):
            return c
    return cands[0]


def _buscar(doc, en, juego):
    """Dónde está el texto del documento: (claves del índice, clave de bloque,
    coincidencia por inglés); solo una de las tres viene llena, en ese orden.

    Primero exacto y, si no, ignorando espacios. Después dentro de un bloque
    (reglas multilínea). Después sin nombres de imagen: tras buscar con los
    nombres en líneas Y bloques, para que gane la línea de mismo nombre si el
    juego trae la frase dos veces (G304 rus: sym_13 en un bloque y sym_12
    suelta), y antes del inglés: una línea que solo se llama distinto (G468
    «Jeder [SYMBOL_DRUM_ON]…» contra «##drum.png##») iba al anexo como «no está
    en el juego» y escondía su diferencia. Por último, por el inglés."""
    lang = juego.lang
    n_tr = normalizacion.norm(doc, lang)
    n_ns = normalizacion._nosp(n_tr)
    claves = juego.exacto.get(n_tr)
    if not claves and n_ns:
        claves = juego.sin_esp.get(n_ns)
    if claves:
        return claves, None, None
    if n_tr and len(n_tr) >= MIN_SUBSTR_MATCH:
        k_blq = _containers(n_tr, n_ns, juego.exacto, juego.sin_esp)
        if k_blq:
            return None, k_blq, None
    if n_tr and juego.sin_img:
        cands = juego.sin_img.get(normalizacion._nosp(normalizacion._norm_veredicto(doc, lang))) or []
        if len(cands) == 1:
            return cands, None, None
    return None, None, best_match(normalizacion.norm(en), juego.en_pool)


def _resolver_por_indice(doc, claves, juego):
    """El texto está en el índice: MATCH si se ve igual; si no, tipografía o
    diferencia (mismo contenido, se ve distinto)."""
    key = _mejor_hit(claves, doc, juego)
    tr = juego.texto(key)
    if normalizacion.visual_igual(doc, tr):
        return "MATCH", tr, key, ""
    st, kd = _no_igual(doc, tr, juego.lang)
    return st, tr, key, kd


def _resolver_por_bloque(doc, k, juego):
    """El texto está dentro del bloque `k` (reglas multilínea).

    Estar dentro de un bloque NO exime de la comparación visual: antes esto
    declaraba MATCH sin mirar vis() y escondía diferencias reales (decisión
    02-09: el guion/la mayúscula distinta se reportan). Se decide por CONTENCIÓN
    VISIBLE (sin espacios), no por una ventana de texto crudo del largo del
    documento: alinear por subcadena común cortaba los tokens de símbolo
    (##sym_1.png##) a mitad y producía TYPO falsos. Si lo que el jugador VE del
    documento está en el bloque -> MATCH; si no, hay una diferencia visible ->
    severidad. El texto del juego es el tramo del bloque que corresponde."""
    raw = juego.texto(k)
    if normalizacion.visual_contenido(doc, raw):
        return "MATCH", _segmento_en(raw, doc) or raw[:60], k, ""
    seg = _segmento_en(raw, doc) or doc
    st, kd = _no_igual(doc, seg, juego.lang, en_bloque=True)
    return st, seg, k, kd


def _resolver_por_ingles(doc, key, juego):
    """El idioma no aparece; se compara contra la clave cuyo INGLÉS coincide."""
    lang = juego.lang
    tr = juego.texto(key)
    if not tr:
        return "GAME_JA_MISSING", "", key, ""
    nv_tr = normalizacion._norm_veredicto(tr, lang)
    nv_doc = normalizacion._norm_veredicto(doc, lang)
    if normalizacion.norm(tr, lang) == normalizacion.norm(doc, lang) or nv_tr == nv_doc:
        # La segunda condición: lo único que cambia además del nombre de las
        # imágenes es puntuación (G468 kmb, una coma): TIPOGRAFÍA, igual que con
        # los mismos nombres.
        if normalizacion.visual_igual(doc, tr):
            return "MATCH", tr, key, ""
        st, kd = _no_igual(doc, tr, lang)
        return st, tr, key, kd
    if normalizacion.visual_igual(doc, tr):
        return "MATCH", tr, key, ""          # solo espacio de plantilla
    if _sim(nv_tr, nv_doc) >= 0.85:
        # Si lo único que cambia es la capitalización, es tipografía y no una
        # diferencia de contenido: reportarlo como DIFF le da a QA una severidad
        # que no corresponde (pasaba en turco por la ı). `_solo_caso` también
        # compara sobre `vis()`, que borra las plantillas: sin el conteo, "al
        # juego le falta la imagen" se etiquetaba como capitalización y perdía
        # su severidad.
        if normalizacion._mismas_plantillas(doc, tr) and normalizacion._solo_caso(doc, tr, lang):
            return "TYPO", tr, key, "MAYÚSCULAS/MINÚSCULAS"
        return "DIFF", tr, key, ""           # casi igual: diferencia real
    return "NOT_FOUND", "", key, ""


def _rescatar_ubicando(doc, res, juego):
    """Antes de declarar que el texto NO ESTÁ, buscarlo de verdad.

    Decir "no está en el juego" cuando en realidad está y difiere manda a QA a
    buscar la cosa equivocada; los 4 casos reales de los 12 documentos eran de
    ese tipo (inglés sin traducir en fra/ita, una letra faltante en vie, la
    plantilla del símbolo ausente en kmb). Ver `_ubicar_en_juego`.

    El mismo rescate aplica a un DIFF/TYPO decidido por CLAVE: las claves
    posicionales no se corresponden entre idiomas. En g195/ido la clave
    `rules[1].lines[3]` es la frase entera en inglés pero en indonesio el juego
    la parte en dos líneas ("…hadiahnya akan" + "digandakan."), así que el
    veredicto se tomaba contra MEDIA FRASE y salía DIFF con una evidencia
    cortada. Solo se corrige a MATCH si el texto del documento está VISIBLEMENTE
    completo en el otro tramo: una diferencia real no pasa esa prueba, así que
    esto no esconde nada."""
    status, _found, _key, kind = res
    lang = juego.lang
    if status not in ("NOT_FOUND", "DIFF", "TYPO") or not normalizacion.norm(doc, lang):
        return res
    k_ub, tramo, r_ub = _ubicar_en_juego(doc, juego.by_key, lang)
    if r_ub < MIN_UBICAR:
        return res
    completo = normalizacion.visual_contenido(doc, tramo)
    if status != "NOT_FOUND":
        return ("MATCH", tramo, k_ub, "") if completo else res
    # Misma regla de severidad que la rama de bloque: se decide por CONTENCIÓN
    # VISIBLE. Sin este caso, un texto idéntico una vez canonicalizada la
    # plantilla del símbolo salía TYPO «MAYÚSCULAS/MINÚSCULAS» sin ninguna
    # mayúscula distinta, porque `_solo_caso` da True cuando los dos son iguales.
    mismos_simbolos = normalizacion._mismas_plantillas(doc, tramo)
    if completo:
        return "MATCH", tramo, k_ub, kind
    if (mismos_simbolos and not juego.estricto
            and normalizacion._nosp(normalizacion.norm(doc, lang))
            != normalizacion._nosp(normalizacion.norm(tramo, lang))
            and normalizacion._nosp(normalizacion._norm_veredicto(doc, lang))
            == normalizacion._nosp(normalizacion._norm_veredicto(tramo, lang))):
        # Solo cambia el NOMBRE de las imágenes (regla de QA 2026-09-25) y,
        # quizá, puntuación o mayúsculas: el mismo veredicto que con los nombres
        # del juego, TIPOGRAFÍA.
        st, kd = _no_igual(doc, tramo, lang)
        return st, tramo, k_ub, kd
    if mismos_simbolos and normalizacion._solo_caso(doc, tramo, lang):
        # `_solo_caso` compara sobre `vis()`, que BORRA las plantillas: sin la
        # guarda, "al juego le falta ##sym_12.png##" se etiquetaba como
        # capitalización y perdía su severidad. Una imagen ausente es un DIFF.
        return "TYPO", tramo, k_ub, "MAYÚSCULAS/MINÚSCULAS"
    return "DIFF", tramo, k_ub, kind


def _fila_del_par(par, juego):
    """La `Fila` de un `Par` del documento."""
    doc = par.tr
    claves, k_blq, hit = _buscar(doc, par.en, juego)
    if claves and normalizacion.norm(doc, juego.lang):
        res = _resolver_por_indice(doc, claves, juego)
    elif k_blq:
        res = _resolver_por_bloque(doc, k_blq, juego)
    elif hit:
        res = _resolver_por_ingles(doc, hit[0], juego)
    else:
        res = ("NOT_FOUND", "", None, "")
    status, found, key, kind = _rescatar_ubicando(doc, res, juego)
    return tipos.Fila(par.section, par.en, doc, found, key, status, kind)


def _filas_game_only(juego, pares):
    """Pares internos del juego (inglés + idioma) que el documento no trae."""
    en_doc = {normalizacion.norm(p.en) for p in pares}
    out = []
    for key, langs in juego.by_key.items():
        en_txt, tr = langs.get("eng", ""), langs.get(juego.lang, "")
        if not en_txt or not tr or not lector_docx.EN_RE.search(en_txt) \
                or not normalizacion.is_text_entry(key, en_txt):
            continue
        if normalizacion.norm(en_txt) not in en_doc:
            out.append(tipos.Fila("GAME_ONLY", en_txt, "", tr, key, "GAME_ONLY"))
    return out


def _fila_nombre_juego(entries, pares, lang):
    """La `Fila` del nombre del juego, o None si no hay `gamename.json` (solo el
    modo CDN lo trae, vía `extract()`).

    Se lee de `entries`, que YA está acotado al juego pedido. Antes se releía
    cache/ buscando cualquier "*_gamename.json": con varios juegos cacheados
    eso mostraba el nombre de OTRO juego sin avisar. Del documento, el nombre es
    la entrada más corta."""
    if not any(e.get("file") == "gamename.json" for e in entries):
        return None
    gname = next((e["text"] for e in entries if e.get("file") == "gamename.json"
                  and lang in e["id"].split("/")), "")
    cands = [p.en for p in pares if 2 <= len(p.en) <= 40]
    doc_name = ""
    if cands:
        doc_name = next((p.tr for p in pares if p.en == min(cands, key=len)), "")
    if not doc_name:
        return None
    # Mismo criterio de MATCH que el resto del motor (`visual_igual`): antes se
    # comparaba por `norm()`, que es el ÍNDICE (decide dónde está el texto) y
    # esconde mayúsculas, guion contra raya y ancho completo, tres diferencias
    # que en cualquier otra fila se reportan.
    kind = ""
    if gname and normalizacion.visual_igual(doc_name, gname):
        status = "MATCH"
    elif gname and normalizacion.norm(gname, lang) == normalizacion.norm(doc_name, lang):
        status, kind = "TYPO", _tipo_typo(doc_name, gname, lang)
    elif gname:
        status = "DIFF"
    else:
        status = "GAME_JA_MISSING"
    return tipos.Fila("NOMBRE_DEL_JUEGO", "Game name", doc_name, gname, "gamename.json",
                      status, kind)


def compare(entries, pairs, lang):
    """Compara los pares del documento con los textos del juego en `lang`.

    Devuelve {counts, results, meta}: una fila por par del documento, las de
    GAME_ONLY (lo que el juego trae y el documento no) y la del nombre del
    juego si la fuente lo trae."""
    estricto = normalizacion.simbolo_estricto()
    juego = _juego(entries, lang, estricto)
    pares = [tipos.Par.de_dict(dp) for dp in pairs]
    filas = [_fila_del_par(p, juego) for p in pares] + _filas_game_only(juego, pares)
    nombre = _fila_nombre_juego(entries, pares, lang)
    results = [f.to_dict() for f in filas + ([nombre] if nombre else [])]
    cnt = Counter(r["status"] for r in results)
    # `meta.simbolo_estricto`: el modo cambia veredictos, así que queda escrito (M-08).
    return {"counts": dict(cnt), "results": results, "meta": {"simbolo_estricto": estricto}}
