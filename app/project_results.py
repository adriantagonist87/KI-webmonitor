"""Project detail view derived from archived comparisons and their review state."""
from collections import Counter, defaultdict
from functools import lru_cache

import attention
import dke_standards
import github_releases
import obsidian_changelog
import reader_summary
import store
import vds_category


RESULT_LABELS = {
    'changed': 'Änderungen erkannt', 'quiet': 'Keine Änderungen erkannt',
    'baseline': 'Ausgangsstand erfasst', 'uncertain': 'Änderung noch unklar',
    'unverified': 'Kein eindeutiges Vergleichsergebnis',
    'partial': 'Prüfung unvollständig', 'failed': 'Prüfung fehlgeschlagen',
    'cancelled': 'Nicht ausgeführt', 'running': 'Prüfung läuft', 'queued': 'Prüfung ausstehend',
}


@lru_cache(maxsize=2048)
def _archive_result(path, fingerprint, irrelevant_urls):
    # Cache only the verdict. Replacing an archive or reassessing its changes invalidates the key.
    try:
        evidence = store.read_json(path)
        if reader_summary.complete_comparison(evidence, irrelevant_urls):
            return 'quiet'
        if (evidence.get('prior_successful_runs') == 0 and (evidence.get('agent') or {}).get('complete')
                and evidence.get('observations') and not reader_summary.coverage_note(evidence)):
            return 'baseline'
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        pass
    return 'unverified'


def _index_results(connection, pid):
    # Dedicated controllers use a typed page index and compare only earlier successful
    # captures of the same URL and type. Walk the compact index headers once per project.
    prefixes = (vds_category.INDEX, github_releases.INDEX, obsidian_changelog.INDEX, dke_standards.INDEX)
    headers = connection.execute("""SELECT s.run_id,s.url,substr(s.text,1,instr(substr(s.text,1,?),':')) AS prefix,
        CASE WHEN substr(s.text,1,?)=? AND json_valid(substr(s.text,?))
             THEN json_extract(substr(s.text,?), '$.source_scope') END AS source_scope
        FROM snapshots s JOIN runs r ON r.id=s.run_id
        WHERE s.project_id=? AND s.kind='page' AND r.status='success' AND prefix IN (?,?,?,?)
        ORDER BY s.captured,s.rowid""", (max(map(len,prefixes)), len(github_releases.INDEX), github_releases.INDEX,
                                         len(github_releases.INDEX)+1, len(github_releases.INDEX)+1, pid, *prefixes))
    # New declarative readers namespace incompatible configurations by a fixed-length digest.
    scoped = ('atom-v1:', 'catalog-table-v1:', 'edition-tables-v1:')
    extra = connection.execute("""SELECT s.run_id,s.url,substr(s.text,1,instr(s.text,':')+65) AS prefix,
        '' AS source_scope FROM snapshots s JOIN runs r ON r.id=s.run_id
        WHERE s.project_id=? AND s.kind='page' AND r.status='success'
        AND substr(s.text,1,instr(s.text,':')) IN (?,?,?) ORDER BY s.captured,s.rowid""",(pid,*scoped))
    previous = {}
    results = {}
    from itertools import chain
    for row in chain(headers, extra):
        key = (row['url'],row['prefix'],row['source_scope'] or '')
        rid = row['run_id']
        if previous.get(key) != rid:
            results[rid] = 'quiet' if key in previous else 'baseline'
            previous[key] = rid
    return results


