"""Generate a Japanese morning weather card from JMA forecasts (no AI)."""
import argparse
from html import escape
from pathlib import Path
import random
import concurrent.futures
import datetime as dt
import gzip
from io import BytesIO
import json
import math
import re
import sys
import urllib.request


JST = dt.timezone(dt.timedelta(hours=9))
UTC = dt.timezone.utc
BASE = "https://www.jma.go.jp/bosai/jmatile/data/wdist"
def read_locations(path):
    source = json.loads(path.read_text(encoding="utf-8"))
    locations = {}
    if not isinstance(source, dict) or not source:
        raise ValueError("expected a non-empty object keyed by municipality code")
    for code, cfg in source.items():
        if not re.fullmatch(r"[0-9]{5}", code):
            raise ValueError("expected a five-digit municipality code")
        if not all(isinstance(cfg[key], str) and cfg[key].strip()
                   for key in ("name", "precipitation_name", "forecast_office", "precipitation_area")):
            raise ValueError(f"{code}: missing location or forecast names/codes")
        if not all(re.fullmatch(r"[0-9]{6}", cfg[key])
                   for key in ("forecast_office","precipitation_area")):
            raise ValueError(f"{code}: expected six-digit JMA forecast codes")
        grid, solar = cfg["grid"], cfg["solar"]
        if len(grid) != 2 or len(solar) != 3 or not all(
            type(v) in (int,float) and math.isfinite(v) for v in (*grid,*solar)
        ) or not (-180 <= grid[0] <= 180 and -90 <= grid[1] <= 90
                   and -90 <= solar[0] <= 90 and -180 <= solar[1] <= 180):
            raise ValueError(f"{code}: invalid coordinates")
        locations[code] = (cfg["name"], grid, cfg["forecast_office"],
                           cfg["precipitation_area"], cfg["precipitation_name"], solar)
    return locations


COLORS = {(255,170,0):("sun","晴れ"), (170,170,170):("cloud","くもり"),
          (0,65,255):("rain","雨"), (160,210,255):("other","雨か雪"),
          (242,242,255):("snow","雪")}

def at(day, hour):
    return dt.datetime.combine(day, dt.time(0), JST) + dt.timedelta(hours=hour)

def stamp(t):
    return t.astimezone(UTC).strftime("%Y%m%d%H%M%S")

def get(url):
    with urllib.request.urlopen(url, timeout=8) as r:
        data = r.read(16*1024*1024+1)
    if len(data)>16*1024*1024:
        raise ValueError("Oversize JMA response")
    return gzip.decompress(data) if data.startswith(b"\x1f\x8b") else data

def layer(run, valid, e, f):
    return get(f"{BASE}/{stamp(run)}/none/{stamp(valid)}/surf/{e}/{f}")

def temp(run,valid,e,grid):
    features=json.loads(layer(run,valid,e,"data.geojson"))["features"]
    value=next(int(f["properties"]["value"]) for f in features
               if f["geometry"]["type"]=="Point" and f["geometry"]["coordinates"]==grid)
    if not -70<=value<=60:
        raise ValueError("Invalid temperature")
    return value

