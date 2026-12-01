"""Lee con PaddleOCR los PDFs escaneados y guarda el texto de cada página.

Por cada página escribe, en datos/ocr/<nombre-del-pdf>/:
  pagina-NN.txt   el texto renglón por renglón; los fragmentos que caen en el
                  mismo renglón (por ejemplo, celdas de un cuadro) van
                  separados por un tabulador, de izquierda a derecha.
  pagina-NN.json  cada fragmento con su caja (x1, y1, x2, y2), su confianza y
                  el renglón al que se asignó, para revisar o rearmar cuadros.

Reparte las páginas entre varios procesos; cada proceso carga su propio
PaddleOCR. Las páginas ya procesadas se saltan, salvo que se use --rehacer.

Uso (desde la carpeta del proyecto):
  .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py                  # todos los PDFs
  .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py --pdf reporte-258  # solo los que contienen ese texto
  .venv\\Scripts\\python.exe scripts\\ocr_pdfs.py --procesos 2 --hilos 2
"""

import argparse
import json
import os
import statistics
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA = RAIZ / "insumos-clase2" / "pdfs-escaneados"
SALIDA = RAIZ / "datos" / "ocr"

# Las páginas vienen escaneadas a ~143 ppp (unos 1180 x 1650 px); renderizar
# a escala 2 (144 ppp) recupera esa resolución sin inventar píxeles.
ESCALA = 2.0

_ocr = None  # una instancia de PaddleOCR por proceso


def _iniciar_proceso(hilos: int) -> None:
    """Carga PaddleOCR una sola vez en cada proceso trabajador."""
    global _ocr
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    import logging
    for nombre in ("httpx", "huggingface_hub", "paddlex", "ppocr"):
        logging.getLogger(nombre).setLevel(logging.WARNING)

    from paddleocr import PaddleOCR
    _ocr = PaddleOCR(
        lang="es",
        device="cpu",
        cpu_threads=hilos,
        # Con oneDNN activado, paddlepaddle 3.3 falla en CPU con
        # "ConvertPirAttribute2RuntimeAttribute not support".
        enable_mkldnn=False,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )


def _agrupar_en_renglones(fragmentos: list[dict]) -> list[list[dict]]:
    """Junta en un mismo renglón los fragmentos cuyo centro vertical coincide."""
    if not fragmentos:
        return []
    altura = statistics.median(f["caja"][3] - f["caja"][1] for f in fragmentos)
    tolerancia = max(altura * 0.5, 4)

    renglones: list[list[dict]] = []
    for f in sorted(fragmentos, key=lambda f: (f["caja"][1] + f["caja"][3]) / 2):
        centro = (f["caja"][1] + f["caja"][3]) / 2
        if renglones:
            actual = renglones[-1]
            centro_actual = statistics.mean((g["caja"][1] + g["caja"][3]) / 2 for g in actual)
            if abs(centro - centro_actual) <= tolerancia:
                actual.append(f)
                continue
        renglones.append([f])

    for r in renglones:
        r.sort(key=lambda f: f["caja"][0])
    return renglones


def procesar_pagina(ruta_pdf: str, indice: int, destino: str) -> tuple[str, int, int, float]:
    """Hace OCR de una página y escribe su .txt y su .json."""
    import numpy as np
    import pypdfium2 as pdfium

    inicio = time.time()
    doc = pdfium.PdfDocument(ruta_pdf)
    try:
        imagen = doc[indice].render(scale=ESCALA).to_pil().convert("RGB")
    finally:
        doc.close()
    bgr = np.ascontiguousarray(np.asarray(imagen)[:, :, ::-1])  # PaddleOCR espera BGR

    resultado = _ocr.predict(bgr)[0]
    fragmentos = [
        {"texto": t, "confianza": round(float(s), 4), "caja": [int(v) for v in c]}
        for t, s, c in zip(resultado["rec_texts"], resultado["rec_scores"], resultado["rec_boxes"])
        if t.strip()
    ]
    renglones = _agrupar_en_renglones(fragmentos)
    for n, renglon in enumerate(renglones, start=1):
        for f in renglon:
            f["renglon"] = n

    base = Path(destino) / f"pagina-{indice + 1:02d}"
    base.with_suffix(".txt").write_text(
        "\n".join("\t".join(f["texto"] for f in r) for r in renglones) + "\n", encoding="utf-8"
    )
    base.with_suffix(".json").write_text(
        json.dumps(
            {
                "pdf": Path(ruta_pdf).name,
                "pagina": indice + 1,
                "ancho_px": imagen.width,
                "alto_px": imagen.height,
                "fragmentos": [f for r in renglones for f in r],
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return Path(ruta_pdf).name, indice + 1, len(renglones), time.time() - inicio


def main() -> None:
    nucleos = os.cpu_count() or 4
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pdf", help="procesa solo los PDFs cuyo nombre contiene este texto")
    p.add_argument("--procesos", type=int, default=max(1, nucleos // 2),
                   help=f"procesos en paralelo (por defecto {max(1, nucleos // 2)})")
    p.add_argument("--hilos", type=int, default=2, help="hilos de CPU por proceso (por defecto 2)")
    p.add_argument("--rehacer", action="store_true", help="vuelve a procesar páginas ya hechas")
    args = p.parse_args()

    import pypdfium2 as pdfium

    pdfs = sorted(ENTRADA.glob("*.pdf"))
    if args.pdf:
        pdfs = [f for f in pdfs if args.pdf in f.name]
    if not pdfs:
        raise SystemExit(f"No hay PDFs que coincidan en {ENTRADA}")

    tareas = []
    for pdf in pdfs:
        destino = SALIDA / pdf.stem
        destino.mkdir(parents=True, exist_ok=True)
        doc = pdfium.PdfDocument(str(pdf))
        paginas = len(doc)
        doc.close()
        for i in range(paginas):
            if args.rehacer or not (destino / f"pagina-{i + 1:02d}.txt").exists():
                tareas.append((str(pdf), i, str(destino)))

    if not tareas:
        print("Nada que hacer: todas las páginas ya tienen su texto (usa --rehacer para repetir).")
        return

    procesos = min(args.procesos, len(tareas))
    print(f"{len(pdfs)} PDF(s), {len(tareas)} página(s) pendientes; "
          f"{procesos} proceso(s) x {args.hilos} hilo(s). Cargando PaddleOCR en cada proceso...")
    inicio = time.time()
    errores = 0
    with ProcessPoolExecutor(max_workers=procesos, initializer=_iniciar_proceso,
                             initargs=(args.hilos,)) as pool:
        futuros = {pool.submit(procesar_pagina, *t): t for t in tareas}
        for hechas, fut in enumerate(as_completed(futuros), start=1):
            pdf, i, _ = futuros[fut]
            try:
                nombre, pagina, n_renglones, segundos = fut.result()
                print(f"[{hechas}/{len(tareas)}] {nombre} p.{pagina}: "
                      f"{n_renglones} renglones ({segundos:.1f}s)", flush=True)
            except Exception as e:  # sigue con las demás páginas
                errores += 1
                print(f"[{hechas}/{len(tareas)}] ERROR en {Path(pdf).name} p.{i + 1}: {e!r}", flush=True)

    print(f"Listo en {time.time() - inicio:.0f}s. Resultados en {SALIDA}"
          + (f" ({errores} página(s) con error)" if errores else ""))


if __name__ == "__main__":
    main()
