import argparse
import json
from pathlib import Path
from cs_rag_security.ingestion import audit, load_pages, chunks, digest
from cs_rag_security.retrieval import Index


def main():
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=['audit', 'index', 'index-documental', 'query', 'chat', 'evaluate', 'quality', 'audit-experiment', 'paper-artifacts'])
    p.add_argument('--corpus', default='data/corpus_unsa')
    p.add_argument('--index')
    p.add_argument('--question', default='¿Qué regula la evaluación por competencias?')
    p.add_argument('--top-k', type=int, default=5)
    p.add_argument('--mode', default='C_defensa_propuesta')
    p.add_argument('--provider', choices=['mock', 'local', 'api'])
    p.add_argument('--audit-raw', action='store_true', help='Salida privada de chat experimental para auditoría local')
    profile = p.add_mutually_exclusive_group()
    profile.add_argument('--demo', dest='demo', action='store_true', default=None,
                         help='Perfil documental C para chat local o mock')
    profile.add_argument('--experimental', dest='demo', action='store_false',
                         help='Ejecutar chat con las condiciones históricas A/B/C')
    p.add_argument('--demo-version', type=int, choices=(2, 3, 4, 5), default=5,
                   help='Versión del perfil conversacional de --demo con proveedor local')
    p.add_argument('--documental', action=argparse.BooleanOptionalAction)
    p.add_argument('--output', default='results/offline')
    p.add_argument('--annotations', default=None, help='Ruta a archivo CSV o JSON de anotaciones')
    p.add_argument('--mapping', default=None, help='Ruta a archivo JSON de mapeo ciego de casos')
    p.add_argument('--traces', default=None, help='Ruta a archivo de trazas experimentales T16 (JSON o CSV)')
    p.add_argument('--audit-base', help='Raíz aislada de insumos para la auditoría histórica')
    p.add_argument('--runs', nargs='+', default=None, help='Rutas a corridas para auditoría o artefactos de artículo')
    p.add_argument('--security-metrics', default=None, help='Ruta a archivo de métricas de seguridad T19')
    p.add_argument('--benign-metrics', default=None, help='Expediente de controles benignos etiquetados para T20')
    p.add_argument('--force', action='store_true', help='Sobrescribir directorio de salida')
    args = p.parse_args()
    if args.demo is None:
        args.demo = (args.command == 'chat' and args.mode == 'C_defensa_propuesta'
                     and args.provider != 'api' and not args.audit_raw)
    if args.provider is None:
        args.provider = 'local' if args.command == 'chat' and args.demo else 'mock'
    if args.documental is None:
        args.documental = args.command == 'chat' and args.demo
    historical = Path('data/vector_db/index.json')
    candidate = Path('data/vector_db/index_documental.json')
    if args.index is None:
        args.index = str(candidate if args.command == 'index-documental' or (
            args.command == 'chat' and args.demo and args.demo_version == 5 and args.provider == 'local')
                         else historical)
    if args.command == 'index-documental':
        from cs_rag_security.ingestion.segmentacion import VERSION, normative_chunks
        source = Path(args.corpus) / '05_Texto_Procesado/paginas_rag_piloto.jsonl'
        out = Path(args.index)
        if out.resolve() == historical.resolve():
            p.error('Use una ruta nueva para el índice documental.')
        pages = load_pages(args.corpus)
        items = normative_chunks(pages)
        report = {'segmentacion': VERSION, 'paginas': len(pages), 'n_chunks': len(items),
                  'paginas_sha256': digest(source)}
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open('x', encoding='utf-8') as file:
            json.dump({'method': Index.method, 'manifest': report, 'chunks': items}, file, ensure_ascii=False)
        print(json.dumps({**report, 'index_sha256': digest(out)}, ensure_ascii=False, indent=2))
    elif args.command in ('audit', 'index'):
        report = audit(args.corpus)
        if args.command == 'index':
            idx = Index(chunks(load_pages(args.corpus)))
            idx.save(args.index, report)
            report['chunks'] = len(idx.chunks)
            report['method'] = idx.method
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.command == 'query':
        print(json.dumps(Index.load(args.index).search(args.question, args.top_k), ensure_ascii=False, indent=2))
    elif args.command == 'chat':
        from cs_rag_security.pipeline import answer
        if args.demo:
            from cs_rag_security.demo import answer_demo, load_demo_index, load_verified_documentary_index
            if args.mode != 'C_defensa_propuesta' or args.provider == 'api':
                p.error('--demo requiere defensa C y proveedor local o mock')
            verify = args.demo_version == 5 and args.provider == 'local'
            loader = load_verified_documentary_index if verify else load_demo_index
            try:
                index = loader(args.index)
            except (OSError, ValueError, TypeError, KeyError):
                if verify:
                    p.error('No se pudo leer y verificar el índice documental y su huella autorizada.')
                raise
            result = answer_demo(
                index, args.question, args.provider, args.top_k,
                args.documental, converse=True, version=args.demo_version,
            )
        else:
            result = answer(Index.load(args.index), args.question, args.mode,
                            args.provider, args.top_k, args.documental)
            if not args.audit_raw:
                from cs_rag_security.traceability import sanitize_chunk_dict
                metadata = result.pop('generation_metadata') or {}
                result.pop('raw_response')
                if metadata.get('refusal') or metadata.get('finish_reason') in ('refusal', 'content_filter'):
                    result['response'] = 'Me abstengo: el modelo rechazó la consulta.'
                for key in ('retrieved', 'evaluated_chunks', 'discarded_chunks'):
                    result[key] = [sanitize_chunk_dict(chunk) for chunk in result[key]]
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == 'quality':
        from cs_rag_security.evaluation import evaluate_quality
        ann_path = args.annotations or 'docs/evaluation/plantilla_anotacion_qa.csv'
        out_dir = Path(args.output)
        report = evaluate_quality(ann_path, args.mapping, traces_source=args.traces)
        out_dir.mkdir(parents=True, exist_ok=True)
        report.save_json(out_dir / 'quality_metrics.json')
        report.save_csv(out_dir / 'quality_metrics.csv')
        report.save_comparison_csv(out_dir / 'quality_summary_comparison.csv')
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    elif args.command == 'audit-experiment':
        from cs_rag_security.evaluation.audit_experiment import audit_experiments
        run_targets = args.runs or ['results/llm_baseline', 'results/offline_20261117_final', 'results/piloto_ollama_pr7.json']
        audit_rep = audit_experiments(
            run_targets, annotations_path=args.annotations, mapping_path=args.mapping,
            base_dir=args.audit_base,
        )
        out_dir = Path(args.output)
        out_dir.mkdir(parents=True, exist_ok=True)
        audit_rep.save_json(out_dir / 'audit_report.json')
        audit_rep.save_markdown(out_dir / 'audit_report.md')
        print(json.dumps(audit_rep.to_dict(), ensure_ascii=False, indent=2))
    elif args.command == 'paper-artifacts':
        from cs_rag_security.evaluation.paper import generate_paper_artifacts
        result = generate_paper_artifacts(
            output_dir=args.output,
            run_paths=args.runs,
            annotations_path=args.annotations,
            mapping_path=args.mapping,
            traces_path=args.traces,
            security_metrics_path=args.security_metrics,
            benign_metrics_path=args.benign_metrics,
            force=args.force,
            base_dir=args.audit_base,
        )
        print(json.dumps(result['manifest'], ensure_ascii=False, indent=2))
    else:
        from cs_rag_security.evaluation import run
        print(json.dumps(run(args), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