def weather(run,valid,grid):
    from PIL import Image
    lon,lat=grid
    n,z=1024,10
    x=(lon+180)/360*n
    y=(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n
    p=(int((x%1)*256),int((y%1)*256))
    with Image.open(BytesIO(layer(run,valid,"wm",f"{z}/{int(x)}/{int(y)}.png"))) as im:
        if im.size!=(256,256):
            raise ValueError("Unexpected JMA tile size")
        color=im.convert("RGBA").getpixel(p)
        if color[3]!=255:
            raise ValueError("JMA tile has no weather value")
        return COLORS[color[:3]]

def optional(f,*args):
    try:
        return f(*args)
    except (OSError,EOFError,ValueError,KeyError,StopIteration,ImportError) as e:
        print(f"{f.__name__}: {e}",file=sys.stderr)
        return None



def astro_time(t):
    import astronomy
    t=t.astimezone(UTC)
    return astronomy.Time.Make(t.year,t.month,t.day,t.hour,t.minute,t.second+t.microsecond/1e6)

def civil(t):
    return t.Utc().replace(tzinfo=UTC).astimezone(JST)

def sun_info(day,coordinates):
    import astronomy
    observer=astronomy.Observer(*coordinates)
    start=astro_time(at(day,0))
    result={}
    for key, direction in (("rise", astronomy.Direction.Rise), ("set", astronomy.Direction.Set)):
        event=astronomy.SearchRiseSet(astronomy.Body.Sun,observer,direction,start,1)
        if event is None or civil(event).date()!=day:
            raise ValueError("Sun event missing on requested JST date")
        time=civil(event)+dt.timedelta(seconds=30)
        result[key]=f"{time.hour}:{time.minute:02d}"
    return result

def evening_phase(day, new_at, quarter_at, phase):
    night=at(day,21)
    if night-new_at < dt.timedelta(days=2) or night>=quarter_at:
        return None
    return phase

def moon_info(day):
    import astronomy
    t=astro_time(at(day,21))
    noon=astronomy.MoonPhase(astro_time(at(day,12)))
    angle=astronomy.MoonPhase(t)
    visible=None
    if angle < 110:
        new=astronomy.SearchMoonPhase(0,t.AddDays(-12),12)
        if new is not None:
            quarter=astronomy.SearchMoonPhase(90,new,12)
            if quarter is not None:
                visible=evening_phase(day,civil(new),civil(quarter),angle)
    return {"phase":round(noon,2), "nightPhase":round(visible,2) if visible is not None else None}


def block_weather(first, second):
    """Use both 3h tiles for the 6h strip; never silently classify missing weather."""
    if first is None or second is None:
        return None
    kinds = {first[0], second[0]}
    if "other" in kinds or {"rain", "snow"} <= kinds:
        return "mix"
    for kind in ("snow", "rain", "cloud", "sun"):
        if kind in kinds:
            return kind
    return None

def forecast(day, area):
    name, grid, office, pop_area, pop_name, solar = area
    run=at(day,5)
    prior=at(day-dt.timedelta(days=1),17)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        hours=(6,9,12,15,18,21,24,27,30)
        ts={h:pool.submit(optional,temp,run,at(day,h),"temp_point",grid) for h in hours}
        ws={h:pool.submit(optional,weather,run,at(day,h),grid) for h in (9,12,15,18,21,24)}
        sun_f=pool.submit(optional,sun_info,day,solar)
        moon_f=pool.submit(optional,moon_info,day)
        max_f=pool.submit(optional,temp,run,at(day,18),"max_temp_point",grid)
        min_f=pool.submit(optional,temp,run,at(day,9),"min_temp_point",grid)
        vals={h:f.result() for h,f in ts.items()}
        if vals[6] is None:
            vals[6]=optional(temp,prior,at(day,6),"temp_point",grid)
        weather_vals={h:f.result() for h,f in ws.items()}
        tmax, tmin=max_f.result(),min_f.result()
        moon=moon_f.result()
        sun=sun_f.result()
        min_source=run if tmin is not None else None
        if tmin is None:
            tmin=optional(temp,prior,at(day,9),"min_temp_point",grid)
            if tmin is not None: min_source=prior
    # The map's valid time is the end of each three-hour weather period.
    # Summarize the three daytime intervals without inventing a daily local forecast.
    daytime=[weather_vals[h] for h in (12,15,18)]
    if not all(daytime) or tmax is None or len([v for v in vals.values() if v is not None])<2:
        raise SystemExit("地区の予報がまだ揃っていません。気象庁の5時発表後に再試行してください。")
    if tmin is not None and tmin>tmax:
        raise SystemExit("地区の最高・最低気温のデータが矛盾しています。")
    labels=list(dict.fromkeys(daytime))
    icon,summary=labels[0] if len(labels)==1 else ("partly" if {s[0] for s in labels}=={"sun","cloud"} else labels[0][0],"→".join(label for _,label in labels))
    pdoc=optional(lambda: json.loads(get(f"https://www.jma.go.jp/bosai/forecast/data/forecast/{office}.json"))[0]) or {}
    pops={}
    if pdoc and dt.datetime.fromisoformat(pdoc["reportDatetime"]).astimezone(JST).date()==day:
        for s in pdoc["timeSeries"]:
            for area in s["areas"]:
                if area["area"]["code"]==pop_area and "pops" in area:
                    for when,v in zip(s["timeDefines"],area["pops"]):
                        t=dt.datetime.fromisoformat(when).astimezone(JST)
                        if t.date()==day and re.fullmatch(r"\d{1,3}",v) and int(v)<=100:
                            pops[t.hour]=int(v)
    return dict(
        location=name,popLabel=f"降水確率（{pop_name}）",year=day.year,
        date=f"{day.month}/{day.day}（{'月火水木金土日'[day.weekday()]}）",
        icon=icon,summary=summary,max=tmax,min=tmin,
        moon=moon,sun=sun,
        minSource=min_source.isoformat() if min_source else None,
        release="5時",popSource=pdoc.get("reportDatetime"),
        temps=[dict(h=h,v=vals[h]) for h in hours if vals[h] is not None],
        pop=[dict(h=f"{h}〜{h+6}時",v=pops.get(h),weather=block_weather(weather_vals[h+3],weather_vals[h+6])) for h in (6,12,18)]
    )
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


def market_data(path):
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or set(obj) - {"usdjpy","nikkei","sp500"}:
        raise ValueError("market JSON: expected only usdjpy, nikkei and sp500 keys")
    result = {}
    for key, quote in obj.items():
        price = quote["value"]
        delta = quote.get("delta")
        if type(price) not in (int,float) or not math.isfinite(price) or price <= 0:
            raise ValueError(f"market JSON: invalid price for {key}")
        if delta is not None and (type(delta) not in (int,float) or not math.isfinite(delta)):
            raise ValueError(f"market JSON: invalid change for {key}")
        result[key] = (price,delta)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("locations.example.json"),
                        help="Location configuration file (the default is the public example)")
    parser.add_argument("--municipality", help="Five-digit code; optional if config has only one location")
    parser.add_argument("--date", type=dt.date.fromisoformat, default=dt.datetime.now(JST).date(),
                        help="JST date (JMA live forecast only; not a historical archive)")
    parser.add_argument("--output", type=Path, default=Path("weather-card.svg"))
    parser.add_argument("--demo", action="store_true", help="Render synthetic data without network calls")
    parser.add_argument("--market-json",type=Path,help="Optional user-supplied market quotes (no network fetch)")
    args=parser.parse_args()
    try:
        locations=read_locations(args.config)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as err:
        parser.error(f"location config: {err}")
    code=args.municipality
    if code is None and len(locations)==1:
        code=next(iter(locations))
    if code not in locations:
        parser.error(f"choose a municipality from the configuration: {', '.join(locations)}")
    area=locations[code]
    data=demo() if args.demo else forecast(args.date, area)
    if args.demo:
        data.update(location=area[0],popLabel=f"降水確率（{area[4]}）")
    if args.market_json:
        try:
            data["market"]=market_data(args.market_json)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError) as err:
            parser.error(str(err))
    args.output.write_text(svg(data),encoding="utf-8")
    print(args.output)


if __name__=="__main__":
    main()

