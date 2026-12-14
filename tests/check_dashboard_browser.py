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
from streamlit import dataframe_util
from streamlit.testing.v1 import AppTest

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/"dashboard-screenshots"
PORT=8765
URL=f"http://127.0.0.1:{PORT}"
OUTPUT.mkdir(exist_ok=True)


def audit_fixture():
    """Synthetic test data only; never written into the application's real data."""
    return {
        "schema_version": 1, "start_local": "2026-12-01",
        "generated_utc": "2026-12-05T12:00:00+00:00",
        "common_days": 2, "observation_days": 3,
        "scores": {
            "ICON": {"daily_mae_mm": .5, "winning_days": 0,
                     "hits": 1, "misses": 0, "false_alarms": 0},
            "GFS": {"daily_mae_mm": 0, "winning_days": 1,
                    "hits": 1, "misses": 0, "false_alarms": 0},
            "JMA": {"daily_mae_mm": 1, "winning_days": 0,
                    "hits": 1, "misses": 0, "false_alarms": 0},
        },
        "days": [
            {"date": "2026-12-01", "models": {"ICON": 9, "GFS": 10, "JMA": 12},
             "observed_mm": 10, "station": "INMET B843", "status": "Comparável",
             "errors_mm": {"ICON": 1, "GFS": 0, "JMA": 2}, "best": "GFS"},
            {"date": "2026-12-02", "models": {"ICON": 0, "GFS": 0, "JMA": 0},
             "observed_mm": 0, "station": "INMET B843", "status": "Comparável",
             "errors_mm": {"ICON": 0, "GFS": 0, "JMA": 0}, "best": None},
            {"date": "2026-12-03", "models": {"ICON": 8, "GFS": 4, "JMA": 5},
             "observed_mm": None, "station": None,
             "status": "Sem medição local completa", "errors_mm": {}, "best": None},
            {"date": "2026-12-04", "models": {"ICON": 1, "GFS": None, "JMA": 2},
             "observed_mm": 2, "station": "INMET B843",
             "status": "Previsão incompleta", "errors_mm": {}, "best": None},
        ],
    }


def write_audit_fixture(folder, audit):
    (folder/"data"/"rain_daily_backtest.json").write_text(
        json.dumps(audit, ensure_ascii=False), encoding="utf-8")


def prepare(folder):
    for path in ROOT.glob("*.py"):
        shutil.copy2(path,folder/path.name)
    shutil.copytree(ROOT/".streamlit",folder/".streamlit")
    shutil.copy2(ROOT/"radar.html", folder/"radar.html")
    shutil.copytree(ROOT/"data",folder/"data",ignore=shutil.ignore_patterns("prospective"))
    now=pd.Timestamp.now(tz="UTC")
    for name,groups in [("latest.json",("forecast","comparison")),("sky.json",())]:
        path=folder/"data"/name
        if not path.exists():
            raise RuntimeError(f"Missing saved fixture {name}")
        d=json.loads(path.read_text(encoding="utf-8"))
        shift=now.floor("h")-pd.Timestamp(d["generated_utc"]).floor("h")
        d["generated_utc"]=now.isoformat()
        if groups:
            for group in groups:
                for rows in d.get(group,{}).values():
                    for row in rows:
                        row["time"]=(pd.Timestamp(row["time"])+shift).isoformat()
        else:
            for row in d.get("rows",[]):
                row["time"]=(pd.Timestamp(row["time"])+shift).isoformat()
        path.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
    # This fixture specifically exercises the compact stale-station state.
    station_path=folder/"data"/"station_latest.json"
    station=json.loads(station_path.read_text(encoding="utf-8"))
    station["last_observed_utc"]=(now-pd.Timedelta(days=10)).isoformat()
    station_path.write_text(json.dumps(station,ensure_ascii=False),encoding="utf-8")
    # Public observations are unrelated to a deterministic layout check.
    # Replace this adapter in the temporary checkout, never in production.
    (folder/"line26_public.py").write_text(
        'def fetch_public():\n    return {"state": "Indisponível no teste"}\n',
        encoding="utf-8")
    write_audit_fixture(folder, audit_fixture())


