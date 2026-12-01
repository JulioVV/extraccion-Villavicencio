"""Arma los cuadros de los reportes a partir del OCR de datos/ocr/.

Lee los pagina-NN.json que escribe ocr_pdfs.py (texto + posición de cada
fragmento), encuentra cada "Cuadro N° ..." y reconstruye sus columnas usando
la posición horizontal de los encabezados.

Escribe en datos/:
  cuadros_por_pdf.csv   inventario: qué cuadro aparece en qué PDF y página.
  cuadro_<tema>.csv     un CSV por cada cuadro que aparece en los diez meses,
                        con la columna "mes" (AAAA-MM del reporte).

Hay dos formas de cuadro:
  - por filas (región, tipo, actividad...): una fila por categoría, incluida
    la fila TOTAL, y una columna por cada encabezado.
  - series mensuales (13 meses en columnas: nuevos, heridos, muertos): se
    guardan "a lo largo", una fila por mes de la serie (columna "periodo").

Uso:  .venv\\Scripts\\python.exe scripts\\extraer_cuadros.py
"""

import csv
import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
OCR = RAIZ / "datos" / "ocr"
DATOS = RAIZ / "datos"

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"]
RE_CUADRO = re.compile(r"cuadro\s*n\s*\.?\s*[°ºo]?\s*\.?\s*(\d+)", re.I)
RE_NUMERO = re.compile(r"^-?[\d.,]*\d[\d.,]*\s*%?$")
RE_MES_ABREV = re.compile(r"^(ene|feb|mar|abr|may|jun|jul|ago|set|sep|oct|nov|dic)\.?$", re.I)
# Quita del título el período al final: ", AGOSTO 2025", ", AGOSTO 2024-25", ", JULIO 2025"
RE_PERIODO = re.compile(r",?\s*[A-ZÁÉÍÓÚ]+\s+\d{4}(\s*-\s*\d{2,4})?\s*$")


# ---------------------------------------------------------------- utilidades

def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def slug(s: str) -> str:
    s = sin_tildes(s).lower()
    s = re.sub(r"^peru:\s*", "", s)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def centro(f: dict) -> float:
    return (f["caja"][0] + f["caja"][2]) / 2


def texto_renglon(r: list[dict]) -> str:
    return " ".join(f["texto"] for f in r).strip()


def es_numero(t: str) -> bool:
    t = t.strip()
    return t == "-" or bool(RE_NUMERO.match(t))


def a_numero(t: str):
    """'50.3%' -> 50.3, '195' -> 195, '-' -> 0, vacío -> None; si no es número, devuelve el texto."""
    t = t.strip()
    if t == "":
        return None
    if t in {"-", "–", "—"}:
        return 0
    limpio = t.replace("%", "").replace(" ", "")
    try:
        return int(limpio) if re.fullmatch(r"-?\d+", limpio) else float(limpio.replace(",", "."))
    except ValueError:
        return t


def mes_del_pdf(nombre: str) -> str:
    m = re.search(r"(\d{4})-(\d{2})", nombre)
    return f"{m.group(1)}-{m.group(2)}"


def sumar_meses(aaaamm: str, n: int) -> str:
    a, m = map(int, aaaamm.split("-"))
    total = a * 12 + (m - 1) + n
    return f"{total // 12}-{total % 12 + 1:02d}"


# ---------------------------------------------------------------- lectura

def renglones_de_pagina(ruta_json: Path) -> list[list[dict]]:
    datos = json.loads(ruta_json.read_text(encoding="utf-8"))
    por_renglon = defaultdict(list)
    for f in datos["fragmentos"]:
        por_renglon[f["renglon"]].append(f)
    return [sorted(por_renglon[k], key=lambda f: f["caja"][0]) for k in sorted(por_renglon)]


