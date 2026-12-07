"""从字体取指定字的轮廓，按闭合路径拆开，存成 JSON 给页面逐笔画动画用。
用法：python3 glyphs.py <字体.ttf> <输出.json> <字重> <字…>（要 fonttools：pip install fonttools；装了 uv 也可以 uv run --with fonttools python glyphs.py …）
例：python3 glyphs.py NotoSansSC-VF.ttf glyphs.json 900 千干虫中
坐标：字体单位（每 em 1000），y 朝下，原点在左上（y = ascent - 原 y）；字形视觉中心约 (500, 780)。
每条闭合路径一项：d（SVG 路径）、bbox、wind（'+' 实心笔画，'-' 挖空的洞）。判法：同一个字里面积最大的那条一定是实心，和它方向相同的算实心、相反的算洞（TrueType、CFF 两种字体的方向约定相反，这样两种都对）。
画的时候同一个字的所有轮廓放进一条路径、用 nonzero 填充，洞才挖得出来；做形变配对时实心配实心、洞配洞。"""
import json
import sys

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont


def fmt(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def contours_of(rec, asc):
    out, cur, pts = [], [], []

    def P(x, y):
        pts.append((x, asc - y))
        return f"{fmt(x)} {fmt(asc - y)}"

    def flat_q(p0, c, p1, n=8):
        return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0], (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1]) for t in (k / n for k in range(1, n + 1))]

    poly = []
    for op, args in rec.value:
        if op == "moveTo":
            x, y = args[0]; cur = [f"M{P(x, y)}"]; poly = [(x, asc - y)]
        elif op == "lineTo":
            x, y = args[0]; cur.append(f"L{P(x, y)}"); poly.append((x, asc - y))
        elif op == "qCurveTo":
            ctrl, end = list(args[:-1]), args[-1]
            if end is None:
                raise ValueError("不支持无起点的闭合二次曲线")
            for i, c in enumerate(ctrl):
                nxt = ((c[0] + ctrl[i + 1][0]) / 2, (c[1] + ctrl[i + 1][1]) / 2) if i < len(ctrl) - 1 else end
                p0 = poly[-1]; cc = (c[0], asc - c[1]); p1 = (nxt[0], asc - nxt[1])
                poly.extend(flat_q(p0, cc, p1))
                cur.append(f"Q{P(*c)} {P(*nxt)}")
        elif op == "curveTo":
            a, b, c = args
            cur.append(f"C{P(*a)} {P(*b)} {P(*c)}"); poly.append((c[0], asc - c[1]))
        elif op in ("closePath", "endPath"):
            if cur:
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                area = sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1] for i in range(len(poly))) / 2
                out.append({"d": "".join(cur) + "Z", "bbox": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)], "_area": area})
            cur, poly = [], []
            pts.clear()
    if out:
        big = max(out, key=lambda c: abs(c["_area"]))["_area"]
        for c in out:
            c["wind"] = "+" if (c.pop("_area") > 0) == (big > 0) else "-"
    return out


def main():
    src, dst, wght = sys.argv[1], sys.argv[2], float(sys.argv[3])
    chars = "".join(sys.argv[4:])
    font = TTFont(src)
    if "fvar" in font:
        font = instantiateVariableFont(font, {"wght": wght}, inplace=False)
    asc = font["hhea"].ascent
    cmap = font.getBestCmap(); gs = font.getGlyphSet()
    res = {"unitsPerEm": font["head"].unitsPerEm, "ascent": asc, "descent": font["hhea"].descent, "wght": wght, "glyphs": {}}
    for ch in dict.fromkeys(chars):
        name = cmap.get(ord(ch))
        if name is None:
            print("缺字", ch); continue
        pen = DecomposingRecordingPen(gs); gs[name].draw(pen)
        res["glyphs"][ch] = {"advance": gs[name].width, "contours": contours_of(pen, asc)}
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    for ch, g in res["glyphs"].items():
        print(ch, len(g["contours"]), " ".join(f"{c['wind']}{i}" for i, c in enumerate(g["contours"])))


if __name__ == "__main__":
    main()
