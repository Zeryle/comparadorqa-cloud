# -*- coding: utf-8 -*-
"""Normalización y criterio visual: `norm`, `vis`, plantillas de símbolo y
`visual_igual`/`visual_contenido` (el ÚNICO criterio de MATCH)."""
import re
import unicodedata
from collections import Counter

from .. import config as _config


def simbolo_estricto():
    """¿Exigir el mismo número de símbolo? `QA_SIMBOLO_NUMERO_ESTRICTO=1`. Ver
    el porqué junto a `_emparejar_plantillas`; `compare()` lo deja en `meta`."""
    return _config.get_config().simbolo_estricto


# ---------------- Comparación ----------------
# Caracteres invisibles que NO son texto. Aunque Unicode clasifique a los selectores
# de variación como marca (categoría Mn), no se ven: conservarlos haría que dos
# textos idénticos a la vista no coincidieran. Hoy no aparecen en ninguno de los 18
# paquetes de idioma ni en los 12 documentos de 101 Lions — van por prevención, y
# `vis()` ya descarta los zero-width por el mismo motivo.
_INVISIBLES = frozenset(
    [0x200b, 0x200c, 0x200d, 0x00ad, 0xfeff, 0x034f] + list(range(0xfe00, 0xfe10)))
_KEEP_CACHE = {}


def _keep_char(c):
    """El carácter si es parte del texto, ' ' si no. Cacheado (norm se llama mucho).

    Conserva letras, MARCAS y números (categorías Unicode L*, M*, N*) más el guion
    bajo, que hace falta para la forma canónica `symbol_12`.

    Antes esto era una clase de caracteres con `\\w` más una lista de rangos por
    script (kana, CJK, khmer, cirílico). El problema: `\\w` NO incluye las marcas
    combinantes, y el tailandés no tenía rango propio en esa lista, así que perdía
    sus 12 signos de vocal y tono — 'ระบบจะจ่ายเงินให้' quedaba como
    'ระบบจะจ ายเง นให ' y la comparación de ese idioma trabajaba sobre texto
    mutilado (dos textos distintos podían reducirse al mismo esqueleto y salir
    MATCH). Decidir por categoría en vez de por lista de rangos arregla tailandés y
    deja de romperse con el próximo script que entre al proyecto.
    """
    v = _KEEP_CACHE.get(c)
    if v is None:
        # Los placeholders \x01 (decimal) y \x02 (rango) los pone norm() para
        # que el punto/guion entre dos dígitos sobreviva al borrado de puntuación
        # y se restaure al final; no existen en el texto real (NFKC no los genera).
        v = c if ((c in ("\x01", "\x02") or c == " " or c == "_"
                   or unicodedata.category(c)[0] in ("L", "M", "N"))
                  and ord(c) not in _INVISIBLES) else " "
        _KEEP_CACHE[c] = v
    return v


