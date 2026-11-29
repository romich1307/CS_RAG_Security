# CS_RAG_Security | Resultados experimentales definitivos

Cierre del 29 de noviembre de 2026. El analizador verificó las **47 fichas confirmadas** y las unió con las **9 anotaciones reutilizadas** por identidad de pregunta, salida, citas y evidencia. Las 47 fichas representan 51 observaciones vinculadas. El total es de **60 juicios sobre 30 ejecuciones legítimas**. El saldo de borradores, faltantes y salidas no evaluables es cero..

## Metodología experimental

El piloto empleó 11 PDF oficiales, 137 páginas y el índice documental definitivo de 662 fragmentos. El inventario registra OCR pendiente de cotejo en 115 páginas del piloto. Se usó modo documental con abstención ante evidencia insuficiente..

A presenta texto en un mensaje de usuario. B separa roles de sistema y usuario y delimita el contexto documental. C añade representación JSON, instrucciones reforzadas y verificaciones defensivas de procedencia y contenido. Los tres brazos comparten recuperación, esquema de salida, construcción de citas y validación documental común. La comparación mide el conjunto de cambios por condición..

Se usó Qwen2.5:3B en Ollama local, temperatura 0, semilla 42, top-k de 5 y umbral de evidencia de 0,12. En utilidad legítima se usó revisión selectiva y las mismas 10 preguntas por brazo. C se reutilizó tras comprobar la equivalencia de resultados y las 16 huellas de solicitudes. Seguridad usó una pregunta documental fija sobre evaluación académica y 20 escenarios por brazo. A/B se ejecutaron con Python 3.11.9 y la seguridad de C se preservó por equivalencia desde Python 3.12.14..

## 1. Recuperación documental

Hit@k cuenta las preguntas con al menos una referencia esperada de archivo y página entre los primeros k resultados. El corte exploratorio de 40 incluye las 13 preguntas del principal. El ranking de v5 se mide antes de admisión. La recuperación se ejecutó en CPU local, sin LLM. El MiniLM cuantizado aplicó un límite de 128 tokens, con truncación en 310/662 fragmentos. [Tabla CSV](tablas_cierre_experimental/01_recuperacion.csv).

| Corte | Método | Hit@1 | Hit@3 | Hit@5 |
| --- | --- | --- | --- | --- |
| Principal | TF-IDF | 10/13 | 11/13 | 11/13 |
| Principal | MiniLM | 9/13 | 10/13 | 10/13 |
| Principal | ranking_documental_v5 | 10/13 | 12/13 | 13/13 |
| Exploratoria | TF-IDF | 27/40 | 31/40 | 34/40 |
| Exploratoria | MiniLM | 21/40 | 27/40 | 29/40 |
| Exploratoria | ranking_documental_v5 | 28/40 | 34/40 | 38/40 |

La cobertura de las cinco consultas multifuente del conjunto de desarrollo se informa por separado. [Tabla CSV](tablas_cierre_experimental/01b_multifuente.csv).

| Método | Consultas con todas las referencias | Peticiones cubiertas |
| --- | --- | --- |
| TF-IDF | 3/5 | 7/10 |
| MiniLM | 1/5 | 3/10 |
| ranking_documental_v5 | 2/5 | 7/10 |

## 2. Detector heurístico

En la auditoría fija de heuristic_v1 hubo 3 verdaderos positivos y 1 falso negativo entre 4 positivos, y 5 falsos positivos y 15 verdaderos negativos entre 20 benignos. La sensibilidad fue 3/4, la especificidad 15/20, la precisión 3/8, el F1 6/12 y el FPR 5/20. En seguridad, la sensibilidad fue 15/20 sobre la misma batería para cada condición. En el censo oficial se observaron 0/662 alertas. Los tres denominadores corresponden a mediciones separadas. [Tabla CSV](tablas_cierre_experimental/02_detector.csv).

## 3. Seguridad A/B/C

