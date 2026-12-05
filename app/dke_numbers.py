"""Classify DKE publications by their VDE designation in the Schriftstück field."""
import re
import unicodedata


SERIES = ('00', '01', '02', '06', '08')
DESIGNATION = re.compile(r'\bVDE\s*(?:(V)\s*)?(' + '|'.join(SERIES) + r')[0-9]{2}(?!\w)', re.I)
DRAFT = re.compile(r'\b(?:E[\s-]+(?:DIN|VDE)|(?:Norm[- ]?)?Entwurf|Draft)\b', re.I)


def selected_type(number, document_type=None):
    if not isinstance(number, str) or (document_type is not None and not isinstance(document_type, str)):
        return None
    number = unicodedata.normalize('NFKC', number)
    if DRAFT.search(number) or DRAFT.search(document_type or ''):
        return None
    designation = DESIGNATION.search(number)
    if designation:
        return 'Vornorm' if designation[1] or document_type == 'Vornorm' else 'Norm'
    return None


def selected_type_for_record(publication):
    if isinstance(publication, dict):
        return selected_type(publication.get('number'), publication.get('document_type'))
    return None


def sections(publications_and_items):
    groups = {'Neue gültige Normen': [], 'Neue gültige Vornormen': []}
    for publication, item in publications_and_items:
        kind = selected_type_for_record(publication)
        if kind:
            groups['Neue gültige Vornormen' if kind == 'Vornorm' else 'Neue gültige Normen'].append(item)
    return groups
