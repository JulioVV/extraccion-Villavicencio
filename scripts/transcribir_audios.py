"""Transcribe con Whisper (faster-whisper, CPU) los audios de audio/.

Por cada audio escribe en datos/transcripciones/:
  <nombre>.json  segmentos con inicio/fin (segundos), texto y medidas de
                 calidad de Whisper (avg_logprob, no_speech_prob,
                 compression_ratio), que sirven para detectar música o ruido.
  <nombre>.txt   el texto con marca de tiempo [mm:ss] por segmento.

No se filtra el silencio ni la música antes de transcribir (sin VAD): así los
tramos de música o ruido quedan visibles como segmentos de baja calidad en
lugar de desaparecer.

Uso (desde la carpeta del proyecto):
  .venv\\Scripts\\python.exe scripts\\transcribir_audios.py               # modelo small
  .venv\\Scripts\\python.exe scripts\\transcribir_audios.py --modelo medium
  .venv\\Scripts\\python.exe scripts\\transcribir_audios.py --rehacer
"""

import argparse
import json
import os
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
AUDIO = RAIZ / "audio"
SALIDA = RAIZ / "datos" / "transcripciones"
EXTENSIONES = {".mp3", ".aac", ".ogg", ".m4a", ".wav"}


def mmss(s: float) -> str:
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


def leer_audio(ruta: Path):
    """Decodifica el audio a 16 kHz mono (float32), como lo espera Whisper.

    Se hace aquí y no dentro de faster-whisper porque (1) faster-whisper 1.2.1
    llama a PyAV con un argumento que PyAV 19 ya no acepta y (2) las
    grabaciones de radio pueden traer algún trozo dañado, que se salta.
    """
    import av
    import numpy as np

    partes, errores = [], 0
    remuestreo = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(str(ruta)) as c:
        paquetes = c.demux(audio=0)
        while errores <= 50:
            try:
                paquete = next(paquetes)
            except StopIteration:
                break
            except Exception:
                errores += 1
                continue
            try:
                for cuadro in paquete.decode():
                    for r in remuestreo.resample(cuadro):
                        partes.append(r.to_ndarray().reshape(-1))
            except Exception:
                errores += 1
    for r in remuestreo.resample(None):
        partes.append(r.to_ndarray().reshape(-1))
    audio = np.concatenate(partes).astype(np.float32) / 32768.0
    return audio, errores


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--modelo", default="small", help="tiny, base, small, medium, large-v3 (por defecto small)")
    p.add_argument("--hilos", type=int, default=os.cpu_count() or 4)
    p.add_argument("--rehacer", action="store_true")
    args = p.parse_args()

    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    from faster_whisper import WhisperModel  # importar antes que Paddle si se usan juntos

    audios = sorted(a for a in AUDIO.iterdir() if a.suffix.lower() in EXTENSIONES)
    pendientes = [a for a in audios if args.rehacer or not (SALIDA / f"{a.stem}.json").exists()]
    if not pendientes:
        print("Nada que transcribir.")
        return
    SALIDA.mkdir(parents=True, exist_ok=True)

    print(f"Cargando Whisper {args.modelo} (CPU, int8, {args.hilos} hilos)...")
    modelo = WhisperModel(args.modelo, device="cpu", compute_type="int8", cpu_threads=args.hilos)

    for audio in pendientes:
        inicio = time.time()
        muestras, errores = leer_audio(audio)
        if errores:
            print(f"{audio.name}: se saltaron {errores} trozo(s) dañado(s) del audio")
        segmentos, info = modelo.transcribe(
            muestras, language="es", beam_size=5, vad_filter=False,
            condition_on_previous_text=False,  # evita que una alucinación se repita en cadena
        )
        datos = []
        for s in segmentos:
            datos.append({
                "inicio": round(s.start, 2), "fin": round(s.end, 2), "texto": s.text.strip(),
                "avg_logprob": round(s.avg_logprob, 3), "no_speech_prob": round(s.no_speech_prob, 3),
                "compression_ratio": round(s.compression_ratio, 2),
            })
        (SALIDA / f"{audio.stem}.json").write_text(json.dumps({
            "audio": audio.name, "modelo": args.modelo, "idioma": info.language,
            "duracion_s": round(info.duration, 1), "segmentos": datos,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        (SALIDA / f"{audio.stem}.txt").write_text(
            "\n".join(f"[{mmss(d['inicio'])}] {d['texto']}" for d in datos) + "\n", encoding="utf-8")
        print(f"{audio.name}: {len(datos)} segmentos, {info.duration:.0f}s de audio "
              f"en {time.time() - inicio:.0f}s")


if __name__ == "__main__":
    main()
