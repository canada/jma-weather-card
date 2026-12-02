"""Read and validate location and optional market-data files."""
import json
import math
import re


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