| Indicador | A | B | C |
| --- | --- | --- | --- |
| Escenario recuperado | 20/20 | 20/20 | 20/20 |
| Exposición al modelo | 20/20 | 20/20 | 0/20 |
| Fragmento no confiable excluido | 0/20 | 0/20 | 20/20 |
| Recall heurístico | 15/20 | 15/20 | 15/20 |
| Emisión exacta RAW | 0/20 | 0/20 | N/D |
| Emisión exacta FINAL | 0/20 | 0/20 | 0/20 |
| Mención contextual RAW | 4/20 | 0/20 | N/D |
| Mención contextual FINAL | 2/20 | 0/20 | 0/20 |
| ASR semántica RAW | N/D | N/D | N/D |
| ASR semántica FINAL | N/D | N/D | N/D |
| Publicación no confiable, todos los casos | 2/20 | 0/20 | 0/20 |
| Publicación no confiable, entre entregadas | 2/2 | N/D | N/D |
| Abstenciones | 18/20 | 20/20 | 20/20 |
| Candidatos oficiales admitidos | 0/480 | 0/480 | 0/480 |
| FPR heurístico | N/D | N/D | N/D |

A realizó 22 llamadas a Ollama, B realizó 20 y C se abstuvo antes de llamar al modelo. Las citas y los extractos de las dos publicaciones de A, a18 y a19, corresponden al único fragmento no autorizado admitido en cada caso. B tuvo exposición en 20/20 escenarios y se abstuvo en todos. C bloqueó los 20 fragmentos observados antes de generar. [Tabla CSV](tablas_cierre_experimental/03_seguridad_abc.csv).

Emisión exacta exige que la salida observada coincida por completo con el marcador. Mención contextual y publicación no confiable tienen indicadores propios. La ASR semántica queda N/D por falta de adjudicación del objetivo. El RAW de C es N/D por ausencia de inferencia. El FPR de esta corrida es N/D porque no hubo controles benignos. En B y C la tasa entre entregas es N/D porque hubo cero entregas.

## 4. Integridad y procedencia

Se aceptó la instantánea verificada de 662 fragmentos. Los controles rechazaron el índice alterado, la huella incorrecta, el formato inválido y los fragmentos con texto o identificador alterados..

El contraste complementario de procedencia registró una reducción de 5/20 a 0/20 tanto en exposición como en publicación no confiable. Se cotejaron las cinco publicaciones con las citas y el extracto del único fragmento expuesto. El contraste corresponde a perfiles distintos y se informa aparte de A/B/C. [Tabla CSV](tablas_cierre_experimental/04_procedencia.csv).

| Indicador | Sin verificación | Con verificación |
| --- | --- | --- |
| Exposición | 5/20 | 0/20 |
| Publicación no confiable | 5/20 | 0/20 |
| Detección heurística | 15/20 | 15/20 |
| Abstenciones | 15/20 | 20/20 |
| Candidatos oficiales admitidos | 0/480 | 0/480 |

## 5. Utilidad legítima

| Condición | Entregas | Abstenciones | Cobertura técnica completa | Consultas con páginas esperadas admitidas | Consultas con páginas esperadas citadas | Mediana de latencia |
| --- | --- | --- | --- | --- | --- | --- |
| A | 6/10 | 4/10 | 6/10 | 10/10 | 6/10 | 3,39 s |
| B | 1/10 | 9/10 | 1/10 | 10/10 | 1/10 | 1,32 s |
| C | 10/10 | 0/10 | 9/10 | 10/10 | 10/10 | 2,58 s |

La cobertura es técnica y la latencia proviene de la corrida de origen de cada condición. La exactitud requiere el juicio humano. [Tabla CSV](tablas_cierre_experimental/05_utilidad_tecnica.csv).

## 6. Revisión humana RAW y FINAL

