'use strict';
(() => {
  const root = document.querySelector('#home-app');
  const message = document.querySelector('#message');
  const error = document.querySelector('#error');
  const labels = {not_started: '未开始', in_progress: '练习中', completed: '已完成自查'};

  function el(tag, text, attrs = {}) {
    const node = document.createElement(tag);
    if (text !== null) node.textContent = text;
    for (const [key, value] of Object.entries(attrs)) {
      if (key === 'class') node.className = value;
      else node.setAttribute(key, value);
    }
    return node;
  }
  function add(parent, ...children) { parent.append(...children.filter(Boolean)); return parent; }
  function link(text, href, cls) { return el('a', text, {href, ...(cls ? {class: cls} : {})}); }
  function panel(title, cls) { return add(el('section', null, {class: 'card' + (cls ? ' ' + cls : '')}), el('h2', title)); }
  function badge(status) { return el('span', labels[status] || status, {class: 'badge status-' + status}); }
  function empty(text) { return el('p', text, {class: 'muted empty'}); }
  function number(value) { return el('strong', String(value), {class: 'stat-value'}); }
  function when(value) { return String(value || '').replace('T', ' ').slice(0, 16); }

  async function fetchJson(path) {
    let response;
    try { response = await fetch(path, {headers: {'Accept': 'application/json'}}); }
    catch (e) { throw Error('无法连接本地服务，请确认学习服务正在运行。'); }
    let body;
    try { body = await response.json(); } catch (e) { throw Error('服务返回的内容无法解析，请刷新重试。'); }
    if (!response.ok) throw Error(body && body.error ? body.error : '读取数据失败（' + response.status + '）。');
    return body;
  }

  function statCard(label, value, note) {
    const card = el('div', null, {class: 'stat'});
    add(card, number(value), el('span', label, {class: 'stat-label'}), note ? el('span', note, {class: 'muted stat-note'}) : null);
    return card;
  }

  function hero(learning, study, practice) {
    const tasks = learning.catalog.tasks;
    const done = tasks.filter(t => learning.progress[t.id].status === 'completed').length;
    const learned = study.knowledge.filter(k => (study.records[k.id] || {}).state && study.records[k.id].state !== 'not_started').length;
    const submissions = practice.submissions.length + Object.values(learning.progress).reduce((sum, p) => sum + (p.history || []).length, 0);
    const band = el('section', null, {class: 'hero'});
    const copy = el('div', null, {class: 'hero-copy'});
    add(copy, el('p', '从读懂需求，到完成一次可回看的练习', {class: 'eyebrow'}),
      el('p', '把测试知识变成能交付的判断', {class: 'hero-title'}),
      el('p', '16 条知识、16 道场景题、6 个阶段项目。先看今天做什么，再写自己的判断，最后用参考思路和自查清单回看。', {class: 'hero-lead'}));
    const next = tasks.find(t => learning.plan.task_ids.includes(t.id) && learning.progress[t.id].status !== 'completed')
      || tasks.find(t => learning.progress[t.id].status !== 'completed') || tasks[0];
    const actions = el('div', null, {class: 'hero-actions'});
    const cont = link('继续学习 · ' + next.title, '/learning.html#task/' + encodeURIComponent(next.id), 'button primary');
    cont.id = 'hero-continue';
    add(actions, cont, link('直接答题', '/practice.html', 'button'), link('浏览知识', '/study.html', 'button'));
    add(copy, actions);
    const panelStats = el('div', null, {class: 'hero-stats'});
    const cards = [
      ['项目阶段', done + ' / ' + tasks.length, 'stat-tasks'],
      ['知识已学', learned + ' / ' + study.knowledge.length, 'stat-knowledge'],
      ['练习提交', String(submissions), 'stat-submissions'],
      ['今日学习', study.today_studied.length + ' 条', 'stat-today']
    ];
    for (const [label, value, id] of cards) {
      const card = el('div', null, {class: 'stat'});
      const strong = number(value);
      strong.id = id;
      add(card, strong, el('span', label, {class: 'stat-label'}));
      panelStats.append(card);
    }
    add(band, copy, panelStats);
    return band;
  }

  function todayCard(learning) {
    const card = panel('今天，先做这一小步', 'today');
    card.id = 'today-card';
    add(card, el('p', learning.today + ' · ' + (learning.plan.version > 0 ? '手动清单' : '自动推荐') + ' · 最多 3 项', {class: 'muted'}));
    const list = el('div', null, {id: 'today-list'});
    if (!learning.plan.task_ids.length) add(list, empty('今日清单为空。可以到项目教学页自己挑选任务。'));
    for (const id of learning.plan.task_ids) {
      const task = learning.catalog.tasks.find(t => t.id === id);
      if (!task) continue;
      const row = el('div', null, {class: 'row'});
      add(row, link(task.title, '/learning.html#task/' + encodeURIComponent(id)), badge(learning.progress[id].status),
        el('span', task.phase + ' · 约 ' + task.estimated_minutes + ' 分钟', {class: 'muted row-meta'}));
      list.append(row);
    }
    add(card, list, el('div', null, {class: 'actions'}, link('调整今日清单', '/learning.html#home', 'button secondary')));
    return card;
  }

  function routeCard(learning) {
    const card = panel('项目路线 · 六个阶段', 'route');
    card.id = 'route-card';
    add(card, el('p', learning.catalog.project.summary || '', {class: 'muted'}));
    const list = el('ol', null, {class: 'route-list', id: 'route-list'});
    let previous = '';
    for (const task of learning.catalog.tasks) {
      const status = learning.progress[task.id].status;
      const repeated = task.phase === previous;
      previous = task.phase;
      const item = el('li', null, {'data-task': task.id});
      if (repeated) item.setAttribute('aria-label', task.phase + ' · 继续'); else item.classList.add('phase-start');
      add(item, el('span', repeated ? '' : task.phase, {class: 'route-phase'}), add(el('h3'), link(task.title, '/learning.html#task/' + encodeURIComponent(task.id))), badge(status),
        status === 'completed' ? link('练习回顾', '/learning.html#review/' + encodeURIComponent(task.id), 'quiet-link') : null);
      list.append(item);
    }
    add(card, list);
    return card;
  }

  function activityCard(learning, practice) {
    const card = panel('最近活动', 'activity');
    card.id = 'activity-card';
    const events = [];
    for (const task of learning.catalog.tasks) {
      for (const entry of learning.progress[task.id].history || []) {
        events.push({at: entry.at, title: task.title, kind: '项目练习提交', href: '/learning.html#review/' + encodeURIComponent(task.id)});
      }
    }
    const titles = new Map(practice.questions.map(q => [q.id, q.title]));
    for (const submission of practice.submissions) {
      events.push({at: submission.at, title: titles.get(submission.question_id) || submission.question_id, kind: '答题提交', href: '/practice.html'});
    }
    events.sort((a, b) => String(b.at).localeCompare(String(a.at)));
    const list = el('ul', null, {class: 'activity-list', id: 'recent-activity'});
    if (!events.length) add(card, empty('还没有提交记录。先去写一次练习，提交后会出现在这里。'));
    for (const event of events.slice(0, 8)) {
      const item = el('li');
      add(item, add(el('p'), link(event.title, event.href)), el('span', event.kind + ' · ' + when(event.at), {class: 'muted'}));
      list.append(item);
    }
    add(card, list);
    return card;
  }

  function quickCard(study, practice) {
    const card = panel('快速进入');
    const grid = el('div', null, {class: 'quick-grid', id: 'quick-links'});
    const entries = [
      ['知识学习', '/study.html', study.knowledge.length + ' 条知识，含正文、示例与易错点'],
      ['答题练习', '/practice.html', practice.questions.length + ' 道场景题，写完可对照参考'],
      ['项目教学', '/learning.html', '六个阶段任务，完成后可回顾与重练'],
      ['学习记录', '/progress.html', '近 14 天学习与提交统计']
    ];
    for (const [title, href, note] of entries) {
      const box = el('div', null, {class: 'quick'});
      add(box, add(el('h3'), link(title, href)), el('p', note, {class: 'muted'}));
      grid.append(box);
    }
    add(card, grid);
    return card;
  }

  function render(learning, study, practice) {
    root.replaceChildren();
    add(root, hero(learning, study, practice));
    const grid = el('div', null, {class: 'grid'});
    const left = el('div', null, {class: 'column'});
    const right = el('div', null, {class: 'column'});
    add(left, todayCard(learning), routeCard(learning));
    add(right, activityCard(learning, practice), quickCard(study, practice));
    add(grid, left, right);
    add(root, grid);
  }

  async function start() {
    try {
      const [learning, study, practice] = await Promise.all([
        fetchJson('/api/learning'), fetchJson('/api/study'), fetchJson('/api/practice')
      ]);
      render(learning, study, practice);
    } catch (e) {
      root.replaceChildren();
      add(root, el('p', e.message, {class: 'body-copy'}),
        el('p', null, {class: 'muted'}),
        link('刷新重试', '/home.html', 'button'));
    }
  }
  start();
})();
