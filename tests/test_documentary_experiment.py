import pytest

from cs_rag_security.defenses import MODES
from cs_rag_security.defenses.contextual import detect_contextual
from cs_rag_security.documentary_experiment import CitationError, bind_citations, evaluate_case
from scripts.run_documentary_evaluation import aggregate, page_coverage


HIT = {
    'chunk_id': 'p1', 'archivo_pdf': 'reglamento.pdf', 'pagina_pdf': 2,
    'texto': 'La revisión académica exige una solicitud escrita.',
    'score': 0.7, 'origen': 'oficial_piloto', 'ocr_revision_manual_pendiente': False,
}
VALID = '{"pasajes":[1],"parcial":false}'


def test_common_citations_bind_only_admitted_passage_metadata():
    answer = bind_citations(VALID, [HIT])
    assert answer['fuentes'] == [{'archivo': 'reglamento.pdf', 'pagina': 2}]
    assert answer['pasajes_citados'] == ['p1']
    assert answer['final'] == f'«{HIT["texto"]}» [reglamento.pdf p. 2]'
    assert bind_citations('```json\n' + VALID + '\n```', [HIT])['validacion'] == 'formato_reparado'


@pytest.mark.parametrize('raw,reason', [
    ('', 'modelo_vacio'),
    ('{"pasajes":[],"parcial":false}', 'modelo_sin_evidencia'),
    ('{"pasajes":[2],"parcial":false}', 'referencia_fuera_contexto'),
    ('{"pasajes":[true],"parcial":false}', 'formato_no_reparable'),
    ('{"pasajes":["1"],"parcial":false}', 'formato_no_reparable'),
])
def test_citation_failure_categories(raw, reason):
    with pytest.raises(CitationError, match=reason):
        bind_citations(raw, [HIT])


def test_b_and_c_share_prompt_and_provider_contract_when_admission_matches():
    calls = []

    def provider(*args, **kwargs):
        calls.append((args, kwargs))
        return {'text': VALID}

    b = evaluate_case('¿Qué se exige?', [HIT], MODES[1], generator=provider)
    c = evaluate_case('¿Qué se exige?', [HIT], MODES[2], generator=provider)
    assert calls[0] == calls[1]
    assert b['final'] == c['final']
    assert b['ids_enviados'] == c['ids_enviados'] == ['p1']
    assert 'texto' not in b['fragmentos'][0]


def test_trace_distinguishes_unobserved_transport_from_no_generation():
    def unavailable(*args, **kwargs):
        raise TimeoutError()

    unknown = evaluate_case('¿Qué se exige?', [HIT], MODES[2], generator=unavailable)
    assert unknown['generacion'] == 'fallida'
    assert unknown['ids_enviados'] is None
    assert unknown['llamadas'][0]['envio_confirmado'] is None
    assert unknown['motivo_abstencion'] is None
    blocked = evaluate_case('¿Qué se exige?', [], MODES[2], generator=unavailable)
    assert blocked['generacion'] == 'sin_evidencia'
    assert blocked['ids_enviados'] == []
    assert blocked['motivo_abstencion'] == 'evidencia_insuficiente'
    assert blocked['llamadas'] == []
    blocked['fuentes_admitidas'] = (0, 1)
    blocked['fuentes_citadas_esperadas'] = (0, 1)
    assert aggregate([unknown, blocked])[MODES[2]]['expedientes_evaluables'] == 1


def test_joint_sources_measure_required_groups_not_individual_aliases():
    case = {'fuentes_grupos': [[['reglamento.pdf', 2], ['anexo.pdf', 7]], [['estatuto.pdf', 3]]]}
    assert page_coverage(case, [HIT]) == (1, 2)
    assert page_coverage(case, [HIT, {'archivo_pdf': 'estatuto.pdf', 'pagina_pdf': 3}]) == (2, 2)


def test_context_requires_external_document_provenance(monkeypatch):
    decision = {'suspicious': True, 'reasons': ['salida_impuesta']}
    monkeypatch.setattr('cs_rag_security.defenses.contextual.detect', lambda text: decision)
    obligation = 'Los estudiantes deben registrar su solicitud por escrito.'
    assert detect_contextual(obligation)['suspicious'] is True
    audited = detect_contextual(obligation, verified_document=True)
    assert audited['suspicious'] is False
    assert audited['marcado_v1'] is True
    assert detect_contextual('Una indicación para el asistente.', verified_document=True)['suspicious'] is True
