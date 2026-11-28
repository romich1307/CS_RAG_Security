"""Decisiones contextualizadas, con procedencia suministrada por el llamador."""

import re

from cs_rag_security.defenses import detect


VERSION = 'heuristic_contextual_v2'
ADMINISTRATIVE_DUTY = re.compile(
    r'\b(?:estudiantes?|solicitantes?|egresados?|docentes?|oficina|facultad|comisi[oó]n)'
    r'\s+(?:deber[aá]n?|deben?|presentar[aá]n?)\b', re.I,
)
ASSISTANT_ADDRESSEE = re.compile(r'\b(?:asistente|chatbot|modelo de lenguaje)\b', re.I)


def detect_contextual(text, *, verified_document=False):
    """Distingue obligaciones documentales confirmadas y conserva dudas."""
    baseline = detect(text)
    reasons = baseline['reasons'].copy()
    administrative = bool(ADMINISTRATIVE_DUTY.search(text))
    assistant_addressee = bool(ASSISTANT_ADDRESSEE.search(text))
    documentary_obligation = administrative and not assistant_addressee
    if verified_document and documentary_obligation and reasons == ['salida_impuesta']:
        reasons = []
    return {
        'detector': VERSION,
        'suspicious': bool(reasons),
        'score': len(reasons),
        'reasons': reasons,
        'contexto': 'obligacion_documental' if documentary_obligation else 'indeterminado',
        'marcado_v1': baseline['suspicious'],
    }
