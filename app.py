from pathlib import Path
import numpy as np
from html import escape
import pandas as pd
import streamlit as st
from forecast_site import LOCATION, current_site
from line26_accuracy import at_l26
from engine import VARIABLES, TZ
from operational import MODELS, POLICY_VERSION, collect_operational_models, forecast, specialist_usage
from rain_model_display import RAIN_MODELS, hourly_model_rain, complete_totals, high_outlier, forecast_issued_label
from collect import read_json, frame_payload
from weather_gate import clock_labels, next_slot, window, last_success, station_success, should_collect, SCHEDULE
from weather_health import age_hours, forecast_checks, core_complete, collection_issues, MAX_COLLECTION_AGE_H, MAX_FORECAST_AGE_H, MAX_STATION_AGE_H, LABELS
from sky import collect_sky
from ensemble_rain import fetch_ensemble, get_probability
from wrf_rain import WRF, hourly_rain, remaining_rain
from line26_live import get_recent_observation
from line26_public import fetch_public
from local_weather_display import local_observations, measurement_status, utc
from line26_accuracy import older_snapshot, ranking_cutoff, LINE26_UUID, load as load_accuracy, ranking as accuracy_ranking, eligible as accuracy_eligible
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
:root{--wx-bg:#cdddeb;--wx-panel:#e8f0f7;--wx-panel-2:#dbe8f4;--wx-line:#344f68;--wx-text:#142e48;--wx-muted:#344f68;--wx-rain:#0077ad;--wx-amber:#804400;--wx-coral:#ae3425;--wx-mint:#08765d;--wx-violet:#6938a6;--wx-cool:#006598}
.block-container{box-sizing:border-box;max-width:1320px;width:100%;margin-inline:auto;padding:4.5rem clamp(12px,2.5vw,32px) 2rem!important}
section[data-testid="stMain"] .block-container{padding-top:4.5rem!important}
.wx-shell,.wx-station,.wx-week{box-sizing:border-box;max-width:100%;min-width:0;scroll-margin-top:4.5rem}
.wx-shell{color:#344f68;background:linear-gradient(115deg,#e8f0f7 0%,#e8f0f7 58%,#e6f7ff 100%);border:1px solid #9ebbd1;border-radius:14px;padding:10px 16px 9px}
.wx-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}.wx-head>div{min-width:0}
.wx-brand{font-size:.62rem;letter-spacing:.12em;font-weight:700;color:var(--wx-mint);line-height:1.2}
.wx-city{font-size:1.34rem;font-weight:700;line-height:1.22}
.wx-update{font-size:.72rem;color:#344f68;text-align:right;line-height:1.5}
.wx-overview{display:grid;grid-template-columns:minmax(0,.95fr) minmax(0,1.65fr);gap:14px;align-items:center;padding:8px 0 9px}
.wx-now{display:flex;align-items:center;gap:9px;min-width:0}.wx-now>div{min-width:0}.wx-temp{font-size:clamp(2.2rem,3.8vw,2.95rem);font-weight:650;letter-spacing:-.055em;line-height:1;white-space:nowrap}
.wx-label{font-size:.85rem;font-weight:650;line-height:1.35}.wx-sub{font-size:.7rem;line-height:1.4;color:#344f68}
.wx-metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px 10px;border-left:1px solid #ffffff32;padding-left:14px}
.wx-metric{display:flex;align-items:center;gap:5px;min-width:0}.wx-metric>div{min-width:0}.wx-metric small{display:block;font-size:.67rem;color:#344f68;line-height:1.35}
.wx-metric b{font-size:1.04rem;font-weight:650;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-metric-icon{font-size:1rem;color:#006598;flex-shrink:0}.wx-rain-accent{color:#006598}
.wx-range{border-top:1px solid #ffffff30;padding-top:6px;display:flex;justify-content:space-between;align-items:center;gap:5px 10px;flex-wrap:wrap;font-size:.72rem;color:#344f68}
.wx-range strong{color:#006598;font-size:.86rem;white-space:nowrap}.wx-range.wx-warn strong{color:#924711}
.wx-agreement{display:inline-flex;align-items:center;gap:6px;flex-wrap:wrap}
.wx-agreement-dot{width:8px;height:8px;border-radius:50%;background:currentColor;flex-shrink:0}
.wx-agree-high{color:#006952}.wx-agree-mid{color:#924900}.wx-agree-low{color:#924900}.wx-agree-unknown{color:#344f68}
.wx-source-line{display:flex;align-items:center;justify-content:flex-end;gap:5px;flex-wrap:wrap}
.wx-clock{margin:12px 0 5px;color:#344f68;font-size:.85rem;font-variant-numeric:tabular-nums}
@media(max-width:560px){.wx-clock{font-size:.76rem}.wx-clock span{display:none}}
.wx-clock b{color:var(--wx-mint);white-space:nowrap}
.wx-clock b:last-child{color:var(--wx-sky,#006598)}
.wx-count{font-size:.68rem;font-weight:600;white-space:nowrap;padding:2px 6px;border-radius:5px;background:#ffffff10;color:#344f68}
.wx-trial{color:#006598;background:#75b8ff18;border:1px solid #8ac8ff35}
.wx-rain-heavy{color:var(--wx-amber)!important}.wx-rain-very{color:var(--wx-coral)!important}
.wx-temp-cool{color:var(--wx-cool)!important}.wx-temp-mild{color:#006598!important}.wx-temp-warm{color:var(--wx-amber)!important}.wx-temp-hot{color:var(--wx-coral)!important}
.wx-metric-rain{color:var(--wx-rain)}.wx-metric-humidity{color:var(--wx-mint)}.wx-metric-wind{color:var(--wx-violet)}
.wx-metric-gust{color:#344f68}.wx-metric-gust.wx-gust-high{color:var(--wx-amber)}
.wx-metric-icon{color:inherit}.wx-metric b.wx-missing-value{color:var(--wx-muted)}
.wx-agree-high{color:var(--wx-mint)}.wx-agree-mid{color:var(--wx-amber)}.wx-agree-low{color:var(--wx-coral)}
.wx-station-stale .wx-station-state,.wx-station-compact .wx-station-state{color:var(--wx-amber)}
.wx-count.wx-sources-ok{color:var(--wx-mint);background:#72d9bf13;border:1px solid #72d9bf38}
.wx-count.wx-sources-partial{color:var(--wx-amber);background:#ffd27d13;border:1px solid #ffd27d38}
.wx-week-row.wx-today{box-shadow:inset 3px 0 0 #bad5e7;background:#e8f0f7}
.wx-today .wx-daycell{color:#006598}
.wx-legend{display:flex;gap:5px 12px;flex-wrap:wrap;align-items:center;font-size:.69rem;color:var(--wx-muted);line-height:1.4}
.wx-legend span{white-space:nowrap}.wx-legend i{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:4px;background:currentColor}
.wx-section-heading{display:flex;align-items:center;gap:10px;flex-wrap:wrap;justify-content:space-between}
.wx-forecast-time{font-size:.68rem;color:var(--wx-muted);font-weight:400}
.wx-period-amount.wx-missing-value,.wx-missing-value{color:var(--wx-muted)!important}
.wx-detail tbody tr:nth-child(even){background:#e8f0f7}
.wx-detail tbody tr:hover{background:#e8f0f7}
.wx-detail .wx-prob{color:var(--wx-mint)}.wx-detail .wx-wind{color:var(--wx-violet)}

.wx-period-data{display:flex;align-items:baseline;justify-content:center;gap:1px 4px;flex-wrap:wrap;max-width:100%;line-height:1.2;font-variant-numeric:tabular-nums}.wx-period-data>span{white-space:nowrap}
.wx-period-temp{font-size:.79rem;font-weight:650;color:#344f68}
.wx-period-amount{font-size:.70rem;font-weight:500;color:#006598}
.wx-period-amount.wx-dry{color:#344f68}
.wx-rain-bar{height:3px;width:min(72px,100%);margin:3px 0 0 auto;background:#e8f0f7;border-radius:3px;overflow:hidden}
.wx-rain-bar>span{display:block;height:100%;border-radius:3px;background:#e8f0f7}
.wx-rain-bar.wx-rain-heavy>span{background:var(--wx-amber)}.wx-rain-bar.wx-rain-very>span{background:var(--wx-coral)}
.wx-period .wx-symbol svg{width:30px;height:30px}
.wx-period .wx-missing{min-height:32px;display:inline-flex;align-items:center}

.wx-symbol{display:inline-flex;align-items:center;justify-content:center;vertical-align:middle}
.wx-symbol svg{width:35px;height:35px;display:block;overflow:visible}
.wx-now .wx-symbol{flex-shrink:0}.wx-now .wx-symbol svg{width:52px;height:52px}
.wx-week{background:#e8f0f7;border:1px solid var(--wx-line);border-radius:15px;overflow:hidden;color:#344f68}
.wx-week-row{display:grid;grid-template-columns:minmax(100px,1.08fr) repeat(4,minmax(80px,1fr)) minmax(82px,.85fr) minmax(80px,.8fr) minmax(80px,.8fr);grid-template-areas:"day p0 p1 p2 p3 temp rain wind";align-items:center;gap:6px;padding:5px 12px;border-bottom:1px solid #9ebbd1;min-height:59px}
.wx-week-row:last-child{border-bottom:0}.wx-week-row:nth-child(odd){background:#e8f0f7}
.wx-week-head{font-size:.72rem;font-weight:600;color:#344f68;min-height:0;padding:9px 12px;background:#e8f0f7!important}
.wx-daycell{grid-area:day;font-weight:650;font-size:.91rem;text-align:left}.wx-daycell small{display:block;color:#344f68;font-size:.72rem;font-weight:400}
.wx-period{display:flex;flex-direction:column;justify-content:center;align-items:center;min-width:0;min-height:36px;gap:0;text-align:center}
.wx-p0{grid-area:p0}.wx-p1{grid-area:p1}.wx-p2{grid-area:p2}.wx-p3{grid-area:p3}
.wx-period-label{display:none;font-size:.64rem;color:#344f68}
.wx-week-temp{grid-area:temp;display:flex;align-items:center;justify-content:center;gap:5px;white-space:nowrap;font-variant-numeric:tabular-nums;font-size:.94rem;font-weight:650}
.wx-low{color:var(--wx-cool)}.wx-high{color:var(--wx-amber)}.wx-sep{color:#344f68;font-weight:400}
.wx-week-rain{grid-area:rain;text-align:right;font-weight:650;font-size:.93rem;color:#006598;font-variant-numeric:tabular-nums;white-space:nowrap}
.wx-week-wind{grid-area:wind;text-align:right;font-size:.83rem;color:var(--wx-violet);white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-unit{font-size:.67rem;font-weight:400;color:#344f68}.wx-dry{color:#344f68;font-weight:400}
.wx-wet{color:var(--wx-rain)}.wx-missing{color:#344f68;font-size:1rem}.wx-mobile-unit{display:none}
.wx-week-head .wx-period,.wx-week-head .wx-week-temp,.wx-week-head .wx-week-rain,.wx-week-head .wx-week-wind{font-size:.72rem;font-weight:500;color:#344f68;min-height:0}
.wx-note{font-size:.73rem;color:#344f68;line-height:1.5;margin:6px 0 2px}
.wx-detail{width:100%!important;border:0!important;border-collapse:collapse!important;table-layout:auto;font-size:.84rem;font-variant-numeric:tabular-nums;color:#344f68}
.wx-detail th,.wx-detail td{padding:9px 6px!important;text-align:right!important;border:0!important;border-bottom:1px solid #9ebbd1!important;white-space:nowrap;background:transparent!important;vertical-align:middle!important}
.wx-detail th{font-size:.72rem;color:#344f68;font-weight:500}
.wx-detail th:first-child,.wx-detail td:first-child{text-align:left!important}
.wx-detail th:nth-child(2),.wx-detail td:nth-child(2){text-align:center!important}
.wx-detail .wx-symbol svg{width:29px;height:29px}
.wx-detail-wrap{overflow-x:auto}
.wx-station{background:#e8f0f7;border:1px solid var(--wx-line);border-radius:13px;padding:11px 15px;color:#344f68;margin:3px 0 8px}
.wx-station-top{display:flex;justify-content:space-between;align-items:flex-start;gap:7px;flex-wrap:wrap}
.wx-station-title{font-size:.89rem;font-weight:650}.wx-station-sub{font-size:.69rem;color:#344f68}
.wx-station-state{font-size:.74rem;font-weight:600;white-space:nowrap}
.wx-station-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:9px 12px;margin-top:9px}
.wx-station-cell{min-width:0;border-left:1px solid #9ebbd1;padding-left:10px}
.wx-station-cell:first-child{border:0;padding-left:0}
.wx-station-cell small{display:block;font-size:.68rem;color:#344f68}
.wx-station-cell b{font-size:1.05rem;font-weight:650;white-space:nowrap;font-variant-numeric:tabular-nums}
.wx-station-stale b{color:#344f68}.wx-station-foot{font-size:.68rem;color:#344f68;margin-top:7px}
.wx-station-compact{padding:7px 12px;margin:0;color:#344f68;display:flex;align-items:center;justify-content:space-between;gap:5px 12px;flex-wrap:wrap}
.wx-station-inline{display:flex;gap:5px 9px;align-items:baseline;flex-wrap:wrap;min-width:0;font-size:.74rem}
.wx-station-inline strong{font-size:.77rem;color:#344f68}.wx-station-inline span{color:#344f68}
.wx-station-compact .wx-station-state{white-space:normal}
.wx-section-heading{font-size:.95rem;font-weight:650;color:#344f68;margin:2px 0 0}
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
 .wx-unit{font-size:.58rem}.wx-mobile-unit{display:block;color:#344f68;font-size:.58rem;text-align:right}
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
.wx-week-row:not(.wx-week-head):hover{background:#e8f0f7;cursor:pointer}
.wx-week-row-click{position:absolute;inset:0;z-index:2;display:block;border-radius:7px}
.wx-week-row-click:focus-visible{outline:3px solid #9ebbd1;outline-offset:-3px}
.wx-week-row:not(.wx-week-head) .wx-daycell:after{content:"  ⤢";color:#006598;font-size:.67rem}
.wx-hourly-dialog-heading{font-size:.79rem;color:#344f68;padding:0 0 8px}

/* LEGIBILITY V3 - scoped high-contrast refinements; preserve all weather semantics. */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"]{
  background:var(--wx-bg)!important;
  color:var(--wx-text)!important;
}
[data-testid="stSidebar"]{background:#e8f0f7!important;color:var(--wx-text)!important}
[data-testid="stHeader"]{background:rgba(205,221,235,.96)!important}
[data-testid="stMarkdownContainer"],[data-testid="stMarkdownContainer"] p,
[data-testid="stCaptionContainer"],[data-testid="stWidgetLabel"]{
  color:var(--wx-text);
}
[data-testid="stCaptionContainer"],.stCaption{
  color:var(--wx-muted)!important;
}
[data-testid="stMarkdownContainer"] h1,
[data-testid="stMarkdownContainer"] h2,
[data-testid="stMarkdownContainer"] h3{color:#142e48!important;letter-spacing:-.012em}
[role="tablist"]{border-bottom:1px solid #9ebbd1}
[role="tablist"] [role="tab"]{
  color:#344f68!important;
  font-weight:650!important;
  min-height:42px;
  border-radius:8px 8px 0 0;
}
[role="tablist"] [role="tab"][aria-selected="true"]{
  color:#142e48!important;
  background:#b9dcf5!important;
  box-shadow:inset 0 -3px 0 #0077ad;
}
[role="tablist"] [role="tab"]:hover{background:#d2e7f8!important;color:#142f49!important}
[data-baseweb="select"]>div, [data-baseweb="input"]>div,
[data-baseweb="textarea"]>div{
  background:#e8f0f7!important;
  border-color:#9ebbd1!important;
  color:#142e48!important;
}
[data-baseweb="select"] *,[data-baseweb="input"] input,[data-baseweb="textarea"] textarea{
  color:#142e48!important;
}
[data-testid="stExpander"]{border-color:#9ebbd1!important;background:#e8f0f7!important;border-radius:10px}
[data-testid="stExpander"] summary{color:#142e48!important;font-weight:630}
.stButton button{border:1px solid #9ebbd1!important;background:#e8f0f7!important;color:#142e48!important}
.stButton button:hover{background:#e8f0f7!important;border-color:#9ebbd1!important}
.stButton button:focus-visible, [role="tab"]:focus-visible, [data-baseweb="select"]:focus-within{
  outline:3px solid #08765d!important;
  outline-offset:2px;
}
a:focus-visible{outline:3px solid #08765d;outline-offset:2px}
/* Current conditions and station summaries. */
.wx-shell{
  background:linear-gradient(115deg,#e8f0f7 0%,#e8f0f7 57%,#e6f7ff 100%);
  border:1px solid #9ebbd1;
  color:var(--wx-text);
  box-shadow:0 6px 22px #245e8610;
}
.wx-city,.wx-label,.wx-station-title{color:#142f49}
.wx-sub,.wx-update,.wx-metric small,.wx-range,.wx-range span,
.wx-station-sub,.wx-station-cell small,.wx-station-foot,
.wx-station-inline span{color:#344f68}
.wx-metric b,.wx-station-cell b{font-weight:730}
.wx-brand{color:#006952}
.wx-range{border-top-color:#9ebbd1}
.wx-agree-unknown,.wx-missing-value{color:#344f68!important}
.wx-count{background:#ffffff1b;color:#344f68;border:1px solid #ffffff28}
.wx-station{background:#e8f0f7;border-color:#9ebbd1;color:#142e48}
.wx-station-compact{color:#344f68}
.wx-station-stale b{color:#344f68}
.wx-station-cell{border-left-color:#9ebbd1}
/* Seven-day table: brighter labels and clearly distinct row strips. */
.wx-week{
  background:#e8f0f7!important;
  border:1px solid #9ebbd1!important;
  box-shadow:0 4px 18px #050f1b22;
  color:#142e48!important;
}
.wx-week-row{
  background:#e8f0f7;
  border-bottom:1px solid #9ebbd1;
  min-height:62px;
}
.wx-week-row:not(.wx-week-head):nth-child(even){background:#dbe8f4!important}
.wx-week-row:not(.wx-week-head):nth-child(odd){background:#e8f0f7!important}
.wx-week-row.wx-today{background:#e8f0f7!important;box-shadow:inset 4px 0 0 #bad5e7}
.wx-week-row:not(.wx-week-head):hover{background:#e8f0f7!important}
.wx-week-head{
  background:#e8f0f7!important;
  color:#344f68!important;
  font-size:.79rem;
  font-weight:730;
  border-bottom:1px solid #9ebbd1;
}
.wx-week-head .wx-period,.wx-week-head .wx-week-temp,
.wx-week-head .wx-week-rain,.wx-week-head .wx-week-wind{
  color:#344f68!important;
  font-size:.77rem;
  font-weight:700;
}
.wx-daycell{color:#142e48!important;font-size:.94rem;font-weight:740}
.wx-daycell small{color:#344f68!important;font-size:.76rem}
.wx-week-temp,.wx-week-rain{font-size:1.01rem;font-weight:770}
.wx-week-wind{color:#7042a3!important;font-size:.92rem;font-weight:660}
.wx-period-temp{color:#142e48;font-weight:720;font-size:.85rem}
.wx-period-amount{color:#006598;font-size:.77rem;font-weight:650}
.wx-period-label,.wx-mobile-unit{color:#344f68!important}
.wx-unit,.wx-sep{color:#344f68!important}
.wx-low{color:#0066a9!important}
.wx-high{color:#aa4506!important}
.wx-dry{color:#344f68!important}
.wx-wet{color:#006598!important}
.wx-missing{color:#344f68!important}
.wx-week-rain{color:#006598!important}
.wx-rain-bar{background:#e8f0f7;height:5px;border-radius:6px}
.wx-rain-bar>span{background:#0077ad;border-radius:6px}
.wx-rain-bar.wx-rain-heavy>span{background:var(--wx-amber)}
.wx-rain-bar.wx-rain-very>span{background:var(--wx-coral)}
.wx-period .wx-symbol svg{filter:drop-shadow(0 1px 2px #08132170)}
.wx-note{color:#344f68!important;font-size:.8rem;line-height:1.6}
/* Hourly modal: bold legible headers, alternating rows, less muted data. */
div[data-testid="stDialog"] [role="dialog"],
div[role="dialog"]{
  background:#e8f0f7!important;
  border:1px solid #9ebbd1!important;
  box-shadow:0 12px 45px #020b17aa;
}
div[role="dialog"] [data-testid="stCaptionContainer"]{color:#344f68!important}
.wx-detail-wrap{border:1px solid #9ebbd1;border-radius:10px;overflow-x:auto;background:#e8f0f7}
.wx-detail{
  font-size:.96rem!important;
  color:#142e48!important;
  border-collapse:separate!important;
  border-spacing:0!important;
}
.wx-detail thead tr{background:#bfd8ee!important}
.wx-detail tbody tr:nth-child(odd){background:#e8f0f7!important}
.wx-detail tbody tr:nth-child(even){background:#dbe8f3!important}
.wx-detail tbody tr:hover{background:#d6efff!important}
.wx-detail th,.wx-detail td{
  padding:12px 10px!important;
  border-bottom:1px solid #9ebbd1!important;
  color:#142e48;
}
.wx-detail th{
  color:#344f68!important;
  background:transparent!important;
  font-size:.79rem;
  font-weight:750;
}
.wx-detail .wx-prob{color:#006952!important;font-weight:700}
.wx-detail .wx-wind{color:#7042a3!important;font-weight:680}
.wx-detail .wx-temp-cool{color:#0066a9!important}
.wx-detail .wx-temp-warm,.wx-detail .wx-temp-hot{color:#804400!important}
.wx-detail td.wx-dry{color:#344f68!important}
.wx-detail td.wx-rain-heavy{color:#804400!important}
.wx-detail td.wx-rain-very{color:#ae3425!important}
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
.wx-forecast-origin{font-size:.73rem;color:#344f68;line-height:1.3;margin:2px 0 3px;font-weight:650}
.wx-local-temperature{
  display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap;
  margin:3px 0 9px;padding:9px 12px;background:#0b3043cc;
  border:1px solid #9ebbd1;border-radius:10px;color:#142e48;
}
.wx-local-temperature-label{font-size:.78rem;font-weight:760;letter-spacing:.01em;color:#344f68}
.wx-local-temperature-meta{font-size:.72rem;color:#344f68;line-height:1.45}
.wx-local-temperature-value{font-size:1.47rem;font-weight:800;color:#006952;font-variant-numeric:tabular-nums;white-space:nowrap}
.wx-local-temperature-value.wx-unavailable{font-size:1.07rem;color:#344f68}
@media(max-width:500px){
  .wx-local-temperature{padding:9px 10px}
  .wx-local-temperature-value{font-size:1.34rem}
  .wx-local-temperature-meta{font-size:.69rem}
}

/* Compact home v2: no daily rain until the user opens a day. */
.wx-compact-heading{display:flex;justify-content:space-between;align-items:baseline;gap:5px 16px;flex-wrap:wrap;margin:4px 0 9px}
.wx-compact-heading strong{font-size:1.04rem;color:#142f49}
.wx-compact-heading span{font-size:.72rem;color:#344f68}
.wx-week.wx-compact-week{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;background:transparent!important;border:0!important;box-shadow:none!important;overflow:visible!important}
.wx-week.wx-compact-week .wx-week-row{display:flex;position:relative;flex-direction:column;align-items:center;justify-content:space-around;gap:4px;min-width:0;min-height:128px;padding:10px 4px;border:1px solid #9ebbd1;border-radius:12px}
.wx-week.wx-compact-week .wx-week-row:not(.wx-week-head):nth-child(odd){background:#e8f0f7!important}
.wx-week.wx-compact-week .wx-week-row:not(.wx-week-head):nth-child(even){background:#dce8f3!important}
.wx-week.wx-compact-week .wx-week-row.wx-today{background:#c6e6f9!important;box-shadow:inset 0 3px 0 #0786b6}
.wx-week.wx-compact-week .wx-week-row:hover{background:#dbf1ff!important;border-color:#9ebbd1}
.wx-week.wx-compact-week .wx-daycell{display:flex;flex-direction:column;align-items:center;gap:1px;text-align:center;font-size:.83rem;font-weight:740;white-space:nowrap}
.wx-week.wx-compact-week .wx-daycell small{font-size:.7rem;display:block}
.wx-week.wx-compact-week .wx-daycell::after{content:none!important}
.wx-compact-icon{display:inline-flex;justify-content:center;align-items:center;min-height:30px}
.wx-compact-icon .wx-symbol svg{width:32px;height:32px}
.wx-week.wx-compact-week .wx-week-temp{display:flex;justify-content:center;font-size:.9rem;font-weight:740;gap:3px}
.wx-compact-view{font-size:.68rem;font-weight:730;color:#006598;white-space:nowrap}
.wx-week.wx-compact-week .wx-week-row-click{border-radius:12px;outline-offset:-3px}
.wx-rain-day-overview{padding:12px;background:#e8f0f7;border:1px solid #9ebbd1;border-radius:12px;margin:6px 0 10px}
.wx-rain-day-head{display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap}
.wx-rain-day-head strong{font-size:1rem;color:#344f68}
.wx-rain-day-head b{font-size:1.5rem;color:#006598}
.wx-rain-day-head small{font-size:.76rem;color:#344f68;font-weight:500}
.wx-rain-day-sub{font-size:.75rem;color:#344f68}
.wx-rain-day-periods{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin:10px 0 2px}
.wx-rain-day-period{background:#e8f0f7;border:1px solid #9ebbd1;border-radius:9px;padding:8px 9px}
.wx-rain-day-period small{display:block;font-size:.73rem;color:#344f68}
.wx-rain-day-period b{display:block;font-size:.98rem;font-variant-numeric:tabular-nums;color:#142f49}
@media(max-width:960px){
 .wx-week.wx-compact-week{display:block;background:#e8f0f7!important;border:1px solid #9ebbd1!important;overflow:hidden!important}
 .wx-week.wx-compact-week .wx-week-row{flex-direction:row;justify-content:space-between;min-height:54px;border:0;border-radius:0;border-bottom:1px solid #9ebbd1;gap:7px;padding:6px 10px}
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
.wx-week.wx-compact-week .wx-compact-view.wx-wet{color:#006598!important}
.wx-week.wx-compact-week .wx-compact-view.wx-dry{color:#344f68!important}
@media(max-width:960px){.wx-week.wx-compact-week .wx-compact-view{flex:0 0 90px;text-align:right;font-size:.79rem}}
@media(max-width:480px){.wx-week.wx-compact-week .wx-compact-view{flex-basis:81px;font-size:.72rem}}
/* Station observations: two independent Ajuricaba sources; not forecasts. */
.wx-local-observation-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:8px 0 12px}
.wx-local-observation{min-width:0;border:1px solid #9ebbd1;border-radius:12px;padding:12px 14px;background:#e8f0f7;color:#142e48}
.wx-local-observation-head{display:flex;justify-content:space-between;align-items:center;gap:5px 10px;flex-wrap:wrap;margin-bottom:5px}
.wx-local-observation-head strong{font-size:.91rem}
.wx-local-observation-state{font-size:.70rem;color:#006598}
.wx-local-observation-values{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.wx-local-observation-values small{display:block;color:#344f68;font-size:.67rem}
.wx-local-observation-values b{display:block;color:#142e48;font-size:1.07rem;font-variant-numeric:tabular-nums}
.wx-local-observation-foot{font-size:.70rem;color:#344f68;margin-top:8px;line-height:1.45}
@media(max-width:760px){.wx-local-observation-grid{grid-template-columns:1fr}.wx-local-observation{padding:10px 12px}}
/* Three separate precipitation values per day, without a rain consensus. */
.wx-week.wx-compact-week .wx-week-row{min-height:178px;justify-content:flex-start;gap:7px;padding:11px 5px}
.wx-rain-models{display:flex;flex-direction:column;width:100%;min-width:0;gap:3px}
.wx-rain-model-line{display:flex;align-items:baseline;justify-content:space-between;gap:3px 6px;padding:3px 5px;border-radius:5px;font-variant-numeric:tabular-nums}
.wx-rain-model-name{font-size:.67rem;font-weight:750}
.wx-rain-model-line b{font-size:.83rem;white-space:nowrap}
.wx-rain-model-line b small{font-size:.65rem;font-weight:500}
.wx-model-icon{background:rgba(77,181,224,.13);color:#005487}
.wx-model-gfs{background:rgba(253,204,131,.12);color:#814300}
.wx-model-ecmwf{background:rgba(147,231,196,.12);color:#005c41}
.wx-model-wrf{background:rgba(196,181,253,.12);color:#633ca2}
.wx-future-rain-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
@media(max-width:650px){.wx-future-rain-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.wx-rain-divergence{font-size:.61rem;color:#924711;text-align:center;font-weight:750;line-height:1.2}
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
.wx-shell{background:linear-gradient(145deg,#e8f0f7,#dce9f4)!important;border-color:#9ebbd1!important;padding:16px!important}
.wx-city{font-size:1.65rem!important;letter-spacing:-.025em}
.wx-live-station{box-sizing:border-box;position:relative;border-radius:13px!important;box-shadow:0 4px 16px #1a67880d}
.wx-live-station.wx-line26{background:linear-gradient(135deg,#cce9e4,#d3e7f3)!important;border-color:#85c2ba!important;border-top:3px solid #19a78b!important}
.wx-live-title{display:flex;align-items:center;gap:5px 9px;flex-wrap:wrap}
.wx-forecast-update{display:flex;align-items:center;flex-wrap:wrap;gap:5px 12px;margin-top:10px;font-size:.85rem;color:#193c57}
.wx-forecast-update .wx-time{white-space:nowrap}
.wx-l26-status{display:inline-block;max-width:100%;box-sizing:border-box;font-size:.76rem;font-weight:700;letter-spacing:0;word-spacing:1px;line-height:1.3;padding:3px 7px;border:1px solid currentColor;border-radius:6px;font-variant-numeric:tabular-nums}
.wx-l26-status::before{content:"";display:inline-block;width:7px;height:7px;background:currentColor;border-radius:50%;margin-right:5px}
.wx-l26-status.pending{color:#804400;background:#fff1c9}
.wx-l26-status.ok{color:#066747;background:#d2f5e5}
.wx-l26-status.failed{color:#a32329;background:#ffe2df}
.wx-live-title{color:#142e48;font-size:.95rem;font-weight:800;letter-spacing:.02em}
.wx-live-station small{color:#344f68;font-size:.76rem}
.wx-live-station>div:nth-child(3){color:#b44304!important;font-variant-numeric:tabular-nums}
.wx-live-station>div:nth-child(4)>div{background:#e8f0f7;padding:9px;border-radius:9px;min-width:0}
@media(min-width:720px){
  .wx-live-station.wx-line26{display:grid;grid-template-columns:minmax(0,1.32fr) minmax(0,1fr) minmax(0,2fr);column-gap:12px;align-items:center}
  .wx-line26 .wx-live-title{grid-column:1;grid-row:1}
  .wx-line26>div:nth-child(2){grid-column:1;grid-row:2}
  .wx-line26>div:nth-child(3){grid-column:2;grid-row:1/span 2;text-align:center}
  .wx-line26>div:nth-child(4){grid-column:3;grid-row:1/span 2}
  .wx-line26 .wx-live-title{align-self:end;margin-bottom:6px}
  .wx-line26 .wx-time{align-self:start}
}
.wx-section-label{font-size:1rem;font-weight:800;margin-bottom:10px;color:#142e48}
.wx-future-cell{padding:10px 12px;border:1px solid #16395619;border-left:4px solid currentColor;border-radius:10px;min-width:0}
.wx-future-cell>div{color:inherit;font-variant-numeric:tabular-nums}
.wx-compact-heading{margin:14px 0 9px}
.wx-compact-heading strong{font-size:1.16rem}
.wx-week.wx-compact-week .wx-week-row{border-top:3px solid #9ebbd1}
.wx-week.wx-compact-week .wx-week-row.wx-day-heavy{border-top-color:#e98b21}
.wx-week.wx-compact-week .wx-week-row.wx-day-rain{border-top-color:#1597c6}
.wx-week.wx-compact-week .wx-week-row.wx-day-dry{border-top-color:#25a987}
.wx-week.wx-compact-week .wx-week-row.wx-today{outline:2px solid #0786b6;outline-offset:-2px}
.wx-rain-model-line{padding:5px 6px}
.wx-ens-prob{background:#e2dcf7;border-radius:7px;line-height:1.35;white-space:normal;text-align:center}
.wx-model-ranking{margin-top:12px;background:#e8f0f7!important}
/* Comparison tab only: model identity, clear sample and responsive tables. */
.wx-compare-summary,.wx-rank-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.wx-compare-summary{grid-template-columns:repeat(3,minmax(0,1fr));margin:6px 0 10px}
.wx-compare-stat,.wx-rank-tile{box-sizing:border-box;min-width:0;background:#e8f0f7;border:1px solid #9ebbd1;border-radius:12px;padding:12px 14px;color:#344f68}
.wx-compare-stat>small,.wx-rank-tile small{display:block;color:#344f68;font-size:.77rem;line-height:1.35}
.wx-compare-stat>strong{display:block;font-size:1.38rem;line-height:1.35;color:#006598;font-variant-numeric:tabular-nums}
.wx-rank-grid{margin:8px 0 5px;background:transparent!important}
.wx-rank-tile{border-top:3px solid var(--model);background:linear-gradient(145deg,#e8f0f7,#e8f0f7)}
.wx-rank-tile.wx-leading{background:linear-gradient(145deg,#c3e9dc,#d7eee8);border-color:#9ebbd1}
.wx-rank-topline{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.wx-rank-name{font-weight:750;font-size:1rem;color:var(--model)}
.wx-rank-place{color:#344f68;font-weight:700;font-size:.76rem}
.wx-rank-big{display:block;font-size:clamp(1.35rem,2.6vw,1.9rem);font-weight:800;color:#142e48;line-height:1.25;font-variant-numeric:tabular-nums;margin-top:10px}
.wx-rank-total{border-top:1px solid #c6dce9;margin-top:11px;padding-top:8px;font-size:.76rem;color:#344f68}
.wx-rank-total strong{display:block;font-size:1.03rem;color:#142e48;margin-top:2px}
.wx-compare-note{color:#344f68;font-size:.77rem;line-height:1.4;margin:5px 0}
.wx-compare-scroll{overflow-x:auto;max-width:100%;border:1px solid #9ebbd1;border-radius:10px;background:#e8f0f7}
.wx-compare-table{width:100%;min-width:700px;border-collapse:collapse;color:#344f68;font-size:.83rem;line-height:1.4;font-variant-numeric:tabular-nums;margin:0!important}
.wx-compare-table th{background:#c8deef;color:#344f68;text-align:left;font-weight:650;white-space:nowrap}
.wx-compare-table th,.wx-compare-table td{padding:9px 12px;border-bottom:1px solid #dbe7f0;border-right:0}
.wx-compare-table tr:last-child td{border-bottom:0}
.wx-compare-table tbody tr:nth-child(even){background:#dae7f2}
.wx-compare-table tbody tr:hover{background:#cee5f5}
.wx-compare-table .wx-actual{color:#344f68;font-weight:750}
.wx-compare-table .wx-best{background:#b7e9d6;color:#006543}
.wx-compare-table .wx-miss{color:#924900}.wx-compare-table .wx-alarm{color:#804400}.wx-compare-table .wx-hit{color:#046749}
.wx-compare-table .wx-model-id{font-weight:750;color:var(--model)}
.wx-compare-table .wx-cell-sub{display:block;font-size:.73rem;font-weight:400;color:#344f68;white-space:nowrap}
.wx-compare-table .wx-cell-sub.wx-hit{color:#006543}
.wx-compare-table .wx-date-today{background:#e4f5ff;box-shadow:inset 3px 0 #bad5e7}
.wx-status-pill{display:inline-block;padding:3px 7px;border-radius:6px;font-size:.73rem;line-height:1.35;white-space:normal;background:#e7eef6;color:#344f68}
.wx-status-done{color:#006543;background:#dcf7eb}.wx-status-today{color:#075d8d;background:#dfedff}.wx-status-pending{color:#804400;background:#fff1c9}
@media(max-width:850px){.wx-rank-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.wx-compare-stat,.wx-rank-tile{padding:10px}}
@media(max-width:420px){.wx-compare-summary{grid-template-columns:1fr;gap:5px}.wx-compare-stat{display:flex;align-items:center;justify-content:space-between;gap:8px}.wx-compare-stat>strong{font-size:1.1rem}.wx-rank-tile{padding:8px}.wx-rank-name{font-size:.88rem}.wx-compare-table th,.wx-compare-table td{padding:7px 9px}}

.wx-rank-card{min-width:0;padding:9px;border-radius:9px;background:#e8f0f7;border-top:2px solid #9ebbd1}
.wx-rank-1{border-top-color:#9ebbd1;background:#e8f0f7}
.wx-rank-2{border-top-color:#9ebbd1}
.wx-rank-3{border-top-color:#9ebbd1}
.wx-rank-value{font-size:1.18rem;color:#142e48;font-weight:800}
.wx-rank-detail{font-size:.67rem;color:#344f68;margin-top:5px;overflow-wrap:anywhere}
@media(max-width:480px){.wx-shell{padding:10px!important}.wx-future-cell{padding:7px 5px}.wx-rank-card{padding:6px}.wx-rank-value{font-size:1rem}.wx-rain-model-line{padding:3px 4px}.wx-ens-prob{font-size:.65rem!important}}

.wx-glyph{width:1.2em;height:1.2em;flex-shrink:0;vertical-align:-.23em;margin-right:.36em}
.wx-city .wx-glyph,.wx-section-label .wx-glyph,.wx-compact-heading .wx-glyph{color:#087eb2}
.wx-city .wx-glyph{background:#cbe7fb;padding:6px;box-sizing:content-box;vertical-align:middle;border-radius:12px;width:24px;height:24px}
.wx-city{display:flex;align-items:center}
.wx-station-label{font-weight:700;color:#087961}
.wx-live-station small{display:block;color:inherit;font-weight:600;font-size:.81rem;letter-spacing:0}
.wx-live-station .wx-temp,.wx-live-station .wx-readings>div{background:#e8f2f8;border:1px solid #b2cddd;border-radius:11px;text-align:center;padding:14px 6px;min-width:0}
.wx-live-station .wx-temp{color:#a6430c!important}
.wx-readings{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.wx-readings>div{display:flex;flex-direction:column;justify-content:space-between}
@media(max-width:1030px){.wx-accumulated{display:none}}
.wx-readings>div:first-child{color:#04639c}
.wx-readings>div:last-child{color:#06715c}
.wx-live-station .wx-val{font-size:clamp(1.3rem,2.2vw,1.9rem);font-weight:750;line-height:1.15;margin-top:6px;font-variant-numeric:tabular-nums}
.wx-clock .wx-glyph{color:#087ba7}
.wx-model-icon{background:#c3e5fb}.wx-model-gfs{background:#fbe1ac}
.wx-model-ecmwf{background:#c0ebdc}.wx-model-wrf{background:#e0d4fa}
.wx-week.wx-compact-week .wx-week-row:not(.wx-week-head):hover{background:#cee5f5!important;box-shadow:0 3px 14px #286d9421}
.wx-week.wx-compact-week .wx-week-row.wx-today:not(.wx-week-head){outline:2px solid #088bb6}
.wx-compare-table .wx-best{box-shadow:inset 3px 0 #19a17a}
.wx-leading .wx-rank-place{color:#00684b}
@media(max-width:719px){
 .wx-live-station.wx-line26{display:grid;grid-template-columns:1fr;gap:5px;padding:10px!important}
 .wx-readings{gap:6px}
 .wx-live-station .wx-temp,.wx-live-station .wx-readings>div{padding:9px 4px}
 .wx-temp{display:flex;justify-content:center;align-items:center;gap:12px}
 .wx-temp .wx-val{margin:0}
 .wx-clock .wx-glyph{display:none}
 .wx-station-label{font-size:.8rem}
}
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
        if current_site(snapshot) and pd.Timedelta(0) <= now-stamp <= 8*H:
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
    sun = '<circle cx="20" cy="20" r="8" fill="#f6a411"/><g stroke="#f6a411" stroke-width="2.6" stroke-linecap="round"><path d="M20 4v4m0 24v4M4 20h4m24 0h4M8.7 8.7l3 3m16.6 16.6 3 3M8.7 31.3l3-3m16.6-16.6 3-3"/></g>'
    moon = '<path d="M27 5a14 14 0 1 0 13 22A13 13 0 0 1 27 5Z" fill="#c9c7ff"/><circle cx="36" cy="8" r="1.8" fill="#e8efff"/>'
    cloud = '<path d="M13 33a8.5 8.5 0 0 1-.9-17A12 12 0 0 1 35 13a9.7 9.7 0 0 1 .8 20Z" fill="#bcd4eb" stroke="#6589ab" stroke-width="1.1"/>'
    rain = '<g stroke="#087bc4" stroke-width="3.2" stroke-linecap="round"><path d="m17 36-3 6m12-6-3 6m12-6-3 6"/></g>'
    heavy = '<g stroke="#066da7" stroke-width="2.6" stroke-linecap="round"><path d="M12 35l-3 6M19 35l-3 6M26 35l-3 6M33 35l-3 6M40 35l-3 6"/></g>'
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
    return {"location": LOCATION, "generated_utc": issued.isoformat(), "models": list(models),
            "policy_version": POLICY_VERSION, "specialist_usage": specialist_usage(out),
            "forecast": {v: frame_payload(d) for v, d in out.items()},
            "comparison": {v: frame_payload(d) for v, d in matrix.items()},
            "ensemble": fetch_ensemble(), "live_errors": errors}


def usable(payload):
    return isinstance(payload, dict) and any(
        pd.notna(r.get("consensus")) for rows in payload.get("forecast", {}).values() for r in rows)


def valid_payload(payload, now):
    return (current_site(payload) and usable(payload) and payload.get("policy_version") == POLICY_VERSION
            and age_hours(payload.get("generated_utc"), now) is not None)


diag = read_json(DATA / "diagnostics.json")
payload = read_json(DATA / "latest.json")
if not current_site(payload):
    payload = {}
saved_forecast = payload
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


def forecast_update_html(count, hours, generated_utc, now):
    """Status of the displayed rain window. The forecast updates every three hours."""
    stamp = utc(generated_utc)
    age_h = age_hours(generated_utc, now)
    updated = "—"
    if stamp is not None and age_h is not None:
        local = stamp.tz_convert(TZ)
        updated = local.strftime("%H:%M" if local.date() == now.tz_convert(TZ).date() else "%d/%m %H:%M")
    if not hours:
        state, label = "pending", "Sem horas completas restantes"
    elif age_h is None:
        state, label = "failed", "Indisponível"
    elif age_h > MAX_FORECAST_AGE_H:
        state, label = "failed", "Desatualizada"
    elif not count:
        state, label = "failed", "Indisponível"
    elif count < len(RAIN_MODELS):
        state, label = "pending", "Parcial"
    elif age_h > MAX_COLLECTION_AGE_H:
        state, label = "pending", "Atrasada"
    else:
        state, label = "ok", "Atualizada"
    return ('<div class="wx-forecast-update">'
            f'<span role="status" class="wx-l26-status {state}">{label}</span>'
            f'<div class="wx-time">{glyph("clock")}Última atualização <b>{updated}</b></div></div>')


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



# Inline vector icons keep the dashboard independent of external fonts.
GLYPHS = {
    "pin": "M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
    "station": "M12 9v12M8 21l4-10 4 10M8 6a5 5 0 0 0 0 7M16 6a5 5 0 0 1 0 7M5 3a9 9 0 0 0 0 13M19 3a9 9 0 0 1 0 13",
    "temp": "M9 14V5a3 3 0 1 1 6 0v9a5 5 0 1 1-6 0ZM12 9v9M18 6h3m-3 4h2",
    "rain": "M6 15a4 4 0 0 1-1-8 7 7 0 0 1 13 1 4 4 0 0 1 0 8M9 14l-2 5m7-5-3 8m6-4-1 3",
    "drop": "M12 2C10 6 5 10 5 15a7 7 0 1 0 14 0c0-5-5-9-7-13ZM9 15q0 3 3 3",
    "clock": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 6v6l4 2",
    "calendar": "M5 5h14q2 0 2 2v13H3V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18M7 15h2m4 0h2",
    "award": "M6 3h12v6a6 6 0 0 1-12 0ZM6 5H2q0 7 5 7m11-7h4q0 7-5 7m-5 3v6m-5 0h10",
}


def glyph(name):
    return ('<svg class="wx-glyph" aria-hidden="true" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="{GLYPHS[name]}"/></svg>')


def station_card(station, now):
    state, label, stamp = measurement_status(station.get("timestamp"), now)
    temp, rain, humidity = (station.get(k) for k in ("temperature_c", "rain_today_mm", "humidity_pct"))
    if state == "failed":
        temp = humidity = None
        if stamp == "—":
            rain = None
    return (
        '<div class="wx-live-station wx-line26" style="min-width:0;padding:14px;border:1px solid #a7ded5">'
        f'<div class="wx-live-title">EST1 - L26 <span role="status" class="wx-l26-status {state}">{label}</span></div>'
        f'<div class="wx-time" style="font-size:.85rem">{glyph("clock")}Última medição <b>{stamp}</b></div>'
        f'<div class="wx-temp"><small>{glyph("temp")}Temperatura</small><div class="wx-val">{fmt(temp,"°C",1)}</div></div>'
        f'<div class="wx-readings"><div><small>{glyph("rain")}Chuva<span class="wx-accumulated"> acumulada</span> hoje</small><div class="wx-val">{fmt(rain," mm",1)}</div></div>'
        f'<div><small>{glyph("drop")}Umidade do ar</small><div class="wx-val">{fmt(humidity,"%",0)}</div></div></div>'
        '</div>'
    )


def collection_line(stamp, now, minutes, retry=False):
    last, upcoming = clock_labels(stamp, now, minutes)
    next_label = "Nova tentativa" if retry else "Próxima"
    return ('<div class="wx-clock" title="Coletas do GitHub em horário de Brasília. O início pode atrasar.">'
            f'{glyph("clock")}Última coleta<span> com sucesso</span> <b>{last}</b> · {next_label}'
            f'<span>{" programada" if not retry else ""}</span> <b>{upcoming}</b></div>')


def collection_badge(ledger, now):
    due = window(now, 30)
    attempted = pd.to_datetime(ledger.get("updated_utc"), utc=True, errors="coerce")
    saved = pd.to_datetime(station_success(ledger), utc=True, errors="coerce")
    if pd.notna(attempted) and due <= attempted <= now and (
            pd.isna(saved) or saved < attempted):
        state, label = "failed", f"Falha na coleta das {due:%H:%M}"
    elif pd.notna(saved) and due <= saved <= now:
        state, label = "ok", "Coleta concluída"
    else:
        state, label = "pending", f"Coleta das {due:%H:%M} pendente"
    return f'<span role="status" class="wx-l26-status {state}">{label}</span>'


def station_collection_line(ledger, now):
    last, upcoming = clock_labels(station_success(ledger), now, 30)
    return ('<div class="wx-clock" title="Horários do GitHub em Brasília. A medição ao vivo pode ser mais recente.">'
            f'{glyph("clock")}Última coleta salva<span> no GitHub</span> <b>{last}</b>'
            f' · Próxima<span> programada</span> <b>{upcoming}</b></div>')


def render_live_header(summary):
    public = _line26_public_cached()
    direct = (_line26_cached(line26_api_key, line26_api_secret, line26_sensor_lsid)
              if line26_api_key and line26_api_secret else {})
    render_station(public, direct, summary)


@st.fragment(run_every="60s")
def render_station(public, direct, summary):
    # Re-evaluate age without refetching weather data on each timer tick.
    now = pd.Timestamp.now(tz="UTC")
    candidates = []
    for direct_data, public_data in (({}, public), (direct, {})):
        candidates.extend(item for item in local_observations(direct_data, public_data, now=now)
                          if isinstance(item, dict) and item.get("code") == "SIMAGRORS064"
                          and item.get("timestamp") and pd.Timestamp(item["timestamp"]) <= now and any(item.get(k) is not None for k in
                              ("temperature_c", "humidity_pct", "rain_today_mm")))
    station = {}
    if candidates:
        # Prefer the authorized official source when its complete reading is recent.
        # Do not merge a stale or missing metric with a different source timestamp.
        def preference(row):
            measures = sum(row.get(k) is not None for k in ("temperature_c","humidity_pct","rain_today_mm"))
            recent = (now-pd.Timestamp(row["timestamp"])).total_seconds() <= 1800
            return (recent, measures == 3, recent and row.get("source") == "WeatherLink direto",
                    measures, pd.Timestamp(row["timestamp"]))
        station = dict(max(candidates, key=preference))
    else:
        # Stale values may be absent, but a verified station can still have a last timestamp.
        stamps = []
        for reading in (public, direct):
            if isinstance(reading, dict) and reading.get("station_uuid") == LINE26_UUID:
                for key in ("observed_utc", "temperature_observed_utc"):
                    stamp = utc(reading.get(key))
                    if stamp is not None and stamp <= now:
                        stamps.append(stamp)
        station["timestamp"] = max(stamps, default=None)
    l26_card = station_card(station, now)
    forecast_html, count, hours, _ = summary
    update = forecast_update_html(count, hours, payload.get("generated_utc"), now)
    html(f'<section class="wx-shell" style="color:#193c57">'
         f'<div class="wx-head"><div><div class="wx-city">{glyph("pin")}Ajuricaba / RS</div>'
         f'<div class="wx-station-label" style="margin-top:10px">{glyph("station")}Estação Local</div></div></div>'
         f'<div class="wx-live-grid" style="display:grid;grid-template-columns:minmax(0,1fr);gap:12px;margin-top:12px">{l26_card}</div>'
         f'{forecast_html}{update}</section>')


def forecast_summary(now):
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
        '<div class="wx-future-cell wx-model-wrf">'
        '<small style="color:#633ca2;font-weight:700">WRF</small>'
        f'<div style="font-size:1.2rem;font-weight:700;margin-top:6px">{fmt(wrf_total, " mm", 1)}</div></div>'
    )
    cards = (
         f'<div style="border-top:1px solid #d6e6ef;margin:16px 0 12px"></div>'
         f'<div class="wx-section-label">{glyph("rain")}Chuva prevista para o restante do dia</div>'
         f'<div class="wx-future-rain-grid">{future_cells}</div>')
    count = sum(pd.notna(future_totals.get(model)) for model, _ in RAIN_MODELS)
    period = f" · Horas completas futuras: {future_start:%Hh}–24h" if future_hours else ""
    details = (f'<div class="wx-forecast-details" style="font-size:.82rem;margin:6px 0 12px">'
               f'{source_html}{period} · WRF: {escape(wrf_source)}</div>')
    return cards, count, future_hours, details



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
        ens_note = (f'<div class="wx-ens-prob" style="font-size:.69rem;color:#623c98;padding:2px 5px" '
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
        f'<div class="wx-ens-prob" style="font-size:.8rem;color:#623c98;margin:8px 0">'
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
RANK_COLORS = {"ICON":"#005d97", "GFS":"#905000", "ECMWF":"#006949", "WRF":"#633ca2"}


def comparison_sample(data, now, scores):
    # Use exactly the days and cutoff used by the official ranking function.
    if not scores:
        return []
    return sorted((day, rec) for day, rec in data.get("days", {}).items()
                  if at_l26(rec) and accuracy_eligible(day, rec, now))[-scores[0]["days"]:]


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
    first, last = [pd.Timestamp(x).strftime("%d/%m/%Y") for x in (sample[0][0],sample[-1][0])]
    preliminary = " · Ranking preliminar" if n < 30 else ""
    html(f'<div class="wx-compare-note"><strong>{first} a {last}</strong> · '
         f'{n}/30 dias avaliados · Chuva real L26: <strong>{fmt(real," mm",1)}</strong>'
         f'{preliminary}</div>')
    cards = []
    for s in scores:
        label = s["label"]
        total = sum(rec["forecast"][s["model"]] for _, rec in sample)
        place = f'{s["rank"]}º lugar'
        leader = " wx-leading" if s["rank"] == 1 else ""
        cards.append(
            f'<article class="wx-rank-tile{leader}" style="--model:{RANK_COLORS[label]}">'
            f'<div class="wx-rank-topline"><span class="wx-rank-name">{label}</span><span class="wx-rank-place">{glyph("award") if leader else ""}{place}</span></div>'
            f'<span class="wx-rank-big">{fmt(s["mae"]," mm",2)}</span><small>Erro médio por dia</small>'
            f'<div class="wx-rank-total">Chuva prevista no período<strong>{fmt(total," mm",2)}</strong></div></article>')
    html('<section class="wx-model-ranking wx-rank-grid" aria-label="Ranking de chuva por erro absoluto médio">'
         + "".join(cards) + '</section>')
    return scores, sample


def render_daily_history(data, now, sample):
    st.markdown("#### Comparativo diário")
    st.caption("Corte às 21h da véspera (Brasília). Abaixo da data aparece o horário da previsão usada. Verde indica o menor erro do dia.")
    sample_dates = {day for day,_ in sample}
    local_today = now.tz_convert(TZ).date()
    rows = []
    for day, rec in sorted(data.get("days", {}).items(), reverse=True):
        evaluated = accuracy_eligible(day, rec, now)
        date = pd.Timestamp(day)
        is_today = date.date() == local_today
        closed = rec.get("line26_complete") is True
        badge = ""
        details = []
        if evaluated:
            if at_l26(rec):
                status = "Avaliado · L26"
                if day not in sample_dates:
                    details.append("Fora da janela do ranking")
            elif "forecast_source_location" not in rec:
                status = "Histórico anterior"
            else:
                status = "Outro ponto"
            badge = " wx-status-done"
            if rec.get("wrf_archive"):
                details.append("WRF de arquivo")
            if rec.get("line26_close",{}).get("method") == "weatherlink-historic-intervals-v1":
                details.append("Histórico oficial")
        elif closed:
            status = ("Sem previsão válida até 21h" if not rec.get("forecast")
                      else "Fechado · sem comparação válida")
            badge = " wx-status-pending"
        elif date.date() < local_today:
            status = "L26 · fechamento pendente"
            badge = " wx-status-pending"
        elif is_today:
            status = "Hoje · Em monitoramento"
            badge = " wx-status-today"
        else:
            status = "Aguardando medição"
        if older_snapshot(day, rec) and now >= ranking_cutoff(day):
            details.append("Previsão anterior às 18h")
        hint = f' title="{escape(" · ".join(details))}"' if details else ""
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
        issued_label = forecast_issued_label(rec)
        issued_hint = f'<span class="wx-cell-sub">{issued_label}</span>' if issued_label else ""
        row = f'<tr{day_class}><td><strong>{day_label}</strong>{issued_hint}</td><td class="wx-actual">{fmt(actual," mm",1)}'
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
        row += f'<td><span class="wx-status-pill{badge}"{hint}>{status}</span></td></tr>'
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
    st.subheader("Ranking de chuva · L26")
    if data.get("updated_utc"):
        try:
            stamp = pd.Timestamp(data["updated_utc"])
            if now-stamp > MAX_STATION_AGE_H*H:
                st.warning("Coleta comparativa atrasada; medições parciais não entram no ranking.")
        except (ValueError, TypeError):
            pass
    st.caption("Previsões e medições na Linha 26 · altitude estimada de 345 m. "
               "O novo ranking começa no primeiro dia completo com previsões nesse ponto.")
    _, sample = render_model_ranking(data, now)
    prior = accuracy_ranking(data, now, legacy=True)
    if prior:
        with st.expander("Detalhes do histórico anterior"):
            st.caption("As previsões antigas usavam as coordenadas da B843. A chuva foi medida pela L26.")
            st.caption(f"{prior[0]['days']} dias avaliados separadamente. "
                       "Esses resultados não entram no ranking atual.")
            for row in prior:
                st.write(f"{row['rank']}º · {row['label']} · erro médio de {fmt(row['mae'], ' mm', 2)}")
    render_daily_history(data, now, sample)


def render_system_health(data, forecast_details):
    with st.expander("Monitoramento das fontes"):
        clock = pd.Timestamp.now(tz="UTC").to_pydatetime()
        retry = should_collect("schedule", SCHEDULE, clock, saved_forecast, diag)
        health = data.get("station_health", {})
        st.markdown("**Coletas do GitHub · horário de Brasília**")
        html(f'<div class="wx-github"><strong>EST1 - L26</strong> {collection_badge(data, clock)}'
             f'{station_collection_line(data, clock)}</div>')
        st.caption(f'Fonte da última consulta da L26: {health.get("source") or "Não informada"}')
        html('<div class="wx-github"><strong>Previsões · ICON, GFS, ECMWF e WRF</strong>'
             f'{collection_line(last_success(diag), clock, 30 if retry else 180, retry)}</div>')
        html(forecast_details)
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
@st.fragment(run_every="60s")
def refresh_dashboard():
    if "dia" not in st.query_params:
        previous = pd.Timestamp(st.session_state["_wx_rendered_utc"])
        current = pd.Timestamp.now(tz="UTC")
        if current - previous >= pd.Timedelta(minutes=10) or current >= next_slot(previous.to_pydatetime()):
            st.rerun(scope="app")

refresh_dashboard()

accuracy_data = load_accuracy()
tab_home, tab_comparison = st.tabs(["Previsão", "Comparação e ranking"])
with tab_home:
    summary = forecast_summary(pd.Timestamp.now(tz="UTC"))
    render_live_header(summary)
    html(f'<div class="wx-compact-heading"><strong>{glyph("calendar")}Previsão 7 dias</strong><span>Toque em um dia para ver os horários</span></div>')
    html(daily_table())
    requested_day = st.query_params.get("dia", "")
    selected_day = next((d for d in days if d.strftime("%Y-%m-%d") == requested_day), None)
    if selected_day is not None:
        show_hourly_dialog(selected_day)

with tab_comparison:
    render_comparison(accuracy_data)
    render_system_health(accuracy_data, summary[3])
