import asyncio
import unittest
from unittest.mock import AsyncMock, patch
import document_analysis as analysis


class DocumentAnalysisChecks(unittest.TestCase):
    def test_analysis_is_off_without_explicit_setting(self):
        for project in ({}, {'document_analysis':0}):
            with patch.object(analysis.store, 'rows', side_effect=AssertionError):
                self.assertEqual(asyncio.run(analysis.analyze_run(project,'test',None,None)), [])

    def test_relinked_document_requires_unique_same_title_and_format(self):
        row={'kind':'Links geändert'}
        def entry(direction,title,sid,ext='pdf'):
            return dict(direction=direction,title=title,snapshot_id=sid,sha256=sid,url=f'https://test.de/{sid}.{ext}')
        old=entry('removed','Handbuch (PDF, 19,0 MB)','old')
        new=entry('added','Handbuch (PDF, 37,6 MB)','new')
        def pairs(entries):
            return analysis._pairs(row,{'document_relinks':{'entries':entries}})
        self.assertEqual(pairs([old,new]),[('Handbuch','old','new')])
        self.assertEqual(pairs([old,new,dict(new,snapshot_id='another')]),[])
        self.assertEqual(pairs([old,dict(new,url='https://test.de/file.xlsx')]),[])

    def test_moved_text_is_not_a_substantive_difference(self):
        candidates,count=analysis.candidates(['Erster Absatz.','Zweiter Absatz.'],['Zweiter Absatz.','Erster Absatz.'],[])
        self.assertEqual((candidates,count),([],0))

    def test_reject_invented_quote_and_date(self):
        refs={'N36.1':dict(quote='Papier zulässig bis 31.12.2026.',page=36,side='aktuell')}
        for summary,ids in [('Papier gilt bis 2029.',['N36.1']),('Papier wird abgelehnt.',['N42.99'])]:
            import json
            reply={'choices':[{'message':{'content':json.dumps({'findings':[dict(summary=summary,refs=ids)]})}}]}
            self.assertEqual(analysis._findings(reply,refs),[])


    def test_context_priorities_and_pages_survive_inference_failure(self):
        current=['Andere Anlage']*35+['Elektronische Rechnungslegung\n\nPDF nur bis 31.12.2026.']
        old=['Rechnungen in Papierform zulässig.']
        with patch.object(analysis,'_pages',new=AsyncMock(side_effect=[old,current])):
            result=asyncio.run(analysis.compare({}, {}, ['elektronische rechnungslegung'],AsyncMock(side_effect=TimeoutError), 'test'))
        self.assertEqual(result['findings'][0]['sources'][0]['page'],36)
        self.assertTrue(result['excerpt_only'])

if __name__=='__main__':unittest.main()
