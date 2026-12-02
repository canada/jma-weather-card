"""Get JMA forecasts and calculate sunrise, sunset and lunar phase."""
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

