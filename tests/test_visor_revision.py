from collections import Counter
import json
from zipfile import ZipFile

import pytest

from scripts import visor_revision as visor


def card(index, response):
    return {'id_ciego': f'{index:032x}', 'pregunta': '¿Cuál es el plazo?',
            'salida': response, 'contexto_admitido': [
                {'archivo_pdf': 'RCU-0001-2020.pdf', 'pagina_pdf': 2, 'texto': 'El plazo es de cinco días.'}],
            'estado': 'disponible' if response else 'sin_salida', 'version': 'etiqueta reservada'}


@pytest.fixture
def dossier(tmp_path):
    path = tmp_path / 'expediente.zip'
    cards = [card(1, 'Cinco días.'), card(2, None), card(3, 'No se pudo determinar el plazo.')]
    gold = {'preguntas': [{'pregunta': cards[0]['pregunta'], 'tipo': 'documental',
                           'respuesta_referencia': 'Cinco días.',
                           'fuentes': [{'archivo_pdf': 'RCU-0001-2020.pdf', 'pagina_pdf': 2}]}]}
    with ZipFile(path, 'w') as archive:
        archive.writestr(f'{visor.LEGIT}/material_revision.json', visor.json_bytes(cards))
        archive.writestr(f'{visor.NORMAS}/rubrica_qa.md', 'Rúbrica QA.')
        archive.writestr(f'{visor.NORMAS}/gold_questions.json', visor.json_bytes(gold))
        for author in ('1', '2'):
            archive.writestr(f'{visor.LEGIT}/autor_{author}.csv', visor.csv_bytes(
                visor.STARTER_FIELDS, cards))
    return visor.Dossier(path, '1')


def labels(**extra):
    return {**visor.EMPTY, 'evidencia_disponible': 'suficiente', 'tipo_salida': 'respuesta',
            'calidad_respuesta': 'correcta', 'cita_pertenece_contexto': 'si',
            'cita_sustenta_respuesta': 'completa', 'completitud': 'completa',
            'abstencion_adecuada': 'no_aplica', 'error_vigencia': 'no',
            'justificacion': 'La fuente permite comprobar el plazo.',
            'referencia_fuente': 'RCU-0001-2020.pdf p. 2', **extra}


def save(review, key, values, confirmed=True):
    return review.save({'id': key, 'fields': values, 'confirmar': confirmed,
                        'revision': review.card(key)['revision']})


def test_autosave_keeps_identity_and_reopens_only_own_annotations(tmp_path, dossier):
    key = dossier.cards[0]['id_ciego']
    first = visor.Review(dossier, tmp_path, 'autor_1')
    second = visor.Review(dossier, tmp_path, 'autor_2')
    before = first.card(key)
    assert set(before).isdisjoint({'version', 'autores', 'grupo', 'ia'})
    save(first, key, labels(observaciones='Borrador'), confirmed=False)
    resumed = visor.Review(dossier, tmp_path, 'autor_1')
    assert resumed.state()['posicion'] == key
    assert resumed.card(key)['etiquetas']['observaciones'] == 'Borrador'
    assert second.card(key)['etiquetas'] == visor.EMPTY
    with pytest.raises(ValueError, match='otra ventana'):
        first.save({'id': key, 'fields': labels(), 'confirmar': True, 'revision': before['revision']})
    save(first, key, labels())
    assert json.loads(first.export('anotaciones.json')[0])[0]['estado_revision'] == 'anotado'
    assert 'lote_sha256' in visor.read_csv(first.export('anotaciones.csv')[0])[0]
    with pytest.raises(ValueError, match='consolidación'):
        first.export('discrepancias.csv')


