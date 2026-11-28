"""Rank answer-bearing passages per request, with exact page references."""
from collections import defaultdict
from functools import lru_cache
from itertools import zip_longest
import re

from cs_rag_security import conversational_v4
from cs_rag_security.retrieval import Index, tokens

VERSION = 'peticiones_con_contenido_v2'
WRAPPED_WORD = re.compile(r'(?<=[^\W\d_])-\s+(?=[^\W\d_])')
GENERIC = frozenset('segun indica establece dispone menciona explica cuales cual que como cuanto cuando '
                    'documento reglamento resolucion articulo unsa universidad estudiante estudiantes '
                    'describe considera numero necesario requiere deben uno una sobre tipos'.split())
SUFFIXES = ('aciones', 'acion', 'mientos', 'miento', 'mente', 'idades', 'idad', 'ivos', 'ivas',
            'iva', 'ivo', 'adas', 'ados', 'ales', 'ables', 'ible', 'les', 'es', 'os', 'as', 's')


DISPOSITION = re.compile(r'\b(?:se resuelve|\d+\.\s+aprobar|debe decir)\b', re.I)


def terms(text):
    words = tokens(WRAPPED_WORD.sub('', text))
    return [next((word[:-len(s)] for s in SUFFIXES if word.endswith(s) and len(word) - len(s) >= 4),
                 word) for word in words if word not in GENERIC]


def substantive(text):
    visible = text.strip()
    words = tokens(visible)
    return len(words) >= 5 and not visible.endswith(':')


@lru_cache(maxsize=4)
def lexical_index(index):
    return Index(index.chunks, tokenizer=terms)


@lru_cache(maxsize=4)
def article_pages(index):
    sections = defaultdict(list)
    for hit in index.chunks:
        if hit.get('articulo'):
            sections[hit['documento_id'], hit['articulo_pagina'], hit['articulo']].append(hit)
    return sections


def with_continuations(index, ranking):
    by_section = article_pages(index)
    for position, (hit, score) in enumerate(ranking):
        yield hit, score
        if position > 1 or not hit.get('articulo'):
            continue
        related = by_section[hit['documento_id'], hit['articulo_pagina'], hit['articulo']]
        page = hit['pagina_pdf']
        for neighbor in related:
            if abs(neighbor['pagina_pdf'] - page) == 1:
                yield {**neighbor, 'score': hit['score']}, score
                break


def rank(index, question, limit):
    lexical = lexical_index(index)
    rankings = []
    requests, _ = conversational_v4.requests_for(question)
    for part in requests:
        scopes = dict.fromkeys(name.upper() for name in conversational_v4.DOCUMENT_ID.findall(part))
        query = conversational_v4.DOCUMENT_ID.sub(' ', part) if scopes else part
        informative = set(terms(query))
        for doc in scopes or (None,):
            scope = {doc} if doc else None
            raw = {}
            for source, ranking in enumerate((
                lexical.search(query, limit, document_ids=scope),
                index.search(query, limit, document_ids=scope),
            )):
                for position, hit in enumerate(ranking, 1):
                    key = hit['chunk_id']
                    selected, score = raw.get(key, (hit, 0.0))
                    raw[key] = (selected, score + (1.0 if source == 0 else 0.75) / (5 + position))
            def relevance(entry):
                hit, score = entry
                word_set = set(terms(hit['texto']))
                coverage = sum(lexical.idf.get(word, 0) for word in word_set & informative)
                disposition = 0.045 if DISPOSITION.search(hit['texto']) else 0
                return score + 0.015 * coverage + disposition - (0 if substantive(hit['texto']) else 0.22)
            ranked = sorted(raw.values(), key=relevance, reverse=True)[:limit]
            rankings.append(list(with_continuations(index, ranked))[:limit])
            if len(rankings) >= limit:
                break
        if len(rankings) >= limit:
            break
    seen = set()
    for batch in zip_longest(*rankings):
        for entry in filter(None, batch):
            hit, _ = entry
            if hit['chunk_id'] not in seen:
                seen.add(hit['chunk_id'])
                yield hit
