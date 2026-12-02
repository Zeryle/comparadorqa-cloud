# -*- coding: utf-8 -*-
"""El `info.json` del juego: sus formas (A `gamepages`, B `payTables/rules/
payLines`, `pages`), entradas de texto y zonas de cada clave."""
import difflib
import re

from . import comparar, normalizacion, tipos


# ================= Modo archivo: info.json del juego =================
# {lang}/info/info.json del juego: {background, gamepages: {paytable, rules, paylines}}
# Se extraen los textos de títulos y bloques (reglas multilínea agregadas).
def walk(o, path):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from walk(v, f"{path}/{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, f"{path}[{i}]")
    elif isinstance(o, str):
        yield path, o


def _lista(x):
    return x if isinstance(x, list) else []


def _formas(data):
    """Las DOS formas del info.json, leídas una vez y con un solo criterio (M-05).

    Hay dos generaciones de paquete y la única forma de saber cuál es mirar las
    claves. No se pueden mezclar a ciegas: en la nueva, `rules` es un dict con
    `pages` adentro, así que iterarlo como lista daba 0 textos y TODAS las filas
    salían NOT_FOUND con `entries: 0` (visto en G468 / Lion Big 5 fireballs).

    Forma A (G113 y anteriores)        Forma B (G468 y siguientes)
      gamepages.paytable[].pays[]        payTables[].titles[]
      gamepages.rules[]                  rules.pages[]  (o `rules[]`)
      gamepages.paylines[]               payLines[]

    Devuelve {"A": forma, "B": forma}. Cada forma es un dict con:
      paytable   [(clave, texto)] de los títulos de la tabla de pagos;
      rules, paylines  [(ruta_real, bloque_crudo, bloque)]: la ruta lleva el
                 índice REAL del archivo (los elementos que no son dict se
                 saltan) y `bloque` es {titles: [str], lines: [str]}, lo que
                 indexa `entries_from_info_json`;
      peso       títulos + líneas con texto: con él se elige la ganadora;
      presente   alguna de sus listas viene no vacía (estructura reconocida,
                 aunque no traiga texto).
    Antes eran cuatro lecturas con criterios propios (`_paginas_info`,
    `_gana_forma_b`, `_bloques_crudos`, `_tiene_forma_conocida`): si cambiaba
    una, la zona de una fila apuntaba a otro bloque."""
    d = data if isinstance(data, dict) else {}
    gp = d.get("gamepages") if isinstance(d.get("gamepages"), dict) else {}

    def bloques(src, ruta):
        return [("%s[%d]" % (ruta, k), b, _bloque(b))
                for k, b in enumerate(_lista(src)) if isinstance(b, dict)]

    pt_a = []
    for i, page in enumerate(_lista(gp.get("paytable"))):
        for j, pay in enumerate(_lista(page.get("pays") if isinstance(page, dict) else [])):
            if not isinstance(pay, dict):
                continue
            t = pay["title"].get("text", "") if isinstance(pay.get("title"), dict) else ""
            if t:
                pt_a.append((f"paytable[{i}].pays[{j}].title", t))
    pt_b = []
    for i, pt in enumerate(_lista(d.get("payTables"))):
        if isinstance(pt, dict):
            pt_b += [(f"payTables[{i}].titles[{j}]", t) for j, t in enumerate(_titulos(pt))]
    rules_b, ruta_rb = d.get("rules"), "rules"
    if isinstance(rules_b, dict):
        rules_b, ruta_rb = rules_b.get("pages"), "rules.pages"

    def forma(paytable, rules, paylines, listas):
        peso = len(paytable) + sum(len(b["titles"]) + len(b["lines"])
                                   for _, _, b in rules + paylines)
        return {"paytable": paytable, "rules": rules, "paylines": paylines, "peso": peso,
                "presente": any(isinstance(x, list) and x for x in listas)}

    return {
        "A": forma(pt_a, bloques(gp.get("rules"), "gamepages.rules"),
                   bloques(gp.get("paylines"), "gamepages.paylines"),
                   [gp.get(k) for k in ("paytable", "rules", "paylines")]),
        "B": forma(pt_b, bloques(rules_b, ruta_rb), bloques(d.get("payLines"), "payLines"),
                   [d.get("payTables"), rules_b, d.get("payLines")]),
    }


def _ganadora(data):
    """La forma con más texto. Se elige por CONTENIDO y no por la presencia de una
    clave: un paquete con `gamepages` vacío (o nulo) y los datos en las claves
    nuevas elegía la rama vieja por tener la clave y devolvía 0 textos (el informe
    salía entero en NOT_FOUND sin decir por qué). Empate: gana la vieja, que es la
    del baseline histórico."""
    f = _formas(data)
    return f["B"] if f["B"]["peso"] > f["A"]["peso"] else f["A"]


def _titulos(bloque):
    return [bloque["titles"][i]["text"] for i in _titulos_con_texto(bloque)]


def _lineas(bloque):
    return [bloque["items"]["lines"][i] for i in _lineas_con_texto(bloque)]


def _bloque(b):
    """Un bloque de la forma común {titles, lines}."""
    return {"titles": _titulos(b), "lines": _lineas(b)}


def _paginas_sueltas(data):
    """Páginas propias del juego colgadas de `pages`, fuera de `gamepages`.

    40 de los 333 juegos publicados traen `pages.jackpot_custom` con la
    misma forma que un bloque de reglas y con el texto TRADUCIDO (el inglés
    dice "2 LEVELS JACKPOT LINK" y el español "2 NIVELES DEL JACKPOT LINK").
    Sin leerlas esas líneas nunca se comparan y el juego pasa limpio.

    `commonpages` NO entra: son banderas booleanas idénticas en todos los
    idiomas, y colarlas llenaría el informe de filas sin texto.

    Devuelve (nombre_pagina, bloque) para que la clave diga de dónde salió.
    """
    pgs = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(pgs, dict):
        return []
    out = []
    for nombre in sorted(pgs):
        for b in _lista(pgs.get(nombre)):
            if isinstance(b, dict):
                out.append((nombre, _bloque(b)))
    return out


def _paginas_info(data):
    """(paytable, rules, paylines, sueltas) de la forma ganadora.

    paytable es [(clave, texto)]; rules y paylines, LISTAS DE BLOQUES
    {titles: [str], lines: [str]}. Las páginas sueltas (`pages`) NO compiten
    entre formas: son un añadido del juego que convive con cualquiera de las
    dos generaciones, así que se suman a la que haya ganado. Una raíz que no es
    objeto da todo vacío, y el aviso de estructura desconocida lo explica aguas
    arriba (antes reventaba con AttributeError, HTTP 500)."""
    g = _ganadora(data)
    return (g["paytable"], [b for _, _, b in g["rules"]], [b for _, _, b in g["paylines"]],
            _paginas_sueltas(data))


def entries_from_info_json(data, lang):
    """Aplana un info.json a entradas de texto (ídem game_texts). Los bloques de
    rules/paylines se agregan por bloque (las líneas fragmentadas se unen).

    Soporta las dos generaciones de paquete (ver `_paginas_info`). Las CLAVES que
    se emiten son las mismas en los dos casos (`rules[i].lines_joined`, etc.)
    para que el informe y el baseline no dependan del formato de origen."""
    entries = []

    def add(path, text, lng=None):
        if isinstance(text, str) and text.strip():
            entries.append(tipos.Entrada(path, lang, lng or lang, text.strip()).to_dict())

    paytable, rules, paylines, sueltas = _paginas_info(data)

    # paytable: cada símbolo (título) individual. Cada elemento es (clave, texto):
    # la clave la arma `_paginas_info` según el formato de origen.
    for key, t in paytable:
        add(key, t)

    # rules / paylines: bloque completo = títulos + líneas unidas;
    # además cada línea individual (exacto para display).
    # Separador: idiomas sin espacios entre palabras unen en vacío (jpn/zh/tha/krs);
    # los demás (kmb/ido/...) unen con un espacio (los wraps separan palabras).
    # Al unir las líneas de un bloque hay que reponer el separador que el salto de
    # línea se comió. Solo los idiomas que NO separan palabras con espacios se unen
    # en vacío. OJO con el coreano: usa 띄어쓰기 (espacios entre palabras), así que
    # va con espacio — estaba en la lista de "sin espacio" y eso pegaba palabras.
    NO_SPACE_LANGS = ("jpn", "zh-hans", "zh-hant", "tha")
    sep = "" if lang in NO_SPACE_LANGS else " "
    for sec, bloques in (("rules", rules), ("paylines", paylines)):
        for i, block in enumerate(bloques):
            titles, lines = block["titles"], block["lines"]
            for t in titles:
                add(f"{sec}[{i}].titles", t)
            if lines:
                add(f"{sec}[{i}].lines_joined", sep.join(l.strip() for l in lines))
                for j, l in enumerate(lines):
                    add(f"{sec}[{i}].lines[{j}]", l.strip())
    # paylines: versión combinada de títulos ("1 – 50 LINES / 51 - 101 LINES")
    pl_titles = [t for block in paylines for t in block["titles"]]
    if pl_titles:
        add("paylines.titles_all", " / ".join(pl_titles))

    # Páginas propias del juego (`pages.jackpot_custom` y similares). La clave
    # se prefija con `pages:` y nombra la página, para que una fila del informe
    # diga de dónde salió sin chocar con las claves de siempre, que viajan en el
    # baseline.
    contador = {}
    for nombre, block in sueltas:
        i = contador.get(nombre, 0)
        contador[nombre] = i + 1
        titles, lines = block["titles"], block["lines"]
        for t in titles:
            add(f"pages:{nombre}[{i}].titles", t)
        if lines:
            add(f"pages:{nombre}[{i}].lines_joined",
                sep.join(l.strip() for l in lines))
            for j, l in enumerate(lines):
                add(f"pages:{nombre}[{i}].lines[{j}]", l.strip())
    return entries


# ============== Zona del info.json que respalda cada fila ==============
# El informe decía QUÉ texto encontró el motor pero no DÓNDE. Para saber si un
# "no está en el juego" era verdad había que abrir el info.json y buscar a mano.
# Estas funciones devuelven, para cada clave del motor, el bloque CRUDO del
# archivo, su ruta legible y las rutas (relativas al bloque) que hay que
# resaltar. Lo que se muestra es el JSON tal cual: la comprobación no depende
# de que el indexado del motor esté bien.

def _lineas_con_texto(bloque):
    """Índices EN EL ARCHIVO de las líneas con texto (las que se comparan).

    `items` y `lines` pueden llegar con otro tipo (lista, texto) en un paquete
    mal formado: sin la guarda, UN bloque raro tiraba la lectura del paquete
    ENTERO con AttributeError (y un 500 en el servidor)."""
    items = bloque.get("items") if isinstance(bloque, dict) else None
    lines = items.get("lines") if isinstance(items, dict) else None
    if not isinstance(lines, list):
        return []
    return [i for i, l in enumerate(lines) if isinstance(l, str) and l.strip()]


def _titulos_con_texto(bloque):
    """Índices EN EL ARCHIVO de los títulos con texto (los que se comparan)."""
    ts = bloque.get("titles") if isinstance(bloque, dict) else None
    if not isinstance(ts, list):
        return []
    return [i for i, t in enumerate(ts)
            if isinstance(t, dict) and isinstance(t.get("text"), str) and t.get("text")]


def _bloques_crudos(data, sec):
    """[(ruta_legible, bloque_crudo)] de `rules`/`paylines` en la forma que ganó:
    el índice `rules[i]` del motor apunta al mismo bloque del archivo."""
    return [(ruta, crudo) for ruta, crudo, _ in _ganadora(data)[sec]]


def zona_de_clave(data, clave, texto=""):
    """El trozo del info.json del que salió `clave`, o None.

    Devuelve {"ruta", "json", "marcas"}: `json` es el bloque tal cual está en
    el archivo (el mismo objeto, sin copiar), `ruta` dónde vive y `marcas` las
    rutas relativas al bloque de los valores que corresponden a la clave. Con
    `texto` se marca solo el título que coincide cuando la clave es de títulos
    (varios títulos comparten la clave `rules[i].titles`)."""
    if not isinstance(data, dict) or not clave:
        return None
    try:
        m = re.fullmatch(r"paytable\[(\d+)\]\.pays\[(\d+)\]\.title", clave)
        if m:
            i, j = int(m.group(1)), int(m.group(2))
            pay = data["gamepages"]["paytable"][i]["pays"][j]
            return {"ruta": "gamepages.paytable[%d].pays[%d]" % (i, j),
                    "json": pay, "marcas": [["title", "text"]]}
        m = re.fullmatch(r"payTables\[(\d+)\]\.titles\[(\d+)\]", clave)
        if m:
            i, j = int(m.group(1)), int(m.group(2))
            pt = data["payTables"][i]
            real = _titulos_con_texto(pt)[j]
            return {"ruta": "payTables[%d]" % i, "json": pt,
                    "marcas": [["titles", real, "text"]]}
        if clave == "paylines.titles_all":
            bloques = _bloques_crudos(data, "paylines")
            if not bloques:
                return None
            base = bloques[0][0].rsplit("[", 1)[0]
            cont = data
            for parte in base.split("."):
                cont = cont[parte]
            marcas = []
            for ruta, b in bloques:
                k = int(ruta.rsplit("[", 1)[1].rstrip("]"))
                marcas += [[k, "titles", t, "text"] for t in _titulos_con_texto(b)]
            return {"ruta": base, "json": cont, "marcas": marcas}
        m = re.fullmatch(r"(?:(rules|paylines)|pages:([^\[\]]+))\[(\d+)\]\."
                         r"(titles|lines_joined|lines\[(\d+)\])", clave)
        if not m:
            return None
        sec, pagina, i, que, j = m.groups()
        i = int(i)
        if pagina:
            src = [b for b in (data.get("pages") or {}).get(pagina) or []]
            reales = [(k, b) for k, b in enumerate(src) if isinstance(b, dict)]
            k, bloque = reales[i]
            ruta = "pages.%s[%d]" % (pagina, k)
        else:
            ruta, bloque = _bloques_crudos(data, sec)[i]
        if que == "titles":
            idx = _titulos_con_texto(bloque)
            if texto:
                coinciden = [t for t in idx if bloque["titles"][t].get("text", "").strip()
                             == texto.strip()]
                idx = coinciden or idx
            marcas = [["titles", t, "text"] for t in idx]
        elif que == "lines_joined":
            marcas = [["items", "lines", t] for t in _lineas_con_texto(bloque)]
        else:
            marcas = [["items", "lines", _lineas_con_texto(bloque)[int(j)]]]
        return {"ruta": ruta, "json": bloque, "marcas": marcas}
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def zonas_para_resultados(results, docs, docs_eng=None):
    """Añade `zona` a cada fila que pide mirar el juego y devuelve las zonas.

    `docs` es el info.json crudo del idioma comparado ({"info": data}, tal como
    lo bajó el CDN) y `docs_eng` el del inglés, que sirven para ubicar
    una fila NOT_FOUND: el motor no encontró el texto en el idioma, pero el
    inglés dice en qué bloque debería estar, y ahí se muestra lo que el juego
    tiene de verdad. Esa ubicación va marcada como `aproximada`.

    Las zonas se deduplican (varias filas del mismo bloque comparten una) para
    no mandar el mismo JSON veinte veces."""
    docs = docs or {}
    docs_eng = docs_eng or {}
    zonas, ids = {}, {}
    pool_eng = None

    def registrar(archivo, idioma, z):
        zid = ids.get((archivo, idioma, z["ruta"]))
        if zid is None:
            zid = "z%d" % len(ids)
            ids[(archivo, idioma, z["ruta"])] = zid
            zonas[zid] = {"archivo": archivo, "idioma": idioma,
                          "ruta": z["ruta"], "json": z["json"]}
        return zid

    for r in results:
        if r.get("status") in ("MATCH", "GAME_ONLY"):
            continue
        clave = r.get("game_key")
        aprox = False
        z = archivo = None
        if clave:
            archivo, resto = "info", clave
            z = zona_de_clave(docs.get(archivo), resto, r.get("game_ja", ""))
        if z is None and r.get("en") and docs_eng:
            if pool_eng is None:
                pool_eng = []
                if docs_eng.get("info") is not None:
                    for e in entries_from_info_json(docs_eng["info"], "eng"):
                        if normalizacion.is_text_entry(e["id"], e["text"]):
                            pool_eng.append((e["id"], normalizacion.norm(e["text"]), e["text"]))
            hit = comparar.best_match(normalizacion.norm(r["en"]), pool_eng)
            if hit:
                archivo, resto = "info", hit[0]
                aprox = True
                z = zona_de_clave(docs.get(archivo), resto)
                idioma = None
                if z is None:        # el idioma no tiene ese bloque: se enseña el inglés
                    z = zona_de_clave(docs_eng.get(archivo), resto, r["en"])
                    idioma = "eng"
                if z is not None:
                    r["zona"] = {"id": registrar(archivo, idioma or "", z),
                                 "ruta": z["ruta"], "marcas": z["marcas"],
                                 "aproximada": True, "idioma": idioma or ""}
                continue
            r["zona"] = {"id": None, "motivo": "ni el texto en inglés aparece en "
                                                "el info.json"}
            continue
        if z is not None:
            r["zona"] = {"id": registrar(archivo, "", z), "ruta": z["ruta"],
                         "marcas": _acotar_marcas(z, r.get("game_ja", "")),
                         "aproximada": aprox, "idioma": ""}
    return zonas


def _acotar_marcas(z, texto):
    """De las marcas de una zona, las que de verdad contienen `texto`.

    `lines_joined` marca todas las líneas del bloque, pero el motor a veces
    ubica solo un trozo (medido en G462 krs: el hallazgo cubre 2 de 9 líneas).
    Resaltar el bloque entero no dice cuál mirar. Se conservan las líneas que
    comparten al menos 12 caracteres seguidos con el texto; si ninguna, todas."""
    marcas = z["marcas"]
    t = (texto or "").strip()
    if len(marcas) < 2 or not t:
        return marcas
    quedan = []
    for m in marcas:
        v = z["json"]
        try:
            for p in m:
                v = v[p]
        except (KeyError, IndexError, TypeError):
            continue
        v = str(v).strip()
        if not v:
            continue
        if v in t or t in v:
            quedan.append(m)
            continue
        sm = difflib.SequenceMatcher(None, v, t, autojunk=False)
        if sm.find_longest_match(0, len(v), 0, len(t)).size >= min(12, len(v)):
            quedan.append(m)
    return quedan or marcas


def _tiene_forma_conocida(data):
    """¿Reconocemos la estructura de este info.json?

    Reconoce las dos generaciones documentadas: la vieja con `gamepages` (con
    `paytable`/`rules`/`paylines` adentro) y la nueva con `payTables`/`rules`
    (`pages`)/`payLines`. Devuelve False cuando no hay ninguna de las dos con
    contenido: entonces `entries_from_info_json` daría 0 textos y el informe
    saldría entero en NOT_FOUND, que es un síntoma que se confunde con "el juego
    no tiene traducción" SIENDO el problema el lector.

    Criterio propio a propósito: «alguna lista no vacía», no «trae texto». Una
    estructura conocida sin texto no es un formato desconocido."""
    f = _formas(data)
    return f["A"]["presente"] or f["B"]["presente"]


def diagnostico_estructura(data, rel=""):
    """Mensaje para el usuario si NO reconocemos el info.json, o "" si está bien.

    Se redacta para alguien que no ve el archivo: dice qué se esperaba y qué se
    encontró, y evita el silencio de un `entries: 0` sin explicación."""
    if _tiene_forma_conocida(data):
        return ""
    if not isinstance(data, dict):
        claves = f"y la raíz es {type(data).__name__}"
    else:
        claves = "claves en la raíz: " + (", ".join(sorted(data)[:10]) or "ninguna")
    donde = f" ({rel})" if rel else ""
    return (f"No reconozco la estructura de este paquete{donde}: {claves}. "
            "Las formas que sé leer son la antigua (gamepages) y la nueva "
            "(payTables/rules/payLines). Avisa para añadir este formato: "
            "mientras tanto la comparación saldrá sin textos del juego.")
