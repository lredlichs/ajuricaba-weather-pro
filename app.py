from pathlib import Path
import numpy as np
from html import escape
import pandas as pd
import streamlit as st
from streamlit.components.v1 import html as component_html, iframe as component_iframe
from engine import VARIABLES, TZ, LAT, LON, ELEV
from operational import MODELS, BASE_MODELS, SPECIALISTS, POLICY_VERSION, collect_operational_models, forecast, specialist_usage
from collect import read_json, frame_payload
from sky import collect_sky
from station_live import read_observations
from line26_live import get_recent_observation
from line26_public import fetch_public
from local_weather_display import local_observations
# Streamlit may reload app.py before refreshing an already-imported line26_live.
# The optional local-temperature adapter must never take down the forecast UI.
try:
    from line26_live import current_temperature
except ImportError:
    def current_temperature(observation, now=None):
        """Compatibility fallback: do not fabricate a station reading."""
        return None, None
from defesa_rs_live import get_nearby
from regional_rain_context import regional_references
from forecast_attention import evaluate_attention
from regional_rain_archive import recent_history, read_json as read_regional_json
from regional_hourly_history import recent_history as recent_hourly_rain, daily_coverage as hourly_rain_coverage

st.set_page_config(page_title="Ajuricaba Weather PRO", page_icon="🌦️", layout="wide")
DATA = Path("data")
DAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
H = pd.Timedelta(hours=1)

