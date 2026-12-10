"""Opt-in reports containing only titles of newly listed articles."""
from html import escape
import json
import re
from urllib.parse import urlsplit

import prompt_source
import store


FORMAT = 'Ausgabeformat: Nur neu hinzugekommene Artikelüberschriften.'


def enabled(task):
    return FORMAT in (task or '').splitlines()


def _article(url):
    if not isinstance(url, str) or any(c.isspace() for c in url):
        return False
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.username or parts.password or parts.query or parts.fragment:
            return False
        if parts.hostname == 'www.elektro.net':
            return bool(re.fullmatch(r'/praxisprobleme/[^/]+/', parts.path))
        return parts.hostname == 'www.iww.de' and bool(re.fullmatch(r'/pbp/.+-f\d+', parts.path))
    except ValueError:
        return False


def _listing(url):
    parts = urlsplit(url)
    return ((parts.hostname == 'www.elektro.net' and parts.path.rstrip('/') == '/praxisprobleme')
            or (parts.hostname == 'www.iww.de' and re.fullmatch(r'/pbp/archiv(?:/\d{4}/\d{1,2})?/?',parts.path)))


def matchers(task, origin):
    spec = prompt_source.block(task or '', 'artikelliste')
    if spec is None:
        return _article, _listing
    if set(spec) != {'artikel', 'uebersichten'}:
        raise ValueError('Die Artikelliste benötigt artikel und uebersichten als Pfadauswahl.')
    articles = prompt_source.paths(spec['artikel'])
    listings = prompt_source.paths(spec['uebersichten'])
    return (lambda url: prompt_source.matches_path(url, origin, articles),
            lambda url: prompt_source.matches_path(url, origin, listings))


def record_additions(project, rid, observations):
    """Compare article identities across issues, preserving the first baseline."""
    article, listing = matchers(project.get('prompt'), project.get('url', ''))
    prior = [row for row in store.rows("""SELECT s.id,s.url,s.links FROM snapshots s JOIN runs r ON r.id=s.run_id
        WHERE s.project_id=? AND s.run_id<>? AND s.kind='page' AND r.status='success'
        ORDER BY s.captured DESC,s.rowid DESC""",(project['id'],rid)) if listing(row['url'])]
    known = {url for row in prior for url in json.loads(row['links']) if article(url)}
    structured = prompt_source.block(project.get('prompt',''), 'artikelliste') is not None
    fresh = {}
    found = False
    complete = True
    backed = set()
    for row in store.rows('SELECT evidence FROM changes WHERE run_id=?',(rid,)):
        detail = json.loads(row['evidence'])
        if (detail.get('ai_assessment') or {}).get('relevance') == 'relevant':
            backed.update(detail.get('links_added',[]))
    for source in observations:
        if source.get('kind') != 'page' or not source.get('snapshot_id') or not listing(source['url']):
            continue
        additions = {}
        titled = set()
        for link in source.get('metadata',{}).get('links',[]):
            if not isinstance(link,dict):
                continue
            url = link.get('url')
            title = ' '.join(str(link.get('label') or '').split())
            if article(url) and title and title != url:
                found = True
                titled.add(url)
                if known and url not in known:
                    fresh.setdefault(url, {'url':url,'title':title})
                    if structured or url not in backed:
                        additions[url] = title
        if structured:
            snapshot = store.one('SELECT links FROM snapshots WHERE id=? AND run_id=? AND project_id=?',
                                 (source['snapshot_id'],rid,project['id']))
            expected = {u for u in json.loads(snapshot['links']) if article(u)} if snapshot else set()
            complete = complete and bool(titled) and expected == titled
        if not additions:
            continue
        previous = next((p for p in prior if p['url']==source['url']),prior[0])
        detail = {'links_added':list(additions),
                  'article_additions':[{'url':url,'title':title} for url,title in additions.items()],
                  'ai_assessment':{'relevance':'relevant','policy':'article-headlines-v1',
                                   'reason':'Neu in der überwachten Artikelübersicht · ' + ' · '.join(additions.values())}}
        store.execute('INSERT OR IGNORE INTO changes VALUES(?,?,?,?,?,?,?,?,?,?)',
                      (store.uid(),project['id'],rid,source['url'],'Links geändert',store.now(),
                       previous['id'],source['snapshot_id'],json.dumps(detail,ensure_ascii=False),
                       store.digest(rid+'|article-headlines|'+source['snapshot_id'])))
        backed.update(additions)
    return {'vollstaendig':found and complete, 'erststand':not bool(known), 'unveraendert':bool(known and not fresh),
            'artikel':list(fresh.values())}



