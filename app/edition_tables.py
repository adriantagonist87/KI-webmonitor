"""Read linked monthly and quarterly publication tables declared by a project."""
from datetime import datetime
import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
import httpx
import soupsieve

import dke_standards as editions
import prompt_layout
import prompt_source
import store


PERIODS = ('month', 'quarter', 'previous_quarter')


def settings(task, project):
    spec = prompt_source.block(task, 'ausgabentabellen')
    if spec is None:
        return None
    if set(spec) != {'zeitraeume', 'tabellenselektor', 'spalten', 'detailpfad', 'nummernreihen',
                     'kennungsattribut', 'zielselektor', 'pfadattribut', 'leere_antwort'}:
        raise ValueError('Unvollständige Angaben für die Ausgabentabellen.')
    periods = spec['zeitraeume']
    if not isinstance(periods, dict) or set(periods) != set(PERIODS):
        raise ValueError('Monat, Quartal und Vorquartal müssen angegeben werden.')
    if (not isinstance(spec['spalten'], list) or len(spec['spalten']) != 3
            or not all(isinstance(s, str) and 0 < len(s) <= 100 for s in spec['spalten'])
            or not isinstance(spec['nummernreihen'], list) or len(spec['nummernreihen']) > 100
            or any(not isinstance(s,str) or not re.fullmatch(r'[0-9]{2}',s) for s in spec['nummernreihen'])
            or type(spec['leere_antwort']) is not bool):
        raise ValueError('Ungültige Spalten, Nummernreihen oder Leerbestandsregel.')
    for key in ('kennungsattribut', 'pfadattribut'):
        if not isinstance(spec[key], str) or not re.fullmatch(r'data-[a-z][a-z0-9-]{0,80}', spec[key]):
            raise ValueError('Die Tabellenquelle benötigt gültige Datenattribute.')
    if not isinstance(spec['detailpfad'], str) or not re.fullmatch(r'/[A-Za-z0-9/_~-]+', spec['detailpfad']):
        raise ValueError('Detailpfad muss einen absoluten Pfad angeben.')
    if not isinstance(spec['zielselektor'], str) or spec['zielselektor'].count('{id}') != 1:
        raise ValueError('Der Zielselektor benötigt die Tabellenkennung {id}.')
    selectors = [spec['zielselektor'].replace('{id}', '1'), spec['tabellenselektor']]
    for period in periods.values():
        if not isinstance(period, dict) or set(period) != {'auswahl', 'pfad', 'titel'} or not all(
            isinstance(v, str) and 0 < len(v) <= 500 for v in period.values()):
            raise ValueError('Zeitabschnitt ohne eindeutige Auswahl, Adresse oder Überschrift.')
        if (not period['pfad'].startswith('/') or period['pfad'].startswith('//')
                or period['pfad'].count('{id}') != 1):
            raise ValueError('Der erwartete Tabellenpfad benötigt {id}.')
        selectors.append(period['auswahl'])
    for selector in selectors:
        if not isinstance(selector,str) or len(selector)>500:
            raise ValueError('Ungültige Tabellenauswahl.')
        try:
            soupsieve.compile(selector)
        except soupsieve.SelectorSyntaxError:
            raise ValueError('Ungültige Tabellenauswahl.') from None
    if urlsplit(project['url']).scheme != 'https':
        raise ValueError('Tabellen benötigen eine HTTPS-Quelle.')
    return spec


def sources(page, spec, origin, allowed, domains):
    urls = {}
    for key, period in spec['zeitraeume'].items():
        selection = page.select(period['auswahl'])
        value = selection[0].get(spec['kennungsattribut'], '') if len(selection) == 1 else ''
        if not re.fullmatch(r'[0-9]{1,18}',value):
            raise ValueError('Auswahl der Ausgabentabelle fehlt oder ist mehrdeutig.')
        target = page.select(spec['zielselektor'].replace('{id}', value))
        path = target[0].get(spec['pfadattribut']) if len(target) == 1 else None
        if path != period['pfad'].replace('{id}', value):
            raise ValueError('Der beobachtete Tabellenpfad weicht vom Auftrag ab.')
        url = urljoin(origin, path)
        if urlsplit(url).netloc != urlsplit(origin).netloc or not allowed(url, domains):
            raise ValueError('Tabellenpfad liegt außerhalb des Projekts.')
        urls[key] = url
    return urls


