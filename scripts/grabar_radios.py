"""Graba a la vez varias radios del catálogo insumos-clase2/radios.csv.

Guarda cada señal tal como llega (MP3 o AAC, sin recodificar) en audio/ y
anota el resultado en audio/grabaciones.csv. Si una señal se corta, intenta
reconectarse hasta completar el tiempo pedido.

Uso (desde la carpeta del proyecto):
  .venv\\Scripts\\python.exe scripts\\grabar_radios.py --departamento Loreto --max 2
  .venv\\Scripts\\python.exe scripts\\grabar_radios.py --medios "Radio Loreto" "La Loretana FM" --minutos 5

Sin --medios elige, entre las que respondieron (respondio_30nov = si), hasta
--max radios del departamento, de provincias distintas si se puede.
"""

import argparse
import csv
import re
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "insumos-clase2" / "radios.csv"
AUDIO = RAIZ / "audio"

EXTENSIONES = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/aac": ".aac",
               "audio/aacp": ".aac", "audio/x-aac": ".aac", "application/ogg": ".ogg", "audio/ogg": ".ogg"}


def slug(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def elegir(filas, departamento, maximo):
    candidatas = [f for f in filas if f["departamento"].lower() == departamento.lower()
                  and f["respondio_30nov"].strip().lower() == "si"]
    elegidas, provincias = [], set()
    for f in candidatas:  # primero una por provincia
        if f["provincia"] not in provincias and len(elegidas) < maximo:
            elegidas.append(f)
            provincias.add(f["provincia"])
    for f in candidatas:
        if f not in elegidas and len(elegidas) < maximo:
            elegidas.append(f)
    return elegidas


def grabar(radio: dict, segundos: int, sello: str, resultado: dict) -> None:
    """Graba una radio durante `segundos`; deja el resumen en `resultado`."""
    resultado.update(medio=radio["medio"], provincia=radio["provincia"], stream=radio["stream"],
                     archivo="", bytes=0, segundos_grabados=0.0, reconexiones=0, tipo="", error="")
    fin = time.monotonic() + segundos
    destino = None
    fh = None
    intentos_fallidos = 0
    try:
        while time.monotonic() < fin and intentos_fallidos < 5:
            try:
                with requests.get(radio["stream"], stream=True, timeout=(10, 20),
                                  headers={"User-Agent": "Mozilla/5.0 (grabador-clase)", "Icy-MetaData": "0"}) as r:
                    r.raise_for_status()
                    tipo = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
                    if not tipo.startswith(("audio/", "application/ogg")):
                        raise ValueError(f"la señal no es audio (Content-Type: {tipo or 'vacío'})")
                    if fh is None:
                        resultado["tipo"] = tipo
                        destino = AUDIO / f"{slug(radio['medio'])}_{sello}{EXTENSIONES.get(tipo, '.audio')}"
                        fh = open(destino, "wb")
                        resultado["archivo"] = destino.name
                        inicio = time.monotonic()
                    else:
                        resultado["reconexiones"] += 1
                    intentos_fallidos = 0
                    for trozo in r.iter_content(chunk_size=16384):
                        if trozo:
                            fh.write(trozo)
                            resultado["bytes"] += len(trozo)
                        if time.monotonic() >= fin:
                            break
            except Exception as e:  # se reintenta mientras quede tiempo
                intentos_fallidos += 1
                resultado["error"] = f"{type(e).__name__}: {e}"[:200]
                time.sleep(3)
        if fh is not None:
            resultado["segundos_grabados"] = round(min(time.monotonic(), fin) - inicio, 1)
            if resultado["bytes"] and time.monotonic() >= fin:
                resultado["error"] = ""  # se completó pese a cortes intermedios
    finally:
        if fh is not None:
            fh.close()


def duracion_audio(ruta: Path) -> float | None:
    """Duración real del archivo según PyAV: decodifica el audio y suma las
    muestras (el AAC crudo de algunas radios no trae marcas de tiempo)."""
    try:
        import av
        muestras, frecuencia = 0, None
        with av.open(str(ruta)) as c:
            paquetes, errores = c.demux(audio=0), 0
            while errores <= 50:
                # Un trozo dañado de la transmisión (falla al leerlo o al
                # decodificarlo) no invalida el resto del archivo.
                try:
                    paquete = next(paquetes)
                except StopIteration:
                    break
                except Exception:  # p. ej. InvalidDataError de PyAV
                    errores += 1
                    continue
                try:
                    for cuadro in paquete.decode():
                        muestras += cuadro.samples
                        frecuencia = cuadro.sample_rate
                except Exception:
                    errores += 1
        return round(muestras / frecuencia, 1) if frecuencia else None
    except Exception:
        return None


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--departamento", default="Loreto")
    p.add_argument("--max", type=int, default=2, help="cuántas radios como máximo (por defecto 2)")
    p.add_argument("--medios", nargs="+", help="nombres exactos de las radios (columna medio)")
    p.add_argument("--minutos", type=float, default=5)
    args = p.parse_args()

    with open(CATALOGO, encoding="utf-8-sig", newline="") as fh:
        filas = list(csv.DictReader(fh))
    if args.medios:
        radios = [f for f in filas if f["medio"] in args.medios]
        faltan = set(args.medios) - {f["medio"] for f in radios}
        if faltan:
            raise SystemExit(f"No están en el catálogo: {sorted(faltan)}")
    else:
        radios = elegir(filas, args.departamento, args.max)
    if not radios:
        raise SystemExit("No hay radios que cumplan el criterio.")

    AUDIO.mkdir(exist_ok=True)
    segundos = int(args.minutos * 60)
    sello = datetime.now().strftime("%Y%m%d-%H%M")
    print(f"Grabando {len(radios)} radio(s) a la vez durante {args.minutos:g} min:")
    for r in radios:
        print(f"  - {r['medio']} ({r['provincia']}) {r['stream']}")

    resultados = [{} for _ in radios]
    hilos = [threading.Thread(target=grabar, args=(r, segundos, sello, res)) for r, res in zip(radios, resultados)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    for res in resultados:
        res["duracion_verificada_s"] = duracion_audio(AUDIO / res["archivo"]) if res["archivo"] else None
        ok = res["bytes"] > 0 and (res["duracion_verificada_s"] or 0) >= segundos * 0.9
        res["grabo"] = "si" if ok else "no"
        res["fecha"] = sello

    registro = AUDIO / "grabaciones.csv"
    nuevo = not registro.exists()
    campos = ["fecha", "medio", "provincia", "stream", "grabo", "archivo", "tipo", "bytes",
              "segundos_grabados", "duracion_verificada_s", "reconexiones", "error"]
    with open(registro, "a", newline="", encoding="utf-8-sig" if nuevo else "utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=campos, extrasaction="ignore")
        if nuevo:
            w.writeheader()
        w.writerows(resultados)

    print("\nResultado:")
    for res in resultados:
        print(f"  [{res['grabo'].upper()}] {res['medio']}: {res['archivo'] or '-'} "
              f"{res['bytes'] / 1e6:.1f} MB, {res['duracion_verificada_s']} s de audio, "
              f"{res['reconexiones']} reconexión(es){'; ' + res['error'] if res['error'] else ''}")
    print(f"Registro: {registro}")


if __name__ == "__main__":
    main()