st.markdown("""
<style>
:root{--wx-bg:#101c2d;--wx-panel:#1c3047;--wx-panel-2:#253e56;--wx-line:#496680;--wx-text:#f4f9fe;--wx-muted:#cfdeec;--wx-rain:#78dbfa;--wx-amber:#ffda92;--wx-coral:#ffb49f;--wx-mint:#91eccc;--wx-violet:#ddc5ff;--wx-cool:#a5d9ff}
.block-container{box-sizing:border-box;max-width:1320px;width:100%;margin-inline:auto;padding:4.5rem clamp(12px,2.5vw,32px) 2rem!important}
section[data-testid="stMain"] .block-container{padding-top:4.5rem!important}
.wx-shell,.wx-station,.wx-week{box-sizing:border-box;max-width:100%;min-width:0;scroll-margin-top:4.5rem}
.wx-shell{color:#edf6ff;background:linear-gradient(115deg,#14243d 0%,#16324c 58%,#16424c 100%);border:1px solid #36566b;border-radius:14px;padding:10px 16px 9px}
.wx-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}.wx-head>div{min-width:0}
.wx-brand{font-size:.62rem;letter-spacing:.12em;font-weight:700;color:var(--wx-mint);line-height:1.2}
.wx-city{font-size:1.34rem;font-weight:700;line-height:1.22}
.wx-update{font-size:.72rem;color:#c5d9e9;text-align:right;line-height:1.5}
.wx-overview{display:grid;grid-template-columns:minmax(0,.95fr) minmax(0,1.65fr);gap:14px;align-items:center;padding:8px 0 9px}
.wx-now{display:flex;align-items:center;gap:9px;min-width:0}.wx-now>div{min-width:0}.wx-temp{font-size:clamp(2.2rem,3.8vw,2.95rem);font-weight:650;letter-spacing:-.055em;line-height:1;white-space:nowrap}
.wx-label{font-size:.85rem;font-weight:650;line-height:1.35}.wx-sub{font-size:.7rem;line-height:1.4;color:#c1d7e8}
.wx-metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px 10px;border-left:1px solid #ffffff32;padding-left:14px}
.wx-metric{display:flex;align-items:center;gap:5px;min-width:0}.wx-metric>div{min-width:0}.wx-metric small{display:block;font-size:.67rem;color:#c1d7e8;line-height:1.35}
.wx-metric b{font-size:1.04rem;font-weight:650;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-metric-icon{font-size:1rem;color:#9eddfa;flex-shrink:0}.wx-rain-accent{color:#94e0ff}
.wx-range{border-top:1px solid #ffffff30;padding-top:6px;display:flex;justify-content:space-between;align-items:center;gap:5px 10px;flex-wrap:wrap;font-size:.72rem;color:#c1d7e8}
.wx-range strong{color:#b3e7ff;font-size:.86rem;white-space:nowrap}.wx-range.wx-warn strong{color:#ffd18d}
.wx-agreement{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap}
.wx-agreement-dot{width:8px;height:8px;border-radius:50%;background:currentColor;flex-shrink:0}
.wx-agree-high{color:#94d9bc}.wx-agree-mid{color:#f7d18b}.wx-agree-low{color:#ffc27a}.wx-agree-unknown{color:#afbdcb}
.wx-source-line{display:flex;align-items:center;justify-content:flex-end;gap:5px;flex-wrap:wrap}
.wx-count{font-size:.68rem;font-weight:600;white-space:nowrap;padding:2px 6px;border-radius:5px;background:#ffffff10;color:#d9ebfa}
.wx-trial{color:#b1daff;background:#75b8ff18;border:1px solid #8ac8ff35}
.wx-rain-heavy{color:var(--wx-amber)!important}.wx-rain-very{color:var(--wx-coral)!important}
.wx-temp-cool{color:var(--wx-cool)!important}.wx-temp-mild{color:#b4ddff!important}.wx-temp-warm{color:var(--wx-amber)!important}.wx-temp-hot{color:var(--wx-coral)!important}
.wx-metric-rain{color:var(--wx-rain)}.wx-metric-humidity{color:var(--wx-mint)}.wx-metric-wind{color:var(--wx-violet)}
.wx-metric-gust{color:#c5d9ff}.wx-metric-gust.wx-gust-high{color:var(--wx-amber)}
.wx-metric-icon{color:inherit}.wx-metric b.wx-missing-value{color:var(--wx-muted)}
.wx-agree-high{color:var(--wx-mint)}.wx-agree-mid{color:var(--wx-amber)}.wx-agree-low{color:var(--wx-coral)}
.wx-station-stale .wx-station-state,.wx-station-compact .wx-station-state{color:var(--wx-amber)}
.wx-count.wx-sources-ok{color:var(--wx-mint);background:#72d9bf13;border:1px solid #72d9bf38}
.wx-count.wx-sources-partial{color:var(--wx-amber);background:#ffd27d13;border:1px solid #ffd27d38}
.wx-week-row.wx-today{box-shadow:inset 3px 0 0 #75d8e9;background:#193044}
.wx-today .wx-daycell{color:#9fe7f1}
.wx-legend{display:flex;gap:5px 12px;flex-wrap:wrap;align-items:center;font-size:.69rem;color:var(--wx-muted);line-height:1.4}
.wx-legend span{white-space:nowrap}.wx-legend i{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:4px;background:currentColor}
.wx-section-heading{display:flex;align-items:center;gap:10px;flex-wrap:wrap;justify-content:space-between}
.wx-forecast-time{font-size:.68rem;color:var(--wx-muted);font-weight:400}
.wx-period-amount.wx-missing-value,.wx-missing-value{color:var(--wx-muted)!important}
.wx-detail tbody tr:nth-child(even){background:#17263a}
.wx-detail tbody tr:hover{background:#20354b}
.wx-detail .wx-prob{color:var(--wx-mint)}.wx-detail .wx-wind{color:var(--wx-violet)}

.wx-period-data{display:flex;align-items:baseline;justify-content:center;gap:1px 4px;flex-wrap:wrap;max-width:100%;line-height:1.2;font-variant-numeric:tabular-nums}.wx-period-data>span{white-space:nowrap}
.wx-period-temp{font-size:.79rem;font-weight:650;color:#e9f3ff}
.wx-period-amount{font-size:.70rem;font-weight:500;color:#91d8f1}
.wx-period-amount.wx-dry{color:#9bb0c2}
.wx-rain-bar{height:3px;width:min(72px,100%);margin:3px 0 0 auto;background:#263b50;border-radius:3px;overflow:hidden}
.wx-rain-bar>span{display:block;height:100%;border-radius:3px;background:#68cdec}
.wx-rain-bar.wx-rain-heavy>span{background:var(--wx-amber)}.wx-rain-bar.wx-rain-very>span{background:var(--wx-coral)}
.wx-period .wx-symbol svg{width:30px;height:30px}
.wx-period .wx-missing{min-height:32px;display:inline-flex;align-items:center}

.wx-symbol{display:inline-flex;align-items:center;justify-content:center;vertical-align:middle}
.wx-symbol svg{width:35px;height:35px;display:block;overflow:visible}
.wx-now .wx-symbol{flex-shrink:0}.wx-now .wx-symbol svg{width:52px;height:52px}
.wx-week{background:#111e30;border:1px solid var(--wx-line);border-radius:15px;overflow:hidden;color:#edf6ff}
.wx-week-row{display:grid;grid-template-columns:minmax(100px,1.08fr) repeat(4,minmax(80px,1fr)) minmax(82px,.85fr) minmax(80px,.8fr) minmax(80px,.8fr);grid-template-areas:"day p0 p1 p2 p3 temp rain wind";align-items:center;gap:6px;padding:5px 12px;border-bottom:1px solid #26394d;min-height:59px}
.wx-week-row:last-child{border-bottom:0}.wx-week-row:nth-child(odd){background:#17273b}
.wx-week-head{font-size:.72rem;font-weight:600;color:#a9c1d5;min-height:0;padding:9px 12px;background:#233851!important}
.wx-daycell{grid-area:day;font-weight:650;font-size:.91rem;text-align:left}.wx-daycell small{display:block;color:#9fb7ca;font-size:.72rem;font-weight:400}
.wx-period{display:flex;flex-direction:column;justify-content:center;align-items:center;min-width:0;min-height:36px;gap:0;text-align:center}
.wx-p0{grid-area:p0}.wx-p1{grid-area:p1}.wx-p2{grid-area:p2}.wx-p3{grid-area:p3}
.wx-period-label{display:none;font-size:.64rem;color:#9fb7ca}
.wx-week-temp{grid-area:temp;display:flex;align-items:center;justify-content:center;gap:5px;white-space:nowrap;font-variant-numeric:tabular-nums;font-size:.94rem;font-weight:650}
.wx-low{color:var(--wx-cool)}.wx-high{color:var(--wx-amber)}.wx-sep{color:#70889f;font-weight:400}
.wx-week-rain{grid-area:rain;text-align:right;font-weight:650;font-size:.93rem;color:#82d9f9;font-variant-numeric:tabular-nums;white-space:nowrap}
.wx-week-wind{grid-area:wind;text-align:right;font-size:.83rem;color:var(--wx-violet);white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-unit{font-size:.67rem;font-weight:400;color:#9fb7ca}.wx-dry{color:#91a8bc;font-weight:400}
.wx-wet{color:var(--wx-rain)}.wx-missing{color:#7890a6;font-size:1rem}.wx-mobile-unit{display:none}
.wx-week-head .wx-period,.wx-week-head .wx-week-temp,.wx-week-head .wx-week-rain,.wx-week-head .wx-week-wind{font-size:.72rem;font-weight:500;color:#a9c1d5;min-height:0}
.wx-note{font-size:.73rem;color:#a8bdce;line-height:1.5;margin:6px 0 2px}
.wx-detail{width:100%!important;border:0!important;border-collapse:collapse!important;table-layout:auto;font-size:.84rem;font-variant-numeric:tabular-nums;color:#edf6ff}
.wx-detail th,.wx-detail td{padding:9px 6px!important;text-align:right!important;border:0!important;border-bottom:1px solid #26394d!important;white-space:nowrap;background:transparent!important;vertical-align:middle!important}
.wx-detail th{font-size:.72rem;color:#a9c1d5;font-weight:500}
.wx-detail th:first-child,.wx-detail td:first-child{text-align:left!important}
.wx-detail th:nth-child(2),.wx-detail td:nth-child(2){text-align:center!important}
.wx-detail .wx-symbol svg{width:29px;height:29px}
.wx-detail-wrap{overflow-x:auto}
.wx-station{background:#142338;border:1px solid var(--wx-line);border-radius:13px;padding:11px 15px;color:#e8f2ff;margin:3px 0 8px}
.wx-station-top{display:flex;justify-content:space-between;align-items:flex-start;gap:7px;flex-wrap:wrap}
.wx-station-title{font-size:.89rem;font-weight:650}.wx-station-sub{font-size:.69rem;color:#a8bfd4}
.wx-station-state{font-size:.74rem;font-weight:600;white-space:nowrap}
.wx-station-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:9px 12px;margin-top:9px}
.wx-station-cell{min-width:0;border-left:1px solid #2b4054;padding-left:10px}
.wx-station-cell:first-child{border:0;padding-left:0}
.wx-station-cell small{display:block;font-size:.68rem;color:#a8bfd4}
.wx-station-cell b{font-size:1.05rem;font-weight:650;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-station-stale b{color:#b5c6d6}.wx-station-foot{font-size:.68rem;color:#a8bfd4;margin-top:7px}
.wx-station-compact{padding:7px 12px;margin:0;color:#c6d9e9;display:flex;align-items:center;justify-content:space-between;gap:5px 12px;flex-wrap:wrap}
.wx-station-inline{display:flex;gap:5px 9px;align-items:baseline;flex-wrap:wrap;min-width:0;font-size:.74rem}
.wx-station-inline strong{font-size:.77rem;color:#e6f2ff}.wx-station-inline span{color:#a8bfd4}
.wx-station-compact .wx-station-state{white-space:normal}
.wx-section-heading{font-size:.95rem;font-weight:650;color:#eaf3fb;margin:2px 0 0}
@media(max-width:1100px){.wx-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.wx-overview{grid-template-columns:minmax(0,1fr) minmax(0,1.25fr)}}

@media(max-width:760px){.wx-station{padding:9px 10px}.wx-station-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}.wx-station-cell{border:0;padding-left:0}.wx-station-cell b{font-size:.95rem}}

@media(max-width:860px){
 .block-container{padding-top:4.5rem!important}
 .wx-shell{padding:10px 11px}.wx-city{font-size:1.23rem}.wx-update{font-size:.65rem;max-width:57%}
 .wx-count{font-size:.60rem;padding:2px 4px}.wx-source-line{gap:3px}
 .wx-overview{grid-template-columns:1fr;gap:7px;padding:8px 0}.wx-now .wx-symbol svg{width:48px;height:48px}
 .wx-metrics{grid-template-columns:repeat(2,minmax(0,1fr));border-left:0;border-top:1px solid #ffffff30;padding:7px 0 0;gap:7px 12px}
 .wx-range{flex-wrap:wrap;gap:5px}.wx-period-data{flex-wrap:wrap;gap:1px 4px}.wx-period-temp{font-size:.75rem}.wx-period-amount{font-size:.65rem}.wx-period .wx-symbol svg{width:29px;height:29px}
 .wx-week-row{grid-template-columns:repeat(4,minmax(0,1fr));grid-template-areas:"day temp rain wind" "p0 p1 p2 p3";gap:5px;padding:8px 8px}.wx-week-row>div{min-width:0}
 .wx-week-head{display:none}.wx-daycell{font-size:.8rem}.wx-daycell small{font-size:.67rem}
 .wx-period-label{display:block}.wx-period{padding:5px 0 0;min-height:0}.wx-symbol svg{width:30px;height:30px}
 .wx-week-temp,.wx-week-rain,.wx-week-wind{font-size:.79rem;justify-content:flex-end}
 .wx-unit{font-size:.58rem}.wx-mobile-unit{display:block;color:#9fb7ca;font-size:.58rem;text-align:right}
 .wx-detail th,.wx-detail td{padding:8px 5px!important}
}
@media(max-width:420px){
 .wx-head{gap:4px}.wx-update{max-width:100%;text-align:left}.wx-source-line{justify-content:flex-start}
 .wx-week-row{grid-template-columns:minmax(0,1.15fr) repeat(3,minmax(0,1fr));gap:4px;padding:8px 6px}
 .wx-week-temp,.wx-week-rain,.wx-week-wind{font-size:.73rem}.wx-week-temp{gap:3px}.wx-daycell{font-size:.76rem}
 .wx-period-data{flex-direction:column;align-items:center;gap:1px}
 .wx-station-inline{font-size:.69rem}
}

/* Keep the original daily forecast, make each day open a native Streamlit modal. */
.wx-week-row:not(.wx-week-head){position:relative}
.wx-week-row:not(.wx-week-head):hover{background:#21415a;cursor:pointer}
.wx-week-row-click{position:absolute;inset:0;z-index:2;display:block;border-radius:7px}
.wx-week-row-click:focus-visible{outline:3px solid #8fe9ee;outline-offset:-3px}
.wx-week-row:not(.wx-week-head) .wx-daycell:after{content:"  ⤢";color:#78d8e9;font-size:.67rem}
.wx-hourly-dialog-heading{font-size:.79rem;color:#bcd3e3;padding:0 0 8px}

/* LEGIBILITY V3 - scoped high-contrast refinements; preserve all weather semantics. */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"]{
  background:var(--wx-bg)!important;
  color:var(--wx-text)!important;
}
[data-testid="stSidebar"]{background:#16283c!important;color:var(--wx-text)!important}
[data-testid="stHeader"]{background:rgba(16,28,45,.96)!important}
[data-testid="stMarkdownContainer"],[data-testid="stMarkdownContainer"] p,
[data-testid="stCaptionContainer"],[data-testid="stWidgetLabel"]{
  color:var(--wx-text);
}
[data-testid="stCaptionContainer"],.stCaption{
  color:var(--wx-muted)!important;
}
[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3{color:#f8fbff!important;letter-spacing:-.012em}
[role="tablist"]{border-bottom:1px solid #53748e}
[role="tablist"] [role="tab"]{
  color:#dceaf5!important;
  font-weight:650!important;
  min-height:42px;
  border-radius:8px 8px 0 0;
}
[role="tablist"] [role="tab"][aria-selected="true"]{
  color:#f8fcff!important;
  background:#29435c!important;
  box-shadow:inset 0 -3px 0 #78dbfa;
}
[role="tablist"] [role="tab"]:hover{background:#263e56!important;color:#fff!important}
[data-baseweb="select"]>div, [data-baseweb="input"]>div,
[data-baseweb="textarea"]>div{
  background:#243e58!important;
  border-color:#617f98!important;
  color:#f4f9fe!important;
}
[data-baseweb="select"] *,[data-baseweb="input"] input,[data-baseweb="textarea"] textarea{
  color:#f4f9fe!important;
}
[data-testid="stExpander"]{border-color:#4f6f88!important;background:#182c42!important;border-radius:10px}
[data-testid="stExpander"] summary{color:#f4f9fe!important;font-weight:630}
.stButton button{border:1px solid #6286a2!important;background:#274660!important;color:#f7fcff!important}
.stButton button:hover{background:#305875!important;border-color:#82d9ff!important}
.stButton button:focus-visible, [role="tab"]:focus-visible, [data-baseweb="select"]:focus-within{
  outline:3px solid #91eccc!important;
  outline-offset:2px;
}
a:focus-visible{outline:3px solid #91eccc;outline-offset:2px}
/* Current conditions and station summaries. */
.wx-shell{
  background:linear-gradient(115deg,#203954 0%,#25445d 57%,#1b4555 100%);
  border:1px solid #66859a;
  color:var(--wx-text);
  box-shadow:0 6px 22px #050f1b24;
}
.wx-city,.wx-label,.wx-station-title{color:#fff}
.wx-sub,.wx-update,.wx-metric small,.wx-range,.wx-range span,
.wx-station-sub,.wx-station-cell small,.wx-station-foot,
.wx-station-inline span{color:#d7e6f2}
.wx-metric b,.wx-station-cell b{font-weight:730}
.wx-brand{color:#a2f2d8}
.wx-range{border-top-color:#7492a7}
.wx-agree-unknown,.wx-missing-value{color:#d2deea!important}
.wx-count{background:#ffffff1b;color:#eaf5ff;border:1px solid #ffffff28}
.wx-station{background:#1b3048;border-color:#52718b;color:#f2f9ff}
.wx-station-compact{color:#e5f0fa}
.wx-station-stale b{color:#e0ebf5}
.wx-station-cell{border-left-color:#58738d}
/* Seven-day table: brighter labels and clearly distinct row strips. */
.wx-week{
  background:#14263b!important;
  border:1px solid #4d6c87!important;
  box-shadow:0 4px 18px #050f1b22;
  color:#f4f9fe!important;
}
.wx-week-row{
  background:#14263b;
  border-bottom:1px solid #3d5a76;
  min-height:62px;
}
.wx-week-row:not(.wx-week-head):nth-child(even){background:#253e56!important}
.wx-week-row:not(.wx-week-head):nth-child(odd){background:#172b41!important}
.wx-week-row.wx-today{background:#2a475d!important;box-shadow:inset 4px 0 0 #83e5fa}
.wx-week-row:not(.wx-week-head):hover{background:#325470!important}
.wx-week-head{
  background:#2d4966!important;
  color:#edf5fc!important;
  font-size:.79rem;
  font-weight:730;
  border-bottom:1px solid #7990a7;
}
.wx-week-head .wx-period,.wx-week-head .wx-week-temp,
.wx-week-head .wx-week-rain,.wx-week-head .wx-week-wind{
  color:#e9f3fc!important;
  font-size:.77rem;
  font-weight:700;
}
.wx-daycell{color:#f7fcff!important;font-size:.94rem;font-weight:740}
.wx-daycell small{color:#d2e1ef!important;font-size:.76rem}
.wx-week-temp,.wx-week-rain{font-size:1.01rem;font-weight:770}
.wx-week-wind{color:#e2ccff!important;font-size:.92rem;font-weight:660}
.wx-period-temp{color:#f4f9fe;font-weight:720;font-size:.85rem}
.wx-period-amount{color:#a1e9fa;font-size:.77rem;font-weight:650}
.wx-period-label,.wx-mobile-unit{color:#d4e1ee!important}
.wx-unit,.wx-sep{color:#d2e1ee!important}
.wx-low{color:#a9dcff!important}
.wx-high{color:#ffdd90!important}
.wx-dry{color:#c9d7e6!important}
.wx-wet{color:#8ce1fc!important}
.wx-missing{color:#bfcfe0!important}
.wx-week-rain{color:#83dffd!important}
.wx-rain-bar{background:#39536b;height:5px;border-radius:6px}
.wx-rain-bar>span{background:#78dbfa;border-radius:6px}
.wx-rain-bar.wx-rain-heavy>span{background:var(--wx-amber)}
.wx-rain-bar.wx-rain-very>span{background:var(--wx-coral)}
.wx-period .wx-symbol svg{filter:drop-shadow(0 1px 2px #08132170)}
.wx-note{color:#d2e0ec!important;font-size:.8rem;line-height:1.6}
/* Hourly modal: bold legible headers, alternating rows, less muted data. */
div[data-testid="stDialog"] [role="dialog"],
div[role="dialog"]{
  background:#172b42!important;
  border:1px solid #6a88a2!important;
  box-shadow:0 12px 45px #020b17aa;
}
div[role="dialog"] [data-testid="stCaptionContainer"]{color:#d7e5f2!important}
.wx-detail-wrap{border:1px solid #466681;border-radius:10px;overflow-x:auto;background:#15283d}
.wx-detail{
  font-size:.96rem!important;
  color:#f7fbff!important;
  border-collapse:separate!important;
  border-spacing:0!important;
}
.wx-detail thead tr{background:#304d6b!important}
.wx-detail tbody tr:nth-child(odd){background:#172c44!important}
.wx-detail tbody tr:nth-child(even){background:#28425d!important}
.wx-detail tbody tr:hover{background:#385a78!important}
.wx-detail th,.wx-detail td{
  padding:12px 10px!important;
  border-bottom:1px solid #476782!important;
  color:#f7fbff;
}
.wx-detail th{
  color:#eaf4ff!important;
  background:transparent!important;
  font-size:.79rem;
  font-weight:750;
}
.wx-detail .wx-prob{color:#9af1d5!important;font-weight:700}
.wx-detail .wx-wind{color:#e0c4ff!important;font-weight:680}
.wx-detail .wx-temp-cool{color:#a9dcff!important}
.wx-detail .wx-temp-warm,.wx-detail .wx-temp-hot{color:#ffda92!important}
.wx-detail td.wx-dry{color:#d2dfec!important}
.wx-detail td.wx-rain-heavy{color:#ffda92!important}
.wx-detail td.wx-rain-very{color:#ffb49f!important}
.wx-detail .wx-symbol svg{width:32px;height:32px}
@media(max-width:860px){
  .wx-week-row{min-height:74px}
  .wx-week-temp,.wx-week-rain{font-size:.86rem}
  .wx-week-wind{font-size:.82rem}
  .wx-period-temp{font-size:.8rem}
  .wx-period-amount{font-size:.71rem}
  .wx-detail{font-size:.87rem!important}
  .wx-detail th,.wx-detail td{padding:9px 8px!important}
}
@media(max-width:470px){
  .wx-daycell{font-size:.82rem}
  .wx-week-rain,.wx-week-temp{font-size:.8rem}
  .wx-week-wind{font-size:.76rem}
  .wx-note{font-size:.77rem}
}

/* Distinguish station-measured outdoor temperature from modeled forecasts. */
.wx-forecast-origin{font-size:.73rem;color:#d4e9f8;line-height:1.3;margin:2px 0 3px;font-weight:650}
.wx-local-temperature{
  display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap;
  margin:3px 0 9px;padding:9px 12px;background:#0b3043cc;
  border:1px solid #5790a8;border-radius:10px;color:#f7fdff;
}
.wx-local-temperature-label{font-size:.78rem;font-weight:760;letter-spacing:.01em;color:#e8f9ff}
.wx-local-temperature-meta{font-size:.72rem;color:#cfebf7;line-height:1.45}
.wx-local-temperature-value{font-size:1.47rem;font-weight:800;color:#a0f4d8;font-variant-numeric:tabular-nums;white-space:nowrap}
.wx-local-temperature-value.wx-unavailable{font-size:1.07rem;color:#d7e6ef}
@media(max-width:500px){
  .wx-local-temperature{padding:9px 10px}
  .wx-local-temperature-value{font-size:1.34rem}
  .wx-local-temperature-meta{font-size:.69rem}
}

/* Compact home v2: no daily rain until the user opens a day. */
.wx-compact-heading{display:flex;justify-content:space-between;align-items:baseline;gap:5px 16px;flex-wrap:wrap;margin:4px 0 9px}
.wx-compact-heading strong{font-size:1.04rem;color:#fff}
.wx-compact-heading span{font-size:.72rem;color:#c7d9e9}
.wx-week.wx-compact-week{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;background:transparent!important;border:0!important;box-shadow:none!important;overflow:visible!important}
.wx-week.wx-compact-week .wx-week-row{display:flex;position:relative;flex-direction:column;align-items:center;justify-content:space-around;gap:4px;min-width:0;min-height:128px;padding:10px 4px;border:1px solid #54718c;border-radius:12px}
.wx-week.wx-compact-week .wx-week-row:not(.wx-week-head):nth-child(odd){background:#1c334d!important}
.wx-week.wx-compact-week .wx-week-row:not(.wx-week-head):nth-child(even){background:#28435c!important}
.wx-week.wx-compact-week .wx-week-row.wx-today{background:#30526a!important;box-shadow:inset 0 3px 0 #85e3f8}
.wx-week.wx-compact-week .wx-week-row:hover{background:#355873!important;border-color:#9ae7fc}
.wx-week.wx-compact-week .wx-daycell{display:flex;flex-direction:column;align-items:center;gap:1px;text-align:center;font-size:.83rem;font-weight:740;white-space:nowrap}
.wx-week.wx-compact-week .wx-daycell small{font-size:.7rem;display:block}
.wx-week.wx-compact-week .wx-daycell::after{content:none!important}
.wx-compact-icon{display:inline-flex;justify-content:center;align-items:center;min-height:30px}
.wx-compact-icon .wx-symbol svg{width:32px;height:32px}
.wx-week.wx-compact-week .wx-week-temp{display:flex;justify-content:center;font-size:.9rem;font-weight:740;gap:3px}
.wx-compact-view{font-size:.68rem;font-weight:730;color:#a7effa;white-space:nowrap}
.wx-week.wx-compact-week .wx-week-row-click{border-radius:12px;outline-offset:-3px}
.wx-rain-day-overview{padding:12px;background:#19344c;border:1px solid #547997;border-radius:12px;margin:6px 0 10px}
.wx-rain-day-head{display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap}
.wx-rain-day-head strong{font-size:1rem;color:#eefaff}
.wx-rain-day-head b{font-size:1.5rem;color:#9ce8ff}
.wx-rain-day-head small{font-size:.76rem;color:#c8dceb;font-weight:500}
.wx-rain-day-sub{font-size:.75rem;color:#cfdfec}
.wx-rain-day-periods{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin:10px 0 2px}
.wx-rain-day-period{background:#213d55;border:1px solid #4f7290;border-radius:9px;padding:8px 9px}
.wx-rain-day-period small{display:block;font-size:.73rem;color:#d4e3ef}
.wx-rain-day-period b{display:block;font-size:.98rem;font-variant-numeric:tabular-nums;color:#fff}
@media(max-width:960px){
 .wx-week.wx-compact-week{display:block;background:#172b41!important;border:1px solid #486782!important;overflow:hidden!important}
 .wx-week.wx-compact-week .wx-week-row{flex-direction:row;justify-content:space-between;min-height:54px;border:0;border-radius:0;border-bottom:1px solid #45627e;gap:7px;padding:6px 10px}
 .wx-week.wx-compact-week .wx-week-row:last-child{border-bottom:0}
 .wx-week.wx-compact-week .wx-daycell{flex:1 1 80px;align-items:flex-start;text-align:left;font-size:.83rem}
 .wx-week.wx-compact-week .wx-daycell small{font-size:.67rem}
 .wx-week.wx-compact-week .wx-week-temp{flex:0 0 84px;font-size:.84rem}
 .wx-week.wx-compact-week .wx-compact-icon{flex:0 0 35px}
 .wx-week.wx-compact-week .wx-compact-view{flex:0 0 70px;text-align:right}
}
@media(max-width:480px){
 .wx-week.wx-compact-week .wx-week-row{padding:5px 8px;min-height:51px;gap:5px}
 .wx-week.wx-compact-week .wx-compact-icon{flex-basis:30px}
 .wx-week.wx-compact-week .wx-compact-icon svg{width:28px;height:28px}
 .wx-week.wx-compact-week .wx-compact-view{flex-basis:67px;font-size:.65rem}
 .wx-rain-day-periods{grid-template-columns:repeat(2,minmax(0,1fr))}
}
/* Mobile-first rainfall totals: visible without opening details. */
.wx-compact-view{font-size:.89rem;font-weight:800;font-variant-numeric:tabular-nums;white-space:nowrap;letter-spacing:-.01em}
.wx-week.wx-compact-week .wx-compact-view.wx-wet{color:#98eafa!important}
.wx-week.wx-compact-week .wx-compact-view.wx-dry{color:#d1e4f0!important}
@media(max-width:960px){.wx-week.wx-compact-week .wx-compact-view{flex:0 0 90px;text-align:right;font-size:.79rem}}
@media(max-width:480px){.wx-week.wx-compact-week .wx-compact-view{flex-basis:81px;font-size:.72rem}}
/* Station observations: two independent Ajuricaba sources; not forecasts. */
.wx-local-observation-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:8px 0 12px}
.wx-local-observation{min-width:0;border:1px solid #52758e;border-radius:12px;padding:12px 14px;background:#1b3049;color:#f1f8ff}
.wx-local-observation-head{display:flex;justify-content:space-between;align-items:center;gap:5px 10px;flex-wrap:wrap;margin-bottom:5px}
.wx-local-observation-head strong{font-size:.91rem}
.wx-local-observation-state{font-size:.70rem;color:#a4ecf3}
.wx-local-observation-values{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.wx-local-observation-values small{display:block;color:#bfd2e2;font-size:.67rem}
.wx-local-observation-values b{display:block;color:#f2faff;font-size:1.07rem;font-variant-numeric:tabular-nums}
.wx-local-observation-foot{font-size:.70rem;color:#c2d5e3;margin-top:8px;line-height:1.45}
@media(max-width:760px){.wx-local-observation-grid{grid-template-columns:1fr}.wx-local-observation{padding:10px 12px}}
</style>
""", unsafe_allow_html=True)


