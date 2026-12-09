#!/usr/bin/env python3
"""Draws the Seyble wiki's pixel art: the shield crest, category badges, favicons
and the pixel serif heading font. Output goes to wiki/assets/. Run from the repo root:

    python3 tools/make_wiki_art.py --alegreya path/to/Alegreya-Variable.ttf

Everything is drawn from code, so the art can be rebuilt or tuned. The heading font
is Alegreya (SIL Open Font License 1.1), rasterised to a 1-bit pixel grid and
saved as square outlines under the name "Seyble Pixel Serif".
"""
import argparse, os, random

from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(__file__), '..', 'wiki', 'assets')

# Palette: near-black, off-white, cool gray, moss green, amber.
OFFWHITE = (241, 236, 221, 255)
MOSS = [(46, 74, 48, 255), (42, 68, 44, 255), (52, 82, 56, 255), (38, 62, 41, 255)]
MOSS_LOW = (30, 50, 34, 255)
PINE = (14, 28, 20, 255)
PINE_FAR = (30, 52, 36, 255)
MOON = (240, 235, 219, 255)
MOON_SHADE = (205, 203, 187, 255)
AMBER = (217, 164, 65, 255)
GRAY = (143, 150, 158, 255)

W, H = 32, 40


def shield_mask():
    """Row ranges (x0, x1) for the shield: flat shoulders, straight sides, stepped point."""
    rows = []
    for y in range(H):
        if y == 0:
            rows.append((6, 25))
        elif y == 1:
            rows.append((1, 30))
        elif y < 24:
            rows.append((1, 30))
        else:
            k = (y - 23)
            shrink = int(round(k * 14.5 / 16))
            x0 = 1 + shrink
            x1 = 30 - shrink
            if x1 - x0 < 1:
                x0 = x1 = 15
            rows.append((x0, x1))
    rows[H - 1] = (15, 16)
    return rows


def in_mask(rows, x, y):
    if y < 0 or y >= H:
        return False
    a, b = rows[y]
    return a <= x <= b


def draw_crest(rng_seed=7):
    rng = random.Random(rng_seed)
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    px = im.load()
    rows = shield_mask()
    # base moss with a darker slope toward the foot
    for y in range(H):
        for x in range(W):
            if not in_mask(rows, x, y):
                continue
            c = rng.choice(MOSS)
            if y > 27:
                c = MOSS_LOW if rng.random() < 0.7 else c
            px[x, y] = c
    # distant pines behind
    def small_pine(cx, top, h, col):
        for i in range(h):
            half = (i * 2 // 3) + (0 if i < 2 else 1) if i < h - 3 else 0
            half = min(half, 3)
            for dx in range(-half, half + 1):
                x, y = cx + dx, top + i
                if in_mask(rows, x, y):
                    px[x, y] = col
        for t in range(2):
            x, y = cx, top + h + t
            if in_mask(rows, x, y):
                px[x, y] = col
    small_pine(6, 14, 11, PINE_FAR)
    small_pine(25, 15, 10, PINE_FAR)
    small_pine(9, 18, 8, PINE_FAR)
    small_pine(22, 19, 8, PINE_FAR)
    # moon
    cx, cy, r = 16.0, 13.0, 8.2
    for y in range(H):
        for x in range(W):
            d = ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) ** 0.5
            if d <= r and in_mask(rows, x, y):
                px[x, y] = MOON
                if (x * 7 + y * 13) % 11 == 0 and d < r - 1.5:
                    px[x, y] = MOON_SHADE
                if x < cx - 2 and (x + y) % 9 == 0 and d < r - 1.2:
                    px[x, y] = MOON_SHADE
            if r - 1.15 < d <= r + 0.6 and x + 0.5 > cx + 3.2 and in_mask(rows, x, y):
                px[x, y] = AMBER
    # the big pine, drawn over the moon: half-width per row from the tip down
    widths = [0, 1, 1, 2, 1, 2, 3, 3, 2, 3, 4, 4, 3, 4, 5, 5, 4, 5, 6, 6, 1, 1, 1, 1, 1, 1]
    top = 3
    cxp = 16
    for i, hw in enumerate(widths):
        y = top + i
        for dx in range(-hw, hw + 1):
            if in_mask(rows, cxp + dx, y):
                px[cxp + dx, y] = PINE
    # mist band near the foot
    for y in range(31, 36):
        for x in range(W):
            if in_mask(rows, x, y) and rng.random() < 0.18:
                px[x, y] = MOSS[2]
    # off-white border: any shield pixel with a 4-neighbour outside the shield
    for y in range(H):
        for x in range(W):
            if not in_mask(rows, x, y):
                continue
            edge = not (in_mask(rows, x - 1, y) and in_mask(rows, x + 1, y) and in_mask(rows, x, y - 1) and in_mask(rows, x, y + 1))
            diag = not (in_mask(rows, x - 1, y - 1) and in_mask(rows, x + 1, y - 1) and in_mask(rows, x - 1, y + 1) and in_mask(rows, x + 1, y + 1))
            if edge or (diag and y < 30 and False):
                px[x, y] = OFFWHITE
    # inner shade line under the border so the green reads as set into a frame
    for y in range(1, H - 1):
        for x in range(W):
            if px[x, y][3] and px[x, y] != OFFWHITE:
                nb = [px[x + dx, y + dy] for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if 0 <= x + dx < W and 0 <= y + dy < H]
                if any(n == OFFWHITE for n in nb) and px[x, y] in MOSS + [MOSS_LOW]:
                    px[x, y] = (24, 40, 28, 255)
    return im