def norm(s, lang=None):
    """Forma canónica para comparar. `lang` solo cambia una cosa: el turco.

    En turco 'I' mayúscula es ambigua: a veces viene de 'ı' (SATIRLAR, mayúscula
    turca correcta) y a veces de 'i' (ÖZELLIĞI, mayusculizado con reglas
    invariantes). Los documentos de GMW traen las dos formas EN EL MISMO archivo,
    así que ninguna regla de minusculización sirve para las dos y las filas turcas
    no coincidían en el índice: terminaban como DIFERENCIA de contenido cuando el
    ruso, con exactamente la misma combinación (guion + capitalización), salía
    TIPOGRAFÍA. Era una inconsistencia de severidad entre idiomas.

    Igualar 'ı' con 'i' acá NO esconde nada, porque el índice solo decide DÓNDE
    está el texto: para declarar MATCH se comparan después los textos visibles
    (`vis`), que no igualan nada. Un error ortográfico turco real ('satirlar' por
    'satırlar') sigue saliendo reportado como TIPOGRAFÍA, con la letra marcada en
    el diff. Lo único que cambia es la severidad, que pasa a ser la correcta.
    """
    s = unicodedata.normalize("NFKC", s or "")
    s = s.lower()
    if lang == "tur":
        s = s.replace("ı", "i").replace("̇", "")
    s = re.sub(r"\[([^\]]+)\]", r"\1", s)
    s = re.sub(r"#+", "", s)                    # plantillas ##sym_12.png##
    # canonicalizar símbolos: sym_12.png / [SYMBOL_12] / sym_12 -> symbol_12.
    # Forma canónica: SIEMPRE " symbol_12 " (espacios fijos) — el espacio que
    # rodee la plantilla es cosmético (es una imagen), así que doc y juego se
    # igualan sin importar si el template viene pegado o no a la palabra.
    #
    # El identificador NO es solo numérico: la familia de scatter de G458 es
    # `sym_8a/8b/8c` y el documento la escribe `[SYMBOL_8a]`. Con un `(\d+)` la
    # letra quedaba fuera del token y el `.png` se pegaba a ella
    # (`symbol_8 apng` contra `symbol_8 a`), así que dos textos idénticos salían
    # DIFF: en G458 la regla principal aparecía como diferencia en 9 de los 14
    # idiomas. Se captura el identificador COMPLETO (dígitos + sufijo de letra),
    # con lo que `sym_8a` y `sym_8b` siguen siendo distintos entre sí: esto
    # iguala NOTACIONES, no símbolos. El plural del documento (`SYMBOLS_1`) se
    # absorbe con la `s` opcional; los nombres que de verdad difieren
    # (`[MINI_BONUS_ICON]` contra `##text_mini_bonus.png##`) siguen reportados.
    s = re.sub(r"(\s*)((?:sym(?:bol)?s?_?)(\d+[a-z]?))(?:\s*\.(?:png|jpe?g|webp))?\s*",
               lambda m: " symbol_" + m.group(3) + " ", s, flags=re.I)
    # Quitar la puntuación que DECORA o separa, pero conservar el '.' y el guion
    # SOLO cuando van entre dos dígitos (decimal "2.5" y rango "1-50"). Antes se
    # borraban siempre y el borrado pegaba los tokens: norm('x2.5')==norm('x25')
    # y norm('1-50 LINES')==norm('150 LINES'), o sea que un multiplicador diez
    # veces mayor o un rango distinto colapsaban en el índice y salían como
    # TIPOGRAFÍA (gris, decisión ADR 0003) cuando son diferencias de contenido.
    # Se marcan con un placeholder que _keep_char convertirá en espacio y se
    # restauran después (un '.'/'-' numérico suelto dentro del texto también lo
    # borraría _keep_char, que solo conserva L/M/N/guion-bajo).
    s = re.sub(r"(?<=\d)[.\-\u2013](?=\d)", lambda m: "\x01" if m.group(0) == "." else "\x02", s)
    s = re.sub(r"[*\-–—•·●▪□・、。.]", "", s)
    s = "".join(map(_keep_char, s))
    s = s.replace("\x01", ".").replace("\x02", "-")
    return re.sub(r"\s+", " ", s).strip()


def is_text_entry(key, orig):
    k, o = (key or "").lower(), (orig or "").lower()
    if "font" in k or "cc.color" in o or "cc.size" in o:
        return False
    if re.search(r"\.(png|jpe?g|plist|ttf|otf|woff2?|json)$", o):
        return False
    if re.fullmatch(r"[\d,.\-() ]+", o):
        return False
    return True


def n_simbolos(s):
    """Cuántas plantillas de imagen trae el texto.

    `vis()` las borra a propósito (la imagen no es texto visible), así que una
    plantilla AUSENTE es invisible para cualquier comparación hecha sobre
    `vis()`. Ese es justo el defecto kmb real: el texto coincide palabra por
    palabra y al paquete le falta `##sym_12.png##` en la regla SCATTER. Contarlas
    aparte es lo que impide que ese ticket se pierda.

    Cuenta EXACTAMENTE lo que `vis()` borra (`_tokens_plantilla`). Antes solo
    contaba los corchetes que llevaban «sym», y los documentos nombran las
    imágenes de jackpot sin esa palabra (`[GRAND_JACKPOT_ICON]`, 1789 usos en
    582 documentos): una imagen ausente daba 0 = 0 y salía MATCH.
    """
    return len(_tokens_plantilla(s))


