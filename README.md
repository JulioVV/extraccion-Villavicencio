# Extracción de datos: violencia en los conflictos sociales y radio de Loreto

Ejercicio de la clase 2. Se extraen datos de dos fuentes que no vienen listas
para analizar —reportes de la Defensoría del Pueblo escaneados como imagen y
señales de radio en vivo— y se resumen en un informe de dos páginas,
[`informe/informe.docx`](informe/informe.docx), y en una presentación de
cuatro diapositivas, [`presentacion/presentacion.pptx`](presentacion/presentacion.pptx).

**Pregunta:** ¿cuántos muertos y heridos dejaron los conflictos sociales
registrados por la Defensoría entre agosto de 2025 y julio de 2026, en qué
casos se concentraron, y aparece el tema en la radio local de Loreto?

**Hallazgo:** en los 10 meses revisados hubo 4 muertos y 149 heridos; 128 de
esos heridos (86 %) corresponden a un solo caso, la crisis política de octubre
de 2025. En 10 minutos de radio loretana grabados no hubo noticias sobre
conflictos.

## Qué hice

1. **OCR de los reportes.** Los 10 PDFs escaneados (sin capa de texto) se
   leyeron con PaddleOCR, repartiendo las páginas en 4 procesos.
2. **Reconstrucción de cuadros.** A partir de la posición de cada texto se
   rearmaron las columnas de los 80 cuadros. Los 8 temas que aparecen todos los
   meses quedaron en un CSV cada uno, con una columna `mes`.
3. **Revisión contra las imágenes.** El script marca lecturas dudosas y
   compara datos que los reportes repiten (series de 13 meses, totales contra
   la suma de filas). Las dudas se revisaron a mano contra el PDF.
4. **Radio.** Se grabaron 5 minutos de dos radios de Loreto a la vez, se
   transcribieron con Whisper y cada tramo se clasificó como noticia, anuncio,
   música, publicidad o ruido, con cita literal comprobada.
5. **Informe.** Un script genera el Word directamente desde los CSV.

## De dónde vienen los datos

