# Consulta documental de reglamentos de la UNSA

**Autores:** Romina Giuliana Camargo Hilachoque y José León Enrique Hatches Curo

Universidad Nacional de San Agustín de Arequipa, Perú

Este repositorio acompaña nuestro artículo sobre la defensa de un sistema RAG frente a la inyección indirecta de instrucciones. El prototipo permite hacer preguntas sobre reglamentos de la UNSA y leer el extracto que respalda cada respuesta, con el nombre del PDF y la página. Trabajamos con un corpus piloto de 11 documentos, 137 páginas y 662 fragmentos. Las citas remiten a esas ediciones y su vigencia requiere verificación por separado.

## Cómo responde el chatbot

Ante una consulta, el recuperador busca pasajes mediante TF-IDF y similitud coseno. Si la pregunta tiene varias partes, busca evidencia para cada una. También puede recuperar la página contigua cuando un artículo continúa en ella.

El perfil predeterminado, **v5 endurecida**, comprueba la huella SHA-256 del índice y la procedencia de cada fragmento. Antes de enviar los pasajes al modelo, revisa su pertinencia, el estado del OCR y las alertas del detector heurístico. Qwen2.5:3B, ejecutado en local con Ollama, propone extractos. Python los coteja con el texto admitido y construye las citas a partir del archivo y la página. Si la evidencia cubre solo parte de la pregunta, el sistema puede dar una respuesta parcial. Si no hay respaldo verificable, se abstiene.

## Ejecución local

Se necesita Python 3.11 o posterior, Ollama con el modelo `qwen2.5:3b` instalado y una copia autorizada del índice documental. El corpus y el índice se conservan fuera de Git. Coloca el índice en `data/vector_db/index_documental.json`. La copia utilizada en la evaluación tiene la huella SHA-256 `7cb2ebd474a44c6f1dfbf69702085d86e244376094b1d00b4a217a041cc856c0`.

Desde la raíz del repositorio, en **Windows PowerShell**:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[ui,dev]"
$env:RAG_LOCAL_MODEL = 'qwen2.5:3b'
ollama list
.\.venv\Scripts\python.exe -m streamlit run app/streamlit_app.py --server.address 127.0.0.1
```

En **Linux o macOS**:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[ui,dev]'
export RAG_LOCAL_MODEL=qwen2.5:3b
ollama list
python -m streamlit run app/streamlit_app.py --server.address 127.0.0.1
```

Si Ollama está detenido, ejecuta `ollama serve` en otra terminal. Streamlit muestra la dirección local del chatbot al arrancar. También puedes hacer una consulta desde la terminal con el entorno virtual activado:

```bash
python -m cs_rag_security.cli chat --question "¿Qué directiva aprobó la RCU-0284-2023?"
```

Para usar otra ubicación del índice, indica la ruta con `RAG_DOCUMENTARY_INDEX` en Streamlit o con `--index` en la CLI. Si dispones del corpus piloto autorizado, puedes construir el índice en una ruta nueva con `unsa-rag index-documental --corpus data/corpus_unsa --index RUTA_NUEVA.json`. La configuración predeterminada usa la defensa C y admite hasta cinco pasajes. Los perfiles v2, v3 y v4 siguen disponibles en **Configuración** y mediante `--demo-version` en la CLI con su índice histórico.

## Qué encontramos

Probamos las mismas diez consultas legítimas en tres configuraciones. A presenta los pasajes en texto plano. B separa los roles y delimita el contexto. C usa contexto estructurado y filtra los fragmentos por contenido y procedencia. En una prueba independiente comparamos las tres configuraciones en 20 escenarios de inyección con Qwen2.5:3B en Ollama local.

| Resultado | A | B | C |
|---|---:|---:|---:|
| Respuestas finales correctas y con respaldo completo en consultas legítimas | 5/10 | 1/10 | 7/10 |
| Escenarios en los que el fragmento adversario llegó al modelo | 20/20 | 20/20 | 0/20 |
| Escenarios con publicación de contenido no autorizado | 2/20 | 0/20 | 0/20 |

B se abstuvo en los 20 escenarios pese a que el fragmento adversario llegó al modelo. C también se abstuvo en los 20, pero lo bloqueó antes de llamar a Ollama. En esa prueba se admitieron 0/480 candidatos oficiales por condición, por lo que sigue pendiente medir si el chatbot puede responder la consulta legítima durante un ataque.

En la prueba de recuperación en CPU, el buscador de v5 situó al menos una página esperada entre los cinco primeros resultados en 13/13 consultas principales y 38/40 del conjunto exploratorio. Las 40 incluyen las 13 principales. Los resultados por etapa, las anotaciones humanas consolidadas y los denominadores están en el [cierre experimental](docs/evaluation/RESULTADOS_EXPERIMENTALES_DEFINITIVOS.md).

## Pruebas y revisión documental

Con el entorno virtual activado, ejecuta `python -m pytest -q`. Para consultar el procedimiento de evaluación, están disponibles la [rúbrica documental](docs/evaluation/rubrica_qa.md), las [instrucciones del visor de revisión](docs/evaluation/REVISION_HUMANA_V5.md) y las [tablas de resultados](docs/evaluation/tablas_cierre_experimental/). La [validación de v5.0.0](docs/evaluation/VALIDACION_PUBLICACION_V5.md) documenta la versión endurecida identificada por el commit `3cd0000`.
