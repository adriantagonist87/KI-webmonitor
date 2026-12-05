"""Persistent review state for technically proven source changes."""
from dke_standards import VISIBLE_CHANGES
import json
import re
from collections import Counter
from store import rows, db

CONTENT_KINDS = {'Inhalt geändert', 'Links geändert', 'Neues Dokument', 'Neue Seite', 'Datei geändert', 'Neue stabile Version', 'Neue Normausgabe', 'Neue Vornorm',
                 'Scantext geändert (OCR)', 'Textabweichung (OCR-Vorversion)',
                 'Dateifassung geändert (Textvergleich eingeschränkt)'}


def priority(kind, evidence=None):
    assessment = evidence.get('ai_assessment') if isinstance(evidence, dict) else None
    return kind_priority(kind, assessment.get('relevance') if isinstance(assessment, dict) else None)


def kind_priority(kind, relevance):
    kinds = set(kind.split('; '))
    if relevance in ('irrelevant', 'uncertain'):
        return 'notice'
    if CONTENT_KINDS.intersection(kinds):
        return 'attention'
    # This existing archive kind proves changed original bytes with unchanged
    # extracted text. Relevance alone must never promote visual/unknown hints.
    if 'Datei technisch geändert' in kinds and relevance == 'relevant':
        return 'attention'
    return 'notice'


def number_changed(evidence):
    diff = evidence.get('text_diff', '')
    before, after = [], []
    for line in diff.splitlines():
        if line.startswith('---') or line.startswith('+++'):
            continue
        if line.startswith('-'):
            before.extend(re.findall(r'\d+(?:[.,/-]\d+)*', line[1:]))
        elif line.startswith('+'):
            after.extend(re.findall(r'\d+(?:[.,/-]\d+)*', line[1:]))
    return Counter(before) != Counter(after)


PENDING_FROM = f'''FROM {VISIBLE_CHANGES} c
        JOIN runs r ON r.id=c.run_id
        LEFT JOIN change_reviews v ON v.change_id=c.id
        WHERE r.status IN ('success','partial')
        AND r.finished IS NOT NULL AND v.change_id IS NULL
        AND COALESCE(json_extract(c.evidence,'$.ai_assessment.relevance'),'uncertain')<>'irrelevant'
        AND NOT (c.previous_id IS NULL AND c.kind IN ('Neue Seite','Neues Dokument'))'''


def pending(project_id, connection=None):
    if connection is None:
        with db() as connection:
            return pending(project_id, connection)
    changes = [dict(row) for row in connection.execute(f'''SELECT c.*,r.finished,r.summary AS run_summary {PENDING_FROM}
        AND c.project_id=? ORDER BY r.finished DESC,c.detected DESC,c.id''', (project_id,))]
    for c in changes:
        c['evidence'] = json.loads(c['evidence'])
        c['priority'] = priority(c['kind'], c['evidence'])
        c['number_changed'] = number_changed(c['evidence'])
    return changes


EMPTY_REVIEW = {'attention_count': 0, 'notice_count': 0, 'review_through': ''}


def dashboard_reviews():
    states = {}
    for row in rows(f'''SELECT c.project_id, c.kind, r.finished,
            json_extract(c.evidence,'$.ai_assessment.relevance') AS relevance {PENDING_FROM}'''):
        pid = row['project_id']
        if pid not in states:
            states[pid] = EMPTY_REVIEW.copy()
        state = states[pid]
        state[kind_priority(row['kind'], row['relevance']) + '_count'] += 1
        state['review_through'] = max(state['review_through'], row['finished'])
    return states


def summary(project_id, connection=None):
    changes = pending(project_id, connection)
    important = [c for c in changes if c['priority'] == 'attention']
    return {'pending_changes': changes, 'attention_count': len(important),
            'notice_count': len(changes)-len(important),
            'change_run_id': (important or changes)[0]['run_id'] if changes else None,
            'review_through': max((c['finished'] for c in changes), default='')}


def latest_relevant_change(project_id):
    with db() as c:
        changes = c.execute(f'''SELECT c.kind,c.evidence,c.detected FROM {VISIBLE_CHANGES} c
            JOIN runs r ON r.id=c.run_id
            WHERE c.project_id=? AND r.status IN ('success','partial') AND r.finished IS NOT NULL
            AND COALESCE(json_extract(c.evidence,'$.ai_assessment.relevance'),'uncertain')<>'irrelevant'
            AND NOT (c.previous_id IS NULL AND c.kind IN ('Neue Seite','Neues Dokument'))
            ORDER BY julianday(c.detected) DESC,c.id DESC''', (project_id,))
        for change in changes:
            if priority(change['kind'], json.loads(change['evidence'])) == 'attention':
                return change['detected']


def acknowledge(project_id, through, reviewed_at, scope=None):
    if scope is None:
        return acknowledge_many([(project_id, through)], reviewed_at)
    if scope not in ('attention','notice'):
        raise ValueError('Unbekannte Meldungsauswahl')
    with db() as connection:
        connection.execute('BEGIN IMMEDIATE')
        pending_rows = connection.execute(f"""SELECT c.id,c.kind,
            json_extract(c.evidence,'$.ai_assessment.relevance') AS relevance {PENDING_FROM}
            AND c.project_id=? AND r.finished<=?""", (project_id,through)).fetchall()
        connection.executemany('INSERT OR IGNORE INTO change_reviews(change_id,reviewed_at) VALUES(?,?)',
                               ((row['id'],reviewed_at) for row in pending_rows
                                if kind_priority(row['kind'],row['relevance']) == scope))


def acknowledge_many(cutoffs, reviewed_at):
    # One transaction, bounded by the last displayed result for each project.
    with db() as c:
        c.executemany(f'''INSERT OR IGNORE INTO change_reviews(change_id,reviewed_at)
            SELECT ch.id,? FROM {VISIBLE_CHANGES} ch JOIN runs r ON r.id=ch.run_id
            WHERE ch.project_id=? AND r.status IN ('success','partial')
            AND r.finished IS NOT NULL AND r.finished<=?''',
                      ((reviewed_at, pid, through) for pid, through in cutoffs))
