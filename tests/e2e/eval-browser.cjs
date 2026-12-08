/* Regression: the AI evaluation page generates cases against a stub model,
 * scores them with a second slot, and only writes to the case library after a
 * human clicks accept. No real provider is called. */
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const path = require('node:path');
const http = require('node:http');
const readline = require('node:readline');
const ROOT = path.resolve(__dirname, '../..');
const {chromium} = require(path.join(ROOT, '.tools/node_modules/playwright'));

function startServer() {
  return new Promise((resolve, reject) => {
    const child = spawn(path.join(ROOT, '.venv/Scripts/python.exe'), [path.join(ROOT, 'tests/e2e/eval_browser_server.py')], {cwd: ROOT, stdio: ['pipe', 'pipe', 'pipe']});
    const rl = readline.createInterface({input: child.stdout});
    const timer = setTimeout(() => reject(new Error('server did not announce a URL')), 30000);
    child.stderr.on('data', (chunk) => process.stderr.write(chunk));
    child.on('exit', (code) => { if (code) reject(new Error('server exited ' + code)); });
    rl.once('line', (line) => {
      clearTimeout(timer);
      resolve({child, rl, ...JSON.parse(line)});
    });
  });
}

const text = (page, selector) => page.locator(selector).innerText();

(async () => {
  const errors = [];
  const server = await startServer();
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true,
    args: ['--renderer-process-limit=2'],
  });
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
  page.on('pageerror', (error) => errors.push(String(error)));
  page.setDefaultTimeout(20000);
  const out = {};
  try {
    await page.goto(server.url + '/eval.html');
    out.title = await page.title();
    // The eval page is a tool reachable from practice, not a top-level destination.
    out.navLinks = await page.locator('nav[aria-label="主导航"] a').count();
    out.navCurrent = await page.locator('nav[aria-label="主导航"] a[aria-current="page"]').count();
    await page.waitForSelector('#eval-start');

    // models come from the temporary models.json; the browser must never see keys
    const models = await page.evaluate(async () => (await fetch('/api/eval/models')).json());
    out.slots = models.slots.map((slot) => slot.id);
    out.leaksKey = JSON.stringify(models).includes('stub-key') || JSON.stringify(models).includes('api_key');
    assert.equal(out.slots.length, 2);
    assert.equal(out.leaksKey, false, 'api key leaked through /api/eval/models');

    // generator == judge is refused before any request is sent
    await page.selectOption('#eval-generator', 'pro');
    await page.selectOption('#eval-judges', ['pro']);
    out.conflictDisabled = await page.locator('#eval-start').isDisabled();
    out.conflictHint = await text(page, '#eval-hint');
    await page.selectOption('#eval-generator', 'flash');
    out.ready = !(await page.locator('#eval-start').isDisabled());

    // scope picker lists scenarions from the seeded store
    await page.waitForSelector('#eval-scope .scope-item');
    out.scopeItems = await page.locator('#eval-scope .scope-item').count();

    await page.fill('#eval-count', '6');
    await page.click('#eval-start');
    await page.waitForFunction(() => /已完成|失败/.test(document.querySelector('#eval-run-status').textContent), null, {timeout: 40000});
    out.status = await text(page, '#eval-run-status');
    assert.match(out.status, /已完成/);
    out.message = await text(page, '#message');
    out.cases = await page.locator('#eval-run .case').count();
    out.firstCaseBadges = await page.locator('#eval-run .case').first().innerText();
    out.dims = await page.locator('#eval-run .case').first().locator('.dim').count();
    assert.equal(out.cases, 2);
    assert.equal(out.dims, 6);
    assert.match(out.firstCaseBadges, /需要人工看/);
    // a defect must render as readable text, never as [object Object]
    assert.doesNotMatch(out.firstCaseBadges, /\[object Object\]/);
    assert.match(out.firstCaseBadges, /缺少库存并发扣减的验证/);
    out.defectItems = await page.locator('#eval-run .case').first().locator('.defects li').count();
    assert.ok(out.defectItems >= 1, 'defects must render as list items');

    // one record, one report: the batch page is gone
    out.batchRemoved = await page.locator('#eval-batch-card').count();
    assert.equal(out.batchRemoved, 0, 'batch card must be gone');
    await page.click('#eval-export-record');
    await page.waitForFunction(() => /报告已生成/.test(document.querySelector('#message').textContent), null, {timeout: 30000});
    const link = page.locator('#eval-run a', {hasText: '下载 Markdown'});
    assert.equal(await link.count(), 1);
    out.reportName = await link.getAttribute('download');
    assert.match(out.reportName, /^ai-case-eval-\d{4}-\d{2}-\d{2}\.md$/);
    out.reportHint = await text(page, '#message');
    assert.match(out.reportHint, /均分不是准确率/);

    // execution panel: fill a request for case 1 and run it against a local stub
    const stub = http.createServer((req, res) => {
      const body = JSON.stringify({ok: true, order: {status: 'created', qty: 1}});
      res.writeHead(req.url === '/orders' ? 200 : 404, {'Content-Type': 'application/json'});
      res.end(body);
    });
    await new Promise((resolve) => stub.listen(0, '127.0.0.1', resolve));
    try {
      out.execRows = await page.locator('#eval-run [data-exec-row]').count();
      assert.equal(out.execRows, 2);
      await page.fill('#exec-base', `http://127.0.0.1:${stub.address().port}`);
      const first = page.locator('#eval-run [data-exec-row]').first();
      await first.locator('.exec-path').fill('/orders');
      await first.locator('.exec-status').fill('200');
      await first.locator('.exec-json').fill('order.status=created');
      await page.click('#exec-run');
      await page.waitForSelector('#exec-result table.exec-table');
      out.execRow = await page.locator('#exec-result table.exec-table tr').nth(1).innerText();
      assert.match(out.execRow, /通过/);
      out.execSummary = await text(page, '#exec-result');
      assert.match(out.execSummary, /通过 1/);
      await page.waitForFunction(() => /执行记录 · 1 批/.test(document.querySelector('#exec-history').textContent), null, {timeout: 20000});
      out.execHistory = await text(page, '#exec-history');
      assert.match(out.execHistory, /通过 1/);

      // a failing expectation is recorded as fail, not pass
      const second = page.locator('#eval-run [data-exec-row]').nth(1);
      await second.locator('.exec-path').fill('/missing');
      await second.locator('.exec-status').fill('200');
      await page.click('#exec-run');
      await page.waitForFunction(() => /执行记录 · 2 批/.test(document.querySelector('#exec-history').textContent), null, {timeout: 20000});
      out.execFailSummary = await text(page, '#exec-result');
      assert.match(out.execFailSummary, /失败 1/);
    } finally {
      stub.close();
    }

    out.suggestions = await page.locator('#eval-run .suggestion').count();
    out.suggestionText = await page.locator('#eval-run .suggestion').first().innerText();
    assert.equal(out.suggestions, 1);
    assert.match(out.suggestionText, /库存刚好为 1 且并发下单时只成功一次/);
    assert.match(out.suggestionText, /改动：补并发校验/);

    // accept writes the case into the library and marks the suggestion
    await page.click('[data-accept]');
    await page.waitForFunction(() => /写入用例库/.test(document.querySelector('#message').textContent), null, {timeout: 20000});
    out.acceptMessage = await text(page, '#message');
    out.acceptedBadge = await page.locator('#eval-run .suggestion').first().innerText();
    assert.match(out.acceptedBadge, /已采纳/);
    const library = await page.evaluate(async () => (await fetch('/api/assets/cases')).json());
    out.libraryTitles = library.map((row) => row.title);
    assert.ok(out.libraryTitles.some((title) => title.includes('并发下单时只成功一次')), 'accepted case missing from library');

    // history lists the run and reopens it
    await page.waitForSelector('#eval-history button[data-run]');
    out.history = await page.locator('#eval-history button[data-run]').count();
    const historyText = await page.locator('#eval-history button[data-run]').first().innerText();
    out.historyText = historyText;
    assert.match(historyText, /已完成/);
    assert.match(historyText, /场景/);

    // no raw ISO timestamps rendered
    const body = await text(page, 'body');
    out.rawIso = /20\d\d-\d\d-\d\dT\d\d:/.test(body);
    assert.equal(out.rawIso, false, 'raw ISO timestamp rendered');

    // run history survives a reload and the notice explains the limits
    await page.reload();
    await page.waitForSelector('#eval-history button[data-run]');
    out.afterReload = await page.locator('#eval-history button[data-run]').count();
    out.notice = await text(page, '#eval-notice');
    assert.match(out.notice, /不是准确率/);

    // a missing scope must be refused with a readable Chinese message
    out.badScope = await page.evaluate(async () => {
      const response = await fetch('/api/eval/runs', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({scope_kind: 'scenario', scope_id: 'nope', generator: 'flash', judges: ['pro'], count: 6})});
      return {status: response.status, body: await response.json()};
    });
    assert.equal(out.badScope.status, 400);
    assert.match(out.badScope.body.error, /场景/);

    // two-way review: each model generates, the other judges, then the page diffs them
    await page.waitForSelector('#eval-pair');
    out.pairDisabledInitially = await page.locator('#eval-pair').isDisabled();
    assert.equal(out.pairDisabledInitially, false, 'pair button should be enabled with two slots');
    await page.selectOption('#eval-pair-a', 'flash');
    await page.selectOption('#eval-pair-b', 'pro');
    await page.click('#eval-pair');
    await page.waitForSelector('#eval-compare table.compare', {timeout: 120000});
    out.compareRows = await page.locator('#eval-compare table.compare tr').count();
    out.compareHeaders = await page.locator('#eval-compare table.compare th').allInnerTexts();
    assert.equal(out.compareRows, 10);
    assert.match(out.compareHeaders[1], /flash 生成 → pro 评审/);
    assert.match(out.compareHeaders[2], /pro 生成 → flash 评审/);
    out.compareFirstRow = await page.locator('#eval-compare table.compare tr').nth(1).innerText();
    assert.match(out.compareFirstRow, /用例数/);
    out.compareNotice = await page.locator('#eval-compare p').first().innerText();
    assert.match(out.compareNotice, /不是排名|排名/);
    out.pairMessage = await text(page, '#message');
    assert.match(out.pairMessage, /双向互审完成/);
    await page.waitForFunction((before) => document.querySelectorAll('#eval-history button[data-run]').length > before,
      out.history, {timeout: 20000});
    out.historyAfterPair = await page.locator('#eval-history button[data-run]').count();
    assert.equal(out.historyAfterPair, out.history + 2);

    await page.setViewportSize({width: 390, height: 844});
    await page.reload();
    await page.waitForSelector('#eval-start');
    out.mobile = await page.evaluate(() => ({overflow: document.documentElement.scrollWidth > innerWidth,
      header: document.querySelector('header.site').getBoundingClientRect().height}));
    assert.equal(out.mobile.overflow, false);
    await page.screenshot({path: path.join(ROOT, 'artifacts/eval-mobile.png'), fullPage: false});
    await page.setViewportSize({width: 1440, height: 1000});
    await page.screenshot({path: path.join(ROOT, 'artifacts/eval-desktop.png'), fullPage: false});
    out.pageErrors = errors;
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ok: true, ...out}));
  } finally {
    await browser.close();
    server.child.stdin.end();
    server.rl.close();
    await new Promise((resolve) => server.child.once('exit', resolve));
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