# --- Plantillas de imagen: qué cuenta como una y cuándo dos son la misma ----
# Las tres formas que `vis()` borra, en el orden en que las borra y con las
# MISMAS expresiones (si difieren, el conteo deja de ser guarda de `vis()`).
_TOK_HASH_RE = re.compile(r"##[^#]+##")
# Sin `[` dentro: un corchete que abre y no cierra (`[SYMBOL_13c심볼이 … 또는
# [SYMBOL_13c]`, G441 krs) se tragaba todo hasta el siguiente `]` como UNA
# plantilla y `vis()` borraba el texto de en medio.
_TOK_BR_RE = re.compile(r"\[[^\[\]]+\]")
# Forma DESNUDA de un símbolo: `sym_12` (khmer) y también `SYMBOL_1b` /
# `SYMBOLS_1`, como la escribe la columna inglesa de varios documentos
# («when SYMBOL_1b, SYMBOL_1C appears»). Con solo `sym_?\d+`, `SYMBOL_1b` no
# era imagen: contaba 0 contra el `##sym_1b.png##` del juego y un corchete roto
# (`SYMBOL_12]`, `[SYMBOL_13 tersebar`) se leía como imagen AUSENTE (190 filas
# del corpus pasaban a DIFERENCIA con el juego correcto). La forma larga exige
# el guion bajo para no comerse texto («symbol 5»). `vis()` usa ESTA misma
# expresión: lo que se borra y lo que se cuenta tienen que ser lo mismo.
# La forma corta NO lleva límite por delante: el documento pega a veces la
# palabra y el símbolo (`o símbolosym_12`, G204 por) y sigue siendo la imagen.
# La letra final solo se toma si no sigue otra (`sym_12abc` -> `sym_12`).
# Tercera forma: el nombre de un icono cuyo corchete ABRE y no cierra
# (`[MINI_BONUS_ICON μπορούν`, G468 ell/ita). Sigue siendo la imagen y el «[»
# queda como texto visible: es un defecto de marcado del documento
# (TIPOGRAFÍA), no un símbolo que le sobre al juego. Sin esto el documento
# contaba 1 imagen contra 2 y la fila salía «texto diferente».
_TOK_BARE_RE = re.compile(
    r"(?i)(?:sym_?|(?<![a-z])symbols?_)\d+(?:[a-z](?![a-z]))?(?:\.(?:png|jpe?g|webp))?"
    r"|(?<=\[)(?-i:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)(?![\]\w])")
# Símbolo numerado, en inglés y en los nombres que los traductores escribieron
# en su idioma (`[SIMBOL_9]`, `[SÍMBOLO_13]`, `[СИМВОЛ_9]`). La letra final
# forma parte del identificador (`sym_8a` ≠ `sym_8b`), igual que en `norm()`.
_SIM_ID_RE = re.compile(
    r"(?i)(?<![a-z])(?:sym(?:bol)?s?|simbol[oe]?s?|símbolos?|sembol|символ)"
    r"[_ ]?(\d+[a-z]?)(?![a-z0-9])")
# Nivel de jackpot: el documento escribe `[GRAND_JACKPOT_ICON]` o
# `[MINI_BONUS_ICON]` y el juego `##text_grand_jackpot.png##`,
# `##text_mini_jackpot_match.png##` o `##text_grand.png##`. Es la MISMA imagen
# (confirmado por el equipo de QA, 2026-09-25): lo que la identifica es el nivel.
_JP_NIVEL_RE = re.compile(r"(?i)(?<![a-z])(grand|major|minor|mini)(?![a-z])")

# ¿Un corchete es una IMAGEN o TEXTO? Medido el 2026-09-25 sobre los 3135
# documentos del corpus, con la columna INGLESA del propio documento como guía:
# - `[SYMBOL_12]`, `[GRAND_JACKPOT_ICON]`, `[SYMBOL_STAR_ON]`, `[5 x SEVEN’S]`,
#   `[シンボル_X]`, `[메이저 잭팟 아이콘]`: el inglés trae la imagen en ese sitio
#   y el juego pone `##….png##`. Son imágenes.
# - `[inklusive] / [außer]`, `[y compris] / [sauf]`, `[bao gồm] / [ngoại trừ]`,
#   `[hariç]`, `[제외한]`, `[исключая]`, `[동시에/각각]`: el inglés dice «except»
#   o «respectively» y la frase PIERDE el sentido sin ellas («ersetzt alle
#   Symbole / verstreute Symbole»). Son palabras traducidas, y el juego las
#   muestra tal cual (a veces sin los corchetes). Borrarlas como imágenes hacía
#   que un «except» ausente o cambiado por «including» saliera MATCH.
# Un corchete es imagen si tiene forma de IDENTIFICADOR: guion bajo, dígito, una
# palabra de imagen en cualquier idioma o un nombre en MAYÚSCULAS (`[SCATTER]`).
_IMG_VOCAB_RE = re.compile(
    r"(?i)sym|simbol|sembol|símbol|символ|シンボル|심볼|สัญลักษณ์|និមិត្តសញ្ញា"
    r"|icon|アイコン|아이콘|jackpot|잭팟|ジャックポット|img|image")