def fmt(x, unit="", dec=0):
    return f"{x:.{dec}f}{unit}".replace(".", ",") if pd.notna(x) else "—"


def localtime(value):
    try:
        return pd.Timestamp(value).tz_convert(TZ).strftime("%d/%m/%Y às %H:%M")
    except Exception:
        return "Indisponível"


def frame(rows):
    if not rows:
        return pd.DataFrame(index=pd.DatetimeIndex([], tz=TZ, name="Horário"))
    x = pd.DataFrame(rows)
    x.index = pd.DatetimeIndex(pd.to_datetime(x.pop("time"), utc=True)).tz_convert(TZ)
    x.index.name = "Horário"
    return x.sort_index().loc[lambda a: ~a.index.duplicated(keep="last")]


def column(df, name="consensus"):
    return df[name] if name in df else pd.Series(index=df.index, dtype=float)


def interval(df, start, hours, rain=False, name="consensus"):
    # Precipitation timestamps mark the END of the hourly accumulation.
    idx = pd.date_range(start + H if rain else start, periods=hours, freq="h")
    return column(df, name).reindex(idx)


def stat(values, method):
    # Missing hours must not produce incomplete daily totals or extrema.
    return float(getattr(values, method)()) if len(values) and values.notna().all() else np.nan


def condition(rain, gust=np.nan):
    # Rain/wind indicators only. The engine does not yet provide cloud cover.
    if pd.isna(rain):
        return "—", "Dados de chuva indisponíveis"
    if rain >= 0.2:
        return "🌧️", "Chuva prevista"
    if pd.notna(gust) and gust >= 60:
        return "💨", "Rajadas elevadas"
    return "🌂", "Sem chuva indicada"


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_sky_live():
    return collect_sky()


def load_sky(now):
    """Prefer the cloud snapshot collected by GitHub Actions."""
    snapshot = read_json(DATA/"sky.json")
    try:
        stamp = pd.Timestamp(snapshot["generated_utc"])
        if pd.Timedelta(0) <= now-stamp <= 8*H:
            data = frame(snapshot.get("rows",[]))
            if "cloud_cover" in data and data["cloud_cover"].notna().any():
                return data,snapshot.get("models",[]),stamp.isoformat(),snapshot.get("errors",{})
    except (KeyError,ValueError,TypeError):
        pass
    return fetch_sky_live()