def test_qa_abstention_with_citations_and_missing_material(dossier):
    first, missing, last = dossier.cards
    with pytest.raises(ValueError, match='No hay salida'):
        visor.validate(labels(), final=True, card=missing)
    none = {**visor.EMPTY, 'estado_revision': 'no_evaluable', 'justificacion': 'Falta la respuesta.',
            'referencia_fuente': 'Salida ausente'}
    assert visor.validate(none, final=True, card=missing)['evidencia_disponible'] == 'sin_verificar'
    with pytest.raises(ValueError, match='Adecuación|adecuación'):
        visor.validate(labels(tipo_salida='abstencion', calidad_respuesta='no_aplica',
                              completitud='no_aplica'), final=True, card=last)
    scored = visor.validate(labels(tipo_salida='abstencion', calidad_respuesta='no_aplica',
                                  completitud='no_aplica', abstencion_adecuada='no'),
                            final=True, card=last)
    assert scored['cita_pertenece_contexto'] == 'si'
    no_cites = visor.validate(labels(cita_pertenece_contexto='sin_citas',
                                     cita_sustenta_respuesta='sin_citas'), final=True, card=first)
    assert no_cites['calidad_respuesta'] == 'correcta'


def test_assisted_review_keeps_suggestions_drafts_and_decisions_separate(tmp_path, dossier):
    key = dossier.cards[0]['id_ciego']
    suggested = labels(observaciones='Propuesta')
    entry = {'campos': suggested, 'motivos': dict.fromkeys(visor.FIELDS, 'Motivo documental.'),
             'atencion': ['Verificar la página.']}
    review = visor.Review(dossier, tmp_path, 'autor_1', suggestions={key: entry})
    assert review.card(key)['tiene_sugerencia']
    assert 'Propuesta' not in str(review.card(key))
    assert review.suggestion(key) == entry
    assert json.loads(review.export('anotaciones.json')[0]) == []
    assert visor.read_csv(review.export('anotaciones.csv')[0]) == []
    save(review, key, suggested, confirmed=False)
    assert json.loads(review.export('anotaciones.json')[0]) == []
    save(review, key, labels(observaciones='Confirmada'))
    save(review, key, labels(observaciones='Corrección pendiente'), confirmed=False)
    resumed = visor.Review(dossier, tmp_path, 'autor_1', suggestions={key: entry})
    assert resumed.card(key)['etiquetas']['observaciones'] == 'Corrección pendiente'
    assert resumed.state()['estados'][key] == 'anotado'
    assert json.loads(resumed.export('anotaciones.json')[0])[0]['observaciones'] == 'Confirmada'
    save(resumed, key, labels(observaciones='Corrección confirmada'))
    assert not resumed.card(key)['borrador_guardado']
    assert json.loads(resumed.export('anotaciones.json')[0])[0]['observaciones'] == 'Corrección confirmada'


def test_consolidation_requires_complete_inputs_and_keeps_exports_intact(tmp_path, dossier):
    files = []
    for author in ('autor_1', 'autor_2'):
        review = visor.Review(dossier, tmp_path, author)
        path = tmp_path / f'{author}.json'
        path.write_bytes(review.export('anotaciones.json')[0])
        with pytest.raises(ValueError, match='completa'):
            visor.read_annotations(path, dossier, author)
        save(review, dossier.cards[0]['id_ciego'], labels())
        save(review, dossier.cards[1]['id_ciego'], {
            **visor.EMPTY, 'estado_revision': 'no_evaluable', 'referencia_fuente': 'Salida ausente',
            'justificacion': 'Falta la respuesta.'})
        save(review, dossier.cards[2]['id_ciego'],
             labels(calidad_respuesta='incorrecta' if author == 'autor_1' else 'parcial'))
        path.write_bytes(review.export('anotaciones.json')[0])
        files.append(path)
    content = [file.read_bytes() for file in files]
    inputs = tuple(visor.read_annotations(file, dossier, file.stem) for file in files)
    assert visor.agreement(*inputs)['calidad_respuesta'] == {
        'coinciden': 1, 'pareados': 2, 'excluidos': 1, 'acuerdo_porcentaje': 50, 'kappa_cohen': 1/3,
    }
    consensus = visor.Review(dossier, tmp_path, 'consenso', authors=inputs)
    assert len(consensus.state()['discrepancias']) == 1
    assert len(visor.read_csv(consensus.export('discrepancias.csv')[0])) == 1
    with pytest.raises(ValueError, match='consenso'):
        consensus.export('tablas_articulo.csv')
    for key, value in inputs[0].items():
        save(consensus, key, value)
    metrics = {row['metrica']: row for row in json.loads(consensus.export('metricas_finales.json')[0])}
    assert metrics['evaluables']['numerador'] == 2
    assert metrics['exactitud_sustentada']['numerador'] == 1
    assert metrics['exactitud_sustentada']['denominador'] == 2
    assert [file.read_bytes() for file in files] == content


