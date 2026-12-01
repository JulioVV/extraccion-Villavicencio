"""Arma datos/radios.csv a partir de las transcripciones y de las anotaciones.

Entradas:
  datos/transcripciones/<audio>.json   segmentos de Whisper (transcribir_audios.py)
  datos/anotaciones_radios.csv         clasificación de cada tramo, hecha
                                       leyendo la transcripción (y escuchando
                                       el audio cuando hay duda). Columnas:
      archivo   nombre del audio en audio/
      desde     inicio del tramo, mm:ss
      hasta     fin del tramo, mm:ss
      tipo      noticia | anuncio | musica | publicidad | ruido
      tema      (noticia/anuncio) de qué trata, en pocas palabras
      lugar     (noticia/anuncio) lugar mencionado; vacío si no se menciona
      cita      (noticia/anuncio) fragmento LITERAL de la transcripción
      nota      comentario libre (opcional)
  audio/grabaciones.csv                radio y provincia de cada audio

Salidas:
  datos/radios.csv        una fila por noticia o anuncio: radio, provincia,
                          minuto, tema, lugar, cita literal.
  datos/radios_otros.csv  música, publicidad y ruido, marcados aparte con su
                          tramo de tiempo.

El programa comprueba que cada cita aparezca tal cual en la transcripción de
ese tramo; si no, se detiene y dice cuál falla.
"""

import csv
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TRANSCRIPCIONES = RAIZ / "datos" / "transcripciones"
ANOTACIONES = RAIZ / "datos" / "anotaciones_radios.csv"
GRABACIONES = RAIZ / "audio" / "grabaciones.csv"
TIPOS_NOTICIA = {"noticia", "anuncio"}
TIPOS_OTROS = {"musica", "publicidad", "ruido"}


def segundos(mmss: str) -> float:
    m, s = mmss.strip().split(":")
    return int(m) * 60 + float(s)


def normalizar(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def main() -> None:
    with open(GRABACIONES, encoding="utf-8-sig", newline="") as fh:
        radios = {f["archivo"]: f for f in csv.DictReader(fh)}
    with open(ANOTACIONES, encoding="utf-8-sig", newline="") as fh:
        anotaciones = list(csv.DictReader(fh))

    transcripciones = {}
    noticias, otros, errores = [], [], []
    for n, a in enumerate(anotaciones, start=2):  # n = línea del CSV
        tipo = a["tipo"].strip().lower()
        if tipo not in TIPOS_NOTICIA | TIPOS_OTROS:
            errores.append(f"línea {n}: tipo desconocido {a['tipo']!r}")
            continue
        archivo = a["archivo"].strip()
        if archivo not in radios:
            errores.append(f"línea {n}: {archivo} no está en audio/grabaciones.csv")
            continue
        if archivo not in transcripciones:
            ruta = TRANSCRIPCIONES / f"{Path(archivo).stem}.json"
            transcripciones[archivo] = json.loads(ruta.read_text(encoding="utf-8"))["segmentos"]
        desde, hasta = segundos(a["desde"]), segundos(a["hasta"])
        radio = radios[archivo]
        base = {"radio": radio["medio"], "provincia": radio["provincia"], "archivo": archivo}

        if tipo in TIPOS_OTROS:
            otros.append({**base, "desde": a["desde"], "hasta": a["hasta"], "tipo": tipo,
                          "duracion_s": round(hasta - desde), "nota": a.get("nota", "")})
            continue

        # La cita debe estar, tal cual, en el texto de los segmentos del tramo
        # (con 2 s de margen por si el tramo corta a mitad de un segmento).
        texto = normalizar(" ".join(s["texto"] for s in transcripciones[archivo]
                                    if s["fin"] > desde - 2 and s["inicio"] < hasta + 2))
        cita = normalizar(a["cita"])
        if not cita or cita not in texto:
            errores.append(f"línea {n}: la cita no aparece literal en {archivo} {a['desde']}-{a['hasta']}: {cita[:60]!r}")
            continue
        noticias.append({**base, "minuto": a["desde"], "hasta": a["hasta"], "tipo": tipo,
                         "tema": a["tema"].strip(), "lugar": a["lugar"].strip(), "cita": cita})

    if errores:
        print("Errores en datos/anotaciones_radios.csv:")
        for e in errores:
            print("  -", e)
        sys.exit(1)

    campos = ["radio", "provincia", "minuto", "hasta", "tipo", "tema", "lugar", "cita", "archivo"]
    with open(RAIZ / "datos" / "radios.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=campos)
        w.writeheader()
        w.writerows(noticias)
    campos = ["radio", "provincia", "desde", "hasta", "tipo", "duracion_s", "nota", "archivo"]
    with open(RAIZ / "datos" / "radios_otros.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=campos)
        w.writeheader()
        w.writerows(otros)

    print(f"datos/radios.csv: {len(noticias)} noticias/anuncios")
    print(f"datos/radios_otros.csv: {len(otros)} tramos de música, publicidad o ruido")
    for r in sorted({x['radio'] for x in noticias + otros}):
        por_tipo = {}
        for x in noticias + otros:
            if x["radio"] == r:
                por_tipo[x["tipo"]] = por_tipo.get(x["tipo"], 0) + 1
        print(f"  {r}: " + ", ".join(f"{k} {v}" for k, v in sorted(por_tipo.items())))


if __name__ == "__main__":
    main()
