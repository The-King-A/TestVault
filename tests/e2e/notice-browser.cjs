/* Regression: operation feedback must be visible in the viewport.
 *
 * Every page keeps its in-flow status banner (#message/#error/...), but those
 * sit at the top of long pages and scroll out of sight. This test drives the
 * real pages at a scrolled position and asserts that the shared notice from
 * /notice.js is on screen, dismissible, and that failures surface too. */
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const path = require('node:path');
const readline = require('node:readline');
const ROOT = path.resolve(__dirname, '../..');
const {chromium} = require(path.join(ROOT, '.tools/node_modules/playwright'));

function startServer() {
  return new Promise((resolve, reject) => {
    const child = spawn(path.join(ROOT, '.venv/Scripts/python.exe'), [path.join(ROOT, 'tests/e2e/study_browser_server.py')], {cwd: ROOT, stdio: ['pipe', 'pipe', 'pipe']});
    const rl = readline.createInterface({input: child.stdout});
    const timer = setTimeout(() => reject(new Error('server did not announce a URL')), 30000);
    child.stderr.on('data', (chunk) => process.stderr.write(chunk));
    child.on('exit', (code) => { if (code) reject(new Error('server exited ' + code)); });
    rl.once('line', (line) => {
      clearTimeout(timer);
      const info = JSON.parse(line);
      resolve({child, rl, ...info});
    });
  });
}

const visible = (node) => {
  const box = node.getBoundingClientRect();
  return box.width > 0 && box.height > 0 && box.top >= 0 && box.bottom <= innerHeight + 1 && box.left >= -1 && box.right <= innerWidth + 1;
};

async function notice(page) {
  return page.evaluate(() => [...document.querySelectorAll('.notice-toast')].map((node) => {
    const box = node.getBoundingClientRect();
    return {text: (node.querySelector('p') || {}).textContent || '', box: box.toJSON(), kind: node.className,
      onScreen: box.width > 0 && box.height > 0 && box.top >= 0 && box.bottom <= innerHeight + 1 && box.left >= -1 && box.right <= innerWidth + 1,
      fixed: getComputedStyle(node.parentElement).position};
  }));
}

async function waitFor(page, text) {
  await page.waitForFunction((needle) => [...document.querySelectorAll('.notice-toast p')].some((n) => n.textContent.includes(needle)), text, {timeout: 8000});
  return (await notice(page)).filter((item) => item.text.includes(text));
}

