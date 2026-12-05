"""Actual icon/layout and motion behavior in isolated Brave or Firefox."""
import os,re,unittest
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright, expect
import document_files_ui_checks as fixtures
from document_types import MEDIA
import store,web

@unittest.skipUnless(os.environ.get('BROWSER_CDP_URL'),'Isolated QA browser required')
class FileIconsMotionBrowser(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture=fixtures.GlobalFilesUI();self.fixture.setUp()
        for ext in MEDIA:self.fixture.document('alpha','https://example.org/sample'+ext,('ICON-FIXTURE-'+ext).encode(),8,extension=ext[1:])
        store.execute("UPDATE projects SET enabled=1 WHERE id='alpha'")
        for rid,status,started in [('icon-notice','success','2026-11-06T10:00:00+00:00'),('icon-error','failed','2026-11-07T10:00:00+00:00')]:
            store.execute('INSERT INTO runs(id,project_id,started,finished,status,error,origin) VALUES(?,?,?,?,?,?,?)',(rid,'alpha',started,started,status,'Synthetic timeout' if status=='failed' else None,'test'))
        store.execute('INSERT INTO changes VALUES(?,?,?,?,?,?,?,?,?,?)',('icon-hint','alpha','icon-notice','https://example.org','Visuelle Abweichung','2026-11-06T10:00:00+00:00','previous','current','{"ai_assessment":{"relevance":"uncertain","reason":"Synthetischer Hinweis"}}','icon-hint-1'))
        self.pw=await async_playwright().start()
        if os.environ.get('KIWM_UI_TEST_ENGINE')=='firefox':self.browser=await self.pw.firefox.launch(headless=False)
        else:self.browser=await self.pw.chromium.connect_over_cdp(os.environ['BROWSER_CDP_URL'])
        self.context=await self.browser.new_context(viewport={'width':1440,'height':1050},reduced_motion='reduce')
        await self.context.route('**/*',self.serve)
        self.page=await self.context.new_page()
    async def asyncTearDown(self):
        if hasattr(self,'context'):await self.context.close()
        if hasattr(self,'browser'):await self.browser.close()
        if hasattr(self,'pw'):await self.pw.stop()
        self.fixture.doCleanups()
    async def serve(self,route):
        u=urlsplit(route.request.url)
        if u.hostname!='appearance.test':return await route.abort()
        response=self.fixture.client.get(u.path+('?' +u.query if u.query else ''))
        headers = {k:v for k,v in response.headers.items() if k in ('content-type', 'content-disposition')}
        await route.fulfill(status=response.status_code,body=response.content,headers=headers)
    async def open(self,path='/'):
        await self.page.goto('https://appearance.test'+path,wait_until='networkidle')
    async def animations(self,on):
        for selector in ('[data-filter=error]','.notice-button'):
            name=await self.page.locator(selector).first.evaluate('e=>getComputedStyle(e).animationName')
            self.assertEqual(name!='none',on,(selector,name))
    async def hover(self,on):
        button=self.page.locator('.analyze-button').first;await button.hover();await self.page.wait_for_timeout(260)
        matrix=await button.evaluate('e=>getComputedStyle(e).transform')
        if on:self.assertAlmostEqual(float(re.findall(r'-?[0-9.]+',matrix)[0]),1.08,delta=.005)
        else:self.assertEqual(matrix,'none')
    async def test_01_default_animations_ignore_reduced_motion(self):
        await self.open()
        await self.page.emulate_media(reduced_motion='reduce')
        self.assertTrue(await self.page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches"))
        self.assertEqual(await self.page.locator('html').get_attribute('data-motion'),'on')
        await self.animations(True);await self.hover(True)
    async def test_02_manual_choice_switches_all_effects_and_persists(self):
        await self.open();await self.page.locator('[data-motion-toggle]').first.click()
        await self.animations(False);await self.hover(False)
        await self.page.reload(wait_until='networkidle');await self.animations(False)
        await self.page.locator('[data-motion-toggle]').first.click();await self.animations(True);await self.hover(True)
    async def test_03_system_changes_never_override_app_choice(self):
        await self.open()
        for pref in ('no-preference','reduce'):await self.page.emulate_media(reduced_motion=pref);await self.animations(True)
        await self.page.locator('[data-motion-toggle]').first.click()
        for pref in ('no-preference','reduce'):await self.page.emulate_media(reduced_motion=pref);await self.animations(False)
    async def test_04_blocked_storage_keeps_controls_functional(self):
        await self.context.add_init_script("Storage.prototype.getItem=function(){throw new DOMException('Blocked','SecurityError')};Storage.prototype.setItem=function(){throw new DOMException('Blocked','SecurityError')}")
        await self.open();await self.animations(True)
        await self.page.locator('[data-motion-toggle]').first.click();await self.animations(False)
        await self.page.locator('[data-motion-toggle]').first.click();await self.animations(True)
    async def test_05_all_types_have_readable_badges_and_distinct_colors(self):
        await self.open('/files')
        for ext in MEDIA:
            icon=self.page.locator('.file-type-icon[data-file="'+ext[1:]+'"]').first
            self.assertTrue(await icon.is_visible());self.assertEqual(await icon.get_attribute('aria-label'),ext[1:].upper()+'-Datei')
            content=await icon.evaluate("e=>getComputedStyle(e,'::after').content")
            # Firefox retains attr() in the computed value; both engines draw the same attribute.
            if content!='attr(data-file)':self.assertIn(ext[1:],content)
        colors=[]
        for ext in ('pdf','docx','xlsx','pptx'):
            colors.append(await self.page.locator('[data-file='+ext+']').first.evaluate("e=>getComputedStyle(e,'::after').backgroundColor"))
        self.assertEqual(len(set(colors)),4)
        for theme in ('light','dark'):
            await self.page.evaluate('(theme)=>document.documentElement.dataset.theme=theme',theme)
            self.assertEqual(await self.page.locator('[data-file=pdf]').first.evaluate("e=>getComputedStyle(e,'::after').color"),'rgb(255, 255, 255)')
        out=os.environ.get('KIWM_UI_SCREENSHOT_DIR')
        if out:
            path=Path(out);path.mkdir(parents=True,exist_ok=True)
            await self.page.evaluate("document.documentElement.dataset.theme='light'");await self.page.screenshot(path=str(path/'file-icons-light.png'),full_page=True)
            await self.page.evaluate("document.documentElement.dataset.theme='dark'");await self.page.screenshot(path=str(path/'file-icons-dark.png'),full_page=True)
    async def test_06_badges_fit_the_icon_column_at_all_font_sizes(self):
        await self.open('/files')
        for size in ('50','100','150'):
            await self.page.locator('[data-ui-size]').first.select_option(size)
            icon=self.page.locator('[data-file=xlsx]').first
            metrics=await icon.evaluate("e=>{const r=e.getBoundingClientRect(),c=e.parentElement.getBoundingClientRect(),s=getComputedStyle(e,'::after');return {left:r.left+parseFloat(s.left),right:r.left+parseFloat(s.left)+parseFloat(s.width),start:c.left,end:c.right,font:parseFloat(s.fontSize)}}")
            self.assertGreaterEqual(metrics['left'],metrics['start']);self.assertLessEqual(metrics['right'],metrics['end']);self.assertGreaterEqual(metrics['font'],5)
            self.assertLessEqual((await icon.bounding_box())['height'],20)
            self.assertLessEqual((await icon.bounding_box())['width'],15)

    async def test_07_document_names_filter_and_sort_in_the_real_table(self):
        import document_names
        row=store.one('SELECT id,run_id,project_id,url,sha256,file FROM snapshots WHERE id=?',(self.fixture.b_repeat,))
        document_names._persist(row,{'source':'first_page','text':'Prüfprotokoll Technische Anlagen'})
        await self.open('/files?q=prüfprotokoll')
        self.assertEqual(await self.page.locator('[data-file-row]').count(),1)
        self.assertEqual(await self.page.locator('.file-document-name').inner_text(),'Prüfprotokoll Technische Anlagen')
        self.assertEqual(await self.page.locator('[data-files-table] thead th').count(),8)
        await self.page.locator('[data-files-sort-key=document_name]').click()
        await self.page.wait_for_function("document.querySelector('th.files-document-name-column').getAttribute('aria-sort') === 'ascending'")
        self.assertEqual(await self.page.locator('[data-files-query]').input_value(),'prüfprotokoll')

    async def test_column_filters_wait_for_apply_and_keep_export_in_sync(self):
        await self.open('/files')
        rows = self.page.locator('[data-file-row]')
        total = await rows.count()
        apply = self.page.get_by_role('button', name='Jetzt filtern')
        reset = self.page.get_by_role('link', name='Filter zurücksetzen')
        export = self.page.locator('[data-filtered-zip]')
        name = self.page.get_by_label('Dateiname filtern', exact=True)
        await expect(apply).to_be_hidden()
        await expect(reset).to_be_hidden()
        await expect(export).to_have_count(0)
        requests = []
        self.page.on('request', lambda request: requests.append(request.url) if urlsplit(request.url).path == '/files' else None)
        await name.fill('richt*20?6')
        await self.page.get_by_label('Dateifassung filtern').select_option('previous')
        await self.page.wait_for_timeout(500)
        await expect(apply).to_be_visible()
        await expect(reset).to_be_visible()
        await expect(export).to_have_count(0)
        self.assertEqual(await rows.count(), total)
        self.assertEqual(requests, [])
        await apply.click()
        await expect(rows).to_have_count(1)
        await expect(rows.first).to_have_attribute('data-file-id', self.fixture.a)
        href = await export.get_attribute('href')
        self.assertIn('version=previous', href)
        await expect(export).to_be_visible()
        all_download = self.page.locator('[data-files-zip]')
        self.assertLess((await export.bounding_box())['x'], (await all_download.bounding_box())['x'])
        colors = await export.evaluate("""e => {
            const swatch = document.createElement('i');
            e.append(swatch); swatch.style.color = 'var(--green-tint)';
            const matches = getComputedStyle(e).backgroundColor === getComputedStyle(swatch).color;
            swatch.remove(); return matches;
        }""")
        self.assertTrue(colors)
        await name.fill('nicht-vorhanden')
        await self.page.locator('[data-files-sort-key=size]').click()
        await expect(self.page.locator('th.files-size-column')).to_have_attribute('aria-sort', 'ascending')
        await expect(name).to_have_value('nicht-vorhanden')
        self.assertEqual(await export.get_attribute('href'), href)
        await apply.click()
        await expect(rows).to_have_count(0)
        await expect(export).to_have_count(0)
        await expect(self.page.locator('[data-size-total]')).to_have_text('Summe 0,00 MB')
        await reset.click()
        await expect(rows).to_have_count(total)
        await expect(apply).to_be_hidden()
        await expect(reset).to_be_hidden()
        await expect(export).to_have_count(0)
        await self.page.go_back(wait_until='commit')
        await expect(rows).to_have_count(0)
        await expect(name).to_have_value('nicht-vorhanden')

    async def test_zip_dialog_cancel_default_and_explicit_history_after_filtering(self):
        await self.open('/files')
        await self.page.get_by_label('Dateiname filtern', exact=True).fill('Richtlinie')
        await self.page.get_by_role('button', name='Jetzt filtern').click()
        await expect(self.page.locator('[data-file-row]')).to_have_count(2)
        trigger = self.page.get_by_role('button', name='Alle Dokumente herunterladen')
        dialog = self.page.get_by_role('dialog', name='Auch alle Vorversionen herunterladen?')
        requests = []
        self.page.on('request', lambda req: requests.append(req.url) if '/files/download-all.zip' in req.url else None)
        for cancel in ('Abbrechen', 'Escape'):
            await trigger.click()
            await expect(dialog.get_by_role('button', name='Nein')).to_be_focused()
            if cancel == 'Escape':
                await self.page.keyboard.press('Escape')
            else:
                await dialog.get_by_role('button', name=cancel).click()
            await expect(dialog).to_be_hidden()
        self.assertEqual(requests, [])
        for choice in ('0','1'):
            await trigger.click()
            async with self.page.expect_download():
                if choice == '0':
                    await self.page.keyboard.press('Enter')
                else:
                    await dialog.get_by_role('button', name='Ja').click()
            await expect(dialog).to_be_hidden()
            self.assertEqual(urlsplit(requests[-1]).query, 'include_previous=' + choice)
        self.assertEqual(len(requests), 2)

    async def test_filter_widths_fit_numbers_dates_and_text_at_each_density(self):
        await self.open('/files')
        self.assertTrue(await self.page.locator('.files-table-scroll').evaluate('e => e.scrollWidth <= e.clientWidth'))
        for width, size in [(2300, '100'), (1280, '100'), (1280, '150'), (390, '100'), (390, '50')]:
            with self.subTest(width=width, size=size):
                await self.page.set_viewport_size({'width':width, 'height':900})
                await self.page.locator('[data-ui-size]').first.select_option(size)
                fields = await self.page.locator('thead [data-file-filter]').evaluate_all("""fields => {
                    const ctx = document.createElement('canvas').getContext('2d');
                    return fields.map(e => {
                        const s = getComputedStyle(e);
                        ctx.font = s.fontWeight + ' ' + s.fontSize + ' ' + s.fontFamily;
                        const samples = e.options ? Array.from(e.options, o => o.text) :
                            [e.type === 'number' ? '49,123456' : e.type === 'date' ? '31.12.2026' : e.placeholder];
                        const affordance = e.type === 'text' && !e.list ? 0 : 24;
                        return {name:e.name, usable:e.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight),
                                needed:Math.max(...samples.map(text => ctx.measureText(text).width)) + affordance};
                    });
                }""")
                for field in fields:
                    self.assertGreaterEqual(field['usable'], field['needed'], field['name'])
                await self.page.get_by_label('Größe von (MB)', exact=True).fill('0.123456')
                await self.page.get_by_label('Größe bis (MB)', exact=True).fill('49.123456')
                await self.page.get_by_label('Geändert bis', exact=True).fill('2026-12-31')
                await expect(self.page.get_by_label('Größe bis (MB)', exact=True)).to_have_value('49.123456')
                await expect(self.page.get_by_label('Geändert bis', exact=True)).to_have_value('2026-12-31')

    async def test_08_table_fills_the_workspace_and_centers_downloads(self):
        await self.page.set_viewport_size({'width': 2300, 'height': 900})
        await self.open('/files')
        project = self.page.locator('.file-project-link[href="/projects/alpha"]').first
        icon = project.locator('img')
        await self.page.wait_for_function('img => img.naturalWidth > 0', arg=await icon.element_handle())
        icon_box = await icon.bounding_box()
        name_box = await project.locator('span').bounding_box()
        self.assertLessEqual(icon_box['height'], 16)
        self.assertLess(icon_box['x'] + icon_box['width'], name_box['x'])
        workspace = await self.page.locator('.workspace').bounding_box()
        table = await self.page.locator('[data-files-table]').bounding_box()
        self.assertLess(workspace['width'] - table['width'], 50)
        header = await self.page.locator('th.files-download-column').bounding_box()
        button = await self.page.locator('td.files-download-column a').first.bounding_box()
        self.assertAlmostEqual(header['x'] + header['width']/2, button['x'] + button['width']/2, delta=1)
        self.assertLess(header['width'], 100)
        await self.page.set_viewport_size({'width': 390, 'height': 844})
        self.assertTrue(await self.page.locator('.files-table-scroll').evaluate('e => e.scrollWidth > e.clientWidth'))
        page_widths = await self.page.evaluate('''() => ({
            content: document.documentElement.scrollWidth,
            viewport: document.documentElement.clientWidth,
        })''')
        self.assertLessEqual(page_widths['content'], page_widths['viewport'])

if __name__=='__main__':unittest.main(verbosity=2)