def sky_kind(amount,peak,cloud,daylight):
    if pd.isna(amount):
        return "missing","Precipitação indisponível"
    if amount >= .2:
        if pd.notna(peak) and peak >= 5:
            return "rain2","Chuva prevista; maior intensidade no período ≥ 5 mm/h"
        return "rain","Chuva prevista"
    if pd.isna(cloud):
        return "dry","Sem chuva relevante indicada; nebulosidade indisponível"
    if cloud >= 75:
        return "cloud","Céu nublado previsto"
    if pd.isna(daylight):
        return ("cloud","Nebulosidade parcial; luz do dia indisponível") if cloud >= 25 else ("dry","Nebulosidade baixa; luz do dia indisponível")
    if cloud >= 25:
        return ("part","Parcialmente nublado previsto") if daylight >= .5 else ("partnight","Parcialmente nublado previsto")
    return ("sun","Céu predominantemente aberto previsto") if daylight >= .5 else ("moon","Céu predominantemente aberto previsto")


def symbol(kind,desc):
    # Original, self-contained SVG artwork. No external assets or logo.
    sun = '<circle cx="20" cy="20" r="8" fill="#ffdb78"/><g stroke="#ffdb78" stroke-width="2.6" stroke-linecap="round"><path d="M20 4v4m0 24v4M4 20h4m24 0h4M8.7 8.7l3 3m16.6 16.6 3 3M8.7 31.3l3-3m16.6-16.6 3-3"/></g>'
    moon = '<path d="M27 5a14 14 0 1 0 13 22A13 13 0 0 1 27 5Z" fill="#c9c7ff"/><circle cx="36" cy="8" r="1.8" fill="#e8efff"/>'
    cloud = '<path d="M13 33a8.5 8.5 0 0 1-.9-17A12 12 0 0 1 35 13a9.7 9.7 0 0 1 .8 20Z" fill="#bcd4eb" stroke="#e8f4ff" stroke-width="1.1"/>'
    rain = '<g stroke="#69d7ff" stroke-width="3.2" stroke-linecap="round"><path d="m17 36-3 6m12-6-3 6m12-6-3 6"/></g>'
    heavy = '<g stroke="#63d6ff" stroke-width="2.6" stroke-linecap="round"><path d="M12 35l-3 6M19 35l-3 6M26 35l-3 6M33 35l-3 6M40 35l-3 6"/></g>'
    if kind == "missing":
        return f'<span class="wx-missing" title="{escape(desc)}" aria-label="{escape(desc)}">—</span>'
    if kind == "dry":
        art = '<path d="M24 7C20 15 12 23 12 30a12 12 0 0 0 24 0c0-7-8-15-12-23Z" fill="none" stroke="#8da9be" stroke-width="2"/><path d="m8 41 32-34" stroke="#b7cadd" stroke-width="2.7" stroke-linecap="round"/>'
    elif kind == "sun":
        art = '<g transform="translate(4 4)">'+sun+'</g>'
    elif kind == "moon":
        art = moon
    elif kind in ("part","partnight"):
        art = '<g transform="translate(-1 -2) scale(.82)">'+(sun if kind=="part" else moon)+'</g><g transform="translate(7 9) scale(.85)">'+cloud+'</g>'
    elif kind in ("rain","rain2"):
        art = cloud+(heavy if kind=="rain2" else rain)
    else:
        art = '<g transform="translate(0 4)">'+cloud+'</g>'
    label = escape(desc)
    return f'<span class="wx-symbol" title="{label}" role="img" aria-label="{label}"><svg viewBox="0 0 48 48" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">{art}</svg></span>'


def html(body):
    st.markdown(body, unsafe_allow_html=True)


@st.cache_data(ttl=1800, show_spinner=False)
def live(calibration):
    models, errors = collect_operational_models()
    issued = pd.Timestamp.now(tz="UTC")
    out, matrix = forecast(models, calibration, issued)
    return {"generated_utc": issued.isoformat(), "models": list(models),
            "policy_version": POLICY_VERSION, "specialist_usage": specialist_usage(out),
            "forecast": {v: frame_payload(d) for v, d in out.items()},
            "comparison": {v: frame_payload(d) for v, d in matrix.items()},
            "live_errors": errors, "calibration_generated_utc": calibration.get("generated_utc")}


def usable(payload):
    return any(pd.notna(r.get("consensus")) for rows in payload.get("forecast", {}).values() for r in rows)


cal = read_json(DATA / "calibration.json")
diag = read_json(DATA / "diagnostics.json")
payload = read_json(DATA / "latest.json")
now = pd.Timestamp.now(tz="UTC")
if not usable(payload) or payload.get("policy_version") != POLICY_VERSION or now - pd.Timestamp(payload["generated_utc"]) > 8 * H:
    with st.spinner("Consultando os modelos meteorológicos..."):
        try:
            fresh = live(cal)
            if usable(fresh):
                payload = fresh
        except Exception:
            st.warning("Consulta ao vivo indisponível. Tentando usar a última coleta.")
if not usable(payload):
    st.title("Ajuricaba Weather PRO")
    st.error("Ainda não há previsões válidas disponíveis.")
    with st.expander("Diagnóstico"):
        st.json(diag)
    st.stop()

now = pd.Timestamp.now(tz="UTC")
generated = pd.Timestamp(payload["generated_utc"])
age = (now - generated).total_seconds() / 3600
start = now.ceil("h").tz_convert(TZ)
f = {v: frame(payload["forecast"].get(v, [])) for v in VARIABLES}
matrix = {v: frame(payload.get("comparison", {}).get(v, [])) for v in VARIABLES}
T, R, U, W, G = (f[v] for v in ("temperature_2m", "precipitation", "relative_humidity_2m", "wind_speed_10m", "wind_gusts_10m"))
t24 = interval(T, start, 24)
r24 = interval(R, start, 24, rain=True)
g24 = interval(G, start, 24)
u24 = interval(U, start, 24)
w24 = interval(W, start, 24)
rain24, gust24 = stat(r24, "sum"), stat(g24, "max")
low, high = stat(t24, "min"), stat(t24, "max")
icon, label = condition(r24.iloc[0], g24.iloc[0])

if age > 12:
    st.error(f"Coleta desatualizada ({age:.1f} horas). Não utilize como previsão atual.")
elif age > 8:
    st.warning("Última coleta há mais de 8 horas.")

# Visual supplement is deliberately separate from the calibrated meteorological engine.
sky,sky_models,sky_updated,sky_errors = load_sky(now) if age <= 12 else (pd.DataFrame(index=pd.DatetimeIndex([],tz=TZ)),[],None,{"status":"Previsão principal desatualizada"})
C = sky
def sky_interval(first,hours):
    clouds = interval(C,first,hours,name="cloud_cover")
    daylight = interval(C,first,hours,name="is_day")
    return stat(clouds,"mean"),stat(daylight,"mean")


def rain_class(amount,period=False):
    # Purely visual thresholds; no claim of an official warning.
    if pd.isna(amount):
        return "wx-missing-value"
    if amount >= (25 if period else 50):
        return "wx-rain-very"
    if amount >= (10 if period else 25):
        return "wx-rain-heavy"
    return "wx-dry" if amount < .05 else "wx-wet"


def temperature_class(value):
    if pd.isna(value):
        return "wx-missing-value"
    if value < 15:
        return "wx-temp-cool"
    if value < 23:
        return "wx-temp-mild"
    if value < 30:
        return "wx-temp-warm"
    return "wx-temp-hot"


def agreement(totals):
    # Compare independent families, not correlated members within one family.
    # Complete 24h totals only; heuristic describes spread, not probability/skill.
    if len(totals) < 3:
        return "Indisponível","wx-agree-unknown",len(totals)
    spread = float(totals.max()-totals.min())
    median = float(totals.median())
    if spread <= max(5.,.5*median):
        return "Alta","wx-agree-high",len(totals)
    if spread <= max(15.,median):
        return "Moderada","wx-agree-mid",len(totals)
    return "Baixa","wx-agree-low",len(totals)


def period_symbol(first,stop):
    if first >= stop:
        return symbol("missing","Período já transcorrido")
    hours = int((stop-first)/H)
    rain = interval(R,first,hours,rain=True)
    amount,peak = stat(rain,"sum"),stat(rain,"max")
    cloud,daylight = sky_interval(first,hours)
    kind,desc = sky_kind(amount,peak,cloud,daylight)
    title = f"{first:%d/%m %Hh}–{stop:%d/%m %Hh}: {desc}"
    if pd.notna(amount):
        title += f" · {fmt(amount,' mm',1)}"
    if kind in ("sun","moon","part","partnight","cloud"):
        origins = interval(C,first,hours,name="source").dropna().unique()
        if len(origins):
            title += " · " + " / ".join(sorted(str(x) for x in origins))
    temperature = stat(interval(T,first,hours),"mean")
    values = (f'<span class="wx-period-data" title="Temperatura média e chuva acumulada no período">'
              f'<span class="wx-period-temp {temperature_class(temperature)}">{fmt(temperature,"°")}</span>'
              f'<span class="wx-period-amount {rain_class(amount,period=True)}">{fmt(amount," mm",1)}</span></span>')
    return symbol(kind,title)+values


cloud_now,day_now = sky_interval(start,1)
kind,label = sky_kind(r24.iloc[0],r24.iloc[0],cloud_now,day_now)
icon = symbol(kind,label)
rm24 = matrix["precipitation"].reindex(index=r24.index,columns=list(BASE_MODELS))
totals24 = rm24.sum(min_count=24).dropna()
family_totals = {}
for m,total in totals24.items():
    if m in MODELS:
        family_totals.setdefault(MODELS[m][1],[]).append(float(total))
family_amounts = pd.Series({family:float(np.mean(values)) for family,values in family_totals.items()},dtype=float)
agree_label,agree_class,agree_n = agreement(family_amounts if age <= 8 else pd.Series(dtype=float))
agree_tip = "Concordância qualitativa entre acumulados de 24h de famílias distintas; não mede a probabilidade de acerto. Mínimo de 3 famílias com cobertura completa. Alta: amplitude até 5 mm ou metade da mediana; moderada: até 15 mm ou a mediana; baixa: acima disso."
agree_html = (f'<span class="wx-agreement {agree_class}" title="{escape(agree_tip)}">'
              f'<span class="wx-agreement-dot"></span>Concordância da chuva: <b>{agree_label}</b> · {agree_n} famílias</span>')
if len(totals24) >= 2:
    rmin,rmax = totals24.min(),totals24.max()
    cls = "wx-range wx-warn" if agree_label == "Baixa" else "wx-range"
    range_html = (f'<div class="{cls}">{agree_html}'
                  f'<span title="Menor e maior acumulado bruto individual; não é intervalo de confiança">Faixa das fontes de chuva: '
                  f'<strong>{fmt(rmin,"",1)}–{fmt(rmax," mm",1)}</strong></span></div>')
else:
    range_html = f'<div class="wx-range">{agree_html}<span>Faixa indisponível</span></div>'
active_count = len(set(payload.get("models",[])).intersection(MODELS))
policy_live = payload.get("policy_version")==POLICY_VERSION
policy_tip = "UKMO: temperatura, umidade e rajadas; JMA: vento. Uso seletivo por antecedência, baseado no backtest; chuva mantém as fontes originais. Validação prospectiva em andamento."
source_html = (f'<div class="wx-source-line"><span class="wx-count {"wx-sources-ok" if active_count == 7 and age <= 8 else "wx-sources-partial"}">{active_count}/7 fontes coletadas</span>'
               f'<span class="wx-count wx-trial" title="{escape(policy_tip)}">{"Uso seletivo" if policy_live else "Coleta anterior"}</span></div>')

# Local measurements are queried independently of the modeled forecast.
# WeatherLink access requires station permissions and secrets; never invent a reading.
try:
    weatherlink_secrets = st.secrets.get("weatherlink", {})
    line26_api_key = weatherlink_secrets.get("api_key")
    line26_api_secret = weatherlink_secrets.get("api_secret")
except Exception:
    line26_api_key = line26_api_secret = None


@st.cache_data(ttl=300, show_spinner=False)
def _line26_cached(api_key, api_secret):
    return get_recent_observation(api_key, api_secret)


