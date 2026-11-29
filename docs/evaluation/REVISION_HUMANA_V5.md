# Revisión humana independiente de v5

Este visor reutiliza el flujo de revisión de T17. Funciona en el navegador con Python 3.10 o posterior y conserva una ficha por respuesta. Las respuestas, las preguntas y los extractos se leen del expediente existente. La herramienta funciona sin Ollama, Streamlit ni conexiones externas.

## Preparar una vez

Desde la raíz del repositorio, en PowerShell, usa la ubicación local del ZIP definitivo y una carpeta de salida fuera del árbol de Git.

```powershell
python scripts\visor_revision.py preparar-pares --paquete "..\output\CS_RAG_SECURITY_EVIDENCIAS_DEFINITIVAS.zip" --salida "..\output\revision_humana_v5"
```

El preparador genera un paquete ciego y su clave reservada. Conserva el mismo paquete durante toda la revisión.

- `para_autores/revision_documental_pareada.zip` contiene 40 salidas finales, 20 anteriores y 20 posteriores a la intervención de procedencia. Usa las 10 consultas de regresión y las 10 de reserva de los dos cortes legítimos. El preparador comprueba por pregunta, salida exacta y fragmentos admitidos las 20 coincidencias con el dossier original y conserva esos IDs.
- `resguardo/clave_pareada.json` identifica cortes y trazas para agrupar los resultados después de cerrar la revisión. Esta clave queda fuera del ZIP ciego.

El paquete definitivo original contiene 20 fichas RAW y 20 FINAL del corte posterior. El visor también puede abrirlo localmente con `--paquete` para revisar esas fichas por separado. La comparación pareada de las 40 salidas finales usa otro paquete y tendrá su propio registro de progreso. Las corridas legítimas corresponden a los manifiestos `regresion_v4`, `reserva_v4`, `regresion_v5_verificada` y `reserva_v5_verificada`. Sus brazos indican v5 y usan Ollama local con `qwen2.5:3b`. La atribución experimental sigue la matriz de trazabilidad publicada con el expediente. Las cuatro corridas de utilidad y la corrida de seguridad etiquetada con `3cd0000` son evidencias distintas.

## Anotar con un evaluador

Ajusta la ruta de los PDF al directorio autorizado del corpus. Ese argumento es opcional y habilita enlaces directos a las páginas.

```powershell
$Revision = "..\output\revision_humana_v5"
$Paquete = "$Revision\para_autores\revision_documental_pareada.zip"
$PDF = "..\corpus_privado\01_Corpus_Oficial"
python scripts\visor_revision.py revisar --paquete "$Paquete" --salida "$Revision\autor_1" --pdf-dir "$PDF" --port 8765
```

Abre **http://127.0.0.1:8765/**. El selector y los botones Anterior/Siguiente permiten retomar cualquier ficha. Cierra el proceso con Ctrl+C y usa la misma carpeta de salida al continuar. Conserva la base SQLite para retomar tus borradores y tu ubicación.

1. Lee la pregunta y la salida completa. Abre los fragmentos admitidos y contrasta con la respuesta de referencia y el PDF de respaldo.
2. Abre **Rúbrica de evaluación** y selecciona las etiquetas. La regla de completitud usa los valores documentados en el [evaluador conversacional histórico](../../scripts/score_conversational_v3.py). El resto aplica los valores de [QA 0.2](rubrica_qa.md).
3. Añade la página y una justificación. Usa **No evaluable** si falta evidencia para emitir el juicio. Cuando la salida del sistema sea una abstención, califica su adecuación a partir del contexto disponible.
4. Presiona **Confirmar ficha**. El visor guarda los borradores automáticamente y antes de cambiar de ficha. Una ficha editada después de confirmarla vuelve a pendiente.
5. Al completar las 40, descarga **Anotaciones JSON** y **Anotaciones CSV**. Coloca el JSON en la carpeta de revisión. Después del cierre, ejecuta:

```powershell
python scripts\visor_revision.py resultados --paquete "$Paquete" --anotaciones "$Revision\autor_1.json" --clave "$Revision\resguardo\clave_pareada.json" --salida "$Revision\resultados_individuales"
```

El comando verifica que las 40 fichas estén confirmadas y exporta métricas JSON y CSV por corte. Las tablas identifican la revisión como evaluación de un solo autor. El acuerdo entre evaluadores y Cohen kappa requieren dos anotaciones independientes.

El expediente pareado conserva la ausencia de una respuesta de referencia en dos consultas de vigencia. El visor informa cuándo faltan referencias o fragmentos admitidos. Si una fuente disponible permite emitir el juicio, regístrala en la ficha. Cuando falte material decisivo, registra la incidencia y usa la categoría prevista por la rúbrica.

## Opción para dos evaluadores

Una segunda persona puede abrir una sesión con el mismo paquete y su propio directorio de progreso.

```powershell
python scripts\visor_revision.py revisar --autor 2 --paquete "$Paquete" --salida "$Revision\autor_2" --pdf-dir "$PDF" --port 8767
```

Coloca los dos JSON descargados en `$Revision\recibidas`. Ejecuta este paso con ambos expedientes completos y la clave reservada.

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

## Revisión asistida del cierre A/B/C

El visor puede cargar un archivo privado de sugerencias con la huella del lote y sus identificadores ciegos. Las propuestas aparecen al solicitarlas. Los borradores se guardan aparte de la decisión confirmada y el modo asistido exporta únicamente las decisiones confirmadas.

En PowerShell, define las rutas según la ubicación de los archivos privados del estudio.

~~~powershell
$Paquete = 'C:\ruta\revision\fichas_definitivas_visor.zip'
$Sugerencias = 'C:\ruta\sugerencias.json'
$Progreso = 'C:\ruta\progreso'
python scripts/visor_revision.py revisar --paquete $Paquete --sugerencias $Sugerencias --salida $Progreso --port 8765
~~~

Después de confirmar todas las fichas y exportar JSON o CSV, genera las métricas RAW y FINAL y la tabla IEEE.

~~~powershell
$Anotaciones = 'C:\ruta\autor_1.json'
$Clave = 'C:\ruta\resguardo\clave_revision.json'
$Salida = 'C:\ruta\tablas_ieee'
python scripts/cerrar_revision_abc.py --paquete $Paquete --clave $Clave --anotaciones $Anotaciones --salida $Salida
~~~

Mantén anotaciones_reutilizadas.json junto al ZIP de fichas. La opción --reutilizadas permite indicar otra ubicación. El analizador exige una exportación completa y comprueba las huellas del lote y de las anotaciones reutilizadas.

Los resultados agregados están en [Resultados experimentales definitivos](RESULTADOS_EXPERIMENTALES_DEFINITIVOS.md).
