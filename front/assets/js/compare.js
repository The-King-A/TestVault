'use strict';
const app = document.querySelector('#compare-app');
const message = document.querySelector('#message');
const error = document.querySelector('#error');
const list = document.querySelector('#compare-list');
const state = { scenarios: [], slots: [], mine: [], busy: false, record: null };

function el(tag, text, attrs = {}) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  for (const [key, value] of Object.entries(attrs)) {
    if (key === 'class') node.className = value;
    else if (key === 'value') node.value = value;
    else node.setAttribute(key, value);
  }
  return node;
}

function fail(text) {
  error.textContent = text;
  message.textContent = '';
}

async function api(path, body) {
  const options = body === undefined ? { headers: { Accept: 'application/json' } }
    : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || ('请求失败（' + response.status + '）'));
  return data;
}

function row(caseData = {}) {
  const item = el('li', null, { class: 'mine-case' });
  const fields = [['title', '标题', 'input'], ['precondition', '前置条件', 'input'],
    ['steps', '步骤（一行一步）', 'textarea'], ['expected', '预期（要能观测）', 'textarea'],
    ['risk_note', '漏了会怎样', 'input']];
  const box = el('fieldset');
  for (const [key, label, tag] of fields) {
    const id = 'mine-' + key + '-' + Math.random().toString(36).slice(2, 7);
    const input = el(tag, null, { id, 'data-field': key });
    input.value = key === 'steps' ? (caseData.steps || []).join('\n') : (caseData[key] || '');
    box.append(el('label', label, { for: id }), input);
  }
  const remove = el('button', '删掉这条', { type: 'button', class: 'danger' });
  remove.onclick = () => { item.remove(); collect(); };
  box.append(remove);
  item.append(box);
  return item;
}

function collect() {
  state.mine = [...list.querySelectorAll('.mine-case')].map(box => {
    const value = key => (box.querySelector('[data-field="' + key + '"]') || {}).value || '';
    return {
      title: value('title').trim(),
      precondition: value('precondition').trim(),
      steps: value('steps').split('\n').map(line => line.trim()).filter(Boolean),
      expected: value('expected').trim(),
      risk_note: value('risk_note').trim(),
    };
  });
  return state.mine;
}

function addRow(caseData) {
  list.append(row(caseData));
  collect();
}

function ready() {
  const scenario = document.querySelector('#compare-scenario').value;
  const ok = state.slots.length >= 2;
  document.querySelector('#compare-go').disabled = !scenario || !ok || state.busy;
}

function status(text) {
  document.querySelector('#compare-status').textContent = text;
}

async function loadSlots() {
  const hint = document.querySelector('#compare-model-hint');
  try {
    const data = await api('/api/eval/models');
    state.slots = (data.slots || []).filter(slot => slot.configured !== false);
    if (state.slots.length >= 2) {
      hint.textContent = '生成模型：' + state.slots[0].label + '；评审模型：' + state.slots[1].label +
        '。评审只用来给 AI 的用例打分，你的用例由检查表核对。';
    } else {
      hint.textContent = '至少要两个模型槽位（一个生成、一个评审）。现在只有 ' + state.slots.length + ' 个，请先在 data/models.json 配置。';
    }
  } catch (reason) {
    hint.textContent = '读取模型槽位失败：' + reason.message;
  }
  ready();
}

async function loadScenarios() {
  const select = document.querySelector('#compare-scenario');
  const hint = document.querySelector('#compare-scope-hint');
  try {
    state.scenarios = await api('/api/assets/scenarios');
    select.replaceChildren(...state.scenarios.map(item => el('option', item.title, { value: item.id })));
    const params = new URLSearchParams(location.search);
    const wanted = params.get('scenario');
    const knowledge = params.get('knowledge');
    if (wanted && state.scenarios.some(item => item.id === wanted)) select.value = wanted;
    else if (knowledge) {
      const linked = state.scenarios.find(item => (item.knowledge_ids || []).includes(knowledge));
      if (linked) select.value = linked.id;
    }
    hint.textContent = state.scenarios.length ? '共 ' + state.scenarios.length + ' 个场景。' : '还没有场景，先到资产管理新建一个。';
    renderBrief();
  } catch (reason) {
    hint.textContent = '读取场景失败：' + reason.message;
  }
  ready();
}

function renderBrief() {
  const select = document.querySelector('#compare-scenario');
  const brief = document.querySelector('#compare-brief');
  const chosen = state.scenarios.find(item => item.id === select.value);
  if (!chosen) { brief.hidden = true; brief.replaceChildren(); return; }
  brief.hidden = false;
  const tags = [chosen.domain, chosen.difficulty].filter(Boolean).join(' · ');
  const knowledge = (chosen.knowledge_ids || []).join('、');
  brief.replaceChildren(
    el('h2', chosen.title + ' · 你要针对的场景'),
    el('p', tags ? '领域与难度：' + tags + (knowledge ? ' · 关联知识 ' + knowledge : '') : '', { class: 'muted' }),
    el('h3', '场景需求（照着它写用例，不要用到需求里没有的规则）'),
    el('p', chosen.requirement || '这个场景还没写需求。', { class: 'prose', id: 'compare-requirement' }),
    ...(chosen.risks && chosen.risks.length
      ? [el('p', '常见风险：' + chosen.risks.join('、'), { class: 'muted', id: 'compare-risks' })]
      : []));
}

