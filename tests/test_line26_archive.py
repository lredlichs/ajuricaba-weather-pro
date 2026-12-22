import unittest
import pandas as pd
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from line26_archive import parse_archive,validate_proof,fetch_archive,UUID
from line26_accuracy import bounds,empty,recover_pending,eligible,MODELS,load
from line26_live import parse_current

DAY="2026-12-31"
START,END=bounds(DAY)


def response():
    rows=[{"ts":int(t.timestamp()),"arch_int":3600,"rainfall_mm":1.0} for t in
          pd.date_range(START+pd.Timedelta(hours=1),END,freq="h")]
    return {"station_id_uuid":UUID,"sensors":[{"lsid":7,"data_structure_type":11,"data":rows}]}


class ArchiveTests(unittest.TestCase):
    def test_full_month_rollover_with_authorized_history(self):
        proof=parse_archive(response(),START,END)
        self.assertEqual(validate_proof(proof,START,END),24)
        data=empty()
        data["days"][DAY]={"issued_utc":(START-pd.Timedelta(hours=3)).isoformat(),
                          "forecast":{m:24 for m in MODELS}}
        with patch("line26_accuracy.fetch_archive",return_value=proof):
            self.assertEqual(recover_pending(data,END+pd.Timedelta(hours=1),"key","secret"),1)
        self.assertTrue(eligible(DAY,data["days"][DAY],END+pd.Timedelta(hours=1)))

    def test_missing_duplicate_and_wrong_sensor_fail(self):
        body=response();body["sensors"][0]["data"].pop(5)
        self.assertIsNone(parse_archive(body,START,END))
        body=response();body["sensors"][0]["data"].append(body["sensors"][0]["data"][-1])
        self.assertIsNone(parse_archive(body,START,END))
        body=response();body["station_id_uuid"]="wrong"
        self.assertIsNone(parse_archive(body,START,END))

    def test_ambiguous_sensor_and_selection(self):
        body=response();body["sensors"].append({**body["sensors"][0],"lsid":8})
        self.assertIsNone(parse_archive(body,START,END))
        self.assertEqual(parse_archive(body,START,END,"8")["sensor_lsid"],8)

    def test_github_export_at_double_reset(self):
        import json
        with TemporaryDirectory() as root, patch("line26_accuracy.PATH",Path(root)/"rain_accuracy.json"):
            path = Path(root)/"line26_archive"/(DAY+".json")
            path.parent.mkdir()
            d=empty()
            d["days"][DAY]={"line26_mm":20}
            raw=response()
            raw["sensors"][0]["data"].pop()
            path.write_text(json.dumps(raw))
            self.assertEqual(recover_pending(d, END),0)
            path.write_text(json.dumps(response()))
            self.assertEqual(recover_pending(d, END),1)
            self.assertEqual(d["days"][DAY]["line26_closed_mm"],24)
            self.assertEqual(recover_pending(d, END),0)

    def test_without_keys_no_network(self):
        self.assertIsNone(fetch_archive(START,END))
        d=empty();d["days"][DAY]={}
        self.assertEqual(recover_pending(d,END+pd.Timedelta(hours=1)),0)
        self.assertNotIn("line26_complete",d["days"][DAY])

    def test_archive_proof_tamper(self):
        proof=parse_archive(response(),START,END)
        proof["total_mm"]=99
        self.assertIsNone(validate_proof(proof,START,END))

    def test_corrupt_ledger_not_overwritten(self):
        with TemporaryDirectory() as root:
            p=Path(root)/"rain_accuracy.json"
            p.write_text("damaged")
            with self.assertRaises(ValueError):
                load(p, strict=True)
            self.assertEqual(p.read_text(),"damaged")

    def test_official_current_counters_and_humidity(self):
        now=END+pd.Timedelta(minutes=5)
        data={"station_id_uuid":UUID,"sensors":[{"lsid":7,"data_structure_type":10,
             "data":[{"ts":int((now-pd.Timedelta(minutes=1)).timestamp()),"temp":68,"hum":80,
                     "rainfall_daily_mm":0,"rainfall_monthly_mm":0,"rainfall_year_mm":0}]}]}
        parsed=parse_current(data,now)
        self.assertEqual(parsed["relative_humidity_pct"],80)
        self.assertEqual(parsed["rain_month_mm"],0)
        self.assertEqual(parsed["rain_year_mm"],0)
        data["sensors"].append({**data["sensors"][0],"lsid":8})
        self.assertIsNone(parse_current(data,now)["rain_today_mm"])
        self.assertEqual(parse_current(data,now,sensor_lsid=7)["rain_today_mm"],0)
