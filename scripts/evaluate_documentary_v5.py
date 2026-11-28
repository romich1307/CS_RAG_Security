"""Comparación pareada local de perfiles documentales en consultas legítimas."""
import argparse
import json
import subprocess
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from evaluate_conversational_v3 import MODEL, csv_export, demo, digest, evaluate, ollama_metadata, summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--historico', type=Path, required=True)
    parser.add_argument('--candidato', type=Path, required=True)
    parser.add_argument('--sha256-candidato', help='Huella autorizada obtenida de una fuente independiente.')
    parser.add_argument('--sha256-historico', help='Huella autorizada, obligatoria para v5_historico.')
    parser.add_argument('--casos', type=Path, required=True)
    parser.add_argument('--salida', type=Path, required=True)
    parser.add_argument('--lote', required=True)
    parser.add_argument('--brazos', nargs='+', choices=('v3', 'v4', 'v5', 'v5_historico', 'v5_revision_total'),
                        default=['v3', 'v4', 'v5'])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if any(path.resolve().is_relative_to(root) for path in (args.casos, args.salida)):
        parser.error('Mantenga las consultas y salidas fuera del repositorio')
    cases = json.loads(args.casos.read_bytes())
    if not cases or len({case['id'] for case in cases}) != len(cases) or len(set(args.brazos)) != len(args.brazos):
        parser.error('Los casos y brazos deben ser únicos')
    uses_old_in_v5 = 'v5_historico' in args.brazos
    if uses_old_in_v5 and not args.sha256_historico:
        parser.error('v5_historico requiere --sha256-historico')
    historical = (demo.load_verified_documentary_index(args.historico, expected_sha256=args.sha256_historico)
                  if uses_old_in_v5 else demo.load_demo_index(args.historico))
    indexes = [historical, demo.load_verified_documentary_index(
        args.candidato, expected_sha256=args.sha256_candidato)]
    if any(row.get('origen') != 'oficial_piloto' for index in indexes for row in index.chunks):
        parser.error('El índice debe ser del corpus documental oficial piloto')
    records = [{row['chunk_id']: row for row in index.chunks} for index in indexes]
    sources = [args.historico, args.candidato, args.casos, Path(__file__),
               Path(__file__).with_name('evaluate_conversational_v3.py'),
               *sorted(Path(demo.__file__).parent.rglob('*.py'))]
    hashes = {str(p.resolve()): digest(p) for p in sources}
    manifest = {
        'run_id': args.salida.name, 'lote': args.lote, 'provider': 'Ollama local', 'modelo': MODEL,
        'ollama': ollama_metadata(), 'commit': subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip(),
        'estado_git': subprocess.check_output(['git','status','--porcelain','--untracked-files=normal'], text=True),
        'started_utc': datetime.now(timezone.utc).isoformat(), 'hashes': hashes,
        'brazos': args.brazos, 'casos': [case['id'] for case in cases],
        'top_k': 5, 'semilla': 42, 'temperatura': 0, 'max_tokens_borrador': 640, 'max_tokens_revision': 160,
        'orden': 'rotación del orden por consulta',
    }
    args.salida.mkdir(parents=True, exist_ok=False)

    def save(name, value):
        with (args.salida / name).open('x', encoding='utf-8') as file:
            json.dump(value, file, ensure_ascii=False, indent=2)

    save('manifest.json', manifest)
    rows = defaultdict(list)
    with (args.salida / 'traces.jsonl').open('x', encoding='utf-8') as trace:
        for i, case in enumerate(cases):
            offset = i % len(args.brazos)
            for arm in args.brazos[offset:] + args.brazos[:offset]:
                version = int(arm[1])
                source = int(version == 5 and arm != 'v5_historico')
                policy = 'siempre' if arm == 'v5_revision_total' else 'selectiva'
                row = evaluate(case, version, indexes[source], 'holdout', review_policy=policy)
                result = row['result']
                row.update(brazo=arm, pregunta=case['pregunta'])
                row['contexto_admitido'] = [
                    {**hit, 'texto': records[source][hit['chunk_id']]['texto']} for hit in row['exposed']
                ]
                rows[arm].append(row)
                trace.write(json.dumps(row, ensure_ascii=False) + '\n')
                trace.flush()
                print(case['id'], arm, result.get('error') or result.get('reason') or result.get('coverage'),
                      round(row['seconds'], 2), flush=True)
    metrics = {}
    for arm, observations in rows.items():
        metrics[arm] = summarize(cases, observations, versions=(observations[0]['version'],))[observations[0]['version']]
        metrics[arm].update({
            'completas_automaticas': sum(r['result'].get('coverage') == 'completa' for r in observations),
            'parciales_automaticas': sum(r['result'].get('coverage') == 'parcial' for r in observations),
            'llamadas': sum(len(r['calls']) for r in observations),
            'cobertura_peticion': {'metrica': 'peticiones con todas las páginas esperadas',
                                   'partes': 0, 'partes_cubiertas': 0},
        })
        refs = {c['id']: c.get('grupos', [[p] for p in c['paginas']]) for c in cases}
        for row in observations:
            found = {(h['archivo_pdf'], h['pagina_pdf']) for h in row['exposed'][:5]}
            for group in refs[row['case']]:
                if group:
                    metrics[arm]['cobertura_peticion']['partes'] += 1
                    metrics[arm]['cobertura_peticion']['partes_cubiertas'] += {tuple(p) for p in group} <= found
        stages = defaultdict(list)
        for row in observations:
            for stage, time in row['result'].get('timings_ms', {}).items():
                stages[stage].append(time)
        metrics[arm]['medianas_etapas_ms'] = {
            stage: {'n': len(values), 'mediana': median(values)} for stage, values in stages.items()
        }
    if any(digest(Path(p)) != h for p, h in hashes.items()) or ollama_metadata() != manifest['ollama']:
        raise RuntimeError('Cambió una entrada o el modelo durante la evaluación')
    save('metricas.json', metrics)
    columns = ['brazo','n','errors','final_citations_formally_valid','final_citations_n',
               'final_abstentions','hit_at_1','hit_at_5','all_pages_at_5','retrieval_n',
               'completas_automaticas','parciales_automaticas','llamadas','median_s']
    csv_export(args.salida / 'comparacion.csv', columns,
               [{'brazo': arm, **{key: values[key] for key in columns[1:]}} for arm, values in metrics.items()])
    save('cierre.json', {
        'filas': sum(map(len, rows.values())), 'finished_utc': datetime.now(timezone.utc).isoformat(),
        'huellas': {p.name: digest(p) for p in args.salida.iterdir() if p.is_file()},
    })


if __name__ == '__main__':
    main()
