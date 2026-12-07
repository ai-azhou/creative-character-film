#!/usr/bin/env node
/* 静帧：按给定时刻逐张截图（文件名 t001.20.png 这样），用来看笑点、抽帧条和场间交界。页面约定同 record.mjs。
 * 用法：node stills.mjs <页面 URL> <输出目录> <t1,t2,...> [--w 540] [--h 960]
 *   例：node stills.mjs "file:///path/index.html?mb=4" out/stills 2.9,13.4,25.2 --w 1080 --h 1920
 * 页面报错和 console 输出会在最后打印出来；页面没准备好（字体没加载上、脚本出错）会打印日志后退出。 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { openPage, seekExpr } from './chrome.mjs';

const a = process.argv.slice(2);
const opt = k => { const i = a.indexOf('--' + k); return i >= 0 ? a[i + 1] : null; };
if (a.length < 3) { console.error('用法：node stills.mjs <页面 URL> <输出目录> <t1,t2,...> [--w 540] [--h 960]'); process.exit(1); }
const url = a[0], outDir = a[1], ts = a[2].split(',').map(Number);
const W = +(opt('w') || 540), H = +(opt('h') || 960);

const page = await openPage(url, W, H, 'stills');
mkdirSync(outDir, { recursive: true });
try {
  for (const t of ts) {
    await page.evaluate(seekExpr(t));
    const shot = await page.send('Page.captureScreenshot', { format: 'png', clip: { x: 0, y: 0, width: W, height: H, scale: 1 } });
    writeFileSync(join(outDir, `t${t.toFixed(2).padStart(6, '0')}.png`), Buffer.from(shot.data, 'base64'));
  }
} finally {
  page.close();
}
if (page.logs.length) console.log('页面日志：\n' + page.logs.slice(0, 20).join('\n'));
console.log('完成', ts.length, '张：', outDir);
