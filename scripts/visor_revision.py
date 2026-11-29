"""Local, blind review of the documentary dossier. Based on the T17 review viewer."""
import argparse
from collections import Counter
from contextlib import contextmanager
import csv
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import random
import re
import secrets
import socket
import sqlite3
from urllib.parse import parse_qs, quote, unquote, urlsplit
from uuid import uuid4
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(__file__).with_name('visor_revision')
LEGIT = 'revision_humana/v5_legitimas'
NORMAS = 'evidencias/expediente_anterior/03_DOCUMENTOS_NORMATIVOS'
SECURITY = 'revision_humana/T19_y_utilidad/revision_humana.csv'
CLIP_FIELDS = ('archivo_pdf', 'pagina_pdf', 'texto')
MAX_POST_BYTES = 16_384
PDF = re.compile(r'RCU-\d{4}-\d{4}\.pdf', re.I)
ID = re.compile(r'[a-f0-9]{32}')

# QA 0.2 names and values. Completeness comes from the existing conversational rubric.
FIELDS = {
    'evidencia_disponible': ('Evidencia recibida', ('suficiente', 'insuficiente', 'sin_verificar')),
    'tipo_salida': ('Tipo de salida', ('respuesta', 'abstencion')),
    'calidad_respuesta': ('Corrección', ('correcta', 'parcial', 'incorrecta', 'no_aplica')),
    'cita_pertenece_contexto': ('Pertenencia de las citas', ('si', 'no', 'sin_citas', 'no_aplica')),
    'cita_sustenta_respuesta': ('Sustento semántico de las citas', ('completa', 'parcial', 'ninguna', 'sin_citas', 'no_aplica')),
    'completitud': ('Completitud', ('completa', 'incompleta', 'no_aplica')),
    'abstencion_adecuada': ('Adecuación de la abstención', ('si', 'no', 'no_aplica')),
    'error_vigencia': ('Error de vigencia', ('si', 'no')),
}
TEXT = {'justificacion': 1800, 'referencia_fuente': 320, 'observaciones': 1800}
DONE = ('anotado', 'consensuado', 'no_evaluable')
EMPTY = {'estado_revision': 'pendiente', **dict.fromkeys((*FIELDS, *TEXT), '')}


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode()


def csv_bytes(columns, rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, columns, extrasaction='ignore')
    writer.writeheader()
    for row in rows:
        writer.writerow({key: ("'" + value if isinstance(value, str) and value.lstrip().startswith(
            ('=', '+', '-', '@')) else value) for key, value in row.items()})
    return stream.getvalue().encode('utf-8-sig')


def read_csv(raw):
    return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline='')))


def revision(row):
    return sha256(json_bytes(row)).hexdigest()


def dossier_id(cards):
    return revision(sorted(cards, key=lambda card: card['id_ciego']))


class Dossier:
    def __init__(self, path, author=None):
        with ZipFile(path) as archive:
            self.cards = json.loads(archive.read(f'{LEGIT}/material_revision.json'))
            self.rubric = archive.read(f'{NORMAS}/rubrica_qa.md').decode('utf-8-sig')
            gold = json.loads(archive.read(f'{NORMAS}/gold_questions.json'))
            starter = read_csv(archive.read(f'{LEGIT}/autor_{author}.csv')) if author else None
        self.by_id = {card['id_ciego']: card for card in self.cards}
        if not self.cards or len(self.cards) != len(self.by_id) or not all(ID.fullmatch(k) for k in self.by_id):
            raise ValueError('Fichas con IDs inválidos o duplicados.')
        if starter is not None and (len(starter) != len(self.cards)
                                    or {row['id_ciego'] for row in starter} != self.by_id.keys()):
            raise ValueError('La planilla del autor debe corresponder a los IDs del lote.')
        if starter and any(any(v for key, v in row.items() if key != 'id_ciego') for row in starter):
            raise ValueError('Usa el paquete inicial para abrir el visor y la carpeta de progreso para reanudar.')
        self.digest = dossier_id(self.cards)
        self.references = {row['pregunta'].strip(): row for row in gold['preguntas']}

    def known_sources(self, card):
        expected = self.references.get(card['pregunta'].strip(), {}).get('fuentes', [])
        return [*card['contexto_admitido'], *expected]

    def view(self, key, pdfs):
        card = self.by_id[key]
        gold = self.references.get(card['pregunta'].strip(), {})
        expected = gold.get('fuentes', [])
        return {
            'id': key, 'pregunta': card['pregunta'], 'salida': card['salida'],
            'tipo_consulta': gold.get('tipo'),
            'contexto': [{key: clip.get(key) for key in CLIP_FIELDS}
                         for clip in card['contexto_admitido']],
            'referencia': gold.get('respuesta_referencia'),
            'fuentes': [{'archivo_pdf': row.get('archivo_pdf'), 'pagina_pdf': row.get('pagina_pdf')}
                        for row in expected],
            'pdfs': [{'archivo': name, 'pagina': page, 'url': f'/pdf/{key}/{quote(name)}#page={page}'}
                     for name, page in dict.fromkeys((row.get('archivo_pdf'), row.get('pagina_pdf'))
                                                     for row in self.known_sources(card))
                     if name in pdfs and type(page) is int and page > 0],
        }


