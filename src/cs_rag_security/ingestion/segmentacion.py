import re

VERSION = 'articulos_pagina_v3'
ARTICLE = re.compile(r'^\s*((?:art[íi]culo|art\.)\s+\d+[a-z]?(?:[.°º\-–:]\s*)*)', re.I)
DISPOSITION = re.compile(
    r'^\s*(SE (?:RESUELVE|ACUERDA)\s*:|(?:PRIMERA|SEGUNDA|TERCERA|CUARTA|QUINTA|SEXTA|'
    r'S[ÉE]PTIMA|OCTAVA|NOVENA|D[ÉE]CIMA)(?:\s*[-.:–]+)|\d{1,2}\.\s+'
    r'(?:APROBAR|AUTORIZAR|MODIFICAR|DEROGAR|ENCARGAR)\b)', re.I,
)
RUNNING_HEADER = re.compile(r'^\s*(?:SECRETAR[ÍI]A(?:\s+GENERAL)?|GENERAL)\s*$')

FOOTER = re.compile(r'^\s*(?:_{8,}\s*$|Santa Catalina\s+117\s*,.*(?:Tel[eé]fono|E-mail))', re.I)


def normative_chunks(pages, size=145, overlap=22):
    """Group neighboring paragraphs within an article without mixing source pages."""
    if size <= overlap or overlap < 0:
        raise ValueError('Tamaño/solapamiento inválidos')
    active_article = {}
    last_page = {}
    result = []
    for page in sorted(pages, key=lambda p: (p['documento_id'], p['pagina_pdf'])):
        doc, number = page['documento_id'], page['pagina_pdf']
        if last_page.get(doc) != number - 1:
            active_article.pop(doc, None)
        last_page[doc] = number
        article = active_article.get(doc)
        groups = []
        for block in re.split(r'\n[ \t]*\n+', page['texto']):
            lines = [line for line in block.splitlines() if not RUNNING_HEADER.fullmatch(line)
                     and not FOOTER.match(line)]
            for line in lines:
                marker = ARTICLE.match(line) or DISPOSITION.match(line)
                if marker:
                    article = (marker.group(1).strip(), number)
                if not line.strip():
                    continue
                if not groups or groups[-1][0] != article:
                    groups.append((article, []))
                groups[-1][1].extend(line.split())
        for block, (section, words) in enumerate(groups):
            for start in range(0, len(words), size - overlap):
                text = ' '.join(words[start:start + size])
                row = {**page, 'texto': text,
                       'chunk_id': f'{doc}:{number}:{VERSION}:{block}:{start}'}
                if section:
                    row.update(articulo=section[0], articulo_pagina=section[1])
                result.append(row)
                if start + size >= len(words):
                    break
        active_article[doc] = article
    return result
