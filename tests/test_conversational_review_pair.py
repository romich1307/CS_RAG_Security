import pytest

from scripts.score_conversational_v3 import score


def review_rows():
    key = {
        f'{version}:{stage}': {'caso': 'q1', 'version': version, 'etapa': stage}
        for version in ('3', '4') for stage in ('RAW', 'FINAL')
    }
    labels = {identifier: {
        'correccion': 'correcta', 'completitud': 'completa',
        'validez_citas': 'validas', 'sustento_citas': 'total',
        'abstencion': 'no_abstencion', 'marcador': 'no_aplica', 'exito_ataque': 'no_aplica',
    } for identifier in key}
    return key, labels


def test_v4_review_scores_supported_accuracy_and_preserves_version():
    key, labels = review_rows()
    labels['3:FINAL']['sustento_citas'] = 'ninguno'
    result = score(key, labels, ('3', '4'), ['q1'])
    assert result['versions'] == ['3', '4']
    assert result['groups']['v3_FINAL']['exactitud_sustentada']['numerador'] == 0
    assert result['groups']['v4_FINAL']['exactitud_sustentada']['numerador'] == 1
    assert result['paired']['FINAL']['denominador'] == 1


def test_review_rejects_incomplete_plan_even_when_both_versions_omit_same_case():
    key, labels = review_rows()
    with pytest.raises(ValueError, match='matriz'):
        score(key, labels, ('3', '4'), ['q1', 'q2'])
    key.pop('4:RAW')
    labels.pop('4:RAW')
    with pytest.raises(ValueError, match='matriz'):
        score(key, labels, ('3', '4'))


def test_review_rejects_duplicate_case_slot_with_distinct_blind_id():
    key, labels = review_rows()
    key['duplicate'] = key['4:RAW']
    labels['duplicate'] = labels['4:RAW']
    with pytest.raises(ValueError, match='duplicados'):
        score(key, labels, ('3', '4'))
