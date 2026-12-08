const path = require('node:path'), fs = require('node:fs');
const ROOT = path.resolve(__dirname, '../..');
const {chromium} = require(path.join(ROOT, '.tools/node_modules/playwright'));
const url = process.argv[2], out = path.join(ROOT, 'artifacts');
(async () => {
  const browser = await chromium.launch({executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  try {
    const learning = await (await page.request.get(url + '/api/learning')).json();
    const task = learning.catalog.tasks[0];
    const draft = {E1: '按 R1~R6 拆条件与结果；退款时效、超时阈值标为待澄清，不替业务定数字。', E2: '库存、优惠券与取消状态三组未知分别写明对用例的影响。'};
    await page.request.post(url + '/api/learning/tasks/' + task.id, {data: {expected_version: learning.progress[task.id].version, draft, checked_steps: task.steps.map(s => s.id), status: 'completed', deferred_until: null, submit: true}});
    await page.goto(url + '/learning.html#task/' + task.id);
    await page.locator('#task-editor[data-task="' + task.id + '"]').waitFor();
    const readOnly = await page.locator('#task-editor').getAttribute('data-readonly');
    const buttons = await page.locator('#save-task,#submit-task,#complete-task,#defer-task').count();
    const note = await page.locator('#readonly-note').innerText();
    await page.screenshot({path: path.join(out, 'task-readonly.png'), fullPage: true});
    console.log(JSON.stringify({readOnly, editableButtons: buttons, note, errors}));
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exit(1); });