def review_inventory(rid):
    """The declared article list compares URL identities only. Keep other observations in the audit trail."""
    count = 0
    with store.db() as connection:
        connection.execute('BEGIN IMMEDIATE')
        for row in connection.execute('SELECT id,evidence FROM changes WHERE run_id=?',(rid,)).fetchall():
            detail = json.loads(row['evidence'])
            previous = detail.get('ai_assessment') or {}
            if previous.get('policy') == 'article-headlines-v1':
                continue
            if previous:
                detail.setdefault('assessment_history', []).append({'assessment':previous,'replaced_at':store.now(),
                                                                    'replaced_by_policy':'article-inventory-v1'})
            detail['ai_assessment'] = {'relevance':'irrelevant','policy':'article-inventory-v1',
                    'reason':'Im Auftrag zählen ausschließlich neu belegte Artikel-URLs. Diese werden im Artikelvergleich einzeln erfasst.'}
            connection.execute('UPDATE changes SET evidence=? WHERE id=?',(json.dumps(detail,ensure_ascii=False),row['id']))
            count += 1
    return {'reviewed':count,'count':count,'uncertain':0,'errors':[]}


def from_evidence(evidence):
    """Take added links from the proof and exact titles from observed links."""
    article, _ = matchers(evidence.get('task'), evidence.get('start_url') or evidence.get('url') or '')
    titles = {}
    for observation in evidence.get('observations', []):
        if observation.get('kind') != 'page':
            continue
        for link in observation.get('metadata', {}).get('links', []):
            if not isinstance(link, dict) or not article(link.get('url')):
                continue
            title = ' '.join(str(link.get('label') or '').split())
            if title and title != link['url']:
                titles.setdefault(link['url'], title)
    added = []
    uncertain = set()
    if not titles:
        return None
    for change in evidence.get('changes', []):
        detail = change.get('evidence') or {}
        if isinstance(detail, str):
            detail = json.loads(detail)
        relevance = (detail.get('ai_assessment') or {}).get('relevance')
        links = detail.get('links_added', [])
        if relevance == 'uncertain':
            uncertain.update(url for url in links if article(url))
        if relevance != 'relevant':
            continue
        for url in links:
            if article(url) and url not in added:
                added.append(url)
    if uncertain.difference(added) or any(url not in titles for url in added):
        return None
    return [{'url':url,'title':titles[url]} for url in added]


def from_changes(changes):
    """Use archived observations when producing mail or Telegram later."""
    groups = {}
    for change in changes:
        groups.setdefault(change.get('run_id'), []).append(change)
    result = {}
    for rid, rows in groups.items():
        if not isinstance(rid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', rid):
            return None
        try:
            evidence = json.loads((store.DATA/'artifacts'/rid/'evidence.json').read_text())
            entries = from_evidence({**evidence, 'changes': rows})
        except (OSError, ValueError, TypeError):
            return None
        if entries is None:
            return None
        result.update((entry['url'],entry) for entry in entries)
    return list(result.values())


def summary(evidence):
    if not enabled(evidence.get('task')):
        return None
    agent = evidence.get('agent') or {}
    if not evidence.get('observations') or agent.get('complete') is not True or agent.get('pending') or evidence.get('errors'):
        return None
    entries = from_evidence(evidence)
    if entries is None:
        return None
    if entries:
        return '\n\n'.join(f'### <a href="{escape(item["url"],quote=True)}">{escape(item["title"])}</a>' for item in entries)
    if not evidence.get('prior_successful_runs') or any(
        not item.get('prior_snapshot_available') for item in evidence['observations']
    ):
        return 'Ausgangsstand der Artikelübersicht erfasst.'
    return 'Keine neuen Artikel erkannt.'