def parse(raw, spec, period, origin, domains, allowed):
    if not raw.strip() and spec['leere_antwort']:
        return []
    soup = BeautifulSoup(raw, 'html.parser')
    heading = soup.find('h1')
    tables = soup.select(spec['tabellenselektor'])
    if len(tables) != 1 or not heading or heading.get_text(' ',strip=True) != period['titel']:
        raise ValueError('Falscher Zeitraum oder fehlende Ausgabentabelle.')
    rows = tables[0].select('tr')
    if (not rows or [c.get_text(' ',strip=True) for c in rows[0].find_all(['td','th'],recursive=False)] != spec['spalten']
            or raw.lower().count('</tr>') != len(rows) or '</table>' not in raw.lower()):
        raise ValueError('Die Ausgabentabelle hat unvollständige Zeilen oder andere Spalten.')
    records = []
    for row in rows[1:]:
        cells = row.find_all('td',recursive=False)
        if len(cells) != 3:
            raise ValueError('Ausgabe mit unvollständigen Spalten.')
        name, committee, title = (' '.join(c.get_text(' ',strip=True).split()) for c in cells)
        if editions.DRAFT.search(name):
            continue
        parts = editions.EDITION.fullmatch(name)
        links = cells[0].select('a[href]')
        url = urljoin(origin,links[0]['href']) if len(links)==1 else ''
        if (not parts or not title or urlsplit(url).path != spec['detailpfad'] or
                urlsplit(url).netloc != urlsplit(origin).netloc or not allowed(url,domains)):
            raise ValueError('Nummer, Ausgabemonat, Titel oder Originalquelle fehlt.')
        if origin == editions.ORIGIN and spec['detailpfad'] == editions.DETAIL_PATH:
            url = editions.norm_link(cells[0])
        records.append(dict(number=parts[1], edition=parts[2], title=title, committee=committee, url=url,
                            document_type='Vornorm' if editions.PRESTANDARD.search(parts[1]) else 'Norm'))
    return records


async def monitor(project, rid, spec, allowed):
    month = datetime.now(store.TZ).strftime('%Y-%m')
    page_url = project['url'].split('#')[0]
    origin = 'https://' + urlsplit(page_url).netloc
    domains = [d.strip() for d in project['domains'].split(',')]
    windows = {'month': {month}, 'quarter': editions.quarter_window(month), 'previous_quarter': editions.quarter_window(month,-1)}
    tables = {}
    async with httpx.AsyncClient(proxy='http://proxy:3128',timeout=25,follow_redirects=False,trust_env=False) as client:
        page = BeautifulSoup(await editions.get_html(client, page_url, 'Auswahl'), 'html.parser')
        for period, url in sources(page, spec, origin, allowed, domains).items():
            records = parse(await editions.get_html(client,url,period),spec,spec['zeitraeume'][period],origin,domains,allowed)
            if any(row['edition'] not in windows[period] for row in records):
                raise ValueError('Ein Ausgabemonat liegt außerhalb des erwarteten Zeitraums.')
            tables[period] = records
    if datetime.now(store.TZ).strftime('%Y-%m') != month:
        raise ValueError('Der Ausgabemonat hat während der Prüfung gewechselt.')
    if spec['nummernreihen']:
        designation = re.compile(r'\bVDE\s*(?:V\s*)?(' + '|'.join(spec['nummernreihen']) + r')\d{2}(?!\w)', re.I)
        tables = {k:[row for row in values if designation.search(row['number'])] for k,values in tables.items()}
    canonical = legacy_schema(bool(spec['nummernreihen']))
    index = editions.INDEX if (editions.matches(project['url']) and spec == canonical
            and bool(spec['nummernreihen']) == bool(project.get('dke_vde_only'))) else (
        'edition-tables-v1:' + store.digest(json.dumps(spec,sort_keys=True)) + ':')
    editions.record_run({**project, 'dke_vde_only':spec['nummernreihen'] == list(editions.SERIES)}, rid, month, tables, index=index, layout=prompt_layout.parse(project['prompt']))


def legacy_schema(filtered):
    return {'zeitraeume':{key:{'auswahl':f'a#{ident}[href="#aetable"][data-table]',
            'pfad':editions.PAGE_PATH+'/ergebnisse-national--normen--'+slug+'-{id}?view=fragment',
            'titel':'Ergebnisse national: Normen, '+label} for key,(ident,slug,label) in editions.PERIODS.items()},
            'kennungsattribut':'data-table', 'zielselektor':'#dbq{id}', 'pfadattribut':'data-datatable-url',
            'tabellenselektor':'.js-datatable > table', 'spalten':['Schriftstück','Gremium','Titel'],
            'detailpfad':editions.DETAIL_PATH, 'nummernreihen':list(editions.SERIES) if filtered else [],
            'leere_antwort':True}