def project_history(connection, pid):
    runs = [dict(row) for row in connection.execute("""SELECT id,status,started,finished,
        COALESCE(error,'')<>'' AS has_error FROM runs WHERE project_id=?
        ORDER BY julianday(COALESCE(finished,started)) DESC,rowid DESC""",(pid,))]
    latest = next((r for r in runs if r['finished'] and r['status'] in ('success','partial','failed')), None)
    if latest:
        latest.update(connection.execute('SELECT summary,error FROM runs WHERE id=?',(latest['id'],)).fetchone())
    changes = defaultdict(list)
    for row in connection.execute(f"""SELECT run_id,url,kind,previous_id,
        json_extract(evidence,'$.ai_assessment.relevance') AS relevance,
        json_extract(evidence,'$.page_assessment.relevance') AS page_relevance
        FROM {dke_standards.VISIBLE_CHANGES} WHERE project_id=?""",(pid,)):
        changes[row['run_id']].append(row)

    indexes = None
    for run in runs:
        rid, status = run['id'], run['status']
        found = changes[rid]
        important = sum(attention.kind_priority(c['kind'],c['relevance']) == 'attention' for c in found
                        if c['previous_id'] is not None or c['kind'] not in ('Neue Seite','Neues Dokument'))
        result = status
        if status in ('success','partial') and run['finished'] and important:
            result = 'changed'
        elif status == 'success':
            if not run['finished'] or run['has_error']:
                result = 'unverified'
            elif any(c['relevance'] == 'uncertain' or c['page_relevance'] == 'uncertain' for c in found):
                result = 'uncertain'
            elif any(c['relevance'] != 'irrelevant' or c['page_relevance'] == 'relevant' for c in found):
                result = 'unverified'
            else:
                path = store.DATA/'artifacts'/rid/'evidence.json'
                try:
                    stat = path.stat()
                except FileNotFoundError:
                    if indexes is None:
                        indexes = _index_results(connection,pid)
                    result = indexes.get(rid,'unverified')
                except OSError:
                    result = 'unverified'
                else:
                    result = _archive_result(path,(stat.st_ino,stat.st_mtime_ns,stat.st_size),
                                             frozenset(c['url'] for c in found))
        run.update(result=result, history_result=RESULT_LABELS.get(result,'Prüfung nicht abgeschlossen'),
                   finding_count=important if result=='changed' else 0)
    return runs, latest


def follow_up(runs):
    """Describe completed checks after the most recent finding, including acknowledged ones."""
    counts = Counter()
    for run in runs:
        if not run['finished'] or run['status'] not in ('success','partial','failed'):
            continue
        if run['result'] == 'changed':
            break
        counts[run['result']] += 1
    else:
        return None, ''
    labels = (
        ('quiet','Prüfung ohne weitere Änderungen','Prüfungen ohne weitere Änderungen'),
        ('partial','unvollständige Prüfung','unvollständige Prüfungen'),
        ('failed','fehlgeschlagene Prüfung','fehlgeschlagene Prüfungen'),
        ('baseline','Ersterfassung','Ersterfassungen'),
        ('uncertain','Prüfung mit ungeklärter Änderung','Prüfungen mit ungeklärter Änderung'),
        ('unverified','Prüfung ohne eindeutiges Vergleichsergebnis','Prüfungen ohne eindeutiges Vergleichsergebnis'),
    )
    parts = [f"{counts[key]} {singular if counts[key]==1 else plural}"
             for key,singular,plural in labels if counts[key]]
    if not parts:
        return run, ''
    if len(parts) > 1:
        parts[-2:] = [' und '.join(parts[-2:])]
    return run, 'Danach gab es ' + ', '.join(parts) + '.'


def group_findings(findings, latest, format_time):
    groups = {}
    for entry in findings:
        rid = entry['run_id']
        if rid not in groups:
            current = bool(latest and rid == latest['id'])
            when = format_time(entry['time'])
            groups[rid] = {'id':rid, 'time':entry['time'], 'current':current, 'entries':[],
                           'title':('Aus dieser Prüfung' if current else 'Aus früherer Prüfung') + ' · ' + when}
        groups[rid]['entries'].append(entry)
    count = len(findings)
    if not count:
        return groups,''
    label = f"{count} {'Meldung' if count==1 else 'Meldungen'}"
    if len(groups)==1:
        group = next(iter(groups.values()))
        label += (' aus dieser Prüfung' if group['current'] else ' vom ' + format_time(group['time'],'%d.%m.%Y'))
    return groups,label + ' noch zu bestätigen'
