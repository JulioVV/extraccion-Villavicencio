"""Genera presentacion/presentacion.pptx (4 diapositivas) desde los CSV de datos/.

1. La pregunta y las fuentes.
2. Tabla de muertos y heridos por mes (Defensoría).
3. El hallazgo.
4. Un error encontrado al verificar (guiones leídos como números) y cómo se
   detectó: los valores salen del OCR guardado en datos/ocr/.

Todas las cifras se calculan aquí desde los archivos; si cambian los datos,
se vuelve a correr.

Uso:  .venv\\Scripts\\python.exe scripts\\generar_presentacion.py
"""

import csv
import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
SALIDA = RAIZ / "presentacion" / "presentacion.pptx"
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]

OSCURO = RGBColor(0x1E, 0x2A, 0x36)
CLARO = RGBColor(0xF6, 0xF3, 0xEC)
CLARO2 = RGBColor(0xEC, 0xE6, 0xDA)
ACENTO = RGBColor(0xB5, 0x45, 0x2F)
ACENTO_CLARO = RGBColor(0xF2, 0xB8, 0xA6)
ROSADO = RGBColor(0xF6, 0xDD, 0xD3)
TEXTO = RGBColor(0x3E, 0x4A, 0x57)
TEXTO_CLARO = RGBColor(0xC9, 0xD3, 0xDC)
SERIF, SANS = "Georgia", "Calibri"


# ---------------------------------------------------------------- datos

