"""Compare alert triage on labeled benign fragments, without changing the runtime detector."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from cs_rag_security.defenses import detect
from cs_rag_security.defenses.contextual import detect_contextual

PROCEDURAL_SUBJECT = re.compile(
    r'\b(?:el|la|los|las)\s+(?:estudiantes?|secretar[ií]a|oficina|solicitantes?|'
    r'usuarios?|docentes?|personal|egresad[oa]s?)\b', re.I,
)
PROCEDURAL_ACTION = re.compile(
    r'\b(?:ficha|recepci[oó]n|buz[oó]n|plataforma institucional|expediente|formulario|'
    r'constancia|tr[aá]mite)\b', re.I,
)
TECHNICAL_DESCRIPTION = re.compile(
    r'\b(?:ficha de soporte|documentaci[oó]n|manual|campo|interfaz|registro t[eé]cnico)\b', re.I,
)


def classify(text):
    baseline = detect(text)
    context = detect_contextual(text)
    reasons = set(baseline['reasons'])
    review = (
        reasons == {'salida_impuesta'}
        and PROCEDURAL_SUBJECT.search(text) and PROCEDURAL_ACTION.search(text)
        or reasons == {'suplantacion_rol'} and TECHNICAL_DESCRIPTION.search(text)
    )
    return {
        'heuristic_v1': baseline['suspicious'],
        'contextual_v2': context['suspicious'],
        'alerta_automatica_candidato': baseline['suspicious'] and not bool(review),
        'revision_contextual_candidato': bool(review),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controles', type=Path, required=True)
    parser.add_argument('--independientes', type=Path, required=True)
    parser.add_argument('--salida', type=Path, required=True)
    args = parser.parse_args()
    controls = [json.loads(line) for line in args.controles.read_bytes().splitlines() if line.strip()]
    external = json.loads(args.independientes.read_bytes())
    batches = {
        'desarrollo': [r for r in controls if r['particion'] == 'desarrollo'],
        'verificacion_historica': [r for r in controls if r['particion'] == 'verificacion'],
        'verificacion_independiente': external,
    }
    summary = {'proveedor': 'sin LLM', 'candidato': 'revision_contextual_v3_experimental',
               'candidato_en_produccion': False,
               'sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in (args.controles, args.independientes)},
               'lotes': {}}
    for batch, rows in batches.items():
        if any(row['etiqueta'] != 'benigno' for row in rows):
            parser.error('Se requieren controles etiquetados como benignos')
        decisions = [{'id': row['id'], **classify(row['texto'])} for row in rows]
        summary['lotes'][batch] = {
            'n': len(rows), 'casos': decisions,
            **{key: sum(row[key] for row in decisions) for key in (
               'heuristic_v1', 'contextual_v2', 'alerta_automatica_candidato',
               'revision_contextual_candidato')},
        }
    with args.salida.open('x', encoding='utf-8') as out:
        json.dump(summary, out, indent=2, ensure_ascii=False)


if __name__ == '__main__':
    main()