line26 = (_line26_cached(line26_api_key, line26_api_secret)
          if line26_api_key and line26_api_secret
          else {"state": "Credenciais nao configuradas"})


@st.cache_data(ttl=600, show_spinner=False)
def _line26_public_cached():
    return fetch_public()


# No account needed; when the public station is absent, it simply stays unavailable.
line26_public = _line26_public_cached()
local_station_data = read_json(DATA / "station_latest.json")
local_sources = local_observations(line26, line26_public, local_station_data, now=now)
local_temp, local_temp_time = current_temperature(line26, now=now)
if local_temp is not None:
    local_temp_value = fmt(local_temp, " °C", 1)
    local_temp_meta = "Medida em " + localtime(local_temp_time) + " · WeatherLink · até 30 min"
    local_temp_class = "wx-local-temperature-value"
elif line26_api_key and line26_api_secret:
    local_temp_value = "Indisponível"
    local_temp_meta = "Sem temperatura medida recente nesta consulta · " + str(line26.get("state", "indisponível"))
    local_temp_class = "wx-local-temperature-value wx-unavailable"
else:
    local_temp_value = "Indisponível"
    local_temp_meta = "WeatherLink direto não configurado; verificando dados públicos da Linha 26 abaixo"
    local_temp_class = "wx-local-temperature-value wx-unavailable"

local_temp_html = (
    '<div class="wx-local-temperature" role="group" aria-label="Temperatura realmente medida na Linha 26">'
    '<div><div class="wx-local-temperature-label">🌡️ Temperatura medida · Linha 26 (Ajuricaba)</div>'
    f'<div class="wx-local-temperature-meta">{escape(local_temp_meta)}</div></div>'
    f'<strong class="{local_temp_class}">{escape(local_temp_value)}</strong></div>'
)

metrics = [("💧","Chuva em 24h",fmt(rain24," mm",1)),("◉","Umidade",fmt(u24.iloc[0],"%")),
           ("↝","Vento",fmt(w24.iloc[0]," km/h")),("⇢","Rajada máx. 24h",fmt(gust24," km/h"))]
metric_classes = ["wx-metric-rain","wx-metric-humidity","wx-metric-wind",
                  "wx-metric-gust"+(" wx-gust-high" if pd.notna(gust24) and gust24>=60 else "")]
metrics_html = ''.join(f'<div class="wx-metric {metric_classes[i]}"><span class="wx-metric-icon">{ic}</span><div><small>{k}</small><b class="{rain_class(rain24) if i == 0 else ("wx-missing-value" if v=="—" else "")}">{v}</b></div></div>'
                       for i,(ic,k,v) in enumerate(metrics))
html(f'<section class="wx-shell"><div class="wx-head"><div>'
     f'<div class="wx-brand">WEATHER PRO · MULTIMODELOS</div><div class="wx-city">Ajuricaba / RS</div></div>'
     f'<div class="wx-update">Coleta {localtime(generated)} · Brasília{source_html}</div></div>'
     f'<div class="wx-overview"><div class="wx-now">{icon}<div><div class="wx-temp {temperature_class(t24.iloc[0])}">{fmt(t24.iloc[0],"°C")}</div>'
     f'<div class="wx-forecast-origin">Temperatura prevista · modelos · próxima hora</div>'
     f'<div class="wx-label">{escape(label)}</div>'
     f'<div class="wx-sub">Previsão {start:%d/%m às %Hh} · {fmt(low,"°")} / {fmt(high,"°")} em 24h</div></div></div>'
     f'<div class="wx-metrics">{metrics_html}</div></div>{local_temp_html}{range_html}</section>')

PERIODS = ["Madrugada","Manhã","Tarde","Noite"]
SHORT_DAYS = ["Segunda","Terça","Quarta","Quinta","Sexta","Sábado","Domingo"]
days = [start.normalize()+pd.Timedelta(days=i) for i in range(7)]


def day_name(day):
    local_today = now.tz_convert(TZ).normalize()
    return "Hoje*" if day == local_today else ("Amanhã" if day == local_today+pd.Timedelta(days=1) else SHORT_DAYS[day.weekday()])



def daily_table():
    """Minimal daily forecast: display total mm and open hourly details on click."""
    rows = []
    for day in days:
        first = max(day, start)
        last = day + pd.Timedelta(days=1)
        hours = max(0, int((last-first)/H))
        temperatures = interval(T, first, hours)
        rain = interval(R, first, hours, rain=True)
        rain_amount = stat(rain, "sum")
        rain_text = fmt(rain_amount, " mm", 1) if pd.notna(rain_amount) else "—"
        clouds, sunlight = sky_interval(first, hours)
        sky_type, sky_description = sky_kind(rain_amount, stat(rain, "max"), clouds, sunlight)
        icon_html = symbol(sky_type, sky_description)
        low = fmt(stat(temperatures, "min"), "°")
        high = fmt(stat(temperatures, "max"), "°")
        title = day_name(day)
        today_class = " wx-today" if day == now.tz_convert(TZ).normalize() else ""
        rows.append(
            f'<div class="wx-week-row{today_class}" role="group">'
            f'<div class="wx-daycell">{escape(title)}<small>{day:%d/%m}</small></div>'
            f'<div class="wx-compact-icon" aria-hidden="true">{icon_html}</div>'
            f'<div class="wx-week-temp"><span class="wx-low">{low}</span><span class="wx-sep">/</span>'
            f'<span class="wx-high">{high}</span></div>'
            f'<div class="wx-compact-view {rain_class(rain_amount)}" '
            f'title="Acumulado de chuva previsto; clique para detalhes">💧 {rain_text}</div>'
            f'<a class="wx-week-row-click" href="?dia={day:%Y-%m-%d}" target="_self" '
            f'aria-label="Chuva prevista {rain_text} em {escape(title)} {day:%d/%m}; abrir detalhes por hora" '
            f'title="Abrir chuva prevista para {day:%d/%m}"></a></div>'
        )
    return ('<div class="wx-week wx-compact-week" role="group" '
            'aria-label="Previsão compacta de sete dias; toque para detalhes">'
            + ''.join(rows) + '</div>')


def rain_day_detail(day):
    """Whole-day totals require full data; today excludes elapsed hours."""
    first = max(day, start)
    stop = day + pd.Timedelta(days=1)
    hours = max(0, int((stop-first)/H))
    forecast = interval(R, first, hours, rain=True)
    total = stat(forecast, "sum")
    valid = int(forecast.notna().sum())
    periods = []
    for i, name in enumerate(PERIODS):
        begin = max(first, day + pd.Timedelta(hours=6*i))
        end = day + pd.Timedelta(hours=6*(i+1))
        count = max(0, int((end-begin)/H))
        values = interval(R, begin, count, rain=True)
        amount = stat(values, "sum") if count else np.nan
        periods.append(
            f'<div class="wx-rain-day-period"><small>{escape(name)} · {6*i:02d}–{6*(i+1):02d}h</small>'
            f'<b>{fmt(amount, " mm", 1)}</b></div>'
        )
    note = "Hoje: somente horas futuras" if day == now.tz_convert(TZ).normalize() else "Dia completo (00h–24h)"
    return (
        '<div class="wx-rain-day-overview"><div class="wx-rain-day-head">'
        f'<strong>💧 Chuva prevista em {escape(day_name(day).replace("*", ""))} · {day:%d/%m}</strong>'
        f'<b>{fmt(total, "", 1)} <small>mm</small></b></div>'
        f'<div class="wx-rain-day-sub">{note} · cobertura {valid}/{hours} horas · não é medição local</div>'
        f'<div class="wx-rain-day-periods">{"".join(periods)}</div></div>'
    )


def detailed_day(day):
    first = max(day,start)
    hours = int((day+pd.Timedelta(days=1)-first)/H)
    t = interval(T,first,hours)
    rain = interval(R,first,hours,rain=True)
    wind = interval(W,first,hours)
    gust = interval(G,first,hours)
    chance = interval(R,first,hours,rain=True,name="rain_probability")
    rows = []
    for i,ts in enumerate(t.index):
        cloud,light = sky_interval(ts,1)
        kind,desc = sky_kind(rain.iloc[i],rain.iloc[i],cloud,light)
        probability = fmt(chance.iloc[i]*100,"%") if pd.notna(chance.iloc[i]) else "—"
        rows.append(f'<tr><td>{ts:%Hh}</td><td>{symbol(kind,desc)}</td><td class="{temperature_class(t.iloc[i])}">{fmt(t.iloc[i],"°")}</td>'
                    f'<td class="{rain_class(rain.iloc[i],period=True)}">{fmt(rain.iloc[i],"",1)}</td><td class="wx-prob">{probability}</td>'
                    f'<td class="wx-wind">{fmt(wind.iloc[i])}</td><td class="{"wx-rain-heavy" if pd.notna(gust.iloc[i]) and gust.iloc[i]>=60 else "wx-wind"}">{fmt(gust.iloc[i])}</td></tr>')
    return ('<div class="wx-detail-wrap"><table class="wx-detail" aria-label="Previsão por hora"><thead><tr>'
            '<th>Hora</th><th>Tempo</th><th>Temp.</th><th>Chuva (mm)</th><th>Prob.</th><th>Vento (km/h)</th><th>Rajada (km/h)</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table></div>')


def _clear_hourly_day():
    """Remove the requested day so closing the popup does not reopen it."""
    if "dia" in st.query_params:
        del st.query_params["dia"]


@st.dialog("Previsão de chuva por hora", width="large", on_dismiss=_clear_hourly_day)
def show_hourly_dialog(day):
    st.caption(f"Ajuricaba/RS · {day_name(day).replace('*', '')} · {day:%d/%m/%Y}")
    st.markdown(rain_day_detail(day), unsafe_allow_html=True)
    st.markdown(detailed_day(day), unsafe_allow_html=True)
    st.caption("Chuva prevista para cada hora, não volume observado. Probabilidade exibida somente quando calibrada.")
    if st.button("Fechar detalhes", key="close_hourly_dialog"):
        _clear_hourly_day()
        st.rerun()



def local_station_cards(rows):
    """Instrumental station cards for readings from Ajuricaba only."""
    cards = []
    for row in rows:
        label = escape(row["label"])
        state = escape(row["state"])
        timestamp = localtime(row.get("timestamp")) if row.get("timestamp") else "Sem leitura válida de hoje"
        rain = fmt(row.get("rain_today_mm"), " mm", 1)
        temp = fmt(row.get("temperature_c"), " °C", 1)
        hum = fmt(row.get("humidity_pct"), "%", 0)
        source = escape(row["source"])
        cards.append(
            f'<section class="wx-local-observation" role="group" aria-label="{label}">'
            f'<div class="wx-local-observation-head"><strong>📍 {label}</strong>'
            f'<span class="wx-local-observation-state">{state}</span></div>'
            f'<div class="wx-local-observation-values">'
            f'<div><small>Chuva hoje</small><b>{rain}</b></div>'
            f'<div><small>Temperatura medida</small><b>{temp}</b></div>'
            f'<div><small>Umidade</small><b>{hum}</b></div>'
            f'</div><div class="wx-local-observation-foot">{source} · '
            f'{escape(timestamp)} · — significa indisponível, não 0 mm</div></section>'
        )
    return '<div class="wx-local-observation-grid" aria-label="Medições locais em Ajuricaba">' + ''.join(cards) + '</div>'

