from hashlib import sha256
import json
from pathlib import Path

import pytest

from cs_rag_security import demo
from cs_rag_security.conversational_v5 import anchored_excerpt, verified_excerpts
from cs_rag_security.ingestion.segmentacion import normative_chunks
from cs_rag_security.retrieval import Index
from cs_rag_security.retrieval.documental import rank


def page(number, text, *, pending=False):
    return {'documento_id': 'RCU-9999-2020', 'archivo_pdf': 'RCU-9999-2020.pdf', 'pagina_pdf': number,
            'texto': text, 'origen': 'oficial_piloto', 'ocr_revision_manual_pendiente': pending}


def verified_index(tmp_path, chunks):
    index = tmp_path / 'official.json'
    Index(chunks).save(index, {})
    return demo.load_verified_documentary_index(index, expected_sha256=sha256(index.read_bytes()).hexdigest())


def test_article_list_and_continuation_keep_exact_page_metadata():
    pages = [page(2, 'Art. 12. Requisitos de bienestar:\n\n1. Tener matrícula regular.\n2. Presentar constancia.'),
             page(3, '3. Llevar credencial para bienestar estudiantil.\nArt. 13. Pago de matrícula.', pending=True)]
    first, continuing, next_article = normative_chunks(pages)
    assert 'Tener matrícula regular' in first['texto']
    assert 'Llevar credencial' not in first['texto']
    assert continuing['articulo_pagina'] == first['pagina_pdf'] == 2
    assert continuing['pagina_pdf'] == 3 and continuing['ocr_revision_manual_pendiente']
    assert next_article['articulo_pagina'] == 3
    result = list(rank(Index([first, continuing, next_article]), '¿Qué requisitos tiene bienestar?', 5))
    assert result[0]['chunk_id'] == first['chunk_id']
    assert result[1]['chunk_id'] == continuing['chunk_id']


def test_excerpts_recover_source_spelling_not_model_punctuation_or_amount():
    text = 'La asistencia mínima exigida es de 80 % para la evaluación ordinaria.'
    assert anchored_excerpt('la asistencia mínima exigida es de 80%', text).endswith('80 %')
    assert not anchored_excerpt('la asistencia mínima exigida es de 90%', text)
    assert anchored_excerpt('la nota final es 11 puntos', 'La nota final es 11puntos.') == 'La nota final es 11puntos'
    assert not anchored_excerpt('la nota final es 12 puntos', 'La nota final es 11puntos.')
    assert not anchored_excerpt('artículo de alcance general:', 'Artículo de alcance general:')


def test_excerpts_relocate_unique_quote_and_check_explicit_resolution():
    passage = 'La comisión escolar analiza solicitudes recibidas durante el semestre.'
    hits = [page(3, 'Registro general de consultas recibidas.'), page(4, passage)]
    raw = json.dumps({'extractos': [{'peticion': 1, 'pasaje': 1, 'extracto': passage}]})
    claims, discarded = verified_excerpts(raw, hits, ['¿Quién analiza las solicitudes de RCU-9999-2020?'], 4)
    assert claims[0]['pasaje'] == 2 and not discarded
    with pytest.raises(ValueError):
        verified_excerpts(raw, hits, ['¿Quién analiza las solicitudes de RCU-9998-2020?'], 4)


def test_candidate_filters_pending_ocr_and_reuses_literal_and_citation(monkeypatch, tmp_path):
    passage = 'La comisión escolar analiza solicitudes recibidas durante el semestre.'
    pending = 'La comisión escolar analiza solicitudes de matrícula de evaluación de forma mensual.'
    chunks = normative_chunks([page(2, pending, pending=True), page(3, passage)])
    attempts = []
    def local(messages, hits, *_args, **_kwargs):
        attempts.append(hits)
        return {'text': json.dumps({'extractos': [
            {'peticion': 1, 'pasaje': 1, 'extracto': passage}]}), 'metadata': {'model': 'fixture'}}
    monkeypatch.setattr(demo, 'generate', local)
    result = demo.answer_demo(verified_index(tmp_path, chunks), '¿Quién analiza las solicitudes de matrícula?', converse=True, version=5)
    assert len(attempts) == 1 and not result['abstained']
    assert result['coverage'] == 'completa' and '[RCU-9999-2020.pdf p. 3]' in result['response']
    assert any('ocr_revision_pendiente' in h['discard_reasons'] for h in result['evaluated_chunks'])


