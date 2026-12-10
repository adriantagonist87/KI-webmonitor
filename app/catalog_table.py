"""Read a visible catalogue table whose columns and completeness proof are in the task."""
import json
import re
from urllib.parse import urlsplit

from playwright.async_api import TimeoutError as BrowserTimeout
import soupsieve

import prompt_source
import prompt_layout
import site_safety
import store
import vds_category
from readonly_graphql import is_vds_category_read


def settings(task, project):
    spec = prompt_source.block(task, 'katalogtabelle')
    if spec is None:
        return None
    selectors = ('zeilen', 'link', 'nummer', 'titel', 'status')
    fields = {*selectors, 'linkpfad', 'rueckzug'}
    proof = {'antwortpfad', 'liste', 'kennung', 'zustand', 'zurueckgezogen'}
    if set(spec) not in (fields | proof, fields | {'anzahlfeld'}):
        raise ValueError('Die Katalogtabelle benötigt Spalten und einen Nachweis der Gesamtzahl.')
    if any(not isinstance(value, str) or not 1 <= len(value) <= 500 for value in spec.values()):
        raise ValueError('Ungültige Angaben zur Katalogtabelle.')
    for key in (*selectors, *(('anzahlfeld',) if 'anzahlfeld' in spec else ())):
        try:
            soupsieve.compile(spec[key])
        except soupsieve.SelectorSyntaxError:
            raise ValueError(f'Ungültiger Selektor für {key}.') from None
    if not re.fullmatch(r'/(?:[A-Za-z0-9._~-]+/)*', spec['linkpfad']):
        raise ValueError('Linkpfad muss ein absoluter Verzeichnispfad sein.')
    if 'antwortpfad' in spec:
        if not re.fullmatch(r'/(?:[A-Za-z0-9._~-]+/)*[A-Za-z0-9._~-]+', spec['antwortpfad']):
            raise ValueError('Ungültiger Pfad für die beobachtete Katalogantwort.')
        if any(not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*', spec[key])
               for key in ('liste', 'kennung', 'zustand')):
            raise ValueError('Ungültiger Feldname im Vollständigkeitsnachweis.')
    if urlsplit(project['url']).scheme != 'https':
        raise ValueError('Die Katalogtabelle benötigt eine HTTPS-Startadresse.')
    return spec


def entries(payload, spec):
    value = payload
    for part in spec['liste'].split('.'):
        value = value.get(part) if isinstance(value, dict) else None
    if not isinstance(value, list) or not 1 <= len(value) <= 1000 or payload.get('errors'):
        raise ValueError('Kein eindeutiger Katalogbestand in der Antwort.')
    result = {}
    for item in value:
        if not isinstance(item, dict) or spec['zustand'] not in item:
            raise ValueError('Unvollständiger Katalogeintrag.')
        key = item.get(spec['kennung'])
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9._~-]{1,180}', key) or key in result:
            raise ValueError('Fehlende oder doppelte Katalogkennung.')
        result[key] = item[spec['zustand']] == spec['zurueckgezogen']
    return result


def verify(rows, count, expected, spec, origin):
    prefix = origin + spec['linkpfad']
    result = {}
    for row in rows:
        key = row['url'].removeprefix(prefix)
        if (not row['url'].startswith(prefix) or not re.fullmatch(r'[A-Za-z0-9._~-]{1,180}', key)
                or row['url'] in result or not 0 < len(row['number']) <= 100 or not 0 < len(row['title']) <= 400
                or expected is not None and (key not in expected or
                    expected[key] != (spec['rueckzug'] in row['status']))):
            raise ValueError('Katalogzeile widerspricht dem Vollständigkeitsnachweis.')
        result[row['url']] = row
    if len(result) != count:
        raise ValueError('Die sichtbare Tabelle ist unvollständig.')
    return result


async def monitor(page, project, rid, spec):
    url = project['url']
    origin = 'https://' + urlsplit(url).netloc
    expected = None
    async def open_page():
        await site_safety.goto(page, url, wait_until='domcontentloaded', timeout=30000)
        await site_safety.check_page(page)
        if page.url.rstrip('/') != url.rstrip('/'):
            raise RuntimeError('Die erwartete Katalogseite wurde nicht erreicht.')
    try:
        if 'antwortpfad' in spec:
            def relevant(response):
                return (response.url == origin + spec['antwortpfad'] and
                        (response.request.method == 'GET' or is_vds_category_read(response.request)))
            async with page.expect_response(relevant, timeout=40000) as pending:
                await open_page()
            response = await pending.value
            site_safety.raise_http(response.url, response.status, response.headers)
            if response.status != 200:
                raise RuntimeError('Die Katalogantwort fehlt.')
            expected = entries(await response.json(), spec)
            count = len(expected)
        else:
            await open_page()
            indicator = page.locator(spec['anzahlfeld'])
            await indicator.wait_for(state='visible')
            value = (await indicator.inner_text()).strip()
            if not re.fullmatch(r'[1-9][0-9]{0,3}', value) or int(value) > 1000:
                raise ValueError('Keine eindeutige Gesamtzahl im Katalog.')
            count = int(value)
        await page.wait_for_function('([sel,n]) => document.querySelectorAll(sel).length === n',
                                     arg=[spec['zeilen'], count], timeout=15000)
    except BrowserTimeout:
        await site_safety.check_page(page)
        raise RuntimeError('Die Zielseite lieferte keinen vollständigen Katalog.') from None
    rows = await page.locator(spec['zeilen']).evaluate_all(r"""(rows, s) => rows.map(row => {
        const text = sel => (row.querySelector(sel)?.innerText || '').replace(/\s+/g,' ').trim();
        return {url: row.querySelector(s.link)?.href || '', number: text(s.nummer), title: text(s.titel),
                status: Array.from(row.querySelectorAll(s.status), el => el.innerText.trim())};
    })""", spec)
    current = verify(rows, count, expected, spec, origin)
    # Inherit a historic ledger only with its original row identity and status semantics.
    compatible = (vds_category.matches(url) and spec == VDS_ARCHIVE_SCHEMA)
    index = vds_category.INDEX if compatible else 'catalog-table-v1:' + store.digest(json.dumps(spec,sort_keys=True)) + ':'
    vds_category.record_run(project, rid, current, index=index, withdrawn=spec['rueckzug'],
                            layout=prompt_layout.parse(project['prompt']))


VDS_ARCHIVE_SCHEMA = {
    'zeilen': 'table.table-hover tbody > tr', 'link': 'h5 a[href]', 'nummer': 'h5 a[href]',
    'titel': 'h5 small', 'status': 'h5 .badge', 'linkpfad': '/de/publikation/', 'rueckzug': 'Zurückgezogen',
    'antwortpfad': '/graphql', 'liste': 'data.publicationsByCategory', 'kennung': 'slugName',
    'zustand': 'state', 'zurueckgezogen': 'WITHDRAWN',
}
