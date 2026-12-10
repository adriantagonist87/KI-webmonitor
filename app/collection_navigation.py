"""Verify the collection named in the owner's prompt before reading its index."""
import re

from playwright.async_api import expect

from browser_actions import UNSAFE_LABEL, safe_navigation_url
import site_privacy
import site_safety


def title_pattern(label, templates):
    alternatives = []
    for template in templates:
        parts = re.split(r'(\{filter\}|\{anzahl\}|\s+)', template.strip())
        alternatives.append(''.join(re.escape(label) if part == '{filter}' else
                                    r'[0-9]+(?:[.,\u00a0 ][0-9]{3})*' if part == '{anzahl}' else
                                    r'\s+' if part.isspace() else re.escape(part) for part in parts))
    return re.compile('^(?:' + '|'.join(alternatives) + ')$', re.IGNORECASE)


async def select(page, desktop, start, spec, *, mobile):
    nav, label = spec['navigation'], spec['filter']
    title = page.locator(nav['titel'])
    pattern = title_pattern(label, nav['titelmuster'])
    menu = page.locator(nav['menue'])

    async def check_page():
        await site_safety.check_page(page)
        if not safe_navigation_url(start, page.url) or await site_privacy.contains_auth_form(page):
            raise ValueError('Die freigegebene Sammlungsseite ist nicht sichtbar.')

    async def click(button, action):
        await check_page()
        await site_safety.wait()
        if await button.count() != 1 or not await button.is_visible():
            raise ValueError('Sammlungsnavigation nicht eindeutig sichtbar: ' + action)
        info = await button.evaluate("""(e, action) => {
            const text = [e.getAttribute('aria-label'), e.title, e.innerText, e.id, e.className,
                          e.getAttribute('aria-controls')].filter(Boolean).join(' ');
            const dialog = e.closest('dialog,[role="dialog"]');
            const navigation = e.closest('nav,aside,[role="navigation"]');
            const eligible = action === 'öffnen'
                ? (e.closest('header') || navigation) && /menu|menü|navigation|☰/i.test(text)
                : action === 'schließen'
                ? dialog && /close|dismiss|schlie[ßs]+en|×|✕/i.test(text)
                : (dialog || navigation) && e.getAttribute('role') === 'tab';
            return {text, ok: !!eligible && e.tagName === 'BUTTON' && !e.form && !e.closest('form') &&
                    !e.disabled && e.getAttribute('aria-disabled') !== 'true'};
        }""", action)
        if not info['ok'] or UNSAFE_LABEL.search(info['text']) or not await desktop.click_locator(button):
            raise ValueError('Keine sichere, sichtbare Navigationsschaltfläche: ' + action)
        await desktop.wait_ready()

    await check_page()
    if not (await title.count() == 1 and await title.is_visible() and
            pattern.fullmatch(' '.join((await title.inner_text()).split()))):
        container = page.locator(nav['seitenleiste'])
        if mobile:
            if not await menu.is_visible():
                await click(page.locator(nav['oeffnen']), 'öffnen')
                await menu.wait_for(state='visible', timeout=8000)
            container = menu
        await click(container.get_by_role('tab', name=label, exact=True), 'Kategorie wählen')
    if mobile and await menu.is_visible():
        await click(menu.locator(nav['schliessen']), 'schließen')
        await menu.wait_for(state='hidden', timeout=8000)
    await check_page()
    try:
        await expect(title).to_be_visible(timeout=8000)
        await expect(title).to_have_text(pattern, use_inner_text=True, timeout=8000)
    except AssertionError:
        raise ValueError('Der Kategorietitel mit Bestandszahl wurde nicht bestätigt.') from None