function cell(text, cls) {
  return el('td', text, cls ? { class: cls } : {});
}

function renderResult(result) {
  const summary = result.summary;
  document.querySelector('#compare-summary').textContent =
    '你写了 ' + summary.mine_cases + ' 条（均分 ' + summary.mine_overall + '），AI 写了 ' + summary.ai_cases +
    ' 条（均分 ' + summary.ai_overall + '）。' + summary.verdict;
  document.querySelector('#compare-notice').textContent = result.notice;
  const table = document.querySelector('#compare-table');
  table.replaceChildren();
  const head = el('tr');
  head.append(el('th', '维度'), el('th', '你'), el('th', 'AI'), el('th', '差（AI − 你）'));
  table.append(head);
  for (const row of result.dimensions) {
    const tr = el('tr');
    const diff = Math.round((row.ai - row.mine) * 10) / 10;
    tr.append(cell(row.label), cell(row.mine + '/5', 'mine'),
      cell(row.ai + '/5', 'ai'), cell((diff > 0 ? '+' : '') + diff, diff < 0 ? 'ahead' : ''));
    table.append(tr);
  }
  const lists = [['#compare-only-ai', result.only_ai, 'AI 都做到了这些，你的用例里没有：'],
    ['#compare-only-mine', result.only_mine, '这些是你的用例覆盖到、AI 没覆盖的：'],
    ['#compare-both', result.both_missing, '两边都没做到，最该补的是这些：']];
  for (const [selector, items, prefix] of lists) {
    const target = document.querySelector(selector);
    target.replaceChildren();
    if (!items.length) {
      target.append(el('li', prefix + '（没有）', { class: 'muted' }));
      continue;
    }
    target.append(el('li', prefix, { class: 'muted' }));
    for (const item of items) {
      const text = '(' + item.dimension_label + ') ' + item.text +
        (item.case_title ? ' —— 来自「' + item.case_title + '」' : '') + (item.note ? '：' + item.note : '');
      target.append(el('li', text + ' [补成一条]', { 'data-gap': item.check }));
    }
  }
  document.querySelector('#compare-result').hidden = false;
  document.querySelector('#compare-result').scrollIntoView({ block: 'start' });
}

async function poll(id) {
  const deadline = Date.now() + 480000;
  while (Date.now() < deadline) {
    const record = await api('/api/eval/runs/' + id);
    if (record.status === 'completed') return record;
    if (record.status === 'error') throw new Error('生成失败：' + (record.error || '模型没有返回可用结果'));
    status('生成中……（' + Math.round((480000 - (deadline - Date.now())) / 1000) + ' 秒）');
    await new Promise(resolve => setTimeout(resolve, 2000));
  }
  throw new Error('等太久了，先停下。稍后到 AI 评测页看这条记录。');
}

async function run() {
  if (state.busy) return;
  const mine = collect().filter(item => item.title && item.steps.length);
  if (!mine.length) return fail('先写至少一条有标题和步骤的用例，再对照。');
  const scenario = document.querySelector('#compare-scenario').value;
  state.busy = true;
  document.querySelector('#compare-go').disabled = true;
  error.textContent = '';
  try {
    status('已提交，正在让模型写用例……');
    const slots = state.slots;
    const record = await api('/api/eval/runs', {
      scope_kind: 'scenario', scope_id: scenario, generator: slots[0].id,
      judges: [slots[1].id], count: 6,
    });
    const done = await poll(record.id);
    state.record = done;
    const cases = (done.cases && done.cases.cases) || [];
    if (!cases.length) throw new Error('模型没有返回用例，换个场景或重试。');
    status('正在对照 ' + cases.length + ' 条 AI 用例……');
    const result = await api('/api/compare', { mine, ai: cases });
    renderResult(result);
    status('');
    message.textContent = '对照完成：AI 写了 ' + cases.length + ' 条，你的 ' + mine.length + ' 条已参与核对。';
  } catch (reason) {
    fail(reason.message);
    status('');
  } finally {
    state.busy = false;
    ready();
  }
}

async function saveMine() {
  const mine = collect().filter(item => item.title && item.steps.length);
  if (!mine.length) return fail('没有可保存的用例。');
  const scenario = document.querySelector('#compare-scenario').value;
  if (!scenario) return fail('先选场景。');
  let saved = 0;
  for (const item of mine) {
    try {
      await api('/api/assets/cases', {
        scenario_id: scenario, title: item.title, precondition: item.precondition,
        steps: item.steps.join('\n'), expected: item.expected, risk_note: item.risk_note,
        priority: 'P2', source: 'manual',
      });
      saved += 1;
    } catch (reason) {
      return fail('第 ' + (saved + 1) + ' 条保存失败：' + reason.message);
    }
  }
  message.textContent = '已把 ' + saved + ' 条用例存进资产库。';
}

document.querySelector('#compare-add-mine').onclick = () => addRow({});
document.querySelector('#compare-go').onclick = run;
document.querySelector('#compare-save-mine').onclick = saveMine;
document.querySelector('#compare-scenario').onchange = () => { renderBrief(); ready(); };
Promise.all([loadScenarios(), loadSlots()]).then(() => {
  if (state.scenarios.length) addRow({});
  ready();
}).catch(reason => fail(reason.message));
