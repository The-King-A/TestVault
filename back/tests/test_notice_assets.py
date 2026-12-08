"""Contracts for the shared, always-visible operation feedback.

Pages keep their in-flow status banner; the shared notice only mirrors it into a
fixed-position region, because a banner at the top of a long page scrolls out of
sight. These checks are static so they run without a browser: the behaviour
itself is covered by tests/e2e/notice-browser.cjs.
"""
import importlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGES = ROOT / 'front/pages'
SCRIPT = ROOT / 'front/assets/js/notice.js'
STYLE = ROOT / 'front/assets/css/notice.css'

FORM_PAGES = {'study.html': ('id="message"', 'id="error"'),
              'practice.html': ('id="message"', 'id="error"'),
              'progress.html': ('id="error"',),
              'assets.html': ('id="asset-message"', 'id="asset-error"'),
              'eval.html': ('id="message"', 'id="error"'),
              'learning.html': ('id="learning-error"',)}


def server():
    return importlib.import_module('back.app.api.server')


@pytest.mark.parametrize('name,banners', sorted(FORM_PAGES.items()))
def test_pages_load_the_shared_notice_and_keep_their_banner(name, banners):
    html = (PAGES / name).read_text(encoding='utf-8')
    assert '<link rel="stylesheet" href="/notice.css">' in html, name
    assert '<script src="/notice.js" defer></script>' in html, name
    for banner in banners:
        assert banner in html, (name, banner)
    # Load order matters: the notice script needs the banner nodes to exist, and
    # it is deferred anyway, but keeping it first documents the dependency.
    scripts = re.findall(r'<script src="([^"]+)"', html)
    assert scripts[0] == '/notice.js', (name, scripts)


def test_notice_assets_are_served_and_whitelisted():
    files = server().STATIC_FILES
    assert files['/notice.js'] == 'assets/js/notice.js'
    assert files['/notice.css'] == 'assets/css/notice.css'
    assert SCRIPT.is_file() and STYLE.is_file()


def test_notice_script_only_mirrors_existing_nodes():
    text = SCRIPT.read_text(encoding='utf-8')
    watched = re.findall(r"\{id: '([a-z-]+)', kind:", text)
    assert watched, 'watch list must stay explicit'
    known = {'message', 'error', 'asset-message', 'asset-error', 'learning-error',
             'workflow-status', 'review-message', 'review-error'}
    assert set(watched) <= known, set(watched) - known
    # It must never overwrite a page banner with its own text: the banner stays
    # the authoritative, test-polled source. Clearing it is allowed, because a
    # result sentence must not stay on screen for the rest of the session.
    assert 'removeAttribute' not in text
    targets = set(re.findall(r'([\w.]+)\.textContent\s*=', text))
    assert targets == {'paragraph', 'close', 'node'}, targets
    writes = re.findall(r'node\.textContent\s*=\s*([^;]+);', text)
    assert writes and all(w.strip() == "''" for w in writes), writes
    # Fixed positioning is what makes the feedback visible after scrolling.
    assert 'position:fixed' in STYLE.read_text(encoding='utf-8').replace(' ', '')
    # Transient in-progress wording must never become a sticky toast.
    assert 'endsWith' in text and 'IN_PROGRESS' in text


def test_notice_is_declared_per_page_not_injected_twice():
    for page in sorted(PAGES.glob('*.html')):
        text = page.read_text(encoding='utf-8')
        assert text.count('/notice.js') <= 1, page.name
    tutorial = (PAGES / 'tutorial.html').read_text(encoding='utf-8')
    assert '/notice.js' not in tutorial, 'tutorial is a static document with no operations'