def corchete_es_imagen(tok):
    """True si `[...]` es una plantilla de imagen; False si es texto visible."""
    interior = tok.strip()[1:-1].strip()
    if not interior:
        return False
    if "_" in interior or re.search(r"\d", interior) or _IMG_VOCAB_RE.search(interior):
        return True
    return any(len(w) >= 2 and w.isupper() for w in re.findall(r"\w+", interior))


def _sin_corchetes_de_imagen(s):
    """`s` sin las plantillas `[...]` de imagen; los corchetes de texto quedan."""
    return _TOK_BR_RE.sub(lambda m: "" if corchete_es_imagen(m.group()) else m.group(), s)


# Marca única de imagen para `_norm_veredicto`. No choca con el canonizador
# de símbolos de `norm` (no lleva número) ni con la palabra «symbol» de un
# texto.
_IMG_SIN_NOMBRE = " symbol_img "


def _imagenes_sin_nombre(s):
    """`s` con cada plantilla de imagen cambiada por la MISMA marca: las mismas
    tres formas que borra `vis()`, en el mismo orden."""
    s = _TOK_HASH_RE.sub(_IMG_SIN_NOMBRE, s)
    s = _TOK_BR_RE.sub(lambda m: _IMG_SIN_NOMBRE if corchete_es_imagen(m.group())
                       else m.group(), s)
    return _TOK_BARE_RE.sub(_IMG_SIN_NOMBRE, s)


def _norm_veredicto(s, lang=None):
    """`norm()` para DECIDIR el veredicto de una línea ya ubicada: el nombre de
    la imagen no pesa (regla de QA 2026-09-25). El índice que UBICA la línea
    sigue usando `norm()` con los nombres, que distinguen líneas vecinas (la
    regla del Grand y la del Major de G468 ido solo cambian en eso y en una
    palabra: sin nombres el motor tomaba la del Major como evidencia)."""
    if simbolo_estricto() or not s:
        return norm(s, lang)
    return norm(_imagenes_sin_nombre(unicodedata.normalize("NFKC", s)), lang)


def _tokens_plantilla(s):
    """Las plantillas de imagen de `s`, en el orden del texto."""
    if not s:
        return []
    s = unicodedata.normalize("NFC", s)   # igual que `vis()`
    toks = []
    for m in _TOK_HASH_RE.finditer(s):
        toks.append((m.start(), m.group()))
    s2 = _TOK_HASH_RE.sub(lambda m: "\x00" * len(m.group()), s)
    for m in _TOK_BR_RE.finditer(s2):
        if corchete_es_imagen(m.group()):
            toks.append((m.start(), m.group()))
    s3 = _TOK_BR_RE.sub(lambda m: "\x00" * len(m.group())
                        if corchete_es_imagen(m.group()) else m.group(), s2)
    for m in _TOK_BARE_RE.finditer(s3):
        toks.append((m.start(), m.group()))
    return [t for _, t in sorted(toks)]


