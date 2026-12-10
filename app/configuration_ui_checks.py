"""ENV overrides stay read-only and never enter saved UI files or exports.

Run in the app image with synthetic values and no external services.
"""
import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

scratch = tempfile.TemporaryDirectory(prefix='.configuration-ui-', dir='/data')
os.environ['DATA_DIR'] = scratch.name
import configuration
import store
store.CONFIG = Path(scratch.name) / 'settings.json'
store.SECRETS = Path(scratch.name) / 'credentials.json'
store.init()
import engine
import model_catalog
import retention
import web
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient


class ConfigurationUI(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=scratch.name)
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        store.DATA = web.DATA = engine.DATA = root
        store.CONFIG = web.CONFIG = root / 'settings.json'
        store.SECRETS = web.SECRETS = root / 'credentials.json'
        store.init()
        self.saved = {'omlx_url': 'http://saved-model.test:8000/v1', 'agent_model': 'Saved Agent',
                      'analysis_model': 'Saved Analysis', 'vision_model': 'Saved Vision',
                      'smtp_host': 'saved-mail.test', 'smtp_port': 587, 'smtp_enabled': False}
        self.saved_secrets = {'omlx_key': 'SYNTHETIC-SAVED-TOKEN', 'smtp_password': 'SYNTHETIC-SMTP'}
        store.save_json(store.CONFIG, self.saved)
        store.save_json(store.SECRETS, self.saved_secrets)
        clean = patch.dict(os.environ, dict.fromkeys(configuration.ENVIRONMENT_NAMES, ''))
        clean.start()
        self.addCleanup(clean.stop)
        self.client = TestClient(web.app)
        self.addCleanup(self.client.close)
        self.client.get('/')
        self.csrf = self.client.cookies['kiwm_csrf']

    def overrides(self, **extra):
        return patch.dict(os.environ, {'KIWM_OMLX_URL': 'http://environment-model.test:9000/v1',
                                     'KIWM_OMLX_API_KEY': 'SYNTHETIC-ENV-TOKEN-NEVER-SAVED',
                                     'KIWM_AGENT_MODEL': 'Environment Agent', **extra})

    def post(self, url, **fields):
        return self.client.post(url, data={'csrf': self.csrf, **fields}, follow_redirects=False)

    def assert_environment_not_persisted(self):
        raw = store.CONFIG.read_bytes() + store.SECRETS.read_bytes()
        for value in (b'environment-model.test', b'SYNTHETIC-ENV-TOKEN-NEVER-SAVED',
                      b'Environment Agent', b'Environment Fallback'):
            self.assertNotIn(value, raw)

    def test_01_source_labels_readonly_values_and_token_redaction(self):
        with self.overrides(), patch.object(retention, 'inspect', return_value={}):
            response = self.client.get('/settings')
        self.assertEqual(response.status_code, 200)
        page = BeautifulSoup(response.text, 'html.parser')
        for field in ('omlx_url', 'omlx_key', 'agent_model'):
            control = page.select_one('[name="' + field + '"]')
            self.assertTrue(control.has_attr('readonly'))
            self.assertEqual(control['data-config-source'], 'environment')
        for field in ('analysis_model', 'vision_model'):
            self.assertFalse(page.select_one('[name="' + field + '"]').has_attr('readonly'))
        self.assertEqual(page.select_one('[name=omlx_url]')['value'], 'http://environment-model.test:9000/v1')
        self.assertFalse(page.select_one('[name=omlx_key]').get('value'))
        self.assertTrue(page.select_one('[name=clear_key]').has_attr('disabled'))
        self.assertIsNotNone(page.select_one('[data-env-configuration]'))
        for variable in ('KIWM_OMLX_URL', 'KIWM_OMLX_API_KEY', 'KIWM_AGENT_MODEL'):
            self.assertIn(variable, page.get_text())
        self.assertNotIn('SYNTHETIC-ENV-TOKEN-NEVER-SAVED', response.text)
        self.assertNotIn('SYNTHETIC-SAVED-TOKEN', response.text)

    def test_02_forged_locked_fields_are_ignored_while_ui_fields_save(self):
        with self.overrides():
            response = self.post('/settings/omlx', omlx_url='https://forged.test',
                                 agent_model='Forged Agent', analysis_model='New Analysis',
                                 vision_model='New Vision', omlx_key='FORGED-TOKEN', clear_key='on')
            self.assertEqual(response.status_code, 303)
            self.assertEqual(store.settings()['agent_model'], 'Environment Agent')
            self.assertEqual(store.credentials()['omlx_key'], 'SYNTHETIC-ENV-TOKEN-NEVER-SAVED')
        self.assertEqual(store.persisted_settings(), {**self.saved, 'analysis_model': 'New Analysis',
                                                     'vision_model': 'New Vision'})
        self.assertEqual(store.persisted_credentials(), self.saved_secrets)
        self.assert_environment_not_persisted()

    def test_03_other_settings_writes_do_not_copy_effective_environment_values(self):
        with self.overrides(KIWM_MODEL='Environment Fallback'):
            for url, fields in (
                    ('/settings/storage', {'document_versions': '2', 'detail_days': '30', 'cache_days': '7'}),
                    ('/settings/schedule', {'schedule_mode': 'daily', 'schedule_time': '07:45'}),
                    ('/settings/smtp', {'smtp_host': 'new-mail.test', 'smtp_port': '2525',
                                        'smtp_tls': 'starttls', 'smtp_password': 'SYNTHETIC-NEW-SMTP'})):
                with self.subTest(url=url):
                    self.assertEqual(self.post(url, **fields).status_code, 303)
                    self.assert_environment_not_persisted()
                    saved = store.persisted_settings()
                    for field in ('omlx_url', 'agent_model', 'analysis_model', 'vision_model'):
                        self.assertEqual(saved[field], self.saved[field])
                    self.assertEqual(store.persisted_credentials()['omlx_key'], self.saved_secrets['omlx_key'])

    def test_04_search_and_role_choices_keep_active_models_until_saved(self):
        with patch.object(model_catalog, 'start') as start:
            self.assertEqual(self.post('/settings/models').headers['location'], '/settings#ki')
            start.assert_called_once_with(engine.discover_models, engine.probe_model)
        key = model_catalog.connection_key()
        entries = [{'id': 'Text', 'model_type': 'llm'}, {'id': 'Vision', 'model_type': 'vlm'},
                   {'id': 'Embed', 'model_type': 'embedding'}, {'id': 'Audio', 'model_type': 'audio_stt'},
                   {'id': 'Chat', 'model_type': 'llm'}]
        async def probe(role, model):
            return {'ok': model == 'Text' or role != 'agent_model'}
        probe = AsyncMock(side_effect=probe)
        asyncio.run(model_catalog.refresh(key, AsyncMock(return_value=entries), probe))
        self.assertEqual(probe.await_count, 7)
        self.assertEqual(store.persisted_settings(), self.saved)
        page = BeautifulSoup(self.client.get('/settings').text, 'html.parser')
        for field, compatible in [('agent_model','Text'), ('analysis_model','Text'), ('vision_model','Vision')]:
            control = page.select_one('select#' + field)
            self.assertEqual([o['value'] for o in control.select('option')], ['', self.saved[field], compatible])
            self.assertEqual(control.select_one('[selected]')['value'], self.saved[field])
        self.assertEqual(self.post('/settings/omlx', omlx_url=self.saved['omlx_url'], agent_model='Text',
                                   analysis_model='Text', vision_model='Vision').status_code, 303)
        self.assertEqual(store.settings()['vision_model'], 'Vision')

    def test_08_manual_search_rechecks_models_and_ignores_old_schedule(self):
        entries = [{'id': 'First'}, {'id': 'Second'}]
        fetch = AsyncMock(return_value=entries)
        probe = AsyncMock(return_value={'ok': True})
        key = model_catalog.connection_key()
        async def run():
            first = model_catalog.start(fetch, probe)
            self.assertIs(model_catalog.start(fetch, probe), first)
            await first
            self.assertEqual(probe.await_count, 6)
            catalog = model_catalog.cached(key)
            catalog['next'] = '2099-12-31T02:00:00+00:00'
            store.save_json(store.CONFIG.with_name('model-catalog.json'), catalog)
            fetch.return_value = [{'id': 'Second'}, {'id': 'Third', 'model_type': 'llm'}]
            await model_catalog.start(fetch, probe)
            self.assertEqual(fetch.await_count, 2)
            self.assertEqual(probe.await_count, 11)
            self.assertEqual(set(model_catalog.cached(key)['models']), {'Second', 'Third'})
            self.assertNotIn('next', model_catalog.cached(key))
        asyncio.run(run())

    def test_09_failed_search_keeps_only_the_same_connections_last_catalog(self):
        key = model_catalog.connection_key()
        fetch = AsyncMock(return_value=[{'id': 'Confirmed'}])
        probe = AsyncMock(return_value={'ok': True})
        asyncio.run(model_catalog.refresh(key, fetch, probe))
        fetch.side_effect = TimeoutError()
        asyncio.run(model_catalog.refresh(key, fetch, probe))
        catalog = model_catalog.cached(key)
        self.assertIn('error', catalog)
        self.assertNotIn('next', catalog)
        self.assertEqual(model_catalog.choices(catalog)['vision_model'], ['Confirmed'])
        with self.overrides():
            self.assertEqual(model_catalog.cached(model_catalog.connection_key()), {})
        self.assertNotIn(self.saved_secrets['omlx_key'], store.CONFIG.with_name('model-catalog.json').read_text())

    def test_10_idle_scheduler_and_settings_do_not_start_overdue_model_search(self):
        stamp = '2026-12-08T02:00:00+00:00'  # 03:00 in Berlin
        store.save_json(store.CONFIG.with_name('model-catalog.json'),
                        {'connection': model_catalog.connection_key(), 'models': {}, 'next': stamp})
        with patch.object(model_catalog, 'start') as start:
            with patch.object(engine, 'now', return_value=stamp), \
                 patch.object(engine, 'scheduled_report'), \
                 patch.object(engine, 'storage_maintenance') as maintenance, \
                 patch.object(asyncio, 'sleep', side_effect=asyncio.CancelledError):
                with self.assertRaises(asyncio.CancelledError):
                    asyncio.run(engine.scheduler())
                maintenance.assert_awaited_once()
            page = BeautifulSoup(self.client.get('/settings').text, 'html.parser')
            button = page.select_one('form[method="post"][action="/settings/models"] button')
            self.assertFalse(button.has_attr('disabled'))
            self.assertEqual(self.client.get('/api/model-search').json(), {'running': False})
            start.assert_not_called()

    def test_05_invalid_ui_configuration_is_atomic_and_errors_do_not_echo_values(self):
        before = (store.CONFIG.read_bytes(), store.SECRETS.read_bytes())
        response = self.post('/settings/omlx', omlx_url='https://user:password@example.org/v1',
                             agent_model='New Agent', analysis_model='New Analysis', vision_model='New Vision',
                             omlx_key='SYNTHETIC NEW TOKEN')
        self.assertEqual(response.status_code, 400)
        for private in ('FAKE-PASSWORD', 'fake-user', 'SYNTHETIC NEW TOKEN'):
            self.assertNotIn(private, response.text)
        self.assertEqual((store.CONFIG.read_bytes(), store.SECRETS.read_bytes()), before)

    def test_06_without_environment_fields_are_editable_and_saved(self):
        with patch.object(retention, 'inspect', return_value={}):
            page = BeautifulSoup(self.client.get('/settings').text, 'html.parser')
        for field in ('omlx_url', 'omlx_key', 'agent_model', 'analysis_model', 'vision_model'):
            self.assertFalse(page.select_one('[name="' + field + '"]').has_attr('readonly'))
        self.assertIsNone(page.select_one('[data-env-configuration]'))
        response = self.post('/settings/omlx', omlx_url='http://new-model.test:8000/v1',
                             agent_model='New Agent', analysis_model='New Analysis', vision_model='New Vision',
                             omlx_key='SYNTHETIC-NEW-TOKEN')
        self.assertEqual(response.status_code, 303)
        self.assertEqual(store.persisted_settings()['agent_model'], 'New Agent')
        self.assertEqual(store.persisted_credentials()['omlx_key'], 'SYNTHETIC-NEW-TOKEN')

    def test_07_common_model_override_labels_all_roles_without_materializing_it(self):
        with patch.dict(os.environ, {'KIWM_MODEL': 'Environment Fallback'}), \
             patch.object(retention, 'inspect', return_value={}):
            page = BeautifulSoup(self.client.get('/settings').text, 'html.parser')
            for field in configuration.MODEL_FIELDS:
                control = page.select_one('[name="' + field + '"]')
                self.assertTrue(control.has_attr('readonly'))
                self.assertEqual(control['value'], 'Environment Fallback')
                self.assertIn('KIWM_MODEL', control.parent.get_text())
            self.assertEqual(self.post('/settings/omlx', omlx_url=self.saved['omlx_url']).status_code, 303)
        self.assertEqual(store.persisted_settings(), self.saved)
        self.assert_environment_not_persisted()


if __name__ == '__main__':
    unittest.main(verbosity=2)