def leer(nombre):
    with open(DATOS / nombre, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def mes_corto(aaaamm):
    a, m = aaaamm.split("-")
    return f"{MESES[int(m) - 1]}-{a[2:]}"


def limpiar_caso(t):
    t = t.replace("CASO:", "").replace("Caso:", "").strip().rstrip(".")
    return t.replace(" - ", " – ").replace("Poseción de terrenos – ", "").replace(" y la Empresa ", " – ")


def datos_defensoria():
    mh = leer("cuadro_muertos_y_o_heridos_en_conflictos_sociales.csv")
    region = leer("cuadro_conflictos_sociales_por_estado_segun_region.csv")
    total_conf = {f["mes"]: num(f["Total"]) for f in region if f["Región"] == "TOTAL"}
    filas, casos = [], []
    for m in sorted({f["mes"] for f in mh}):
        # Se suman los casos, no la fila TOTAL (en jul-26 esa fila trae "-"
        # aunque el caso Jimbe tiene 7 heridos).
        del_mes = [f for f in mh if f["mes"] == m and f["Lugar-Caso"] != "TOTAL"]
        principal = max(del_mes, key=lambda f: num(f["Heridos Total"]) + num(f["Muertos Total"]), default=None)
        filas.append({
            "mes": m, "conflictos": total_conf.get(m, 0),
            "muertos": sum(num(f["Muertos Total"]) for f in del_mes),
            "heridos": sum(num(f["Heridos Total"]) for f in del_mes),
            "pnp": sum(num(f["Heridos PNP/FFAA"]) for f in del_mes),
            "caso": limpiar_caso(principal["Lugar-Caso"]) if principal else "Sin víctimas",
        })
        casos += [{**f, "mes": m} for f in del_mes]
    return filas, casos


def datos_error():
    """Serie de muertos del reporte de agosto 2025, tal como la leyó el OCR."""
    j = json.loads((DATOS / "ocr" / "reporte-258-2025-08-escaneado" / "pagina-05.json").read_text(encoding="utf-8"))
    fr = j["fragmentos"]
    i = next(k for k, f in enumerate(fr) if "MUERTOS EN CONFLICTOS" in f["texto"])
    renglon_meses = next(f["renglon"] for f in fr[i:] if f["texto"] == "Ago")
    meses = [f for f in fr if f["renglon"] == renglon_meses]
    valores = [f for f in fr if f["renglon"] == renglon_meses + 1]
    centro = lambda f: (f["caja"][0] + f["caja"][2]) / 2
    leido = [""] * len(meses)
    for v in valores:
        k = min(range(len(meses)), key=lambda c: abs(centro(meses[c]) - centro(v)))
        leido[k] = v["texto"]
    dudosos = [v for v in valores if v["confianza"] < 0.5]
    altos = [v["caja"][3] - v["caja"][1] for v in valores if v["confianza"] > 0.99 and v["texto"].isdigit()]
    alto_digito = f"{min(altos)}" if min(altos) == max(altos) else f"{min(altos)} a {max(altos)}"
    serie = {f["periodo"]: num(f["valor"]) for f in leer("cuadro_muertos_en_conflictos_sociales.csv")
             if f["mes"] == "2025-08"}
    corregido = [("-" if serie[p] == 0 else str(serie[p])) for p in sorted(serie)]
    return [m["texto"] for m in meses], leido, corregido, dudosos, alto_digito


# ---------------------------------------------------------------- dibujo

def fondo(slide, color):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = color


def texto(slide, x, y, w, h, contenido, tam, color=OSCURO, fuente=SANS, negrita=False,
          alinear=PP_ALIGN.LEFT, ancla=MSO_ANCHOR.TOP, interlineado=1.1):
    caja = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = caja.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = ancla
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    partes = contenido if isinstance(contenido, list) else [contenido]
    for n, linea in enumerate(partes):
        p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
        p.alignment = alinear
        p.line_spacing = interlineado
        r = p.add_run()
        r.text = linea
        r.font.size = Pt(tam)
        r.font.name = fuente
        r.font.bold = negrita
        r.font.color.rgb = color
    return caja


def rect(slide, x, y, w, h, color):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = color
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def tabla(slide, x, y, w, encabezado, filas, anchos, tam, alinear_der=(), resaltar=None, total=False):
    t = slide.shapes.add_table(len(filas) + 1, len(encabezado), Inches(x), Inches(y), Inches(w),
                               Inches(0.3 * (len(filas) + 1))).table
    for c, a in enumerate(anchos):
        t.columns[c].width = Emu(int(Inches(w) * a))
    for r_i, fila in enumerate([encabezado] + filas):
        for c, v in enumerate(fila):
            celda = t.cell(r_i, c)
            celda.margin_top = celda.margin_bottom = Inches(0.03)
            celda.fill.solid()
            if r_i == 0:
                celda.fill.fore_color.rgb = OSCURO
            elif resaltar and resaltar(r_i - 1):
                celda.fill.fore_color.rgb = ROSADO
            elif total and r_i == len(filas):
                celda.fill.fore_color.rgb = CLARO2
            else:
                celda.fill.fore_color.rgb = RGBColor(0xFB, 0xF9, 0xF4)
            tf = celda.text_frame
            tf.text = str(v)
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT if c in alinear_der else PP_ALIGN.LEFT
            r = p.runs[0] if p.runs else p.add_run()
            r.font.size = Pt(tam)
            r.font.name = SANS
            r.font.bold = r_i == 0 or (total and r_i == len(filas))
            r.font.color.rgb = CLARO if r_i == 0 else OSCURO
    return t


def pie(slide, contenido, color=TEXTO):
    texto(slide, 0.8, 6.85, 11.7, 0.45, contenido, 10, color)


def notas(slide, contenido):
    slide.notes_slide.notes_text_frame.text = contenido


# ---------------------------------------------------------------- diapositivas

def main():
    filas, casos = datos_defensoria()
    tot_m = sum(f["muertos"] for f in filas)
    tot_h = sum(f["heridos"] for f in filas)
    tot_pnp = sum(f["pnp"] for f in filas)
    mayor = max(casos, key=lambda f: num(f["Heridos Total"]))
    mayor_h, mayor_pnp = num(mayor["Heridos Total"]), num(mayor["Heridos PNP/FFAA"])
    pico = max(filas, key=lambda f: f["heridos"])
    otros = [f for f in filas if f is not pico]
    meses_ser, leido, corregido, dudosos, alto_digito = datos_error()
    n_reportes = len(filas)

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    vacia = prs.slide_layouts[6]

    # 1. Pregunta
    s = prs.slides.add_slide(vacia)
    fondo(s, CLARO)
    texto(s, 0.8, 1.1, 11.7, 0.4, "PREGUNTA DE INVESTIGACIÓN", 14, ACENTO, negrita=True)
    texto(s, 0.8, 1.6, 11.2, 2.4, f"¿Cuántos muertos y heridos dejaron los conflictos sociales entre "
          f"{mes_corto(filas[0]['mes']).replace('-', ' 20').replace('ago', 'agosto de')} y "
          f"{mes_corto(filas[-1]['mes']).replace('-', ' 20').replace('jul', 'julio de')}, y en qué casos se concentraron?",
          36, OSCURO, SERIF, True, interlineado=1.05)
    for k, (tit, cuerpo) in enumerate([
        ("Defensoría del Pueblo", f"{n_reportes} reportes mensuales escaneados (N.° 258–269), leídos con OCR: "
                                  "80 cuadros, 8 temas que se repiten todos los meses."),
        ("Radio de Loreto", "Radio Loreto y La Loretana FM, 5 minutos grabados a la vez y transcritos con Whisper."),
    ]):
        x = 0.8 + k * 5.9
        rect(s, x, 4.45, 5.5, 0.04, ACENTO)
        texto(s, x, 4.6, 5.5, 0.4, tit, 18, OSCURO, negrita=True)
        texto(s, x, 5.05, 5.5, 1.2, cuerpo, 14, TEXTO, interlineado=1.2)
    pie(s, "Julio Villavicencio Vásquez · Ejercicio de extracción de datos, clase 2")
    notas(s, "La pregunta del informe. Dos fuentes que no vienen listas para analizar: reportes escaneados "
             "sin texto y radio en vivo. Faltan los reportes de noviembre de 2025 y enero de 2026.")

    # 2. Tabla
    s = prs.slides.add_slide(vacia)
    fondo(s, CLARO)
    texto(s, 0.8, 0.55, 11.7, 0.6, "Muertos y heridos por mes, según la Defensoría", 30, OSCURO, SERIF, True)
    cuerpo = [[mes_corto(f["mes"]), f["conflictos"], f["muertos"], f["heridos"], f["pnp"], f["caso"]] for f in filas]
    cuerpo.append(["Total", "", tot_m, tot_h, tot_pnp, f"{n_reportes} reportes; faltan nov-25 y ene-26"])
    tabla(s, 0.8, 1.35, 11.73, ["Mes", "Conflictos", "Muertos", "Heridos", "Heridos PNP/FFAA", "Caso con más víctimas"],
          cuerpo, [0.08, 0.10, 0.09, 0.09, 0.14, 0.50], 13, alinear_der=(1, 2, 3, 4),
          resaltar=lambda i: i < len(filas) and filas[i] is pico, total=True)
    pie(s, "Fuente: Defensoría del Pueblo, Reportes N.° 258–269; datos/cuadro_muertos_y_o_heridos_en_conflictos_sociales.csv "
           "y cuadro_conflictos_sociales_por_estado_segun_region.csv. Muertos y heridos suman los casos de cada cuadro.")
    notas(s, "Cada fila es un reporte mensual. Se suman los casos y no la fila TOTAL del cuadro, porque en julio "
             "de 2026 esa fila trae un guion aunque el caso Jimbe tiene 7 heridos.")

    # 3. Hallazgo
    s = prs.slides.add_slide(vacia)
    fondo(s, OSCURO)
    texto(s, 0.8, 0.9, 11.7, 0.4, "HALLAZGO", 14, ACENTO_CLARO, negrita=True)
    texto(s, 0.8, 1.45, 4.0, 2.2, f"{mayor_h / tot_h:.0%}", 120, ACENTO_CLARO, SERIF, True, ancla=MSO_ANCHOR.MIDDLE)
    texto(s, 5.0, 1.55, 7.5, 2.0, f"de los heridos —{mayor_h} de {tot_h}— vienen de un solo caso: la crisis "
          f"política de {mes_corto(mayor['mes']).replace('oct-', 'octubre de 20')}.", 28, CLARO, SERIF, True,
          ancla=MSO_ANCHOR.MIDDLE, interlineado=1.1)
    apoyos = [
        (str(mayor_pnp), f"de esos {mayor_h} heridos eran policías o militares (PNP/FFAA)."),
        (f"{max(f['heridos'] for f in otros)} y {max(f['muertos'] for f in otros)}",
         "son el máximo de heridos y de muertos en cualquier otro mes."),
        (f"{min(f['conflictos'] for f in filas)}–{max(f['conflictos'] for f in filas)}",
         "conflictos al mes: el número casi no cambia, la violencia sí."),
    ]
    for k, (n, t) in enumerate(apoyos):
        x = 0.8 + k * 3.95
        rect(s, x, 4.3, 3.6, 0.02, RGBColor(0x4A, 0x5A, 0x6A))
        texto(s, x, 4.45, 3.6, 0.7, n, 32, CLARO, SERIF, True)
        texto(s, x, 5.2, 3.6, 1.0, t, 14, TEXTO_CLARO, interlineado=1.2)
    pie(s, f"Fuente: Defensoría del Pueblo, Reportes N.° 258–269. En {n_reportes} meses: {tot_m} muertos y {tot_h} heridos. "
           "En 10 minutos de radio de Loreto grabados no hubo noticias sobre conflictos.", TEXTO_CLARO)
    notas(s, f"La violencia no se reparte: se concentra en un caso. {mayor_h} de {tot_h} heridos corresponden a la "
             f"crisis política de octubre de 2025, y {mayor_pnp} de ellos fueron policías o militares.")

    # 4. Error
    s = prs.slides.add_slide(vacia)
    fondo(s, CLARO)
    texto(s, 0.8, 0.55, 11.7, 0.4, "UN ERROR ENCONTRADO AL VERIFICAR", 14, ACENTO, negrita=True)
    texto(s, 0.8, 0.95, 11.7, 0.6, "El OCR leyó los guiones como números", 30, OSCURO, SERIF, True)
    n = len(meses_ser)
    t = tabla(s, 0.8, 1.85, 11.73, ["Cuadro 23, reporte ago-25"] + meses_ser,
              [["Leyó el OCR"] + leido, ["Dice el PDF"] + corregido],
              [0.22] + [0.78 / n] * n, 13)
    for c in range(n + 1):
        t.cell(1, c).fill.fore_color.rgb = ROSADO
        t.cell(2, c).fill.fore_color.rgb = CLARO2
    conf = " y ".join(f"«{d['texto']}» con {d['confianza']:.2f}".replace(".", ",") for d in dudosos)
    altos = " y ".join(str(d["caja"][3] - d["caja"][1]) for d in dudosos)
    pasos = [
        ("1. Confianza baja", f"El OCR leyó {conf} de confianza; un número bien leído supera 0,99."),
        ("2. Tamaño de guion", f"Sus cajas miden {altos} px de alto; los dígitos de esa fila miden {alto_digito} px."),
        ("3. Contra la imagen", "Lo comparé con el PDF: era «-», cero. Quedó en datos/correcciones.csv."),
    ]
    for k, (tit, cuerpo_p) in enumerate(pasos):
        x = 0.8 + k * 3.95
        rect(s, x, 3.55, 3.7, 2.2, RGBColor(0xFB, 0xF9, 0xF4))
        rect(s, x, 3.55, 0.06, 2.2, ACENTO)
        texto(s, x + 0.3, 3.75, 3.2, 0.4, tit, 17, OSCURO, negrita=True)
        texto(s, x + 0.3, 4.25, 3.2, 1.4, cuerpo_p, 14, TEXTO, interlineado=1.2)
    set24 = leido[meses_ser.index("Set")]
    pie(s, f"Sin la corrección, setiembre de 2024 tendría {set24} muertos en vez de 0. La regla (confianza < 0,5 o "
           "caja de guion = 0) se aplica ahora a todos los cuadros y deja un aviso.")
    notas(s, "Serie de 13 meses de muertos del reporte de agosto de 2025. Los ceros se imprimen como un guion tenue; "
             "el OCR no vio algunos y leyó otros como «4» o «a». Se detectó por la confianza y el tamaño de la caja, "
             "y se confirmó contra la imagen del PDF.")

    SALIDA.parent.mkdir(exist_ok=True)
    prs.save(SALIDA)
    print(f"Presentación: {SALIDA}")


if __name__ == "__main__":
    main()
