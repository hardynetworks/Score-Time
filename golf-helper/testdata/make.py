"""Draws pretend Muni Golf screens for the text recognition tests (python3 make.py Rajdhani.ttf ChakraPetch.ttf).
Layout from photos of the real thing; names and scenery are made up."""
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
W, H = 1920, 1080
def F(n): return ImageFont.truetype(sys.argv[1], n)
def screen(name, top, panel, hole, club, size=(W, H)):
    im = Image.new("RGB", (W, H)); d = ImageDraw.Draw(im)
    for y in range(H): d.line((0, y, W, y), fill=(70, 110 + y // 12, 215 - y // 6) if y < 560 else (50, 120 - y // 20, 45))
    def box(x0, y0, x1, y1):
        nonlocal im, d
        o = Image.new("RGB", (x1 - x0, y1 - y0), (18, 20, 30)); im.paste(Image.blend(im.crop((x0, y0, x1, y1)), o, .8), (x0, y0)); d = ImageDraw.Draw(im)
    def unit(x, y, v, u, big=30, small=17, mid=False):
        w = d.textlength(v, F(big)) + (5 + d.textlength(u, F(small)) if u else 0)
        if mid: x -= w / 2
        d.text((x, y), v, font=F(big), fill="white")
        if u: d.text((x + d.textlength(v, F(big)) + 5, y + big - small - 1), u, font=F(small), fill="white")
    box(14, 14, 515, 78); d.text((24, 16), "Player", font=F(30), fill="white"); d.text((24, 52), "HDCP 9.9  Black", font=F(15), fill=(200, 200, 210))
    for cx, (v, u), l in zip((212, 274, 362, 470), top, ("TO PAR", "SHOT", "TO PIN", "ELEVATION")):
        unit(cx, 15, v, u, mid=True); d.text((cx, 52), l, font=F(16), fill=(215, 215, 225), anchor="ma")
    box(1608, 70, 1908, 428)
    names = ["APEX", "BALL SPEED", "RAW CARRY", "TOTAL SPIN", "CLUB SPEED", "HLA", "AOA", "VLA", "FACE TO TARGET", "CARRY", "CLUB PATH", "TOTAL"]
    units = ["ft", "mph", "yds", "rpm", "mph", "°", "°", "°", "°", "yds", "°", "yds"]
    for i, (n, u) in enumerate(zip(names, units)):
        x, y = 1622 + 155 * (i % 2), 78 + 59 * (i // 2); d.ellipse((x, y + 7, x + 5, y + 12), fill=(90, 170, 255)); d.text((x + 10, y), n, font=F(16), fill=(215, 215, 225))
        v = panel.get(n); unit(x, y + 19, v or "--", u if v else "", 27, 16)
    box(1595, 478, 1908, 1068); d.text((1602, 480), "Pretend Hills Golf Course", font=F(18), fill="white"); d.text((1602, 502), hole, font=F(18), fill="white")
    d.rectangle((1600, 530, 1902, 1000), fill=(110, 140, 80)); d.text((1700, 700), "150y", font=F(16), fill="white")
    box(40, 780, 290, 905); d.text((48, 784), "LIE", font=F(15), fill=(215, 215, 225)); d.text((48, 800), "Fairway", font=F(26), fill="white")
    box(40, 912, 290, 972); d.text((48, 915), "CLUB", font=F(15), fill=(215, 215, 225)); d.text((48, 934), club, font=F(27), fill="white"); d.text((250, 940), "RH", font=F(16), fill="white")
    box(40, 980, 290, 1060); d.text((48, 984), "Square Golf", font=F(24), fill="white"); d.text((60, 1012), "Connected", font=F(16), fill="white")
    im.resize(size, Image.LANCZOS).quantize(64).save(name)
tee = [("E", ""), ("1", ""), ("433.0", "YDS"), ("2.0", "YDS")]
screen("tee.png", tee, {}, "Hole 1 · Par 4 · 440 YDS", "Driver")
screen("fairway.png", [("-2", ""), ("2", ""), ("225.9", "YDS"), ("0.1", "YDS")], {"APEX": "71.0", "RAW CARRY": "172.9", "BALL SPEED": "114.6", "TOTAL SPIN": "4513", "HLA": "-2.4", "VLA": "14.8", "CARRY": "180.9", "TOTAL": "208.2"}, "Hole 1 · Par 4 · 440 YDS", "3 Wood")
screen("green.png", [("+3", ""), ("5", ""), ("29' 8\"", ""), ("0' 2\"", "")], {"APEX": "4.3", "RAW CARRY": "10.4", "BALL SPEED": "23.1", "TOTAL SPIN": "2949", "HLA": "-3.2", "VLA": "27.5", "CARRY": "9.8", "TOTAL": "19.6"}, "Hole 14 · Par 5 · 561 YDS", "Putter", (2560, 1440))
putt = {"APEX": "0.0", "RAW CARRY": "0.0", "BALL SPEED": "6.1", "TOTAL SPIN": "214", "HLA": "0.4", "VLA": "1.1", "CARRY": "0.0", "TOTAL": "14.2"}
screen("putt1.png", [("E", ""), ("3", ""), ("7' 3\"", ""), ("0' 1\"", "")], putt, "Hole 2 · Par 3 · 165 YDS", "Putter")
screen("putt2.png", [("-1", ""), ("4", ""), ("41' 11\"", ""), ("1' 0\"", "")], putt, "Hole 18 · Par 5 · 530 YDS", "Putter")
screen("putt3.png", [("+12", ""), ("2", ""), ("16' 5\"", ""), ("0' 4\"", "")], putt, "Hole 11 · Par 4 · 402 YDS", "Putter", (3840, 2160))


def bar(name, font, vals, panel=(78, 82, 108), text=(206, 204, 236), size=(W, H)):
    """Only the top panel, see-through and low in contrast, with arrows and no player name."""
    global F
    old, F = F, lambda n: ImageFont.truetype(font, n)
    im = Image.new("RGB", (W, H)); d = ImageDraw.Draw(im)
    for y in range(H): d.line((0, y, W, y), fill=(20 + y // 9, 105 + y // 9, 250))
    d.rounded_rectangle((14, 14, 420, 78), 8, fill=panel)
    for cx, (v, u), l in zip((60, 136, 238, 356), vals, ("TO PAR", "SHOT", "TO PIN", "ELEVATION")):
        w = d.textlength(v, F(30)) + (5 + d.textlength(u, F(17)) if u else 0); x = cx - w / 2
        if l == "ELEVATION": d.line((x - 8, 22, x - 8, 44), fill=(140, 200, 120), width=2); d.line((x - 13, 38, x - 8, 44, x - 3, 38), fill=(140, 200, 120), width=2)
        d.text((x, 15), v, font=F(30), fill=text)
        if u: d.text((x + d.textlength(v, F(30)) + 5, 28), u, font=F(17), fill=text)
        d.text((cx, 52), l, font=F(16), fill=tuple(c - 25 for c in text), anchor="ma")
    im.resize(size, Image.LANCZOS).quantize(64).save(name); F = old
for i, f in enumerate(sys.argv[1:]):
    bar(f"bar{i + 1}.png", f, [("E", ""), ("2", ""), ("351.2", "YDS"), ("1.1", "YDS")])
bar("bar3.png", sys.argv[1], [("-1", ""), ("3", ""), ("128.7", "YDS"), ("4.0", "YDS")], (120, 125, 150), (225, 222, 245), (1280, 720))
