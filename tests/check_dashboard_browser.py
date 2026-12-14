"""Browser layout regression check using time-shifted copies of saved forecasts.
No live weather API calls, no modification of committed data.
"""
from pathlib import Path
import json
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


def check_layout(browser,width,height,label):
    page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
    page.goto(URL,wait_until="domcontentloaded")
    page.locator(".wx-shell").wait_for(timeout=60000)
    # Linha 26 must appear only once in the primary dashboard.
    assert page.locator(".wx-local-temperature").count() == 0, "Duplicate Linha 26 banner"
    assert page.locator(".wx-forecast-origin").count() == 1
    assert "Temperatura prevista" in page.locator(".wx-forecast-origin").inner_text()
    assert page.locator(".wx-local-observation-grid").count() == 1
    assert page.locator(".wx-local-observation").count() == 2
    assert "Linha 26" in page.locator(".wx-local-observation").nth(0).inner_text()
    assert "B843" in page.locator(".wx-local-observation").nth(1).inner_text()
    page.locator(".wx-week").wait_for(timeout=60000)
    page.locator(".wx-local-observation-grid").wait_for(timeout=60000)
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
    assert tabs.count() == 2, "Only Previsão and Análises e comparação should be visible"
    if label in ("desktop", "mobile"):
        page.locator(".wx-week-row-click").nth(1).click()
        page.get_by_role("dialog").wait_for(timeout=45000)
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
        assert "dia=" not in page.url
    page.get_by_role("tab", name="Análises e comparação", exact=True).click()
    page.locator(".wx-station-grid").wait_for(timeout=12000)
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
                    browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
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
