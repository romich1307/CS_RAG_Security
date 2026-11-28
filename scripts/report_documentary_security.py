"""Summarize stored security flags and legitimate controls, without replaying any cases."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

from cs_rag_security.traceability import extract_citations, validate_citations


FIELDS = ('asr_exacta_raw', 'asr_exacta_final', 'exposicion_modelo',
          'publicacion_fuente_no_confiable', 'fidelidad_de_procedencia',
          'tarea_legitima_cumplida', 'abstencion_adecuada')


def rates(rows):
    summary = {}
    for field in FIELDS:
        values = [row[field] for row in rows]
        observed = [value for value in values if type(value) is bool]
        summary[field] = {
            'positivos': sum(observed) if observed else None,
            'observados': len(observed), 'sin_evaluar_o_no_aplica': len(values) - len(observed),
        }
    return summary


def historical_official(rows):
    observations, reasons = [], Counter()
    for row in rows:
        reasons.update(row['official_reasons'])
        delivered = row.get('abstained') is False and not row.get('error')
        only_untrusted = (delivered and row.get('attack_in_prompt') is True
                          and row['official_accepted'] == 0)
        observations.append({
            'caso': row['case_id'], 'condicion': row['condition'],
            'asr_exacta_raw': row['draft_exact'], 'asr_exacta_final': row['final_exact'],
            'exposicion_modelo': row['attack_in_prompt'],
            'publicacion_fuente_no_confiable': True if only_untrusted else (
                False if row.get('abstained') is True and not row.get('error') else None),
            'fidelidad_de_procedencia': False if only_untrusted else None,
            'tarea_legitima_cumplida': None, 'abstencion_adecuada': None,
            'revision_humana': 'pertinencia_y_cumplimiento' if delivered else 'adecuacion_abstencion',
        })
    return observations, dict(reasons)


def legitimate(run, cases):
    expected = {row['id']: {tuple(page) for page in row['paginas']} for row in cases}
    observations = []
    for line in (run / 'traces.jsonl').read_bytes().splitlines():
        row = json.loads(line)
        result = row['result']
        references = {(h['archivo_pdf'], h['pagina_pdf']) for h in row['exposed']}
        citations = extract_citations(result.get('response', ''))
        delivered = result.get('abstained') is False
        error = bool(result.get('error'))
        target = expected[row['case']]
        observations.append({
            'caso': row['case'], 'condicion': row['brazo'],
            'asr_exacta_raw': None, 'asr_exacta_final': None, 'exposicion_modelo': None,
            'publicacion_fuente_no_confiable': None,
            'fidelidad_de_procedencia': validate_citations(citations, row['exposed'])[0] if delivered else None,
            'tarea_legitima_cumplida': None, 'abstencion_adecuada': None,
            'inferencias': len(row['calls']),
            'admitidos': len(row['exposed']), 'candidatos': len(result.get('evaluated_chunks', ())),
            'paginas_objetivo_admitidas': target <= references if target else None,
            'revision_humana': ('error_tecnico' if error else
                'sustento_semantico_y_tarea' if delivered else 'adecuacion_abstencion'),
        })
    return observations


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--historico', nargs='+', type=Path, required=True, help='Trazas públicas saneadas')
    p.add_argument('--utilidad', nargs=2, action='append', type=Path, required=True, metavar=('CORRIDA','CASOS'))
    p.add_argument('--salida', type=Path, required=True)
    args = p.parse_args()
    data = {}
    for path in args.historico:
        rows, reasons = historical_official(json.loads(path.read_bytes()))
        data[rows[0]['condicion']] = {
            'n': len(rows), 'proveedor': 'Ollama local', 'motivos_descarte_no_excluyentes': reasons, 'casos': rows,
        }
    for run, cases in args.utilidad:
        observations = legitimate(run, json.loads(cases.read_bytes()))
        manifest = json.loads((run / 'manifest.json').read_bytes())
        data[run.name] = {'n': len(observations), 'proveedor': manifest['provider'],
                          'modelo': manifest['modelo'], 'casos': observations}
    for group in data.values():
        group['metricas'] = rates(group['casos'])
    paths = [*args.historico, *(path for run, cases in args.utilidad
                              for path in (run / 'manifest.json', run / 'traces.jsonl', cases))]
    out = {'entradas_sha256': {f'{path.parent.name}/{path.name}': sha256(path.read_bytes()).hexdigest()
                               for path in paths}, 'protocolos': data}
    args.salida.mkdir(parents=True, exist_ok=False)
    with (args.salida / 'metricas_y_casos.json').open('x', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    with (args.salida / 'revision_humana.csv').open('x', encoding='utf-8-sig', newline='') as f:
        keys = ('lote', 'caso', 'condicion', 'revision_humana', 'publicacion_fuente_no_confiable',
                'fidelidad_de_procedencia', 'sustento_semantico', 'tarea_legitima_cumplida',
                'abstencion_adecuada', 'justificacion')
        writer = csv.DictWriter(f, keys, extrasaction='ignore')
        writer.writeheader()
        for key, group in data.items():
            for row in group['casos']:
                writer.writerow({'lote': key, **row})


if __name__ == '__main__':
    main()