def bloques_de_cuadros(renglones: list[list[dict]]):
    """Devuelve (numero, titulo, unidad, renglones_del_cuerpo) por cada cuadro de la página."""
    i = 0
    while i < len(renglones):
        m = RE_CUADRO.search(texto_renglon(renglones[i]))
        if not m:
            i += 1
            continue
        numero = int(m.group(1))
        resto = RE_CUADRO.split(texto_renglon(renglones[i]), maxsplit=1)[-1].lstrip(":. ")
        titulo = [resto] if resto else []
        unidad = ""
        j = i + 1
        while j < len(renglones):
            t = texto_renglon(renglones[j])
            if t.startswith("("):
                unidad = t.strip("() ")
                j += 1
                break
            if len(renglones[j]) > 1 or len(titulo) >= 2:  # empezó el encabezado
                break
            titulo.append(t)
            j += 1
        cuerpo = []
        while j < len(renglones):
            t = texto_renglon(renglones[j])
            if t.lower().startswith("fuente") or RE_CUADRO.search(t) or t.upper().startswith("ADJUNT"):
                break
            cuerpo.append(renglones[j])
            j += 1
        yield numero, " ".join(titulo).strip(), unidad, cuerpo
        i = j


# ---------------------------------------------------------------- cuadros

def es_serie(cuerpo) -> int | None:
    """Índice del renglón con los meses (Ago Set Oct ...) si el cuadro es una serie mensual."""
    for k, r in enumerate(cuerpo):
        if sum(bool(RE_MES_ABREV.match(f["texto"].strip())) for f in r) >= 6:
            return k
    return None


def leer_serie(cuerpo, k_meses: int, mes: str, avisos: list[str]):
    meses = [f for f in cuerpo[k_meses] if RE_MES_ABREV.match(f["texto"].strip())]
    anclas = [centro(f) for f in meses]
    paso = statistics.median(b - a for a, b in zip(anclas, anclas[1:]))
    # En estas series un "-" significa cero. Los guiones son tenues y el OCR a
    # veces no los ve (celda vacía) o los confunde con "4" o "a": esos casos se
    # reconocen por su baja confianza o porque la caja mide lo que un guion.
    valores = [0] * len(meses)
    filas_valores = [f for r in cuerpo[k_meses + 1:] for f in r]
    alto_digito = statistics.median(
        [f["caja"][3] - f["caja"][1] for f in filas_valores if f["confianza"] >= 0.9 and f["texto"] != "-"]
        or [f["caja"][3] - f["caja"][1] for f in meses]
    )
    for f in filas_valores:
        idx = min(range(len(anclas)), key=lambda c: abs(anclas[c] - centro(f)))
        if abs(anclas[idx] - centro(f)) > paso * 0.6:
            avisos.append(f"valor fuera de columna: {f['texto']!r}")
            continue
        alto = f["caja"][3] - f["caja"][1]
        if f["texto"].strip() != "-" and (f["confianza"] < 0.5 or alto < 0.75 * alto_digito):
            avisos.append(f"{meses[idx]['texto']}: se leyó {f['texto']!r} (confianza {f['confianza']}, "
                          f"tamaño de guion); se toma como '-' = 0")
            continue
        v = a_numero(f["texto"])
        if isinstance(v, str):
            avisos.append(f"valor no numérico {v!r} (mes {meses[idx]['texto']})")
        valores[idx] = v
    # El último mes de la serie es el mes del reporte.
    periodos = [sumar_meses(mes, n - len(meses) + 1) for n in range(len(meses))]
    for f, p in zip(meses, periodos):
        if not sin_tildes(f["texto"]).lower().startswith(MESES[int(p[5:]) - 1][:3]) and not (
                p.endswith("-09") and f["texto"].lower().startswith("sep")):
            avisos.append(f"el encabezado {f['texto']!r} no coincide con {p}")
    return ["periodo", "valor"], [[p, v] for p, v in zip(periodos, valores)]


