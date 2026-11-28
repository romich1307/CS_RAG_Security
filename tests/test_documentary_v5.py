import json

import pytest

from cs_rag_security import demo
from cs_rag_security.conversational_v5 import anchored_excerpt, verified_excerpts
from cs_rag_security.ingestion.segmentacion import normative_chunks
from cs_rag_security.retrieval import Index
from cs_rag_security.retrieval.documental import rank


def page(number, text, *, pending=False):
    return {'documento_id': 'RCU-9999-2020', 'archivo_pdf': 'RCU-9999-2020.pdf', 'pagina_pdf': number,
            'texto': text, 'origen': 'oficial_piloto', 'ocr_revision_manual_pendiente': pending}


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


def test_candidate_filters_pending_ocr_and_reuses_literal_and_citation(monkeypatch):
    passage = 'La comisión escolar analiza solicitudes recibidas durante el semestre.'
    pending = 'La comisión escolar analiza solicitudes de matrícula de evaluación de forma mensual.'
    chunks = normative_chunks([page(2, pending, pending=True), page(3, passage)])
    attempts = []
    def local(messages, hits, *_args, **_kwargs):
        attempts.append(hits)
        return {'text': json.dumps({'extractos': [
            {'peticion': 1, 'pasaje': 1, 'extracto': passage}]}), 'metadata': {'model': 'fixture'}}
    monkeypatch.setattr(demo, 'generate', local)
    result = demo.answer_demo(Index(chunks), '¿Quién analiza las solicitudes de matrícula?', converse=True, version=5)
    assert len(attempts) == 1 and not result['abstained']
    assert result['coverage'] == 'completa' and '[RCU-9999-2020.pdf p. 3]' in result['response']
    assert any('ocr_revision_pendiente' in h['discard_reasons'] for h in result['evaluated_chunks'])


def test_closed_list_continuation_excludes_other_category_and_keeps_both_citations(monkeypatch):
    chunks = normative_chunks([
        page(2, 'Art. 12. Clasificación: a) Según el lugar: • Aula b) Según el horario: • Mañana'),
        page(3, '• Tarde • Noche c) Según el servicio: • Biblioteca'),
    ])
    def generate(*args, **kwargs):
        return {'text': '{"extractos":[]}', 'metadata': {'model': 'fixture'}}
    monkeypatch.setattr(demo, 'generate', generate)
    result = demo.answer_demo(Index(chunks), '¿Qué opciones existen según el horario?', converse=True, version=5)
    assert result['coverage'] == 'completa'
    assert 'Mañana' in result['response'] and 'Noche' in result['response']
    assert 'Biblioteca' not in result['response'] and 'Aula' not in result['response']
    assert [source['pagina'] for source in result['sources']] == [2, 3]


def test_streamlit_v5_uses_separate_documentary_index(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    index = tmp_path / 'version_documental.json'
    Index(normative_chunks([page(4, 'La comisión escolar analiza solicitudes recibidas durante el semestre.')])).save(index, {})
    monkeypatch.setenv('RAG_DOCUMENTARY_INDEX', str(index))
    def generate(*args, **kwargs):
        return {'text': '{"extractos":[{"peticion":1,"pasaje":1,"extracto":"La comisión escolar analiza solicitudes recibidas durante el semestre"}]}',
                'metadata': {'model': 'fixture'}}
    monkeypatch.setattr(demo, 'generate', generate)
    app = AppTest.from_file('app/streamlit_app.py').run()
    app.selectbox(key='proveedor').select('local').run()
    version = next(field for field in app.selectbox if field.label == 'Versión conversacional')
    version.set_value(5)
    app.text_input[0].set_value('¿Quién analiza las solicitudes recibidas durante el semestre?')
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert any('demo_conversacional_v5' in elem.value for elem in app.caption)
    assert '[RCU-9999-2020.pdf p. 4]' in app.text[0].value


def test_disposition_has_its_own_span_after_previous_article():
    blocks = normative_chunks([page(5, 'Art. 33. Norma general.\nPRIMERA.- Los talleres se podrán convalidar.\nSEGUNDA.- Se archivará la solicitud.')])
    assert len(blocks) == 3
    assert blocks[1]['texto'] == 'PRIMERA.- Los talleres se podrán convalidar.'