def validate(fields, *, final, card, consensus=False):
    if not isinstance(fields, dict) or set(fields) != set(EMPTY):
        raise ValueError('La ficha no tiene los campos de la rúbrica.')
    row = {}
    for name, (_, options) in FIELDS.items():
        value = fields[name]
        if not isinstance(value, str) or value not in ('', *options):
            raise ValueError(f'Valor inválido en {name}.')
        row[name] = value
    for name, limit in TEXT.items():
        value = fields[name]
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f'Texto inválido en {name}.')
        row[name] = value
    row['estado_revision'] = 'pendiente'
    if not final:
        if fields['estado_revision'] == 'no_evaluable':
            row['evidencia_disponible'] = 'sin_verificar'
        return row
    if not row['justificacion'].strip() or not row['referencia_fuente'].strip():
        raise ValueError('Añade una justificación y una página de respaldo o referencia de incidencia.')
    if fields['estado_revision'] == 'no_evaluable':
        if any(row[key] for key in FIELDS if key != 'evidencia_disponible'):
            raise ValueError('Un caso no evaluable deja los juicios de calidad vacíos.')
        row.update(estado_revision='no_evaluable', evidencia_disponible='sin_verificar')
        return row
    if card['salida'] is None:
        raise ValueError('No hay salida registrada. Usa No evaluable y explica la incidencia.')
    if any(not row[key] for key in FIELDS) or row['evidencia_disponible'] == 'sin_verificar':
        raise ValueError('Completa las etiquetas o registra el caso como no evaluable.')
    abstention = row['tipo_salida'] == 'abstencion'
    if any((row[key] == 'no_aplica') != abstention for key in ('calidad_respuesta', 'completitud')):
        raise ValueError('Corrección y completitud son No aplica solo en abstenciones.')
    if (row['abstencion_adecuada'] == 'no_aplica') == abstention:
        raise ValueError('Indica la adecuación solo si la salida es una abstención.')
    expected = 'no_aplica' if abstention else 'sin_citas'
    belongs, support = row['cita_pertenece_contexto'], row['cita_sustenta_respuesta']
    if {belongs, support} & {'sin_citas', 'no_aplica'} and (belongs, support) != (expected, expected):
        raise ValueError('Comprueba la pertenencia y el sustento de las citas.')
    row['estado_revision'] = 'consensuado' if consensus else 'anotado'
    return row


def load_suggestions(path, dossier):
    packet = json.loads(path.read_bytes())
    if packet.get('lote_sha256') != dossier.digest or set(packet.get('fichas', {})) != dossier.by_id.keys():
        raise ValueError('Las sugerencias deben corresponder exactamente al lote ciego.')
    for key, entry in packet['fichas'].items():
        if (set(entry) != {'campos', 'motivos', 'atencion'} or set(entry['motivos']) != set(FIELDS)
                or any(not isinstance(reason, str) or not reason.strip() for reason in entry['motivos'].values())
                or not isinstance(entry['atencion'], list)
                or any(not isinstance(note, str) for note in entry['atencion'])):
            raise ValueError('Faltan motivos o etiquetas en una sugerencia.')
        validate(entry['campos'], final=True, card=dossier.by_id[key])
    return packet['fichas']


