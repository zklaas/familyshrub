"""Draw the FamilyShrub icon: a juniper bush — spreading blue-green scaly foliage with
dusky blue berries — on a soft ground shadow (Pillow)."""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "icons")
os.makedirs(OUT, exist_ok=True)


def draw(n=1024):
    rnd = random.Random(7)
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    s = n / 1024
    # ground shadow
    sh = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([110 * s, 800 * s, 914 * s, 920 * s], fill=(40, 50, 30, 120))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18 * s)))
    d = ImageDraw.Draw(im)
    # short woody trunk and a couple of low branches
    bark = (96, 66, 40)
    d.polygon([(470 * s, 860 * s), (555 * s, 860 * s), (535 * s, 700 * s), (490 * s, 700 * s)], fill=bark)
    for x0, x1, y1 in ((500, 330, 720), (525, 700, 730)):
        d.line([(x0 * s, 800 * s), (x1 * s, y1 * s)], fill=bark, width=int(26 * s))
    # foliage: a wide, low mound built from many small uneven tufts (back to front),
    # darker low down and lighter where the light catches the top
    dark, light = (30, 74, 70), (128, 176, 156)
    mix = lambda t: tuple(int(a + (b - a) * max(0, min(1, t))) for a, b in zip(dark, light))

    def inside(x, y):            # mound outline: half-ellipse with a lumpy top
        dx = (x - 512) / 420
        top = 300 + 60 * math.sin(x / 47.0) * 0.4 + 140 * dx * dx * 2.2
        return 790 - (790 - top) * max(0, 1 - dx * dx) ** 0.5 <= y <= 800 and abs(dx) <= 1

    tufts = []
    while len(tufts) < 260:
        x, y = rnd.uniform(80, 944), rnd.uniform(250, 810)
        if inside(x, y):
            tufts.append((x, y, rnd.uniform(34, 62)))
    tufts.sort(key=lambda u: u[1])
    sprays = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sprays)
    for x, y, r in sorted(tufts, key=lambda u: -u[1] if False else u[1]):
        t = 0.95 - (y - 250) / 560 + rnd.uniform(-.12, .12)
        # irregular tuft: a ring of small lobes
        lobes = rnd.randint(6, 9)
        pts = []
        for kk in range(lobes * 2):
            a = 2 * math.pi * kk / (lobes * 2)
            rr = r * (1.0 if kk % 2 == 0 else 0.72) * rnd.uniform(.85, 1.1)
            pts.append(((x + rr * math.cos(a)) * s, (y + rr * 0.8 * math.sin(a)) * s))
        d.polygon(pts, fill=mix(t - .18))
        d.ellipse([(x - r * .62) * s, (y - r * .62) * s, (x + r * .5) * s, (y + r * .4) * s], fill=mix(t))
        # scaly sprays on the tuft
        for _ in range(7):
            a = rnd.uniform(0, 2 * math.pi)
            px, py = x + r * .55 * math.cos(a), y + r * .45 * math.sin(a)
            ang = rnd.uniform(-2.5, -0.6)
            ln = rnd.uniform(14, 26)
            col = mix(t + rnd.uniform(.1, .35)) + (235,)
            x2, y2 = px + ln * math.cos(ang), py + ln * math.sin(ang)
            sd.line([(px * s, py * s), (x2 * s, y2 * s)], fill=col, width=max(1, int(4 * s)))
            for k2 in (0.4, 0.75):
                qx, qy = px + (x2 - px) * k2, py + (y2 - py) * k2
                for side in (-1, 1):
                    a2 = ang + side * 0.85
                    sd.line([(qx * s, qy * s), ((qx + 8 * math.cos(a2)) * s, (qy + 8 * math.sin(a2)) * s)],
                            fill=col, width=max(1, int(3 * s)))
        im.alpha_composite(sprays)
        sprays = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sprays)
        d = ImageDraw.Draw(im)
    clumps = [(x, y, r, r * .8, 0) for x, y, r in tufts if y < 700]
    d = ImageDraw.Draw(im)
    # juniper berries: dusky blue with a pale bloom and a highlight
    for _ in range(22):
        cx, cy, rx, ry, t = rnd.choice(clumps)
        a = rnd.uniform(0, 2 * math.pi)
        r = math.sqrt(rnd.random()) * 0.5
        x, y = cx + r * rx * math.cos(a), cy + r * ry * math.sin(a)
        br = rnd.uniform(12, 17)
        d.ellipse([(x - br) * s, (y - br) * s, (x + br) * s, (y + br) * s], fill=(58, 72, 130), outline=(36, 44, 88),
                  width=max(1, int(3 * s)))
        d.ellipse([(x - br * .7) * s, (y - br * .7) * s, (x + br * .5) * s, (y + br * .5) * s], fill=(104, 120, 172))
        d.ellipse([(x - br * .45) * s, (y - br * .5) * s, (x - br * .1) * s, (y - br * .15) * s], fill=(214, 222, 240))
    return im


big = draw()
for size in (16, 24, 32, 48, 64, 128, 256, 512):
    big.resize((size, size), Image.LANCZOS).save(os.path.join(OUT, f"familyshrub-{size}.png"))
big.resize((256, 256), Image.LANCZOS).save(
    os.path.join(OUT, "familyshrub.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
big.resize((1024, 1024), Image.LANCZOS).save(os.path.join(OUT, "familyshrub.icns"))
print("icons written to", OUT)