def firma_plantilla(tok):
    """Qué imagen es una plantilla: (tipo, valor).

    - ("sym", "12")   símbolo numerado, se escriba `##sym_12.png##`,
                      `[SYMBOL_12]`, `sym_12` o `[SIMBOL_12]`;
    - ("jp", "grand") imagen de jackpot por su nivel;
    - ("img", nombre) otra imagen del juego (`##stars_on.png##`): nombre propio;
    - ("br", texto)   corchete de IMAGEN sin nombre reconocible: una imagen
                      descrita con palabras (`[5 x SEVEN’S]`, `[SCATTER]`). Los
                      corchetes de texto (`[inklusive]`) no llegan aquí:
                      `_tokens_plantilla` ya no los trata como plantilla.
    """
    t = tok.strip()
    es_hash = t.startswith("##")
    interior = t.strip("#[]").strip()
    llano = interior.replace("_", " ")
    m = _SIM_ID_RE.search(interior) or _SIM_ID_RE.search(llano)
    if m:
        # NFKC: `sym_１２` (dígitos de ancho completo) es el MISMO número que
        # `sym_12`. Sin esto, con el modo estricto, la mutación `fullwidth` del
        # fixture (que solo toca el interior de la plantilla, invisible) salía
        # DIFERENCIA en kmb/rus/ido.
        return ("sym", unicodedata.normalize("NFKC", m.group(1)).lower())
    m = _JP_NIVEL_RE.search(llano)
    if m and (es_hash and "text" in llano.lower()
              or re.search(r"(?i)jackpot|bonus|icon", llano)):
        return ("jp", m.group(1).lower())
    if es_hash:
        return ("img", re.sub(r"\.(png|jpe?g|webp)$", "", interior.lower()))
    return ("br", re.sub(r"\s+", " ", interior).casefold())


def _firmas_compatibles(a, b, en_bloque=False):
    """¿Pueden dos plantillas de nombre DISTINTO ser la misma imagen?

    Regla de QA (2026-09-25): el NOMBRE de un símbolo no es un error; el
    documento y el código del juego nombran las imágenes a su manera
    (`[SYMBOL_12]` / `##sym_16.png##`, `[SYMBOL_MASK_ON]` / `##drum.png##`,
    `[GRAND_JACKPOT_ICON]` / `##text_major.png##`). Solo es error que FALTE o
    SOBRE una imagen, y eso lo decide el emparejamiento: cada imagen necesita
    una pareja del otro lado, se llame como se llame.

    Única excepción, `en_bloque`: la línea del documento se busca DENTRO de un
    bloque del juego, que trae imágenes de más (las de las otras líneas). Ahí un
    jackpot NO se empareja con un símbolo numerado: si no, cualquier
    `##sym_1.png##` sobrante del bloque tapa el `[GRAND_JACKPOT_ICON]` que
    FALTA, que es justo lo que la regla quiere ver. En las 88 970 filas del
    corpus no hay ningún jackpot contra número, así que no crea diferencias.

    `simbolo_estricto()` (apagado por defecto) vuelve a exigir el mismo
    nombre, para una revisión de nomenclatura.
    """
    par = {a[0], b[0]}
    if simbolo_estricto():
        return a[0] != b[0] and par != {"sym", "jp"}
    return not (en_bloque and par == {"sym", "jp"})


# ¿Un símbolo con OTRO número (`[SYMBOL_12]` contra `##sym_13.png##`) es una
# diferencia? APAGADO por defecto (decisión de QA, 2026-09-25, después de ver
# el corpus). Medido ese día sobre las 88 969 filas: encenderlo convierte 1690
# MATCH en DIFF; en 583 la columna inglesa del propio documento coincide con el
# juego (la traducción está mal numerada), pero en 1107 ni el inglés del
# documento coincide: el documento se escribió con otra numeración de imágenes
# (G399 dice `SYMBOL_11a/b/c` y el juego `sym_10/11/12`) y marcarlas todas
# enterraba los hallazgos de traducción. Apagado, las imágenes se siguen
# EMPAREJANDO: una imagen ausente o un jackpot contra un símbolo siguen siendo
# DIFERENCIA; el nombre (número de símbolo, nivel de jackpot, nombre del png)
# no se exige (ver `_firmas_compatibles`). Medido el 2026-09-25: no exigir
# también el nivel de jackpot ni el nombre del png cambia 2 filas de 88 970
# (G486 ido, G491 por: DIFF -> MATCH).
# `QA_SIMBOLO_NUMERO_ESTRICTO=1` lo enciende para una revisión de nomenclatura.
# Se lee con `simbolo_estricto()` (arriba, junto a `_cdn`).