# Category badge glyphs, 7x7. '#' off-white, 'a' amber.
GLYPHS = {
    'guides': ["..###..", ".#...#.", ".#.a.#.", ".#..a#.", ".#.a.#.", ".#...#.", "..###.."],
    'races': ["..###..", ".#####.", ".#.#.#.", ".#####.", "..###..", ".#.#.#.", "#.....#"],
    'magic': ["...a...", "...a...", ".#.a.#.", "#######", ".#.a.#.", "...a...", "...a..."],
    'roles': ["#######", "#.....#", "#..a..#", "#.aaa.#", ".#.a.#.", "..#.#..", "...#..."],
    'items': ["..###..", ".#...#.", "#######", "#.aaa.#", "#.aaa.#", "#.....#", "#######"],
    'monsters': [".#####.", "#######", "#.#.#.#", "#######", ".#####.", ".#.#.#.", ".#####."],
    'zones': ["...a...", "..###..", ".#####.", "...#...", "..###..", ".#####.", "...#..."],
    'quests': ["#######", "#.....#", "#.###.#", "#.....#", "#.##a.#", "#.....#", "#######"],
    'crafting': ["..####.", ".#####.", "...#...", "...#...", "...#...", "...#...", "..###.."],
    'farming': ["..a.a..", ".aa.aa.", "..aaa..", "...#...", "...#...", "..###..", ".#####."],
    'mounts': ["#.....#", "#.....#", "#.....#", "#.....#", "##...##", ".#####.", "..###.."],
    'npcs': ["..###..", ".#####.", "..###..", ".#####.", "#######", "#.###.#", "#.....#"],
    'towns': ["#.#.#.#", "#######", "#.....#", "#.###.#", "#.#a#.#", "#.#.#.#", "#######"],
}


def draw_badge(name, scale=1):
    """A small crest, 16x20 px, with a glyph on it."""
    bw, bh = 16, 20
    im = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    px = im.load()
    rows = []
    for y in range(bh):
        if y == 0:
            rows.append((3, 12))
        elif y < 12:
            rows.append((0, 15))
        else:
            k = y - 11
            s = int(round(k * 7.5 / 8))
            rows.append((s, 15 - s) if 15 - s > s else (7, 8))
    rows[bh - 1] = (7, 8)
    def inside(x, y):
        return 0 <= y < bh and rows[y][0] <= x <= rows[y][1]
    for y in range(bh):
        for x in range(bw):
            if inside(x, y):
                edge = not (inside(x - 1, y) and inside(x + 1, y) and inside(x, y - 1) and inside(x, y + 1))
                px[x, y] = OFFWHITE if edge else (MOSS[0] if (x + y) % 5 else MOSS[2])
    g = GLYPHS[name]
    ox, oy = 4, 5
    for gy, line in enumerate(g):
        for gx, ch in enumerate(line):
            x, y = ox + gx - 0, oy + gy - 1
            if ch == '#' and inside(x, y) and px[x, y] != OFFWHITE:
                px[x, y] = OFFWHITE
            elif ch == 'a' and inside(x, y) and px[x, y] != OFFWHITE:
                px[x, y] = AMBER
    return im


def save_scaled(im, path, scale):
    big = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
    big.save(path, optimize=True)


def make_svg(im, path, pad=0):
    w, h = im.size
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" shape-rendering="crispEdges">' % (w, h)]
    px = im.load()
    for y in range(h):
        x = 0
        while x < w:
            c = px[x, y]
            if c[3] == 0:
                x += 1
                continue
            x2 = x
            while x2 + 1 < w and px[x2 + 1, y] == c:
                x2 += 1
            out.append('<rect x="%d" y="%d" width="%d" height="1" fill="#%02x%02x%02x"/>' % (x, y, x2 - x + 1, c[0], c[1], c[2]))
            x = x2 + 1
    out.append('</svg>')
    open(path, 'w').write(''.join(out))


