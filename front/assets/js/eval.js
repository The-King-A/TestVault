'use strict';
/* AI evaluation console: pick a scope, generate cases, show two-model scores,
   and let a human accept or reject each rewrite suggestion. */
(() => {
  const $ = id => document.getElementById(id);
  const DIMENSIONS = [['executable', '可执行'], ['verifiable', '可验证'], ['coverage', '覆盖'],
                      ['independence', '独立'], ['clarity', '清晰'], ['traceable', '可追溯']];
  const STATUS = { queued: '已排队', generating: '生成中', judging: '评审中', refining: '整理建议',
                   completed: '已完成', error: '失败' };
  const KINDS = { scenario: '场景', module: '模块', project: '项目' };
  const defaults = { scenario: '场景', module: '模块', project: '项目' };
  let models = [], scopes = { scenario: [], module: [], project: [] };
  let kind = 'scenario', scopeId = '', busy = false, timer = null;

  function el(tag, text, attrs = {}) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === 'class') node.className = value;
      else if (key === 'dataset') Object.assign(node.dataset, value);
      else node.setAttribute(key, value);
    }
    return node;
  }

  function message(text) { const node = $('message'); node.textContent = text || ''; }
  function failure(text) { $('error').textContent = text || ''; }
  function when(value) {
    if (!value) return '—';
    const text = String(value).replace('T', ' ');
    return text.slice(0, 16);
  }

  async function api(path, body) {
    const options = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                body: JSON.stringify(body) };
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || ('请求失败：' + response.status));
    return data;
  }

  function busyAll(on) {
    busy = on;
    for (const id of ['eval-start', 'eval-generator', 'eval-judges', 'eval-count', 'eval-scope-kind',
                      'eval-pair', 'eval-pair-a', 'eval-pair-b']) $(id).disabled = on;
    $('eval-app').inert = on;
  }

  /* ---- models ------------------------------------------------------- */
  function fillModels(payload) {
    models = payload.slots || [];
    $('eval-notice').textContent = payload.notice || '';
    const generator = $('eval-generator');
    const judges = $('eval-judges');
    generator.replaceChildren();
    judges.replaceChildren();
    for (const slot of models) {
      generator.append(el('option', slot.label + ' · ' + slot.model, { value: slot.id }));
      judges.append(el('option', slot.label + ' · ' + slot.model, { value: slot.id }));
    }
    if (models.length > 1) judges.options[1].selected = true;
    fillPair();
    $('eval-hint').textContent = models.length ? '生成 1 个模型 + 评审 1–3 个模型；两者不能相同。' : '没有配置模型槽位，先编辑 data/models.json。';
    eligible();
  }

  function chosenJudges() {
    return [...$('eval-judges').selectedOptions].map(option => option.value);
  }

  function eligible() {
    const generator = $('eval-generator').value;
    const judges = chosenJudges();
    const count = Number($('eval-count').value);
    const problems = [];
    if (!generator) problems.push('缺少生成模型');
    if (!judges.length) problems.push('至少选一个评审模型');
    if (judges.includes(generator)) problems.push('评审模型不能与生成模型相同');
    if (judges.length > 3) problems.push('评审模型最多 3 个');
    if (!Number.isInteger(count) || count < 6 || count > 20) problems.push('条数需在 6–20 之间');
    if (!scopeId) problems.push('先选一个' + KINDS[kind]);
    $('eval-start').disabled = busy || problems.length > 0;
    $('eval-hint').textContent = problems.length ? problems.join('；') : '可以开始。';
    pairEligible();
  }

  function fillPair() {
    const a = $('eval-pair-a'), b = $('eval-pair-b');
    a.replaceChildren();
    b.replaceChildren();
    for (const slot of models) {
      a.append(el('option', slot.label + ' · ' + slot.model, { value: slot.id }));
      b.append(el('option', slot.label + ' · ' + slot.model, { value: slot.id }));
    }
    if (models.length > 1) b.options[1].selected = true;
    pairEligible();
  }

  function pairEligible() {
    const a = $('eval-pair-a').value;
    const b = $('eval-pair-b').value;
    const problems = [];
    if (!a || !b) problems.push('需要两个槽位');
    else if (a === b) problems.push('A 与 B 必须是不同槽位');
    if (!scopeId) problems.push('先选一个' + KINDS[kind]);
    $('eval-pair').disabled = busy || problems.length > 0;
    $('eval-pair-hint').textContent = problems.length ? problems.join('；')
      : '会先 A 生成 B 评审，再 B 生成 A 评审；两次都完成后才对比。';
  }

  /* ---- scope -------------------------------------------------------- */
  function renderScope() {
    const host = $('eval-scope');
    host.replaceChildren();
    const items = scopes[kind] || [];
    if (!items.length) {
      host.append(el('p', '这里还没有可选的' + KINDS[kind] + '；先到资产管理里创建。', { class: 'muted' }));
      scopeId = '';
      eligible();
      return;
    }
    if (!items.some(item => item.id === scopeId)) scopeId = items[0].id;
    for (const item of items) {
      const active = item.id === scopeId;
      const button = el('button', item.title || item.id, { type: 'button', class: active ? 'scope-item active' : 'scope-item' });
      button.dataset.scope = item.id;
      if (active) button.setAttribute('aria-current', 'true');
      button.addEventListener('click', () => { scopeId = item.id; renderScope(); });
      host.append(button);
    }
    eligible();
  }

  async function loadScopes() {
    const kinds = { scenario: '/api/assets/scenarios', module: '/api/assets/documents', project: null };
    for (const [name, path] of Object.entries(kinds)) {
      if (!path) { scopes.project = [{ id: 'project', title: '整个项目（全部在用资产）' }]; continue; }
      const rows = await api(path).catch(() => []);
      scopes[name] = (rows || []).filter(row => (row.status || 'active') === 'active');
    }
    renderScope();
  }

  /* ---- run ---------------------------------------------------------- */
  const SCORE_MAX = 5;
  const VERDICTS = { accept: '可直接执行', revise: '需要改', reject: '不能执行' };

  /* A record is judged on one scale for its whole life. The old rubric was
     0-2 per dimension; displaying its 2 as "2/5" makes a good old case look
     broken, so the scale travels with the record. */
  function scaleOf(record) {
    const aggregate = record.aggregate || {};
    const max = aggregate.score_max === 2 || aggregate.rubric === 'legacy' ? 2 : SCORE_MAX;
    return { max, legacy: max === 2, checklist: aggregate.rubric === 'v4' };
  }

  function dimensionBar(name, value, spread, max) {
    const scale = max || SCORE_MAX;
    const row = el('div', null, { class: 'dim' });
    row.append(el('span', name, { class: 'dim-name' }));
    const track = el('span', null, { class: 'dim-track' });
    const fill = el('span', null, { class: 'dim-fill' });
    const score = Math.max(0, Math.min(scale, Number(value) || 0));
    fill.style.width = (score / scale * 100) + '%';
    // Two judges more than one point apart on a 0-5 scale are not measuring
    // the same thing; mark the bar so it is not read as a settled number.
    if (Number(spread) >= 2) fill.classList.add('dim-split');
    track.append(fill);
    row.append(track, el('span', String(value == null ? '—' : value) + '/' + scale, { class: 'dim-value' }));
    return row;
  }

  function caseCard(entry, scale) {
    const max = (scale && scale.max) || SCORE_MAX;
    const card = el('article', null, { class: 'case' });
    const head = el('div', null, { class: 'case-head' });
    head.append(el('strong', '#' + (entry.index + 1) + ' ' + entry.title));
    head.append(el('span', entry.overall == null ? '无评分' : '综合 ' + entry.overall + '/' + max, { class: 'badge' }));
    if (entry.positions && entry.positions.length) {
      head.append(el('span', '评审排名 第 ' + entry.positions.join('/') + ' 位', { class: 'badge' }));
    }
    if (entry.disagreement) head.append(el('span', '需要人工看', { class: 'badge warn' }));
    card.append(head);
    if (entry.disagreement_reasons && entry.disagreement_reasons.length) {
      card.append(el('p', entry.disagreement_reasons.join('；'), { class: 'reasons' }));
    }
    const dims = el('div', null, { class: 'dims' });
    for (const [key, label] of DIMENSIONS) dims.append(dimensionBar(label, entry.mean_dimensions[key], entry.spread && entry.spread[key], max));
    card.append(dims);
    // The score is arithmetic over these gaps, so show the gaps themselves:
    // a number without its reasons cannot be argued with or verified.
    if (entry.gaps && entry.gaps.length) {
      const box = el('div', null, { class: 'gaps' });
      box.append(el('span', '扣分点', { class: 'gaps-title' }));
      const list = el('ul');
      for (const text of entry.gaps) list.append(el('li', text));
      box.append(list);
      card.append(box);
    }
    for (const judge of entry.judges) {
      const line = el('p', null, { class: 'judge' });
      line.dataset.judge = judge.slot;
      line.append(el('span', judge.slot + ' · ' + VERDICTS[judge.verdict] + ' · ' + (judge.overall == null ? '—' : judge.overall) + '/' + max));
      if (judge.clamped && judge.clamped.length) {
        line.append(el('span', '高分未举证，已降到 3 分：' + judge.clamped.join('、'), { class: 'badge warn' }));
      }
      if (judge.defects && judge.defects.length) {
        const list = el('ul', null, { class: 'defects' });
        for (const defect of judge.defects) list.append(defectItem(defect));
        line.append(list);
      }
      card.append(line);
    }
    return card;
  }

  const SEVERITY = { blocker: '阻断', major: '重要', minor: '次要' };

  function defectItem(defect) {
    if (typeof defect !== 'object' || defect === null) return el('li', String(defect));
    const item = el('li');
    item.append(el('span', SEVERITY[defect.severity] || '次要', { class: 'severity' }));
    if (defect.where) item.append(el('span', '（' + defect.where + '）'));
    if (defect.problem) item.append(el('span', '：' + defect.problem));
    if (defect.fix) item.append(el('span', ' → 建议：' + defect.fix));
    return item;
  }

  function suggestionBlock(record) {
    const host = el('section', null, { class: 'suggestions' });
    host.append(el('h3', '优化建议 · ' + (record.suggestions || []).length + ' 条'));
    if (!(record.suggestions || []).length) {
      host.append(el('p', '这次评审没有产生需要改写的用例。没有建议不代表用例已经足够好，仍需要人工看。', { class: 'muted' }));
      return host;
    }
    for (const suggestion of record.suggestions) {
      const body = suggestion.body || {};
      const candidate = body.case || {};
      const item = el('article', null, { class: 'suggestion' });
      item.dataset.suggestion = suggestion.id;
      item.append(el('strong', candidate.title || ('第 ' + (suggestion.case_index + 1) + ' 条改写')));
      if (body.basis && body.basis.title) item.append(el('p', '原用例：' + body.basis.title, { class: 'muted' }));
      const changes = Array.isArray(body.changes) ? body.changes.join('；') : (body.changes || '—');
      item.append(el('p', '改动：' + (changes || '—')));
      if (Array.isArray(candidate.steps) && candidate.steps.length) {
        const steps = el('ol', null, { class: 'steps' });
        for (const step of candidate.steps) steps.append(el('li', step));
        item.append(steps);
      }
      item.append(el('p', '预期：' + (candidate.expected || '—')));
      if (suggestion.status !== 'pending') {
        item.append(el('p', suggestion.status === 'accepted' ? '已采纳' : '已忽略',
                       { class: 'badge' }));
        host.append(item);
        continue;
      }
      const actions = el('div', null, { class: 'actions' });
      const accept = el('button', '采纳到用例库', { type: 'button', class: 'primary' });
      accept.dataset.accept = suggestion.id;
      accept.addEventListener('click', () => decide(suggestion.id, 'accept'));
      const reject = el('button', '忽略', { type: 'button' });
      reject.dataset.reject = suggestion.id;
      reject.addEventListener('click', () => decide(suggestion.id, 'reject'));
      actions.append(accept, reject);
      item.append(actions);
      host.append(item);
    }
    return host;
  }


  /* ---- execute the cases against a real endpoint -------------------- */
  const EXEC_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'];
  const EXEC_LABELS = { pass: '通过', fail: '失败', skipped: '未执行', error: '出错' };
  function executionBlock(record) {
    const host = el('section', null, { class: 'execution' });
    host.append(el('h3', '执行这些用例（可选）'));
    host.append(el('p', '用例本身是文字，不会自动执行。这里给每条用例填一个真实请求与断言，点「执行」才会发出去；没有填路径的用例记为未执行，不会算通过。请只填自己可控的服务。', { class: 'muted' }));
    const bar = el('div', null, { class: 'exec-bar' });
    const baseLabel = el('label', '服务地址');
    const base = el('input', null, { id: 'exec-base', placeholder: 'http://127.0.0.1:8000', value: location.origin });
    baseLabel.append(base);
    const run = el('button', '执行', { type: 'button', class: 'primary', id: 'exec-run' });
    run.addEventListener('click', () => execute(record));
    bar.append(baseLabel, run);
    host.append(bar);
    const table = el('table', null, { class: 'exec-table' });
    const head = el('tr');
    ['#', '用例', '方法', '路径', '期望状态', '期望 JSON（a.b=值）'].forEach(label => head.append(el('th', label)));
    table.append(head);
    (record.cases.cases || []).forEach((item, index) => {
      const line = el('tr');
      line.dataset.execRow = String(index);
      const method = el('select', null, { class: 'exec-method' });
      for (const name of EXEC_METHODS) { const option = el('option', name); option.value = name; method.append(option); }
      const path = el('input', null, { class: 'exec-path', placeholder: '/orders' });
      const status = el('input', null, { class: 'exec-status', inputmode: 'numeric', placeholder: '200' });
      const json = el('input', null, { class: 'exec-json', placeholder: 'order.status=created' });
      line.append(el('td', String(index + 1)), el('td', item.title || '未命名用例'), el('td', null, { class: 'exec-cell' }),
                  el('td', null, { class: 'exec-cell' }), el('td', null, { class: 'exec-cell' }), el('td', null, { class: 'exec-cell' }));
      line.children[2].append(method); line.children[3].append(path);
      line.children[4].append(status); line.children[5].append(json);
      table.append(line);
    });
    host.append(table);
    host.append(el('div', null, { class: 'exec-result', id: 'exec-result' }));
    const history = el('div', null, { class: 'exec-history', id: 'exec-history' });
    host.append(history);
    loadExecutions(record.id);
    return host;
  }
  function execSpecs() {
    const specs = [];
    document.querySelectorAll('[data-exec-row]').forEach(line => {
      const index = Number(line.dataset.execRow);
      const path = line.querySelector('.exec-path').value.trim();
      if (!path) return;
      const spec = { case_index: index, method: line.querySelector('.exec-method').value, path };
      const status = line.querySelector('.exec-status').value.trim();
      const json = line.querySelector('.exec-json').value.trim();
      const expect = {};
      if (status) expect.status = Number(status);
      if (json) {
        expect.json = {};
        for (const part of json.split(',')) {
          const [key, value] = part.split('=');
          if (!key || value === undefined) throw Error('期望 JSON 请写成 a.b=值 的形式');
          const text = value.trim();
          expect.json[key.trim()] = /^-?\d+(\.\d+)?$/.test(text) ? Number(text) : text;
        }
      }
      if (Object.keys(expect).length) spec.expect = expect;
      specs.push(spec);
    });
    return specs;
  }
  async function execute(record) {
    const button = $('exec-run');
    if (button.disabled) return;
    let specs;
    try { specs = execSpecs(); } catch (error) { message('eval-error', error.message); return; }
    if (!specs.length) { message('eval-error', '至少给一条用例填上路径，否则没有可执行的请求。'); return; }
    button.disabled = true;
    $('exec-result').replaceChildren(el('p', '正在发送请求…', { class: 'muted' }));
    try {
      const result = await api('/api/eval/executions', { run_id: record.id, base_url: $('exec-base').value.trim(), cases: specs });
      message('eval-error', '');
      renderExecResult(result);
      loadExecutions(record.id);
    } catch (error) {
      $('exec-result').replaceChildren(el('p', '执行没有完成：' + error.message, { class: 'reasons' }));
    } finally { button.disabled = false; }
  }
  function renderExecResult(result) {
    const host = $('exec-result');
    host.replaceChildren();
    const summary = result.summary || {};
    host.append(el('p', `通过 ${summary.pass || 0} · 失败 ${summary.fail || 0} · 未执行 ${summary.skipped || 0} · 出错 ${summary.error || 0}。${result.notice || ''}`, { class: 'muted' }));
    const table = el('table', null, { class: 'exec-table' });
    const head = el('tr');
    ['#', '用例', '请求', '结果', 'HTTP', '用时', '差异'].forEach(label => head.append(el('th', label)));
    table.append(head);
    for (const item of result.results || []) {
      const line = el('tr');
      const verdict = el('span', EXEC_LABELS[item.status] || item.status, { class: 'exec-chip exec-' + item.status });
      const diff = (item.mismatched || []).map(part => `${part.field}：期望 ${part.expected} 实际 ${part.actual}`).join('；')
        || (item.error || item.note || '—');
      line.append(el('td', String(item.case_index + 1)), el('td', item.case_title || ''),
                  el('td', item.method + ' ' + item.path), el('td', null, { class: 'exec-cell' }),
                  el('td', item.http_status === null ? '—' : String(item.http_status)),
                  el('td', item.duration_ms + ' ms'), el('td', diff));
      line.children[3].append(verdict);
      table.append(line);
    }
    host.append(table);
  }
  async function loadExecutions(runId) {
    const host = $('exec-history');
    if (!host) return;
    try {
      const data = await api('/api/eval/executions?run_id=' + encodeURIComponent(runId));
      const batches = data.batches || [];
      host.replaceChildren(el('h3', '执行记录 · ' + batches.length + ' 批'));
      if (!batches.length) { host.append(el('p', '还没有执行过。', { class: 'muted' })); return; }
      for (const batch of batches) {
        const item = el('article', null, { class: 'exec-batch' });
        const summary = batch.summary || {};
        item.append(el('p', `${batch.created_at} · ${batch.base_url} · 通过 ${summary.pass || 0} · 失败 ${summary.fail || 0} · 未执行 ${summary.skipped || 0} · 出错 ${summary.error || 0}`, { class: 'muted' }));
        for (const result of batch.results) {
          item.append(el('p', `${result.method} ${result.path} → ${EXEC_LABELS[result.status] || result.status}${result.http_status ? ' · HTTP ' + result.http_status : ''} · ${result.duration_ms} ms${result.error ? ' · ' + result.error : ''}`));
        }
        host.append(item);
      }
    } catch (error) {
      host.replaceChildren(el('p', '执行记录读取失败：' + error.message, { class: 'muted' }));
    }
  }

  function renderRun(record) {
    $('eval-run-card').hidden = false;
    $('eval-run').dataset.runId = record.id;
    const status = $('eval-run-status');
    status.replaceChildren();
    status.append(el('strong', STATUS[record.status] || record.status));
    status.append(el('span', ' · ' + KINDS[record.scope_kind] + '：' + (record.scope_title || record.scope_id)
                     + ' · 生成 ' + record.generator_slot + ' · 用时 ' + Math.round((record.duration_ms || 0) / 1000) + ' 秒',
                     { class: 'muted' }));
    const host = $('eval-run');
    host.replaceChildren();
    if (record.error) host.append(el('p', '失败原因：' + record.error, { class: 'reasons' }));
    if (record.notice) host.append(el('p', record.notice, { class: 'muted' }));
    const cases = (record.cases && record.cases.cases) || [];
    const rows = record.aggregate ? record.aggregate.cases : [];
    const scale = scaleOf(record);
    if (record.aggregate) {
      const judges = record.judgements || [];
      host.append(el('p', '评审模型：' + judges.map(item => item.slot + (item.status === 'completed' ? '' : '（' + item.status + '）')).join('、')
                     + (scale.legacy
                        ? ' · 旧评分细则：每维 0–2 分 · 逐条均分与分歧如下。'
                        : ' · 检查表评分：模型只列出缺口，分数由检查项权重算出（0–5）· 逐条均分与分歧如下。'),
                     { class: 'muted' }));
      if (scale.legacy) {
        host.append(el('p', '这条记录用的是旧评分细则，按 2 分制原样显示（2/2 就是满分）。'
                           + '旧记录与新记录用的不是同一把尺子，不能直接比较；要比请用当前细则重跑一次。',
                        { class: 'reasons' }));
      }
      const flat = record.aggregate.flat_judges || [];
      if (flat.length) {
        host.append(el('p', flat.join('、') + ' 给每一条都打了同一个总分，说明这次评分没有区分度，'
                       + '不代表这批用例质量相同。看分歧与缺陷描述，别只看均分。', { class: 'reasons' }));
      }
      if (record.aggregate.score_note) {
        host.append(el('p', record.aggregate.score_note, { class: 'muted' }));
      }
      if (record.aggregate.mean_overall != null) {
        host.append(el('p', '这批的均分是 ' + record.aggregate.mean_overall + '/' + scale.max
                       + (record.aggregate.spread != null && record.aggregate.spread >= 0.3
                          ? '，最高与最低相差 ' + record.aggregate.spread + ' 分。' : '。'),
                     { class: 'muted', id: 'eval-run-mean' }));
      }
      const weakest = record.aggregate.weakest_index;
      if (weakest != null && rows.length > weakest) {
        const judges = (record.judgements || []).filter(item => item.status === 'completed').length;
        host.append(el('p', (judges > 1 ? '两位评审都认为 #' : '评审认为 #') + (weakest + 1) + ' '
                       + rows[weakest].title + ' 是这批里最弱的。', { class: 'muted' }));
      }
    }
    if (cases.length) {
      const list = el('div', null, { class: 'cases' });
      rows.forEach(row => list.append(caseCard(row, scale)));
      host.append(list);
      const facts = el('section', null, { class: 'facts' });
      const generated = record.cases || {};
      if ((generated.open_questions || []).length) {
        facts.append(el('h3', '模型自己提出的开放问题'));
        const ul = el('ul');
        for (const question of generated.open_questions) ul.append(el('li', question));
        facts.append(ul);
      }
      if ((generated.assumptions || []).length) {
        facts.append(el('h3', '模型自己声明的假设'));
        const ul = el('ul');
        for (const item of generated.assumptions) ul.append(el('li', item));
        facts.append(ul);
      }
      host.append(facts);
    } else if (record.status === 'completed') {
      host.append(el('p', '模型没有返回可用用例。', { class: 'muted' }));
    }
    if (record.status === 'completed') host.append(suggestionBlock(record));
    if (record.status === 'completed' && cases.length) host.append(executionBlock(record));
    if (record.cases && cases.length) {
      const raw = el('details', null, { class: 'raw' });
      raw.append(el('summary', '查看模型原始输出'));
      raw.append(el('pre', JSON.stringify(cases, null, 2)));
      host.append(raw);
    }
    if (record.status === 'completed') {
      const bar = el('div', null, { class: 'actions' });
      const button = el('button', '导出这条记录的报告', { type: 'button', id: 'eval-export-record' });
      button.addEventListener('click', () => exportRecord(record));
      bar.append(button, el('span', '只导出这一条；两批之间的分数不要横向比较。', { class: 'muted' }));
      host.append(bar);
    }
    document.title = (STATUS[record.status] || '') + ' · AI 评测 · 测试实践工作台';
  }


  /* ---- single record report ----------------------------------------- */
  async function exportRecord(record) {
    try {
      const data = await api('/api/eval/runs/' + encodeURIComponent(record.id) + '/report');
      const blob = new Blob([data.markdown], { type: 'text/markdown;charset=utf-8' });
      const link = el('a', '下载 Markdown');
      link.href = URL.createObjectURL(blob);
      link.download = 'ai-case-eval-' + String(data.generated_at || '').slice(0, 10) + '.md';
      const box = el('div', null, { class: 'actions' });
      box.append(link);
      const host = $('eval-run');
      host.append(box);
      box.scrollIntoView({ block: 'nearest' });
      message('报告已生成：' + data.aggregate.case_count + ' 条用例，均分不是准确率。');
    } catch (error) { message('报告没有生成：' + error.message); }
  }

  async function poll(id) {
    clearTimeout(timer);
    try {
      const record = await api('/api/eval/runs/' + encodeURIComponent(id));
      renderRun(record);
      if (record.status === 'completed' || record.status === 'error') {
        busyAll(false);
        message(record.status === 'completed' ? '评测已完成；建议需要你确认后才会入库。' : '评测失败，请看运行结果里的原因。');
        await loadHistory();
        return;
      }
      timer = setTimeout(() => poll(id), 1500);
    } catch (error) {
      busyAll(false);
      failure(error.message);
    }
  }

  function waitFor(id) {
    return new Promise((resolve, reject) => {
      const started = Date.now();
      const step = async () => {
        try {
          const record = await api('/api/eval/runs/' + encodeURIComponent(id));
          if (record.status === 'completed' || record.status === 'error') return resolve(record);
          if (Date.now() - started > 480000) return reject(new Error('等待评测结果超时，请到运行历史里查看。'));
          setTimeout(step, 2000);
        } catch (error) { reject(error); }
      };
      step();
    });
  }

  function renderCompare(result) {
    const host = $('eval-compare');
    host.replaceChildren();
    if (!result) return;
    host.append(el('p', result.notice, { class: 'muted' }));
    const table = el('table', null, { class: 'compare' });
    const head = el('tr');
    head.append(el('th', '指标'),
                el('th', result.a.generator + ' 生成 → ' + result.a.judges.join('/') + ' 评审'),
                el('th', result.b.generator + ' 生成 → ' + result.b.judges.join('/') + ' 评审'),
                el('th', '差值 A−B'));
    table.append(head);
    const row = (label, left, right, delta) => {
      const tr = el('tr');
      tr.append(el('td', label),
                el('td', left == null ? '—' : String(left)),
                el('td', right == null ? '—' : String(right)),
                el('td', delta == null ? '—' : (delta > 0 ? '+' : '') + delta));
      table.append(tr);
    };
    row('用例数', result.a.case_count, result.b.case_count, result.a.case_count - result.b.case_count);
    row('均分', result.a.overall, result.b.overall, result.overall_delta);
    for (const [key, label] of DIMENSIONS) row(label, result.a.dimensions[key], result.b.dimensions[key], result.delta[key]);
    row('需要人工看', result.a.needs_rewrite, result.b.needs_rewrite, result.a.needs_rewrite - result.b.needs_rewrite);
    host.append(table);
    host.append(el('p', '两个方向的用例不是同一批，所以差值说明的是「同一个范围下两种写法在对方眼里的差距」，不是同一个模型的前后对比。',
                   { class: 'muted' }));
  }

  async function pair() {
    failure('');
    message('');
    const a = $('eval-pair-a').value;
    const b = $('eval-pair-b').value;
    busyAll(true);
    $('eval-compare').replaceChildren(el('p', '正在跑两个方向：先 ' + a + ' 生成、' + b + ' 评审，再反过来。两个方向都要跑完才能对比。', { class: 'muted' }));
    try {
      const count = Number($('eval-count').value);
      const first = await api('/api/eval/runs', { scope_kind: kind, scope_id: scopeId, generator: a, judges: [b], count });
      const second = await api('/api/eval/runs', { scope_kind: kind, scope_id: scopeId, generator: b, judges: [a], count });
      const [left, right] = await Promise.all([waitFor(first.id), waitFor(second.id)]);
      if (left.status !== 'completed' || right.status !== 'completed') {
        renderCompare(null);
        failure('有一个方向没有完成：' + (left.error || right.error || '请到运行历史里查看原因'));
        await loadHistory();
        return;
      }
      renderCompare(await api('/api/eval/compare', { run_a: left.id, run_b: right.id }));
      message('双向互审完成：两个方向的分数与差异已列出，差异不是模型排名。');
      await loadHistory();
    } catch (error) {
      failure(error.message);
    } finally {
      busyAll(false);
      pairEligible();
      eligible();
    }
  }

  async function start() {
    failure('');
    message('');
    busyAll(true);
    try {
      const payload = { scope_kind: kind, scope_id: scopeId, generator: $('eval-generator').value,
                        judges: chosenJudges(), count: Number($('eval-count').value) };
      const record = await api('/api/eval/runs', payload);
      renderRun(record);
      message('已提交；生成与评审在后台进行，可以留在这个页面等结果。');
      poll(record.id);
    } catch (error) {
      busyAll(false);
      failure(error.message);
      eligible();
    }
  }

  async function decide(id, action) {
    if (busy) return;
    failure('');
    busyAll(true);
    try {
      const body = action === 'accept' ? { note: '页面确认' } : { note: '页面忽略' };
      const result = await api('/api/eval/suggestions/' + encodeURIComponent(id) + '/' + action, body);
      const current = $('eval-run').dataset.runId;
      // Re-read the run so the suggestion shows its decision, but never replace the
      // confirmation text with the poller's "评测已完成" line.
      if (current) renderRun(await api('/api/eval/runs/' + encodeURIComponent(current)));
      message(action === 'accept' ? (result.notice || '已采纳') : '已忽略这条建议。');
      await loadHistory();
    } catch (error) {
      failure(error.message);
    } finally {
      busyAll(false);
      eligible();
    }
  }

  async function loadHistory() {
    const host = $('eval-history');
    const payload = await api('/api/eval/runs').catch(() => ({ runs: [] }));
    host.replaceChildren();
    if (!(payload.runs || []).length) {
      host.append(el('li', '还没有评测记录。', { class: 'muted' }));
      return;
    }
    for (const run of payload.runs) {
      const item = el('li');
      const button = el('button', null, { type: 'button' });
      button.dataset.run = run.id;
      button.append(el('strong', STATUS[run.status] || run.status));
      button.append(el('span', ' · ' + KINDS[run.scope_kind] + '：' + (run.scope_title || run.scope_id)
                     + ' · ' + run.generator_slot + ' → ' + when(run.created_at)));
      button.addEventListener('click', async () => {
        try {
          const record = await api('/api/eval/runs/' + encodeURIComponent(run.id));
          renderRun(record);
          $('eval-run').dataset.runId = record.id;
          $('eval-run-card').scrollIntoView({ block: 'start' });
        } catch (error) { failure(error.message); }
      });
      item.append(button);
      if (run.error) item.append(el('span', ' · 失败', { class: 'badge warn' }));
      host.append(item);
    }
  }

  function wire() {
    $('eval-scope-kind').addEventListener('change', event => { kind = event.target.value; scopeId = ''; renderScope(); });
    $('eval-generator').addEventListener('change', eligible);
    $('eval-judges').addEventListener('change', eligible);
    $('eval-count').addEventListener('input', eligible);
  $('eval-start').addEventListener('click', start);
    $('eval-ping').addEventListener('click', pingSlots);
    $('eval-pair').addEventListener('click', pair);
    $('eval-pair-a').addEventListener('change', pairEligible);
    $('eval-pair-b').addEventListener('change', pairEligible);
  }

  function pingLine(slot, state, detail) {
    const line = el('p', null, { class: 'ping-line ping-' + state });
    line.append(el('strong', slot.label + ' · ' + slot.model));
    line.append(el('span', ' · ' + detail));
    return line;
  }

  async function pingSlots() {
    const box = $('eval-ping-result');
    box.replaceChildren();
    const hint = $('eval-ping-hint');
    const chosen = [$('eval-generator').value, ...chosenJudges()].filter((id, index, all) => all.indexOf(id) === index);
    if (!chosen.length) { hint.textContent = '先选择生成或评审模型。'; return; }
    $('eval-ping').disabled = true;
    hint.textContent = '正在逐个测试……';
    let ok = 0;
    for (const id of chosen) {
      const slot = models.find(item => item.id === id) || { label: id, model: id };
      box.append(pingLine(slot, 'wait', '测试中'));
      const line = box.lastChild;
      try {
        const data = await api('/api/eval/models/' + encodeURIComponent(id) + '/ping');
        ok += 1;
        line.className = 'ping-line ping-ok';
        line.replaceChildren(el('strong', slot.label + ' · ' + data.model),
          el('span', ' · 可用 · ' + data.duration_ms + ' ms · thinking=' + data.thinking +
                     ' · 回复：' + (data.text || '')));
      } catch (error) {
        line.className = 'ping-line ping-fail';
        line.replaceChildren(el('strong', slot.label + ' · ' + slot.model), el('span', ' · 失败：' + error.message));
      }
    }
    $('eval-ping').disabled = false;
    hint.textContent = ok === chosen.length
      ? '全部可用。连通性正常不代表评分可靠，仍要看评审结论。'
      : '有 ' + (chosen.length - ok) + ' 个槽位不可用；先修好再开始，否则会白花调用费。';
  }

  async function boot() {
    wire();
    try {
      fillModels(await api('/api/eval/models'));
      await loadScopes();
      await loadHistory();
    } catch (error) {
      failure('评测服务暂时不可用：' + error.message);
      $('eval-notice').textContent = '先运行 python -m back.tools.upgrade_eval --database <path> 安装评测扩展。';
    }
  }

  boot();
})();
