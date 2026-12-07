"""把 glyphs.py 出的轮廓画成一张图：每条轮廓一种颜色，标序号和 +/-（实心 / 洞），用来定「哪一笔变成哪一笔」。
用法：python3 inspect_glyphs.py <glyphs.json> <输出.png> [字…] [--font 中文字体.ttf]（不给字就全画；要 pillow：pip install pillow）。
--font 是写标签用的字体，用取轮廓的那个字体文件就行；不给就找系统里的中文字体。"""
import json, re, sys
from PIL import Image, ImageDraw, ImageFont


def flat(d):
    toks = re.findall(r'[MLQCZ]|-?\d+(?:\.\d+)?', d); pts = []; i = 0; cur = (0, 0)
    while i < len(toks):
        c = toks[i]; i += 1
        if c in 'ML':
            cur = (float(toks[i]), float(toks[i + 1])); i += 2; pts.append(cur)
        elif c == 'Q':
            cx, cy, x, y = map(float, toks[i:i + 4]); i += 4
            for k in range(1, 9):
                t = k / 8; pts.append(((1 - t) ** 2 * cur[0] + 2 * (1 - t) * t * cx + t * t * x, (1 - t) ** 2 * cur[1] + 2 * (1 - t) * t * cy + t * t * y))
            cur = (x, y)
        elif c == 'C':
            a = list(map(float, toks[i:i + 6])); i += 6
            for k in range(1, 11):
                t = k / 10; m = 1 - t
                pts.append((m ** 3 * cur[0] + 3 * m * m * t * a[0] + 3 * m * t * t * a[2] + t ** 3 * a[4], m ** 3 * cur[1] + 3 * m * m * t * a[1] + 3 * m * t * t * a[3] + t ** 3 * a[5]))
            cur = (a[4], a[5])
    return pts


def main():
    argv = sys.argv[1:]; label_font = None
    if '--font' in argv:
        i = argv.index('--font'); label_font = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    G = json.load(open(argv[0], encoding='utf-8'))['glyphs']; out = argv[1]
    chars = list(''.join(argv[2:])) or list(G.keys())
    cols = [(230, 60, 60), (40, 120, 230), (30, 160, 80), (200, 120, 20), (150, 60, 200), (20, 170, 180), (220, 60, 160), (120, 120, 40), (90, 90, 90), (255, 140, 0), (0, 0, 0), (100, 180, 255)]
    S, per = 300, 5
    W = S * min(per, len(chars)); H = S * ((len(chars) + per - 1) // per)
    im = Image.new('RGB', (W, H), 'white'); dr = ImageDraw.Draw(im)
    f = None
    for fp in ((label_font,) if label_font else ()) + ('/System/Library/Fonts/Hiragino Sans GB.ttc', '/System/Library/Fonts/STHeiti Medium.ttc', '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
                                                       '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf'):
        try:
            f = ImageFont.truetype(fp, 14); break
        except OSError:
            pass
    f = f or ImageFont.load_default()
    for n, ch in enumerate(chars):
        if ch not in G:
            continue
        ox, oy = (n % per) * S, (n // per) * S; sc = (S - 30) / 1000; used = []
        for k, c in enumerate(G[ch]['contours']):
            col = cols[k % len(cols)]
            pts = [(ox + 15 + x * sc, oy + 20 + (y - 260) * sc) for x, y in flat(c['d'])]
            if len(pts) > 2:
                dr.polygon(pts, outline=col, width=1 if c.get('wind') != '-' else 3)
            b = c['bbox']; cx = ox + 15 + (b[0] + b[2]) / 2 * sc; cy = oy + 20 + ((b[1] + b[3]) / 2 - 260) * sc
            lx, ly = cx - 6, cy - 7
            while any(abs(lx - ux) < 22 and abs(ly - uy) < 15 for ux, uy in used):
                ly += 16  # 标号叠在一起时往下挪
            used.append((lx, ly))
            dr.text((lx, ly), f"{c.get('wind', '')}{k}", fill=col, font=f)
        dr.text((ox + 6, oy + 2), f'{ch}  U+{ord(ch):04X}（粗线、带 - 号的是洞）', fill=(0, 0, 0), font=f)
    im.save(out); print(out)


if __name__ == '__main__':
    main()
