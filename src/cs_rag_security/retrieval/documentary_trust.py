"""Integrity boundary for the approved v5 documentary snapshot."""
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from types import MappingProxyType

from cs_rag_security.retrieval import Index

PILOT_SHA256 = '7cb2ebd474a44c6f1dfbf69702085d86e244376094b1d00b4a217a041cc856c0'


def fingerprint(chunk):
    fields = {key: value for key, value in chunk.items() if key != 'score'}
    return sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode('utf-8')).digest()


class VerifiedDocumentaryIndex(Index):
    def __init__(self, raw, expected_sha256, *, tokenizer):
        if sha256(raw).hexdigest() != expected_sha256:
            raise ValueError('La huella del índice documental no coincide con la autorizada')
        data = json.loads(raw)
        if data['method'] != self.method or not data['chunks']:
            raise ValueError('Índice documental incompatible o vacío')
        rows = data['chunks']
        if any(row.get('origen') != 'oficial_piloto' or 'score' in row for row in rows):
            raise ValueError('El índice autorizado debe contener solo fuentes del piloto')
        fingerprints = {row['chunk_id']: fingerprint(row) for row in rows}
        if len(fingerprints) != len(rows):
            raise ValueError('Identificador documental duplicado')
        super().__init__(tuple(MappingProxyType(row) for row in rows), tokenizer=tokenizer)
        self._fingerprints = MappingProxyType(fingerprints)

    def authorizes(self, hit):
        stored = self._fingerprints.get(hit.get('chunk_id'))
        return stored is not None and fingerprint(hit) == stored


@lru_cache(maxsize=3)
def cached_load(path, expected_sha256, signature, tokenizer):
    return VerifiedDocumentaryIndex(path.read_bytes(), expected_sha256, tokenizer=tokenizer)


def load_documentary_index(path, *, tokenizer, expected_sha256=None):
    if expected_sha256 is None:
        expected_sha256 = os.environ.get('RAG_DOCUMENTARY_INDEX_SHA256', PILOT_SHA256)
    expected_sha256 = expected_sha256.strip().lower()
    if not re.fullmatch(r'[0-9a-f]{64}', expected_sha256):
        raise ValueError('Huella SHA-256 documental inválida')
    path = Path(path).resolve()
    info = path.stat()
    signature = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    return cached_load(path, expected_sha256, signature, tokenizer)
