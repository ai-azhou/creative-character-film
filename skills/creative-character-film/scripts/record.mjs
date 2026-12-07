#!/usr/bin/env node
/* 逐帧录制：每帧调页面的 window.__seek(t) → 截图 → 管道送进 ffmpeg，出 H.264 的 mp4（没有声音，声音另外合）。
 * 页面约定：window.__ready = true、window.__dur（总长，秒）、window.__seek(t)；可选 window.__busy() 返回 Promise。
 * 页面要自己按窗口大小缩放舞台；录制时窗口就是输出尺寸，像素比 1。
 * 用法：node record.mjs <页面 URL> <输出.mp4> --w <宽> --h <高> [--fps 30] [--from 秒] [--to 秒] [--crf 21] [--preset slow] [--q 92] [--prof 名字]
 *   低清预览：--w 540 --h 960；竖屏成片：--w 1080 --h 1920 或 --w 1440 --h 2560。运动模糊由页面自己做（比如 URL 带 ?mb=4）。
 *   帧率写 30 或 30000/1001 都行；几路同时录时，用 --prof 给每路一个名字。
 * 要求：Node 22 以上、ffmpeg、Google Chrome 或 Chromium（找不到就设环境变量 CHROME_PATH）。 */
import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { openPage, seekExpr } from './chrome.mjs';

const args = process.argv.slice(2);
const url = args[0], out = args[1];
const opt = k => { const i = args.indexOf('--' + k); return i >= 0 ? args[i + 1] : null; };
if (!url || !out || !opt('w') || !opt('h')) { console.error('用法：node record.mjs <页面 URL> <输出.mp4> --w 540 --h 960 [--fps 30]'); process.exit(1); }
const W = +opt('w'), H = +opt('h');
const FPS_STR = String(opt('fps') || '30');
const FPS = FPS_STR.includes('/') ? FPS_STR.split('/').reduce((a, b) => +a / +b) : +FPS_STR;

const page = await openPage(url, W, H, opt('prof') || 'record');
const dur = await page.evaluate('window.__dur');
const from = +(opt('from') || 0), to = Math.min(dur, +(opt('to') || dur));
const N = Math.round((to - from) * FPS);
console.log(`页面总长 ${dur.toFixed(2)} 秒，录 ${from}–${to.toFixed(2)} 秒，${N} 帧，${W}×${H}，${FPS_STR} 帧/秒`);

mkdirSync(dirname(out) || '.', { recursive: true });
// 截图是全幅 JPEG，转成手机通用的标准范围（tv range、yuv420p）
const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', FPS_STR, '-c:v', 'mjpeg', '-i', '-',
  '-vf', 'scale=in_range=full:out_range=tv,format=yuv420p', '-color_range', 'tv', '-c:v', 'libx264', '-preset', opt('preset') || 'slow',
  '-crf', opt('crf') || '21', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-r', FPS_STR, out], { stdio: ['pipe', 'inherit', 'inherit'] });
const t0 = Date.now();
try {
  for (let i = 0; i < N; i++) {
    await page.evaluate(seekExpr(from + i / FPS));
    const shot = await page.send('Page.captureScreenshot', { format: 'jpeg', quality: +(opt('q') || 92), clip: { x: 0, y: 0, width: W, height: H, scale: 1 } });
    if (!ff.stdin.write(Buffer.from(shot.data, 'base64'))) await new Promise(r => ff.stdin.once('drain', r));
    if (i % 150 === 0) console.log(`  ${i}/${N} 帧，${((Date.now() - t0) / 1000).toFixed(0)} 秒`);
  }
} finally {
  ff.stdin.end();
  await new Promise(r => ff.on('close', r));
  page.close();
}
if (page.logs.length) console.log('页面日志：\n' + page.logs.slice(0, 20).join('\n'));
console.log(`完成：${out}，用时 ${((Date.now() - t0) / 1000).toFixed(0)} 秒`);