| Fuente | Qué es | Dónde está |
|---|---|---|
| Defensoría del Pueblo | Reportes Mensuales de Conflictos Sociales N.° 258–269 (ago-2025 a jul-2026; faltan nov-25 y ene-26), 5 páginas por reporte. <https://www.defensoria.gob.pe/categorias_de_documentos/reportes/> | `insumos-clase2/pdfs-escaneados/` (no se suben: ver abajo) |
| Catálogo de radios | 348 radios del Perú con su señal en vivo, del proyecto [Tremor](https://github.com/nicosil02/tremor) de Nicolás Silva Andújar (licencia MIT) | `insumos-clase2/radios.csv` |
| Grabación propia | Radio Loreto (Maynas) y La Loretana FM (Ucayali), 30/11/2026 ~21:15, 5 min cada una | `audio/` (no se sube) |

## Qué hay en el repositorio

```
insumos-clase2/        datos de partida (radios.csv y LEEME; los PDFs no se suben)
scripts/
  ocr_pdfs.py          OCR de los PDFs -> datos/ocr/<reporte>/pagina-NN.txt y .json
  extraer_cuadros.py   cuadros -> datos/cuadro_<tema>.csv, inventario y avisos
  grabar_radios.py     graba varias radios a la vez -> audio/ y audio/grabaciones.csv
  transcribir_audios.py Whisper -> datos/transcripciones/ (no se suben)
  armar_radios.py      anotaciones + transcripciones -> datos/radios.csv y radios_otros.csv
  generar_informe.py   CSV -> informe/informe.docx
  generar_presentacion.py CSV y OCR -> presentacion/presentacion.pptx
datos/
  cuadro_*.csv         un CSV por cuadro que se repite los 10 meses (columna mes)
  cuadros_por_pdf.csv  qué cuadro está en qué reporte y página
  correcciones.csv     valores revisados a mano contra el PDF (se aplican solos)
  avisos.csv           lecturas dudosas y contradicciones detectadas
  anotaciones_radios.csv  clasificación de cada tramo de audio
  radios.csv           una fila por noticia o anuncio (radio, provincia, minuto, tema, lugar, cita)
  radios_otros.csv     música, publicidad y ruido, marcados aparte
  ocr/                 texto de cada página, renglón por renglón, con coordenadas
informe/informe.docx   informe de dos páginas
presentacion/
  presentacion.pptx    4 diapositivas: pregunta, tabla, hallazgo y un error encontrado al verificar
  fuente/              la misma presentación hecha como artifact de Claude (deck.json, deck.css
                       y el HTML de cada diapositiva)
```

No se suben (ver `.gitignore`): los PDFs, los audios, el entorno de Python y
las transcripciones completas de radio, que son casi todo letras de canciones.

## Cómo repetirlo

Requisitos: Windows o Linux, Python 3.13 y unos 2 GB libres (1 GB el entorno,
0,6 GB los modelos de PaddleOCR y Whisper, que se descargan solos la primera vez).

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Copia los PDFs en `insumos-clase2/pdfs-escaneados/` y corre, en orden:

```powershell
.venv\Scripts\python.exe scripts\ocr_pdfs.py                # ~1 h en CPU (i7, 4 núcleos)
.venv\Scripts\python.exe scripts\extraer_cuadros.py         # segundos
.venv\Scripts\python.exe scripts\grabar_radios.py --medios "Radio Loreto" "La Loretana FM" --minutos 5
.venv\Scripts\python.exe scripts\transcribir_audios.py      # ~3 min
.venv\Scripts\python.exe scripts\armar_radios.py
.venv\Scripts\python.exe scripts\generar_informe.py
.venv\Scripts\python.exe scripts\generar_presentacion.py
```

La grabación capta lo que suena en ese momento, así que otra corrida tendrá
otro audio; hay que volver a clasificar los tramos en
`datos/anotaciones_radios.csv` antes de `armar_radios.py`.

## Decisiones y problemas encontrados

- **Guiones leídos como números.** Los ceros se imprimen como «-» tenue y el
  OCR los leyó como «4», «a», «1» o «=». Regla: lectura de confianza < 0,5 o del
  tamaño de un guion = 0, con aviso. Cuatro casos se verificaron a mano
  (`datos/correcciones.csv`).
- **Formato cambiante entre meses.** Encabezados partidos o mal leídos («9%»,
  «9/6», «%%»), columnas en otro orden, cuadros que cambian de número, nombres en
  dos líneas. Las columnas se ubican por la posición de los números y se
  alinean por nombre.
- **Contradicciones de la propia Defensoría** (verificadas en las imágenes, se
  dejan como dicen los reportes y quedan en `datos/avisos.csv`): heridos de
  set-25 (1 en su reporte, «-» después); heridos de mar-26 (serie «-», cuadro
  del mes 2); fila TOTAL de jul-26 en «-» con un caso de 7 heridos; actividades
  socioambientales de ago-25 que suman 100 con TOTAL 98; Callao ausente desde
  abr-26; nuevos conflictos de may-26 (8 o 4 según el reporte).
- **Series incompletas.** Oct-25, feb-26 y jun-26 no traen la serie de
  muertos; el dato de su mes se toma del cuadro de muertos y/o heridos
  (columna `origen`).
- **Técnicos.** Paddle 3.3 falla en CPU con oneDNN activado (se desactiva);
  faster-whisper 1.2.1 no es compatible con PyAV 19 al leer audio (el audio se
  decodifica aparte); una grabación AAC trajo un trozo dañado que se salta.

## Presentación

[`presentacion/presentacion.pptx`](presentacion/presentacion.pptx) resume el
trabajo en cuatro diapositivas, con las cifras calculadas desde los CSV:

1. **La pregunta** y las dos fuentes.
2. **Tabla** de muertos y heridos por mes: 4 muertos, 149 heridos y 96 heridos
   PNP/FFAA en 10 reportes.
3. **Hallazgo:** el 86 % de los heridos (128 de 149) viene de la crisis
   política de octubre de 2025; 94 de ellos eran policías o militares.
4. **Un error encontrado al verificar:** en el reporte de agosto de 2025 el OCR
   leyó dos guiones como «4» y «a». Se detectó por la confianza del OCR
   (0,26 y 0,21), por el tamaño de la caja (13 y 12 px frente a 21–23 px de un
   dígito) y se confirmó contra la imagen. Sin corregirlo, setiembre de 2024
   tendría 4 muertos en vez de 0.

Autor: Julio Villavicencio Vásquez.
