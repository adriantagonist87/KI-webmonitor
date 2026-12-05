"""Lay out weekly report details without changing the saved evidence or their order."""
import re

SEP = ' · '
CATALOG_ACTIONS = {'Neu im Katalog', 'Katalogeintrag geändert', 'Aus dem Katalog entfernt'}
DOCUMENT_ACTIONS = {'Neue Dateifassung', 'Neues Dokument', 'Neu verlinkt', 'Nicht mehr verlinkt'}
CITATION = re.compile(r'^\s*(?:DIN|VDE|IEC|EN)\b')
REFERENCES = re.compile(r' \((?:CISPR|IEC)[ /]|; (?:Deutsche|Englische) (?:Fassung|Übernahme)')
PAGE_NOTE = re.compile(r' (\((?:(?:Vorfassung )?S\. \d+(?:, )?)+\))$')


def item_parts(line, titles):
    """Return title, designation and explanation for the monitor's detail formats."""
    for title in titles:
        if line.startswith(title + SEP):
            return title, '', line[len(title + SEP):]
    first, separator, rest = line.partition(SEP)
    if first in DOCUMENT_ACTIONS and rest:
        title, _, date = rest.partition(SEP + 'PDF-Erstellungsdatum ')
        note = first + (SEP + 'PDF-Erstellungsdatum ' + date if date else '')
        return title, '', note
    if first in ('Norm', 'Vornorm') and rest:
        number, _, title = rest.partition(SEP)
        if title:
            ref = REFERENCES.search(title)
            if ref:
                return title[:ref.start()], number, title[ref.start():].strip(' ;')
            return title, number, ''
    if rest.startswith('VdS ') and ' „' in rest and rest.endswith('“'):
        number, _, title = rest[:-1].partition(' „')
        return title, number, first
    fields = line.split(SEP)
    if fields[0] in CATALOG_ACTIONS or fields[-1] in CATALOG_ACTIONS:
        action = fields.pop(0) if fields[0] in CATALOG_ACTIONS else fields.pop()
        if fields:
            name = fields.pop(0)
            if fields and CITATION.match(name) and not re.match(r'^(?:(?:VDE )?(?:Norm|Vornorm|Entwurf|Anwendungsregel) \(|Ausgabe |bisher „)', fields[0]):
                return fields.pop(0), name, SEP.join([action, *fields])
            return name, '', SEP.join([action, *fields])
    if separator and first and rest:
        return first, '', rest
    # Some single findings have a named subject followed by prose.
    subject, separator, body = line.partition(': ')
    if separator and subject and body and len(subject) <= 100:
        return subject, '', body
    return line, '', ''


def sections(project):
    parts = project.get('publication_sections') or {'': project['details'] or [project['message']]}
    articles = project['message'] in ('Neuer Artikel', 'Neue Artikel')
    titles = sorted(project.get('document_titles', ()), key=len, reverse=True)
    sections = []
    for heading, lines in parts.items():
        by_title = {}
        for line in lines:
            if not line:
                continue
            title, number, note = (line, '', '') if articles else item_parts(line, titles)
            entry = by_title.setdefault((title, number), {'title': title, 'number': number, 'notes': []})
            if note:
                refs = PAGE_NOTE.search(note)
                entry['notes'].append({'text': note[:refs.start()] if refs else note,
                                       'pages': refs[1] if refs else ''})
        if by_title:
            sections.append({'heading': heading, 'entries': list(by_title.values())})
    return sections
