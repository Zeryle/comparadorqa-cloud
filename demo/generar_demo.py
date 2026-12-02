"""Genera los datos de demostración de ComparadorQA Cloud.

Los juegos son FICTICIOS: el repositorio es público y no lleva textos, URLs ni
credenciales del proveedor. Salidas:

    db/init/02_semilla.sql   catálogo de juegos y sus textos (info.json por idioma)
    demo/*.docx              documentos de traducción para probar la comparación

Uso (desde la raíz del repo):  python demo/generar_demo.py
"""
import json
import pathlib

import docx

RAIZ = pathlib.Path(__file__).resolve().parent.parent
ETIQUETA = {"esp": "ESPAÑOL", "fra": "FRANCÉS"}
NOMBRE_ARCHIVO = {"esp": "SPANISH", "fra": "FRENCH"}

# Cada juego: símbolos de la tabla de pagos y secciones (título + líneas) por idioma.
JUEGOS = [
    {
        "codigo": "G900",
        "nombre": "Fortune Dragon",
        "simbolos": {"eng": ["DRAGON", "BONUS", "OF A KIND"],
                     "esp": ["DRAGÓN", "BONO", "DEL MISMO TIPO"],
                     "fra": ["DRAGON", "BONUS", "DU MÊME TYPE"]},
        "secciones": {
            "eng": [("GAME RULES", [
                "Prizes are multiplied by the bet.",
                "Payouts are made according to the pay table.",
                "Highest win only on each lit line.",
                "Coinciding wins on different lit lines are added.",
                "Scattered symbol wins are multiplied by total bet.",
                "All symbols pay left to right from reel 1.",
            ]), ("FREE GAMES FEATURE", [
                "3 scattered BONUS symbols award 10 free games.",
                "The feature can be retriggered.",
                "Free games are played at the bet of the triggering game.",
                "Malfunction voids all pays and plays.",
            ])],
            "esp": [("REGLAS DEL JUEGO", [
                "Los premios se multiplican por la apuesta.",
                "Los pagos se realizan según la tabla de pagos.",
                "Solo se paga el premio más alto de cada línea iluminada.",
                "Los premios coincidentes en distintas líneas iluminadas se suman.",
                "Los premios de símbolos dispersos se multiplican por la apuesta total.",
                "Todos los símbolos pagan de izquierda a derecha desde el rodillo 1.",
            ]), ("FUNCIÓN DE JUEGOS GRATIS", [
                "3 símbolos BONO dispersos otorgan 10 juegos gratis.",
                "La función se puede volver a activar.",
                "Los juegos gratis se juegan con la apuesta del juego que los activó.",
                "Un mal funcionamiento anula todos los pagos y jugadas.",
            ])],
            "fra": [("RÈGLES DU JEU", [
                "Les gains sont multipliés par la mise.",
                "Les paiements sont effectués selon le tableau des gains.",
                "Seul le gain le plus élevé de chaque ligne illuminée est payé.",
                "Les gains simultanés sur différentes lignes illuminées sont cumulés.",
                "Les gains des symboles dispersés sont multipliés par la mise totale.",
                "Tous les symboles paient de gauche à droite à partir du rouleau 1.",
            ]), ("FONCTION TOURS GRATUITS", [
                "3 symboles BONUS dispersés accordent 10 tours gratuits.",
                "La fonction peut être redéclenchée.",
                "Les tours gratuits sont joués avec la mise du jeu déclencheur.",
                "Un dysfonctionnement annule tous les paiements et parties.",
            ])],
        },
    },
    {
        "codigo": "G901",
        "nombre": "Jade Temple",
        "simbolos": {"eng": ["TEMPLE", "WILD", "OF A KIND"],
                     "esp": ["TEMPLO", "COMODÍN", "DEL MISMO TIPO"]},
        "secciones": {
            "eng": [("GAME RULES", [
                "Prizes are multiplied by the bet.",
                "WILD substitutes for all symbols except BONUS.",
                "WILD appears on reels 2, 3 and 4 only.",
                "Line wins are multiplied by the bet per line.",
                "Malfunction voids all pays and plays.",
            ])],
            "esp": [("REGLAS DEL JUEGO", [
                "Los premios se multiplican por la apuesta.",
                "El COMODÍN sustituye a todos los símbolos excepto al BONO.",
                "El COMODÍN aparece solo en los rodillos 2, 3 y 4.",
                "Los premios de línea se multiplican por la apuesta por línea.",
                "Un mal funcionamiento anula todos los pagos y jugadas.",
            ])],
        },
    },
]


