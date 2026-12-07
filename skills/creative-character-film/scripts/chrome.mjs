/* record.mjs 和 stills.mjs 共用：在后台开一个无头 Chrome，打开页面，等它准备好。
 * 用 Chrome 调试协议，靠 Node 22 以上自带的 WebSocket 和 fetch，不装任何库。
 * 用临时的配置目录、假钥匙串（--use-mock-keychain）、基础密码库，不碰用户的浏览器数据和钥匙串。
 * 找不到 Chrome 时，设环境变量 CHROME_PATH 指向 Chrome 或 Chromium 的可执行文件。只停自己起的那个进程。 */
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export function findChrome() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const pf = process.env.PROGRAMFILES, pf86 = process.env['PROGRAMFILES(X86)'], lad = process.env.LOCALAPPDATA;
  const c = process.platform === 'darwin'
    ? ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Chromium.app/Contents/MacOS/Chromium']
    : process.platform === 'win32'
      ? [pf && join(pf, 'Google/Chrome/Application/chrome.exe'), pf86 && join(pf86, 'Google/Chrome/Application/chrome.exe'), lad && join(lad, 'Google/Chrome/Application/chrome.exe')]
      : ['/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/snap/bin/chromium'];
  const hit = c.find(p => p && existsSync(p));
  if (!hit) throw new Error('找不到 Chrome：装 Google Chrome 或 Chromium，或者设环境变量 CHROME_PATH');
  return hit;
}

const sleep = ms => new Promise(r => setTimeout(r, ms));

// 打开页面，等 window.__ready === true。返回 { send, evaluate, logs, close }。
export async function openPage(url, W, H, profile = 'default') {
  const prof = join(tmpdir(), 'creative-character-film-chrome-' + profile);
  mkdirSync(prof, { recursive: true });
  const portFile = join(prof, 'DevToolsActivePort');
  if (existsSync(portFile)) writeFileSync(portFile, '');
  const chrome = spawn(findChrome(), ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${prof}`, '--no-first-run', '--no-default-browser-check',
    '--hide-scrollbars', '--mute-audio', '--allow-file-access-from-files', '--force-color-profile=srgb', '--use-mock-keychain', '--password-store=basic',
    '--use-angle=swiftshader', '--enable-unsafe-swiftshader', `--window-size=${W},${H}`, 'about:blank'], { stdio: 'ignore' });
  const close = () => { try { chrome.kill('SIGTERM'); } catch { } };
  let port = 0;
  for (let i = 0; i < 200 && !port; i++) { await sleep(100); try { const s = readFileSync(portFile, 'utf8').trim().split('\n')[0]; if (s) port = +s; } catch { } }
  if (!port) { close(); throw new Error('Chrome 的调试端口没起来'); }
  let page = null;
  for (let i = 0; i < 50 && !page; i++) { try { page = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(x => x.type === 'page'); } catch { } if (!page) await sleep(100); }
  if (!page) { close(); throw new Error('Chrome 没有打开页面'); }
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  let seq = 0; const wait = new Map(); const logs = [];
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.method === 'Runtime.exceptionThrown') logs.push(JSON.stringify(m.params.exceptionDetails).slice(0, 600));
    if (m.method === 'Runtime.consoleAPICalled') logs.push(m.params.args.map(x => x.value).join(' '));
    if (m.id && wait.has(m.id)) { const { r, j } = wait.get(m.id); wait.delete(m.id); m.error ? j(new Error(m.error.message)) : r(m.result); }
  };
  const send = (method, params = {}) => new Promise((r, j) => { const id = ++seq; wait.set(id, { r, j }); ws.send(JSON.stringify({ id, method, params })); });
  const evaluate = async expression => {
    const res = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (res.exceptionDetails) throw new Error(JSON.stringify(res.exceptionDetails).slice(0, 800));
    return res.result.value;
  };
  await send('Page.enable'); await send('Runtime.enable');
  // 窗口直接开成输出尺寸、像素比 1：页面自己按窗口缩放舞台，截图就是成片的像素
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url });
  let ok = false;
  for (let i = 0; i < 300 && !ok; i++) { await sleep(100); try { ok = await evaluate('window.__ready === true'); } catch { } }
  if (!ok) { close(); throw new Error('页面 30 秒内没有设 window.__ready = true。页面日志：\n' + logs.slice(0, 20).join('\n')); }
  return { send, evaluate, logs, close: () => { ws.close(); close(); } };
}

// 画第 t 秒，等页面的异步活（可选的 window.__busy）和两次重绘做完
export const seekExpr = t => `(window.__seek(${t.toFixed(5)}), Promise.resolve(window.__busy ? window.__busy() : 0)).then(() => new Promise(r => { let d = false; const f = () => { if (!d) { d = true; r(1); } }; requestAnimationFrame(() => requestAnimationFrame(f)); setTimeout(f, 120); }))`;
