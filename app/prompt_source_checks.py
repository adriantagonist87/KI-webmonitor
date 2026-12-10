"""Third-party source definitions, ledger scopes and owner-defined report output."""
import json
import unittest

from bs4 import BeautifulSoup
import article_headlines
import catalog_table
import edition_tables
import obsidian_changelog as atom
import prompt_layout
import prompt_source


PROJECT = {'url':'https://publisher.example/list', 'domains':'publisher.example'}


def task(name, data):
    return 'Prüfe die Liste.\n```' + name + '\n' + json.dumps(data) + '\n```'


class OwnerSourceTests(unittest.TestCase):
    def test_scoped_article_paths(self):
        article, listing = article_headlines.matchers(task('artikelliste', {
            'artikel':['/journal/*/'], 'uebersichten':['/issues/**']}),PROJECT['url'])
        self.assertTrue(article('https://publisher.example/journal/article/'))
        self.assertFalse(article('https://publisher.example/journal/page/1/'))
        self.assertFalse(article('https://outside.example/journal/article/'))
        self.assertTrue(listing('https://publisher.example/issues/2026/12'))
        self.assertFalse(listing('https://publisher.example/issues/2026/12?token=hidden'))

    def test_catalogue_proof_is_independent_of_host(self):
        config = {**catalog_table.VDS_ARCHIVE_SCHEMA,'linkpfad':'/publications/',
                  'liste':'payload.books','kennung':'id','zustand':'status','zurueckgezogen':'retired',
                  'rueckzug':'Archiviert','antwortpfad':'/books.json'}
        spec = catalog_table.settings(task('katalogtabelle',config),PROJECT)
        proof = catalog_table.entries({'payload':{'books':[{'id':'one','status':'retired'}]}},spec)
        row = dict(url='https://publisher.example/publications/one',title='Titel',number='B1',status=['Archiviert'])
        self.assertEqual(list(catalog_table.verify([row],1,proof,spec,'https://publisher.example')),[row['url']])
        for rows in ([],[row,row],[{**row,'status':[]}],[{**row,'url':'https://outside.example/one'}]):
            with self.assertRaises(ValueError):
                catalog_table.verify(rows,1,proof,spec,'https://publisher.example')

    def test_calendar_observed_targets_and_membership(self):
        spec = edition_tables.legacy_schema(False)
        spec.update(tabellenselektor='table.results',spalten=['Ausgabe','Gruppe','Bezeichnung'],
                    detailpfad='/item',zielselektor='#table-{id}',kennungsattribut='data-num',pfadattribut='data-url')
        spec['zeitraeume']={key:{'auswahl':'#'+key,'pfad':'/results/{id}','titel':key}
                            for key in edition_tables.PERIODS}
        html=''.join(f'<b id="{k}" data-num="{i}"></b><i id="table-{i}" data-url="/results/{i}"></i>'
                     for i,k in enumerate(edition_tables.PERIODS))
        spec=edition_tables.settings(task('ausgabentabellen',spec),PROJECT)
        allowed=lambda u,d:u.startswith('https://publisher.example/')
        result=edition_tables.sources(BeautifulSoup(html,'html.parser'),spec,PROJECT['url'],allowed,[])
        self.assertEqual(result['month'],'https://publisher.example/results/0')
        table='<h1>month</h1><table class="results"><tr><th>Ausgabe</th><th>Gruppe</th><th>Bezeichnung</th></tr><tr><td><a href="/item?id=3">TA 45:2026-12</a></td><td>G</td><td>Titel</td></tr></table>'
        records=edition_tables.parse(table,spec,spec['zeitraeume']['month'], 'https://publisher.example',[],allowed)
        self.assertEqual(records[0]['edition'],'2026-12')
        with self.assertRaises(ValueError):
            edition_tables.parse(table,spec,spec['zeitraeume']['quarter'],'https://publisher.example',[],allowed)

    def test_atom_accepts_only_chosen_links_and_status(self):
        spec={'url':'https://publisher.example/feed','eintraege':['/editions/*'],'titelende':' stable','ignoriertes_ende':' preview'}
        allowed=lambda u,d:u.startswith('https://publisher.example/')
        spec=atom.settings(task('atomliste',spec),PROJECT,allowed)
        xml=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>L1 stable</title><link href="https://publisher.example/editions/1"/><updated>2026-12-01T10:00:00Z</updated><content type="html">Neu</content></entry></feed>'
        self.assertEqual(atom.public_releases(xml,spec,PROJECT['url'])[0]['title'],'L1')
        with self.assertRaises(ValueError):
            atom.public_releases(xml.replace(b'/editions/',b'/other/'),spec,PROJECT['url'])
        self.assertNotEqual(atom.archive_index(PROJECT,spec),atom.INDEX)

    def test_report_sections_and_escaping(self):
        template='{{#neu}}[{{title}}]({{url}}){{/neu}}{{^neu}}Bestand unverändert.{{/neu}}'
        nodes=prompt_layout.parse(task('berichtsvorlage',{'markdown':template}))
        self.assertEqual(prompt_layout.render(nodes,{'neu':[]}), 'Bestand unverändert.')
        self.assertEqual(prompt_layout.render(nodes,{'neu':[{'url':'https://publisher.example/(1)','title':'[Titel]'}]}),
                         r'[\[Titel\]](https://publisher.example/%281%29)')
        for value in ('{{#neu}}','{{end.__class__}}','{{#neu}}{{/old}}'):
            with self.assertRaises(ValueError):prompt_layout.parse(task('berichtsvorlage',{'markdown':value}))

    def test_collection_contract_and_bad_blocks(self):
        from collection_navigation import title_pattern
        requirement={'filter':'Rundbriefe','datumsfeld':'Stand'}
        self.assertEqual(prompt_source.collection(task('jahressammlung',requirement)), requirement)
        with self.assertRaises(ValueError):prompt_source.collection(task('jahressammlung',{'filter':'Rundbriefe'}))
        with self.assertRaises(ValueError):prompt_source.block('\n'.join([task('jahressammlung',requirement)]*2),'jahressammlung')
        nav = {'oeffnen':'header button.menu', 'menue':'dialog#nav', 'schliessen':'button.close',
               'seitenleiste':'aside', 'titel':'main h1', 'titelmuster':['{filter} – {anzahl} Einträge']}
        spec = {**requirement, 'navigation':nav}
        self.assertEqual(prompt_source.collection(task('jahressammlung', spec)), spec)
        title = title_pattern('Rundbriefe', nav['titelmuster'])
        self.assertIsNone(title.fullmatch('Rundbriefe'))
        self.assertIsNotNone(title.fullmatch('Rundbriefe – 1.234 Einträge'))
        for invalid in ({'titelmuster':['{filter}']}, {'oeffnen':'internal:role=button'}, {'menue':12}):
            with self.assertRaises(ValueError):
                prompt_source.collection(task('jahressammlung', {**spec,'navigation':{**nav,**invalid}}))


if __name__ == '__main__':
    unittest.main()
