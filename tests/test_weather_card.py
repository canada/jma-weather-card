"""Network-free checks for the public weather-card modules."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from card_config import read_locations
from jma_forecast import block_weather
from svg_card import backdrop

ROOT = Path(__file__).resolve().parents[1]


class PublicWeatherCardTests(unittest.TestCase):
    def test_example_is_chiyoda_only(self):
        locations = read_locations(ROOT / "locations.example.json")
        self.assertEqual(set(locations), {"13101"})
        self.assertEqual(locations["13101"][0], "千代田区")
        self.assertEqual(locations["13101"][2:4], ("130000", "130010"))

    def test_forecast_wins_over_probability(self):
        self.assertEqual(block_weather(("sun", "晴れ"), ("cloud", "くもり")), "cloud")
        self.assertEqual(block_weather(("snow", "雪"), ("rain", "雨")), "mix")
        self.assertIsNone(block_weather(("sun", "晴れ"), None))
        self.assertEqual(backdrop({"weather": "cloud", "v": 70}, {}, 6), "cloud")
        self.assertEqual(backdrop({"v": 29}, {}, 6), "sun")
        self.assertEqual(backdrop({"v": 30}, {}, 6), "rain")

    def test_cli_generates_svg_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sample.svg"
            subprocess.run([sys.executable, str(ROOT / "weather_card.py"), "--demo",
                            "--output", str(out)], check=True, capture_output=True)
            data = ElementTree.parse(out).getroot()
            self.assertEqual(data.attrib["width"], "960")
            text = "".join(data.itertext())
            for phrase in ("千代田区", "降水確率（東京）", "翌朝6時まで"):
                self.assertIn(phrase, text)

    def test_unknown_municipality_is_rejected(self):
        result = subprocess.run([sys.executable, str(ROOT / "weather_card.py"),
                                 "--demo", "--municipality", "99999"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("choose a municipality", result.stderr)