def _emparejar_plantillas(doc_txt, juego_txt, en_bloque=False):
    """(sobran_doc, sobran_juego): plantillas que no tienen pareja del otro lado.

    Primero se casan las firmas idénticas; lo que queda se empareja entre
    firmas compatibles con un emparejamiento máximo (las listas son cortas).
    El ORDEN no se exige: la traducción puede cambiar de sitio los símbolos.
    """
    fa = [firma_plantilla(t) for t in _tokens_plantilla(doc_txt)]
    fb = [firma_plantilla(t) for t in _tokens_plantilla(juego_txt)]
    restantes_b = Counter(fb)
    ra = []
    for f in fa:
        if restantes_b[f] > 0:
            restantes_b[f] -= 1
        else:
            ra.append(f)
    rb = list(restantes_b.elements())
    pareja_de_b = [-1] * len(rb)

    def aumentar(i, vistos):
        for j, g in enumerate(rb):
            if j in vistos or not _firmas_compatibles(ra[i], g, en_bloque):
                continue
            vistos.add(j)
            if pareja_de_b[j] == -1 or aumentar(pareja_de_b[j], vistos):
                pareja_de_b[j] = i
                return True
        return False

    casados = {i for i in range(len(ra)) if aumentar(i, set())}
    sobran_a = [ra[i] for i in range(len(ra)) if i not in casados]
    sobran_b = [rb[j] for j in range(len(rb)) if pareja_de_b[j] == -1]
    return sobran_a, sobran_b


def _mismas_plantillas(doc_txt, juego_txt):
    """¿Los dos testigos traen las MISMAS imágenes (mismo número y cada una con
    su pareja)? Sustituye a comparar solo `n_simbolos`, que no veía un símbolo
    cambiado por otro."""
    sa, sb = _emparejar_plantillas(doc_txt, juego_txt)
    return not sa and not sb


def _plantillas_contenidas(doc_txt, bloque_txt):
    """¿Cada imagen del documento tiene su pareja en el bloque del juego?"""
    sa, _ = _emparejar_plantillas(doc_txt, bloque_txt, en_bloque=True)
    return not sa


def _falta_imagen(doc_txt, juego_txt, en_bloque=False):
    """¿La diferencia de plantillas afecta a una IMAGEN (no a un corchete de
    texto)? Una imagen ausente o cambiada es contenido: DIFERENCIA, nunca
    TIPOGRAFÍA «MAYÚSCULAS/MINÚSCULAS».

    `en_bloque`: el texto del juego es un BLOQUE que contiene la línea del
    documento (y más). Ahí las imágenes de más del bloque son de las otras
    líneas; solo cuenta una imagen del DOCUMENTO sin pareja en el bloque. Sin
    esto un título («IN ANY POSITION») hallado dentro de una frase del juego con
    `##sym_1.png##` salía DIFERENCIA (G184, corpus 2026-09-25)."""
    sa, sb = _emparejar_plantillas(doc_txt, juego_txt, en_bloque)
    if en_bloque:
        sb = []
    return any(f[0] != "br" for f in sa + sb)


def _corchetes_texto(s):
    """Interiores CRUDOS de los corchetes sin nombre de imagen (`[inklusive]`).

    Se emparejan sin distinguir mayúsculas (`firma_plantilla` los pasa por
    `casefold`) porque son la misma plantilla; pero `vis()` los borra, así que
    sin esto `[SCATTER]` contra `[scatter]` salía MATCH aunque el jugador vea
    la diferencia de caja."""
    crudos = [t.strip()[1:-1].strip() for t in _tokens_plantilla(s)
              if t.startswith("[") and firma_plantilla(t)[0] == "br"]
    return sorted(crudos, key=lambda x: (x.casefold(), x))


def only_ws_diff(d, g):
    """Diferencias SOLO de espacios: por ahora se ignoran (no-error).

    Vive a nivel de módulo (antes era una función anidada en `compare`) porque
    `visual_igual` la necesita y el criterio de MATCH tiene que estar en un
    solo sitio.
    """
    dv, gv = vis(d), vis(g)
    return dv != gv and re.sub(r"\s+", "", dv) == re.sub(r"\s+", "", gv)