def info_json(juego, lang):
    """El info.json del juego en `lang`, con la forma que lee el motor."""
    pays = [{"title": {"text": s}, "texts": ["5 • ", "4 • ", "3 • "], "values": [500, 100, 20]}
            for s in juego["simbolos"][lang]]
    rules = [{"titles": [{"text": titulo}], "items": {"lines": ["• " + linea for linea in lineas]}}
             for titulo, lineas in juego["secciones"][lang]]
    return {"gamepages": {"paytable": [{"pays": pays}], "rules": rules}}


def documento(juego, lang, cambios=None):
    """El .docx de traducción inglés -> `lang`. `cambios`: {(sección, línea): texto} para
    sembrar errores; texto None quita la fila del documento."""
    cambios = cambios or {}
    d = docx.Document()
    d.add_paragraph("HELP PAYS")
    d.add_paragraph("Nombre INGLÉS: %s" % juego["nombre"])
    d.add_paragraph("Nombre %s: %s" % (ETIQUETA[lang], juego["nombre"]))
    eng, trad = juego["secciones"]["eng"], juego["secciones"][lang]
    for s, ((t_en, l_en), (t_tr, l_tr)) in enumerate(zip(eng, trad)):
        d.add_paragraph(t_en)
        filas = [("", t_en, t_tr)]
        for i, (en, tr) in enumerate(zip(l_en, l_tr)):
            tr = cambios.get((s, i), tr)
            if tr is not None:
                filas.append((str(i + 1), en, tr))
        tabla = d.add_table(rows=1, cols=3)
        tabla.style = "Table Grid"
        for c, v in zip(tabla.rows[0].cells, ("", "INGLÉS", ETIQUETA[lang])):
            c.text = v
        for fila in filas:
            for c, v in zip(tabla.add_row().cells, fila):
                c.text = v
    return d


def sql_texto(s):
    return "'" + s.replace("'", "''") + "'"


def archivos_juego(juego):
    """{archivo: json} con los nombres que usa la base de datos (ver app/importar.py).
    Sin gamename.json: los juegos reales tampoco lo publican (el CDN da 404)."""
    return {"info_%s.json" % lang: info_json(juego, lang) for lang in juego["secciones"]}


def main():
    lineas = ["-- Generado por demo/generar_demo.py: juegos FICTICIOS de demostración.",
              "-- En el servidor no se carga: allí se importan los juegos reales (app/importar.py).", ""]
    for j in JUEGOS:
        lineas.append("INSERT INTO juegos (codigo, nombre, version) VALUES (%s, %s, 'demo');"
                      % (sql_texto(j["codigo"]), sql_texto(j["nombre"])))
        for archivo, contenido in archivos_juego(j).items():
            lineas.append(
                "INSERT INTO textos_juego (juego_id, archivo, contenido) "
                "SELECT id, %s, %s::jsonb FROM juegos WHERE codigo = %s;"
                % (sql_texto(archivo), sql_texto(json.dumps(contenido, ensure_ascii=False)),
                   sql_texto(j["codigo"])))
        lineas.append("")
    (RAIZ / "db" / "init" / "02_semilla.sql").write_text("\n".join(lineas), encoding="utf-8")

    g900, g901 = JUEGOS
    salida = RAIZ / "demo"
    documento(g900, "esp").save(salida / "G900_Fortune_Dragon___SPANISH.docx")
    documento(g901, "esp").save(salida / "G901_Jade_Temple___SPANISH.docx")
    # Errores sembrados para la demo: errata, texto distinto y una fila que no está en el juego.
    errores = {
        (0, 1): "Les paiements sont effectués selon le tableau des gain.",      # TYPO
        (0, 4): "Les gains des symboles dispersés sont doublés.",               # DIFF
        (1, 2): None,                                                           # fila quitada
    }
    d = documento(g900, "fra", errores)
    t = d.tables[0]
    for c, v in zip(t.add_row().cells, ("7", "Wins are shown in credits.",
                                        "Les gains sont affichés en crédits.")):
        c.text = v                                                              # NOT_FOUND
    d.save(salida / "G900_Fortune_Dragon___FRENCH_con_errores.docx")
    print("semilla y documentos de demo generados")


if __name__ == "__main__":
    main()
