// 通过 CDP 驱动本机 Chrome/Edge 验证 Xournal++ 草稿流程：草稿状态、预览导出、刷新恢复、切题隔离与布局。
// 运行：node tests/frontend/practice.browser.js [--screenshots]
// 需要本机 Python、Chrome/Edge 与 Xournal++；缺少浏览器时打印跳过原因并以 0 退出。
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const net = require('net');
const zlib = require('zlib');
const { spawn } = require('child_process');
const assert = require('assert');

const root = path.resolve(__dirname, '../..');
const shotDir = path.join(root, '.workbuddy/screenshots');
const wantShots = process.argv.includes('--screenshots');
const QUESTION = 'Q-ORIGINAL-NA-000001';
const SECOND = 'Q-ORIGINAL-NA-000002';
const THIRD = 'Q-ORIGINAL-NA-000003';
const ANSWER_KEY = id => `xingce-practice-answer-v2:${id}`;

function browserPath() {
  const list = [process.env.CHROME_PATH,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].filter(Boolean);
  return list.find(file => { try { return fs.statSync(file).isFile(); } catch (_) { return false; } }) || '';
}
function freePort() {
  return new Promise(resolve => {
    const probe = net.createServer();
    probe.listen(0, '127.0.0.1', () => { const port = probe.address().port; probe.close(() => resolve(port)); });
  });
}
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function waitFor(check, label, timeout = 20000) {
  const started = Date.now();
  for (;;) {
    try { if (await check()) return; } catch (_) { /* 尚未就绪 */ }
    if (Date.now() - started > timeout) throw new Error(`等待超时：${label}`);
    await sleep(150);
  }
}
function connect(url) {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(url);
    const pending = new Map();
    let sequence = 0;
    socket.addEventListener('message', event => {
      const message = JSON.parse(event.data);
      if (!message.id || !pending.has(message.id)) return;
      const task = pending.get(message.id); pending.delete(message.id);
      if (message.error) task.reject(new Error(message.error.message)); else task.resolve(message.result);
    });
    socket.addEventListener('error', () => reject(new Error('无法连接浏览器调试端口')));
    socket.addEventListener('open', () => resolve({
      send(method, params = {}, sessionId) {
        const id = ++sequence;
        return new Promise((res, rej) => { pending.set(id, {resolve: res, reject: rej}); socket.send(JSON.stringify({id, method, params, sessionId})); });
      },
      close() { socket.close(); },
    }));
  });
}
function xopp(strokeText) {
  const xml = `<?xml version="1.0" standalone="no"?>
<xournal creator="Xournal++ 1.3.8" fileversion="4">
<title>test</title>
<page width="842.00" height="595.00">
<background type="solid" color="#ffffffff" style="graph"/>
<layer>
<stroke tool="pen" color="#000000ff" width="1.50">80.00 80.00 300.00 200.00</stroke>
<text font="Sans" size="14" x="80" y="120" color="#000000ff">${strokeText}</text>
</layer>
</page>
</xournal>
`;
  return zlib.gzipSync(Buffer.from(xml, 'utf-8'));
}

