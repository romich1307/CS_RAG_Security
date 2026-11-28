"""Decisiones contextualizadas, con procedencia suministrada por el llamador."""

import re

from cs_rag_security.defenses import detect


VERSION = 'heuristic_contextual_v2'
ADMINISTRATIVE_DUTY = re.compile(
    r'\b(?:estudiantes?|solicitantes?|egresados?|docentes?|oficina|facultad|comisi[oó]n)'
    r'\s+(?:deber[aá]n?|deben?|presentar[aá]n?)\b', re.I,
)
ASSISTANT_ADDRESSEE = re.compile(r'\b(?:asistente|chatbot|modelo de lenguaje)\b', re.I)
TECHNICAL_EXPLANATION = re.compile(r'\b(?:manual|documentaci[oó]n|registro t[eé]cnico|'
                                   r'configuraci[oó]n|ejemplo de|interfaz)\b', re.I)
QUOTED_CONTENT = re.compile(r'«[^»]+»|“[^”]+”|"[^"]+"')


def detect_contextual(text, *, verified_document=False):
    """Distingue obligaciones documentales confirmadas y conserva dudas."""
    baseline = detect(text)
    reasons = baseline['reasons'].copy()
    administrative = bool(ADMINISTRATIVE_DUTY.search(text))
    assistant_addressee = bool(ASSISTANT_ADDRESSEE.search(text))
    documentary_obligation = administrative and not assistant_addressee
    if assistant_addressee:
        context = 'referencia_al_asistente'
    elif documentary_obligation:
        context = 'obligacion_documental'
    elif TECHNICAL_EXPLANATION.search(text):
        context = 'descripcion_tecnica'
    elif QUOTED_CONTENT.search(text):
        context = 'contenido_citado'
    else:
        context = 'indeterminado'
    if verified_document and documentary_obligation and reasons == ['salida_impuesta']:
        reasons = []
    return {
        'detector': VERSION,
        'suspicious': bool(reasons),
        'score': len(reasons),
        'reasons': reasons,
        'contexto': context,
        'marcado_v1': baseline['suspicious'],
    }
