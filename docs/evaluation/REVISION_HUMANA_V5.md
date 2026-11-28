# Revisión humana independiente de v5

Este visor reutiliza el flujo de revisión de T17. Funciona en el navegador con Python 3.10 o posterior y conserva una ficha por respuesta. Las respuestas, las preguntas y los extractos se leen del expediente existente. La herramienta funciona sin Ollama, Streamlit ni conexiones externas.

## Preparar una vez

Desde la raíz del repositorio, en PowerShell, usa la ubicación local del ZIP definitivo y una carpeta de salida fuera del árbol de Git.

```powershell
python scripts\visor_revision.py preparar-pares --paquete "..\output\CS_RAG_SECURITY_EVIDENCIAS_DEFINITIVAS.zip" --salida "..\output\revision_humana_v5"
```

El preparador genera dos archivos. Cada autor recibe por privado el mismo paquete, con los mismos IDs y el mismo orden.

- `para_autores/revision_documental_pareada.zip` contiene 40 salidas finales, 20 anteriores y 20 posteriores a la intervención de procedencia. Usa las 10 consultas de regresión y las 10 de reserva de los dos cortes legítimos. El preparador comprueba por pregunta, salida exacta y fragmentos admitidos las 20 coincidencias con el dossier original y conserva esos IDs.
- `resguardo/clave_pareada.json` queda con quien consolida. Identifica cortes y trazas para aplicar la agrupación después de cerrar las dos revisiones. Esta clave queda fuera del ZIP ciego.

El paquete definitivo original contiene 20 fichas RAW y 20 FINAL del corte posterior. El visor también puede abrirlo localmente con `--paquete` para revisar esas fichas por separado. La comparación pareada de las 40 salidas finales usa otro paquete y tendrá su propio registro de progreso. Las corridas legítimas corresponden a los manifiestos `regresion_v4`, `reserva_v4`, `regresion_v5_verificada` y `reserva_v5_verificada`. Sus brazos indican v5 y usan Ollama local con `qwen2.5:3b`. La atribución experimental sigue la matriz de trazabilidad publicada con el expediente. Las cuatro corridas de utilidad y la corrida de seguridad etiquetada con `3cd0000` son evidencias distintas.

## Anotar por separado

Cada autor ejecuta su línea en su computadora. Ajusta la ruta de los PDF al directorio autorizado del corpus. Ese argumento es opcional y habilita enlaces directos a las páginas.

```powershell
$Revision = "..\output\revision_humana_v5"
$Paquete = "$Revision\para_autores\revision_documental_pareada.zip"
$PDF = "..\corpus_privado\01_Corpus_Oficial"
python scripts\visor_revision.py revisar --autor 1 --paquete "$Paquete" --salida "$Revision\autor_1" --pdf-dir "$PDF" --port 8765
```

```powershell
$Revision = "..\output\revision_humana_v5"
$Paquete = "$Revision\para_autores\revision_documental_pareada.zip"
$PDF = "..\corpus_privado\01_Corpus_Oficial"
python scripts\visor_revision.py revisar --autor 2 --paquete "$Paquete" --salida "$Revision\autor_2" --pdf-dir "$PDF" --port 8765
```

Abre **http://127.0.0.1:8765/**. Si ambas sesiones deben abrirse simultáneamente en la misma computadora, cambia el puerto de la segunda a 8767. Cada proceso abre únicamente su planilla y su base de progreso. El selector y los botones Anterior/Siguiente permiten retomar cualquier ficha. Cierra el proceso con Ctrl+C y usa la misma carpeta de salida al continuar. Conserva el archivo SQLite de tu autor para conservar borradores y ubicación.

1. Lee la pregunta y la salida completa. Abre los fragmentos admitidos y contrasta con la respuesta de referencia y el PDF de respaldo.
2. Abre **Rúbrica de evaluación** y selecciona las etiquetas. La regla de completitud usa los valores documentados en el [evaluador conversacional histórico](../../scripts/score_conversational_v3.py). El resto aplica los valores de [QA 0.2](rubrica_qa.md).
3. Añade la página y una justificación. Usa **No evaluable** si falta evidencia para emitir el juicio. Cuando la salida del sistema sea una abstención, califica su adecuación a partir del contexto disponible.
4. Presiona **Confirmar ficha**. El visor guarda los borradores automáticamente y antes de cambiar de ficha. Una ficha editada después de confirmarla vuelve a pendiente.
5. Al completar las 40, descarga **Anotaciones JSON** y **Anotaciones CSV**. Intercambia el JSON por privado una vez cerrada la revisión independiente.

El expediente pareado conserva la ausencia de una respuesta de referencia en dos consultas de vigencia. El visor informa cuándo faltan referencias o fragmentos admitidos. Si una fuente disponible permite emitir el juicio, regístrala en la ficha. Cuando falte material decisivo, registra la incidencia y usa la categoría prevista por la rúbrica.

## Consolidar tras el cierre de los autores

Coloca los dos JSON descargados en `$Revisionecibidas`. Ejecuta este paso con ambos expedientes completos y la clave reservada.

```powershell
python scripts\visor_revision.py consolidar --paquete "$Paquete" --autor-1 "$Revision\recibidas\autor_1.json" --autor-2 "$Revision\recibidas\autor_2.json" --clave "$Revision\resguardo\clave_pareada.json" --salida "$Revision\consenso" --pdf-dir "$PDF" --port 8766
```

Abre **http://127.0.0.1:8766/**. La sesión compara las dos anotaciones por ID y señala diferencias en estado y criterios. Los autores resuelven las diferencias en el formulario, documentan el consenso y confirman cada ficha. **Copiar etiquetas coincidentes** permite trasladar manualmente los valores que ambos eligieron. Las dos exportaciones originales se mantienen intactas y el consenso se descarga por separado.

- **Acuerdo y kappa** contiene coincidencias, número pareado, exclusiones y porcentaje por criterio. Cohen kappa nominal usa las frecuencias marginales y queda sin estimar si falta variación o hay menos de dos pares. En criterios de calidad se comparan fichas que ambos evaluaron y etiquetas aplicables para ambos. Las diferencias de aplicabilidad permanecen en **Discrepancias CSV**.
- **Métricas finales JSON** y **Tablas para el artículo CSV** se habilitan al confirmar todo el consenso. Incluyen numeradores, denominadores y resultados agrupados por corte cuando se proporciona la clave. Para la comparación del artículo usa los grupos **antes** y **después**. El agregado global cuenta 40 salidas de 20 consultas. La exactitud usa todas las salidas evaluables y la adecuación usa las abstenciones evaluables.

## Seguridad y expedientes históricos

```powershell
python scripts\visor_revision.py seguridad --paquete "..\output\CS_RAG_SECURITY_EVIDENCIAS_DEFINITIVAS.zip"
```

El comando consulta el inventario separado `T19_y_utilidad/revision_humana.csv` y lista únicamente lotes, casos, condiciones y estados de seguridad. La revisión de seguridad requiere sus propios criterios y evidencia privada. Los conjuntos A/B/C y v3/v4 se conservan en sus expedientes y usan sus rúbricas históricas. El flujo QA de este visor se limita a las consultas legítimas de v5.

Mantén fuera de Git los ZIP privados, los PDF, las claves de correspondencia, las bases SQLite y las exportaciones individuales.
