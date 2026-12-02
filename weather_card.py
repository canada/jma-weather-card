"""Generate a Japanese morning weather card from JMA forecasts (no AI)."""
import argparse
import datetime as dt
from pathlib import Path

from card_config import market_data, read_locations
from jma_forecast import JST, forecast
from svg_card import demo, svg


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

