"""Render a weather-card dictionary to a self-contained SVG image."""
from html import escape
import math
import random


def backdrop(row, temps, hour):
    kind, pop = row.get("weather"), row.get("v")
    if kind is not None:
        return kind
    if pop is None:
        return "unknown"
    if pop > 0 and all(temps.get(h) is not None and temps[h] < 0
                       for h in (hour, hour + 3, hour + 6)):
        return "snow"
    return "sun" if pop < 30 else "rain" if pop <= 40 else "wet"


def svg(card):
    market = card.get("market") or {}
    w, h = 960, 880 if market else 800
    draw = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="title" xml:lang="ja">',
            '<title id="title">気象庁の朝の天気カード</title>',
            f'<rect width="960" height="{h}" fill="white"/>',
            '<g font-family="Noto Sans CJK JP, Yu Gothic, Hiragino Sans, sans-serif" fill="#232D39">']
    def txt(x, y, value, size, anchor="start", color="#232D39", bold=False):
        draw.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                    f'font-weight="{700 if bold else 400}" fill="{color}">'
                    f'{escape(str(value))}</text>')
    def circle(x, y, r, fill):
        draw.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}"/>')
    def line(x, y, xx, yy, color, width=2, extra=""):
        draw.append(f'<path d="M{x} {y}L{xx} {yy}" fill="none" stroke="{color}" '
                    f'stroke-width="{width}" stroke-linecap="round" {extra}/>')
    def moon_glyph(x, y, r, phase, rotation=0):
        side = 1 if phase <= 180 else -1
        k = math.cos(math.radians(phase))
        angles = [math.pi*j/24 for j in range(25)]
        points = [(side*r*math.sin(a), -r*math.cos(a)) for a in angles]
        points += [(side*r*k*math.sin(a), -r*math.cos(a)) for a in reversed(angles)]
        draw.append(f'<polygon transform="translate({x} {y}) rotate({rotation})" '
                    'fill="#FFF1A8" points="' +
                    ' '.join(f'{px:.2f},{py:.2f}' for px,py in points) + '"/>')

    txt(38, 88, card["location"], 49, bold=True)
    txt(332, 88, f'{card["year"]}年', 27, "end")
    txt(343, 88, card["date"], 49, bold=True)
    moon = card.get("moon") or {}
    if moon.get("phase") is not None:
        circle(636, 70, 21, "#465B7B")
        moon_glyph(636, 70, 21, moon["phase"])
    if card.get("sun"):
        for x, key in ((687, "rise"), (812, "set")):
            y = 70
            color = "#A66B00" if key == "rise" else "#AE5430"
            line(x-14, y+10, x+14, y+10, color, 3)
            draw.append(f'<path d="M{x-7} {y+10}a7 7 0 0 1 14 0" fill="none" stroke="{color}" stroke-width="3"/>')
            tip, arm = (y-15, y-10) if key == "rise" else (y-6, y-11)
            line(x, y-15, x, y-6, color, 3)
            line(x-4, arm, x, tip, color, 3)
            line(x+4, arm, x, tip, color, 3)
            txt(x+20, y+10, card["sun"][key], 30)

    key = card["icon"]
    if key in {"sun", "partly"}:
        cx, cy = (107, 221) if key == "sun" else (86, 198)
        circle(cx, cy, 34, "#F6AF22")
        for i in range(8):
            cs, sn = math.cos(i*math.pi/4), math.sin(i*math.pi/4)
            line(cx+43*cs, cy+43*sn, cx+55*cs, cy+55*sn, "#F6AF22", 5)
    if key != "sun":
        for x, y, r in ((75, 237, 25), (108, 222, 35), (143, 243, 24)):
            circle(x, y, r, "#93A9BF")
        draw.append('<rect x="74" y="238" width="68" height="28" fill="#93A9BF"/>')
        for x in (75,105,135):
            if key in {"rain","other"}:
                line(x, 275, x-4, 287, "#2B77BE", 4)
            if key in {"snow","other"}:
                circle(x+4, 292 if key == "other" else 278, 3.5, "#5E7E9F")
    txt(108, 337, card["summary"], min(37, 186//max(1,len(card["summary"]))), "middle", bold=True)
    for y, label, k, color in ((229, "最高", "max", "#A92734"), (337, "最低", "min", "#2265A3")):
        txt(220, y, label, 34, color=color, bold=True)
        value = card.get(k)
        txt(463, y, f"{value}°" if value is not None else "—", 67, "end", color, True)

    txt(523, 173, card["popLabel"], min(36, 390//len(card["popLabel"])), bold=True)
    temps = {p["h"]: p["v"] for p in card["temps"] if p["v"] is not None}
    for i, row in enumerate(card["pop"]):
        y = 188+i*63
        night = i == 2
        kind = backdrop(row, temps, 6+i*6)
        if night and kind == "sun":
            kind = "night"
        start, end = {
            "sun":("#FFDC87","#FFF5DB"), "night":("#BCC9ED","#E0EAFB"),
            "cloud":("#CBD5DF","#F4F6F8"), "rain":("#DBE4EB","#F6F9FA"),
            "wet":("#A6BDD4","#CEDEEE"), "snow":("#A3BCDA","#D8E7F7"),
            "mix":("#A3BCDA","#D8E7F7"), "unknown":("#F4F5F6","#F4F5F6")
        }[kind]
        draw.append(f'<defs><linearGradient id="bg{i}"><stop stop-color="{start}"/>'
                    f'<stop offset="1" stop-color="{end}"/></linearGradient>'
                    f'<clipPath id="clip{i}"><rect x="522" y="{y}" width="395" height="53" rx="12"/>'
                    '</clipPath></defs>')
        draw.append(f'<g clip-path="url(#clip{i})"><rect x="522" y="{y}" width="395" height="53" fill="url(#bg{i})"/>')
        if kind == "sun":
            for j in range(4):
                draw.append(f'<path d="M525 {y+12+j*7}l390 {j*13-22}v7z" fill="#FFF8D9"/>')
            circle(534, y+13, 21, "#F6BB45")
            circle(532, y+11, 18, "#FFD778")
        elif kind == "night":
            for x, dy, r in ((553,6,2),(699,16,3),(731,7,2),(760,27,3),(833,14,2),(901,5,2)):
                circle(x, y+dy, r, "white")
            if moon.get("nightPhase") is not None:
                moon_glyph(545,y+16,16,moon["nightPhase"],54)
        elif kind in {"rain","wet","cloud","snow","mix"}:
            for j in range(8):
                draw.append(f'<ellipse cx="{522+j*58}" cy="{y-3+j%3*3}" rx="40" ry="18" fill="{end}" opacity=".66"/>')
            rng = random.Random(521)
            count = {"wet":52,"rain":23,"snow":32,"mix":32}.get(kind,0)
            for j in range(count):
                x = 525 + 390*(j+rng.random())/max(count,1)
                yy = y+rng.randrange(4,53)
                if kind=="snow" or (kind=="mix" and j%2):
                    circle(round(x,1),yy,1+j%3,"#FFFFFF")
                else:
                    length = rng.randrange(5,12 if kind=="rain" else 16)
                    line(round(x,1),yy,round(x-length*.32,1),yy+length,"#46749A",1.4,
                         'opacity=".42"' if j%3 else 'opacity=".64"')
        draw.append('</g>')
        txt(553,y+38,row["h"].replace("〜","–"),33,bold=True)
        txt(900,y+42,"—" if row["v"] is None else f'{row["v"]}%',45,"end",bold=True)

    if market:
        for x, key, label, unit in ((42,"usdjpy","USD","円"), (335,"nikkei","NIK","円"), (628,"sp500","SPX","pt")):
            if key in market:
                price, delta = market[key]
                txt(x,407,label,25)
                txt(x+62,407,f"{price:,.2f}{unit}",27)
                if delta is not None:
                    color="#21664D" if delta>0 else "#A92734" if delta<0 else "#232D39"
                    txt(x+62,441,f"({delta:+,.2f})",24,color=color)
        draw.append('<g transform="translate(0 80)">')
    txt(40, 435, "気温の推移（°C）", 40, bold=True)
    txt(920, 435, "翌朝6時まで", 33, "end")
    hours = tuple(range(6,31,3))
    def tx(k):
        return 70+(k-6)*820/24
    def tint(value):
        stops = ((-5,"#548FDE"),(0,"#8FBFED"),(5,"#BCE0FA"),(10,"#DEF1F8"),
                 (16,"#D4EBD4"),(22,"#FFF2BC"),(27,"#FBD99E"),(31,"#FFC7A6"),(35,"#E97575"))
        for (a,c),(b,d) in zip(stops,stops[1:]):
            if value <= b:
                f=max(0,(value-a)/(b-a))
                return "#"+"".join(f"{round(int(c[i:i+2],16)*(1-f)+int(d[i:i+2],16)*f):02x}"
                                   for i in (1,3,5))
        return stops[-1][1]
    pts = sorted((k,v) for k,v in temps.items() if k in hours)
    if pts:
        lo, hi = min(v for _,v in pts)-1, max(v for _,v in pts)+1
        def ty(value):
            return round(666-145*(value-lo)/(hi-lo),1)
        colors=[(0,tint(pts[0][1]))]+[(tx(k)/960,tint(v)) for k,v in pts]+[(1,tint(pts[-1][1]))]
        draw.append('<defs><linearGradient id="temp">')
        for offset,color in colors:
            draw.append(f'<stop offset="{offset:.5f}" stop-color="{color}" stop-opacity=".86"/>')
        draw.append('</linearGradient></defs><rect x="0" y="457" width="960" height="262" fill="url(#temp)"/>')
        line(70,691,890,691,"#647C91")
        midnight=(tx(21)+tx(24))/2
        line(midnight,467,midnight,690,"#7C97AC",2,'stroke-dasharray="5 5"')
        for (a,v),(b,z) in zip(pts,pts[1:]):
            if b-a==3:
                line(tx(a),ty(v),tx(b),ty(z),"#244361",6)
        for k,v in pts:
            circle(tx(k),ty(v),7,"#244361")
            txt(tx(k),ty(v)-18,f"{v}°",40,"middle",bold=True)
    for k in hours:
        txt(tx(k),750,f"{k%24}時",32,"middle",bold=k>=24)
    txt(920,785,"気象庁データを加工して作成",21,"end",color="#4E5965")
    if market:
        draw.append("</g>")
    draw.append('</g></svg>')
    return '\n'.join(draw)+'\n'


def demo():
    return dict(location="",year=2026,date="6/18（木）",icon="partly",summary="晴れ→くもり",
                max=26,min=16,sun={"rise":"4:25","set":"19:00"},moon={"phase":53,"nightPhase":56},
                popLabel="",
                pop=[dict(h=f"{h}〜{h+6}時",v=v,weather=k)
                     for h,v,k in [(6,10,"sun"),(12,40,"rain"),(18,20,"sun")]],
                temps=[dict(h=h,v=v) for h,v in zip(range(6,31,3),[16,19,22,26,24,20,18,17,16])])

