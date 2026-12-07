"""字形梗搜索：模型看不准字形，用渲染出来的字形比对，列出和一个字「只差一步」的真字，再由人或模型判哪组意思对得上。
两种用法（字体用要上片的那款，如 Noto Sans SC 可变字体；要 pillow 和 numpy：pip install pillow numpy；装了 uv 也可以 uv run --with pillow --with numpy python glyph_search.py …）：
  python3 glyph_search.py near <字体.ttf> <字> [--wght 900] [--top 24] [--all] [--sheet 输出.png]
      在 GB2312 一级字（3755 个常用字；加 --all 用全部 6763 个）里找：
        像   ：整体重合度（IoU）最高的字（换偏旁、改一笔）
        少一步：被这个字包含的字（这个字 = 它 + 几笔，减一笔就成它）
        多一步：包含这个字的字（加一笔就成它）
      「像」按严格重合度排，括号里是宽松重合度（两个字都描粗 3 像素再比，笔画挪一点、口宽一点也算）；
      「少一步 / 多一步」：一个字几乎整个落在另一个字里（描粗 1 像素容差），面积是对方的 60%–97%，严格重合度不低于 0.5。
      像素比对找得到换偏旁、加减一笔、转翻这类「长得近」的；拆合、部件当道具（如 犬 + 四个口 = 器）要靠对汉字结构的了解先想出来，再用 pair 验。
        转/翻：把这个字转 90°/180°/270° 或左右、上下翻过来以后最像的字
  python3 glyph_search.py pair <字体.ttf> <字A> <字B> [--wght 900] [--sheet 输出.png] [--align] [--turn 转90°|转180°|转270°|左右翻|上下翻] [--into auto|a|b]
      两个字的重合度、包含度，出一张并排 + 叠图（红 = 只在 A，蓝 = 只在 B，黑 = 都有）。
      --align：部件增减的梗（从 → 众、怕 → 白、木 → 栽）里，小的那个字在大字里被压窄、挪了位置，共用字身框叠不上；
        加 --align 会把一个字横竖各自缩放、平移，放进另一个字里最贴合的位置再叠一张，看剩下的是不是正好那一步。
        --turn 先把 A 转好或翻好再对齐（三 → 川 用 转270°）；--into 指定谁放进谁（默认两个方向都试，取缩进去以后几乎整个落在对方笔画上的那个）。
数字只是候选的排序依据，不是好不好笑的判断；渲染时两字共用同一个字身框（不各自居中），位置没动的笔画才会重合。"""
import argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont

N = 96  # 比对用的边长（像素）


def font_of(path, wght, size):
    f = ImageFont.truetype(path, size)
    try:
        f.set_variation_by_axes([wght])
    except Exception:
        pass
    return f


def render(ch, f, n=N):
    im = Image.new('L', (n, n), 0); d = ImageDraw.Draw(im)
    d.text((n / 2, n / 2), ch, font=f, fill=255, anchor='mm')
    return np.asarray(im) > 127


def gb2312(all_levels=False):
    out = []
    hi_end = 0xF7 if all_levels else 0xD7
    for hi in range(0xB0, hi_end + 1):
        for lo in range(0xA1, 0xFF):
            try:
                out.append(bytes([hi, lo]).decode('gb2312'))
            except UnicodeDecodeError:
                pass
    return out


def dilate(m, r=3):
    out = np.zeros_like(m)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                out |= np.roll(np.roll(m, dy, 0), dx, 1)
    return out


def metrics(a, b):
    inter = np.logical_and(a, b).sum(); uni = np.logical_or(a, b).sum()
    return inter / max(1, uni), inter / max(1, b.sum()), inter / max(1, a.sum())  # IoU、B 在 A 里的比例、A 在 B 里的比例


TRANS = {'转90°': lambda m: np.rot90(m, -1), '转180°': lambda m: np.rot90(m, 2), '转270°': lambda m: np.rot90(m, 1),
         '左右翻': lambda m: m[:, ::-1], '上下翻': lambda m: m[::-1, :]}


