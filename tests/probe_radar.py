"""Validate documented RainViewer responses and probe the actual local tile.
A transparent radar pixel does not prove local rain is absent.
"""
import io
import json
from pathlib import Path
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit
import requests
from PIL import Image

API="https://api.rainviewer.com/public/weather-maps.json"
LAT,LON=-28.2208,-53.6736
HOST="https://tilecache.rainviewer.com"


def parse_frames(data):
    host=data.get("host","").rstrip("/")
    if host!=HOST:
        raise ValueError("Unexpected tile host")
    valid={}
    for f in data.get("radar",{}).get("past",[]):
        t=f.get("time")
        path=f.get("path","")
        if type(t) is int and re.fullmatch(r"/v2/radar/[A-Za-z0-9_-]+",path):
            valid[t]=path
    if not valid:
        raise ValueError("No past radar frames")
    return host,[{"time":t,"path":valid[t]} for t in sorted(valid)[-13:]]


def image_at(url):
    response=requests.get(url,timeout=(8,25),headers={"User-Agent":"AjuricabaWeatherPRO/radar-check"})
    response.raise_for_status()
    with Image.open(io.BytesIO(response.content)) as im:
        return im.convert("RGBA")


def main():
    now=datetime.now(timezone.utc)
    report={"checked_utc":now.isoformat(),"source":"RainViewer","coordinates":[LAT,LON]}
    try:
        response=requests.get(API,timeout=(8,20),headers={"User-Agent":"AjuricabaWeatherPRO/radar-check"})
        response.raise_for_status()
        host,frames=parse_frames(response.json())
        last=frames[-1]
        report.update(frames=len(frames),first_frame_utc=datetime.fromtimestamp(frames[0]["time"],timezone.utc).isoformat(),
                      latest_frame_utc=datetime.fromtimestamp(last["time"],timezone.utc).isoformat(),
                      latest_frame_age_minutes=round((now.timestamp()-last["time"])/60,1))
        # Coordinate-centered tile; inspect the pixel corresponding to Ajuricaba.
        location=f"/256/7/{LAT}/{LON}"
        cover=image_at(host+"/v2/coverage/0"+location+"/0/0_0.png")
        pixel=cover.getpixel((cover.width//2,cover.height//2))
        report["coverage_center_rgba"]=list(pixel)
        report["coverage_mask_at_city"]="available" if pixel[3]==0 else ("unavailable" if max(pixel[:3])<25 else "indeterminate")
        radar=image_at(host+last["path"]+location+"/2/1_0.png")
        report["radar_tile_dimensions"]=list(radar.size)
        report["radar_center_rgba"]=list(radar.getpixel((radar.width//2,radar.height//2)))
        report["state"]="tile_received"
    except Exception as exc:
        report.update(state="unavailable",error=str(exc)[:500])
    report["note"]="Coverage mask can be static; a successful tile does not establish current local radar availability or rainfall amount."
    Path("radar-diagnostics.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
