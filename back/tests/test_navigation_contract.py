"""主导航一致、无原始 ISO 时间、单一 h1、路由标题的静态契约。"""
import json
import re

from back.app.config import FRONT_ROOT

PAGES = [
    'home.html', 'study.html', 'practice.html', 'progress.html', 'assets.html',
    'learning.html', 'tutorial.html', 'eval.html',
]
NAV = [
    '/home.html', '/study.html', '/practice.html', '/learning.html', '/assets.html',
    '/progress.html',
]
SCRIPTS = ['study.js', 'practice.js', 'learning.js', 'assets.js', 'home.js']


def _page(name):
    return (FRONT_ROOT / 'pages' / name).read_text(encoding='utf-8')


def _main_nav(body):
    match = re.search(r'<nav aria-label="主导航"[^>]*>(.*?)</nav>', body, re.S)
    assert match, 'main navigation missing'
    items = re.findall(r'<a[^>]*href="([^"]+)"([^>]*)>(.*?)</a>', match.group(1), re.S)
    return [(href, 'aria-current="page"' in attrs) for href, attrs, _ in items]


def test_every_page_offers_the_same_destinations():
    for page in PAGES:
        items = _main_nav(_page(page))
        assert [href for href, _ in items] == NAV, page


def test_each_page_marks_its_own_destination_as_current():
    for page in PAGES:
        here = '/' + page
        marked = [href for href, current in _main_nav(_page(page)) if current]
        # eval.html is reachable but intentionally outside the six-item navigation.
        assert marked == ([here] if here in NAV else []), (page, marked)


def test_pages_have_a_single_h1():
    for page in PAGES:
        body = _page(page)
        assert body.count('<h1') <= 1, page
    assert 'hero-title' in (FRONT_ROOT / 'assets/js/home.js').read_text(encoding='utf-8')


def test_scripts_localise_timestamps():
    for script in SCRIPTS:
        body = (FRONT_ROOT / 'assets/js' / script).read_text(encoding='utf-8')
        assert 'function when(' in body, script
    practice = (FRONT_ROOT / 'assets/js/practice.js').read_text(encoding='utf-8')
    assert "'+item.submitted_at" not in practice
    assert 'when(item.submitted_at)' in practice
    assets = (FRONT_ROOT / 'assets/js/assets.js').read_text(encoding='utf-8')
    assert '${run.created_at}' not in assets and 'when(run.created_at)' in assets
    study = (FRONT_ROOT / 'assets/js/study.js').read_text(encoding='utf-8')
    assert "'+s.at" not in study and 'when(s.at)' in study
    evaluate = (FRONT_ROOT / 'assets/js/eval.js').read_text(encoding='utf-8')
    assert 'when(run.created_at' in evaluate


def test_application_pages_offer_a_skip_link():
    targets = {'home.html': 'home-app', 'study.html': 'app', 'practice.html': 'app', 'progress.html': 'app'}
    for page, target in targets.items():
        body = _page(page)
        assert '<a class="skip" href="#%s">' % target in body, page
        assert '<main id="%s" tabindex="-1"' % target in body, page
    for css in ('study.css', 'home.css'):
        assert '.skip:focus' in (FRONT_ROOT / 'assets/css' / css).read_text(encoding='utf-8'), css


def test_repeating_an_identical_submission_asks_first():
    practice = (FRONT_ROOT / 'assets/js/practice.js').read_text(encoding='utf-8')
    assert '这次的内容与上一次提交完全相同' in practice
    assert 'sameSubmit()' in practice and 'confirm(' in practice


def test_asset_editor_guards_unsaved_work():
    assets = (FRONT_ROOT / 'assets/js/assets.js').read_text(encoding='utf-8')
    assert '资产编辑区有未保存的修改' in assets
    assert "$('asset-editor').addEventListener('input', markDirty)" in assets
    assert "window.addEventListener('beforeunload'" in assets
    assert 'if(!guard())' in assets


def test_routes_name_the_document():
    for script in ('study.js', 'practice.js', 'learning.js'):
        body = (FRONT_ROOT / 'assets/js' / script).read_text(encoding='utf-8')
        assert 'document.title=' in body, script
        assert "head.setAttribute('tabindex','-1')" in body, script


def test_archiving_asks_before_hiding_an_asset():
    assets = (FRONT_ROOT / 'assets/js/assets.js').read_text(encoding='utf-8')
    assert "归档后这条" in assets
    assert "selected.status!=='archived'&&!window.confirm(" in assets


def test_answer_page_offers_the_next_question():
    practice = (FRONT_ROOT / 'assets/js/practice.js').read_text(encoding='utf-8')
    assert "'next-question'" in practice
    assert '同一范围内的下一题' in practice


def test_scrolling_returns_to_the_top_on_navigation():
    for script in ('study.js', 'practice.js'):
        body = (FRONT_ROOT / 'assets/js' / script).read_text(encoding='utf-8')
        assert 'window.scrollTo(0,0);focusView(app);' in body, script


def test_status_codes_are_shown_in_chinese():
    study = (FRONT_ROOT / 'assets/js/study.js').read_text(encoding='utf-8')
    practice = (FRONT_ROOT / 'assets/js/practice.js').read_text(encoding='utf-8')
    assert "not_started:'未开始'" in study and 'stateText(' in study
    assert "published:'已发布'" in practice and 'statusText(' in practice