def check_audit_states(folder):
    """Verify real table values, missing measurements and ties, beyond screenshots."""
    previous = Path.cwd()
    os.chdir(folder)
    try:
        path = folder/"data"/"rain_daily_backtest.json"
        path.unlink()
        app = AppTest.from_file(str(folder/"app.py"), default_timeout=30).run()
        assert not app.exception
        assert any("Coleta histórica ainda não concluída" in box.value for box in app.info)
        assert len(app.dataframe) == 0, "Missing history must not produce a ranking"

        pending = audit_fixture()
        pending.update(common_days=0, observation_days=0)
        for day in pending["days"]:
            day.update(observed_mm=None, station=None, errors_mm={}, best=None,
                       status="Sem medição local completa")
        write_audit_fixture(folder, pending)
        app.run()
        assert not app.exception
        assert any("Sem ranking" in box.value for box in app.warning)
        assert len(app.dataframe) == 1, "Forecast-only days have no ranking"
        assert app.dataframe[0].value["Chuva real (mm)"].isna().all()
        assert app.dataframe[0].value["Mais próximo"].eq("—").all()
        arrow = getattr(app.dataframe[0].proto, "arrow_data", app.dataframe[0].proto)
        display = dataframe_util.convert_arrow_bytes_to_pandas_df(arrow.styler.display_values)
        assert display["Chuva real (mm)"].eq("—").all(), "Render absent gauge values as dashes"

        write_audit_fixture(folder, audit_fixture())
        app.run()
        assert not app.exception
        assert len(app.dataframe) == 2
        ranking, daily = (item.value for item in app.dataframe)
        assert ranking["Modelo"].tolist() == ["GFS", "ICON", "JMA"]
        assert daily["Data"].tolist() == ["04/12/2026", "03/12/2026", "02/12/2026", "01/12/2026"]
        assert daily["Mais próximo"].tolist() == ["—", "—", "Empate", "GFS"]
        assert daily.loc[3, ["ICON (mm)", "GFS (mm)", "JMA (mm)"]].tolist() == [9, 10, 12]
        assert pd.isna(daily.loc[1, "Chuva real (mm)"]), "Missing gauge must remain absent"
        assert pd.isna(daily.loc[0, "GFS (mm)"]), "Missing forecast must remain absent"
        assert daily.loc[2, "Chuva real (mm)"] == 0, "A measured zero is distinct from missing"
        arrow = getattr(app.dataframe[1].proto, "arrow_data", app.dataframe[1].proto)
        display = dataframe_util.convert_arrow_bytes_to_pandas_df(arrow.styler.display_values)
        assert display.loc[2, "Chuva real (mm)"] == "0,0"
        assert display.loc[0, "GFS (mm)"] == "—"
        print("daily-audit states: missing history, forecast-only, comparable, tie passed", flush=True)
    finally:
        os.chdir(previous)


