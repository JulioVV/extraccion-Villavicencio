"""Genera informe/informe.docx (dos páginas) a partir de los CSV de datos/.

Pregunta: ¿cuántos muertos y heridos dejaron los conflictos sociales entre
agosto de 2025 y julio de 2026, y en qué casos se concentraron?

Las cifras se calculan aquí desde los CSV; el texto que las rodea está en
este archivo. Si cambian los datos, se vuelve a correr y el informe se
actualiza.

Uso:  .venv\\Scripts\\python.exe scripts\\generar_informe.py
"""

import csv
from collections import Counter
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
SALIDA = RAIZ / "informe" / "informe.docx"
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]


def leer(nombre: str) -> list[dict]:
    with open(DATOS / nombre, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def mes_corto(aaaamm: str) -> str:
    a, m = aaaamm.split("-")
    return f"{MESES[int(m) - 1]}-{a[2:]}"


def num(v) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- formato

def sombrear(celda, color: str) -> None:
    tc = celda._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), color)
    tc.append(sh)


def tabla(doc, encabezado, filas, anchos, alinear_derecha=(), tam=8):
    t = doc.add_table(rows=1, cols=len(encabezado))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, texto in enumerate(encabezado):
        c = t.rows[0].cells[i]
        c.text = ""
        r = c.paragraphs[0].add_run(texto)
        r.bold = True
        r.font.size = Pt(tam)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        sombrear(c, "3A5A78")
    for fila in filas:
        celdas = t.add_row().cells
        negrita = str(fila[0]).startswith("Total")
        for i, v in enumerate(fila):
            celdas[i].text = ""
            p = celdas[i].paragraphs[0]
            r = p.add_run(str(v))
            r.font.size = Pt(tam)
            r.bold = negrita
            if i in alinear_derecha:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if negrita:
                sombrear(celdas[i], "E8EEF4")
    for fila in t.rows:
        for i, ancho in enumerate(anchos):
            fila.cells[i].width = Cm(ancho)
        for c in fila.cells:
            for p in c.paragraphs:
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.space_before = Pt(0)
    return t


def titulo(doc, texto):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(texto)
    r.bold = True
    r.font.size = Pt(11)
    r.font.color.rgb = RGBColor(0x3A, 0x5A, 0x78)


