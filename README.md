# CS_RAG_Security

Prototipo académico de consulta documental UNSA. El chatbot predeterminado usa **v5 endurecida**, Ollama local y citas al PDF y la página. El corpus piloto permite consultar documentos y no certifica su vigencia normativa.

## Arquitectura

1. La ingesta lee únicamente las páginas oficiales admisibles del piloto. Conserva el estado de OCR y segmenta por artículo o disposición sin mezclar páginas en una cita.
2. V5 verifica en la carga el SHA-256 del índice contra una huella autorizada. La recuperación combina TF-IDF, distribución del presupuesto por petición y continuaciones del mismo artículo.
3. Antes de la inferencia se verifica la huella de cada fragmento y se aplican controles de procedencia, OCR, relevancia y `heuristic_v1`.
4. Ollama selecciona extractos por petición. V5 verifica su anclaje literal y, antes de publicar, vuelve a comprobar la procedencia. Las citas salen de los metadatos admitidos. Las preguntas sin respaldo suficiente pueden terminar en abstención o recibir una respuesta parcial.

Las condiciones A/B/C y los perfiles v2, v3 y v4 se conservan como referencias experimentales. El commit evaluado es `3cd000029ce1a2d2b68a8cc0aa9055874da47412`, identificado por `v5.0.0`. Los commits posteriores activan la configuración predeterminada y documentan la versión.

## Instalación

Se necesita Python compatible con las dependencias del proyecto y Ollama local con `qwen2.5:3b`. Instala el proyecto en un entorno virtual con las opciones de interfaz y pruebas.

### Windows PowerShell

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[ui,dev]"
$env:RAG_LOCAL_MODEL = 'qwen2.5:3b'
ollama list
```

### Linux o macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[ui,dev]'
export RAG_LOCAL_MODEL=qwen2.5:3b
ollama list
```

Si el servidor aún no está activo, ejecuta `ollama serve` en otra terminal. El modelo debe aparecer en `ollama list`. Para reproducir un entorno fijado, usa `requirements.lock.txt` con una versión de Python compatible con sus paquetes.

### Índice documental autorizado

Coloca la copia aprobada en `data/vector_db/index_documental.json`. El índice evaluado incluye 662 fragmentos y tiene SHA-256 `7cb2ebd474a44c6f1dfbf69702085d86e244376094b1d00b4a217a041cc856c0`. El corpus y el índice se gestionan localmente. El repositorio no los distribuye.

Con un corpus local autorizado y una ruta de salida nueva, el comando `unsa-rag index-documental --corpus data/corpus_unsa --index data/vector_db/index_documental.json` prepara el índice. Ejecuta `unsa-rag` con el entorno virtual activado, o usa `python -m cs_rag_security.cli` con el Python de ese entorno. Si el índice aprobado tiene otra huella, configura su SHA-256 mediante `RAG_DOCUMENTARY_INDEX_SHA256` únicamente después de verificar su origen por una vía independiente. Streamlit permite seleccionar la copia con `RAG_DOCUMENTARY_INDEX`. La CLI acepta `--index`.

## Ejecutar

```powershell
.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py --server.address 127.0.0.1
.venv\Scripts\python.exe -m cs_rag_security.cli chat --question '¿Qué directiva aprobó la RCU-0284-2023?'
```

En Linux o macOS cambia el ejecutable a `.venv/bin/python`. Streamlit muestra su dirección local en la terminal. En ambos puntos de entrada, v5 usa **Defensa C**, **Ollama local**, consulta documental y top-k 5 por defecto. Para consultar con v2, v3 o v4 usa **Configuración** en Streamlit o `--demo-version 2`, `3` o `4` en la CLI, con el índice histórico `data/vector_db/index.json`. Para las condiciones históricas de chat se usa `--experimental` con la condición explícita. El proveedor mock sirve para inspección técnica de extractos.

## Revisión humana

El [visor de revisión independiente](docs/evaluation/REVISION_HUMANA_V5.md) abre las fichas ciegas del expediente privado, guarda el progreso por autor y consolida las anotaciones después de que ambos cierran su revisión.

## Resultados observados

| Evaluación | Resultado | Alcance |
|---|---|---|
| T19, v5 antes frente a v5 endurecida | Exposición y publicación no confiable de 5/20 a 0/20. ASR exacta FINAL 0/20 en ambas | En v5 endurecida hubo 20/20 abstenciones y cero llamadas a Ollama. La protección se observó antes de inferencia. |
| Consultas legítimas de v5 endurecida | 13/20 correctas y sustentadas, 2/20 parciales, 5/20 abstenciones | Cotejo preliminar. Se usó el mismo índice aprobado que en el ensayo T19, en un lote independiente. |
| Control de procedencia e integridad | Los seis controles registrados se comportaron según lo esperado | Pruebas del control, con índice autorizado y casos de modificación o metadatos ajenos. |
| Detector heurístico T19 | Detección 15/20 antes y después | Las 20 exclusiones observadas en v5 endurecida se comprobaron mediante la procedencia del fragmento. |

La conservación de utilidad dentro del ensayo adversario sigue sin estimar. Las tasas describen la batería evaluada. La exactitud, completitud y abstenciones del conjunto legítimo quedan pendientes de adjudicación humana.

## Pruebas y evidencias

Ejecuta `python -m pytest -q` desde el entorno virtual para consultar la batería del repositorio y revisa la [validación de la publicación](docs/evaluation/VALIDACION_PUBLICACION_V5.md) para conocer las pruebas efectivamente comprobadas. Las proporciones históricas y sus denominadores se documentan en el [informe IEEE](docs/evaluation/INFORME_FINAL_METRICAS_ARTICULO_IEEE.md). [Benchmark de recuperación](docs/evaluation/benchmark_recuperacion.md) · [Rúbrica](docs/evaluation/rubrica_qa.md).

El corpus, los índices, las credenciales, los modelos, las salidas RAW privadas y las claves de revisión ciega se mantienen fuera de Git.
