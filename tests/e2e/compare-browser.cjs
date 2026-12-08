/* Regression: the compare page pairs the cases a learner writes with the ones a
 * stub model generates, and reports per-checklist coverage gaps. No provider is
 * called and nothing is written to the database. */
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const path = require('node:path');
const readline = require('node:readline');
const ROOT = path.resolve(__dirname, '../..');
const {chromium} = require(path.join(ROOT, '.tools/node_modules/playwright'));

function startServer() {
  return new Promise((resolve, reject) => {
    const child = spawn(path.join(ROOT, '.venv/Scripts/python.exe'),
      [path.join(ROOT, 'tests/e2e/eval_browser_server.py')], {cwd: ROOT, stdio: ['pipe', 'pipe', 'pipe']});
    const lines = readline.createInterface({input: child.stdout});
    const timer = setTimeout(() => reject(new Error('server did not announce a URL')), 30000);
    child.stderr.on('data', chunk => process.stderr.write(chunk));
    child.on('exit', code => { if (code) reject(new Error('server exited ' + code)); });
    lines.once('line', line => { clearTimeout(timer); resolve({child, lines, ...JSON.parse(line)}); });
  });
}

(async () => {
  const errors = [];
  const server = await startServer();
  const url = server.url;
  let browser;
  let page;
  try {
    browser = await chromium.launch({
      executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true,
    });
    page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    page.setDefaultTimeout(30000);
    page.on('pageerror', reason => errors.push(reason.message));

    await page.goto(url + '/practice.html');
    await page.locator('a[href="/compare.html"]').click();
    await page.locator('#compare-app').waitFor();
    await page.waitForFunction(() => document.querySelectorAll('#compare-scenario option').length > 0);

    const first = page.locator('.mine-case').first();
    await first.locator('[data-field="title"]').fill('库存为 0 时下单被拒绝');
    await first.locator('[data-field="precondition"]').fill('商品 S01 库存为 0，账号为 buyer');
    await first.locator('[data-field="steps"]').fill('提交订单，商品 S01 数量 1\n查询订单表');
    await first.locator('[data-field="expected"]').fill('HTTP 400，error=库存不足，订单表无新记录');
    await first.locator('[data-field="risk_note"]').fill('漏掉会放行无库存订单，导致超卖和资损');

    await page.click('#compare-go');
    await page.locator('#compare-result').waitFor({state: 'visible', timeout: 120000});

    const summary = await page.locator('#compare-summary').innerText();
    assert.match(summary, /你写了 1 条（均分 [0-9.]+）/);
    assert.match(summary, /AI 写了 \d+ 条/);
    assert.match(summary, /不是谁更对|不代表谁更对/);
    const rows = await page.locator('#compare-table tr').count();
    assert.equal(rows, 7, 'six dimensions plus a header row');
    const gaps = await page.locator('#compare-only-ai li').count();
    assert.equal(gaps > 0, true, 'the stub cases must add checks the learner missed');
    const body = await page.locator('#compare-result').innerText();
    assert.equal(body.includes('(覆盖)'), true, 'gaps are labelled with their dimension');
    assert.equal(await page.locator('#compare-list .mine-case').count(), 1);

    await page.screenshot({path: path.join(ROOT, 'artifacts/compare-desktop.png'), fullPage: true});
    await page.setViewportSize({width: 390, height: 844});
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false,
      'no horizontal overflow on mobile');
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({ok: true, rows, gaps, pageErrors: errors}, null, 2));
  } catch (reason) {
    await page.screenshot({path: path.join(ROOT, 'artifacts/compare-failure.png')}).catch(() => {});
    console.error(reason.message);
    console.log(JSON.stringify({ok: false, pageErrors: errors}));
    process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    server.lines.close();
    server.child.stdin.end();
    const timer = setTimeout(() => server.child.kill(), 5000);
    server.child.once('exit', () => clearTimeout(timer));
  }
})();
