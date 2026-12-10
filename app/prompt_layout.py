"""Small, non-executable Markdown report templates held in project prompts."""
import re

import prompt_source

TOKEN = re.compile(r'{{([#^/]?)([a-z][a-z0-9_]*)}}')
SPECIAL = re.compile(r'([\\`*_{}\[\]<>])')


def parse(task):
    spec = prompt_source.block(task, 'berichtsvorlage')
    if spec is None:
        return None
    if set(spec) != {'markdown'} or not isinstance(spec['markdown'], str) or not 1 <= len(spec['markdown']) <= 6000:
        raise ValueError('Die Berichtsvorlage benötigt ein Markdown-Textfeld.')
    template = spec['markdown']
    root = []
    stack = [('', root)]
    last = 0
    for m in TOKEN.finditer(template):
        text = template[last:m.start()]
        if '{{' in text or '}}' in text:
            raise ValueError('Ungültiger Platzhalter in der Berichtsvorlage.')
        stack[-1][1].append(text)
        marker, key = m.groups()
        if marker in ('#', '^'):
            if len(stack) >= 6:
                raise ValueError('Zu viele verschachtelte Berichtsabschnitte.')
            children = []
            stack[-1][1].append((marker, key, children))
            stack.append((key, children))
        elif marker == '/':
            if len(stack) == 1 or stack[-1][0] != key:
                raise ValueError('Berichtsabschnitt nicht korrekt geschlossen.')
            stack.pop()
        else:
            stack[-1][1].append(('', key, None))
        last = m.end()
    tail = template[last:]
    if len(stack) != 1 or '{{' in tail or '}}' in tail:
        raise ValueError('Unvollständige Berichtsvorlage.')
    root.append(tail)
    return root


def render(nodes, context):
    parts = []
    size = 0
    def write(value):
        nonlocal size
        size += len(value)
        if size > 200000 or len(parts) > 40000:
            raise ValueError('Die Berichtsvorlage überschreitet das Ausgabelimit.')
        parts.append(value)

    def visit(items, data):
        for item in items:
            if isinstance(item, str):
                write(item)
                continue
            marker, key, children = item
            if key not in data:
                raise ValueError(f'Unbekanntes Berichtsfeld {key}.')
            value = data[key]
            if marker == '^':
                if not value:
                    visit(children, data)
            elif marker == '#':
                if isinstance(value, list):
                    for row in value:
                        visit(children, {**data, **row})
                elif value:
                    visit(children, data)
            elif isinstance(value, (str, int)):
                # Link destinations come from the verified source reader. No markup supplied by a source is trusted.
                text = str(value)
                if key == 'url':
                    text = text.replace('(', '%28').replace(')', '%29')
                else:
                    text = SPECIAL.sub(r'\\\1', text)
                write(text)
            else:
                raise ValueError(f'{key} ist kein einzelnes Berichtsfeld.')
    visit(nodes, context)
    result = ''.join(parts).strip()
    if not result:
        raise ValueError('Die Berichtsvorlage hat keine Ausgabe für diesen Vergleich.')
    return result