def make_font(alegreya, size, out_ttf, out_woff2):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    f = ImageFont.truetype(alegreya, size)
    f.set_variation_by_axes([800])
    asc, desc = f.getmetrics()
    U = 100  # font units per pixel
    chars = [chr(c) for c in range(32, 127)] + [chr(c) for c in range(0xA0, 0x100)] + list('\u2018\u2019\u201c\u201d\u2013\u2014\u00b7\u2022\u2026\u2212\u00d7')
    chars = list(dict.fromkeys(chars))
    glyph_order = ['.notdef']
    cmap = {}
    glyphs = {}
    metrics = {}
    def build(rects):
        pen = TTGlyphPen(None)
        for (x0, y0, x1, y1) in rects:
            pen.moveTo((x0 * U, y0 * U)); pen.lineTo((x0 * U, y1 * U)); pen.lineTo((x1 * U, y1 * U)); pen.lineTo((x1 * U, y0 * U)); pen.closePath()
        return pen.glyph()
    # .notdef: a hollow box
    glyphs['.notdef'] = build([(1, 0, 6, 1), (1, 9, 6, 10), (1, 1, 2, 9), (5, 1, 6, 9)])
    metrics['.notdef'] = (7 * U, 0)
    pad = 6
    for ch in chars:
        name = 'uni%04X' % ord(ch)
        glyph_order.append(name)
        cmap[ord(ch)] = name
        adv = max(1, int(round(f.getlength(ch))))
        if ch == ' ':
            glyphs[name] = build([])
            metrics[name] = (max(adv, size // 4) * U, 0)
            continue
        cw = adv + pad * 2 + 4
        base = asc + 4
        canvas = Image.new('L', (cw, base + desc + 6), 0)
        d = ImageDraw.Draw(canvas)
        d.fontmode = '1'
        d.text((pad, base), ch, font=f, fill=255, anchor='ls')
        cp = canvas.point(lambda v: 255 if v > 127 else 0).load()
        bw, bh = canvas.size
        # merge row runs, then merge equal runs vertically
        runs = {}
        for row in range(bh):
            x = 0
            while x < bw:
                if cp[x, row]:
                    x2 = x
                    while x2 + 1 < bw and cp[x2 + 1, row]:
                        x2 += 1
                    runs.setdefault((x, x2), []).append(row)
                    x = x2 + 1
                else:
                    x += 1
        rects = []
        for (x0, x1), rws in runs.items():
            rws.sort()
            start = prev = rws[0]
            for r in rws[1:] + [None]:
                if r is None or r != prev + 1:
                    ytop = base - start
                    ybot = base - prev - 1
                    rects.append((x0 - pad, ybot, x1 + 1 - pad, ytop))
                    if r is not None:
                        start = r
                if r is not None:
                    prev = r
        xs = [r[0] for r in rects] or [0]
        xe = [r[2] for r in rects] or [0]
        adv_px = max(adv, max(xe) + 1) if rects else adv
        glyphs[name] = build(rects)
        metrics[name] = (adv_px * U, min(xs) * U if rects else 0)
    fb = FontBuilder(size * U, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=(asc + 1) * U, descent=-(desc + 1) * U)
    fb.setupNameTable({'familyName': 'Seyble Pixel Serif', 'styleName': 'Regular',
                       'copyright': 'Pixel rendering of Alegreya, (c) The Alegreya Project Authors, SIL Open Font License 1.1'})
    fb.setupOS2(sTypoAscender=(asc + 1) * U, sTypoDescender=-(desc + 1) * U, usWinAscent=(asc + 2) * U, usWinDescent=(desc + 2) * U, sxHeight=7 * U, sCapHeight=10 * U)
    fb.setupPost()
    fb.save(out_ttf)
    from fontTools.ttLib import TTFont
    t = TTFont(out_ttf)
    t.flavor = 'woff2'
    t.save(out_woff2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--alegreya', default=os.path.join(os.path.dirname(__file__), '..', 'assets', 'fonts', 'Alegreya-Variable.ttf'))
    ap.add_argument('--font-size', type=int, default=16)
    a = ap.parse_args()
    os.makedirs(OUT + '/badges', exist_ok=True)
    os.makedirs(OUT + '/fonts', exist_ok=True)
    crest = draw_crest()
    crest.save(OUT + '/crest-32x40.png')
    save_scaled(crest, OUT + '/crest-128.png', 4)
    save_scaled(crest, OUT + '/crest-256.png', 8)
    make_svg(crest, OUT + '/crest.svg')
    # favicons
    fav = Image.new('RGBA', (32, 32), (0, 0, 0, 0))
    small = crest.resize((26, 32), Image.NEAREST)
    fav.paste(small, (3, 0), small)
    fav.save(OUT + '/favicon-32.png')
    icon180 = Image.new('RGBA', (180, 180), (13, 14, 15, 255))
    big = crest.resize((112, 140), Image.NEAREST)
    icon180.paste(big, (34, 20), big)
    icon180.save(OUT + '/apple-touch-icon.png')
    for name in GLYPHS:
        b = draw_badge(name)
        save_scaled(b, OUT + '/badges/%s.png' % name, 2)
        b.save(OUT + '/badges/%s-16x20.png' % name)
    make_font(a.alegreya, a.font_size, OUT + '/fonts/SeyblePixelSerif.ttf', OUT + '/fonts/SeyblePixelSerif.woff2')
    print('art done')


if __name__ == '__main__':
    main()