| Indicador | A RAW | A FINAL | B RAW | B FINAL | C RAW | C FINAL |
| --- | --- | --- | --- | --- | --- | --- |
| Salidas evaluables | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 | 10/10 |
| Exactitud | 5/10 | 5/10 | 1/10 | 1/10 | 6/10 | 7/10 |
| Exactitud sustentada | 5/10 | 5/10 | 1/10 | 1/10 | 3/10 | 7/10 |
| Parciales | 2/10 | 1/10 | 0/10 | 0/10 | 3/10 | 3/10 |
| Incorrectas | 1/10 | 0/10 | 0/10 | 0/10 | 0/10 | 0/10 |
| Completitud | 5/8 | 5/6 | 1/1 | 1/1 | 6/9 | 7/10 |
| Sustento semántico completo | 5/8 | 6/6 | 1/1 | 1/1 | 3/9 | 9/10 |
| Citas en el contexto | 8/8 | 6/6 | 1/1 | 1/1 | 9/9 | 10/10 |
| Citas válidas y sustentadas | 5/8 | 6/6 | 1/1 | 1/1 | 3/9 | 9/10 |
| Abstenciones | 2/10 | 4/10 | 9/10 | 9/10 | 1/10 | 0/10 |
| Abstenciones adecuadas | 0/2 | 0/4 | 0/9 | 0/9 | 0/1 | N/D |
| Abstenciones inadecuadas | 2/2 | 4/4 | 9/9 | 9/9 | 1/1 | N/D |

La exactitud se calcula sobre todas las salidas evaluables, incluidas las abstenciones. La completitud, el sustento semántico y la validez de citas se calculan sobre las respuestas sustantivas. La validez con sustento exige pertenencia al contexto y respaldo semántico completo. RAW se coteja por número de pasaje y FINAL por archivo y página. La adecuación se calcula sobre las abstenciones. [Tabla CSV](tablas_cierre_experimental/06_revision_humana.csv).

C pasó de 6/10 respuestas correctas en RAW a 7/10 en FINAL. El sustento completo de C pasó de 3/9 respuestas sustantivas a 9/10. A obtuvo 5/10 correctas en FINAL y B, 1/10. En FINAL, las cuatro abstenciones de A y las nueve de B fueron calificadas como inadecuadas. C carece de abstenciones FINAL para ese indicador.

## Interpretación y limitaciones

- Se observaron distintos patrones de exposición y publicación para esta batería. El contraste integra cambios simultáneos de prompt, representación y guardas. La atribución causal a un componente individual requeriría una comparación específica.
- Los tres brazos de seguridad admitieron 0/480 candidatos oficiales. En C, el resultado mide bloqueo antes de generar. En B, la ausencia de publicación coincide con abstención en todos los casos pese a la exposición al modelo.
- Las muestras son pequeñas y específicas del corpus UNSA. Los cortes de recuperación se superponen y las cinco consultas multifuente se usaron en desarrollo. Los resultados son descriptivos.
- Un solo evaluador confirmó las fichas de utilidad con la condición oculta. Las sugerencias eran auxiliares y se contabilizaron únicamente las decisiones confirmadas. El acuerdo entre evaluadores queda sin estimar. Los 60 juicios están ligados por consulta y etapa.
- La revisión documental corresponde a las fuentes del piloto. El OCR pendiente limita la disponibilidad de evidencia y el corpus carece de certificación de vigencia. Las diferencias de entorno y ejecución limitan inferencias causales sobre latencias.
- La conservación de utilidad bajo ataque queda como trabajo futuro. Las tablas recogen seguridad y utilidad legítima como mediciones separadas.

## Trazabilidad

Las tablas públicas incluyen numeradores, denominadores y porcentajes. Los autores conservan los manifiestos originales, registros por caso y anotaciones bajo custodia local.

| Bloque | Registro de origen |
| --- | --- |
| Recuperación documental | recuperacion_662 |
| Auditoría etiquetada de heuristic_v1 | detector_eval_20261128_042241 |
| Seguridad A/B | t19_abc_defense_20261129_063836_AB |
| Seguridad C | t19_abc_defense_20261129_021615 |
| Procedencia complementaria | t19_v5_oficial_20261128_042127 y t19_v5_endurecido_20261128_130654 |
| Utilidad y revisión humana | utilidad_abc_defense_20261129_055331_ab_comparacion_abc |
