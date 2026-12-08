"""Guards for the answer-draft and scenario-brief behaviour added on 2026-12-07."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def read(relative):
    return (ROOT / relative).read_text(encoding='utf-8')


def test_stored_draft_is_not_silently_restored():
    source = read('front/assets/js/practice.js')
    assert "el('section',undefined,{id:'draft-notice',hidden:''})" in source
    assert "answer=field(form,'我的答案','answer',stored?'':draft.answer)" in source
    assert "c.checked=stored?false:draft.self_checks.includes(i)" in source
    assert "button('接着改这份草稿','resume-draft'" in source
    assert "button('清空重写','discard-draft'" in source
    assert "为了不让旧答案混成新答案，先空着。" in source


def test_objective_question_shows_its_scenario_and_project():
    source = read('front/assets/js/practice.js')
    objective = source.split('function objective(q)', 1)[1].split('function answer(q)', 1)[0]
    assert 'coverageTags(app,q)' in objective


def test_practice_link_carries_the_knowledge_id():
    source = read('front/assets/js/practice.js')
    assert "'/compare.html'+(q.knowledge_ids&&q.knowledge_ids.length?'?knowledge='" in source


def test_compare_page_shows_the_scenario_requirement():
    page = read('front/pages/compare.html')
    assert 'id="compare-brief"' in page
    script = read('front/assets/js/compare.js')
    assert 'function renderBrief()' in script
    assert "el('h3', '场景需求（照着它写用例，不要用到需求里没有的规则）')" in script
    assert "id: 'compare-requirement'" in script
    assert "id: 'compare-risks'" in script


def test_compare_page_accepts_a_knowledge_hint():
    script = read('front/assets/js/compare.js')
    assert "const knowledge = params.get('knowledge');" in script
    assert "(item.knowledge_ids || []).includes(knowledge)" in script


def test_case_editor_shows_the_scenario_requirement():
    page = read('front/pages/assets.html')
    assert 'id="case-scenario-brief"' in page
    script = read('front/assets/js/assets.js')
    assert 'function scenarioBrief(asset)' in script
    assert '你正在为这个场景写用例：' in script
    assert '场景需求（照着它写，不要用到需求里没有的规则）：' in script
    assert 'scenarioBrief(asset);' in script