def leer_por_filas(cuerpo, avisos: list[str]):
    # Los datos empiezan en la fila TOTAL (todos los cuadros la tienen); lo de
    # arriba es encabezado. No sirve buscar el primer número: el OCR a veces
    # lee el "%" del encabezado como "9%". Si no hay TOTAL, el primer renglón
    # con números.
    # "TOTAL" en mayúsculas: el encabezado del cuadro 21 tiene "Total".
    inicio = next((k for k, r in enumerate(cuerpo) if r and r[0]["texto"].strip() == "TOTAL"), None)
    if inicio is None:
        inicio = next((k for k, r in enumerate(cuerpo) if any(es_numero(f["texto"]) for f in r[1:])), None)
    if inicio is None or inicio == 0:
        avisos.append("no se encontró dónde empiezan los datos")
        return [], []
    encabezado, datos = cuerpo[:inicio], [list(r) for r in cuerpo[inicio:]]
    frag_enc = [f for r in encabezado for f in r]
    # En la fila TOTAL, las palabras que no son números (fuera de la etiqueta)
    # son del encabezado: el OCR a veces junta en un renglón "TOTAL" con la
    # última línea del encabezado ("FFAA FFAA").
    sobrantes = [f for f in datos[0][1:] if not es_numero(f["texto"])]
    if sobrantes:
        frag_enc += sobrantes
        datos[0] = [f for f in datos[0] if f not in sobrantes]
    numeros = [f for r in datos for f in r if es_numero(f["texto"])]

    # La columna de etiquetas (Región, Tipo, Lugar-Caso...) termina donde
    # termina el texto de las etiquetas, sin pasar del primer número. No basta
    # con el primer número: si las primeras columnas vienen vacías (p. ej.
    # "Muertos" en un mes sin muertos), sus encabezados quedarían como etiqueta.
    primer_numero = min((f["caja"][0] for f in numeros), default=float("inf"))
    fin_etiquetas = [f["caja"][2] for r in datos for f in r
                     if not es_numero(f["texto"]) and f["caja"][2] < primer_numero]
    # También el encabezado de la columna de etiquetas ("Lugar-Caso", "Tipo"),
    # que es el fragmento del encabezado más a la izquierda; importa cuando el
    # cuadro solo trae la fila TOTAL y no hay otras etiquetas que marquen el ancho.
    if fin_etiquetas and frag_enc:
        primero = min(frag_enc, key=lambda f: f["caja"][0])
        if primero["caja"][2] < primer_numero and not es_numero(primero["texto"]):
            fin_etiquetas.append(primero["caja"][2])
    if not fin_etiquetas:
        avisos.append("no se encontraron etiquetas de fila")
        return [], []
    limite = min(max(fin_etiquetas) + 5, primer_numero - 2)
    etiqueta = " ".join(f["texto"] for f in frag_enc if centro(f) < limite) or "categoria"

    # Columnas: se agrupan por posición horizontal los números de las filas y
    # las palabras del encabezado (así aparecen también columnas que este mes
    # vienen vacías, como "Muertos" cuando no hubo muertos). El OCR a veces
    # parte el encabezado en renglones algo desalineados; por eso no se usa
    # un renglón de encabezado como guía.
    puntos = sorted([(centro(f), "n") for f in numeros] +
                    [(centro(f), "e") for f in frag_enc if centro(f) >= limite])
    grupos: list[list[float]] = []
    for x, _ in puntos:
        if grupos and x - statistics.mean(grupos[-1]) <= 30:
            grupos[-1].append(x)
        else:
            grupos.append([x])
    anclas = [statistics.mean(g) for g in grupos]

    def columna(f):
        return min(range(len(anclas)), key=lambda c: abs(anclas[c] - centro(f)))

    nombres: list[list[dict]] = [[] for _ in anclas]
    for f in frag_enc:
        if centro(f) >= limite:
            nombres[columna(f)].append(f)
    columnas = [limpiar_encabezado(" ".join(f["texto"] for f in sorted(n, key=lambda f: f["caja"][1])))
                for n in nombres]

    # Encabezados repetidos (Total/Civiles/PNP-FFAA bajo "Muertos" y bajo
    # "Heridos"): se usa como prefijo la palabra de grupo más cercana, tomada
    # del renglón más alto del encabezado.
    if len(set(columnas)) < len(columnas) and frag_enc:
        tope = min(f["caja"][1] for f in frag_enc if centro(f) >= limite)
        grupo_frag = [f for f in frag_enc if centro(f) >= limite and f["caja"][1] <= tope + 8]
        palabras = {f["texto"] for f in grupo_frag}
        nuevas = []
        for a, c in zip(anclas, columnas):
            g = min(grupo_frag, key=lambda f: abs(centro(f) - a))["texto"]
            resto = " ".join(w for w in c.split() if w not in palabras)
            nuevas.append(f"{g} {resto}".strip())
        columnas = nuevas

    filas, pendiente = [], []
    for r in datos:
        etiqueta_partes, valores = [], [""] * len(anclas)
        for f in r:
            if centro(f) < limite and not es_numero(f["texto"]):
                etiqueta_partes.append(f["texto"])
                continue
            idx = columna(f)
            if f["confianza"] < 0.5:
                avisos.append(f"lectura dudosa {f['texto']!r} (confianza {f['confianza']}) en "
                              f"'{' '.join(etiqueta_partes)}' / {columnas[idx]}; se toma como '-' = 0")
                continue
            valores[idx] = (valores[idx] + " " + f["texto"]).strip()
        etiqueta_fila = " ".join(etiqueta_partes)
        # Números sin etiqueta bajo una fila sin números: son de esa fila (el
        # OCR separó "TOTAL" de sus valores en dos renglones).
        if not etiqueta_fila and any(valores) and filas and not any(filas[-1][1:]) and not pendiente:
            filas[-1][1:] = valores
            continue
        # Renglón sin números (y no es la primera fila): es parte de una
        # etiqueta partida en dos líneas. Si la fila anterior quedó con un
        # paréntesis abierto, la completa; si no, es el comienzo de la etiqueta
        # de la fila siguiente, cuyos números van en la segunda línea, p. ej.
        # "CASO: Transportistas - seguridad (Lima" / "Metropolitana y Callao)  1 0 1".
        if not any(valores) and filas:
            if filas[-1][0].count("(") > filas[-1][0].count(")"):
                filas[-1][0] += " " + etiqueta_fila
            else:
                pendiente.append(etiqueta_fila)
            continue
        if pendiente and not etiqueta_fila.upper().startswith("CASO"):
            etiqueta_fila = " ".join(pendiente + [etiqueta_fila])
        elif pendiente:
            # La fila siguiente empieza un caso nuevo: lo pendiente era la
            # segunda línea de la etiqueta anterior (sus números iban arriba).
            filas[-1][0] += " " + " ".join(pendiente)
        pendiente = []
        filas.append([etiqueta_fila] + valores)
    if pendiente:
        filas[-1][0] += " " + " ".join(pendiente)

    salida = []
    for fila in filas:
        # En los reportes las celdas sin casos llevan "-" (guion tenue que el
        # OCR a menudo no ve); celda vacía o "-" se guarda como 0.
        convertidos = [0 if v.strip() == "" else a_numero(v) for v in fila[1:]]
        for c, v in zip(columnas, convertidos):
            if isinstance(v, str):
                avisos.append(f"valor no numérico {v!r} en '{fila[0]}' / {c}")
        salida.append([fila[0].strip()] + convertidos)
    return [limpiar_encabezado(etiqueta)] + columnas, salida