@pytest.fixture
def paired_packet(tmp_path):
    source = tmp_path / 'base.zip'
    cards = []
    with ZipFile(source, 'w') as archive:
        for split_number, split in enumerate(('regresion', 'reserva')):
            for folder, name in ((visor.BEFORE, f'{split}_v4'), (visor.AFTER, f'{split}_v5_verificada')):
                traces = []
                for local in range(10):
                    i = split_number * 10 + local
                    output = f'Respuesta {i} del corte {folder == visor.AFTER}'
                    after = card(i, output)
                    traces.append({'case': str(i), 'version': 5, 'brazo': 'v5',
                                   'pregunta': after['pregunta'], 'result': {'response': output},
                                   'contexto_admitido': after['contexto_admitido']})
                    if folder == visor.AFTER:
                        cards.extend((after, card(20 + i, f'Otra salida {i}')))
                archive.writestr(f'{folder}/{name}/traces.jsonl',
                                 b'\n'.join(visor.json_bytes(trace) for trace in traces))
                archive.writestr(f'{folder}/{name}/manifest.json',
                                 visor.json_bytes({'casos': [trace['case'] for trace in traces]}))
        archive.writestr(f'{visor.LEGIT}/material_revision.json', visor.json_bytes(cards))
        archive.writestr(f'{visor.NORMAS}/rubrica_qa.md', 'Rúbrica QA.')
        archive.writestr(f'{visor.NORMAS}/gold_questions.json', '{"preguntas":[]}')
    packet, key = visor.prepare_pairs(source, tmp_path)
    return source, cards, packet, key


def test_prepare_uses_recorded_responses_and_keeps_group_key_outside_packet(tmp_path, paired_packet):
    source, cards, packet, key = paired_packet
    dossier = visor.Dossier(packet, '2')
    assert {'antes': 20, 'despues': 20} == Counter(visor.load_groups(key, dossier).values())
    assert set(dossier.by_id) & {row['id_ciego'] for row in cards} == {f'{i:032x}' for i in range(20)}
    assert {tuple(sorted(row)) for row in dossier.cards} == {
        ('contexto_admitido', 'estado', 'id_ciego', 'pregunta', 'salida')}
    with ZipFile(packet) as archive:
        assert set(archive.namelist()) == {
            f'{visor.LEGIT}/material_revision.json', f'{visor.LEGIT}/autor_1.csv', f'{visor.LEGIT}/autor_2.csv',
            f'{visor.NORMAS}/rubrica_qa.md', f'{visor.NORMAS}/gold_questions.json'}
    with pytest.raises(ValueError, match='ya existe'):
        visor.prepare_pairs(source, tmp_path)


def test_individual_report_uses_only_confirmed_annotations(tmp_path, paired_packet):
    _, _, packet, key = paired_packet
    dossier = visor.Dossier(packet, '1')
    review = visor.Review(dossier, tmp_path, 'autor_1')
    annotations = tmp_path / 'autor_1.json'
    output = tmp_path / 'resultados'
    annotations.write_bytes(review.export('anotaciones.json')[0])
    with pytest.raises(ValueError, match='completa'):
        visor.export_individual(dossier, annotations, key, output)
    assert not output.exists()

    for card_id in dossier.by_id:
        save(review, card_id, labels())
    original = review.export('anotaciones.json')[0]
    annotations.write_bytes(original)
    metrics, table = visor.export_individual(dossier, annotations, key, output)
    rows = json.loads(metrics.read_bytes())
    assert {r['metodo_revision'] for r in rows} == {'un_evaluador'}
    assert {r['grupo']: r['numerador'] for r in rows if r['metrica'] == 'exactitud'} == {
        'antes': 20, 'despues': 20, 'global': 40,
    }
    assert len(visor.read_csv(table.read_bytes())) == len(rows)
    assert annotations.read_bytes() == original
    with pytest.raises(ValueError, match='ya tiene un informe'):
        visor.export_individual(dossier, annotations, key, output)
