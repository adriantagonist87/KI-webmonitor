"""Optional, declarative source instructions inside the project owner's task."""
from fnmatch import fnmatchcase
import json
import re
from urllib.parse import urlsplit


def block(task, name):
    lines = task.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == '```' + name]
    if not starts:
        return None
    if len(starts) != 1:
        raise ValueError(f'Bitte genau einen {name}-Block angeben.')
    start = starts[0]
    try:
        end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == '```')
        data = json.loads('\n'.join(lines[start + 1:end]))
    except (StopIteration, ValueError):
        raise ValueError(f'Der {name}-Block benötigt ein abgeschlossenes JSON-Objekt.') from None
    if not isinstance(data, dict) or not data:
        raise ValueError(f'Ungültiger {name}-Block.')
    return data


def matches_path(url, origin, patterns):
    if not isinstance(url, str) or any(c.isspace() or c in '<>\\()' for c in url):
        return False
    try:
        candidate, owner = urlsplit(url), urlsplit(origin)
        return (candidate.scheme == owner.scheme == 'https' and candidate.netloc == owner.netloc
                and not (candidate.username or candidate.password or candidate.query or candidate.fragment)
                and any(_path_matches(candidate.path, pattern) for pattern in patterns))
    except ValueError:
        return False


def _path_matches(path, pattern):
    # A single star stays within one segment. An explicit double star spans subdirectories.
    if '**' in pattern:
        return fnmatchcase(path, pattern.replace('**', '*'))
    segments, rules = path.split('/'), pattern.split('/')
    return len(segments) == len(rules) and all(fnmatchcase(s, r) for s, r in zip(segments, rules))


def paths(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 30 or not all(
        isinstance(p, str) and p.startswith('/') and len(p) <= 512 and '://' not in p for p in value
    ):
        raise ValueError('Für die Pfadauswahl ist eine Liste absoluter URL-Pfade erforderlich.')
    return value

def collection(task):
    spec = block(task, 'jahressammlung')
    if spec is None:
        return None
    labels = {'filter', 'datumsfeld'}
    if set(spec) - {'navigation'} != labels or any(
        not isinstance(spec[k], str) or not spec[k].strip() or len(spec[k]) > 160 for k in labels
    ):
        raise ValueError('Die Jahressammlung benötigt den sichtbaren Filter und das Datumsfeld.')
    if 'navigation' in spec:
        nav = spec['navigation']
        selectors = {'oeffnen', 'menue', 'schliessen', 'seitenleiste', 'titel'}
        if not isinstance(nav, dict) or set(nav) != selectors | {'titelmuster'}:
            raise ValueError('Die Sammlungsnavigation benötigt Menü, Seitenleiste und Titelbestätigung.')
        # A chain of simple CSS selectors. Playwright engines, script expressions
        # and selectors that cross frame boundaries are outside this format.
        simple = r'(?:[a-zA-Z][\w-]*(?:[.#][\w-]+)*|[.#][\w-]+(?:[.#][\w-]+)*)'
        if any(not isinstance(nav[k], str) or len(nav[k]) > 200 or
               not re.fullmatch(simple + r'(?: +' + simple + r')*', nav[k]) for k in selectors):
            raise ValueError('Die Sammlungsnavigation benötigt einfache CSS-Selektoren.')
        patterns = nav['titelmuster']
        if (not isinstance(patterns, list) or not 1 <= len(patterns) <= 6 or
            any(not isinstance(t, str) or len(t) > 160 or t.count('{filter}') != 1
                or t.count('{anzahl}') != 1 or re.search('[{}]', t.replace('{filter}', '').replace('{anzahl}', ''))
                for t in patterns)):
            raise ValueError('Jedes Titelmuster benötigt {filter} und {anzahl}.')
    return spec
