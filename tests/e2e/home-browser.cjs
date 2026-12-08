const path = require('node:path'), assert = require('node:assert/strict'), fs = require('node:fs');
const {spawn} = require('node:child_process'), {once} = require('node:events'), readline = require('node:readline');
const ROOT = path.resolve(__dirname, '../..');
const {chromium} = require(path.join(ROOT, '.tools/node_modules/playwright'));

(async () => {
  const server = spawn(path.join(ROOT, '.venv/Scripts/python.exe'), [path.join(__dirname, 'study_browser_server.py')], {cwd: ROOT, stdio: ['pipe', 'pipe', 'pipe']});
  const exited = once(server, 'exit');
  let browser, directory, stderr = '';
  server.stderr.on('data', value => stderr += value);
  const lines = readline.createInterface({input: server.stdout});
  try {
    const [line] = await Promise.race([once(lines, 'line'), exited.then(([code]) => { throw Error('helper exited ' + code + ' ' + stderr); })]);
    const host = JSON.parse(line); directory = host.directory; const url = host.url;
    assert(host.temporary); assert.notEqual(new URL(url).port, '8765');
    browser = await chromium.launch({executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    page.setDefaultTimeout(8000);
    const errors = []; page.on('pageerror', e => errors.push(e.message));

    await page.goto(url + '/home.html');
    await page.locator('#hero-continue').waitFor();
    assert.equal(await page.locator('nav a[href="/home.html"]').getAttribute('aria-current'), 'page');
    assert.equal(await page.locator('#hero-continue').getAttribute('href'), '/learning.html#task/T01');
    assert.equal((await page.locator('#stat-tasks').innerText()).trim(), '0 / 6');
    assert.equal((await page.locator('#stat-knowledge').innerText()).trim(), '0 / 16');
    assert.equal((await page.locator('#stat-submissions').innerText()).trim(), '0');
    assert.equal((await page.locator('#stat-today').innerText()).trim(), '0 条');
    assert.equal(await page.locator('#route-list [data-task]').count(), 6);
    assert.ok(await page.locator('#today-list .row').count() >= 1);
    assert.equal(await page.locator('#quick-links .quick').count(), 4);
    assert.equal(await page.locator('#recent-activity li').count(), 0, 'no submissions yet');

    const learning = await (await page.request.get(url + '/api/learning')).json();
    const task = learning.catalog.tasks[0];
    const draft = {E1: '首页验证：先把未定义内容写成待澄清，再按四类输入划分。', E2: '退款、超时、并发：都标为待澄清，不编造业务结论。'};
    for (const exercise of task.exercises) draft[exercise.id] = draft[exercise.id] || '补充说明';
    const done = await page.request.post(url + '/api/learning/tasks/' + task.id, {
      data: {expected_version: learning.progress[task.id].version, draft, checked_steps: task.steps.map(s => s.id), status: 'completed', deferred_until: null, submit: true}
    });
    assert.equal(done.status(), 200);

    await page.reload();
    await page.locator('#hero-continue').waitFor();
    assert.equal((await page.locator('#stat-tasks').innerText()).trim(), '1 / 6');
    assert.equal((await page.locator('#stat-submissions').innerText()).trim(), '1');
    assert.equal(await page.locator('#recent-activity li').count(), 1);
    assert((await page.locator('#recent-activity').innerText()).includes(task.title));

    await page.goto(url + '/learning.html#task/' + task.id);
    await page.locator('#task-editor[data-task="' + task.id + '"]').waitFor();
    assert.equal(await page.locator('#task-editor').getAttribute('data-readonly'), 'true');
    assert.equal(await page.locator('#save-task').count(), 0);
    assert.equal(await page.locator('#complete-task').count(), 0);
    assert.equal(await page.locator('#defer-date').count(), 0);
    assert(await page.locator('[data-exercise="E1"]').isDisabled());
    assert(await page.locator('[data-step]').first().isDisabled());
    assert((await page.locator('#readonly-note').innerText()).includes('重新练习'));

    await page.goto(url + '/home.html');
    await page.locator('#route-list a[href="/learning.html#review/' + task.id + '"]').click();
    await page.locator('#review-view').waitFor();
    const review = await page.locator('#review-answers').innerText();
    assert(review.includes('退款、超时、并发'));
    assert.equal(await page.locator('#review-history details').count(), 1);
    assert.equal(await page.locator('#review-reference').getAttribute('open'), null, 'reference stays collapsed');
    assert((await page.locator('#review-status').innerText()).includes('已完成自查'));

    await page.locator('#review-history summary').first().click();
    assert((await page.locator('#review-history').innerText()).includes('退款、超时、并发'));

    page.once('dialog', dialog => dialog.accept());
    await page.click('#restart-task');
    await page.locator('#task-editor[data-task="' + task.id + '"]').waitFor();
    const progress = await (await page.request.get(url + '/api/learning')).json();
    assert.equal(progress.progress[task.id].status, 'in_progress');
    assert.equal(progress.progress[task.id].history.length, 1, 'restart keeps submitted history');
    assert.equal(await page.inputValue('[data-exercise="E1"]'), '');
    assert.equal(await page.locator('#submission-history details').count(), 1);

    await page.setViewportSize({width: 390, height: 844});
    await page.goto(url + '/home.html');
    await page.locator('#hero-continue').waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    fs.mkdirSync(path.join(ROOT, 'artifacts'), {recursive: true});
    await page.screenshot({path: path.join(ROOT, 'artifacts/home-mobile.png'), fullPage: true});
    await page.setViewportSize({width: 1440, height: 1000});
    await page.screenshot({path: path.join(ROOT, 'artifacts/home-desktop.png'), fullPage: true});

    assert.deepEqual(errors, []);
    console.log(JSON.stringify({isolated: true, port0: true, hero: true, stats: true, todayPlan: true, route: true, activity: true, review: true, restart: true, mobile: true, pageErrors: 0}));
  } finally {
    if (browser) await browser.close();
    lines.close(); server.stdin.end();
    const timer = setTimeout(() => server.kill(), 5000);
    const [code, signal] = await exited; clearTimeout(timer);
    assert.equal(signal, null); assert.equal(code, 0, stderr);
    if (directory) assert.equal(fs.existsSync(directory), false, 'temporary directory removed');
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