def parrafo(doc, texto, tam=9.5, italica=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r = p.add_run(texto)
    r.font.size = Pt(tam)
    r.italic = italica
    return p


def vineta(doc, negrita, texto, tam=9):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(1)
    r = p.add_run(negrita)
    r.bold = True
    r.font.size = Pt(tam)
    r = p.add_run(texto)
    r.font.size = Pt(tam)


def nota(doc, texto):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(texto)
    r.font.size = Pt(7.5)
    r.italic = True


# ---------------------------------------------------------------- datos

def datos_defensoria():
    mh = leer("cuadro_muertos_y_o_heridos_en_conflictos_sociales.csv")
    region = leer("cuadro_conflictos_sociales_por_estado_segun_region.csv")
    meses = sorted({f["mes"] for f in mh})
    total_conflictos = {f["mes"]: num(f["Total"]) for f in region if f["Región"] == "TOTAL"}
    loreto = {f["mes"]: num(f["Total"]) for f in region if f["Región"] == "Loreto"}

    filas, casos = [], []
    for m in meses:
        del_mes = [f for f in mh if f["mes"] == m and f["Lugar-Caso"] != "TOTAL"]
        # Se suman los casos (y no la fila TOTAL) porque en jul-26 la fila
        # TOTAL del reporte trae "-" aunque el caso Jimbe tiene 7 heridos.
        muertos = sum(num(f["Muertos Total"]) for f in del_mes)
        heridos = sum(num(f["Heridos Total"]) for f in del_mes)
        pnp = sum(num(f["Heridos PNP/FFAA"]) for f in del_mes)
        principal = max(del_mes, key=lambda f: num(f["Heridos Total"]) + num(f["Muertos Total"]),
                        default=None)
        nombre = "—"
        if principal:
            nombre = principal["Lugar-Caso"].replace("CASO:", "").replace("Caso:", "").strip().rstrip(".")
        filas.append([mes_corto(m), total_conflictos.get(m, ""), loreto.get(m, ""),
                      muertos, heridos, pnp, nombre])
        casos += [{**f, "mes": m} for f in del_mes]
    return meses, filas, casos


def datos_radios():
    noticias = leer("radios.csv") if (DATOS / "radios.csv").exists() else []
    otros = leer("radios_otros.csv") if (DATOS / "radios_otros.csv").exists() else []
    grab = leer("../audio/grabaciones.csv")
    resumen = []
    for g in grab:
        if g["grabo"] != "si":
            continue
        mios = [o for o in otros if o["radio"] == g["medio"]]
        seg = Counter()
        for o in mios:
            seg[o["tipo"]] += num(o["duracion_s"])
        n = [x for x in noticias if x["radio"] == g["medio"]]
        resumen.append({"radio": g["medio"], "provincia": g["provincia"],
                        "duracion": num(float(g["duracion_verificada_s"] or 0)),
                        "noticias": len(n), "seg": seg, "items": n})
    return resumen


# ---------------------------------------------------------------- informe

def main() -> None:
    meses, filas_def, casos = datos_defensoria()
    radios = datos_radios()
    correcciones = leer("correcciones.csv")

    tot_muertos = sum(f[3] for f in filas_def)
    tot_heridos = sum(f[4] for f in filas_def)
    tot_pnp = sum(f[5] for f in filas_def)
    mayor = max(casos, key=lambda f: num(f["Heridos Total"]))
    mayor_her, mayor_pnp = num(mayor["Heridos Total"]), num(mayor["Heridos PNP/FFAA"])
    casos_loreto = [c for c in casos if "Loreto" in c["Lugar-Caso"]]

    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)
    sec.top_margin = sec.bottom_margin = Cm(1.8)
    sec.left_margin = sec.right_margin = Cm(2.0)
    estilo = doc.styles["Normal"]
    estilo.font.name = "Calibri"
    estilo.font.size = Pt(9.5)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("Violencia en los conflictos sociales del Perú, agosto 2025 – julio 2026")
    r.bold = True
    r.font.size = Pt(15)
    r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x52)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(f"Julio Villavicencio Vásquez · Ejercicio de extracción de datos, clase 2 · "
                  f"{date.today().strftime('%d/%m/%Y')}")
    r.font.size = Pt(8.5)
    r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    titulo(doc, "1. Pregunta")
    parrafo(doc, "¿Cuántos muertos y heridos dejaron los conflictos sociales registrados por la "
                 "Defensoría del Pueblo entre agosto de 2025 y julio de 2026, en qué casos se "
                 "concentraron, y aparece este tema en la radio local de Loreto?")

    titulo(doc, "2. Fuentes y cómo se extrajeron")
    vineta(doc, "Defensoría del Pueblo. ",
           f"{len(meses)} reportes mensuales de conflictos sociales ({mes_corto(meses[0])} a "
           f"{mes_corto(meses[-1])}; faltan nov-25 y ene-26), 5 páginas cada uno, escaneados como "
           "imagen y sin texto. Se leyeron con PaddleOCR (CPU, 4 procesos en paralelo) y un script "
           "reconstruyó las columnas de cada cuadro por la posición de los números: 80 cuadros, de "
           "los que 8 temas se repiten todos los meses y quedaron en un CSV cada uno, con columna «mes».")
    vineta(doc, "Radios de Loreto. ",
           "Del catálogo de 348 radios se eligieron dos de Loreto que respondían: Radio Loreto "
           "(Maynas) y La Loretana FM (Ucayali). Se grabaron 5 minutos de ambas a la vez el "
           "30/11/2026 hacia las 21:15, se transcribieron con Whisper (faster-whisper «small», "
           "español) y cada tramo se clasificó como noticia, anuncio, música, publicidad o ruido, con "
           "cita literal comprobada contra la transcripción.")
    vineta(doc, "Reproducibilidad. ",
           "Todo está en scripts/ (ocr_pdfs.py, extraer_cuadros.py, grabar_radios.py, "
           "transcribir_audios.py, armar_radios.py y este generar_informe.py); las correcciones "
           "manuales, en datos/correcciones.csv; las dudas, en datos/avisos.csv.")

    titulo(doc, "3. Muertos y heridos según la Defensoría")
    filas = filas_def + [["Total", "", "", tot_muertos, tot_heridos, tot_pnp, ""]]
    tabla(doc, ["Mes", "Conflictos", "En Loreto", "Muertos", "Heridos", "Heridos PNP/FFAA",
                "Caso con más víctimas"],
          filas, [1.4, 1.6, 1.5, 1.4, 1.4, 2.0, 7.7], alinear_derecha=(1, 2, 3, 4, 5))
    nota(doc, "Fuente: Defensoría del Pueblo, Reportes Mensuales de Conflictos Sociales N.° 258-269 "
              "(cuadros «por estado, según región» y «muertos y/o heridos»). Muertos y heridos suman "
              "los casos del cuadro, no su fila TOTAL (ver limitaciones).")

    titulo(doc, "4. Lo que se escuchó en las radios")
    filas_r = []
    for rr in radios:
        s = rr["seg"]
        filas_r.append([rr["radio"], rr["provincia"], f"{rr['duracion'] // 60}:{rr['duracion'] % 60:02d}",
                        rr["noticias"], f"{s.get('musica', 0) // 60}:{s.get('musica', 0) % 60:02d}",
                        f"{s.get('publicidad', 0) // 60}:{s.get('publicidad', 0) % 60:02d}",
                        f"{s.get('ruido', 0) // 60}:{s.get('ruido', 0) % 60:02d}"])
    tabla(doc, ["Radio", "Provincia", "Grabado", "Noticias o anuncios", "Música", "Publicidad", "Ruido"],
          filas_r, [3.4, 2.2, 1.7, 2.6, 1.8, 2.0, 1.6], alinear_derecha=(2, 3, 4, 5, 6))
    items = [i for rr in radios for i in rr["items"]]
    if items:
        for i in items[:3]:
            parrafo(doc, f"{i['radio']}, min {i['minuto']} — {i['tema']}"
                         f"{' (' + i['lugar'] + ')' if i['lugar'] else ''}: «{i['cita']}»", tam=8.5, italica=True)
    nota(doc, "Fuente: grabación propia, 30/11/2026, 5 minutos por radio; datos/radios.csv y "
              "datos/radios_otros.csv. Tiempos en minutos:segundos.")

    titulo(doc, "5. Hallazgo")
    parrafo(doc, f"La violencia en los conflictos no se reparte en el tiempo: se concentra en un caso. "
                 f"En los {len(meses)} meses revisados la Defensoría registra {tot_muertos} muertos y "
                 f"{tot_heridos} heridos, pero {mayor_her} de esos heridos "
                 f"({mayor_her / tot_heridos:.0%}) corresponden a un solo caso, "
                 f"«{mayor['Lugar-Caso'].replace('CASO:', '').strip()}», en "
                 f"{mes_corto(mayor['mes'])}, y {mayor_pnp} de ellos fueron policías o militares. "
                 f"Fuera de ese mes, la cifra mensual nunca pasa de 7 heridos y 1 muerto, aunque el "
                 f"número de conflictos se mantiene estable (entre {min(f[1] for f in filas_def)} y "
                 f"{max(f[1] for f in filas_def)}). Loreto es la región con más conflictos todos los "
                 f"meses ({min(f[2] for f in filas_def)}–{max(f[2] for f in filas_def)}), pero solo "
                 f"aparece en {len(casos_loreto)} casos con víctimas; y en los 10 minutos de radio "
                 f"loretana grabados no hubo ninguna noticia sobre conflictos.")

    titulo(doc, "6. Limitaciones y errores corregidos")
    vineta(doc, "Muestra. ", "Faltan los reportes de nov-25 y ene-26; de cada reporte solo hay 5 "
                             "páginas, por lo que algunos cuadros no están todos los meses. La radio es "
                             "una muestra mínima (2 emisoras, 5 minutos, un solo horario nocturno).")
    vineta(doc, "Guiones leídos como números. ",
           "En los cuadros los ceros se escriben «-», un guion tenue que el OCR leyó como «4», «a», "
           "«1» o «=». Se corrigió con una regla (lectura de baja confianza o del tamaño de un guion = 0) "
           f"y se verificó a mano contra el PDF: {len(correcciones)} revisiones registradas en "
           "datos/correcciones.csv (p. ej. muertos de set-24 y ene-25 en el reporte de agosto; heridos "
           "PNP/FFAA de set-25).")
    vineta(doc, "Formato cambiante. ",
           "Encabezados partidos o leídos como «9%», «9/6» o «%%»; columnas que cambian de orden; cuadros "
           "que cambian de número (muertos y/o heridos pasa del 21 al 23); nombres partidos en dos "
           "líneas y «Multiregional» por «Multirregional». Se resolvió alineando por posición y nombre.")
    vineta(doc, "Contradicciones de la propia Defensoría (no del OCR, verificadas en las imágenes). ",
           "Heridos de set-25: 1 en su reporte, «-» en los siguientes. Mar-26: la serie dice «-» pero el "
           "cuadro del mes, 2 heridos. Jul-26: fila TOTAL «-» con un caso de 7 heridos. Ago-25: las "
           "actividades socioambientales suman 100 y el TOTAL dice 98. Desde abr-26 Callao deja de "
           "figurar. Se dejaron como dicen los reportes y se anotaron en datos/avisos.csv.")
    vineta(doc, "Series incompletas y audio. ",
           "Oct-25, feb-26 y jun-26 no traen la serie de muertos; su dato del mes se tomó del cuadro de "
           "muertos y/o heridos (columna «origen»). La grabación de Radio Loreto trajo un trozo dañado "
           "que el verificador marcó como fallida hasta corregirlo; Whisper puede equivocar palabras "
           "en letras de canciones.")

    SALIDA.parent.mkdir(exist_ok=True)
    doc.save(SALIDA)
    print(f"Informe: {SALIDA}")


if __name__ == "__main__":
    main()
