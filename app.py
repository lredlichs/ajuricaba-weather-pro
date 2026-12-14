from pathlib import Path
import numpy as np
from html import escape
import pandas as pd
import streamlit as st
from engine import VARIABLES, TZ, LAT, LON, ELEV
from operational import MODELS, BASE_MODELS, POLICY_VERSION, collect_operational_models, forecast, specialist_usage
from rain_model_display import RAIN_MODELS, hourly_model_rain, complete_totals, high_outlier
from collect import read_json, frame_payload
from sky import collect_sky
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
from forecast_attention import evaluate_attention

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
/* Three separate precipitation values per day, without a rain consensus. */
.wx-week.wx-compact-week .wx-week-row{min-height:178px;justify-content:flex-start;gap:7px;padding:11px 5px}
.wx-rain-models{display:flex;flex-direction:column;width:100%;min-width:0;gap:3px}
.wx-rain-model-line{display:flex;align-items:baseline;justify-content:space-between;gap:3px 6px;padding:3px 5px;border-radius:5px;font-variant-numeric:tabular-nums}
.wx-rain-model-name{font-size:.67rem;font-weight:750}
.wx-rain-model-line b{font-size:.83rem;white-space:nowrap}
.wx-rain-model-line b small{font-size:.65rem;font-weight:500}
.wx-model-icon{background:rgba(77,181,224,.13);color:#a6e6ff}
.wx-model-gfs{background:rgba(253,204,131,.12);color:#ffe0a0}
.wx-model-jma{background:rgba(147,231,196,.12);color:#9feacf}
.wx-rain-divergence{font-size:.61rem;color:#ffd18d;text-align:center;font-weight:750;line-height:1.2}
.wx-rain-day-total-models{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:10px 0}
.wx-rain-day-total-models .wx-rain-model-line{flex-direction:column;padding:9px}
.wx-rain-day-total-models .wx-rain-model-line b{font-size:1.14rem}
.wx-rain-day-period .wx-rain-model-line{padding:2px 3px}
.wx-detail-wrap{max-width:100%;overflow-x:auto}
.wx-detail{min-width:680px}
@media(max-width:960px){
  .wx-week.wx-compact-week .wx-week-row{
    min-height:100px;display:grid;grid-template-columns:minmax(77px,.95fr) 32px 69px minmax(120px,1.28fr);
    grid-template-areas:"day icon temp rain";
    gap:6px;padding:8px 10px;align-items:center;justify-content:stretch}
  .wx-week.wx-compact-week .wx-compact-icon{grid-area:icon}
  .wx-week.wx-compact-week .wx-rain-models{grid-area:rain}
  .wx-week.wx-compact-week .wx-week-row .wx-daycell{flex:auto;align-items:flex-start}
  .wx-week.wx-compact-week .wx-week-temp{flex:auto}
  .wx-week.wx-compact-week .wx-compact-icon{flex:auto}
  .wx-rain-model-line{padding:2px 5px}
  .wx-rain-day-periods{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:480px){
  .wx-week.wx-compact-week .wx-week-row{
    grid-template-columns:minmax(62px,.75fr) 27px 61px minmax(110px,1.4fr);
    gap:4px;padding:7px 7px}
  .wx-week.wx-compact-week .wx-daycell{font-size:.77rem}
  .wx-week.wx-compact-week .wx-week-temp{font-size:.76rem}
  .wx-rain-model-name{font-size:.61rem}
  .wx-rain-model-line b{font-size:.76rem}
  .wx-rain-day-total-models .wx-rain-model-line b{font-size:1rem}
}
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
if not usable(payload) or payload.get("policy_version") != POLICY_VERSION:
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


# Rain conditions in the compact hero must not silently use the model mean.
first_rain_models = hourly_model_rain(matrix["precipitation"], start, 1)
first_rain_values = first_rain_models.iloc[0].dropna() if not first_rain_models.empty else pd.Series(dtype=float)
rain_indicator = float(first_rain_values.max()) if not first_rain_values.empty else np.nan
cloud_now,day_now = sky_interval(start,1)
kind,label = sky_kind(rain_indicator,rain_indicator,cloud_now,day_now)
icon = symbol(kind,label)
active_count = len(set(payload.get("models", [])).intersection(MODELS))
source_html = (f'<span class="wx-count {"wx-sources-ok" if active_count == 3 and age <= 8 else "wx-sources-partial"}">'
               f'{active_count}/3 modelos: ICON · GFS · JMA</span>')
range_html = ""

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
# Streamlit Cloud may retain the pre-migration local_weather_display module in
# memory after deploying app.py. Pass a neutral third argument so both the old
# required-inmet signature and the current optional-inmet signature are safe.
# Filter strictly to Linha 26 even if the cached older module returns B843.
local_sources = [
    item for item in local_observations(line26, line26_public, {}, now=now)
    if isinstance(item, dict) and item.get("code") == "SIMAGRORS064"
]
# Observations and forecasts are deliberately separate in the main header.
station = local_sources[0] if local_sources else {}

def station_card(name, timestamp, source, state, temp, rain, humidity, extra=""):
    return (
        f'<div style="min-width:0;padding:14px;border:1px solid #527089;border-radius:12px;background:#1c354b">'
        f'<div style="color:#91D9E9;font-weight:700">{escape(name)}</div>'
        f'<div style="font-size:.78rem;opacity:.85">{escape(localtime(timestamp))}</div>'
        f'<div style="font-size:clamp(1.8rem,4vw,2.7rem);font-weight:750;color:#7DD3FC;margin:8px 0">{fmt(temp,"°C",1)}</div>'
        f'<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px">'
        f'<div><small>Chuva acumulada hoje</small><div style="color:#7DD3FC;font-size:1.2rem;font-weight:700">{fmt(rain," mm",1)}</div></div>'
        f'<div><small>Umidade real</small><div style="color:#6EE7B7;font-size:1.2rem;font-weight:700">{fmt(humidity,"%",0)}</div></div></div>'
        f'{extra}<div style="font-size:.75rem;opacity:.85;margin-top:8px">{escape(source)} · {escape(state)}</div></div>'
    )

station_cards = station_card(
    "Linha 26 · SIMAGRORS064", station.get("timestamp"),
    station.get("source", "Estação indisponível"), station.get("state", "Sem leitura"),
    station.get("temperature_c"), station.get("rain_today_mm"), station.get("humidity_pct")
) + (
    '<div style="min-width:0;padding:14px;border:1px solid #527089;border-radius:12px;background:#1c354b">'
    '<div style="color:#91D9E9;font-weight:700">INMET · B843</div>'
    '<div style="font-size:.78rem;opacity:.85">Ajuricaba / RS</div>'
    '<div style="font-size:1.35rem;font-weight:700;color:#7DD3FC;margin:16px 0 10px">Integração em desenvolvimento</div>'
    '<div style="font-size:.88rem;opacity:.9">Aguardando autorização de acesso à API oficial do INMET.</div>'
    '<div style="font-size:.78rem;opacity:.85;margin-top:10px">Coleta automática suspensa.</div>'
    '<div style="margin-top:12px"><a href="https://tempo.inmet.gov.br/TabelaEstacoes/B843" target="_blank" rel="noopener noreferrer" style="color:#91D9E9">Consultar dados no portal oficial do INMET</a></div></div>'
)

today_end = now.tz_convert(TZ).normalize() + pd.Timedelta(days=1)
# Precipitation timestamps mark the end of an hour. Exclude the current
# partially elapsed hour, which would overlap the observed accumulation.
future_start = now.ceil("h").tz_convert(TZ)
future_hours = max(0, int((today_end - future_start) / H))
future_totals = (complete_totals(matrix["precipitation"], future_start, future_hours)
                 if future_hours else {m: None for m, _ in RAIN_MODELS})
future_cells = "".join(
    f'<div><small style="color:{color};font-weight:700">{name}</small>'
    f'<div style="font-size:1.2rem;font-weight:700;margin-top:6px">'
    f'{fmt(future_totals.get(model), " mm", 1)}</div></div>'
    for (model, name), color in zip(RAIN_MODELS, ("#7DD3FC", "#F6C76B", "#6EE7B7"))
)
html(f'<section class="wx-shell" style="background:#142c40;color:#e8eef5">'
     f'<div class="wx-head"><div><div class="wx-city">Ajuricaba / RS</div>'
     f'<div style="color:#91D9E9;margin-top:10px">Condições reais · estações locais</div></div></div>'
     f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr));gap:12px;margin-top:12px">{station_cards}</div>'
     f'<div style="border-top:1px solid #ffffff24;margin:16px 0 12px"></div>'
     f'<div style="font-weight:700;margin-bottom:12px">Chuva prevista para o restante do dia</div>'
     f'<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px">{future_cells}</div>'
     f'<div style="font-size:.8rem;opacity:.8;margin-top:12px">Previsões coletadas {localtime(generated)} · {source_html}</div>'
     f'<div style="font-size:.75rem;opacity:.8">Horas completas futuras: {future_start:%Hh}–24h · — indisponível</div></section>')

PERIODS = ["Madrugada","Manhã","Tarde","Noite"]
SHORT_DAYS = ["Segunda","Terça","Quarta","Quinta","Sexta","Sábado","Domingo"]
days = [start.normalize()+pd.Timedelta(days=i) for i in range(7)]


def day_name(day):
    local_today = now.tz_convert(TZ).normalize()
    return "Hoje*" if day == local_today else ("Amanhã" if day == local_today+pd.Timedelta(days=1) else SHORT_DAYS[day.weekday()])



def rain_totals(first, hours):
    """Only complete per-model periods; no synthetic 3-model rain average."""
    return complete_totals(matrix["precipitation"], first, hours)


def individual_rain_cells(totals, unit="mm"):
    return "".join(
        f'<div class="wx-rain-model-line wx-model-{name.lower()}">'
        f'<span class="wx-rain-model-name">{name}</span>'
        f'<b>{fmt(totals[model], "", 1) if totals[model] is not None else "—"}'
        f'<small> {unit}</small></b></div>'
        for model, name in RAIN_MODELS
    )


def daily_table():
    """Seven-day view: three distinct rain accumulations, never their average."""
    rows = []
    for day in days:
        first = max(day, start)
        last = day + pd.Timedelta(days=1)
        hours = max(0, int((last-first)/H))
        temperatures = interval(T, first, hours)
        totals = rain_totals(first, hours)
        valid = [x for x in totals.values() if x is not None]
        maximum = max(valid) if valid else np.nan
        rain_values = hourly_model_rain(matrix["precipitation"], first, hours)
        largest_hour = (float(rain_values.max(axis=1).max())
                        if rain_values.notna().any().any() else np.nan)
        clouds, sunlight = sky_interval(first, hours)
        sky_type, sky_description = sky_kind(maximum, largest_hour, clouds, sunlight)
        icon_html = symbol(sky_type, sky_description)
        low = fmt(stat(temperatures, "min"), "°")
        high = fmt(stat(temperatures, "max"), "°")
        title = day_name(day)
        today_class = " wx-today" if day == now.tz_convert(TZ).normalize() else ""
        outlier = high_outlier(totals)
        note = ('<div class="wx-rain-divergence" title="Modelo com volume muito superior aos outros; '
                'a previsão permanece visível e não foi excluída">⚠ Divergência</div>'
                if outlier else "")
        cells = individual_rain_cells(totals)
        accessible = "; ".join(
            f'{name}: {fmt(totals[model], " mm", 1) if totals[model] is not None else "indisponível"}'
            for model, name in RAIN_MODELS)
        rows.append(
            f'<div class="wx-week-row{today_class}" role="group">'
            f'<div class="wx-daycell">{escape(title)}<small>{day:%d/%m}</small></div>'
            f'<div class="wx-compact-icon" aria-hidden="true">{icon_html}</div>'
            f'<div class="wx-week-temp"><span class="wx-low">{low}</span>'
            f'<span class="wx-sep">/</span><span class="wx-high">{high}</span></div>'
            f'<div class="wx-rain-models" aria-label="Chuva prevista por modelo">{cells}{note}</div>'
            f'<a class="wx-week-row-click" href="?dia={day:%Y-%m-%d}" target="_self" '
            f'aria-label="{escape(title)} {day:%d/%m}; {escape(accessible)}; abrir detalhes por hora" '
            f'title="Abrir previsão por hora de {day:%d/%m}"></a></div>'
        )
    return ('<div class="wx-week wx-compact-week" role="group" '
            'aria-label="Previsão dos próximos sete dias; chuva separada por ICON GFS JMA">'
            + ''.join(rows) + '</div>')


def rain_day_detail(day):
    """Daily and 6h period totals of each source; missing stays unavailable."""
    first = max(day, start)
    stop = day + pd.Timedelta(days=1)
    hours = max(0, int((stop-first)/H))
    totals = rain_totals(first, hours)
    rows = []
    for i, name in enumerate(PERIODS):
        begin = max(first, day + pd.Timedelta(hours=6*i))
        end = day + pd.Timedelta(hours=6*(i+1))
        count = max(0, int((end-begin)/H))
        parts = rain_totals(begin, count) if count else {m: None for m, _ in RAIN_MODELS}
        rows.append(
            f'<div class="wx-rain-day-period"><small>{name} · {6*i:02d}–{6*(i+1):02d}h</small>'
            f'{individual_rain_cells(parts)}</div>')
    note = ("Hoje: somente horas futuras" if day == now.tz_convert(TZ).normalize()
            else "Dia completo (00h–24h)")
    return (
        '<div class="wx-rain-day-overview"><div class="wx-rain-day-head">'
        f'<strong>💧 Chuva por modelo · {escape(day_name(day).replace("*", ""))} '
        f'{day:%d/%m}</strong></div>'
        f'<div class="wx-rain-day-total-models">{individual_rain_cells(totals)}</div>'
        f'<div class="wx-rain-day-sub">{note} · previsão, não medição local. '
        '— significa ausência de dados, nunca 0 mm.</div>'
        f'<div class="wx-rain-day-periods">{"".join(rows)}</div></div>')


def detailed_day(day):
    """Hourly precipitation columns are exclusively ICON, GFS and JMA."""
    first = max(day, start)
    hours = int((day+pd.Timedelta(days=1)-first)/H)
    t = interval(T,first,hours)
    rain = hourly_model_rain(matrix["precipitation"], first, hours)
    wind = interval(W,first,hours)
    gust = interval(G,first,hours)
    rows = []
    for i, ts in enumerate(t.index):
        precip = rain.iloc[i]
        known = precip.dropna()
        rain_marker = float(known.max()) if len(known) else np.nan
        cloud, light = sky_interval(ts, 1)
        kind, desc = sky_kind(rain_marker, rain_marker, cloud, light)
        rain_cells = "".join(
            f'<td class="{rain_class(precip[model], period=True)}">'
            f'{fmt(precip[model], "", 1)}</td>'
            for model, _ in RAIN_MODELS)
        rows.append(
            f'<tr><td>{ts:%Hh}</td><td>{symbol(kind,desc)}</td>'
            f'<td class="{temperature_class(t.iloc[i])}">{fmt(t.iloc[i],"°")}</td>'
            f'{rain_cells}<td class="wx-wind">{fmt(wind.iloc[i])}</td>'
            f'<td class="{"wx-rain-heavy" if pd.notna(gust.iloc[i]) and gust.iloc[i]>=60 else "wx-wind"}">'
            f'{fmt(gust.iloc[i])}</td></tr>')
    return ('<div class="wx-detail-wrap"><table class="wx-detail" '
            'aria-label="Previsão de chuva por hora separada por modelo"><thead><tr>'
            '<th>Hora</th><th>Tempo</th><th>Temp.</th>'
            '<th>ICON (mm)</th><th>GFS (mm)</th><th>JMA (mm)</th>'
            '<th>Vento (km/h)</th><th>Rajada (km/h)</th></tr></thead>'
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
    st.caption("Chuva prevista por ICON, GFS e JMA separadamente, sem média; não é medição local.")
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

overview, analysis = st.tabs(["Previsão", "Chuvas e acerto diário"])

with overview:
    html('<div class="wx-compact-heading"><strong>Próximos 7 dias</strong>'
         '<span>ICON · GFS · JMA em mm · toque no dia para ver cada hora</span></div>')
    html(daily_table())
    st.caption("Chuva de ICON, GFS e JMA exibida separadamente, sem média. "
               "Hoje: só horas futuras; toque em um dia para detalhes por hora.")
    requested_day = st.query_params.get("dia", "")
    selected_day = next((d for d in days if d.strftime("%Y-%m-%d") == requested_day), None)
    if selected_day is not None:
        show_hourly_dialog(selected_day)

    st.markdown("**Ranking de acerto da chuva · desde 13/12/2026**")
    rank_audit = read_json(DATA / "rain_daily_backtest.json")
    rank_models = ("ICON", "GFS", "JMA")
    rank_scores = rank_audit.get("scores", {})
    rank_n = int(rank_audit.get("common_days", 0)) if (
        rank_audit.get("start_local") == "2026-12-13"
        and rank_audit.get("observation_status", {}).get("station") == "SIMAGRORS064-FETAG-LINHA 26"
    ) else 0
    if rank_n and all(rank_scores.get(m, {}).get("daily_mae_mm") is not None for m in rank_models):
        rank_rows = pd.DataFrame([
            {"Modelo": m, "Erro médio (mm/dia)": rank_scores[m]["daily_mae_mm"],
             "Dias com menor erro": rank_scores[m]["winning_days"]}
            for m in rank_models
        ]).sort_values(["Erro médio (mm/dia)", "Modelo"])
        rank_rows.insert(0, "Posição", rank_rows["Erro médio (mm/dia)"].rank(method="min").astype(int))
        st.dataframe(rank_rows, hide_index=True, use_container_width=True)
        st.caption(f"{rank_n} dias comparáveis · menor erro é melhor · previsão 24h por hora válida.")
        if rank_n < 30:
            st.caption("Ranking preliminar: menos de 30 dias comparáveis.")
    else:
        st.caption("ICON · GFS · JMA — aguardando dias completos da Linha 26; sem classificação.")



with analysis:
    st.subheader("Controle de chuvas · Ajuricaba")
    rain_sources = (
        ("Linha 26", "SIMAGRORS064", "line26_simagro_rain.json", "#7DD3FC", "SIMAGRO-RS"),
        ("INMET B843", "B843", "b843_manual_rain.json", "#F6C76B", "INMET"),
    )
    local_date = now.tz_convert(TZ).date().isoformat()
    rainfall_records = {}
    rain_archives = {}
    for name, code, filename, color, origin in rain_sources:
        archive = read_json(DATA / filename)
        rain_archives[code] = archive if archive.get("station_code") == code else {}
        records = {}
        if archive.get("station_code") == code:
            for entry in archive.get("days", []):
                if not isinstance(entry, dict):
                    continue
                try:
                    stamp = pd.Timestamp(entry["date"])
                    amount = float(entry["mm"])
                    if pd.isna(stamp) or not np.isfinite(amount) or not 0 <= amount <= 1000:
                        continue
                    key = stamp.date().isoformat()
                    if key > local_date:
                        continue
                    partial = entry.get("partial") is True
                    hours = entry.get("valid_hours")
                    if code == "B843":
                        status = (f"{hours}/24 h" if isinstance(hours, int) else "Cobertura desconhecida")
                        partial = hours != 24
                    else:
                        count = entry.get("prec_data_count")
                        if type(count) is int:
                            status = f"{count}/96 amostras" + (" · parcial" if partial else "")
                        else:
                            status = "Parcial na exportação" if partial else "Total publicado; cobertura não confirmada"
                    records[key] = {"mm": amount, "partial": partial, "status": status}
                except (KeyError, ValueError, TypeError, OverflowError):
                    continue
        rainfall_records[name] = records

    months = sorted({local_date[:7]} | {key[:7] for records in rainfall_records.values()
                                        for key in records}, reverse=True)
    if len(months) > 1:
        selected_month = st.selectbox("Mês de referência", months,
                                      format_func=lambda value: pd.Timestamp(value + "-01").strftime("%m/%Y"),
                                      key="line26_rain_month")
    else:
        selected_month = months[0]
        st.markdown("**Mês de referência: " + pd.Timestamp(selected_month + "-01").strftime("%m/%Y") + "**")
    month_start = pd.Timestamp(selected_month + "-01")
    month_end = min(month_start + pd.offsets.MonthEnd(0), pd.Timestamp(local_date))
    expected = list(pd.date_range(month_start, month_end, freq="D"))
    keys = [stamp.date().isoformat() for stamp in expected]

    cards = []
    for name, code, filename, color, origin in rain_sources:
        records = rainfall_records[name]
        month = [records[key] for key in keys if key in records]
        year = [row for key, row in records.items() if key.startswith(selected_month[:4])]
        total_mm = sum(row["mm"] for row in month) if month else None
        maximum = max((row["mm"] for row in month), default=None)
        rainy = str(sum(row["mm"] > 0 for row in month)) if month else "—"
        annual = sum(row["mm"] for row in year) if year else None
        coverage = f"{len(month)}/{len(keys)} datas com registro"
        if code == "SIMAGRORS064":
            source_archive = rain_archives[code]
            last_success = source_archive.get("last_success_utc")
            source_note = ("API SIMAGRO · última consulta válida: " + localtime(last_success)
                           if last_success else "Histórico importado · coleta API programada; ainda sem consulta validada")
            source_note += " · " + str(source_archive.get("collection_status", "Sem diagnóstico"))
        else:
            source_note = "CSV manual · coleta automática suspensa"
        cards.append(
            f'<div style="min-width:0;border:1px solid #527089;border-radius:12px;padding:14px;background:#1c354b">'
            f'<div style="font-size:1.05rem;color:{color};font-weight:700">{name}</div>'
            f'<div style="font-size:.76rem;opacity:.85">{origin} · {code}</div>'
            f'<div style="font-size:.78rem;margin-top:12px">Acumulado do mês (registros)</div>'
            f'<div style="font-size:clamp(1.7rem,4vw,2.45rem);font-weight:750;color:{color}">{fmt(total_mm, " mm", 1)}</div>'
            f'<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:10px">'
            f'<div><small>Dias com chuva</small><div style="font-weight:700">{rainy}</div></div>'
            f'<div><small>Maior registro diário</small><div style="font-weight:700">{fmt(maximum, " mm", 1)}</div></div>'
            f'<div><small>Soma dos registros no ano</small><div style="font-weight:700">{fmt(annual, " mm", 1)}</div></div>'
            f'<div><small>Cobertura por data</small><div style="font-weight:700">{coverage}</div></div></div>'
            f'<div style="font-size:.72rem;opacity:.85;margin-top:10px">{escape(source_note)}</div></div>'
        )
    html('<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,270px),1fr));gap:12px;color:#e8eef5">'
         + "".join(cards) + '</div>')

    chart_rows = []
    table_rows = []
    download_rows = []
    for stamp, key in zip(expected, keys):
        display = stamp.strftime("%d/%m")
        table_row = {"Data": stamp.strftime("%d/%m/%Y")}
        export_row = {"Data": key}
        for name, code, filename, color, origin in rain_sources:
            row = rainfall_records[name].get(key)
            value = row["mm"] if row else None
            status = row["status"] if row else "Sem registro"
            table_row[name + " (mm)"] = (fmt(value, dec=1) + ("*" if row["partial"] else "")) if row else "—"
            table_row["Cobertura " + name] = status
            export_row[name + " (mm)"] = value
            export_row["Cobertura " + name] = status
            if row is not None:
                chart_rows.append({"Data": display, "Estacao": name, "mm": value,
                                   "Cobertura": status, "Parcial": row["partial"]})
        table_rows.append(table_row)
        download_rows.append(export_row)

    if chart_rows:
        st.vega_lite_chart(pd.DataFrame(chart_rows), {
            "height": 210,
            "mark": {"type": "bar", "cornerRadiusTopLeft": 2, "cornerRadiusTopRight": 2},
            "encoding": {
                "x": {"field": "Data", "type": "ordinal",
                      "sort": [stamp.strftime("%d/%m") for stamp in expected],
                      "axis": {"title": None, "labelAngle": 0, "labelOverlap": "greedy"}},
                "xOffset": {"field": "Estacao", "sort": ["Linha 26", "INMET B843"]},
                "y": {"field": "mm", "type": "quantitative", "axis": {"title": "Chuva (mm)"}},
                "color": {"field": "Estacao", "type": "nominal",
                          "scale": {"domain": ["Linha 26", "INMET B843"],
                                    "range": ["#7DD3FC", "#F6C76B"]},
                          "legend": {"title": None, "orient": "top"}},
                "opacity": {"condition": {"test": "datum.Parcial", "value": 0.55}, "value": 1},
                "tooltip": [{"field": "Data"}, {"field": "Estacao", "title": "Estação"},
                            {"field": "mm", "title": "Chuva (mm)", "type": "quantitative", "format": ".1f"},
                            {"field": "Cobertura"}],
            },
        }, use_container_width=True)
    else:
        st.info("Não há registros importados neste mês.")
    st.markdown("**Chuva registrada por dia**")
    if table_rows:
        view = pd.DataFrame(table_rows)[["Data", "Linha 26 (mm)", "INMET B843 (mm)",
                                        "Cobertura Linha 26", "Cobertura INMET B843"]]
        st.dataframe(view.iloc[::-1].reset_index(drop=True), hide_index=True, use_container_width=True,
                     height=min(520, 38 + 35 * len(view)))
        st.download_button("Baixar histórico das duas estações (CSV)",
                           data=pd.DataFrame(download_rows).to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"chuvas_ajuricaba_{selected_month}.csv",
                           mime="text/csv", key="line26_rain_csv")
    st.caption("* Registro parcial. — Sem dado. Totais somam apenas registros disponíveis. "
               "B843: dia local (00h–24h), com número de horas válidas. "
               "Linha 26: API SIMAGRO com coleta programada por hora; 96 amostras é uma referência observada, "
               "não uma confirmação do fechamento diário local. Os registros importados ou coletados nessa API "
               "ainda não entram no ranking. INMET: importação manual, coleta automática suspensa.")
    st.divider()

    st.subheader("Acerto diário da chuva · Ajuricaba")
    st.caption("Desde 13/12/2026 · ICON, GFS e JMA · previsões com antecedência de "
               "24 horas por hora válida, de rodadas sucessivas (Previous Runs). "
               "Dia local: 00h–24h, horário de Brasília. "
               "A comparação exige histórico de chuva completo da Linha 26.")

    line26_history = read_json(DATA / "line26_daily.json")
    if line26_history.get("station_uuid") != "2fd50acd-d02b-4b69-9214-0fa4de00f703":
        line26_history = {}
    yesterday = (now.tz_convert(TZ).date() - pd.Timedelta(days=1)).isoformat()
    recorded = next((day for day in line26_history.get("days", [])
                     if isinstance(day, dict) and day.get("date") == yesterday), None)
    st.markdown("**Chuva de ontem · Linha 26**")
    if recorded:
        st.metric("Acumulado registrado (mm)", f"{recorded['mm']:.1f}")
        if recorded.get("coverage") != "24/24" or recorded.get("verified") is not True:
            st.warning("Registro parcial: captura próxima da meia-noite, mas o total "
                       "das 24 horas não foi confirmado. Não entra no ranking.")
        else:
            st.caption("Total validado com histórico integral da Linha 26.")
        st.caption(f"Dia: {yesterday} · Fonte: {recorded.get('source', '—')} · "
                   f"Cobertura: {recorded.get('coverage', '—')}")
    else:
        st.info(f"Chuva observada em {yesterday}: sem registro diário "
                "da Linha 26. Previsões continuam disponíveis.")

    audit = read_json(DATA / "rain_daily_backtest.json")
    if audit and audit.get("observation_status", {}).get("station") != "SIMAGRORS064-FETAG-LINHA 26":
        # Keep archived model predictions visible while rejecting all B843 observations,
        # winner counts and pre-migration performance scores.
        for old_day in audit.get("days", []):
            old_day.update(observed_mm=None, station=None, source=None,
                           observation_coverage=None, errors_mm={}, best=None,
                           status="Sem medição local completa")
        audit["common_days"] = 0
        audit["observation_days"] = 0
        audit["scores"] = {}
        audit["observation_status"] = {"station": "SIMAGRORS064-FETAG-LINHA 26"}

    # Yesterday's forecast comparison can be INDICATIVE when the public
    # near-midnight reading has not been verified by a complete historic archive.
    yesterday_forecast = next((day for day in audit.get("days", [])
                               if day.get("date") == yesterday), None)
    if recorded and yesterday_forecast:
        model_rain = yesterday_forecast.get("models", {})
        values = {name: model_rain.get(name) for name in ("ICON", "GFS", "JMA")}
        if all(isinstance(value, (int, float)) and pd.notna(value)
               for value in values.values()):
            error_mm = {name: abs(float(value) - float(recorded["mm"]))
                        for name, value in values.items()}
            smallest = min(error_mm.values())
            winners = [name for name, error in error_mm.items()
                       if abs(error - smallest) < 1e-8]
            provisional = recorded.get("coverage") != "24/24" or recorded.get("verified") is not True
            st.dataframe(pd.DataFrame([
                {"Modelo": name, "Previsão (mm)": round(float(values[name]), 1),
                 "Diferença (mm)": round(error_mm[name], 1)}
                for name in ("ICON", "GFS", "JMA")
            ]).sort_values(["Diferença (mm)", "Modelo"]), hide_index=True,
                use_container_width=True)
            st.caption(("Mais próximo (indicativo, não é acerto validado): " if provisional
                        else "Mais próximo ontem: ") +
                       (winners[0] if len(winners) == 1 else "Empate") +
                       ". A comparação indicativa não altera o ranking oficial.")

    if not audit or audit.get("start_local") != "2026-12-13":
        st.info("Coleta histórica ainda não concluída. Nenhum resultado de acerto foi calculado.")
    else:
        results = audit.get("days", [])
        scores = audit.get("scores", {})
        common = int(audit.get("common_days", 0))
        station_days = int(audit.get("observation_days", 0))
        c1, c2, c3 = st.columns(3)
        c1.metric("Dias comparáveis", common)
        c2.metric("Dias com medição completa", station_days)
        c3.metric("Dias na tabela", len(results))
        if audit.get("generated_utc"):
            st.caption(f"Última coleta: {localtime(audit['generated_utc'])}")
        st.caption("Um dia só entra no ranking quando os três modelos e a chuva real "
                   "têm dados completos. Chuva observada ausente nunca vira 0 mm.")
        if common:
            summary = []
            for model in ("ICON", "GFS", "JMA"):
                score = scores.get(model, {})
                summary.append({
                    "Modelo": model,
                    "Erro médio (mm/dia)": score.get("daily_mae_mm"),
                    "Dias com menor erro": score.get("winning_days"),
                    "Acertou chuva ≥ 1 mm": score.get("hits"),
                    "Não previu chuva": score.get("misses"),
                    "Falso alarme": score.get("false_alarms"),
                })
            st.markdown("**Ranking entre dias comparáveis**")
            st.dataframe(pd.DataFrame(summary).sort_values(
                ["Erro médio (mm/dia)", "Modelo"], na_position="last"),
                hide_index=True, use_container_width=True)
        else:
            st.warning("Ainda não existem dias com medição local completa e previsões "
                       "dos três modelos. Sem ranking: não é possível afirmar qual acertou mais.")
            observation_status = audit.get("observation_status", {})
            history_access = observation_status.get("api_status", "")
            if "Não configurado" in history_access:
                st.caption("A Linha 26 está sendo lida pelo portal público, mas o "
                           "histórico completo via WeatherLink ainda não está autorizado. "
                           "As credenciais com acesso Pro/Pro+ são necessárias para "
                           "validar os dias anteriores e liberar o ranking.")
            last_rain = observation_status.get("last_verified_rain_utc")
            if last_rain:
                st.caption("Último registro de chuva verificado da Linha 26: "
                           f"{localtime(last_rain)}.")

        table_rows = []
        for day in results:
            models = day.get("models", {})
            observed = day.get("observed_mm")
            table_rows.append({
                "Data": pd.Timestamp(day.get("date")).strftime("%d/%m/%Y"),
                "Chuva real (mm)": observed,
                "ICON (mm)": models.get("ICON"),
                "GFS (mm)": models.get("GFS"),
                "JMA (mm)": models.get("JMA"),
                "Erro ICON (mm)": day.get("errors_mm", {}).get("ICON"),
                "Erro GFS (mm)": day.get("errors_mm", {}).get("GFS"),
                "Erro JMA (mm)": day.get("errors_mm", {}).get("JMA"),
                "Mais próximo": (day.get("best") or
                                 ("Empate" if day.get("status") == "Comparável"
                                  and day.get("errors_mm") else "—")),
                "Situação": day.get("status", "—"),
                "Estação": day.get("station") or "—",
            })
        st.markdown("**Comparativo dia a dia**")
        if table_rows:
            view = pd.DataFrame(table_rows).iloc[::-1].reset_index(drop=True)
            rain_columns = ["Chuva real (mm)", "ICON (mm)", "GFS (mm)", "JMA (mm)",
                            "Erro ICON (mm)", "Erro GFS (mm)", "Erro JMA (mm)"]
            # Format only this display copy; the archive and scores stay numeric.
            for column_name in rain_columns:
                view[column_name] = view[column_name].map(lambda value: fmt(value, dec=1))
            st.dataframe(view, hide_index=True, use_container_width=True)
        else:
            st.info("Nenhum dia completo processado até o momento.")
        errors = audit.get("retrieval_errors", {})
        if errors:
            with st.expander("Falhas na recuperação de previsões"):
                for model, message in errors.items():
                    st.text(f"{model}: {message}")
        st.caption("Fonte da previsão: Open-Meteo Previous Runs. Observação: somente "
                   "histórico verificado da Linha 26, com dia completo. "
                   "Capturas parciais não entram no ranking. Um traço indica dado ausente. "
                   "Empates não contam como vitória exclusiva. "
                   "As chuvas dos três modelos são mantidas separadas.")
