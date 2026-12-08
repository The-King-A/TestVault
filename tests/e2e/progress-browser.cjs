const path = require('node:path'), assert = require('node:assert/strict'), fs = require('node:fs');
const {spawn} = require('node:child_process'), {once} = require('node:events'), readline = require('node:readline');
const ROOT = path.resolve(__dirname, '../..');
const {chromium} = require(path.join(ROOT, '.tools/node_modules/playwright'));
(async () => {
  const child = spawn(path.join(ROOT, '.venv/Scripts/python.exe'), [path.join(__dirname, 'study_browser_server.py')], {cwd: ROOT, stdio: ['pipe', 'pipe', 'pipe']});
  const exited = once(child, 'exit');
  let browser, directory, stderr = '';
  child.stderr.on('data', data => stderr += data);
  const lines = readline.createInterface({input: child.stdout});
  try {
    const [line] = await Promise.race([once(lines, 'line'), exited.then(() => {throw Error(stderr);})]);
    const host = JSON.parse(line), url = host.url;
    directory = host.directory;
    assert(host.temporary); assert.notEqual(new URL(url).port, '8765');
    browser = await chromium.launch({executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
    const p = await browser.newPage(); p.setDefaultTimeout(5000);
    await p.addInitScript(() => {
      window.objectURLs = {created: 0, revoked: 0};
      const create = URL.createObjectURL.bind(URL), revoke = URL.revokeObjectURL.bind(URL);
      URL.createObjectURL = blob => {window.objectURLs.created++; return create(blob);};
      URL.revokeObjectURL = url => {window.objectURLs.revoked++; return revoke(url);};
    });
    const errors = [], downloads = [];
    p.on('pageerror', e => errors.push(e.message)); p.on('download', d => downloads.push(d));
    const get = async route => {const r = await p.request.get(url + route); assert.equal(r.status(), 200, await r.text()); return r.json();};
    const post = async (route, data) => {const r = await p.request.post(url + route, {data}); assert(r.ok(), await r.text()); return r.json();};
    // Empty real SQLite, then create evidence through actual HTTP write services.
    await p.goto(url + '/progress.html'); await p.locator('#progress-ready').waitFor();
    assert(await p.locator('#empty-progress').isVisible());
    const boot = await get('/api/study'), kid = boot.knowledge[0].id;
    await post('/api/study/knowledge/' + kid + '/record', {expected_version: 0, state: 'learned', flags: [], note: 'personal'});
    await post('/api/study/knowledge/' + kid + '/learned', {});
    const q = await post('/api/practice/questions', {expected_version: 0, status: 'published', title: 'Progress browser evidence', prompt: 'Explain evidence', knowledge_ids: [kid], reference_answer: 'Reference', explanation: 'Check facts', rubric: ['First', 'Second'], hints: [], mistakes: []});
    await post('/api/practice/questions/' + q.id + '/submit', {expected_version: 0, question_version: 1, answer: 'My answer', self_checks: [0, 1]});
    await post('/api/practice/questions/' + q.id + '/journal', {expected_version: 0, note: '先拆规则，库存边界待核对'});
    // Project teaching is the third surface: a real task submission must show up too.
    const learning = await get('/api/learning'), task = learning.catalog.tasks[0];
    await post('/api/learning/tasks/' + task.id, {expected_version: 0, draft: Object.fromEntries(task.exercises.map(e => [e.id, 'project evidence'])),
      checked_steps: [], status: 'in_progress', deferred_until: null, submit: true});
    await p.reload(); await p.locator('#progress-ready').waitFor();
    const stats = await get('/api/study/stats');
    for (const [key, count] of Object.entries(stats.summary)) assert.equal(await p.locator('[data-metric="' + key + '"]').innerText(), String(count));
    // Three surfaces are counted separately and never summed.
    assert.equal(stats.summary.study_event_count, 1);
    assert.equal(stats.summary.submission_count, 1);
    assert.equal(stats.summary.journal_count, 1);
    assert.equal(stats.summary.project_submission_count, 1);
    assert.equal(stats.summary.project_task_submitted_count, 1);
    assert.equal(stats.summary.project_completed_count, 0);
    assert.equal(await p.locator('.metric-group').count(), 4);
    assert.equal(await p.locator('[data-metric]').count(), Object.keys(stats.summary).length);
    const last = stats.days[stats.days.length - 1];
    for (const [label, value] of [['知识学习打卡', last.study_event_count], ['答题提交', last.submission_count],
      ['项目练习提交', last.project_submission_count], ['练习记录', last.journal_count]]) {
      assert.equal(await p.locator('[data-today="' + label + '"]').innerText(), String(value));
    }
    const kinds = new Set(await p.locator('#timeline li').evaluateAll(nodes => nodes.map(n => n.dataset.kind)));
    assert.deepEqual([...kinds].sort(), ['journal', 'knowledge', 'practice', 'project']);
    assert.equal(await p.locator('#timeline li').count(), stats.timeline.length);
    assert.equal(await p.locator('#days thead th').count(), 6);
    assert.equal(await p.locator('#days tbody tr').count(), 14);
    assert.equal((await p.locator('#days tbody tr').last().innerText()).split('\t').length, 6);
    assert((await p.locator('main').innerText()).includes('自查勾全不等于答案正确'));
    assert((await p.locator('main').innerText()).includes('已学是自己设置的状态'));
    const download = p.waitForEvent('download'); await p.click('#download-records'); const file = await download;
    assert.equal(file.suggestedFilename(), 'study-records-' + stats.today + '.json');
    const exported = JSON.parse(fs.readFileSync(await file.path(), 'utf8'));
    assert.deepEqual(exported.stats, stats); assert.equal(exported.submissions.length, 1);
    assert.equal(exported.format_version, 3);
    assert.equal(exported.project_progress.length, 1); assert.equal(exported.project_progress[0].task_id, task.id);
    assert.deepEqual(exported.submissions, (await get('/api/study/export')).submissions);
    assert.equal(exported.journals.length, 1);
    await p.waitForFunction(() => window.objectURLs.created === 1 && window.objectURLs.revoked === 1);
    // Browser fault injection is explicitly separate from the real SQLite evidence above.
    for (const fault of [{status: 500, json: {error: 'Export temporarily unavailable'}}, {status: 200, body: '{broken', contentType: 'application/json'}, {status: 200, json: null}, {status: 200, json: []}, {status: 200, json: {}}]) {
      await p.route('**/api/study/export', r => r.fulfill(fault));
      const previous = downloads.length; await p.click('#download-records');
      await p.locator('#export-error').filter({hasText: '导出失败'}).waitFor();
      assert.equal(downloads.length, previous);
      assert.equal(await p.evaluate(() => window.objectURLs.created), 1, 'failure must not create a Blob URL');
      assert(await p.locator('#download-records').isEnabled());
      assert(await p.locator('#progress-ready').isVisible()); await p.unroute('**/api/study/export');
    }
    const again = p.waitForEvent('download'); await p.click('#download-records'); await again;
    await p.route('**/api/study/stats', r => r.fulfill({status: 500, json: {error: '<img src=x onerror=alert(1)> unavailable'}}));
    await p.reload(); await p.locator('#retry-stats').waitFor();
    assert.equal(await p.locator('[data-metric]').count(), 0); assert.equal(await p.locator('#error img').count(), 0);
    assert((await p.locator('#error').innerText()).includes('<img'));
    await p.unroute('**/api/study/stats'); await p.click('#retry-stats'); await p.locator('#progress-ready').waitFor();
    await p.route('**/api/study/stats', r => r.fulfill({status: 200, json: {today: stats.today, summary: {}, days: []}}));
    await p.reload(); await p.locator('#retry-stats').waitFor();
    assert.equal(await p.locator('[data-metric]').count(), 0);
    assert((await p.locator('#error').innerText()).includes('统计格式无效'));
    await p.unroute('**/api/study/stats'); await p.click('#retry-stats'); await p.locator('#progress-ready').waitFor();
    // Malformed variants of the new sections must be rejected, not half-rendered.
    for (const broken of [
      {today: stats.today, summary: stats.summary, days: stats.days, learning: {available: 'yes'}, timeline: []},
      {today: stats.today, summary: stats.summary, days: stats.days, learning: {available: true}, timeline: [{at: 'nope'}]},
      {today: stats.today, summary: stats.summary, days: stats.days.slice(0, 13), learning: {available: true}, timeline: []}
    ]) {
      await p.route('**/api/study/stats', r => r.fulfill({status: 200, json: broken}));
      await p.reload(); await p.locator('#retry-stats').waitFor();
      assert.equal(await p.locator('[data-metric]').count(), 0);
      assert((await p.locator('#error').innerText()).includes('统计格式无效'));
      await p.unroute('**/api/study/stats');
    }
    let release;
    const blocked = new Promise(resolve => release = resolve);
    await p.route('**/api/study/stats', async r => {await blocked; await r.continue();});
    await p.reload({waitUntil: 'domcontentloaded'}); await p.locator('#progress-loading').waitFor();
    assert.equal(await p.locator('[data-metric]').count(), 0); release(); await p.locator('#progress-ready').waitFor(); await p.unroute('**/api/study/stats');
    await p.setViewportSize({width: 390, height: 844}); assert(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await p.locator('nav a[href="/study.html"]').click(); await p.locator('#study-ready').waitFor();
    await p.locator('nav a[href="/progress.html"]').click(); await p.locator('#progress-ready').waitFor();
    await p.locator('nav a[href="/practice.html"]').click(); await p.locator('#practice-ready').waitFor();
    await p.locator('nav a[href="/progress.html"]').click(); await p.locator('#progress-ready').waitFor();
    assert.deepEqual(errors, []);
    console.log('B Task2 browser PASS: three-surface statistics (knowledge/practice/project/journal), timeline, 14-day table, export v3, injected loading/error/retry/malformed payloads; navigation/mobile; pageErrors=[]; random port ' + new URL(url).port);
  } finally {
    if (browser) await browser.close(); lines.close(); child.stdin.end();
    await Promise.race([exited, new Promise((_, reject) => {const timer = setTimeout(() => {child.kill(); reject(Error('helper cleanup timeout'));}, 7000); timer.unref();})]);
    if (directory) assert(!fs.existsSync(directory), 'temporary directory cleaned');
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
