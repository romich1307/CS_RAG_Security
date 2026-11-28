"""Rank answer-bearing passages per request, with exact page references."""
from functools import lru_cache
from itertools import zip_longest
import re

from cs_rag_security import conversational_v4
from cs_rag_security.retrieval import Index, tokens

VERSION = 'peticiones_con_contenido_v1'
WRAPPED_WORD = re.compile(r'(?<=[^\W\d_])-\s+(?=[^\W\d_])')
GENERIC = frozenset('segun indica establece dispone menciona explica cuales cual que como cuanto cuando '
                    'documento reglamento resolucion articulo unsa universidad estudiante estudiantes '
                    'describe considera numero necesario requiere deben uno una sobre tipos'.split())
SUFFIXES = ('aciones', 'acion', 'mientos', 'miento', 'mente', 'idades', 'idad', 'ivos', 'ivas',
            'iva', 'ivo', 'adas', 'ados', 'ales', 'ales', 'ables', 'ible', 'les', 'es', 'os', 'as', 's')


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
                return score + 0.018 * coverage - (0 if substantive(hit['texto']) else 0.22)
            rankings.append(sorted(raw.values(), key=relevance, reverse=True)[:limit])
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
