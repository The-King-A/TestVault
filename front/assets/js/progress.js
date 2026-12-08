'use strict';
(() => {
  const app = document.querySelector('#app');
  const error = document.querySelector('#error');
  // Three surfaces, three separate counts. Never summed into one "learning count":
  // a 打卡 and a 提交 are different acts.
  const groups = [
    ['知识学习', [
      ['active_knowledge_count', '当前活跃知识', '当前未归档的知识数量。'],
      ['learned_active_count', '活跃知识中已学', '当前活跃知识中，个人状态为 learned 的数量；已学是自己设置的状态。'],
      ['study_event_count', '历史打卡次数', '所有历史打卡次数，包含后来归档的知识。'],
      ['study_day_count', '打卡天数', '有打卡记录的不同学习日期数量。']
    ]],
    ['答题练习', [
      ['submission_count', '历史提交次数', '所有历史答题提交次数，包含后来归档的题目。'],
      ['submitted_question_count', '曾提交的题目', '曾经提交过答案的不同题目数量，包含后来归档的题目。'],
      ['latest_self_check_complete_count', '最新提交自查勾全', '每道题最新提交中，自查已全部勾选的题数，包含后来归档的题目。'],
      ['never_submitted_draft_count', '仅保存草稿的题目', '已保存草稿、但从未存在提交记录的题数，包含后来归档的题目。'],
      ['journal_count', '写过练习记录', '写过练习过程记录（思路、疑问、待核对点）的题目数。']
    ]],
    ['项目教学', [
      ['project_started_count', '已开始的任务', '有草稿、提交或完成记录的项目任务数。'],
      ['project_completed_count', '已完成自查的任务', '当前状态为已完成的项目任务数；完成要求步骤与必填练习齐全。'],
      ['project_submission_count', '提交练习次数', '项目任务里每次「提交练习」都算一次，包含中途提交。'],
      ['project_task_submitted_count', '提交过的任务', '至少提交过一次练习的不同项目任务数。']
    ]],
    ['活动节奏', [
      ['active_day_count', '活跃天数', '三类学习中任意一类有活动的日期数量；跨类统计的是天数，不是次数。'],
      ['streak_day_count', '连续学习天数', '从今天（今天还没有活动则从昨天）向前连续有活动的天数。']
    ]]
  ];
  const metrics = groups.flatMap(([, list]) => list);
  const KIND = {knowledge: '知识学习', practice: '答题练习', journal: '练习记录', project: '项目教学'};
  const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const isDate = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value;
  const isCount = value => Number.isSafeInteger(value) && value >= 0;
  const when = value => {
    const text = String(value || '');
    if (!Number.isFinite(Date.parse(text))) return text;
    return new Date(text).toLocaleString('zh-CN', {hour12: false});
  };
  function validDay(day, index, today) {
    return isObject(day) && isDate(day.date) && isCount(day.study_event_count) && isCount(day.submission_count) &&
      isCount(day.project_submission_count) && isCount(day.journal_count) && isCount(day.total) &&
      Date.parse(day.date) === Date.parse(today) - (13 - index) * 86400000;
  }
  function validTimeline(entry) {
    return isObject(entry) && typeof entry.at === 'string' && Number.isFinite(Date.parse(entry.at)) &&
      typeof entry.kind === 'string' && KIND[entry.kind] !== undefined && isDate(entry.date) &&
      typeof entry.title === 'string' && typeof entry.detail === 'string' && typeof entry.href === 'string' &&
      entry.href.startsWith('/');
  }
  function validStats(data) {
    return isObject(data) && isDate(data.today) && isObject(data.summary) &&
      metrics.every(([key]) => isCount(data.summary[key])) && Array.isArray(data.days) && data.days.length === 14 &&
      data.days.every((day, index) => validDay(day, index, data.today)) &&
      isObject(data.learning) && typeof data.learning.available === 'boolean' &&
      Array.isArray(data.timeline) && data.timeline.every(validTimeline);
  }
  function validExport(data) {
    return isObject(data) && data.format_version === 3 && data.timezone === 'Asia/Shanghai' &&
      typeof data.exported_at === 'string' && Number.isFinite(Date.parse(data.exported_at)) &&
      /(?:Z|[+-]\d{2}:\d{2})$/.test(data.exported_at) && typeof data.notice === 'string' && validStats(data.stats) &&
      ['knowledge', 'learning_records', 'study_events', 'questions', 'drafts', 'submissions', 'daily_plans', 'catalog_links', 'journals', 'project_progress', 'project_plans']
        .every(key => Array.isArray(data[key]));
  }
  function element(tag, text, parent) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (parent) parent.append(node);
    return node;
  }
  async function request(path) {
    const response = await fetch(path, {cache: 'no-store'});
    let data;
    try { data = await response.json(); }
    catch { throw new Error('服务返回的数据无法解析，请重试。'); }
    if (!response.ok) throw new Error(isObject(data) && typeof data.error === 'string' ? data.error : '请求失败，请重试。');
    return data;
  }
  function downloadJSON(data) {
    const blob = new Blob([JSON.stringify(data, null, 2)], {type: 'application/json;charset=utf-8'});
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'study-records-' + data.stats.today + '.json';
    document.body.append(anchor);
    try { anchor.click(); }
    finally { anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
  }
  function exportSection() {
    const section = element('section', undefined, app);
    element('h2', '下载个人学习记录', section);
    element('p', '导出由服务在同一读事务中生成的统计与学习记录，包含归档项、提交时的题目和知识快照，以及项目教学的进度与提交历史。此文件用于阅读核对，不是数据库恢复文件。', section);
    const button = element('button', '下载 JSON', section);
    button.id = 'download-records'; button.type = 'button';
    const status = element('p', '', section); status.setAttribute('role', 'status');
    const exportError = element('p', '', section); exportError.id = 'export-error'; exportError.setAttribute('role', 'alert');
    button.addEventListener('click', async () => {
      button.disabled = true; status.textContent = '正在准备导出……'; exportError.textContent = '';
      try {
        const data = await request('/api/study/export');
        if (!validExport(data)) throw new Error('服务返回的学习记录格式无效，请重试。');
        downloadJSON(data); status.textContent = '下载已准备，请查看浏览器下载记录。';
      } catch (failure) {
        status.textContent = ''; exportError.textContent = '导出失败：' + failure.message;
      } finally { button.disabled = false; }
    });
  }
  function todaySection(data, ready) {
    const last = data.days[data.days.length - 1];
    const section = element('section', undefined, ready); section.id = 'today-summary';
    element('h2', '今天（' + last.date + '）', section);
    const list = element('ul', undefined, section);
    const parts = [
      ['知识学习打卡', last.study_event_count, '次'],
      ['答题提交', last.submission_count, '次'],
      ['项目练习提交', last.project_submission_count, '次'],
      ['练习记录', last.journal_count, '条']
    ];
    for (const [label, count, unit] of parts) {
      const item = element('li', label + '：', list);
      const value = element('strong', String(count), item); value.dataset.today = label;
      element('span', ' ' + unit, item);
    }
  }
  function groupsSection(data, ready) {
    const section = element('section', undefined, ready); section.id = 'metric-groups';
    element('h2', '分类统计与口径', section);
    element('p', '三类学习分开计数，不相加：一次打卡和一次提交不是同一件事。跨类只统计「天数」。', section);
    for (const [name, list] of groups) {
      const block = element('article', undefined, section); block.className = 'metric-group';
      element('h3', name, block);
      const dl = element('dl', undefined, block);
      for (const [key, label, explanation] of list) {
        element('dt', label, dl);
        const detail = element('dd', undefined, dl);
        const count = element('strong', String(data.summary[key]), detail); count.dataset.metric = key;
        element('p', explanation, detail);
      }
    }
    if (!data.learning.available) {
      const note = element('p', '项目教学数据尚未启用（未执行学习扩展升级），因此项目相关计数显示为 0，而不是真实为 0。', section);
      note.id = 'learning-unavailable'; note.className = 'notice';
    }
  }
  function timelineSection(data, ready) {
    const section = element('section', undefined, ready); section.id = 'timeline';
    element('h2', '最近活动（最多 ' + 30 + ' 条）', section);
    if (!data.timeline.length) {
      element('p', '还没有任何学习活动。到知识学习打卡、答题练习提交，或完成一次项目练习后，这里会按时间倒序列出。', section);
      return;
    }
    const list = element('ol', undefined, section); list.className = 'timeline';
    for (const entry of data.timeline) {
      const item = element('li', undefined, list); item.dataset.kind = entry.kind;
      const badge = element('span', KIND[entry.kind], item); badge.className = 'timeline-kind';
      const link = element('a', entry.title, item);
      link.href = entry.href;
      element('p', entry.detail + ' · ' + when(entry.at), item);
    }
  }
  function daysSection(data, ready) {
    const section = element('section', undefined, ready);
    element('h2', '最近 14 天', section);
    element('p', '日期按上海时区展示：打卡使用打卡日期，答题提交与项目提交使用提交时间换算日期。无活动的日期显示 0，历史总量包含窗口外记录。', section);
    const hint = element('p', '表格可左右滑动查看全部列。', section); hint.className = 'table-hint';
    const scroll = element('div', undefined, section); scroll.className = 'table-scroll';
    const table = element('table', undefined, scroll); table.id = 'days';
    element('caption', '每日打卡、答题提交、项目提交与练习记录', table);
    const head = element('tr', undefined, element('thead', undefined, table));
    for (const label of ['日期', '打卡', '答题提交', '项目提交', '练习记录', '合计']) {
      const th = element('th', label, head); th.scope = 'col';
    }
    const body = element('tbody', undefined, table);
    for (const day of data.days) {
      const row = element('tr', undefined, body);
      const date = element('th', day.date, row); date.scope = 'row';
      for (const value of [day.study_event_count, day.submission_count, day.project_submission_count, day.journal_count, day.total]) {
        element('td', String(value), row);
      }
    }
  }
  function render(data) {
    app.replaceChildren();
    const ready = element('div', undefined, app); ready.id = 'progress-ready';
    element('p', '统计日期：' + data.today + ' · Asia/Shanghai', ready);
    const notice = element('p', '这里只记录已经发生的行为。自查勾全不等于答案正确；已学是自己设置的状态。', ready); notice.className = 'notice';
    const {summary} = data;
    if (summary.study_event_count === 0 && summary.submission_count === 0 && summary.project_submission_count === 0 &&
        summary.journal_count === 0 && summary.never_submitted_draft_count === 0 && summary.learned_active_count === 0) {
      const empty = element('p', '还没有学习打卡、答题提交或项目练习记录。可返回知识学习打卡、到答题练习保存答案，或在项目教学里提交一次练习。', ready); empty.id = 'empty-progress';
    }
    todaySection(data, ready);
    groupsSection(data, ready);
    timelineSection(data, ready);
    daysSection(data, ready);
    exportSection();
  }
  async function load() {
    error.textContent = ''; app.replaceChildren(); app.setAttribute('aria-busy', 'true');
    const loading = element('p', '正在读取学习记录……', app); loading.id = 'progress-loading'; loading.setAttribute('role', 'status');
    try {
      const data = await request('/api/study/stats');
      if (!validStats(data)) throw new Error('服务返回的统计格式无效，请重试。');
      render(data);
    } catch (failure) {
      app.replaceChildren(); error.textContent = '读取学习记录失败：' + failure.message;
      const retry = element('button', '重试', app); retry.id = 'retry-stats'; retry.type = 'button'; retry.addEventListener('click', load);
    } finally { app.setAttribute('aria-busy', 'false'); }
  }
  load();
})();
