import unittest
from unittest.mock import Mock, patch
from xml.etree.ElementTree import Element, SubElement, tostring
import pandas as pd
from b843_wis2 import BASE, PREFIX, NS, WIGOS, fetch_b843, summarize, _stamp, _decode

NOW = pd.Timestamp("2026-12-14T07:26:00Z")
MID = pd.Timestamp("2026-12-14T03:00:00Z")


def key(hour):
    return PREFIX + (MID + pd.Timedelta(hours=hour)).strftime("%Y%m%dT%H%M%S") + ".bufr4"


def row(hour, rain=1.2):
    return {"timestamp": MID + pd.Timedelta(hours=hour), "rain_hour_mm": rain,
            "temperature_c": 20.4, "humidity_pct": 95, "pressure_hpa": 961.9}


class TestB843(unittest.TestCase):
    def test_complete_day(self):
        result = summarize([row(0, 99), row(1, 0), row(2), row(3, 2), row(4, .6)], NOW)
        self.assertEqual(result["rain_today_mm"], 3.8)
        self.assertEqual(result["rain_hour_mm"], .6)
        self.assertEqual(result["temperature_c"], 20.4)
        self.assertEqual(result["valid_hours"], 4)
        self.assertEqual(result["expected_hours"], 4)

    def test_missing_is_not_zero(self):
        for rows in ([row(1), row(3), row(4)], [row(1), row(2, None), row(3), row(4)]):
            r = summarize(rows, NOW)
            self.assertIsNone(r["rain_today_mm"])
            self.assertEqual(r["valid_hours"], 3)
            self.assertEqual(r["expected_hours"], 4)

    def test_stale_and_future(self):
        r = summarize([row(1), row(5), row(-1)], NOW)
        self.assertIsNone(r["temperature_c"])
        self.assertIsNone(r["humidity_pct"])
        self.assertIsNone(r["rain_hour_mm"])
        self.assertEqual(r["rain_today_mm"], 1.2)
        self.assertEqual(r["observed_utc"], row(1)["timestamp"].isoformat())

    def test_midnight(self):
        r = summarize([row(0, 99)], MID + pd.Timedelta(minutes=25))
        self.assertIsNone(r["rain_today_mm"])
        self.assertEqual(r["expected_hours"], 0)
        self.assertEqual(r["rain_hour_mm"], 99)

    def test_exact_listing(self):
        root = Element("{" + NS["s"] + "}ListBucketResult")
        SubElement(root, "{" + NS["s"] + "}IsTruncated").text = "false"
        keys = [key(i) for i in range(-1, 6)] + [key(4).replace(WIGOS, "0-76-0-other")]
        for k in keys:
            obj = SubElement(root, "{" + NS["s"] + "}Contents")
            SubElement(obj, "{" + NS["s"] + "}Key").text = k
            SubElement(obj, "{" + NS["s"] + "}ETag").text = "test"
        session = Mock()
        session.get.return_value.content = tostring(root)
        loader = Mock(side_effect=lambda k, e: {"timestamp": _stamp(k), "rain_hour_mm": .5,
                                                 "temperature_c": 20.4, "humidity_pct": 95})
        result = fetch_b843(NOW, session, loader)
        self.assertEqual(result["rain_today_mm"], 2)
        self.assertEqual(loader.call_count, 5)
        self.assertEqual({c.args[0] for c in loader.call_args_list}, {key(i) for i in range(5)})
        self.assertEqual(session.get.call_args.kwargs["params"]["prefix"], PREFIX)

    def test_wrong_station_and_ranked_descriptors(self):
        values = {"numberOfSubsets": 1, "wigosIdentifierSeries": 0,
                  "wigosIssuerOfIdentifier": 76, "wigosIssueNumber": 0,
                  "wigosLocalIdentifierCharacter": "4300208000000644",
                  "year": 2026, "month": 12, "day": 14, "hour": 7, "minute": 0,
                  "#1#airTemperature": 293.55, "#1#relativeHumidity": 95,
                  "#1#nonCoordinatePressure": 96190, "#8#timePeriod": -60,
                  "#1#totalPrecipitationOrTotalWaterEquivalent": .6}
        with patch("eccodes.codes_bufr_new_from_file", return_value=1), patch("eccodes.codes_set"), \
             patch("eccodes.codes_release"), patch("eccodes.codes_get", side_effect=lambda h,k: values[k]), \
             patch("eccodes.codes_is_missing", side_effect=lambda h,k: k not in values):
            r = _decode(b"mock", key(4))
            self.assertEqual(r["temperature_c"], 20.4)
            self.assertEqual(r["humidity_pct"], 95)
            self.assertEqual(r["rain_hour_mm"], .6)
            values["#8#timePeriod"] = -120
            self.assertIsNone(_decode(b"mock", key(4))["rain_hour_mm"])
            values["wigosLocalIdentifierCharacter"] = "wrong"
            with self.assertRaises(ValueError):
                _decode(b"mock", key(4))


if __name__ == "__main__":
    unittest.main()