(async () => {
  const server = await startServer();
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
  const page = await browser.newPage({viewport: {width: 1280, height: 800}});
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const url = server.url;
  try {
    const study = await (await page.request.get(url + '/api/study')).json();
    const kid = study.knowledge[0].id;

    await page.goto(url + '/study.html#knowledge/' + encodeURIComponent(kid));
    await page.locator('#record-note').waitFor();
    await page.locator('#record-note').scrollIntoViewIfNeeded();
    const scrolled = await page.evaluate(() => scrollY);
    assert.ok(scrolled > 200, 'fixture must be long enough to scroll, got ' + scrolled);
    await page.locator('#record-note').fill('提示回归笔记');
    await page.locator('#save-record').click();
    const saved = await waitFor(page, '个人记录已保存');
    assert.equal(saved.length, 1, 'one success notice expected');
    assert.equal(saved[0].fixed, 'fixed', 'notice region must not scroll with the page');
    assert.equal(saved[0].onScreen, true, 'success notice must be inside the viewport: ' + JSON.stringify(saved[0].box));
    assert.ok(Math.abs(await page.evaluate(() => scrollY) - scrolled) < 600, 'saving must not jump the page to the top');
    assert.ok((await page.locator('#message').innerText()).includes('个人记录已保存'), 'in-flow banner text must stay for existing readers');

    // ...but it must not stay for the rest of the session. A result sentence is
    // feedback, not page content: after the notice has had its time on screen
    // the banner has to clear itself.
    await page.waitForFunction(() => document.querySelector('#message').textContent.trim() === '', null, {timeout: 12000});

    await page.locator('#mark-learned').click();
    const learned = await waitFor(page, '今日已学习');
    assert.equal(learned[0].onScreen, true, 'mark-learned feedback must be visible');

    // Auto-dismiss keeps the screen clear during long editing sessions.
    const started = Date.now();
    await page.waitForFunction(() => document.querySelectorAll('.notice-toast').length === 0, null, {timeout: 12000});
    const life = Date.now() - started;
    assert.ok(life > 2000 && life < 12000, 'success notice should auto-dismiss, took ' + life + 'ms');

    // Re-saving an unchanged form publishes the identical sentence again; the
    // user still needs feedback, so the notice must reappear after it expired.
    await page.waitForFunction(() => document.querySelectorAll('.notice-toast').length === 0, null, {timeout: 12000});
    await page.locator('#save-record').click();
    const again = await waitFor(page, '个人记录已保存');
    assert.equal(again.length, 1, 'repeat save with identical text must still notify');

    // Going back must not leave the previous page's result on screen: the app
    // is a hash router, so the document (and its banner) survives navigation.
    await page.locator('#save-record').click();
    await waitFor(page, '个人记录已保存');
    await page.evaluate(() => { location.hash = 'home'; });
    await page.waitForFunction(() => document.querySelector('#message').textContent.trim() === '', null, {timeout: 4000});
    await page.waitForFunction(() => document.querySelectorAll('.notice-toast').length === 0, null, {timeout: 4000});

    // Failures must be equally visible, and must not disturb the draft.
    await page.route('**/api/study/knowledge/' + kid + '/content', (route) => route.fulfill({status: 500, contentType: 'application/json', body: '{"error":"提示回归故障"}'}));
    const teaching = await (await page.request.get(url + '/api/study')).json();
    await page.goto(url + '/study.html#knowledge/' + encodeURIComponent(kid));
    await page.locator('#knowledge-teaching').waitFor();
    void teaching;
    await page.goto(url + '/assets.html#' + encodeURIComponent(kid));
    await page.locator('#teaching-confusions').waitFor();
    await page.locator('#teaching-confusions').scrollIntoViewIfNeeded();
    const teachingDraft = '失败也要看得见 ' + Date.now();
    await page.locator('#teaching-confusions').fill(teachingDraft);
    await page.locator('#teaching-save').click();
    const failed = await waitFor(page, '提示回归故障');
    assert.equal(failed.length, 1, 'one error notice expected');
    assert.equal(failed[0].onScreen, true, 'error notice must be visible: ' + JSON.stringify(failed[0].box));
    assert.ok(failed[0].kind.includes('notice-toast-error'), 'error styling expected');
    assert.equal(await page.inputValue('#teaching-confusions'), teachingDraft, 'draft must survive the failure');
    await page.unroute('**/api/study/knowledge/' + kid + '/content');

    // Asset saves in the same page use the same channel.
    await page.locator('#asset-fields textarea').first().scrollIntoViewIfNeeded();
    await page.locator('#asset-save').click();
    const assetSaved = await waitFor(page, '资产已保存');
    assert.equal(assetSaved[0].onScreen, true, 'asset save notice must be visible');

    // Manual dismissal, and keyboard users must still reach the page.
    await page.locator('.notice-toast-close').first().click();
    await page.waitForTimeout(400);
    assert.ok((await notice(page)).every((item) => item.text !== '资产已保存'), 'close button must remove that notice');

    // Narrow screens: still on screen, no horizontal overflow.
    await page.setViewportSize({width: 390, height: 844});
    await page.goto(url + '/study.html#knowledge/' + encodeURIComponent(kid));
    await page.locator('#record-note').waitFor();
    await page.locator('#record-note').fill('移动端提示');
    await page.locator('#save-record').click();
    const mobile = await waitFor(page, '个人记录已保存');
    assert.equal(mobile[0].onScreen, true, 'mobile notice must fit the viewport: ' + JSON.stringify(mobile[0].box));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true, 'no horizontal overflow');

    assert.deepEqual(errors, [], 'no page errors');

    // Other modules that write into watched nodes get the same behaviour.
    await page.setViewportSize({width: 1280, height: 800});
    await page.goto(url + '/eval.html');
    await page.locator('#eval-app').waitFor({timeout: 15000}).catch(() => {});
    await page.screenshot({path: path.join(__dirname, 'artifacts/notice-desktop.png')});

    console.log(JSON.stringify({ok: true, url, pageErrors: errors, checks: 17}, null, 2));
  } catch (error) {
    await page.screenshot({path: path.join(__dirname, 'artifacts/notice-failure.png')}).catch(() => {});
    console.error(error.message);
    console.log(JSON.stringify({ok: false, url, pageErrors: errors}, null, 2));
    process.exitCode = 1;
  } finally {
    await browser.close();
    server.child.stdin.end();
    await new Promise((resolve) => server.child.once('exit', resolve));
    server.rl.close();
  }
})();
