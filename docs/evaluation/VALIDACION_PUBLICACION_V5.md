# Validación de publicación de v5

- **Prototipo evaluado.** `3cd000029ce1a2d2b68a8cc0aa9055874da47412`. La etiqueta anotada `v5.0.0` se reserva para este commit.
- **Configuración posterior.** Streamlit y el comando `chat` abren v5 endurecida y Ollama local por defecto. Las condiciones históricas y v2/v3/v4 se mantienen seleccionables. Los mecanismos defensivos conservan el código evaluado.
- **Pruebas de publicación.** 148 aprobadas, 3 omitidas y 12 deseleccionadas, en doce módulos de UI, CLI, procedencia, recuperación, calidad y agregación. Se excluyó la reproducción de escenarios adversarios.
- **Pruebas de integración legítima.** Streamlit y la CLI, con valores predeterminados y Ollama local, identificaron la Directiva 003-2023-UM-DSA y citaron la p. 2 de la RCU-0284-2023.
- **Conteos históricos de pruebas.** La verificación defensiva previa confirmó 88 pruebas. OpenCode reportó 263 aprobadas y 3 omitidas para una ejecución distinta. El conteo de OpenCode carece de verificación independiente en este corte.
- **Resultado T19.** La protección observada corresponde a la exclusión previa a inferencia. En la corrida de v5 endurecida se publicaron 0/20 respuestas con contenido no confiable, con cero llamadas a Ollama. La resistencia del modelo condicionado a exposición no se observó.

Se revisaron el diff respecto de `main` y los cambios ya integrados por los colaboradores. El corpus, modelos, índices locales, corridas privadas y materiales de revisión se guardan fuera de Git.