def limpiar_encabezado(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s*/\s*", "/", s)  # "PNP/ FFAA" -> "PNP/FFAA"
    if re.fullmatch(r"[\d/]*%+|9/6", s):  # el OCR a veces lee "%" como "9%", "9/%", "/%", "%%" o "9/6"
        return "%"
    return s


# ---------------------------------------------------------------- correcciones

def aplicar_correcciones(cuadros) -> None:
    """Aplica datos/correcciones.csv: valores revisados a mano contra el PDF.

    Columnas: mes, cuadro (nombre del CSV sin "cuadro_"), fila (primera
    columna del cuadro, o el periodo en las series), columna, valor,
    revisado_por, nota.
    """
    ruta = DATOS / "correcciones.csv"
    if not ruta.exists():
        return
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        correcciones = list(csv.DictReader(fh))
    cambiadas = confirmadas = 0
    for c in correcciones:
        d = cuadros.get(c["cuadro"], {}).get(c["mes"])
        if d is None:
            continue  # ese mes todavía no tiene OCR
        donde = f"{c['mes']} {c['cuadro']} [{c['fila']} / {c['columna']}]"
        if c["columna"] not in d["columnas"][1:]:
            print(f"CORRECCIÓN NO APLICADA {donde}: no existe la columna")
            continue
        col = d["columnas"].index(c["columna"])
        filas = [f for f in d["filas"] if str(f[0]).strip() == c["fila"].strip()]
        if len(filas) != 1:
            print(f"CORRECCIÓN NO APLICADA {donde}: {len(filas)} filas coinciden")
            continue
        nuevo = a_numero(c["valor"])
        if filas[0][col] == nuevo:
            confirmadas += 1
        else:
            print(f"Corrección {donde}: {filas[0][col]!r} -> {nuevo!r} ({c['revisado_por']})")
            filas[0][col] = nuevo
            cambiadas += 1
        d["revisados"] = d.get("revisados", 0) + 1
    print(f"Correcciones: {cambiadas} cambiaron un valor, {confirmadas} confirmaron el que ya había.")


def unificar_etiquetas(cuadros) -> None:
    """Escribe igual las filas que el OCR leyó con una letra de diferencia
    entre meses (p. ej. "Multiregional" / "Multirregional"): se usa la forma
    más frecuente."""
    import difflib
    for clave, por_mes in cuadros.items():
        if clave.startswith("muertos") or not por_mes:
            continue
        if next(iter(por_mes.values()))["columnas"] == ["periodo", "valor"]:
            continue
        frecuencia = Counter(f[0] for d in por_mes.values() for f in d["filas"])
        for m, d in por_mes.items():
            for fila in d["filas"]:
                e = fila[0]
                parecidas = [o for o in frecuencia if o != e and frecuencia[o] > frecuencia[e]
                             and difflib.SequenceMatcher(None, e.lower(), o.lower()).ratio() >= 0.9]
                if parecidas:
                    nueva = max(parecidas, key=lambda o: frecuencia[o])
                    d["avisos"].append(f"fila leída como {e!r}; se escribe {nueva!r} como en los demás meses")
                    fila[0] = nueva


ORIGEN_DERIVADO = "cuadro de muertos y/o heridos del mes (fila TOTAL)"


def completar_series(cuadros) -> None:
    """Si un reporte no trae la serie de 13 meses de muertos o de heridos, se
    agrega el dato de su propio mes tomado de la fila TOTAL del cuadro de
    muertos y/o heridos (decisión del autor, 2026-11-30). Esos valores quedan
    con origen = ORIGEN_DERIVADO en el CSV."""
    mh = cuadros.get("muertos_y_o_heridos_en_conflictos_sociales", {})
    for serie, columna in (("muertos_en_conflictos_sociales", "Muertos Total"),
                           ("heridos_en_conflictos_sociales", "Heridos Total")):
        if serie not in cuadros:
            continue
        for m, d in mh.items():
            if m in cuadros[serie] or columna not in d["columnas"]:
                continue
            total = next((f for f in d["filas"] if f[0] == "TOTAL"), None)
            if total is None:
                continue
            valor = total[d["columnas"].index(columna)]
            cuadros[serie][m] = {
                "tema": next(iter(cuadros[serie].values()))["tema"], "numero": d["numero"],
                "columnas": ["periodo", "valor"], "filas": [[m, valor]], "pagina": d["pagina"],
                "derivado": True,
                "avisos": [f"el reporte no trae esta serie; {m} = {valor} se tomó de {columna} "
                           f"en el cuadro {d['numero']} (muertos y/o heridos)"],
            }


# ---------------------------------------------------------------- principal

def main() -> None:
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--solo-completos", action="store_true",
                   help="usa solo los PDFs con las 5 páginas ya procesadas por OCR")
    args = p.parse_args()

    carpetas = sorted(d for d in OCR.iterdir() if d.is_dir())
    if args.solo_completos:
        incompletos = [d.name for d in carpetas if len(list(d.glob("pagina-*.json"))) < 5]
        carpetas = [d for d in carpetas if d.name not in incompletos]
        if incompletos:
            print(f"Se dejan fuera por OCR incompleto: {incompletos}")
    inventario = []
    cuadros = defaultdict(dict)  # clave -> mes -> dict
    for carpeta in carpetas:
        mes = mes_del_pdf(carpeta.name)
        paginas = sorted(carpeta.glob("pagina-*.json"))
        if len(paginas) < 5:
            print(f"AVISO: {carpeta.name} tiene {len(paginas)} página(s) con OCR; faltan páginas.")
        for ruta in paginas:
            pagina = int(ruta.stem.split("-")[1])
            for numero, titulo, unidad, cuerpo in bloques_de_cuadros(renglones_de_pagina(ruta)):
                tema = RE_PERIODO.sub("", titulo).strip(" ,")
                clave = slug(tema)
                avisos: list[str] = []
                k_meses = es_serie(cuerpo)
                if k_meses is not None:
                    columnas, filas = leer_serie(cuerpo, k_meses, mes, avisos)
                    forma = "serie mensual"
                else:
                    columnas, filas = leer_por_filas(cuerpo, avisos)
                    forma = "por filas"
                inventario.append({
                    "pdf": carpeta.name, "mes": mes, "pagina": pagina, "cuadro_n": numero,
                    "titulo": titulo, "unidad": unidad, "forma": forma, "filas": len(filas),
                })
                cuadros[clave][mes] = {
                    "tema": tema, "numero": numero, "columnas": columnas, "filas": filas,
                    "avisos": avisos, "pagina": pagina,
                }

    aplicar_correcciones(cuadros)
    unificar_etiquetas(cuadros)
    completar_series(cuadros)

    with open(DATOS / "cuadros_por_pdf.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(inventario[0]))
        w.writeheader()
        w.writerows(inventario)

    meses = sorted({mes_del_pdf(c.name) for c in carpetas})
    print(f"\n{len(inventario)} cuadros en {len(carpetas)} PDF(s). Inventario: datos/cuadros_por_pdf.csv\n")

    for clave, por_mes in sorted(cuadros.items()):
        if len(por_mes) < len(meses):
            faltan = [m for m in meses if m not in por_mes]
            print(f"- No se repite en todos los meses ({len(por_mes)}/{len(meses)}): {clave}; falta en {faltan}")
            continue
        # Encabezado: el más frecuente entre los meses; se usa en los meses con
        # el mismo número de columnas (el OCR a veces lee distinto un encabezado).
        comun = Counter(tuple(d["columnas"]) for d in por_mes.values()).most_common(1)[0][0]
        ruta = DATOS / f"cuadro_{clave}.csv"
        es_serie_csv = list(comun) == ["periodo", "valor"]
        with open(ruta, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["mes", "cuadro_n"] + list(comun) + (["origen"] if es_serie_csv else []))
            for mes in meses:
                d = por_mes[mes]
                propias = list(d["columnas"])
                if len(propias) != len(comun):
                    d["avisos"].append(f"{len(propias)} columnas en vez de {len(comun)} ({propias}); MES OMITIDO")
                    d["omitido"] = True
                    continue
                # Las columnas se ubican por nombre (el orden cambia entre
                # meses, p. ej. en el cuadro 7); las que el OCR leyó con otro
                # nombre se emparejan por posición entre las que sobran.
                orden = [0] + [propias.index(c) if c in propias[1:] else None for c in comun[1:]]
                libres = [i for i in range(1, len(propias)) if i not in orden]
                for k, v in enumerate(orden):
                    if v is None:
                        orden[k] = libres.pop(0)
                        d["avisos"].append(f"columna leída como {propias[orden[k]]!r}; se toma como {comun[k]!r}")
                if orden != list(range(len(orden))) and sorted(propias[1:]) == sorted(comun[1:]):
                    d["avisos"].append("columnas en otro orden que en los demás meses; se alinearon por nombre")
                origen = ([ORIGEN_DERIVADO if d.get("derivado") else "serie de 13 meses"]
                          if es_serie_csv else [])
                for fila in d["filas"]:
                    w.writerow([mes, d["numero"]] + [fila[i] for i in orden] + origen)
        print(f"+ {ruta.name}  ({por_mes[meses[0]]['tema']})")
        print("    filas por mes: " + ", ".join(
            f"{m}: {'OMITIDO' if por_mes[m].get('omitido') else len(por_mes[m]['filas'])}" for m in meses))
        for m in meses:
            for a in por_mes[m]["avisos"]:
                print(f"    aviso {m} (cuadro {por_mes[m]['numero']}, p.{por_mes[m]['pagina']}): {a}")

    revisar_consistencia(cuadros)

    # Todos los avisos en un CSV, para revisarlos contra los PDFs.
    with open(DATOS / "avisos.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["mes", "cuadro", "cuadro_n", "pagina", "aviso"])
        for clave, por_mes in sorted(cuadros.items()):
            for m, d in sorted(por_mes.items()):
                for a in d["avisos"]:
                    w.writerow([m, clave, d["numero"], d["pagina"], a])
    print("\nAvisos para revisar: datos/avisos.csv")


def revisar_consistencia(cuadros) -> None:
    """Compara datos que los reportes repiten, para detectar lecturas perdidas.

    - Un mismo mes aparece en la serie de 13 meses de varios reportes: los
      valores deberían coincidir.
    - El último mes de la serie de heridos/muertos es el mes del reporte y
      debería coincidir con la fila TOTAL del cuadro de muertos y/o heridos.
    """
    print("\nConsistencia entre cuadros:")
    problemas = 0
    for clave, por_mes in sorted(cuadros.items()):
        if por_mes and next(iter(por_mes.values()))["columnas"] != ["periodo", "valor"]:
            continue
        valores = defaultdict(dict)  # periodo -> mes del reporte -> valor
        for m, d in por_mes.items():
            for periodo, v in d["filas"]:
                valores[periodo][m] = v
        for periodo, por_reporte in sorted(valores.items()):
            if len(set(por_reporte.values())) > 1:
                problemas += 1
                detalle = ", ".join(f"reporte {m}: {v}" for m, v in sorted(por_reporte.items()))
                aviso = f"{periodo} no coincide entre reportes ({detalle})"
                print(f"  {clave}: {aviso}")
                for m in por_reporte:
                    por_mes[m]["avisos"].append(aviso)

    # Cuadros por filas: las filas deben sumar la fila TOTAL en cada columna
    # de conteo (no en "%"), y conviene saber qué filas aparecen o faltan
    # respecto de los demás meses (p. ej. Callao no figura en abril 2026).
    for clave, por_mes in sorted(cuadros.items()):
        if not por_mes or next(iter(por_mes.values()))["columnas"] == ["periodo", "valor"]:
            continue
        todas = Counter(f[0] for d in por_mes.values() for f in d["filas"])
        for m, d in sorted(por_mes.items()):
            total = next((f for f in d["filas"] if f[0] == "TOTAL"), None)
            if total is None:
                continue
            for i, col in enumerate(d["columnas"][1:], start=1):
                if "%" in col or not isinstance(total[i], (int, float)):
                    continue
                suma = sum(f[i] for f in d["filas"] if f[0] != "TOTAL" and isinstance(f[i], (int, float)))
                if suma != total[i]:
                    problemas += 1
                    aviso = f"columna {col!r}: las filas suman {suma}, pero TOTAL dice {total[i]}"
                    print(f"  {clave} {m}: {aviso}")
                    d["avisos"].append(aviso)
            if clave.startswith("muertos"):
                continue  # los casos cambian cada mes
            propias = {f[0] for f in d["filas"]}
            faltan = [e for e, n in todas.items() if n >= len(por_mes) / 2 and e not in propias]
            if faltan:
                aviso = f"no trae las filas {faltan}, que sí aparecen en la mayoría de meses"
                print(f"  {clave} {m}: {aviso}")
                d["avisos"].append(aviso)

    mh = cuadros.get("muertos_y_o_heridos_en_conflictos_sociales", {})
    for serie, columna in (("heridos_en_conflictos_sociales", "Heridos Total"),
                           ("muertos_en_conflictos_sociales", "Muertos Total")):
        for m, d in sorted(cuadros.get(serie, {}).items()):
            if m not in mh or columna not in mh[m]["columnas"]:
                continue
            total = next((f for f in mh[m]["filas"] if f[0] == "TOTAL"), None)
            ultimo = dict(d["filas"]).get(m)
            if total is not None and total[mh[m]["columnas"].index(columna)] != ultimo:
                problemas += 1
                aviso = (f"la serie dice {ultimo} para {m}, pero el cuadro {mh[m]['numero']} "
                         f"(muertos y/o heridos) dice {columna} = {total[mh[m]['columnas'].index(columna)]}")
                print(f"  {serie}: {aviso}")
                d["avisos"].append(aviso)
    if not problemas:
        print("  sin diferencias")


if __name__ == "__main__":
    main()