def check_layout(browser,width,height,label):
    page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
    page.goto(URL,wait_until="domcontentloaded")
    page.locator(".wx-shell").wait_for(timeout=60000)
    page.locator(".wx-week").wait_for(timeout=60000)
    page.locator(".wx-local-observation-grid").wait_for(timeout=60000)
    # Linha 26 must appear only once in the primary dashboard.
    assert page.locator(".wx-local-temperature").count() == 0, "Duplicate Linha 26 banner"
    assert page.locator(".wx-forecast-origin").count() == 1
    assert "Temperatura prevista" in page.locator(".wx-forecast-origin").inner_text()
    assert page.locator(".wx-local-observation-grid").count() == 1
    assert page.locator(".wx-local-observation").count() == 2
    assert "Linha 26" in page.locator(".wx-local-observation").nth(0).inner_text()
    assert "B843" in page.locator(".wx-local-observation").nth(1).inner_text()
    assert page.locator(".wx-local-observation").count() == 2, "Both local Ajuricaba stations should be visible"
    assert "Linha 26" in page.locator(".wx-local-observation").nth(0).inner_text()
    assert "B843" in page.locator(".wx-local-observation").nth(1).inner_text()
    assert page.locator(".wx-local-observation-grid .wx-local-observation").count() == 2
    page.evaluate("document.fonts.ready")
    page.screenshot(path=str(OUTPUT/f"{label}.png"))
    assert page.locator('[data-testid="stException"]').count()==0,"Streamlit runtime error"
    data=page.evaluate("""() => {
        const hero=document.querySelector('.wx-shell');
        const header=document.querySelector('[data-testid="stHeader"]');
        const result={heroTop:hero.getBoundingClientRect().top,
            headerBottom:header?header.getBoundingClientRect().bottom:0,
            viewport:document.documentElement.clientWidth, overflow:[], cells:[]};
        for(const node of document.querySelectorAll('.wx-shell,.wx-local-observation-grid,.wx-week')){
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
    assert page.locator(".wx-rain-models .wx-rain-model-line").count() == 21
    for day in range(7):
        texts = rows.nth(day).locator(".wx-rain-model-line").all_inner_texts()
        assert len(texts) == 3 and all(m in t for m,t in zip(("ICON","GFS","JMA"),texts)), texts
        assert all(("mm" in t or "—" in t) for t in texts), texts
    assert "Chuva em 24h" not in page.locator(".wx-shell").inner_text()
    assert page.locator(".wx-detail").count()==0, "The hourly table must not appear on the home screen"
    assert page.get_by_role("radio", name="Windy").count() == 0
    assert page.locator("iframe[src*='windy'],iframe[src*='rainviewer']").count() == 0
    tabs = page.get_by_role("tab")
    assert tabs.all_inner_texts() == ["Previsão", "Acerto diário da chuva"]
    if label in ("desktop", "mobile"):
        page.locator(".wx-week-row-click").nth(1).click()
        page.get_by_role("dialog").wait_for(timeout=45000)
        page.get_by_role("dialog").locator(".wx-detail").wait_for(timeout=45000)
        assert page.get_by_role("dialog").locator(".wx-detail").count()==1
        popup_rows = page.get_by_role("dialog").locator(".wx-detail tbody tr")
        assert popup_rows.count() > 1
        hourly_headers = page.get_by_role("dialog").locator(".wx-detail thead th").all_inner_texts()
        assert all(model in hourly_headers for model in ("ICON (mm)","GFS (mm)","JMA (mm)")), hourly_headers
        assert "Chuva (mm)" not in hourly_headers, "No mean rain column in hourly popup"
        assert page.get_by_role("dialog").locator(".wx-rain-day-total-models .wx-rain-model-line").count() == 3
        pop_bg_a = popup_rows.nth(0).evaluate("(el) => getComputedStyle(el).backgroundColor")
        pop_bg_b = popup_rows.nth(1).evaluate("(el) => getComputedStyle(el).backgroundColor")
        assert pop_bg_a != pop_bg_b, "Hourly modal rows must have alternating colors"
        page.screenshot(path=str(OUTPUT/f"{label}-hourly.png"))
        assert "dia=" in page.url
        page.get_by_role("button", name="Fechar detalhes").click()
        page.get_by_role("dialog").wait_for(state="hidden", timeout=15000)
        page.wait_for_url(lambda url: "dia=" not in url, timeout=15000)
        assert "dia=" not in page.url
    page.get_by_role("tab", name="Acerto diário da chuva", exact=True).click()
    panel = page.locator('[role="tabpanel"]').last
    panel.get_by_text("Comparativo dia a dia", exact=True).wait_for(timeout=12000)
    panel.locator('[data-testid="stDataFrame"]').nth(1).wait_for(timeout=12000)
    assert panel.locator('[data-testid="stDataFrame"]').count() == 2
    assert panel.locator('[data-testid="stMetricValue"]').all_inner_texts() == ["2", "3", "4"]
    page.screenshot(path=str(OUTPUT/f"{label}-analysis.png"))
    analysis_text = page.locator('[role="tabpanel"]').last.inner_text()
    assert "ICON" in analysis_text and "GFS" in analysis_text and "JMA" in analysis_text
    assert "Panambi" not in analysis_text and "Ijuí" not in analysis_text
    assert page.locator('[data-testid="stException"]').count()==0
    page.close()


def main():
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp)
        prepare(folder)
        check_audit_states(folder)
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
