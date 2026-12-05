"""Role-specific choices from functional probes against the configured gateway."""
import asyncio
from datetime import datetime, timedelta, timezone

import configuration
import store

_task = None


def connection_key():
    url = store.settings().get('omlx_url', '').rstrip('/')
    if url:
        return store.digest(url + '\0' + store.credentials().get('omlx_key', ''))
    return ''


def cached(key):
    data = store.read_json(store.CONFIG.with_name('model-catalog.json'))
    return data if key and data.get('connection') == key else {}


def choices(data):
    options = {role: [] for role in configuration.MODEL_FIELDS}
    for model, result in sorted(data.get('models', {}).items(), key=lambda item: item[0].casefold()):
        if result.get('agent_model'):
            options['agent_model'].append(model)
            # The analysis model also calls a tool for the relevance assessment.
            if result.get('analysis_model'):
                options['analysis_model'].append(model)
        if result.get('vision_model'):
            options['vision_model'].append(model)
    return options


def running():
    return _task is not None and not _task.done()


def start(fetch, probe, *, force=False):
    global _task
    if running():
        return _task
    key = connection_key()
    if not key:
        return None
    data = cached(key)
    if not force and data.get('next', '') > store.now():
        return None
    _task = asyncio.create_task(refresh(key, data, fetch, probe, force))
    return _task


async def stop():
    if running():
        _task.cancel()
        await asyncio.gather(_task, return_exceptions=True)


async def refresh(key, data, fetch, probe, force):
    try:
        entries = await fetch()
        if not isinstance(entries, list):
            raise ValueError('Ungültige Modellliste')
        found = {}
        for entry in entries:
            model = configuration.validate_model(entry['id'])
            if not model or model in found:
                continue
            kind = entry.get('model_type') or ''
            if kind in ('embedding', 'reranker') or kind.startswith('audio_'):
                continue
            previous = data.get('models', {}).get(model, {})
            result = {'type': kind}
            for role in configuration.MODEL_FIELDS:
                if role == 'vision_model' and kind == 'llm':
                    continue
                if not force and previous.get('type') == kind and previous.get(role) is not None:
                    result[role] = previous[role]
                    continue
                if connection_key() != key:
                    return
                check = await probe(role, model)
                # A temporary gateway failure is eligible for another daily probe.
                error = check.get('error', '')
                temporary = (error.startswith(('oMLX HTTP 5', 'oMLX HTTP 429', 'oMLX HTTP 401', 'oMLX HTTP 403'))
                             or 'Timeout' in error or 'Connect' in error)
                result[role] = None if temporary else check['ok']
            found[model] = result
        incomplete = any(None in result.values() for result in found.values())
        data = {'models': found, 'fetched': store.now(), 'next': store.next_due('0 3 * * *'),
                'incomplete': incomplete}
    except Exception as exc:
        data = {**data, 'error': 'Modellliste konnte nicht aktualisiert werden (' + type(exc).__name__ + ').',
                'next': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
    if connection_key() == key:
        store.save_json(store.CONFIG.with_name('model-catalog.json'), {**data, 'connection': key})
