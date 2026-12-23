"""Browser layout regression check using time-shifted copies of saved forecasts.
No live weather API calls, no modification of committed data.
"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import pandas as pd
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/"dashboard-screenshots"
PORT=8765
URL=f"http://127.0.0.1:{PORT}"
OUTPUT.mkdir(exist_ok=True)


def prepare(folder):
    sys.path.insert(0, str(ROOT))
    from forecast_site import LOCATION
    for path in ROOT.glob("*.py"):
        shutil.copy2(path,folder/path.name)
    shutil.copytree(ROOT/".streamlit",folder/".streamlit")
    shutil.copytree(ROOT/"data",folder/"data")
    now=pd.Timestamp.now(tz="UTC")
    for name,groups in [("latest.json",("forecast","comparison")),("sky.json",())]:
        path=folder/"data"/name
        if not path.exists():
            raise RuntimeError(f"Missing saved fixture {name}")
        d=json.loads(path.read_text(encoding="utf-8"))
        shift=now.floor("h")-pd.Timestamp(d["generated_utc"]).floor("h")
        d["location"]=LOCATION
        d["generated_utc"]=now.isoformat()
        if groups:
            for group in groups:
                for rows in d.get(group,{}).values():
                    for row in rows:
                        row["time"]=(pd.Timestamp(row["time"])+shift).isoformat()
        else:
            for row in d.get("rows",[]):
                row["time"]=(pd.Timestamp(row["time"])+shift).isoformat()
        if groups:
            # Test-only migration of the old fixture; no live snapshot relabeling.
            d["policy_version"]="v5-icon-gfs-ecmwf"
            d["models"]=["icon_global","ncep_gfs_global","ecmwf_ifs"]
            for rows in d.get("comparison",{}).values():
                for row in rows:
                    if "jma_gsm" in row and "ecmwf_ifs" not in row:
                        row["ecmwf_ifs"]=row.pop("jma_gsm")
            d["wrf"] = {"run_utc": now.floor("12h").isoformat(),
                        "collected_utc": now.isoformat(),
                        "accumulations": {str(step): round(step * 0.2, 1) for step in range(181)}}
            local_start=now.tz_convert("America/Sao_Paulo").normalize().tz_convert("UTC")
            windows={p.isoformat():{"members":51,"above":{"1":45,"10":30,"25":15,"50":5}}
                     for p in pd.date_range(local_start,periods=8*24,freq="h")}
            d["ensemble"]={"model":"ecmwf_ifs025","generated_utc":now.isoformat(),"members":51,"windows":windows}
        else:
            d["models"]=["icon_global","ncep_gfs_global","ecmwf_ifs"]
        path.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
    # Test-only completed-day ledger, never written to the live data directory.
    from datetime import timedelta
    day = (now.tz_convert("America/Sao_Paulo").date() - timedelta(days=1)).isoformat()
    start = pd.Timestamp(day,tz="America/Sao_Paulo").tz_convert("UTC")
    end = start + pd.Timedelta(days=1)
    if start.tz_convert("America/Sao_Paulo").month != end.tz_convert("America/Sao_Paulo").month:
        start -= pd.Timedelta(days=1)
        end -= pd.Timedelta(days=1)
        day = start.tz_convert("America/Sao_Paulo").date().isoformat()
    uuid = "2fd50acd-d02b-4b69-9214-0fa4de00f703"
    before = {"station_uuid":uuid,"observed_utc":(end-pd.Timedelta(hours=2)).isoformat(),
              "rain_today_mm":24,"rain_month_mm":124,"rain_year_mm":524}
    after = {"station_uuid":uuid,"observed_utc":min(now,end+pd.Timedelta(minutes=10)).isoformat(),
             "rain_today_mm":2,"rain_month_mm":128,"rain_year_mm":528}
    record = {"forecast_source_location":LOCATION, "issued_utc":(start-pd.Timedelta(hours=4)).isoformat(),
              "forecast":{"icon_global":25,"ncep_gfs_global":29,"ecmwf_ifs":42,"cptec_wrf":31},
              "line26_mm":24,
              "line26_through":before["observed_utc"],"line26_complete":True,"line26_closed_mm":26,
              "line26_close":{"method":"weatherlink-month-year-reconciliation-v1",
                              "start_utc":start.isoformat(),"end_utc":end.isoformat(),
                              "before":before,"after":after}}
    # Include a pre-migration day without adding it to the L26 ranking.
    import copy
    old = copy.deepcopy(record)
    old.pop("forecast_source_location")
    delta = pd.Timedelta(days=1 if int(day[-2:]) != 1 else 2)
    old_day = (pd.Timestamp(day) - delta).date().isoformat()
    close = old["line26_close"]
    for obj, key in [(old, "issued_utc"), (old, "line26_through"), (close, "start_utc"),
                     (close, "end_utc"), (close["before"], "observed_utc"), (close["after"], "observed_utc")]:
        obj[key] = (pd.Timestamp(obj[key]) - delta).isoformat()
    today = now.tz_convert("America/Sao_Paulo").date()
    tomorrow = today + timedelta(days=1)
    pending_forecast = {"icon_global":1,"ncep_gfs_global":2,"ecmwf_ifs":3,"cptec_wrf":4}
    (folder/"data"/"rain_accuracy.json").write_text(json.dumps(
        {"schema":3,"station":"SIMAGRORS064","days":{
            day:record, old_day:old,
            today.isoformat():{"forecast_source_location":LOCATION,"forecast":pending_forecast,"line26_mm":0,"line26_through":now.isoformat()},
            tomorrow.isoformat():{"forecast_source_location":LOCATION,"forecast":pending_forecast},
        }}),encoding="utf-8")
    # Deterministic, current station reading: no calls to the live network.
    (folder/"line26_public.py").write_text(
        'import pandas as pd\n'
        'def fetch_public():\n'
        '    stamp = pd.Timestamp.now(tz="UTC") - pd.Timedelta(seconds=1)\n'
        '    return {"station_uuid": "2fd50acd-d02b-4b69-9214-0fa4de00f703", '
        '"observed_utc": stamp.isoformat(), "rain_today_mm": 12.4, '
        '"temperature_c": 21.5, "relative_humidity_pct": 87}\n',
        encoding="utf-8")


def check_layout(browser,width,height,label):
    page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
    page.goto(URL,wait_until="domcontentloaded")
    page.locator(".wx-shell").wait_for(timeout=60000)
    page.locator(".wx-week").wait_for(timeout=60000)
    page.locator(".wx-live-grid").wait_for(timeout=60000)
    assert page.locator(".wx-live-station").count() == 1
    assert "EST1 - L26" in page.locator(".wx-live-station").nth(0).inner_text()
    live_text = page.locator(".wx-line26").inner_text()
    assert "EST1 - L26" in live_text and "21,5" in live_text and "12,4" in live_text and "87%" in live_text
    assert page.locator(".wx-future-rain-grid .wx-model-wrf").is_visible()
    assert "B843" not in page.locator(".wx-shell").inner_text()
    assert "Estação Local" in page.locator(".wx-shell").inner_text()
    page.evaluate("document.fonts.ready")
    update = page.locator(".wx-future-rain-grid + .wx-forecast-update")
    assert update.is_visible()
    assert update.locator(".wx-l26-status").is_visible()
    assert "Última atualização" in update.inner_text()
    assert ":" in update.locator("b").inner_text()
    assert page.locator(".wx-shell .wx-forecast-details").count() == 0
    assert page.locator(".wx-shell .wx-clock").count() == 0
    assert page.locator(".wx-line26 [role=status]").inner_text() == "Atualizada"
    assert "Última medição" in live_text
    for text in ("GitHub", "WeatherLink", "Medição há", "Leitura recente", "coleta salva"):
        assert text not in page.locator(".wx-shell").inner_text()
    page.screenshot(path=str(OUTPUT/f"{label}.png"))
    assert page.locator('[data-testid="stException"]').count()==0,"Streamlit runtime error"
    data=page.evaluate("""() => {
        const hero=document.querySelector('.wx-shell');
        const header=document.querySelector('[data-testid="stHeader"]');
        const result={heroTop:hero.getBoundingClientRect().top,
            headerBottom:header?header.getBoundingClientRect().bottom:0,
            viewport:document.documentElement.clientWidth, overflow:[], cells:[]};
        for(const node of document.querySelectorAll('.wx-shell,.wx-live-grid,.wx-week')){
            const r=node.getBoundingClientRect();
            if(r.left < -1 || r.right > result.viewport+1 || node.scrollWidth > node.clientWidth+2)
                result.overflow.push({className:node.className,left:r.left,right:r.right,scroll:node.scrollWidth,client:node.clientWidth});
        }
        for(const node of document.querySelectorAll('.wx-week-row:not(.wx-week-head) .wx-period-data,.wx-week-row:not(.wx-week-head) .wx-week-temp,.wx-week-row:not(.wx-week-head) .wx-week-rain,.wx-week-row:not(.wx-week-head) .wx-week-wind,.wx-metric,.wx-head,.wx-range')){
            const r=node.getBoundingClientRect(), row=node.closest('.wx-week-row,.wx-shell').getBoundingClientRect();
            if(r.left<row.left-1 || r.right>row.right+1 || node.scrollWidth>node.clientWidth+3)
                result.cells.push({className:node.className,width:r.width,scroll:node.scrollWidth,client:node.clientWidth});
        }
        return result;
    }""")
    print(label,json.dumps(data,ensure_ascii=False),flush=True)
    assert data["heroTop"]>=data["headerBottom"]-1, f"Header clipped: {data}"
    assert not data["overflow"],f"Horizontal section overflow: {data}"
    assert not data["cells"],f"Forecast cell overflow: {data}"
    assert page.locator(".wx-week-row:not(.wx-week-head)").count()==7
    stripes = page.locator(".wx-week-row:not(.wx-week-head)")
    first_bg = stripes.nth(0).evaluate("(el) => getComputedStyle(el).backgroundColor")
    second_bg = stripes.nth(1).evaluate("(el) => getComputedStyle(el).backgroundColor")
    assert first_bg != second_bg, f"Daily rows need readable zebra contrast: {first_bg}"
    assert page.locator(".wx-week-row-click").count()==7
    assert page.locator(".wx-compact-view").count() == 0, "Old single mean-rainfall label must be gone"
    rows = page.locator(".wx-week.wx-compact-week .wx-week-row")
    assert rows.count() == 7
    assert page.locator(".wx-rain-models").count() == 7
    assert page.locator(".wx-rain-models .wx-rain-model-line").count() == 28
    assert page.locator(".wx-rain-models .wx-ens-prob").count()==7
    assert "59%" in page.locator(".wx-rain-models .wx-ens-prob").nth(1).inner_text()
    assert "4,8" in rows.nth(1).locator(".wx-model-wrf").inner_text()
    for day in range(7):
        texts = rows.nth(day).locator(".wx-rain-model-line").all_inner_texts()
        assert len(texts) == 4 and all(m in t for m,t in zip(("ICON","GFS","ECMWF","WRF"),texts)), texts
        assert all(("mm" in t or "—" in t) for t in texts), texts
    assert "Chuva em 24h" not in page.locator(".wx-shell").inner_text()
    assert page.locator(".wx-detail").count()==0, "The hourly table must not appear on the home screen"
    assert page.get_by_role("radio", name="Windy").count() == 0
    assert page.locator("iframe[src*='windy'],iframe[src*='rainviewer']").count() == 0
    tabs = page.get_by_role("tab")
    assert tabs.count() == 2, "Exactly two tabs required"
    assert page.locator(".wx-model-ranking:visible").count() == 0
    if label in ("desktop", "mobile"):
        page.locator(".wx-week-row-click").nth(1).click()
        page.get_by_role("dialog").wait_for(timeout=45000)
        page.get_by_role("dialog").locator(".wx-detail").wait_for(timeout=45000)
        assert page.get_by_role("dialog").locator(".wx-detail").count()==1
        popup_rows = page.get_by_role("dialog").locator(".wx-detail tbody tr")
        assert popup_rows.count() > 1
        hourly_headers = page.get_by_role("dialog").locator(".wx-detail thead th").all_inner_texts()
        assert all(model in hourly_headers for model in ("ICON (mm)","GFS (mm)","ECMWF (mm)","WRF (mm)")), hourly_headers
        assert "Chuva (mm)" not in hourly_headers, "No mean rain column in hourly popup"
        assert page.get_by_role("dialog").locator(".wx-rain-day-total-models .wx-rain-model-line").count() == 4
        assert "ECMWF ENS" in page.get_by_role("dialog").locator(".wx-ens-prob").inner_text()
        pop_bg_a = popup_rows.nth(0).evaluate("(el) => getComputedStyle(el).backgroundColor")
        pop_bg_b = popup_rows.nth(1).evaluate("(el) => getComputedStyle(el).backgroundColor")
        assert pop_bg_a != pop_bg_b, "Hourly modal rows must have alternating colors"
        page.screenshot(path=str(OUTPUT/f"{label}-hourly.png"))
        assert "dia=" in page.url
        page.get_by_role("button", name="Fechar detalhes").click()
        page.get_by_role("dialog").wait_for(state="hidden", timeout=15000)
        page.wait_for_url(lambda url: "dia=" not in url, timeout=15000)
        assert "dia=" not in page.url
    if label in ("desktop", "mobile"):
        page.get_by_role("tab",name="Comparação e ranking").click()
        page.get_by_text("Ranking de chuva · L26",exact=True).wait_for(timeout=20000)
        cards=page.locator(".wx-model-ranking:visible .wx-rank-tile")
        assert cards.count()==4
        for i,model in enumerate(("ICON","GFS","WRF","ECMWF")):
            assert model in cards.nth(i).inner_text() and f"{i+1}º lugar" in cards.nth(i).inner_text()
        summary=page.locator(".wx-compare-note").inner_text()
        assert "1/30 dias avaliados" in summary and "Chuva real L26" in summary and "Ranking preliminar" in summary
        for removed in ("Acerto de ocorrência de chuva","Chuva prevista × chuva real",
                        "Intensidade e tendência dos modelos","Como funciona a avaliação"):
            assert page.get_by_text(removed,exact=True).count()==0, removed
        assert page.locator(".wx-compare-table:visible").count()==1
        history=page.locator('table[aria-label="Comparação diária de chuva"]')
        assert "Hoje · Em monitoramento" in history.inner_text()
        assert "Aguardando medição" in history.inner_text()
        assert "Avaliado · L26" in history.inner_text()
        # Forecast snapshot time sits under the date, with no extra column.
        assert "Prev. " in history.inner_text() and " 20:00" in history.inner_text()
        assert "horário da previsão usada" in page.locator('[role="tabpanel"]:visible').inner_text()
        assert history.locator("td.wx-best").count()==2
        assert "Histórico anterior" in history.locator(".wx-status-pill").all_inner_texts()
        assert "B843" not in history.inner_text()
        assert "B843" not in page.locator('[role="tabpanel"]:visible').inner_text()
        # Cards and scroll containers must stay within the viewport; wide tables
        # may scroll internally on mobile, never expand the surrounding page.
        compare_overflow=page.evaluate("""() => {
            const width=document.documentElement.clientWidth;
            return Array.from(document.querySelectorAll(
                '.wx-rank-tile,.wx-compare-note,.wx-compare-scroll'
            )).filter(el => {const r=el.getBoundingClientRect();
                return r.left < -1 || r.right > width+1 ||
                    (el.classList.contains('wx-rank-tile') && el.scrollWidth > el.clientWidth+3);
            }).map(el=>el.className);
        }""")
        assert not compare_overflow, compare_overflow
        assert page.locator('[data-testid="stException"]').count()==0
        page.screenshot(path=str(OUTPUT/f"{label}-comparison.png"),full_page=True)
        page.get_by_text("Monitoramento das fontes", exact=True).first.click()
        page.locator(".wx-github").first.wait_for(timeout=15000)
        clocks = page.locator(".wx-github .wx-clock:visible")
        assert clocks.count() == 2
        assert "CPTEC/INPE" in page.locator(".wx-forecast-details:visible").inner_text()
        for clock in clocks.all():
            assert "Última coleta" in clock.inner_text()
            assert clock.locator("b").count() == 2
            assert ":" in clock.locator("b").last.inner_text()
        assert page.locator('[data-testid="stException"]').count() == 0
        page.get_by_role("tab",name="Previsão").click()
        page.locator(".wx-shell").first.wait_for(timeout=20000)
    page.close()


def main():
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp)
        prepare(folder)
        with (OUTPUT/"streamlit.log").open("w",encoding="utf-8") as log:
            process=subprocess.Popen([sys.executable,"-m","streamlit","run","app.py",
                         "--server.headless=true",f"--server.port={PORT}",
                         "--browser.gatherUsageStats=false"],cwd=folder,stdout=log,stderr=subprocess.STDOUT)
            try:
                for _ in range(80):
                    try:
                        with urllib.request.urlopen(URL+"/_stcore/health",timeout=2) as r:
                            if r.status==200:
                                break
                    except Exception:
                        time.sleep(.5)
                else:
                    raise RuntimeError("Streamlit did not start")
                with sync_playwright() as p:
                    # CI uses the installed Playwright build. A local system
                    # Chromium can run the same checks without a second download.
                    executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
                    browser=p.chromium.launch(headless=True,args=["--no-sandbox"],
                                              executable_path=executable)
                    check_layout(browser,1440,900,"desktop")
                    check_layout(browser,1366,768,"notebook")
                    check_layout(browser,1110,800,"wide-breakpoint")
                    check_layout(browser,1024,768,"tablet-landscape")
                    check_layout(browser,786,700,"tablet")
                    check_layout(browser,390,844,"mobile")
                    browser.close()
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__=="__main__":
    main()