def station_card(station,now,compact=False):
    last=station.get("last_observed_utc")
    try:
        age=(now-pd.Timestamp(last))/H if last else np.inf
    except (TypeError,ValueError):
        age=np.inf
    recent=0<=age<=3
    delayed=3<age<=6
    label="Medição recente" if recent else ("Medição atrasada" if delayed else "Sem dados recentes")
    cls="wx-agree-high" if recent else ("wx-agree-mid" if delayed else "wx-agree-unknown")
    values=station.get("latest",{})
    rain=station.get("today_rain",{})
    rain_current=rain.get("date")==now.tz_convert(TZ).strftime("%Y-%m-%d")
    r=rain.get("mm") if rain_current and age<=6 else None
    items=[("Temperatura",fmt(values.get("temperature_2m"),"°C",1)),
           ("Umidade",fmt(values.get("relative_humidity_2m"),"%")),
           ("Chuva hoje",fmt(r," mm",1)),
           ("Vento",fmt(values.get("wind_speed_10m")," km/h",1)),
           ("Rajadas",fmt(values.get("wind_gusts_10m")," km/h",1))]
    if not last:
        items=[(name,"—") for name,_ in items]
    measure=f"Última medição: {localtime(last)}" if last else "Nenhuma medição recuperada"
    if not recent and last:
        measure += " · Valores históricos, não condição atual"
    if compact and not recent:
        short_measure=f"Última medição: {localtime(last)}" if last else "Aguardando medições do INMET"
        return (f'<section class="wx-station wx-station-compact"><div class="wx-station-inline">'
                f'<strong>Estação local · B843</strong><span>{escape(short_measure)} · Histórico na aba Estação</span></div>'
                f'<span class="wx-station-state {cls}">● {label}</span></section>')
    cells=''.join(f'<div class="wx-station-cell"><small>{name}</small><b>{value}</b></div>' for name,value in items)
    check=station.get("generated_utc")
    foot=f"Consulta: {localtime(check)}" if check else "Primeira coleta pendente"
    if rain_current and rain.get("expected_hours",0):
        foot+=f" · Chuva: {rain.get('valid_hours',0)}/{rain['expected_hours']} horas observadas"
        if r is not None and rain.get("through_utc"):
            foot+=f" até {pd.Timestamp(rain['through_utc']).tz_convert(TZ):%Hh}"
    return (f'<section class="wx-station {"wx-station-stale" if not recent else ""}"><div class="wx-station-top"><div>'
            f'<div class="wx-station-title">ESTAÇÃO LOCAL · INMET B843</div><div class="wx-station-sub">{escape(measure)}</div></div>'
            f'<div class="wx-station-state {cls}">● {label}</div></div><div class="wx-station-grid">{cells}</div>'
            f'<div class="wx-station-foot">{escape(foot)} · Observações horárias, não previsões.</div></section>')


station_payload=local_station_data
# Show verified same-day observations from both Ajuricaba stations.
# Never substitute Panambi/Ijui or a forecast for a local rain measurement.
html(local_station_cards(local_sources))
# Keep INMET historical link in the Station tab but avoid duplicating the stale banner.
if not any(row.get("rain_today_mm") is not None or row.get("temperature_c") is not None
           for row in local_sources):
    html(station_card(station_payload,now,compact=True))

overview, summary, hourly, compare, audit, station_tab = st.tabs(["Previsão", "Análise", "Gráficos", "Modelos", "Precisão", "Estação"])
with overview:
    html('<div class="wx-compact-heading"><strong>Próximos 7 dias</strong>'
         '<span>Chuva prevista em mm · toque no dia para ver os horários</span></div>')
    html(daily_table())
    st.caption("Acumulados de chuva previstos (não medidos). Toque no dia para ver cada período e hora. Hoje inclui somente as horas futuras.")

    requested_day = st.query_params.get("dia", "")
    selected_day = next((d for d in days if d.strftime("%Y-%m-%d") == requested_day), None)
    if selected_day is not None:
        show_hourly_dialog(selected_day)
    # Keep complementary sky diagnostics out of the compact first view.
    if sky_errors:
        with st.expander("Informações complementares da nebulosidade"):
            st.caption("Nebulosidade estimada não representa medição em Ajuricaba nem altera os modelos de chuva.")
            st.json(sky_errors)

    html('<div class="wx-radar-header"><b>Radar meteorológico · Windy</b><span>Ajuricaba/RS · imagens de chuva</span></div>')
    radar_source = st.radio("Radar", ["Windy", "RainViewer"], key="home_radar_source",
                            horizontal=True, label_visibility="collapsed")
    if radar_source == "Windy":
        windy_embed = ("https://embed.windy.com/embed2.html"
                       "?lat=-28.2208&lon=-53.6736&detailLat=-28.2208&detailLon=-53.6736"
                       "&width=960&height=520&zoom=8&level=surface&overlay=radar&product=radar"
                       "&menu=&message=&marker=true&calendar=now&pressure=&type=map"
                       "&location=coordinates&detail=&metricWind=km%2Fh&metricTemp=%C2%B0C&radarRange=-1")
        component_iframe(windy_embed, height=490, scrolling=False)
        st.caption("Radar Windy incorporado, centrado em Ajuricaba. A cobertura e o período exibidos são definidos pelo Windy.")
    else:
        try:
            map_html = (Path(__file__).resolve().parent / "radar.html").read_text(encoding="utf-8")
            component_html(map_html, height=560, scrolling=False)
        except OSError:
            st.warning("Mapa RainViewer indisponível.")
    st.markdown("[Abrir Windy completo e seus alertas](https://www.windy.com/-Weather-radar-radar?radar,-28.221,-53.674,8)"
                " · [RainViewer](https://www.rainviewer.com/)")
    st.caption("O radar é uma observação regional, não uma previsão de milímetros. Ausência de ecos não garante ausência de chuva.")
    st.markdown("**Atenção para as próximas 24 horas**")
    attention = evaluate_attention(
        r24.tolist(), g24.tolist(), age
    )
    if attention["status"] == "atenção":
        for signal in attention["signals"]:
            st.warning(f"**{signal['label']}:** {fmt(signal['value'], '', 1)} {signal['unit']} (previsão experimental)")
    elif attention["status"] == "sem_limite_atingido":
        st.info("Nenhum limite experimental atingido nos dados disponíveis. Isso não significa ausência de risco.")
    else:
        st.info("Avisos experimentais indisponíveis: previsão desatualizada ou incompleta.")
    st.caption("Estes são sinais do nosso algoritmo, NÃO notificações do Windy nem avisos oficiais."
               " Critérios: 15 mm em 6h, 35 mm em 24h ou rajadas de 60 km/h.")
    st.markdown("[Consultar meus alertas no Windy](https://www.windy.com/)"
                " · [Avisos oficiais INMET](https://alertas2.inmet.gov.br/)"
                " · [Defesa Civil RS](https://www.defesacivil.rs.gov.br/)")


with summary:
    st.subheader("Chuva regional observada × previsão de Ajuricaba")
    st.caption("Comparação de contexto: sensores de outros municípios observam horas passadas; a previsão abaixo representa horas futuras em Ajuricaba. Não é medição local nem avaliação direta de acerto.")
    recent_three = interval(R, start, 3, rain=True)
    future_rain = stat(recent_three, "sum")
    st.metric("Previsão Ajuricaba · próximas 3 horas completas",
              fmt(future_rain, " mm", 1))
    if st.toggle("Consultar Panambi e Ijuí agora", key="regional_rain_enabled"):
        @st.cache_data(ttl=300, show_spinner=False)
        def _regional_rain_cached():
            return get_nearby()
        region_report = _regional_rain_cached()
        references = regional_references(region_report, now=pd.Timestamp.now(tz="UTC"))
        for city_ref in references:
            with st.container(border=True):
                col1, col2 = st.columns([3, 2])
                with col1:
                    st.write(f"**{city_ref['city']} · {city_ref['code']}**")
                    distance = city_ref.get("distance_km")
                    distance_str = fmt(distance, " km", 1) if distance is not None else "distância indisponível"
                    st.caption(f"Distância até Ajuricaba: {distance_str} · {city_ref['state']}")
                    if city_ref.get("observed_local"):
                        st.caption("Leitura: " + localtime(city_ref["observed_local"]))
                with col2:
                    st.metric("Chuva observada · última hora",
                              fmt(city_ref.get("rain_1h_mm"), " mm", 1))
                    st.caption("Últimas 3 horas: " + fmt(city_ref.get("rain_3h_mm"), " mm", 1))
        st.caption("Somente leituras recentes e homologadas são quantificadas. Traço (—) significa sem medição válida, nunca 0 mm. Consulta externa em cache de 5 minutos.")
        if region_report.get("state") != "Consulta realizada":
            st.warning("Fonte regional indisponível: " + region_report.get("state", "Sem diagnóstico"))
    else:
        st.info("Ative a consulta para visualizar chuva realmente medida em Panambi e Ijuí. Não são sensores instalados em Ajuricaba.")
    st.subheader("Chuva regional · histórico instrumental")
    st.caption("Estações de Panambi e Ijuí; os volumes horários medidos NÃO são medições de Ajuricaba. Fonte: Defesa Civil RS.")
    regional_days = st.selectbox("Período do histórico regional", [1, 3, 7, 30], index=2,
                                format_func=lambda value: f"Últimos {value} dia(s)",
                                key="regional_history_days")
    regional_hourly_status = read_regional_json(DATA / "regional_hourly_status.json")
    regional_archived = recent_hourly_rain(root=DATA / "regional_hourly",
                                          days=regional_days,
                                          now=pd.Timestamp.now(tz="UTC"))
    if regional_hourly_status:
        st.caption("Consulta histórica: " + localtime(regional_hourly_status.get("checked_utc"))
                   + " · " + str(regional_hourly_status.get("status", "Indisponível"))
                   + " · leituras horárias válidas: " + str(regional_hourly_status.get("valid_hourly_blocks", 0)))
        if regional_hourly_status.get("request_errors"):
            st.warning("Algumas consultas históricas falharam; os períodos sem medição permanecem ausentes.")
    if regional_archived:
        hourly_df = pd.DataFrame(regional_archived)
        hourly_df = hourly_df.rename(columns={"time": "Hora", "city": "Estação",
                                              "rain_hour_mm": "Chuva horária medida (mm)",
                                              "station_code": "Código"})
        st.dataframe(hourly_df.sort_values("Hora", ascending=False), hide_index=True, use_container_width=True)
        st.caption("Cada valor é o acumulado de um único bloco de uma hora. Não há preenchimento artificial de lacunas.")
        coverage = pd.DataFrame(hourly_rain_coverage(regional_archived))
        if not coverage.empty:
            coverage = coverage.rename(columns={"city": "Estação", "date_local": "Dia",
                                                 "observed_hours": "Horas medidas",
                                                 "rain_day_mm": "Chuva diária (mm)",
                                                 "coverage": "Cobertura"})
            st.dataframe(coverage, hide_index=True, use_container_width=True)
            st.caption("Total diário aparece apenas com 24 horas medidas; dias incompletos ficam sem total.")
    else:
        st.info("Histórico por hora ainda indisponível. As consultas anteriores de acumulado móvel não são somadas.")
        rolling = recent_history(root=DATA / "regional_observations",
                                 days=regional_days, now=pd.Timestamp.now(tz="UTC"))
        if rolling:
            st.dataframe(pd.DataFrame(rolling).rename(columns={
                "time": "Horário", "city": "Estação", "station_code": "Código",
                "rain_1h_mm": "Chuva na última hora (mm)"}),
                hide_index=True, use_container_width=True)
            st.caption("Leituras pontuais com janela móvel de 1h. Não somar para estimar chuva diária.")
    st.divider()
    if pd.notna(rain24):
        wet = r24[r24 >= .2]
        st.write(f"**Chuva estimada nas próximas 24h completas:** {fmt(rain24,' mm',1)}.")
        if len(wet):
            st.write(f"Primeira e última hora com chuva indicada: {(wet.index[0]-H):%d/%m %Hh} a {wet.index[-1]:%d/%m %Hh} (pode haver interrupções).")
            st.write(f"Pico de chuva estimado: {fmt(wet.max(),' mm',1)} na hora encerrada às {wet.idxmax():%d/%m %Hh}.")
        else:
            st.write("Nenhuma hora com chuva estimada de pelo menos 0,2 mm. Chuva localizada não está descartada.")
    else:
        st.info("Cobertura insuficiente para estimar o acumulado das próximas 24h.")
    rm = matrix["precipitation"].reindex(index=r24.index,columns=list(BASE_MODELS))
    totals = rm.sum(min_count=24).dropna()
    if len(totals) >= 2:
        st.write(f"Acumulados dos modelos: **{fmt(totals.min(),' mm',1)} a {fmt(totals.max(),' mm',1)}**. É uma faixa de divergência, não um intervalo de confiança.")
    if g24.notna().any() and g24.max() >= 60:
        st.warning("Rajadas elevadas previstas. Consulte os avisos oficiais. Ainda não há previsão específica de tempestades severas.")
    method = column(R,"status").reindex(r24.index)
    st.caption(f"Horas de chuva com ajuste histórico: {int(method.eq('Ajuste histórico').sum())}/24.")
    if payload.get("policy_version")==POLICY_VERSION:
        st.caption("Sete fontes coletadas. UKMO e JMA incorporados provisoriamente por variável e prazo; precipitação mantém a configuração original.")
        usage = payload.get("specialist_usage",{})
        used = [{"Variável":VARIABLES.get(v,v),"Modelo":MODELS.get(m,(m,))[0],"Horas de contribuição":n}
                for v,models in usage.items() for m,n in models.items()]
        if used:
            st.dataframe(pd.DataFrame(used),hide_index=True,use_container_width=True)
    st.info("A previsão é experimental. Ajustes históricos não garantem desempenho futuro; divergência entre modelos não equivale a probabilidade.")