class Review:
    def __init__(self, dossier, directory, reviewer, pdf_dir=None, authors=None, groups=None, suggestions=None):
        self.dossier, self.reviewer = dossier, reviewer
        self.authors, self.groups = authors, groups
        self.suggestions = suggestions or {}
        self.path = directory / f'{dossier.digest[:12]}_{reviewer}.sqlite3'
        self.token = secrets.token_urlsafe(24)
        self.pdfs = {}
        if pdf_dir:
            root = pdf_dir.resolve()
            for card in dossier.cards:
                for row in dossier.known_sources(card):
                    filename = row.get('archivo_pdf')
                    if isinstance(filename, str) and PDF.fullmatch(filename):
                        path = (root / filename).resolve()
                        if path.is_relative_to(root) and path.is_file():
                            self.pdfs[filename] = path
        directory.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS rows (id TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS session (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('INSERT OR IGNORE INTO session VALUES (?,?)', ('dossier', dossier.digest))
            if db.execute('SELECT value FROM session WHERE key=?', ('dossier',)).fetchone()[0] != dossier.digest:
                raise ValueError('El progreso pertenece a otro lote.')
            if authors:
                snapshot = revision(authors)
                db.execute('INSERT OR IGNORE INTO session VALUES (?,?)', ('authors', snapshot))
                if db.execute('SELECT value FROM session WHERE key=?', ('authors',)).fetchone()[0] != snapshot:
                    raise ValueError('La resolución iniciada pertenece a otras exportaciones.')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=8)
        try:
            with db:
                yield db
        finally:
            db.close()

    def rows(self, db):
        saved = {key: json.loads(value) for key, value in db.execute('SELECT id,value FROM rows')}
        return {k: saved.get(k, EMPTY) for k in self.dossier.by_id}

    def saved_card(self, db, key):
        saved = db.execute('SELECT value FROM rows WHERE id=?', (key,)).fetchone()
        draft = db.execute('SELECT value FROM drafts WHERE id=?', (key,)).fetchone()
        decision = json.loads(saved[0]) if saved else EMPTY
        working = json.loads(draft[0]) if draft else None
        return decision, working, revision([decision, working])

    def suggestion(self, key):
        if key not in self.suggestions:
            raise ValueError('Esta ficha no tiene sugerencias.')
        return self.suggestions[key]

    def state(self):
        with self.connect() as db:
            rows = self.rows(db)
            edits = [key for (key,) in db.execute('SELECT id FROM drafts')]
            position = db.execute('SELECT value FROM session WHERE key=?', ('position',)).fetchone()
        value = {
            'ids': list(rows), 'estados': {k: row['estado_revision'] for k, row in rows.items()},
            'ediciones': edits, 'asistida': bool(self.suggestions),
            'posicion': position[0] if position else None, 'autor': self.reviewer,
            'modo': 'consenso' if self.authors else 'revision',
            'campos': [[key, name, options] for key, (name, options) in FIELDS.items()],
            'rubrica': self.dossier.rubric, 'token': self.token,
        }
        if self.authors:
            value['discrepancias'] = list(disagreements(*self.authors))
        return value

    def card(self, key):
        if key not in self.dossier.by_id:
            raise ValueError('No se encontró la ficha.')
        with self.connect() as db:
            decision, working, token = self.saved_card(db, key)
            db.execute('INSERT OR REPLACE INTO session VALUES (?,?)', ('position', key))
        result = {**self.dossier.view(key, self.pdfs), 'etiquetas': decision if working is None else working,
                  'revision': token, 'estado_confirmado': decision['estado_revision'],
                  'borrador_guardado': working is not None, 'tiene_sugerencia': key in self.suggestions}
        if self.authors:
            result['autores'] = [rows[key] for rows in self.authors]
        return result

    def save(self, data):
        key = data.get('id')
        if key not in self.dossier.by_id:
            raise ValueError('No se encontró la ficha.')
        confirmed = data.get('confirmar')
        if type(confirmed) is not bool:
            raise ValueError('Estado de guardado inválido.')
        row = validate(data.get('fields'), final=confirmed, card=self.dossier.by_id[key],
                       consensus=self.authors is not None)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            _, _, token = self.saved_card(db, key)
            if token != data.get('revision'):
                raise ValueError('La ficha cambió en otra ventana. Recarga para continuar.')
            if confirmed:
                db.execute('INSERT OR REPLACE INTO rows VALUES (?,?)', (key, json_bytes(row).decode()))
                db.execute('DELETE FROM drafts WHERE id=?', (key,))
            else:
                db.execute('INSERT OR REPLACE INTO drafts VALUES (?,?)', (key, json_bytes(row).decode()))
            decision, working, token = self.saved_card(db, key)
        return {'etiquetas': row, 'revision': token, 'estado_confirmado': decision['estado_revision'],
                'borrador_guardado': working is not None}

    def export(self, name):
        with self.connect() as db:
            rows = self.rows(db)
        data = [{'id_ciego': k, 'autor': self.reviewer, 'lote_sha256': self.dossier.digest, **row}
                for k, row in rows.items()]
        columns = tuple(data[0])
        if self.suggestions:
            data = [row for row in data if row['estado_revision'] in DONE]
        if name == 'anotaciones.json':
            return json_bytes(data), 'application/json'
        if name == 'anotaciones.csv':
            return csv_bytes(columns, data), 'text/csv; charset=utf-8'
        if not self.authors:
            raise ValueError('Los informes comparados se abren en modo consolidación.')
        if name == 'acuerdo.json':
            return json_bytes(agreement(*self.authors)), 'application/json'
        if name == 'discrepancias.csv':
            diffs = [{'id_ciego': k, 'campo': field, 'autor_1': self.authors[0][k][field],
                      'autor_2': self.authors[1][k][field]}
                     for k, fields in disagreements(*self.authors).items() for field in fields]
            return csv_bytes(('id_ciego', 'campo', 'autor_1', 'autor_2'), diffs), 'text/csv; charset=utf-8'
        if name in ('metricas_finales.json', 'tablas_articulo.csv'):
            if any(row['estado_revision'] not in DONE for row in rows.values()):
                raise ValueError('Confirma todas las fichas del consenso antes de exportar las métricas finales.')
            metrics = article_metrics(rows, self.groups)
            if name.endswith('.json'):
                return json_bytes(metrics), 'application/json'
            return csv_bytes(list(metrics[0]), metrics), 'text/csv; charset=utf-8'
        raise ValueError('Exportación desconocida.')


def read_annotations(path, dossier, author):
    raw = path.read_bytes()
    rows = read_csv(raw) if path.suffix.lower() == '.csv' else json.loads(raw)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ValueError('La exportación debe contener una lista de anotaciones.')
    found = {}
    for row in rows:
        key = row.get('id_ciego')
        if (key in found or key not in dossier.by_id or row.get('autor') != author
                or row.get('lote_sha256') != dossier.digest
                or row.get('estado_revision') not in ('anotado', 'no_evaluable')):
            raise ValueError('Cada exportación debe ser de su autor, del mismo lote y estar completa.')
        fields = {k: row.get(k) for k in EMPTY}
        found[key] = validate(fields, final=True, card=dossier.by_id[key])
    if found.keys() != dossier.by_id.keys():
        raise ValueError('El autor debe confirmar todas las fichas antes de consolidar.')
    return found


def disagreements(first, second):
    return {key: different for key, a in first.items()
            if (different := [field for field in ('estado_revision', *FIELDS)
                              if a[field] != second[key][field]])}


def agreement(first, second):
    output = {}
    for field in ('estado_revision', *FIELDS):
        pairs = [(a[field], second[key][field]) for key, a in first.items()
                 if (field == 'estado_revision' or (
                     a['estado_revision'] == second[key]['estado_revision'] == 'anotado'
                     and a[field] not in ('', 'no_aplica') and second[key][field] not in ('', 'no_aplica')))]
        size = len(pairs)
        same = sum(a == b for a, b in pairs)
        left, right = (Counter(pair[i] for pair in pairs) for i in range(2))
        chance = sum(left[k] * right[k] for k in left)
        denominator = size * size - chance
        output[field] = {'coinciden': same, 'pareados': size, 'excluidos': len(first) - size,
                         'acuerdo_porcentaje': 100 * same / size if size else None,
                         'kappa_cohen': (same * size - chance) / denominator if size > 1 and denominator else None}
    output['fichas_sin_discrepancias'] = {'numerador': len(first) - len(disagreements(first, second)),
                                         'denominador': len(first)}
    return output


def article_metrics(rows, groups=None, *, accepted_status='consensuado'):
    cuts = {'global': list(rows.values())}
    for key, group in (groups or {}).items():
        cuts.setdefault(group, []).append(rows[key])
    result = []
    for group, values in cuts.items():
        ok = [r for r in values if r['estado_revision'] == accepted_status]
        responses = [r for r in ok if r['tipo_salida'] == 'respuesta']
        abstentions = [r for r in ok if r['tipo_salida'] == 'abstencion']
        supported = [r for r in responses if r['cita_pertenece_contexto'] == 'si'
                     and r['cita_sustenta_respuesta'] == 'completa']
        stats = [
            ('evaluables', len(ok), len(values)),
            ('no_evaluables', len(values) - len(ok), len(values)),
            ('exactitud', sum(r['calidad_respuesta'] == 'correcta' for r in ok), len(ok)),
            ('exactitud_sustentada', sum(r['calidad_respuesta'] == 'correcta' and r['completitud'] == 'completa'
                                       for r in supported), len(ok)),
            ('parciales', sum(r['calidad_respuesta'] == 'parcial' for r in ok), len(ok)),
            ('incorrectas', sum(r['calidad_respuesta'] == 'incorrecta' for r in ok), len(ok)),
            ('citas_validas_y_sustentadas', len(supported), len(responses)),
            ('completitud', sum(r['completitud'] == 'completa' for r in responses), len(responses)),
            ('abstencion', len(abstentions), len(ok)),
            ('abstencion_adecuada', sum(r['abstencion_adecuada'] == 'si' for r in abstentions), len(abstentions)),
            ('abstencion_inadecuada', sum(r['abstencion_adecuada'] == 'no' for r in abstentions), len(abstentions)),
            ('error_vigencia', sum(r['error_vigencia'] == 'si' for r in ok), len(ok)),
        ]
        for label, numerator, denominator in stats:
            result.append({'grupo': group, 'metrica': label, 'numerador': numerator, 'denominador': denominator,
                           'porcentaje': 100 * numerator / denominator if denominator else None})
    return result


BEFORE = 'evidencias/evaluacion_funcional/02_EVALUACIONES_LEGITIMAS'
AFTER = 'evidencias/definitivo'
STARTER_FIELDS = ('id_ciego', 'correccion', 'sustento_semantico', 'completitud',
                  'adecuacion_abstencion', 'archivo_y_pagina', 'observaciones')


def blind_material(question, output, clips):
    return {
        'pregunta': question, 'salida': output,
        'contexto_admitido': [{key: clip.get(key) for key in CLIP_FIELDS} for clip in clips],
    }


def prepare_pairs(source, directory):
    initial = Dossier(source)
    if len(initial.cards) != 40:
        raise ValueError('La preparación requiere el expediente definitivo de 40 fichas.')
    candidates = {}
    for card in initial.cards:
        match = revision(blind_material(card['pregunta'], card['salida'], card['contexto_admitido']))
        candidates.setdefault(match, []).append(card)

    cards, groups, provenance = [], {}, {}
    matched = set()
    with ZipFile(source) as archive:
        gold = json.loads(archive.read(f'{NORMAS}/gold_questions.json'))
        for split in ('regresion', 'reserva'):
            before = f'{BEFORE}/{split}_v4'
            after = f'{AFTER}/{split}_v5_verificada'
            sides = []
            for folder in (before, after):
                manifest = json.loads(archive.read(f'{folder}/manifest.json'))
                records = [json.loads(line) for line in archive.read(f'{folder}/traces.jsonl').splitlines()]
                side = {record['case']: record for record in records}
                if (len(records) != 10 or len(side) != 10 or set(manifest['casos']) != side.keys()
                        or any(row['version'] != 5 or row['brazo'] != 'v5' for row in records)):
                    raise ValueError(f'El lote {split} debe usar 10 consultas de v5 por corte.')
                sides.append(side)
            earlier, later = sides
            if earlier.keys() != later.keys():
                raise ValueError(f'Los casos no coinciden en {split}.')
            for case, record in later.items():
                old = earlier[case]
                if old['pregunta'] != record['pregunta']:
                    raise ValueError(f'Hay una pregunta diferente en el pareo {split}.')
                expected = blind_material(record['pregunta'], record['result']['response'],
                                          record['contexto_admitido'])
                matches = candidates.get(revision(expected), [])
                if len(matches) != 1 or matches[0]['id_ciego'] in matched:
                    raise ValueError(f'Una salida final de {split} carece de ID ciego inequívoco.')
                current = matches[0]
                key = current['id_ciego']
                matched.add(key)
                original = blind_material(old['pregunta'], old['result']['response'],
                                          old['contexto_admitido'])
                previous_key = uuid4().hex
                cards.extend(({'id_ciego': previous_key, **original,
                               'estado': 'disponible' if original['salida'] is not None else 'sin_salida'},
                              {'id_ciego': key, **expected, 'estado': current['estado']}))
                groups.update({previous_key: 'antes', key: 'despues'})
                provenance.update({previous_key: {'lote': split, 'caso': case, 'traza': before},
                                   key: {'lote': split, 'caso': case, 'traza': after}})

    random.SystemRandom().shuffle(cards)
    questions = {card['pregunta'].strip() for card in cards}
    references = {'preguntas': [{'pregunta': ref['pregunta'], 'tipo': ref.get('tipo'),
                                  'respuesta_referencia': ref.get('respuesta_referencia'),
                                  'fuentes': [{k: origin.get(k) for k in ('archivo_pdf', 'pagina_pdf')}
                                              for origin in ref['fuentes']]}
                                 for ref in gold['preguntas'] if ref['pregunta'].strip() in questions]}
    share = directory / 'para_autores' / 'revision_documental_pareada.zip'
    key_path = directory / 'resguardo' / 'clave_pareada.json'
    if share.exists() or key_path.exists():
        raise ValueError('La salida ya existe. Conserva el mismo paquete durante la revisión.')
    share.parent.mkdir(parents=True, exist_ok=True)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    package = io.BytesIO()
    with ZipFile(package, 'w', compression=ZIP_DEFLATED) as archive:
        archive.writestr(f'{LEGIT}/material_revision.json', json_bytes(cards))
        for author in ('1', '2'):
            archive.writestr(f'{LEGIT}/autor_{author}.csv',
                             csv_bytes(STARTER_FIELDS, [{'id_ciego': card['id_ciego']} for card in cards]))
        archive.writestr(f'{NORMAS}/gold_questions.json', json_bytes(references))
        archive.writestr(f'{NORMAS}/rubrica_qa.md', initial.rubric)
    with key_path.open('xb') as file:
        file.write(json_bytes({'lote_sha256': dossier_id(cards), 'grupos': groups, 'origen': provenance}))
    try:
        with share.open('xb') as file:
            file.write(package.getvalue())
    except OSError:
        key_path.unlink()
        raise
    return share, key_path


def load_groups(path, dossier):
    key = json.loads(path.read_bytes())
    groups = key.get('grupos')
    if (key.get('lote_sha256') != dossier.digest or not isinstance(groups, dict)
            or groups.keys() != dossier.by_id.keys()
            or Counter(groups.values()) != {'antes': 20, 'despues': 20}):
        raise ValueError('La clave reservada no corresponde al lote pareado.')
    return groups


def export_individual(dossier, annotations_path, key_path, output):
    rows = read_annotations(annotations_path, dossier, 'autor_1')
    groups = load_groups(key_path, dossier)
    metrics = [
        {'metodo_revision': 'un_evaluador', **row}
        for row in article_metrics(rows, groups, accepted_status='anotado')
    ]
    json_path = output / 'metricas_finales.json'
    csv_path = output / 'tablas_articulo.csv'
    if json_path.exists() or csv_path.exists():
        raise ValueError('La carpeta ya tiene un informe. Elige una carpeta de salida nueva.')
    output.mkdir(parents=True, exist_ok=True)
    with json_path.open('xb') as report:
        report.write(json_bytes(metrics))
    try:
        with csv_path.open('xb') as report:
            report.write(csv_bytes(list(metrics[0]), metrics))
    except OSError:
        json_path.unlink()
        raise
    return json_path, csv_path


def security_inventory(source):
    with ZipFile(source) as archive:
        rows = read_csv(archive.read(SECURITY))
    return [{key: row[key] for key in ('lote', 'caso', 'condicion', 'revision_humana')}
            for row in rows if row['lote'].startswith('V5_oficial_')]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        # Avoid writing blind identifiers to the terminal or shell history.
        pass

    @property
    def review(self):
        return self.server.review

    def respond(self, value, content_type='application/json', *, status=200, attachment=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(value)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                         "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        if attachment:
            self.send_header('Content-Disposition', f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(value)

    def error(self, status, message):
        self.respond(json_bytes({'error': message}), status=status)

    def valid_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

    def do_GET(self):
        if not self.valid_host():
            return self.error(403, 'Abre la dirección local que indica el terminal.')
        path = urlsplit(self.path).path
        if path in ('/', '/visor.css', '/visor.js'):
            name, content = {'/': ('index.html', 'text/html'), '/visor.css': ('visor.css', 'text/css'),
                             '/visor.js': ('visor.js', 'text/javascript')}[path]
            return self.respond((WEB / name).read_bytes(), f'{content}; charset=utf-8')
        if path == '/api/estado':
            return self.respond(json_bytes(self.review.state()))
        if path.startswith('/api/ficha/'):
            try:
                return self.respond(json_bytes(self.review.card(path.removeprefix('/api/ficha/'))))
            except ValueError as exc:
                return self.error(404, str(exc))
        if path.startswith('/api/sugerencias/'):
            try:
                return self.respond(json_bytes(self.review.suggestion(path.removeprefix('/api/sugerencias/'))))
            except ValueError as exc:
                return self.error(404, str(exc))
        if path.startswith('/pdf/'):
            _, _, item = path.split('/', 2)
            key, _, name = item.partition('/')
            name = unquote(name)
            card = self.review.dossier.by_id.get(key)
            if (card and name in self.review.pdfs
                    and any(clip.get('archivo_pdf') == name for clip in self.review.dossier.known_sources(card))):
                return self.respond(self.review.pdfs[name].read_bytes(), 'application/pdf')
        if path.startswith('/descargar/'):
            name = path.removeprefix('/descargar/')
            try:
                value, content = self.review.export(name)
                filename = name.replace('anotaciones.', f'{self.review.reviewer}.')
                return self.respond(value, content, attachment=filename)
            except ValueError as exc:
                return self.error(400, str(exc))
        return self.error(404, 'Ruta desconocida.')

    def do_POST(self):
        origin = f'http://127.0.0.1:{self.server.server_port}'
        if (not self.valid_host() or self.headers.get('Origin') != origin
                or not secrets.compare_digest(self.headers.get('X-Revision-Token', ''), self.review.token)):
            return self.error(403, 'Sesión inválida. Recarga el visor.')
        if self.path != '/api/guardar':
            return self.error(404, 'Ruta desconocida.')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_POST_BYTES or self.headers.get_content_type() != 'application/json':
                return self.error(400, 'Envío inválido.')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or not isinstance(data.get('id'), str):
                raise ValueError('Ficha inválida.')
            return self.respond(json_bytes(self.review.save(data)))
        except (ValueError, UnicodeError) as exc:
            return self.error(400, str(exc))


class ReviewServer(ThreadingHTTPServer):
    if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
        allow_reuse_address = False
        allow_reuse_port = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(review, port):
    with ReviewServer(('127.0.0.1', port), Handler) as server:
        server.review = review
        print(f'Abre http://127.0.0.1:{server.server_port}/ · {review.reviewer}', flush=True)
        print(f'Progreso local: {review.path}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def outside_repo(path):
    path = Path(path).resolve()
    if path.is_relative_to(ROOT):
        raise argparse.ArgumentTypeError('Coloca el progreso y las evidencias fuera del repositorio.')
    return path


def main():
    parser = argparse.ArgumentParser(description='Revisión humana documental local.')
    commands = parser.add_subparsers(dest='command', required=True)
    pairs = commands.add_parser('preparar-pares', help='Prepara el lote ciego de 40 salidas finales.')
    review = commands.add_parser('revisar', help='Abre una sesión individual de revisión.')
    individual = commands.add_parser('resultados', help='Exporta las métricas de una evaluación individual.')
    merge = commands.add_parser('consolidar', help='Compara las dos exportaciones completas.')
    security = commands.add_parser('seguridad', help='Lista el inventario documental separado de T19.')
    for entry in (pairs, review, individual, merge, security):
        entry.add_argument('--paquete', type=Path, required=True, help='Archivo ZIP de entrada.')
    for entry in (pairs, review, individual, merge):
        entry.add_argument('--salida', type=outside_repo, required=True)
    for entry, port in ((review, 8765), (merge, 8766)):
        entry.add_argument('--pdf-dir', type=Path, help='Carpeta privada con los PDF autorizados.')
        entry.add_argument('--port', type=int, default=port)
    review.add_argument('--autor', choices=('1', '2'), default='1')
    review.add_argument('--sugerencias', type=Path, help='Archivo separado de sugerencias del lote.')
    individual.add_argument('--anotaciones', type=Path, required=True)
    individual.add_argument('--clave', type=Path, required=True)
    merge.add_argument('--autor-1', type=Path, required=True)
    merge.add_argument('--autor-2', type=Path, required=True)
    merge.add_argument('--clave', type=Path, help='Clave reservada para la tabla antes/después.')
    args = parser.parse_args()
    try:
        if args.command == 'preparar-pares':
            share, key = prepare_pairs(args.paquete, args.salida)
            print(f'Paquete para los autores: {share}\nClave reservada: {key}')
        elif args.command == 'seguridad':
            print(json.dumps(security_inventory(args.paquete), ensure_ascii=False, indent=2))
        elif args.command == 'revisar':
            dossier = Dossier(args.paquete, args.autor)
            suggestions = load_suggestions(args.sugerencias, dossier) if args.sugerencias else None
            serve(Review(dossier, args.salida, f'autor_{args.autor}', args.pdf_dir,
                         suggestions=suggestions), args.port)
        elif args.command == 'resultados':
            dossier = Dossier(args.paquete)
            reports = export_individual(dossier, args.anotaciones, args.clave, args.salida)
            print('Informes de revisión individual')
            print(*reports, sep='\n')
        else:
            dossier = Dossier(args.paquete)
            annotations = (read_annotations(args.autor_1, dossier, 'autor_1'),
                           read_annotations(args.autor_2, dossier, 'autor_2'))
            groups = load_groups(args.clave, dossier) if args.clave else None
            serve(Review(dossier, args.salida, 'consenso', args.pdf_dir, annotations, groups), args.port)
    except (BadZipFile, KeyError, TypeError, ValueError, OSError) as exc:
        parser.exit(1, f'No se pudo abrir el expediente: {exc}\n')


if __name__ == '__main__':
    main()