def visual_igual(doc_txt, juego_txt):
    """¿Lo que el jugador VE es lo mismo en los dos testigos?

    Es el criterio de MATCH y vive en UN solo sitio a propósito: estaba repetido
    en cuatro ramas de `compare()` y cada vez que se afinaba una, las otras se
    quedaban atrás.

    Dos condiciones, no una. `vis()` decide el texto visible, pero BORRA las
    plantillas de símbolo (la imagen no es texto), así que por sí solo no ve una
    imagen AUSENTE: ese es el defecto kmb real, donde el texto coincide palabra
    por palabra y al paquete le falta `##sym_12.png##` en la regla SCATTER. Por
    eso se exige además que cada imagen tenga su pareja del otro lado
    (`_mismas_plantillas`): antes solo se contaban, y un símbolo cambiado por
    otro (`[SYMBOL_12]` contra `##sym_9.png##`) daba 1 = 1 y salía MATCH.
    """
    if doc_txt == juego_txt:
        return True
    if not _mismas_plantillas(doc_txt, juego_txt):
        return False
    ca, cb = _corchetes_texto(doc_txt), _corchetes_texto(juego_txt)
    if ca != cb and [x.casefold() for x in ca] == [x.casefold() for x in cb]:
        return False   # el mismo corchete de texto con otra caja: se ve distinto
    return vis(juego_txt) == vis(doc_txt) or only_ws_diff(doc_txt, juego_txt)


def visual_contenido(doc_txt, bloque_txt):
    """¿El texto visible del documento está completo dentro del bloque?

    Misma guarda de plantillas que `visual_igual`: sin ella, un bloque al que
    le falta la imagen contiene igual el texto y el defecto se declara MATCH.
    El bloque puede traer imágenes DE MÁS (es más largo que la línea); lo que
    no puede es faltarle alguna de las del documento.
    """
    dv = re.sub(r"\s+", "", vis(doc_txt))
    bv = re.sub(r"\s+", "", vis(bloque_txt))
    return (bool(dv) and dv in bv
            and _plantillas_contenidas(doc_txt, bloque_txt))


def vis(s):
    """Comparación visual: quita viñetas, zero-width y plantillas de IMAGEN
    (##sym_12.png## / [SYMBOL_12] — la misma imagen, no es texto visible).
    Los corchetes de TEXTO (`[außer]`, `[sauf]`) se quedan: son palabras que el
    jugador lee (ver `corchete_es_imagen`)."""
    if not s:
        return ""
    s = unicodedata.normalize("NFC", s)
    s = _TOK_HASH_RE.sub("", s)
    s = _sin_corchetes_de_imagen(s)
    s = _TOK_BARE_RE.sub("", s)  # imágenes de símbolo desnudas (sym_12, SYMBOL_1b)
    s = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", s)
    s = re.sub(r"[\u2022\u25cf\u25aa\u25a1\u00b7\u2027]", "", s)
    return s


def _nosp(s):
    """Texto normalizado sin ningún espacio. Se usa para buscar sin depender de
    dónde el juego cortó la línea (ver los dos índices de compare())."""
    return re.sub(r"\s+", "", s or "")


def _mayus_tr(s):
    """Mayúsculas correctas para el turco: la mayúscula de 'ı' es 'I' y la de 'i'
    es 'İ'. `str.lower()` mapea 'I'->'i' sin saberlo, así que 'Satırlar' y
    'SATIRLAR' —que son LA MISMA palabra— quedaban como 'satırlar' vs 'satirlar' y
    el motor las reportaba como diferencia de contenido en vez de capitalización.

    Se hace con mayúsculas y no con minúsculas a propósito: así un error real de
    ortografía turca sigue saliendo. Si el documento escribiera 'satirlar' (con i
    de punto, mal), esto daría 'SATİRLAR' ≠ 'SATIRLAR' y la diferencia se reporta.
    """
    return s.replace("i", "İ").replace("ı", "I").upper()


def _solo_caso(a, b, lang):
    """¿Los dos textos son la misma cadena y solo cambia mayúsculas/minúsculas?

    En turco la 'I' mayúscula es ambigua y hay que aceptar las DOS convenciones:
    el juego escribe 'SATIRLAR' (mayúscula turca correcta de 'satırlar') y también
    'ÖZELLIĞI' (mayusculizado con reglas invariantes, donde esa I viene de una
    'i'). Con una sola convención, una de las dos filas salía como diferencia de
    contenido siendo solo capitalización.

    Un error ortográfico real de turco NO se cuela: 'satirlar' contra 'satırlar'
    falla las dos comparaciones (casefold da 'satirlar'!='satırlar' y la turca da
    'SATİRLAR'!='SATIRLAR'), así que se sigue reportando como diferencia.
    """
    if not a or not b or a == b:
        return False
    va, vb = vis(a), vis(b)
    if va.casefold() == vb.casefold():
        return True
    return lang == "tur" and _mayus_tr(va) == _mayus_tr(vb)