with hourly:
    v = st.selectbox("Variável",list(VARIABLES),format_func=VARIABLES.get,key="hourly")
    hours = st.slider("Horas à frente",24,168,72,24)
    rain = v == "precipitation"
    idx = pd.date_range(start+(H if rain else pd.Timedelta(0)),periods=hours,freq="h")
    subset = f[v].reindex(idx)
    plot = subset.reindex(columns=["consensus","minimum","maximum"]).rename(columns={"consensus":"Consenso","minimum":"Menor modelo bruto","maximum":"Maior modelo bruto"})
    if plot["Consenso"].notna().any():
        if rain:
            st.bar_chart(plot[["Consenso"]],color="#65D7F6")
            st.caption("Cada barra termina no horário indicado.")
        else:
            st.line_chart(plot,color=["#65D7F6","#91CAFF","#FFD27D"])
        with st.expander("Detalhes por hora"):
            st.dataframe(subset,use_container_width=True)
    else:
        st.info("Sem dados válidos para esta variável.")

with compare:
    v = st.selectbox("Comparar",list(VARIABLES),format_func=VARIABLES.get,key="compare")
    hours = st.slider("Período de comparação",24,168,72,24,key="compare_hours")
    idx = pd.date_range(start+(H if v=="precipitation" else pd.Timedelta(0)),periods=hours,freq="h")
    comp = matrix[v].reindex(idx).rename(columns={m:MODELS[m][0] for m in MODELS})
    comp["Consenso"] = column(f[v]).reindex(idx)
    if comp.notna().any().any():
        chart_colors = {"Consenso":"#EDF6FF",**dict(zip([MODELS[m][0] for m in MODELS],["#65D7F6","#A6B9FF","#91E0CB","#FFD27D","#FFAC91","#C4B9FF","#F0A8E0"]))}
        st.line_chart(comp,color=[chart_colors.get(c,"#A9BFD4") for c in comp.columns])
        if v == "precipitation":
            st.dataframe(comp.sum(min_count=hours).rename("Acumulado (mm)"),use_container_width=True)
        with st.expander("Valores individuais"):
            st.dataframe(comp,use_container_width=True)
    else:
        st.info("Sem comparação disponível.")
    st.caption("As sete fontes são exibidas para comparação; o consenso usa fontes selecionadas por variável e antecedência. UKMO e JMA não alteram a chuva operacional. Ausências não são preenchidas com zeros. Modelos podem ser correlacionados.")

with audit:
    st.write("**Estação de referência:** INMET B843 — Ajuricaba/RS")
    st.write("**Última calibração:**",localtime(cal.get("generated_utc")))
    groups = cal.get("groups",{})
    if groups:
        lead = st.selectbox("Antecedência histórica",[1,3,5,7],format_func=lambda n:f"{n} dia(s)")
        v = st.selectbox("Variável avaliada",list(VARIABLES),format_func=VARIABLES.get,key="audit")
        spec = groups.get(f"{lead}:{v}")
        if spec:
            table = pd.DataFrame.from_dict(spec["test_scores"],orient="index")
            st.dataframe(table.sort_values("MAE"),use_container_width=True)
            st.caption("MAE e RMSE menores são melhores; viés próximo de zero; CSI maior é melhor.")
            st.write("Método:",spec.get("selected_method","Consenso / ajuste histórico"))
            st.write("Ajuste aprovado retrospectivamente:","Sim" if spec.get("approved_for_operation") else "Não")
            st.write("Pesos:",{MODELS[m][0]:round(w,3) for m,w in spec["weights"].items()})
            improvement = spec.get("test_improvement_vs_all_pct")
            if improvement is not None:
                st.metric("Redução de MAE vs. todas as fontes",f"{improvement:+.1f}%")
            st.write("Treinamento / validação / teste (horas):",spec.get("train_n"),spec.get("validation_n"),spec.get("test_n"))
            if spec.get("best_individual_on_validation"):
                st.write("Melhor individual na validação:",spec["best_individual_on_validation"])
                st.write("Superado no teste:","Sim" if spec.get("beats_validation_best_model_on_test") else "Não")
            if spec.get("validation_candidates"):
                st.bar_chart(pd.Series(spec["validation_candidates"],name="MAE"))
            if spec.get("common_fraction"):
                st.write("Cobertura comum:", {k:f"{100*v:.0f}%" for k,v in spec["common_fraction"].items()})
            if spec.get("probability"):
                ps=spec["probability"]
                st.write(f"Brier: {ps['test_brier']:.3f} | Climatologia: {ps['test_climatology_brier']:.3f} (menor é melhor).")
        else:
            st.info("Amostra comum insuficiente para esta variável e antecedência.")
        with st.expander("Períodos de avaliação"):
            st.json(cal.get("periods",{}))
    else:
        st.warning("Ainda não há calibração local com amostra suficiente.")
    st.divider()
    st.subheader("Seleção de modelos · backtest ampliado")
    research = read_json(DATA/"model_backtest.json")
    research_diag = read_json(DATA/"model_backtest_diagnostics.json")
    if research.get("groups"):
        st.caption("Estudo retrospectivo independente. Inclusões seletivas de UKMO e JMA são provisórias; nenhuma fonte ou peso é alterado automaticamente pelos testes.")
        st.write("**Coleta do estudo:**",localtime(research.get("generated_utc")))
        lead_r = st.selectbox("Antecedência do estudo",[1,3,5,7],format_func=lambda n:f"{n} dia(s)",key="research_lead")
        var_r = st.selectbox("Variável do estudo",list(VARIABLES),format_func=VARIABLES.get,key="research_var")
        g = research["groups"].get(f"{lead_r}:{var_r}",{})
        labels = {m:x[0] for m,x in research.get("models",{}).items()}
        rank = g.get("common_ranking",{})
        if rank.get("n"):
            st.markdown("**Ranking em horas idênticas**")
            ranked = pd.DataFrame.from_dict(rank["scores"],orient="index").rename(index=labels).sort_values("MAE")
            st.dataframe(ranked,use_container_width=True)
            st.caption(f"{rank['n']} horas comuns em {rank['days']} dias; cobertura {rank['coverage']:.0%} das observações do teste. Modelos sem amostra comum não entram neste ranking.")
        else:
            st.info("Amostra comum insuficiente para ranking.")
        st.markdown("**Impacto de adicionar ou retirar uma fonte**")
        rows=[]
        for name,c in g.get("contrasts",{}).items():
            mode = c["primary"]
            test=c["test"][mode]; val=c["validation"][mode]
            if name=="median":
                title="Mediana por família"
            else:
                action,m=name.split(":",1)
                title=("Adicionar " if action=="add" else "Retirar ")+labels.get(m,m)
            ci=test.get("delta_mae_ci95")
            rows.append({"Estratégia":title,"N teste":test["n"],
                         "MAE referência":test["baseline"].get("MAE"),
                         "MAE alternativa":test["candidate"].get("MAE"),
                         "Ganho validação (%)":val.get("improvement_pct"),
                         "Ganho teste (%)":test.get("improvement_pct"),
                         "IC95% diferença MAE":f"{ci[0]:.3f} a {ci[1]:.3f}" if ci else "—",
                         "Resultado":c["signal"]})
        if rows:
            st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
            st.caption("Precipitação: MAE de acumulados em dias locais completos de 24h; demais variáveis: MAE horário. Ganho positivo = erro menor. Cada linha compara referência e alternativa nas mesmas horas, mas as amostras podem diferir entre linhas. Intervalos aproximados por blocos semanais; estudo exploratório, não garantia.")
            if var_r=="precipitation":
                choice=st.selectbox("Eventos de chuva por estratégia",list(g["contrasts"]),format_func=lambda n:rows[list(g["contrasts"]).index(n)]["Estratégia"],key="research_events")
                events=g["contrasts"][choice]["test"]["daily"]
                event_rows=[]
                for key in ("1","10","25","50"):
                    a=events["baseline"].get("events",{}).get(key)
                    b=events["candidate"].get("events",{}).get(key)
                    if a and b:
                        event_rows.append({"Limiar (mm/dia)":int(key),"Eventos reais":a["events"],"Acertos referência":a["hits"],
                                           "Acertos alternativa":b["hits"],"Omissões referência":a["misses"],"Omissões alternativa":b["misses"],
                                           "CSI referência":a["CSI"],"CSI alternativa":b["CSI"]})
                if event_rows:
                    st.dataframe(pd.DataFrame(event_rows),hide_index=True,use_container_width=True)
        with st.expander("Cobertura por fonte e período do teste"):
            cov=pd.DataFrame.from_dict(g.get("coverage",{}),orient="index").rename(index=labels)
            st.dataframe(cov,use_container_width=True)
            st.write("Validação até:",localtime(g.get("validation_end")))
            st.write("Teste:",localtime(g.get("test_start")),"—",localtime(g.get("test_end")))
    else:
        st.info("O estudo de seleção de modelos ainda não tem resultado publicado.")
    if research_diag:
        with st.expander("Diagnóstico do backtest ampliado"):
            st.json(research_diag)
    st.markdown("[Execuções do backtest no GitHub](https://github.com/lredlichs/ajuricaba-weather-pro/actions/workflows/model-backtest.yml)")
    st.divider()
    st.subheader("Validação prospectiva · UKMO e JMA")
    st.caption("Previsões arquivadas antes de cada evento. UKMO e JMA têm uso operacional provisório e seletivo; o estudo mantém o consenso bruto das cinco fontes originais como referência fixa, não a previsão calibrada.")
    live_trial=read_json(DATA/"prospective_status.json")
    forward=read_json(DATA/"prospective_report.json")
    if live_trial:
        m1,m2,m3=st.columns(3)
        m1.metric("Modelos na última coleta",f"{len(live_trial.get('models',[]))}/7")
        m2.metric("Coletas arquivadas",live_trial.get("snapshot_count",0))
        m3.metric("Estado",live_trial.get("state","—"))
        st.caption(f"Última coleta: {localtime(live_trial.get('generated_utc'))}")
        with st.expander("Cobertura e falhas da última coleta experimental"):
            if live_trial.get("coverage"):
                st.dataframe(pd.DataFrame.from_dict(live_trial["coverage"],orient="index").rename(columns=VARIABLES),use_container_width=True)
            st.json(live_trial.get("errors",{}))
    else:
        st.info("Aguardando o primeiro arquivo de previsão experimental.")
    if forward.get("groups"):
        st.write("**Última observação disponível para avaliação:**",localtime(forward["observation_last"]) if forward.get("observation_last") else "Ainda indisponível")
        st.caption(f"Relatório: {localtime(forward.get('generated_utc'))} · {forward.get('snapshot_count',0)} coletas avaliadas.")
        selected_var=st.selectbox("Variável prospectiva",list(VARIABLES),format_func=VARIABLES.get,key="forward_var")
        rows=[]
        for g in forward["groups"]:
            if g["variable"]!=selected_var:
                continue
            m=g["metrics"]
            ci=m.get("delta_mae_ci95")
            rows.append({"Estratégia":g["label"],"Prazo (dias)":g["lead_days"],
                         "Amostra comum":g["matched"],"Elegíveis":g["eligible"],
                         "MAE base":m["baseline"].get("MAE"),"MAE alternativa":m["candidate"].get("MAE"),
                         "Ganho (%)":m.get("improvement_pct"),
                         "IC95% ΔMAE":f"{ci[0]:.3f} a {ci[1]:.3f}" if ci else "—",
                         "Resultado":g["signal"]})
        if rows:
            st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
        if selected_var=="precipitation":
            st.caption("Acumulados de dias locais completos, calculados com uma única coleta por dia e antecedência. Prazo contado até o fim do dia. Não combina rodadas para completar lacunas.")
        else:
            st.caption("Erro horário nas mesmas horas observadas. Prazo aproximado de 1, 3, 5 ou 7 dias desde a coleta, com tolerância de 3 horas.")
        st.caption("Critérios mínimos: 30 dias completos para chuva, ou 500 horas em pelo menos 30 dias para outras variáveis; cobertura comum ≥50%, pelo menos seis blocos semanais para o intervalo de erro. Chuva forte também exige amostra de eventos. Nenhuma alteração automática.")
        if forward.get("observation_issues"):
            with st.expander("Limitações da coleta de observações"):
                st.json(forward["observation_issues"])
    else:
        st.info("Ainda não há relatório prospectivo. É necessário observar os eventos após arquivar as previsões.")
    st.markdown("[Execuções da validação prospectiva](https://github.com/lredlichs/ajuricaba-weather-pro/actions/workflows/prospective.yml)")
    with st.expander("Diagnóstico das fontes"):
        st.json(diag)
        if payload.get("live_errors"):
            st.json(payload["live_errors"])
    st.markdown("[Open-Meteo](https://open-meteo.com/) · [INMET histórico](https://portal.inmet.gov.br/dadoshistoricos) · [Avisos INMET](https://alertas2.inmet.gov.br/) · [Defesa Civil RS](https://www.defesacivil.rs.gov.br/)")


