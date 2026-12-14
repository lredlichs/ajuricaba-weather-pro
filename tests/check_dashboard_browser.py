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
        "observation_status": {"station": "SIMAGRORS064-FETAG-LINHA 26"},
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
             "observed_mm": 10, "station": "SIMAGRORS064-FETAG-LINHA 26", "status": "Comparável",
             "errors_mm": {"ICON": 1, "GFS": 0, "JMA": 2}, "best": "GFS"},
            {"date": "2026-12-02", "models": {"ICON": 0, "GFS": 0, "JMA": 0},
             "observed_mm": 0, "station": "SIMAGRORS064-FETAG-LINHA 26", "status": "Comparável",
             "errors_mm": {"ICON": 0, "GFS": 0, "JMA": 0}, "best": None},
            {"date": "2026-12-03", "models": {"ICON": 8, "GFS": 4, "JMA": 5},
             "observed_mm": None, "station": None,
             "status": "Sem medição local completa", "errors_mm": {}, "best": None},
            {"date": "2026-12-04", "models": {"ICON": 1, "GFS": None, "JMA": 2},
             "observed_mm": 2, "station": "SIMAGRORS064-FETAG-LINHA 26",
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
    # Deterministic, current station reading: no calls to the live network.
    (folder/"line26_public.py").write_text(
        'import pandas as pd\n'
        'def fetch_public():\n'
        '    stamp = pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=5)\n'
        '    return {"station_uuid": "2fd50acd-d02b-4b69-9214-0fa4de00f703", '
        '"observed_utc": stamp.isoformat(), "rain_today_mm": 12.4, '
        '"temperature_c": 21.5, "relative_humidity_pct": 87}\n',
        encoding="utf-8")
    write_audit_fixture(folder, audit_fixture())


def check_audit_states(folder):
    """The historical files are read-only, and no ranking is displayed while paused."""
    previous = Path.cwd()
    os.chdir(folder)
    try:
        path = folder/"data"/"rain_daily_backtest.json"
        original = path.read_text(encoding="utf-8")
        app = AppTest.from_file(str(folder/"app.py"), default_timeout=30).run()
        assert not app.exception
        assert any("Coletas históricas e ranking temporariamente suspensos" in box.value for box in app.caption)
        assert path.read_text(encoding="utf-8") == original
        path.unlink()
        app.run()
        assert not app.exception
        assert not path.exists()
        print("Read-only archive, live-only mode, no ranking passed", flush=True)
    finally:
        os.chdir(previous)


def check_layout(browser,width,height,label):
    page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
    page.goto(URL,wait_until="domcontentloaded")
    page.locator(".wx-shell").wait_for(timeout=60000)
    page.locator(".wx-week").wait_for(timeout=60000)
    page.locator(".wx-live-grid").wait_for(timeout=60000)
    assert page.locator(".wx-live-station").count() == 1
    assert page.locator(".wx-inmet-pending").count() == 1
    live_text = page.locator(".wx-live-station").inner_text()
    assert "Linha 26" in live_text and "21,5" in live_text and "12,4" in live_text and "87%" in live_text
    assert "Leitura recente" in live_text
    assert "Idade da leitura" in live_text
    assert "Consulta automática a cada 10 min" in page.locator(".wx-shell").inner_text()
    assert "Coleta automática suspensa" in page.locator(".wx-inmet-pending").inner_text()
    page.evaluate("document.fonts.ready")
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
    assert tabs.all_inner_texts() == ["Previsão", "Histórico arquivado"]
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
    page.get_by_role("tab", name="Histórico arquivado", exact=True).click()
    panel = page.locator('[role="tabpanel"]').last
    panel.get_by_text("Histórico de chuvas · Ajuricaba", exact=True).wait_for(timeout=12000)
    assert "Coletas históricas e ranking temporariamente suspensos" in panel.inner_text()
    assert "INMET B843" in panel.inner_text() and "Linha 26" in panel.inner_text()
    assert "Ranking entre dias comparáveis" not in panel.inner_text()
    page.screenshot(path=str(OUTPUT/f"{label}-archive.png"))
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
