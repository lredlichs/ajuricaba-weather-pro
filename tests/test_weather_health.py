import unittest
from forecast_site import LOCATION
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pandas as pd

import collect
from weather_health import (age_hours, forecast_checks, core_complete, periods,
                            collection_issues, station_check, can_preserve, GLOBAL_MODELS, FIELDS)
from source_provenance import parse_metadata
from line26_accuracy import LINE26_UUID

NOW = pd.Timestamp("2026-12-17T10:37:00Z")


def fixture(now=NOW):
    begin,end = periods(now)
    times=pd.date_range(begin,end,freq="h")
    comparison = {field:[{"time":t.isoformat(),**{m:1.0 for m in GLOBAL_MODELS},
                           **({"cptec_wrf":0.0} if field=="precipitation" else {})} for t in times]
                  for field in FIELDS}
    windows={t.isoformat():{"members":51,"above":{"1":40,"10":30,"25":5,"50":0}} for t in times}
    run = pd.Timestamp(now).floor("h")
    wrf = {"run_utc":run.isoformat(), "collected_utc":now.isoformat(),
           "accumulations":{str(i):0.0 for i in range(200)}}
    return {"location": LOCATION, "generated_utc":now.isoformat(), "wrf":wrf, "comparison":comparison,"policy_version":"v5-icon-gfs-ecmwf",
            "ensemble":{"model":"ecmwf_ifs025","members":51,"generated_utc":now.isoformat(),"windows":windows},
            "forecast":{"precipitation":[{"time":times[0].isoformat(),"consensus":1.0}]}}