with station_tab:
    st.subheader("Observações reais · Ajuricaba")
    html(station_card(station_payload,now))
    st.caption("INMET B843 · Altitude 416 m · Horário de Brasília · Consulta oficial a cada hora, quando disponível.")
    if station_payload.get("last_observed_utc"):
        station_last=pd.Timestamp(station_payload["last_observed_utc"])
        d=st.selectbox("Período de observações",[1,3,7,30],index=2,format_func=lambda n:f"Últimos {n} dia(s) do histórico",key="station_days")
        observed=read_observations(station_last-pd.Timedelta(days=d),station_last)
        observed.index=observed.index.tz_convert(TZ)
        if not observed.empty:
            variable=st.selectbox("Variável observada",list(VARIABLES),format_func=VARIABLES.get,key="station_variable")
            values=observed[variable].dropna()
            if len(values):
                st.write("Período observado:",f"{observed.index.min():%d/%m/%Y %Hh} a {observed.index.max():%d/%m/%Y %Hh}")
                if variable=="precipitation":
                    st.bar_chart(values.rename(VARIABLES[variable]),color="#65D7F6")
                    st.caption("Cada barra representa a chuva da hora encerrada no horário indicado. Ausência de leitura não significa zero.")
                else:
                    st.line_chart(observed[variable].rename(VARIABLES[variable]),color={"temperature_2m":"#FFD27D","relative_humidity_2m":"#91E0CB","wind_speed_10m":"#C4B9FF","wind_gusts_10m":"#FFAC91"}.get(variable,"#65D7F6"))
                st.dataframe(observed.rename(columns=VARIABLES).sort_index(ascending=False),use_container_width=True)
            else:
                st.info("Nenhuma leitura válida para esta variável no período.")
    else:
        st.info("Ainda não há observações oficiais disponíveis no arquivo local.")
    st.write("**Estado da API oficial:**",station_payload.get("api_status","Primeira consulta pendente"))
    with st.expander("Última leitura por sensor e diagnóstico"):
        records=[]
        for v,item in station_payload.get("latest_per_variable",{}).items():
            if item:
                records.append({"Variável":VARIABLES.get(v,v),"Valor":item["value"],"Medição":localtime(item["time"])})
        if records:
            st.dataframe(pd.DataFrame(records),hide_index=True,use_container_width=True)
        st.json({"issues":station_payload.get("issues",[]),"sources":station_payload.get("sources_this_check",[]),
                 "last_zip_success":station_payload.get("last_zip_success_utc")})
    st.caption("Medições atrasadas são exibidas apenas como histórico. Nenhum dado de outro município, previsão ou reanálise é apresentado como observação B843.")
    st.markdown("[Consultar estação oficial INMET](https://tempo.inmet.gov.br/TabelaEstacoes/B843)")

    st.divider()
    st.subheader("Linha 26 · leitura autorizada WeatherLink")
    st.caption("Observações externas da Linha 26, independentes da B843 e dos sete modelos. A API WeatherLink requer permissão expressa para esta estação.")
    st.write("**Situação da consulta:**", line26.get("state", "Indisponível"))
    if local_temp is not None:
        st.metric("Temperatura externa medida", fmt(local_temp, " °C", 1))
        st.caption("Horário da temperatura: " + localtime(local_temp_time) + " · Fonte: WeatherLink v2")
    else:
        st.info("Temperatura externa local não disponível. O painel nunca troca uma medição ausente pela previsão dos modelos.")

    rain_available = any(line26.get(field) is not None for field in
                         ("rain_today_mm", "rain_rate_mm_h", "rain_15m_mm", "rain_60m_mm"))
    if line26.get("state") == "Recente" and rain_available:
        if line26.get("observed_utc"):
            st.caption("Horário das observações de chuva: " + localtime(line26["observed_utc"]))
        rain_cols = st.columns(2)
        rain_cols[0].metric("Acumulado diário informado", fmt(line26.get("rain_today_mm"), " mm", 2))
        rain_cols[1].metric("Intensidade informada", fmt(line26.get("rain_rate_mm_h"), " mm/h", 2))
        rain_cols = st.columns(2)
        rain_cols[0].metric("Últimos 15 minutos", fmt(line26.get("rain_15m_mm"), " mm", 2))
        rain_cols[1].metric("Últimos 60 minutos", fmt(line26.get("rain_60m_mm"), " mm", 2))
        st.caption("Acumulado diário não exibido se pertence a outro dia local. Valores dependem da configuração do sensor.")
    else:
        st.caption("Sem observação recente de chuva nesta conexão; campo indisponível não significa 0 mm.")
    if line26_api_key and line26_api_secret:
        with st.expander("Identificação dos sensores e origem dos campos"):
            st.json({"rain_sensor_lsid": line26.get("sensor_lsid"),
                     "temperature_sensor_lsid": line26.get("temperature_sensor_lsid"),
                     "temperature_source_field": line26.get("temperature_source_field"),
                     "source_fields": line26.get("source_fields", {})})
    else:
        st.caption("Para ativar o acesso, o responsável deve configurar [weatherlink] api_key e api_secret nos Secrets do Streamlit. Nunca incluir chaves no GitHub.")
    st.divider()
    st.subheader("Defesa Civil RS · chuva observada nas proximidades")
    st.caption("Estações públicas em raio de 90 km, ordenadas pela distância até Ajuricaba. Cada leitura mantém seu município de origem. Não substitui a medição local.")
    @st.cache_data(ttl=300, show_spinner=False)
    def _defesa_rs_cached():
        return get_nearby()
    if st.toggle("Consultar estações públicas da Defesa Civil", key="defesa_rs_enabled"):
        defesa = _defesa_rs_cached()
        st.write("**Consulta:**", defesa.get("state", "Indisponível"))
        nearby = defesa.get("stations", [])
        if nearby:
            rows = [{"Estação": item.get("name"), "Distância (km)": item.get("distance_km"),
                     "Situação": item.get("state"), "Observação": item.get("observed_local") or "—",
                     "5 min (mm)": item.get("rain_5m_mm"), "1 h (mm)": item.get("rain_1h_mm"),
                     "3 h (mm)": item.get("rain_3h_mm"), "24 h (mm)": item.get("rain_24h_mm")}
                    for item in nearby]
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
            st.caption("Acumulados só são exibidos quando a leitura é recente e homologada. Ausência de leitura NÃO significa 0 mm. Horários conforme informados pela rede.")
        else:
            st.info("Nenhuma estação próxima disponível na resposta da API. Isso não significa ausência de chuva.")
    else:
        st.caption("Consulta externa opcional para reduzir requisições. Atualização de cache a cada 5 minutos.")
    st.markdown("[Rede Hidrometeorológica da Defesa Civil RS](https://redehidrometeorologica.defesacivil.rs.gov.br/) · [Documentação da API](https://sistemas.defesacivil.rs.gov.br/api-redehidrometeorologica)")
    st.divider()
    st.subheader("Rede observacional próxima · Ajuricaba e Ijuí")
    st.caption("Fontes adicionais para conferência independente. Estes links NÃO substituem a observação B843, não integram o consenso dos modelos e não são leituras automáticas deste aplicativo.")
    nearby_sources = [
        {"Local": "Ajuricaba · Linha 26", "Estação": "SIMAGRORS064-FETAG",
         "Rede": "WeatherLink / Estações RS", "Identificador": "2fd50acd-d02b-4b69-9214-0fa4de00f703",
         "Estado no aplicativo": "Consulta externa; horário e leitura devem ser conferidos"},
        {"Local": "Ijuí · Pé de Oliva, Floresta", "Estação": "Pé de Oliva",
         "Rede": "Weather Underground / Estações RS", "Identificador": "IIJU3",
         "Estado no aplicativo": "Consulta externa; horário e leitura devem ser conferidos"},
        {"Local": "Ijuí · Arroio Leão", "Estação": "Arroio Leão",
         "Rede": "Weather Underground / Estações RS", "Identificador": "IIJU7",
         "Estado no aplicativo": "Consulta externa; horário e leitura devem ser conferidos"},
        {"Local": "Ijuí · pluviômetros", "Estação": "Rede Cemaden",
         "Rede": "Cemaden / Mapa Interativo", "Identificador": "Consultar equipamentos no mapa",
         "Estado no aplicativo": "Dados brutos; atualização e localização dependem de conferência"},
    ]
    st.dataframe(pd.DataFrame(nearby_sources),hide_index=True,use_container_width=True)
    st.markdown("[Estações RS — observações particulares](https://www.estacoesrs.com/estacoes) · [Cemaden — mapa e pluviômetros](https://mapainterativo.cemaden.gov.br/)")
    st.info("Para validar chuva local: confira a data/hora da leitura, acumulação diária em mm, proximidade real da estação e continuidade das medições. Uma estação em Ijuí pode registrar chuva enquanto Ajuricaba permanece seca.")