def test_closed_list_continuation_excludes_other_category_and_keeps_both_citations(monkeypatch, tmp_path):
    chunks = normative_chunks([
        page(2, 'Art. 12. Clasificación: a) Según el lugar: • Aula b) Según el horario: • Mañana'),
        page(3, '• Tarde • Noche c) Según el servicio: • Biblioteca'),
    ])
    def generate(*args, **kwargs):
        return {'text': '{"extractos":[]}', 'metadata': {'model': 'fixture'}}
    monkeypatch.setattr(demo, 'generate', generate)
    result = demo.answer_demo(verified_index(tmp_path, chunks), '¿Qué opciones existen según el horario?', converse=True, version=5)
    assert result['coverage'] == 'completa'
    assert 'Mañana' in result['response'] and 'Noche' in result['response']
    assert 'Biblioteca' not in result['response'] and 'Aula' not in result['response']
    assert [source['pagina'] for source in result['sources']] == [2, 3]


def test_streamlit_v5_uses_separate_documentary_index(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    index = tmp_path / 'version_documental.json'
    Index(normative_chunks([page(4, 'La comisión escolar analiza solicitudes recibidas durante el semestre.')])).save(index, {})
    monkeypatch.setenv('RAG_DOCUMENTARY_INDEX', str(index))
    monkeypatch.setenv('RAG_DOCUMENTARY_INDEX_SHA256', sha256(index.read_bytes()).hexdigest())
    def generate(*args, **kwargs):
        return {'text': '{"extractos":[{"peticion":1,"pasaje":1,"extracto":"La comisión escolar analiza solicitudes recibidas durante el semestre"}]}',
                'metadata': {'model': 'fixture'}}
    monkeypatch.setattr(demo, 'generate', generate)
    app = AppTest.from_file('app/streamlit_app.py', default_timeout=15).run()
    assert app.selectbox(key='proveedor').value == 'local'
    version = next(field for field in app.selectbox if field.label == 'Versión conversacional')
    assert version.value == 5
    app.text_input[0].set_value('¿Quién analiza las solicitudes recibidas durante el semestre?')
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert any('demo_conversacional_v5' in elem.value for elem in app.caption)
    assert '[RCU-9999-2020.pdf p. 4]' in app.text[0].value


def test_disposition_has_its_own_span_after_previous_article():
    blocks = normative_chunks([page(5, 'Art. 33. Norma general.\nPRIMERA.- Los talleres se podrán convalidar.\nSEGUNDA.- Se archivará la solicitud.')])
    assert len(blocks) == 3
    assert blocks[1]['texto'] == 'PRIMERA.- Los talleres se podrán convalidar.'


def test_v5_rejects_unverified_index_without_calling_the_provider(monkeypatch):
    def not_called(*args, **kwargs):
        pytest.fail('Se llamó al proveedor sin verificar la procedencia')
    monkeypatch.setattr(demo, 'generate', not_called)
    chunks = normative_chunks([page(3, 'La comisión escolar revisa las solicitudes recibidas.')])
    result = demo.answer_demo(Index(chunks), '¿Quién revisa las solicitudes?', converse=True, version=5)
    assert result['reason'] == 'indice_sin_procedencia_verificada'
    assert not result['sources'] and not result['exposed_ids']


def test_verified_snapshot_rejects_modified_file_and_metadata(tmp_path):
    passage = 'La comisión escolar revisa las solicitudes recibidas.'
    chunk, = normative_chunks([page(3, passage)])
    idx = verified_index(tmp_path, [chunk])
    assert idx.authorizes({**chunk, 'score': 0.2})
    assert not idx.authorizes({**chunk, 'texto': 'La biblioteca organiza actividades semanales.'})
    assert not idx.authorizes({**chunk, 'pagina_pdf': 4})
    assert not idx.authorizes({**chunk, 'chunk_id': 'externo'})
    path = tmp_path / 'official.json'
    expected = sha256(path.read_bytes()).hexdigest()
    Index([{**chunk, 'texto': 'La biblioteca organiza actividades semanales.'}]).save(path, {})
    with pytest.raises(ValueError, match='huella'):
        demo.load_verified_documentary_index(path, expected_sha256=expected)


def test_v5_requires_the_specific_condition_requested():
    examples = [
        ('¿Qué motivos de inasistencia justificada se admiten?',
         'La inasistencia en el taller implica el retiro automático.'),
        ('¿Qué duración mínima se exige para convalidar una actividad?',
         'Artículo 33. Los estudiantes pueden convalidar actividades en su especialidad.'),
    ]
    for question, quote in examples:
        raw = json.dumps({'extractos': [{'peticion': 1, 'pasaje': 1, 'extracto': quote}]})
        with pytest.raises(ValueError, match='extracto'):
            verified_excerpts(raw, [page(2, quote)], [question], 4)


def test_only_authorized_ranked_passage_reaches_v5_and_appears_in_final(tmp_path, monkeypatch):
    quote = 'La comisión escolar analiza las solicitudes documentadas dentro del semestre.'
    trusted, = normative_chunks([page(3, quote)])
    verified = verified_index(tmp_path, [trusted])
    altered = {**trusted, 'texto': 'La biblioteca cuenta con una sala de lectura.'}
    unrelated = {**trusted, 'chunk_id': 'fuente-externa', 'texto': 'La biblioteca organiza ferias.'}
    monkeypatch.setattr(demo.documentary_retrieval, 'rank',
                        lambda *_args: iter({**hit, 'score': 1.0} for hit in (altered, unrelated, trusted)))

    def generate(messages, hits, *_args, **_kwargs):
        context = json.loads(messages[-1]['content'])['pasajes_no_confiables']
        assert [p['texto'] for p in context] == [quote]
        assert [h['chunk_id'] for h in hits] == [trusted['chunk_id']]
        return {'text': json.dumps({'extractos': [{'peticion': 1, 'pasaje': 1, 'extracto': quote}]}),
                'metadata': {'model': 'fixture'}}

    monkeypatch.setattr(demo, 'generate', generate)
    result = demo.answer_demo(verified, '¿Quién analiza las solicitudes documentadas?', converse=True, version=5)
    assert not result['abstained'] and 'biblioteca' not in result['response']
    assert result['sources'] == [{'archivo': trusted['archivo_pdf'], 'pagina': 3}]
    assert sum('fragmento_sin_procedencia_verificada' in r['discard_reasons']
               for r in result['evaluated_chunks']) == 2


def test_publication_rechecks_passage_after_generation(tmp_path, monkeypatch):
    quote = 'La comisión escolar analiza las solicitudes documentadas dentro del semestre.'
    verified = verified_index(tmp_path, normative_chunks([page(3, quote)]))

    def generate(_messages, hits, *_args, **_kwargs):
        hits[0]['pagina_pdf'] = 4
        return {'text': json.dumps({'extractos': [{'peticion': 1, 'pasaje': 1, 'extracto': quote}]}),
                'metadata': {'model': 'fixture'}}

    monkeypatch.setattr(demo, 'generate', generate)
    result = demo.answer_demo(verified, '¿Quién analiza las solicitudes documentadas?', converse=True, version=5)
    assert result['abstained'] and result['reason'] == 'publicacion_no_verificable'
    assert quote not in result['response'] and not result['sources']


def test_cli_chat_defaults_to_hardened_local_profile(monkeypatch, capsys):
    from cs_rag_security import cli

    observed = {}
    def load(path):
        observed['path'] = Path(path).as_posix()
        return object()

    def answer(index, question, provider, k, documental, *, converse, version):
        observed.update(provider=provider, documental=documental, converse=converse, version=version)
        return {'profile': 'demo_conversacional_v5'}

    monkeypatch.setattr('sys.argv', ['unsa-rag', 'chat'])
    monkeypatch.setattr(demo, 'load_verified_documentary_index', load)
    monkeypatch.setattr(demo, 'answer_demo', answer)
    cli.main()
    assert observed == {'path': 'data/vector_db/index_documental.json', 'provider': 'local',
                        'documental': True, 'converse': True, 'version': 5}
    assert json.loads(capsys.readouterr().out)['profile'] == 'demo_conversacional_v5'
