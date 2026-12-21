from pathlib import Path
import numpy as np
from html import escape
import pandas as pd
import streamlit as st
from engine import VARIABLES, TZ
from operational import MODELS, POLICY_VERSION, collect_operational_models, forecast, specialist_usage
from rain_model_display import RAIN_MODELS, hourly_model_rain, complete_totals, high_outlier
from collect import read_json, frame_payload
from weather_health import age_hours, forecast_checks, core_complete, collection_issues, MAX_COLLECTION_AGE_H, MAX_FORECAST_AGE_H, LABELS
from sky import collect_sky
from ensemble_rain import fetch_ensemble, get_probability
from wrf_rain import WRF, hourly_rain, remaining_rain
from line26_live import get_recent_observation
from line26_public import fetch_public
from local_weather_display import local_observations
from line26_accuracy import load as load_accuracy, ranking as accuracy_ranking, eligible as accuracy_eligible
# Streamlit may reload app.py before refreshing an already-imported line26_live.
# The optional local-temperature adapter must never take down the forecast UI.
try:
    from line26_live import current_temperature
except ImportError:
    def current_temperature(observation, now=None):
        """Compatibility fallback: do not fabricate a station reading."""
        return None, None

st.set_page_config(page_title="Ajuricaba Weather PRO", page_icon="🌦️", layout="wide")
DATA = Path("data")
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
.wx-model-ecmwf{background:rgba(147,231,196,.12);color:#9feacf}
.wx-model-wrf{background:rgba(196,181,253,.12);color:#ddd6fe}
.wx-future-rain-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
@media(max-width:650px){.wx-future-rain-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.wx-rain-divergence{font-size:.61rem;color:#ffd18d;text-align:center;font-weight:750;line-height:1.2}
.wx-rain-day-total-models{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:10px 0}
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

/* Readable weather dashboard: consistent semantic colors and visual hierarchy. */
.wx-shell{background:linear-gradient(145deg,#142b40,#102233)!important;border-color:#36546b!important;padding:16px!important}
.wx-city{font-size:1.65rem!important;letter-spacing:-.025em}
.wx-live-station{box-sizing:border-box;position:relative;border-radius:13px!important;box-shadow:0 4px 16px #07121d30}
.wx-live-station.wx-line26{background:linear-gradient(135deg,#183b43,#172c3e)!important;border-color:#4c998e!important;border-top:3px solid #6ee7b7!important}
.wx-live-title{color:#f1f8ff;font-size:.95rem;font-weight:800;letter-spacing:.02em}
.wx-live-station small{color:#d2e3ef;font-size:.76rem}
.wx-live-station>div:nth-child(3){color:#ffdc91!important;font-variant-numeric:tabular-nums}
.wx-live-station>div:nth-child(4)>div{background:#0b20346b;padding:9px;border-radius:9px;min-width:0}
@media(min-width:720px){
  .wx-live-station.wx-line26{display:grid;grid-template-columns:minmax(0,.8fr) minmax(0,1fr) minmax(0,2.2fr);column-gap:20px;align-items:center}
  .wx-line26 .wx-live-title{grid-column:1;grid-row:1}
  .wx-line26>div:nth-child(2){grid-column:1;grid-row:2}
  .wx-line26>div:nth-child(3){grid-column:2;grid-row:1/span 3;text-align:center}
  .wx-line26>div:nth-child(4){grid-column:3;grid-row:1/span 3}
  .wx-line26>div:nth-child(n+5){grid-column:1}
}
.wx-section-label{font-size:1rem;font-weight:800;margin-bottom:10px;color:#f2f8ff}
.wx-future-cell{padding:10px 12px;border:1px solid currentColor;border-radius:10px;min-width:0}
.wx-future-cell>div{color:inherit;font-variant-numeric:tabular-nums}
.wx-compact-heading{margin:14px 0 9px}
.wx-compact-heading strong{font-size:1.16rem}
.wx-week.wx-compact-week .wx-week-row{border-top:3px solid #7894b0}
.wx-week.wx-compact-week .wx-week-row.wx-day-heavy{border-top-color:#f4b66d}
.wx-week.wx-compact-week .wx-week-row.wx-day-rain{border-top-color:#70c9f5}
.wx-week.wx-compact-week .wx-week-row.wx-day-dry{border-top-color:#79d9b5}
.wx-week.wx-compact-week .wx-week-row.wx-today{outline:2px solid #85e3f8;outline-offset:-2px}
.wx-rain-model-line{padding:5px 6px}
.wx-ens-prob{background:#392c5a;border-radius:7px;line-height:1.35;white-space:normal;text-align:center}
.wx-model-ranking{margin-top:12px;background:#15283c!important}
/* Comparison tab only: model identity, clear sample and responsive tables. */
.wx-compare-summary,.wx-rank-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.wx-compare-summary{grid-template-columns:repeat(3,minmax(0,1fr));margin:6px 0 10px}
.wx-compare-stat,.wx-rank-tile{box-sizing:border-box;min-width:0;background:#172d41;border:1px solid #395772;border-radius:12px;padding:12px 14px;color:#f0f7fe}
.wx-compare-stat>small,.wx-rank-tile small{display:block;color:#c8d8e8;font-size:.77rem;line-height:1.35}
.wx-compare-stat>strong{display:block;font-size:1.38rem;line-height:1.35;color:#b9e9ff;font-variant-numeric:tabular-nums}
.wx-rank-grid{margin:8px 0 5px;background:transparent!important}
.wx-rank-tile{border-top:3px solid var(--model);background:linear-gradient(145deg,#1c364c,#16283a)}
.wx-rank-tile.wx-leading{background:linear-gradient(145deg,#1e3d45,#163343);border-color:#76d5b7}
.wx-rank-topline{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.wx-rank-name{font-weight:750;font-size:1rem;color:var(--model)}
.wx-rank-place{color:#c9d9e9;font-weight:700;font-size:.76rem}
.wx-rank-big{display:block;font-size:clamp(1.35rem,2.6vw,1.9rem);font-weight:800;color:#f1f8ff;line-height:1.25;font-variant-numeric:tabular-nums;margin-top:10px}
.wx-rank-total{border-top:1px solid #ffffff26;margin-top:11px;padding-top:8px;font-size:.76rem;color:#d4e2ed}
.wx-rank-total strong{display:block;font-size:1.03rem;color:#f1f8ff;margin-top:2px}
.wx-compare-note{color:#c3d5e6;font-size:.77rem;line-height:1.4;margin:5px 0}
.wx-compare-scroll{overflow-x:auto;max-width:100%;border:1px solid #38536b;border-radius:10px;background:#142539}
.wx-compare-table{width:100%;min-width:700px;border-collapse:collapse;color:#e9f3fd;font-size:.83rem;line-height:1.4;font-variant-numeric:tabular-nums;margin:0!important}
.wx-compare-table th{background:#233a50;color:#dceafa;text-align:left;font-weight:650;white-space:nowrap}
.wx-compare-table th,.wx-compare-table td{padding:9px 12px;border-bottom:1px solid #ffffff15;border-right:0}
.wx-compare-table tr:last-child td{border-bottom:0}
.wx-compare-table tbody tr:nth-child(even){background:#ffffff04}
.wx-compare-table tbody tr:hover{background:#214059}
.wx-compare-table .wx-actual{color:#e5f8ff;font-weight:750}
.wx-compare-table .wx-best{background:#40bd8520;color:#a1e9c6}
.wx-compare-table .wx-miss{color:#ffb4a4}.wx-compare-table .wx-alarm{color:#ffda92}.wx-compare-table .wx-hit{color:#99e8c3}
.wx-compare-table .wx-model-id{font-weight:750;color:var(--model)}
.wx-compare-table .wx-cell-sub{display:block;font-size:.73rem;font-weight:400;color:#b8c9d9;white-space:nowrap}
.wx-compare-table .wx-cell-sub.wx-hit{color:#a1e9c6}
.wx-compare-table .wx-date-today{background:#64c7e914;box-shadow:inset 3px 0 #7dddf6}
.wx-status-pill{display:inline-block;padding:3px 7px;border-radius:6px;font-size:.73rem;line-height:1.35;white-space:normal;background:#526c8526;color:#d0e1ef}
.wx-status-done{color:#a1e9c6;background:#3aaf7620}.wx-status-today{color:#a4e6ff;background:#4b9ed128}.wx-status-pending{color:#ffda92;background:#af813025}
@media(max-width:850px){.wx-rank-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.wx-compare-stat,.wx-rank-tile{padding:10px}}
@media(max-width:420px){.wx-compare-summary{grid-template-columns:1fr;gap:5px}.wx-compare-stat{display:flex;align-items:center;justify-content:space-between;gap:8px}.wx-compare-stat>strong{font-size:1.1rem}.wx-rank-tile{padding:8px}.wx-rank-name{font-size:.88rem}.wx-compare-table th,.wx-compare-table td{padding:7px 9px}}

.wx-rank-card{min-width:0;padding:9px;border-radius:9px;background:#20364a;border-top:2px solid #7894b0}
.wx-rank-1{border-top-color:#ffd475;background:#3b342b}
.wx-rank-2{border-top-color:#b4c7df}
.wx-rank-3{border-top-color:#d9a380}
.wx-rank-value{font-size:1.18rem;color:#f5f8ff;font-weight:800}
.wx-rank-detail{font-size:.67rem;color:#c3d4e6;margin-top:5px;overflow-wrap:anywhere}
@media(max-width:480px){.wx-shell{padding:10px!important}.wx-future-cell{padding:7px 5px}.wx-rank-card{padding:6px}.wx-rank-value{font-size:1rem}.wx-rain-model-line{padding:3px 4px}.wx-ens-prob{font-size:.65rem!important}}
</style>
""", unsafe_allow_html=True)


def fmt(x, unit="", dec=0):
    return f"{x:.{dec}f}{unit}".replace(".", ",") if pd.notna(x) else "—"


def localtime(value):
    try:
        if value is None or pd.isna(value):
            return "Indisponível"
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
            if (set(snapshot.get("models",[])).issubset(MODELS)
                    and "cloud_cover" in data and data["cloud_cover"].notna().any()):
                return data,snapshot.get("models",[]),stamp.isoformat(),snapshot.get("errors",{})
    except (KeyError,ValueError,TypeError):
        pass
    return fetch_sky_live()


@st.cache_data(ttl=600, max_entries=32, show_spinner=False)
def fetch_wrf_rest_of_day(start, end):
    return remaining_rain(start.to_pydatetime(), end.to_pydatetime())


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
def live():
    models, errors = collect_operational_models()
    issued = pd.Timestamp.now(tz="UTC")
    out, matrix = forecast(models, now=issued)
    return {"generated_utc": issued.isoformat(), "models": list(models),
            "policy_version": POLICY_VERSION, "specialist_usage": specialist_usage(out),
            "forecast": {v: frame_payload(d) for v, d in out.items()},
            "comparison": {v: frame_payload(d) for v, d in matrix.items()},
            "ensemble": fetch_ensemble(), "live_errors": errors}


def usable(payload):
    return isinstance(payload, dict) and any(
        pd.notna(r.get("consensus")) for rows in payload.get("forecast", {}).values() for r in rows)


def valid_payload(payload, now):
    return (usable(payload) and payload.get("policy_version") == POLICY_VERSION
            and age_hours(payload.get("generated_utc"), now) is not None)


diag = read_json(DATA / "diagnostics.json")
payload = read_json(DATA / "latest.json")
wrf_snapshot = payload.get("wrf", {})
now = pd.Timestamp.now(tz="UTC")
if not valid_payload(payload,now) or age_hours(payload.get("generated_utc"),now) > MAX_COLLECTION_AGE_H:
    with st.spinner("Consultando os modelos meteorológicos..."):
        try:
            fresh = live()
            if valid_payload(fresh, pd.Timestamp.now(tz="UTC")):
                # Prefer complete global sources. Only use degraded live values
                # if the prior snapshot is unusable or past the maximum age.
                old_age = age_hours(payload.get("generated_utc"),now)
                if core_complete(forecast_checks(fresh, pd.Timestamp.now(tz="UTC"))) or not valid_payload(payload,now) or old_age > MAX_FORECAST_AGE_H:
                    payload = fresh
        except Exception:
            st.warning("Consulta ao vivo indisponível. Tentando usar a última coleta.")
now = pd.Timestamp.now(tz="UTC")
if not valid_payload(payload,now):
    st.error("Previsão indisponível. As medições da L26 e o histórico continuam acessíveis.")
    payload = {"generated_utc":None, "forecast": {}, "comparison": {}, "models": [], "ensemble": {}}
    wrf_snapshot = {}

now = pd.Timestamp.now(tz="UTC")
generated = pd.Timestamp(payload.get("generated_utc"))
age = age_hours(payload.get("generated_utc"),now)
age = age if age is not None else float("inf")
start = now.ceil("h").tz_convert(TZ)
f = {v: frame(payload["forecast"].get(v, [])) for v in VARIABLES}
matrix = {v: frame(payload.get("comparison", {}).get(v, [])) for v in VARIABLES}
wrf_hours = hourly_rain(wrf_snapshot, now).loc[start + H:]
matrix["precipitation"] = matrix["precipitation"].drop(columns=[WRF], errors="ignore").join(
    wrf_hours.tz_convert(TZ), how="outer"
)
T, W, G = (f[v] for v in ("temperature_2m", "wind_speed_10m", "wind_gusts_10m"))

if age > MAX_FORECAST_AGE_H:
    if np.isfinite(age):
        st.error(f"Previsão desatualizada ({age:.1f} horas). Valores previstos temporariamente ocultos.")
    # Keep observations and the independent historical comparison available.
    for data_frame in (*f.values(), *matrix.values()):
        data_frame.loc[:,:] = np.nan
    payload = {**payload, "ensemble": {}, "comparison": {}}
    wrf_snapshot = {}
elif age > MAX_COLLECTION_AGE_H:
    st.warning(f"Última previsão há {age:.1f} horas. Aguardando nova atualização.")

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


def model_availability_html(totals, future_hours, age):
    """Coverage of the same precipitation period shown by the four cards."""
    total_count = len(RAIN_MODELS)
    available = [label for model, label in RAIN_MODELS if pd.notna(totals.get(model))]
    count = len(available)
    if not future_hours:
        return '<span class="wx-count">Sem horas completas restantes</span>'
    state = "wx-sources-ok" if count == total_count and age <= MAX_COLLECTION_AGE_H else "wx-sources-partial"
    names = f": {escape(' · '.join(available))}" if available else ""
    return f'<span class="wx-count {state}">{count}/{total_count} modelos disponíveis{names}</span>'

# Local measurements are queried independently of the modeled forecast.
# WeatherLink access requires station permissions and secrets; never invent a reading.
try:
    weatherlink_secrets = st.secrets.get("weatherlink", {})
    line26_api_key = weatherlink_secrets.get("api_key")
    line26_api_secret = weatherlink_secrets.get("api_secret")
    line26_sensor_lsid = weatherlink_secrets.get("rain_sensor_lsid")
except Exception:
    line26_api_key = line26_api_secret = line26_sensor_lsid = None


@st.cache_data(ttl=300, show_spinner=False)
def _line26_cached(api_key, api_secret, sensor_lsid=None):
    if sensor_lsid is not None:
        return get_recent_observation(api_key, api_secret, sensor_lsid=sensor_lsid)
    return get_recent_observation(api_key, api_secret)


@st.cache_data(ttl=540, show_spinner=False)
def _line26_public_cached():
    return fetch_public()



def station_card(name, timestamp, source, state, temp, rain, humidity, extra="", card_class="wx-line26"):
    return (
        f'<div class="wx-live-station {card_class}" style="min-width:0;padding:14px;border:1px solid #527089;border-radius:12px;background:#1c354b">'
        f'<div class="wx-live-title">{escape(name)}</div>'
        f'<div style="font-size:.78rem;opacity:.85">{escape("Medição: " + localtime(timestamp) if timestamp else "Sem horário de medição válido")}</div>'
        f'<div style="font-size:clamp(1.8rem,4vw,2.7rem);font-weight:750;color:#7DD3FC;margin:8px 0">{fmt(temp,"°C",1)}</div>'
        f'<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px">'
        f'<div><small>Chuva acumulada hoje</small><div style="color:#7DD3FC;font-size:1.2rem;font-weight:700">{fmt(rain," mm",1)}</div></div>'
        f'<div><small>Umidade do ar</small><div style="color:#6EE7B7;font-size:1.2rem;font-weight:700">{fmt(humidity,"%",0)}</div></div></div>'
        f'<div style="font-size:.72rem;opacity:.8;margin-top:6px">{escape(source)} · {escape(state)}</div>{extra}</div>'
    )


# Refresh the live header independently; no historical query or write.
def render_live_header():
    public = _line26_public_cached()
    direct = (_line26_cached(line26_api_key, line26_api_secret, line26_sensor_lsid)
              if line26_api_key and line26_api_secret else {})
    now = pd.Timestamp.now(tz="UTC")
    # Keep each observation from one source; avoid mixing different timestamps.
    candidates = []
    for direct_data, public_data in (({}, public), (direct, {})):
        candidates.extend(item for item in local_observations(direct_data, public_data, now=now)
                          if isinstance(item, dict) and item.get("code") == "SIMAGRORS064"
                          and item.get("timestamp") and any(item.get(k) is not None for k in
                              ("temperature_c", "humidity_pct", "rain_today_mm")))
    station = {}
    extra = ""
    if candidates:
        # Prefer the authorized official source when its complete reading is recent.
        # Do not merge a stale or missing metric with a different source timestamp.
        def preference(row):
            measures = sum(row.get(k) is not None for k in ("temperature_c","humidity_pct","rain_today_mm"))
            recent = (now-pd.Timestamp(row["timestamp"])).total_seconds() <= 1800
            return (recent, measures == 3, recent and row.get("source") == "WeatherLink direto",
                    measures, pd.Timestamp(row["timestamp"]))
        station = dict(max(candidates, key=preference))
        stamp = pd.Timestamp(station["timestamp"])
        minutes = max(0, int((now - stamp).total_seconds() / 60))
        if minutes > 30:
            station["temperature_c"] = station["humidity_pct"] = None
            station["state"] = "Leitura atrasada · temperatura e umidade ocultas"
        else:
            station["state"] = "Leitura recente"
        extra = f'<div style="font-size:.75rem;margin-top:8px">Medição há {minutes} min</div>'
        if station.get("source") == "WeatherLink direto":
            temp_stamp = direct.get("temperature_observed_utc")
            if temp_stamp and station.get("temperature_c") is not None:
                extra += f'<div style="font-size:.72rem">Temperatura medida: {escape(localtime(temp_stamp))}</div>'
    else:
        public_state = str(public.get("state") or "Sem leitura local disponível") if isinstance(public, dict) else "Sem leitura local disponível"
        station = {"source": "Estações RS / WeatherLink", "state": public_state}
        if isinstance(public, dict):
            try:
                last = pd.Timestamp(public.get("observed_utc"))
                if pd.notna(last) and last.tzinfo is not None and last <= now:
                    station["timestamp"] = last.isoformat()
                    minutes = int((now - last).total_seconds() / 60)
                    extra = f'<div style="font-size:.75rem;margin-top:8px">Última leitura disponível: há {minutes} min</div>'
            except (ValueError, TypeError, OverflowError):
                pass
    l26_card = station_card(
        "EST1 - L26", station.get("timestamp"),
        station.get("source", "Estação indisponível"), station.get("state", "Sem leitura"),
        station.get("temperature_c"), station.get("rain_today_mm"), station.get("humidity_pct"), extra=extra
    )
    today_end = now.tz_convert(TZ).normalize() + pd.Timedelta(days=1)
    # Precipitation timestamps mark the end of an hour. Exclude the current
    # partially elapsed hour, which would overlap the observed accumulation.
    future_start = now.ceil("h").tz_convert(TZ)
    future_hours = max(0, int((today_end - future_start) / H))
    future_totals = (complete_totals(matrix["precipitation"], future_start, future_hours)
                     if future_hours else {m: None for m, _ in RAIN_MODELS})
    future_cells = "".join(
        f'<div class="wx-future-cell wx-model-{name.lower()}"><small style="font-weight:700">{name}</small>'
        f'<div style="font-size:1.2rem;font-weight:700;margin-top:6px">'
        f'{fmt(future_totals.get(model), " mm", 1)}</div></div>'
        for model, name in RAIN_MODELS if model != WRF
    )
    wrf_total = future_totals.get(WRF)
    wrf_run = wrf_snapshot.get("run_utc")
    if wrf_total is None and future_hours and age <= MAX_FORECAST_AGE_H:
        wrf_total, wrf_run = fetch_wrf_rest_of_day(future_start, today_end)
    future_totals[WRF] = wrf_total
    source_html = model_availability_html(future_totals, future_hours, age)
    if not future_hours:
        wrf_source = "CPTEC/INPE · sem horas completas restantes"
    elif pd.isna(wrf_total):
        wrf_source = "CPTEC/INPE · indisponível para toda a janela"
    elif wrf_run:
        wrf_source = f"CPTEC/INPE · rodada {localtime(wrf_run)}"
    else:
        wrf_source = "CPTEC/INPE · disponível"

    future_cells += (
        f'<div class="wx-future-cell wx-model-wrf" title="{escape(wrf_source, quote=True)}">'
        '<small style="color:#c4b5fd;font-weight:700">WRF</small>'
        f'<div style="font-size:1.2rem;font-weight:700;margin-top:6px">{fmt(wrf_total, " mm", 1)}</div></div>'
    )
    failed_sources = [LABELS.get(m,m) for m,c in diag.get("source_checks",{}).items()
                      if m in LABELS and c.get("state") != "ok"]
    warning = (f'<div style="color:#ffda92;font-size:.8rem;margin-top:6px">Última consulta parcial: {escape(", ".join(failed_sources))}</div>'
               if failed_sources else "")
    html(f'<section class="wx-shell" style="background:#142c40;color:#e8eef5">'
         f'<div class="wx-head"><div><div class="wx-city">Ajuricaba / RS</div>'
         f'<div style="color:#91D9E9;margin-top:10px">Estação Local</div></div></div>'
         f'<div class="wx-live-grid" style="display:grid;grid-template-columns:minmax(0,1fr);gap:12px;margin-top:12px">{l26_card}</div>'
         f'<div style="border-top:1px solid #ffffff24;margin:16px 0 12px"></div>'
         f'<div class="wx-section-label">Chuva prevista para o restante do dia</div>'
         f'<div class="wx-future-rain-grid">{future_cells}</div>'
         f'<div style="font-size:.8rem;opacity:.8;margin-top:12px">Previsões globais coletadas {localtime(generated)} · {source_html}</div>'
         f'<div style="font-size:.75rem;opacity:.8">Horas completas futuras: {future_start:%Hh}–24h · WRF: {escape(wrf_source)}</div>{warning}</section>')



PERIODS = ["Madrugada","Manhã","Tarde","Noite"]
SHORT_DAYS = ["Segunda","Terça","Quarta","Quinta","Sexta","Sábado","Domingo"]
days = [now.tz_convert(TZ).normalize()+pd.Timedelta(days=i) for i in range(7)]


def day_name(day):
    local_today = now.tz_convert(TZ).normalize()
    return "Hoje*" if day == local_today else ("Amanhã" if day == local_today+pd.Timedelta(days=1) else SHORT_DAYS[day.weekday()])



def rain_totals(first, hours):
    """Only complete per-model periods; no synthetic rain average."""
    return complete_totals(matrix["precipitation"], first, hours)


def individual_rain_cells(totals, unit="mm"):
    return "".join(
        f'<div class="wx-rain-model-line wx-model-{name.lower()}">'
        f'<span class="wx-rain-model-name">{name}</span>'
        f'<b>{fmt(totals[model], "", 1) if totals[model] is not None else "—"}'
        f'<small> {unit}</small></b></div>'
        for model, name in RAIN_MODELS
    )


def ensemble_probability(first, mm):
    return get_probability(payload.get("ensemble", {}), first, mm, now=pd.Timestamp.now(tz="UTC"))


def daily_table():
    """Seven-day view: four distinct rain accumulations, never their average."""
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
        probability = ensemble_probability(first, 10) if hours else None
        ens_note = (f'<div class="wx-ens-prob" style="font-size:.69rem;color:#d9c7ff;padding:2px 5px" '
                    f'title="ECMWF ENS global: chance de superar 10 mm no período indicado; 51 membros">'
                    f'Chance de chuva &gt;10 mm: <strong>{fmt(probability,"%",0)}</strong></div>')
        accessible = "; ".join(
            f'{name}: {fmt(totals[model], " mm", 1) if totals[model] is not None else "indisponível"}'
            for model, name in RAIN_MODELS)
        rows.append(
            f'<div class="wx-week-row{today_class} {"wx-day-heavy" if valid and maximum >= 25 else "wx-day-rain" if valid and maximum >= 1 else "wx-day-dry" if valid else ""}" role="group">'
            f'<div class="wx-daycell">{escape(title)}<small>{day:%d/%m}</small></div>'
            f'<div class="wx-compact-icon" title="{escape(sky_description)}">{icon_html}</div>'
            f'<div class="wx-week-temp"><span class="wx-low">{low}</span>'
            f'<span class="wx-sep">/</span><span class="wx-high">{high}</span></div>'
            f'<div class="wx-rain-models" aria-label="Chuva prevista por modelo">{cells}{note}{ens_note}</div>'
            f'<a class="wx-week-row-click" href="?dia={day:%Y-%m-%d}" target="_self" '
            f'aria-label="{escape(title)} {day:%d/%m}; {escape(accessible)}; abrir detalhes por hora" '
            f'title="Abrir previsão por hora de {day:%d/%m}"></a></div>'
        )
    return ('<div class="wx-week wx-compact-week" role="group" '
            'aria-label="Previsão dos próximos sete dias; chuva separada por ICON, GFS, ECMWF e WRF">'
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
    probabilities = " · ".join(f'&gt;{mm} mm: <b>{fmt(ensemble_probability(first, mm) if hours else None,"%",0)}</b>'
                               for mm in (1,10,25,50))
    return (
        '<div class="wx-rain-day-overview"><div class="wx-rain-day-head">'
        f'<strong>💧 Chuva por modelo · {escape(day_name(day).replace("*", ""))} '
        f'{day:%d/%m}</strong></div>'
        f'<div class="wx-rain-day-total-models">{individual_rain_cells(totals)}</div>'
        f'<div class="wx-rain-day-sub">{note} · previsão, não medição local. '
        '— significa ausência de dados, nunca 0 mm.</div>'
        f'<div class="wx-ens-prob" style="font-size:.8rem;color:#d9c7ff;margin:8px 0">'
        f'ECMWF ENS · 51 membros · {probabilities}</div>'
        f'<div class="wx-rain-day-periods">{"".join(rows)}</div></div>')


def detailed_day(day):
    """Hourly precipitation is displayed separately for all four models."""
    first = max(day, start)
    hours = max(0, int((day+pd.Timedelta(days=1)-first)/H))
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
            '<th>ICON (mm)</th><th>GFS (mm)</th><th>ECMWF (mm)</th><th>WRF (mm)</th>'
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
    st.caption("Chuva prevista por ICON, GFS, ECMWF e WRF, separadamente.")
    if st.button("Fechar detalhes", key="close_hourly_dialog"):
        _clear_hourly_day()
        st.rerun()



# Model colors match the forecast page. The L26 is the observed reference.
RANK_COLORS = {"ICON":"#91dcff", "GFS":"#ffda92", "ECMWF":"#99e8c3", "WRF":"#ddc5ff"}
RANK_CHART_COLORS = ["#f1f7ff"] + [RANK_COLORS[label] for _, label in RAIN_MODELS]


def comparison_sample(data, now, scores):
    # Use exactly the days and cutoff used by the official ranking function.
    if not scores:
        return []
    return sorted((day, rec) for day, rec in data.get("days", {}).items()
                  if accuracy_eligible(day, rec, now))[-scores[0]["days"]:]


def signed_mm(value, dec=2):
    if value is None or pd.isna(value):
        return "—"
    value = round(float(value),dec)
    return ("+" if value > 0 else "") + fmt(value, " mm", dec)


def render_model_ranking(data, now):
    scores = accuracy_ranking(data, now)
    sample = comparison_sample(data, now, scores)
    if not scores:
        st.info("Aguardando dias fechados da L26 com as quatro previsões emitidas no dia anterior.")
        return scores, sample
    n = scores[0]["days"]
    real = sum(rec["line26_closed_mm"] for _, rec in sample)
    wet = scores[0]["wet_days"]
    first, last = [pd.Timestamp(x).strftime("%d/%m/%Y") for x in (sample[0][0],sample[-1][0])]
    html('<div class="wx-compare-summary">'
         f'<div class="wx-compare-stat"><small>Dias avaliados</small><strong>{n} / 30</strong></div>'
         f'<div class="wx-compare-stat"><small>Chuva real · L26</small><strong>{fmt(real," mm",1)}</strong></div>'
         f'<div class="wx-compare-stat"><small>Dias com chuva ≥ 1 mm</small><strong>{wet} de {n}</strong></div></div>'
         f'<div class="wx-compare-note">Período: {first} a {last} · apenas dias válidos em comum aos quatro modelos.</div>')
    if n < 30:
        st.warning(f"Ranking preliminar: {n} dias avaliados, incluindo {wet} com chuva de pelo menos 1 mm. Não há base suficiente para escolher um modelo definitivo.")
    st.markdown("#### Ranking por precisão do volume")
    st.caption("Erro médio absoluto por dia — quanto menor, melhor.")
    cards = []
    for s in scores:
        label = s["label"]
        total = sum(rec["forecast"][s["model"]] for _, rec in sample)
        place = f'{s["rank"]}º lugar'
        leader = " wx-leading" if s["rank"] == 1 else ""
        cards.append(
            f'<article class="wx-rank-tile{leader}" style="--model:{RANK_COLORS[label]}">'
            f'<div class="wx-rank-topline"><span class="wx-rank-name">{label}</span><span class="wx-rank-place">{place}</span></div>'
            f'<span class="wx-rank-big">{fmt(s["mae"]," mm",2)}</span><small>Erro médio por dia</small>'
            f'<div class="wx-rank-total">Chuva prevista no período<strong>{fmt(total," mm",2)}</strong></div></article>')
    html('<section class="wx-model-ranking wx-rank-grid" aria-label="Ranking de chuva por erro absoluto médio">'
         + "".join(cards) + '</section>')
    return scores, sample


def render_occurrence(scores):
    st.markdown("#### Acerto de ocorrência de chuva")
    threshold = st.radio("Considerar chuva a partir de", [1,10,25,50], horizontal=True,
                         format_func=lambda amount: f"{amount} mm", key="rank_event_threshold")
    events = [(s, s["events"][str(threshold)]) for s in scores]
    observed_count = events[0][1]["observed_events"]
    st.caption(f"{observed_count} de {scores[0]['days']} dias observados atingiram {threshold} mm. O índice não premia dias secos corretamente previstos.")
    valid_scores = [e["csi"] for _,e in events if e["csi"] is not None]
    top = max(valid_scores, default=None)
    rows = []
    for s,e in events:
        right_dry = s["days"] - e["hits"] - e["false_alarms"] - e["misses"]
        csi = "—" if e["csi"] is None else fmt(e["csi"]*100,"%",1)
        best = "wx-best" if observed_count and top is not None and top > 0 and e["csi"] == top else ""
        rows.append(f'<tr><td class="wx-model-id" style="--model:{RANK_COLORS[s["label"]]}">{s["label"]}</td>'
                    f'<td class="{best}"><strong>{csi}</strong></td>'
                    f'<td class="wx-hit">{e["hits"]}</td><td class="wx-alarm">{e["false_alarms"]}</td>'
                    f'<td class="wx-miss">{e["misses"]}</td><td>{right_dry}</td></tr>')
    html('<div class="wx-compare-scroll"><table class="wx-compare-table" aria-label="Acerto de ocorrência de chuva">'
         '<thead><tr><th>Modelo</th><th>Índice CSI ↑</th><th>Chuva acertada</th><th>Alarmes falsos</th>'
         '<th>Chuvas não previstas</th><th>Dias secos certos</th></tr></thead><tbody>'+"".join(rows)+'</tbody></table></div>')
    if not observed_count:
        st.caption("Nenhuma ocorrência observada nesse limiar. Ainda não é possível avaliar a capacidade de detectar esse tipo de chuva.")


def render_comparison_chart(sample):
    st.markdown("#### Chuva prevista × chuva real")
    shown = sample[-14:]
    if len(shown) < len(sample):
        st.caption("Últimos 14 dias válidos da amostra. O ranking mantém todos os dias válidos da janela.")
    chart = pd.DataFrame([{"Dia":pd.Timestamp(day).strftime("%d/%m"), "L26":rec["line26_closed_mm"],
                           **{label:rec["forecast"][model] for model,label in RAIN_MODELS}} for day,rec in shown])
    st.bar_chart(chart, x="Dia", y=["L26"]+[label for _,label in RAIN_MODELS],
                 color=RANK_CHART_COLORS, stack=False, sort=False, y_label="Chuva (mm)",
                 x_label="Dia", height=290, width="stretch")


def render_volume_details(scores):
    st.markdown("#### Intensidade e tendência dos modelos")
    wet_scores = [s["wet_mae"] for s in scores if s["wet_mae"] is not None]
    best_wet = min(wet_scores,default=None)
    rows = []
    for s in scores:
        wet_best = "wx-best" if best_wet is not None and s["wet_mae"] == best_wet else ""
        bias = s["bias"]
        bias_text = "Acima da chuva real" if round(bias,2)>0 else "Abaixo da chuva real" if round(bias,2)<0 else "Sem tendência média"
        rows.append(f'<tr><td class="wx-model-id" style="--model:{RANK_COLORS[s["label"]]}">{s["label"]}</td>'
                    f'<td class="{wet_best}">{fmt(s["wet_mae"]," mm",2)}</td>'
                    f'<td>{fmt(s["rmse"]," mm",2)}</td>'
                    f'<td>{signed_mm(bias)}<span class="wx-cell-sub">{bias_text}</span></td></tr>')
    html('<div class="wx-compare-scroll"><table class="wx-compare-table" aria-label="Intensidade e tendência">'
         '<thead><tr><th>Modelo</th><th>Erro em dias chuvosos ↓</th><th>RMSE ↓</th><th>Viés diário</th></tr></thead><tbody>'
         +"".join(rows)+'</tbody></table></div>')
    st.caption("Dias chuvosos: L26 ≥ 1 mm. RMSE penaliza erros grandes. O viés mede a tendência média de prever chuva acima ou abaixo da observada.")


def render_daily_history(data, now, sample):
    st.markdown("#### Comparativo diário")
    st.caption("Previsões em mm; nas datas avaliadas, o valor inferior é a diferença em relação à L26. Verde indica o menor erro absoluto do dia (na precisão de 0,01 mm).")
    sample_dates = {day for day,_ in sample}
    local_today = now.tz_convert(TZ).date()
    rows = []
    for day, rec in sorted(data.get("days", {}).items(), reverse=True):
        evaluated = accuracy_eligible(day, rec, now)
        date = pd.Timestamp(day)
        is_today = date.date() == local_today
        closed = rec.get("line26_complete") is True
        badge = ""
        if evaluated:
            status = "Avaliado · L26" + (" · fora da janela" if day not in sample_dates else "")
            badge = " wx-status-done"
            if rec.get("wrf_archive"):
                status += " · WRF de arquivo"
            if rec.get("line26_close",{}).get("method") == "weatherlink-historic-intervals-v1":
                status += " · Histórico oficial"
        elif closed:
            status = "Fechado · sem comparação válida"
            badge = " wx-status-pending"
        elif date.date() < local_today:
            status = "L26 · fechamento pendente"
            badge = " wx-status-pending"
        elif is_today:
            status = "Hoje — Em monitoramento"
            badge = " wx-status-today"
        else:
            status = "Aguardando medição"
        actual = rec.get("line26_closed_mm") if closed else rec.get("line26_mm")
        obs_hint = "24 h" if closed else ""
        if not closed and actual is not None and pd.notna(actual):
            try:
                obs_hint = "até " + pd.Timestamp(rec["line26_through"]).tz_convert(TZ).strftime("%H:%M")
            except (KeyError,ValueError,TypeError):
                pass
        if evaluated:
            errors = {m:rec["forecast"][m]-actual for m,_ in RAIN_MODELS}
            best = min(round(abs(e),2) for e in errors.values())
        else:
            errors = {}
            best = None
        day_label = date.strftime("%d/%m/%Y")
        day_class = ' class="wx-date-today"' if is_today else ""
        row = f'<tr{day_class}><td><strong>{day_label}</strong></td><td class="wx-actual">{fmt(actual," mm",1)}'
        if obs_hint:
            row += f'<span class="wx-cell-sub">{obs_hint}</span>'
        row += "</td>"
        for model,label in RAIN_MODELS:
            predicted = rec.get("forecast",{}).get(model)
            winner = model in errors and round(abs(errors[model]),2) == best
            cell_class = ' class="wx-best"' if winner else ""
            suffix_class = " wx-hit" if winner else ""
            row += f'<td{cell_class}>{fmt(predicted," mm",2)}'
            if model in errors:
                row += f'<span class="wx-cell-sub{suffix_class}">Erro: {signed_mm(errors[model])}</span>'
            row += "</td>"
        row += f'<td><span class="wx-status-pill{badge}">{status}</span></td></tr>'
        rows.append(row)
    if rows:
        headers = "".join(f'<th style="color:{RANK_COLORS[label]}">{label}</th>' for _,label in RAIN_MODELS)
        html('<div class="wx-compare-scroll"><table class="wx-compare-table" aria-label="Comparação diária de chuva">'
             '<thead><tr><th>Dia</th><th>L26 · Real</th>'+headers+'<th>Situação</th></tr></thead><tbody>'
             +"".join(rows)+'</tbody></table></div>')
    else:
        st.info("Os registros aparecerão após a primeira coleta automática.")


def render_comparison(data):
    now = pd.Timestamp.now(tz="UTC")
    st.subheader("Desempenho dos modelos · Ajuricaba")
    st.caption("Referência: estação Linha 26 (SIMAGRORS064) · previsões diárias capturadas antes da meia-noite local.")
    if data.get("updated_utc"):
        try:
            stamp = pd.Timestamp(data["updated_utc"])
            st.caption(f"Última coleta: {stamp.tz_convert(TZ):%d/%m %H:%M} (horário local).")
            if now-stamp > 4*H:
                st.warning("Coleta comparativa atrasada; medições parciais não entram no ranking.")
        except (ValueError, TypeError):
            pass
    scores, sample = render_model_ranking(data, now)
    if scores:
        render_occurrence(scores)
        render_comparison_chart(sample)
        render_volume_details(scores)
    render_daily_history(data, now, sample)
    with st.expander("Como funciona a avaliação"):
        st.markdown(
            "**Volume:** ranking por MAE (média das diferenças absolutas entre previsão e chuva real), "
            "com desempate pelo menor RMSE. Empates reais são mantidos. Viés positivo indica excesso.\n\n"
            "**Ocorrência:** CSI = acertos / (acertos + alarmes falsos + chuvas não previstas). "
            "É um índice de eventos, não a porcentagem geral de acertos. Sem eventos previstos ou observados, o índice é indefinido.\n\n"
            "**Amostra:** últimos 30 dias válidos em comum aos quatro modelos, com previsão capturada no dia anterior e "
            "observação de 24 horas fechada. Hoje, amanhã, dados incompletos e previsões retrospectivas sem comprovação ficam fora. "
            "A janela de 30 dias é uma referência operacional, não uma garantia de significância estatística. "
            "Os dias secos também entram no erro médio; por isso a ocorrência e o erro em dias chuvosos são apresentados separadamente.\n\n"
            "**L26:** fechamento pelo histórico oficial autorizado ou pela concordância dos acumuladores mensal e anual; "
            "reinícios, divergências e viradas de mês sem comprovação permanecem pendentes. A comparação é local e depende "
            "da qualidade da estação e das coordenadas utilizadas pelos modelos.\n\n"
            "[Referência: avaliação de previsões do ECMWF](https://www.ecmwf.int/en/research/modelling-and-prediction/forecast-evaluation).")


def render_system_health(data):
    with st.expander("Monitoramento das fontes"):
        sky_diag = read_json(DATA/"sky_diagnostics.json")
        issues = collection_issues(diag,data,sky_diag,pd.Timestamp.now(tz="UTC"))
        if issues:
            st.warning("Atenção: " + " · ".join(issues))
        else:
            st.success("Últimas coletas verificadas, sem falhas identificadas.")
        actual = forecast_checks(payload,pd.Timestamp.now(tz="UTC"))
        labels = {**LABELS,"cptec_wrf":"WRF","ensemble":"ECMWF ENS"}
        rows = []
        for model,label in labels.items():
            check = actual.get(model,{})
            metric = check.get("coverage",{}).get("days" if model=="ensemble" else "precipitation",{})
            source = payload.get("forecast_source",{}).get(model,{})
            run = (wrf_snapshot.get("run_utc") if model=="cptec_wrf" else source.get("latest_published_run_utc"))
            stamp = (payload.get("ensemble",{}).get("generated_utc") if model=="ensemble" else
                     wrf_snapshot.get("collected_utc") if model=="cptec_wrf" else source.get("collected_utc") or payload.get("generated_utc"))
            rows.append({"Fonte":label, "Cobertura":f'{metric.get("valid",0)}/{metric.get("expected",0)}',
                         "Dados":"Completo" if check.get("state")=="ok" else "Parcial / indisponível",
                         "Coleta":localtime(stamp),"Rodada publicada*":localtime(run) if run else "Não informada"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption("Cobertura em horas de chuva, ou dias para ENS. *Para os modelos globais, a rodada publicada pelo provedor é apenas uma referência: não prova a origem exata de todos os horários. WRF usa a rodada verificada no GRIB2.")
        if not data.get("station_health",{}).get("archive_authorized"):
            st.caption("Histórico WeatherLink: acesso oficial não configurado ou não autorizado. Fechamentos sem comprovação permanecem pendentes.")
        pending = sum(rec.get("line26_complete") is not True for day,rec in data.get("days",{}).items()
                      if day < pd.Timestamp.now(tz="UTC").tz_convert(TZ).date().isoformat())
        st.caption(f"Dias históricos pendentes de fechamento: {pending}.")


# A fragment timer requests a full app refresh, not merely a station redraw.
# Skip while an hourly dialog is open, to avoid closing it on the user.
st.session_state["_wx_rendered_utc"] = pd.Timestamp.now(tz="UTC").isoformat()
@st.fragment(run_every="10m")
def refresh_dashboard():
    if "dia" not in st.query_params:
        previous = pd.Timestamp(st.session_state["_wx_rendered_utc"])
        if pd.Timestamp.now(tz="UTC") - previous >= pd.Timedelta(minutes=9):
            st.rerun(scope="app")

refresh_dashboard()

accuracy_data = load_accuracy()
tab_home, tab_comparison = st.tabs(["Previsão", "Comparação e ranking"])
with tab_home:
    render_live_header()
    html('<div class="wx-compact-heading"><strong>Previsão 7 dias</strong><span>Toque em um dia para ver os horários</span></div>')
    html(daily_table())
    requested_day = st.query_params.get("dia", "")
    selected_day = next((d for d in days if d.strftime("%Y-%m-%d") == requested_day), None)
    if selected_day is not None:
        show_hourly_dialog(selected_day)

with tab_comparison:
    render_comparison(accuracy_data)
    render_system_health(accuracy_data)
