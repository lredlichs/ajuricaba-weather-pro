"""Browser smoke test of radar controls using synthetic transparent tiles.
Actual API coverage and availability are checked separately by probe_radar.py.
"""
import base64
from datetime import datetime,timezone
from pathlib import Path
import io
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/"radar-test"
OUTPUT.mkdir(exist_ok=True)
buffer=io.BytesIO()
Image.new("RGBA",(512,512),(0,0,0,0)).save(buffer,format="PNG")
PNG=buffer.getvalue()
now=int(datetime.now(timezone.utc).timestamp())
DATA={"host":"https://tilecache.rainviewer.com","radar":{"past":[
    {"time":now-1200,"path":"/v2/radar/test1"},
    {"time":now-600,"path":"/v2/radar/test2"},
    {"time":now,"path":"/v2/radar/test3"}]}}


def check(browser,width,height):
    page=browser.new_page(viewport={"width":width,"height":height})
    page.route("https://api.rainviewer.com/public/weather-maps.json",
               lambda route:route.fulfill(json=DATA,headers={"access-control-allow-origin":"*"}))
    page.route("https://tilecache.rainviewer.com/**",lambda route:route.fulfill(body=PNG,content_type="image/png"))
    page.route("https://tile.openstreetmap.org/**",lambda route:route.fulfill(body=PNG,content_type="image/png"))
    page.goto((ROOT/"radar.html").as_uri(),wait_until="domcontentloaded",timeout=45000)
    page.wait_for_function("document.querySelector('#status').classList.contains('good')",timeout=30000)
    page.wait_for_function("document.querySelector('#frame').textContent.includes('3/3')")
    assert page.locator(".leaflet-container").count()==1
    assert page.locator(".leaflet-tooltip.city").inner_text()=="Ajuricaba"
    page.locator("#back").click()
    assert "2/3" in page.locator("#frame").inner_text()
    page.locator("#next").click()
    assert "3/3" in page.locator("#frame").inner_text()
    page.locator("#coverage").uncheck()
    page.locator("#coverage").check()
    page.locator("#play").click()
    assert "1/3" in page.locator("#frame").inner_text()
    page.locator("#play").click()
    assert page.locator("#play").inner_text()=="▶ Animar"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    page.screenshot(path=str(OUTPUT/f"radar-{width}.png"),full_page=True)
    page.close()


if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=["--no-sandbox"])
        check(browser,1200,720)
        check(browser,390,844)
        browser.close()
    print("Radar navigation, timeline, coverage, animation and responsive smoke tests passed")