class HealthTests(unittest.TestCase):
    def test_complete_snapshot(self):
        p=fixture()
        checks=forecast_checks(p,NOW)
        self.assertTrue(core_complete(checks))
        self.assertTrue(all(c["state"]=="ok" for c in checks.values()))
        self.assertTrue(can_preserve(p,NOW))

    def test_missing_hour_and_model(self):
        p=fixture()
        for row in p["comparison"]["precipitation"]:
            row.pop("ncep_gfs_global")
        p["comparison"]["temperature_2m"][2]["icon_global"]=None
        checks=forecast_checks(p,NOW)
        self.assertEqual(checks["ncep_gfs_global"]["state"],"partial")
        self.assertEqual(checks["icon_global"]["state"],"partial")
        self.assertFalse(core_complete(checks))

    def test_no_fake_zero_and_duplicate(self):
        p=fixture()
        p["comparison"]["precipitation"].append(p["comparison"]["precipitation"][-1])
        checks=forecast_checks(p,NOW)
        self.assertFalse(core_complete(checks))
        self.assertEqual(checks["cptec_wrf"]["state"],"missing")

    def test_ensemble_invalid_counts_and_stale(self):
        p=fixture()
        p["ensemble"]["windows"][NOW.ceil("h").isoformat()]["above"]["25"]=50
        self.assertEqual(forecast_checks(p,NOW)["ensemble"]["state"],"partial")
        p["ensemble"]["generated_utc"]=(NOW-pd.Timedelta(hours=13)).isoformat()
        self.assertEqual(forecast_checks(p,NOW)["ensemble"]["state"],"missing")

    def test_midnight_horizon(self):
        n=pd.Timestamp("2026-12-18T02:30Z")  # 23:30 local on Dec 17
        begin,end=periods(n)
        self.assertEqual(begin,pd.Timestamp("2026-12-18T03Z"))
        self.assertEqual(end,pd.Timestamp("2026-12-24T03Z"))
        self.assertTrue(core_complete(forecast_checks(fixture(n),n)))
        self.assertEqual(forecast_checks(fixture(n),n)["ensemble"]["coverage"]["days"]["expected"],6)

    def test_station_identity_timestamp_and_counters(self):
        reading={"station_uuid":LINE26_UUID,"observed_utc":(NOW-pd.Timedelta(minutes=3)).isoformat(),
                 "rain_today_mm":0.0,"rain_month_mm":13.0,"rain_year_mm":100.0}
        self.assertEqual(station_check(reading,NOW)["state"],"ok")
        self.assertEqual(station_check(reading,NOW+pd.Timedelta(hours=2))["state"],"partial")
        self.assertEqual(station_check({**reading,"station_uuid":"other"},NOW)["state"],"missing")
        self.assertEqual(station_check({**reading,"rain_month_mm":6000},NOW)["state"],"partial")

    def test_silent_failure_and_delayed_collect(self):
        checks=forecast_checks(fixture(),NOW)
        diag={"attempted_utc":NOW.isoformat(),"published_utc":NOW.isoformat(),
              "source_checks":checks,"forecast_errors":{},"forecast_state":"Dados coletados"}
        ledger={"updated_utc":NOW.isoformat(),"station_health":{"state":"ok"}}
        sky={"generated_utc":NOW.isoformat(),"models":list(GLOBAL_MODELS),"complete_models":3}
        self.assertEqual(collection_issues(diag,ledger,sky,NOW),[])
        self.assertEqual(collection_issues(diag,ledger,sky,NOW+pd.Timedelta(minutes=60)),[])
        self.assertEqual(collection_issues(diag,ledger,sky,NOW+pd.Timedelta(minutes=61)),["L26: coleta ausente ou atrasada"])
        diag["source_checks"]["cptec_wrf"]["state"]="missing"
        self.assertTrue(any("WRF" in i for i in collection_issues(diag,ledger,sky,NOW)))
        self.assertTrue(any("atrasada" in i for i in collection_issues(diag,ledger,sky,NOW+pd.Timedelta(hours=4))))

    def test_source_provenance_not_exact_forecast_run(self):
        m=parse_metadata({"last_run_initialisation_time":int((NOW-pd.Timedelta(hours=5)).timestamp()),
                          "last_run_availability_time":int((NOW-pd.Timedelta(hours=1)).timestamp()),
                          "update_interval_seconds":21600},NOW)
        self.assertEqual(m["state"],"reported")
        self.assertFalse(m["exact_forecast_run_verified"])
        self.assertEqual(parse_metadata({},NOW)["state"],"unavailable")
        self.assertIsNone(age_hours("unparseable",NOW))

    def test_failed_collection_preserves_existing_file(self):
        with TemporaryDirectory() as root, patch.object(collect,"DATA",Path(root)), patch.object(collect,"collect_operational_models",return_value=({},{"icon_global":"offline"})):
            p=Path(root)/"latest.json"
            collect.write_json(p,fixture())
            before=p.read_bytes()
            collect.main()
            self.assertEqual(p.read_bytes(),before)
            self.assertIn("falharam",collect.read_json(Path(root)/"diagnostics.json")["forecast_state"])

    def test_partial_collection_preserves_complete_snapshot(self):
        now=pd.Timestamp.now(tz="UTC")
        before=fixture(now)
        times=pd.date_range(now.ceil("h"),periods=192,freq="h",name="time")
        data={GLOBAL_MODELS[0]:pd.DataFrame({field:1.0 for field in FIELDS},index=times)}
        with TemporaryDirectory() as root, patch.object(collect,"DATA",Path(root)), patch.object(collect,"collect_operational_models",return_value=(data,{"ncep_gfs_global":"offline"})), patch.object(collect,"collect_hourly",return_value={}), patch.object(collect,"fetch_ensemble",return_value={}), patch.object(collect,"collect_metadata",return_value={}):
            p=Path(root)/"latest.json"
            collect.write_json(p,before)
            original=p.read_bytes()
            collect.main()
            self.assertEqual(p.read_bytes(),original)
            self.assertIn("preservado",collect.read_json(Path(root)/"diagnostics.json")["forecast_state"])

    def test_wrf_gap_alone_prevents_complete_publication(self):
        from weather_health import publication_complete
        p = fixture()
        p["comparison"]["precipitation"][-1]["cptec_wrf"] = None
        checks = forecast_checks(p, NOW)
        self.assertTrue(core_complete(checks))
        self.assertFalse(publication_complete(checks))
        self.assertFalse(can_preserve(p, NOW))

    def test_wrf_only_failure_preserves_valid_file(self):
        now = pd.Timestamp.now(tz="UTC")
        times = pd.date_range(now.ceil("h"), periods=192, freq="h", name="time")
        data = {m: pd.DataFrame(dict.fromkeys(FIELDS, 1.0), index=times) for m in GLOBAL_MODELS}
        with (TemporaryDirectory() as root, patch.object(collect, "DATA", Path(root)),
              patch.object(collect, "collect_operational_models", return_value=(data, {})),
              patch.object(collect, "collect_hourly", return_value={}),
              patch.object(collect, "fetch_ensemble", return_value={}),
              patch.object(collect, "collect_metadata", return_value={})):
            p = Path(root)/"latest.json"
            collect.write_json(p, fixture(now))
            original = p.read_bytes()
            collect.main()
            diag = collect.read_json(Path(root)/"diagnostics.json")
            self.assertTrue(core_complete(diag["source_checks"]))
            self.assertEqual(diag["source_checks"]["cptec_wrf"]["state"], "missing")
            self.assertIn("preservado", diag["forecast_state"])
            self.assertEqual(p.read_bytes(), original)

    def test_metadata_retry_and_domains(self):
        from source_provenance import fetch_metadata
        import requests
        with patch("source_provenance.requests.get") as get, patch("source_provenance.time.sleep"):
            response = get.return_value
            response.json.return_value = {"last_run_initialisation_time": "2025-12-17T00:00:00Z",
                                          "last_run_availability_time": "1765944000"}
            get.side_effect = [requests.Timeout(), response, response]
            for model, domain in (("icon_global", "dwd_icon"), ("ecmwf_ifs", "ecmwf_ifs")):
                info = fetch_metadata(model)
                self.assertEqual(info["state"], "reported")
                self.assertIn("/" + domain + "/", info["metadata_url"])
            self.assertEqual(get.call_count, 3)

    def test_pending_does_not_claim_current_run(self):
        from source_provenance import remember_last_report
        m = parse_metadata({"last_run_initialisation_time": NOW.isoformat(),
                            "last_run_availability_time": (NOW + pd.Timedelta(hours=1)).isoformat()}, NOW)
        self.assertEqual(m["state"], "pending")
        previous = {"latest_published_run_utc": (NOW - pd.Timedelta(hours=6)).isoformat()}
        remember_last_report(m, previous, NOW)
        self.assertNotIn("latest_published_run_utc", m)
        self.assertEqual(m["last_known_run_utc"], previous["latest_published_run_utc"])

    def test_pending_months_remain_until_each_close(self):
        ledger = {"start_date":"2026-12-14", "days":{"2026-12-31":{"line26_complete":False}}}
        def pending(t):
            stamp = pd.Timestamp(t, tz="America/Sao_Paulo")
            return [x for x in collection_issues({},ledger,{},stamp) if "fechamento" in x]
        self.assertFalse(pending("2027-01-01 00:59"))
        self.assertEqual(len(pending("2027-01-01 01:00")),1)
        self.assertEqual(len(pending("2027-01-22")),1)
        self.assertEqual(len(pending("2027-02-03")),2)
        ledger["days"]["2026-12-31"]["line26_complete"] = True
        self.assertIn("2027-01-31",pending("2027-02-03")[0])
        ledger["days"]["2027-01-31"] = {"line26_complete":True}
        self.assertFalse(pending("2027-02-03"))
