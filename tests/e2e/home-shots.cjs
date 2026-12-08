const path = require('node:path'), fs = require('node:fs'), assert = require('node:assert/strict');
const ROOT = path.resolve(__dirname, '../..');
const {chromium} = require(path.join(ROOT, '.tools/node_modules/playwright'));
const url = process.argv[2];
const out = path.join(ROOT, 'artifacts');

(async () => {
  fs.mkdirSync(out, {recursive: true});
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  try {
    await page.goto(url + '/home.html');
    await page.locator('#hero-continue').waitFor();
    await page.screenshot({path: path.join(out, 'home-start.png'), fullPage: true});
    const first = (await page.locator('#stat-tasks').innerText()).trim();

    const learning = await (await page.request.get(url + '/api/learning')).json();
    const task = learning.catalog.tasks[0];
    const draft = {E1: '先问清退款时效以谁为准，再把「已支付未发货」「超时未回调」「并发重复提交」标成待澄清。', E2: '库存与优惠券的判定顺序没有写清，先记录为未知，不替业务做决定。'};
    const response = await page.request.post(url + '/api/learning/tasks/' + task.id, {
      data: {expected_version: learning.progress[task.id].version, draft, checked_steps: task.steps.map(s => s.id), status: 'completed', deferred_until: null, submit: true}
    });
    assert.equal(response.status(), 200);

    await page.reload();
    await page.locator('#stat-tasks').waitFor();
    const second = (await page.locator('#stat-tasks').innerText()).trim();
    await page.screenshot({path: path.join(out, 'home-progress.png'), fullPage: true});

    await page.goto(url + '/learning.html#review/' + task.id);
    await page.locator('#review-view').waitFor();
    await page.screenshot({path: path.join(out, 'review.png'), fullPage: true});
    const reviewText = await page.locator('#review-view').innerText();

    await page.setViewportSize({width: 390, height: 844});
    await page.goto(url + '/home.html');
    await page.locator('#hero-continue').waitFor();
    await page.screenshot({path: path.join(out, 'home-mobile.png'), fullPage: true});
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);

    assert.equal(overflow, false);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({url, before: first, after: second, reviewHasDraft: reviewText.includes('待澄清'), reviewHasHistory: reviewText.includes('提交历史'), overflow, pageErrors: errors.length}));
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
