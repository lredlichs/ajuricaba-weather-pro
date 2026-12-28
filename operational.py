"""Operational forecast using only ICON, GFS and ECMWF for Ajuricaba.

Past multi-model calibration and research artifacts remain available to audit,
but MUST NOT be applied to the new 3-model selection. A missing measurement or
forecast never becomes a fabricated zero. These three centers are not yet
proven to be the most accurate across all local weather events.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd

from engine import VARIABLES, LIMITS, fetch_model, retry_icon

ICON = "icon_global"
GFS = "ncep_gfs_global"
ECMWF = "ecmwf_ifs"

# All three are independent operational sources, each counted once.
BASE_MODELS = (ICON, GFS, ECMWF)
MODELS = {
    ICON: ("DWD ICON", "DWD"),
    GFS: ("NOAA GFS", "NOAA"),
    ECMWF: ("ECMWF IFS 9 km", "ECMWF"),
}
SPECIALISTS = {}
POLICY_VERSION = "v5-icon-gfs-ecmwf"


def collect_operational_models():
    """Only collect the three models selected by the user."""
    data, errors = {}, {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        pending = {pool.submit(fetch_model, name): name for name in MODELS}
        for task in as_completed(pending):
            name = pending[task]
            try:
                frame, warnings = task.result()
                if name == ICON and not warnings and not frame.empty:
                    frame = retry_icon(frame, pd.Timestamp.now(tz="UTC"))
                if frame.empty or not frame.notna().any().any():
                    errors[name] = "Sem dados válidos"
                else:
                    frame.attrs["collected_utc"] = pd.Timestamp.now(tz="UTC").isoformat()
                    data[name] = frame
                if warnings:
                    errors[name] = "; ".join(warnings)
            except Exception as exc:
                errors[name] = str(exc)[:250]
    return data, errors


def forecast(data, calibration=None, now=None):
    """Mean of the available ICON, GFS and ECMWF forecasts; no old model weights.

    Preserve the historical forecast schema for the Streamlit dashboard, but
    label values as a raw 3-model mean, NOT a calibrated probability. Physical
    limits and missing-data checks are applied independently to each variable.
    """
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    result, comparisons = {}, {}
    for variable in VARIABLES:
        raw = pd.DataFrame({
            name: data[name][variable]
            for name in MODELS if name in data and variable in data[name]
        }).sort_index()
        if raw.empty:
            continue
        raw = raw.loc[raw.index >= now.ceil("h")]
        if raw.empty:
            continue
        low, high = LIMITS[variable]
        raw = raw.where(raw.ge(low) & raw.le(high))
        raw.index.name = "time"
        comparisons[variable] = raw
        valid = raw.notna().sum(axis=1)
        frame = pd.DataFrame(index=raw.index)
        frame["consensus"] = raw.mean(axis=1).where(valid.gt(0))
        frame["minimum"] = raw.min(axis=1)
        frame["maximum"] = raw.max(axis=1)
        frame["models"] = valid
        frame["families"] = valid
        frame["status"] = np.where(
            valid.eq(3), "Média de ICON, GFS e ECMWF",
            np.where(valid.gt(0), "Dados parciais - menos de 3 modelos",
                     "Sem dados meteorológicos disponíveis"),
        )
        frame["rain_probability"] = np.nan
        frame["calibration_lead"] = np.nan
        frame["specialist"] = ""
        result[variable] = frame
    return result, comparisons


def specialist_usage(output):
    """No specialist augmentation is used in the selected 3-model policy."""
    return {}