def sheet(items, f_big, out, title):
    cw, chh = 150, 190
    cols = min(8, max(1, len(items)))
    rows = (len(items) + cols - 1) // cols
    im = Image.new('RGB', (cols * cw, rows * chh + 40), 'white'); d = ImageDraw.Draw(im)
    d.text((8, 10), title, font=font_of(f_big.path, 500, 22), fill=(0, 0, 0))
    small = font_of(f_big.path, 500, 18)
    for i, (ch, label) in enumerate(items):
        x, y = (i % cols) * cw, 40 + (i // cols) * chh
        d.text((x + cw / 2, y + 70), ch, font=f_big, fill=(20, 20, 20), anchor='mm')
        d.text((x + cw / 2, y + 160), label, font=small, fill=(110, 100, 90), anchor='mm')
    im.save(out); print('图：', out)


def near(args):
    f = font_of(args.font, args.wght, int(N * 0.82)); q = args.char
    A = render(q, f); Ad3 = dilate(A, 3); Ad1 = dilate(A, 1); aA = A.sum()
    cands = [c for c in gb2312(args.all) if c != q]
    R = {c: render(c, f) for c in cands}
    rows = []
    for c, m in R.items():
        strict = metrics(A, m)[0]
        loose = metrics(Ad3, dilate(m, 3))[0]
        am = m.sum()
        b_in_a = np.logical_and(m, Ad1).sum() / max(1, am)            # 候选几乎全在 q 里：q 减几笔
        a_in_b = np.logical_and(A, dilate(m, 1)).sum() / max(1, aA)   # q 几乎全在候选里：q 加几笔
        rows.append((c, strict, b_in_a, a_in_b, loose, am / max(1, aA)))
    like = sorted(rows, key=lambda r: -r[1])[:args.top]
    sub = sorted([r for r in rows if r[2] > 0.9 and r[1] >= 0.5 and 0.6 <= r[5] <= 0.97], key=lambda r: -r[1])[:args.top]
    sup = sorted([r for r in rows if r[3] > 0.9 and r[1] >= 0.5 and 0.6 <= 1 / max(1e-6, r[5]) <= 0.97], key=lambda r: -r[1])[:args.top]
    tr = []
    for name, fn in TRANS.items():
        T = fn(A)
        best = sorted(((c,) + metrics(T, m) for c, m in R.items()), key=lambda r: -r[1])[:4]
        tr += [(name,) + b for b in best]
    tr = sorted(tr, key=lambda r: -r[2])[:args.top]
    print(f'「{q}」的近形字（GB2312 {"全部" if args.all else "一级"}，{len(cands)} 个里比）')
    fmt = lambda rs: ' '.join(f'{r[0]}{r[1]:.2f}({r[4]:.2f})' for r in rs) or '无'
    print('像（严格重合度(宽松)）：', fmt(like))
    print('少一步（被它包含）：', fmt(sub))
    print('多一步（包含它）：', fmt(sup))
    print('转 / 翻：', ' '.join(f'{n}→{c}{iou:.2f}' for n, c, iou, _, _ in tr))
    if args.sheet:
        fb = font_of(args.font, args.wght, 96)
        items = [(q, '原字')] + [(r[0], f'像 {r[1]:.2f}') for r in like[:10]] + [(r[0], f'少一步 {r[1]:.2f}') for r in sub[:6]] + \
                [(r[0], f'多一步 {r[1]:.2f}') for r in sup[:6]] + [(c, f'{n} {iou:.2f}') for n, c, iou, _, _ in tr[:6]]
        sheet(items, fb, args.sheet, f'「{q}」的近形字：数字是重合度，只排顺序，好不好笑要看意思')


def crop(m):
    ys, xs = np.nonzero(m)
    return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def fit_into(small, big, n):
    """把 small 横竖各自缩放、平移，找它在 big 里最像的那一块（按归一化互相关：窗口里该有墨的地方有墨、该空的地方空着）。"""
    sm = crop(small); bh, bw = crop(big).shape
    P = 2 * n
    Bf = big.astype(float); Fb = np.fft.rfft2(Bf, (P, P)); K = max(1.0, Bf.sum())
    S = np.pad(Bf.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    best = None
    for sy in np.arange(0.30, 1.051, 0.05):
        for sx in np.arange(0.30, 1.051, 0.05):
            h, w = max(6, int(round(bh * sy))), max(6, int(round(bw * sx)))
            if h > n or w > n:
                continue
            sk = np.asarray(Image.fromarray(sm.astype(np.uint8) * 255).resize((w, h), Image.BILINEAR)) > 127
            k, m = sk.sum(), h * w
            if k < 20 or k >= m:
                continue
            ker = np.zeros((P, P)); ker[:h, :w] = sk[::-1, ::-1]
            inter = np.fft.irfft2(Fb * np.fft.rfft2(ker), (P, P))[h - 1:n, w - 1:n]
            w1 = S[h:n + 1, w:n + 1] - S[0:n - h + 1, w:n + 1] - S[h:n + 1, 0:n - w + 1] + S[0:n - h + 1, 0:n - w + 1]
            cov = inter - k * w1 / m
            ncc = cov / np.sqrt((k - k * k / m) * np.maximum(w1 - w1 * w1 / m, 1e-6))
            score = ncc + 0.5 * inter / K  # 同样像的时候，偏向能解释大字更多笔画的那个（不然会缩成一小块完美贴合）
            i = np.unravel_index(np.argmax(score), score.shape)
            if best is None or score[i] > best[0]:
                best = (score[i], sx, sy, sk, i[0], i[1])
    sc, sx, sy, sk, y0, x0 = best
    out = np.zeros((n, n), bool); out[y0:y0 + sk.shape[0], x0:x0 + sk.shape[1]] = sk
    prec = np.logical_and(out, dilate(big, 2)).sum() / max(1, out.sum())
    return out, sx, sy, sc, prec


def overlay(A, B):
    ov = np.full(A.shape + (3,), 255, np.uint8); ov[A & ~B] = (220, 60, 60); ov[B & ~A] = (40, 110, 230); ov[A & B] = (30, 30, 30)
    return ov


def pair(args):
    f = font_of(args.font, args.wght, int(N * 0.82)); a, b = args.a, args.b
    A, B = render(a, f), render(b, f)
    iou, b_in_a, a_in_b = metrics(A, B)
    loose = metrics(dilate(A), dilate(B))[0]
    b_in_ad = np.logical_and(B, dilate(A)).sum() / max(1, B.sum()); a_in_bd = np.logical_and(A, dilate(B)).sum() / max(1, A.sum())
    print(f'「{a}」→「{b}」 重合度 严格 {iou:.2f} / 宽松 {loose:.2f}；{b} 有 {b_in_ad:.0%} 在 {a}（描粗）里，{a} 有 {a_in_bd:.0%} 在 {b}（描粗）里')
    best = max(((n,) + metrics(fn(A), B) for n, fn in TRANS.items()), key=lambda r: r[1])
    print(f'转 / 翻以后最像：{best[0]} 重合度 {best[1]:.2f}')
    n = 360; fb = font_of(args.font, args.wght, int(n * 0.82))
    A2, B2 = render(a, fb, n), render(b, fb, n)
    rows = [(A2, B2, f'{a} → {b}   重合度 {iou:.2f}   叠图：红=只在{a}，蓝=只在{b}，黑=都有')]
    if args.align:
        At = TRANS[args.turn](A2) if args.turn else A2
        tries = []
        if args.into in ('auto', 'a'):
            Bf, sx, sy, sc, pr = fit_into(B2, At, n); tries.append((round(pr, 2), sc, True, At, Bf, f'把「{b}」横缩到 {sx:.2f}、竖缩到 {sy:.2f}，放进「{a}」'))
        if args.into in ('auto', 'b'):
            Af, sx, sy, sc, pr = fit_into(At, B2, n); tries.append((round(pr, 2), sc, False, Af, B2, f'把「{a}」横缩到 {sx:.2f}、竖缩到 {sy:.2f}，放进「{b}」'))
        # 两个方向都试：真正的部件关系里，小字缩进去以后几乎整个落在大字的笔画上
        _, _, into_a, Af, Bf, how = max(tries, key=lambda t: (t[0], t[1]))
        if args.turn:
            how = f'「{a}」先{args.turn}，' + how
        iou2 = metrics(Af, Bf)[0]; big, small = (Af, Bf) if into_a else (Bf, Af)
        extra = np.logical_and(big, ~dilate(small, 2)).sum() / max(1, big.sum())
        print(f'对齐后：{how}；重合度 {iou2:.2f}，大字里对不上的部分占它的 {extra:.0%}（看叠图里那一块是不是正好就是这一步）')
        rows.append((Af, Bf, f'对齐后：{how}   重合度 {iou2:.2f}'))
    if args.sheet:
        canvas = Image.new('RGB', (n * 3, (n + 40) * len(rows)), 'white'); d = ImageDraw.Draw(canvas)
        for r, (X, Y, title) in enumerate(rows):
            y = r * (n + 40)
            for i, m in enumerate((X, Y)):
                canvas.paste(Image.fromarray(np.where(m, 30, 255).astype(np.uint8)).convert('RGB'), (i * n, y + 40))
            canvas.paste(Image.fromarray(overlay(X, Y)), (2 * n, y + 40))
            d.text((8, y + 8), title, font=font_of(args.font, 500, 20), fill=(0, 0, 0))
        canvas.save(args.sheet); print('图：', args.sheet)


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest='mode', required=True)
    a = sp.add_parser('near'); a.add_argument('font'); a.add_argument('char'); a.add_argument('--wght', type=float, default=900)
    a.add_argument('--top', type=int, default=24); a.add_argument('--all', action='store_true'); a.add_argument('--sheet')
    b = sp.add_parser('pair'); b.add_argument('font'); b.add_argument('a'); b.add_argument('b'); b.add_argument('--wght', type=float, default=900); b.add_argument('--sheet')
    b.add_argument('--align', action='store_true'); b.add_argument('--turn', choices=list(TRANS)); b.add_argument('--into', choices=['auto', 'a', 'b'], default='auto')
    args = p.parse_args()
    (near if args.mode == 'near' else pair)(args)


if __name__ == '__main__':
    main()
