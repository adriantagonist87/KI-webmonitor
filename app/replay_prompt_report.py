"""Re-evaluate archived browser evidence with the configured reporting model."""
import argparse
import asyncio
import json
import re
import sys

import engine
import store


def load_evidence(run_id, task):
    if not re.fullmatch(r'[0-9a-f]{32}', run_id):
        raise ValueError('Ungültige Laufkennung.')
    archive = store.DATA / 'artifacts' / run_id / 'evidence.json'
    if archive.resolve() != store.DATA.resolve() / 'artifacts' / run_id / 'evidence.json':
        raise ValueError('Ungültiger Archivpfad.')
    saved = json.loads(archive.read_text(encoding='utf-8'))
    if not isinstance(saved.get('observations'), list) or not saved['observations']:
        raise ValueError('Dieser Lauf enthält keine archivierten Browserbeobachtungen.')
    fields = ('observations', 'changes', 'vision', 'errors', 'checked_at', 'current_date',
              'context_limits', 'document_check', 'collections', 'prior_successful_runs',
              'relevance_review', 'source_coverage', 'artikelliste','start_url')
    evidence = {key: saved[key] for key in fields if key in saved}
    agent = saved.get('agent') or {}
    evidence.update(controller='project-prompt', task=task if task is not None else saved['task'],
                    agent={key: agent[key] for key in ('complete', 'pending') if key in agent})
    return evidence


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_ids', metavar='LAUF', nargs='+')
    parser.add_argument('--prompt-file', type=argparse.FileType('r', encoding='utf-8'),
                        help='Projektauftrag für alle Fälle. Mit - von der Standardeingabe lesen.')
    args = parser.parse_args()
    task = args.prompt_file.read().strip() if args.prompt_file else None
    if task is not None and not 1 <= len(task) <= 40000:
        parser.error('Der Projektauftrag muss 1 bis 40000 Zeichen enthalten.')
    model = store.settings()['analysis_model']
    for run_id in args.run_ids:
        evidence = load_evidence(run_id, task)
        report = await engine.create_summary(evidence, model)
        print(json.dumps({'run_id': run_id, 'model': model, 'checked_at': evidence.get('checked_at'),
                          'report': report}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except (ValueError, KeyError, OSError, RuntimeError) as error:
        sys.exit(f'Archivvergleich fehlgeschlagen: {error}')