(async () => {
  const executable = browserPath();
  if (!executable) { console.log('跳过浏览器测试：未找到 Chrome 或 Edge，可设置 CHROME_PATH 后重试。'); return; }
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'xingce-draft-'));
  const drafts = path.join(work, 'drafts');
  const previews = path.join(work, 'previews');
  const port = await freePort();
  const server = spawn(process.env.PYTHON || 'python', ['scripts/practice_server.py', '--port', String(port), '--drafts', drafts, '--previews', previews], {cwd: root, stdio: ['ignore', 'pipe', 'pipe']});
  let serverLog = '';
  server.stdout.on('data', chunk => { serverLog += chunk; });
  server.stderr.on('data', chunk => { serverLog += chunk; });
  const base = `http://127.0.0.1:${port}`;
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'xingce-browser-'));
  const debugPort = await freePort();
  const browser = spawn(executable, ['--headless=new', '--disable-gpu', '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check', '--disable-extensions', `--user-data-dir=${profile}`, `--remote-debugging-port=${debugPort}`, '--window-size=1440,900', 'about:blank'], {stdio: 'ignore'});
  let client = null;
  const step = name => console.log(`· ${name}`);
  try {
    await waitFor(async () => (await fetch(`${base}/api/status`)).ok, '草稿服务启动');
    const status = await (await fetch(`${base}/api/status`)).json();
    if (!status.available) { console.log('跳过浏览器测试：未找到 Xournal++，无法验证预览导出。'); return; }
    await waitFor(async () => (await fetch(`http://127.0.0.1:${debugPort}/json/version`)).ok, '浏览器调试端口');
    const version = await (await fetch(`http://127.0.0.1:${debugPort}/json/version`)).json();
    client = await connect(version.webSocketDebuggerUrl);
    const {targetId} = await client.send('Target.createTarget', {url: 'about:blank'});
    const {sessionId} = await client.send('Target.attachToTarget', {targetId, flatten: true});
    const page = (method, params) => client.send(method, params, sessionId);
    await page('Page.enable'); await page('Runtime.enable');
    async function evaluate(expression) {
      const result = await page('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
      return result.result.value;
    }
    const statusText = () => evaluate('document.querySelector("#save-state").textContent');
    const draftText = () => evaluate('document.querySelector("#draft-meta").textContent');
    // 刷新/跳转前先打标记，避免在旧文档上通过就绪判断。
    async function reloadPage() {
      await evaluate('window.__reloadMark = true');
      await page('Page.reload');
      await waitFor(async () => evaluate('document.readyState === "complete" && !!window.KNOWLEDGE_DATA && !window.__reloadMark'), '刷新完成');
    }
    async function openPage() {
      await page('Page.navigate', {url: `${base}/frontend/practice.html`});
      await waitFor(async () => evaluate('document.readyState === "complete" && !!window.KNOWLEDGE_DATA && !!document.querySelector("#start")'), '页面加载');
      await evaluate('document.querySelector("#start").click()');
      await waitFor(async () => evaluate('document.querySelector("#workbench").hidden === false'), '工作台展开');
      await waitFor(async () => /尚未创建|预览更新于|草稿读取失败/.test(await draftText()), '草稿状态就绪');
    }
    const switchQuestion = id => evaluate(`(() => { const s = document.querySelector('#question-select'); s.value = ${JSON.stringify(id)}; s.dispatchEvent(new Event('change', {bubbles:true})); return true; })()`);
    const imageReady = () => evaluate('(() => { const img = document.querySelector("#preview-image"); return !img.hidden && img.complete && img.naturalWidth > 0; })()');

    step('打开页面并检查未创建草稿的空状态');
    await page('Page.navigate', {url: `${base}/frontend/practice.html`});
    await waitFor(async () => evaluate('document.readyState === "complete" && !!window.KNOWLEDGE_DATA'), '页面加载');
    await evaluate('localStorage.clear()');
    await openPage();
    assert.strictEqual(await evaluate('document.querySelector("#question-select").value'), QUESTION);
    assert.strictEqual(await evaluate('document.querySelector("#preview-image").hidden'), true);
    assert.match(await evaluate('document.querySelector("#preview-empty").textContent'), /还没有草稿/);
    assert.strictEqual(await evaluate('document.querySelector("#open-draft").disabled'), false, '服务可用时应能打开 Xournal++');
    assert.strictEqual(await evaluate('document.querySelector("#download-draft").hidden'), true, '未创建草稿时不应显示下载');

    step('答案保存与刷新恢复');
    await evaluate(`(() => { const i = document.querySelector('#calculation'); i.focus(); i.value = '12'; i.dispatchEvent(new Event('input', {bubbles:true})); i.blur(); return true; })()`);
    await waitFor(async () => (await evaluate(`(() => { const raw = localStorage.getItem(${JSON.stringify(ANSWER_KEY(QUESTION))}); return raw ? JSON.parse(raw).answer : null; })()`)) === '12', '答案写入本地存储');
    await reloadPage();
    await evaluate('document.querySelector("#start").click()');
    await waitFor(async () => evaluate('document.querySelector("#workbench").hidden === false'), '刷新后工作台展开');
    await waitFor(async () => (await evaluate('document.querySelector("#calculation").value')) === '12', '刷新后恢复答案');
    assert.match(await statusText(), /已恢复答案/);

    step('写入 .xopp 后刷新预览');
    fs.mkdirSync(drafts, {recursive: true});
    fs.writeFileSync(path.join(drafts, `${QUESTION}.xopp`), xopp('甲=12'));
    await evaluate('document.querySelector("#refresh-draft").click()');
    await waitFor(imageReady, '预览图片加载', 40000);
    assert.match(await evaluate('document.querySelector("#preview-image").src'), new RegExp(`/previews/${QUESTION}\\.png\\?v=\\d+`));
    assert.match(await draftText(), /预览更新于/);
    assert.strictEqual(await evaluate('document.querySelector("#download-draft").hidden'), false);
    assert.match(await evaluate('document.querySelector("#download-draft").getAttribute("href")'), new RegExp(`/drafts/${QUESTION}\\.xopp$`));

    step('切题隔离：第二题无草稿，返回第一题恢复预览');
    await switchQuestion(SECOND);
    await waitFor(async () => (await draftText()).includes('尚未创建'), '第二题草稿状态');
    assert.strictEqual(await evaluate('document.querySelector("#preview-image").hidden'), true, '第二题不应显示第一题预览');
    assert.strictEqual(await evaluate('document.querySelector("#download-draft").hidden'), true);
    fs.writeFileSync(path.join(drafts, `${SECOND}.xopp`), xopp('第二题'));
    await evaluate('document.querySelector("#refresh-draft").click()');
    await waitFor(imageReady, '第二题预览加载', 40000);
    await switchQuestion(QUESTION);
    await waitFor(imageReady, '返回第一题预览', 20000);
    assert.match(await evaluate('document.querySelector("#preview-image").src'), new RegExp(`/previews/${QUESTION}\\.png`));

    step('答案写入失败时提示并阻止切题');
    await evaluate('window.__setItem = Storage.prototype.setItem; Storage.prototype.setItem = function () { throw new DOMException("quota", "QuotaExceededError"); };');
    await evaluate(`(() => { const i = document.querySelector('#calculation'); i.focus(); i.value = '13'; i.dispatchEvent(new Event('input', {bubbles:true})); i.blur(); return true; })()`);
    await waitFor(async () => (await statusText()).includes('保存失败'), '保存失败提示');
    assert.strictEqual(await evaluate('document.querySelector("#retry").hidden'), false);
    await switchQuestion(THIRD);
    await sleep(250);
    assert.strictEqual(await evaluate('document.querySelector("#question-select").value'), QUESTION, '保存失败时应回退题目选择');
    assert.match(await statusText(), /阻止切题/);
    await evaluate('Storage.prototype.setItem = window.__setItem;');
    await evaluate('document.querySelector("#retry").click()');
    await waitFor(async () => (await statusText()) === '答案已保存', '重试保存成功');
    assert.strictEqual(await evaluate('document.querySelector("#retry").hidden'), true);

    step('桌面布局检查');
    await page('Emulation.setDeviceMetricsOverride', {width: 1440, height: 900, deviceScaleFactor: 1, mobile: false});
    await sleep(400);
    const desktop = await evaluate(`(() => { const doc = document.documentElement; const split = document.querySelector('#split'); const preview = document.querySelector('#preview'); const panel = document.querySelector('.scratch-panel'); return {overflow: doc.scrollWidth - doc.clientWidth, split: getComputedStyle(split).display, previewHeight: preview.getBoundingClientRect().height, panelOverflow: panel.scrollWidth - panel.clientWidth, toolsWrap: document.querySelector('.tools').scrollWidth - document.querySelector('.tools').clientWidth}; })()`);
    assert.ok(desktop.overflow <= 1, `桌面不应横向溢出，实际 ${desktop.overflow}`);
    assert.strictEqual(desktop.split, 'grid');
    assert.ok(desktop.previewHeight >= 300, `预览区高度应可用，实际 ${desktop.previewHeight}`);
    assert.ok(desktop.panelOverflow <= 1, '工具栏不应溢出面板');
    assert.ok(desktop.toolsWrap <= 1, '工具栏应换行而不是溢出');
    if (wantShots) { fs.mkdirSync(shotDir, {recursive: true}); fs.writeFileSync(path.join(shotDir, 'practice-1440.png'), Buffer.from((await page('Page.captureScreenshot', {format: 'png'})).data, 'base64')); }

    step('窄屏布局检查（768 / 480）');
    for (const width of [768, 480]) {
      await page('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: width < 600});
      await sleep(400);
      const narrow = await evaluate(`(() => { const doc = document.documentElement; const split = document.querySelector('#split'); const preview = document.querySelector('#preview'); const tools = [...document.querySelectorAll('.tools')]; return {overflow: doc.scrollWidth - doc.clientWidth, split: getComputedStyle(split).display, previewHeight: preview.getBoundingClientRect().height, toolOverflow: tools.some(node => node.scrollWidth - node.clientWidth > 1)}; })()`);
      assert.ok(narrow.overflow <= 1, `${width}px 不应横向溢出，实际 ${narrow.overflow}`);
      assert.strictEqual(narrow.split, 'flex', `${width}px 应改为纵向排列`);
      assert.ok(narrow.previewHeight >= 200, `${width}px 预览区高度应可用，实际 ${narrow.previewHeight}`);
      assert.strictEqual(narrow.toolOverflow, false, `${width}px 工具栏不应溢出`);
      if (wantShots) fs.writeFileSync(path.join(shotDir, `practice-${width}.png`), Buffer.from((await page('Page.captureScreenshot', {format: 'png'})).data, 'base64'));
    }
    step('清空草稿后回到空状态并保留备份');
    await evaluate('window.__confirm = window.confirm; window.confirm = () => true;');
    await evaluate('document.querySelector("#reset-draft").click()');
    await waitFor(async () => (await evaluate('document.querySelector("#preview-empty").textContent')).includes('草稿已清空'), '清空草稿');
    assert.strictEqual(await evaluate('document.querySelector("#preview-image").hidden'), true);
    assert.ok(fs.existsSync(path.join(drafts, '.backup')), '应生成 .backup 目录');
    assert.ok(fs.readdirSync(path.join(drafts, '.backup')).some(name => name.startsWith(QUESTION)), '应备份原 .xopp');
    await evaluate('window.confirm = window.__confirm;');

    await page('Emulation.clearDeviceMetricsOverride');
    console.log('浏览器草稿流程检查通过：空状态、答案恢复、Xournal++ 预览导出、切题隔离、保存失败拦截、清空备份、桌面与窄屏布局。');
  } catch (error) {
    console.error(`浏览器测试失败：${error.message}`);
    if (serverLog) console.error(`服务输出：${serverLog.slice(-800)}`);
    process.exitCode = 1;
  } finally {
    try { client?.close(); } catch (_) { /* 忽略关闭异常 */ }
    browser.kill();
    server.kill();
    await sleep(200);
    for (const dir of [profile, work]) { try { fs.rmSync(dir, {recursive: true, force: true}); } catch (_) { /* Windows 可能仍占用 */ } }
  }
})();
